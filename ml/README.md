# BuildPulse Advisory ML Guide

## 1. Architecture & Advisory-Only Principle
BuildPulse uses a **dual-layer decision architecture**:
- **Primary Safety Layer (Authoritative):** Deterministic rules in [backend/app/risk_engine.py](../backend/app/risk_engine.py) decide `Safe`, `Moderate`, `High`, `Critical`, `FAULT`, and `NO DATA`, trigger hard overrides, and drive alerts.
- **Advisory ML Layer (Non-Authoritative):** [backend/app/ml_advisor.py](../backend/app/ml_advisor.py) provides a second opinion (`anomaly_score`, `is_anomaly`, `level`, `agrees`, `review`). ML **never** changes the rule-based risk level or suppresses safety alerts. Disagreements set `review: true` and are logged for human review.

## 2. Isolation Forest vs Random Forest
- **Isolation Forest (`anomaly_model.joblib`):** Unsupervised anomaly detector trained **only on healthy (`Safe`) rows**. Outputs `anomaly_score` (`[0, 1]`, monotonic transform of `decision_function`) and `is_anomaly`. In **anomaly-only mode** (when the classifier is absent), it reports `level: null` and `severity_available: false` rather than inventing 4-class severity labels. Note: `anomaly_score` is an anomaly index, **not** a probability of structural failure.
- **Random Forest (`level_model.joblib`):** Supervised 4-class classifier (`Safe`, `Moderate`, `High`, `Critical`) trained with **session-grouped splits** (`GroupShuffleSplit` / `GroupKFold` / `LeaveOneGroupOut`), never random row splits.
- **Future Work:** LSTM sequence modeling is skipped in v1.

## 3. Sensor Feature Pipeline & Coverage
All features come from [backend/app/features.py](../backend/app/features.py) (`compute_rolling_features`) over `30 s`, `300 s` (5 min), and `1800 s` (30 min) windows configured in [backend/server_config.yaml](../backend/server_config.yaml).

- **Included telemetry fields (11):** `rain_raw`, `soil_raw`, `water_raw`, `mq2_raw`, `temp_c`, `humidity`, `tilt_x_deg`, `tilt_y_deg`, `vib_g`, `piezo_peak`, `piezo_bursts`.
- **Per-field features (6 per field per window):** `<field>_avail` (`1.0` when `count > 0`, `0.0` when missing/faulty/not fitted), `median`, `std`, `slope_per_min`, `robust_dev` (from baseline), and `rate_of_change`.
- **Missing / faulty / optional sensors:** Sensors with `ok: false` (including unfitted `piezo`) are excluded from `compute_features`, flagged with `_avail = 0.0`, and imputed using training medians (`SimpleImputer(strategy="median")`) rather than `0.0` so missing sensors are never mistaken for healthy baseline readings.
- **Laser/vision (`vision_dx_mm`, `vision_dy_mm`, `vision_tilt_est_deg`):** Excluded from tabular ML by default (`ml.use_laser_features: false`) because the camera arrives on a separate topic and may not be mounted. When enabled, stale (`age > max_live_age_s`), `dot_found=false`, and `laser=off` readings are excluded before inference.
- **MPU6050 vibration gravity removal:** Firmware high-pass filters `vib_g` (RMS vibration in `g`); raw acceleration including 1 g gravity must never be used as vibration magnitude. `vibration_rms_without_gravity()` in `features.py` removes mean DC gravity before RMS when processing raw samples.

## 4. Dataset Preparation & Session-Based Validation
- Training requires labeled session CSVs (e.g. `data/sessions/*.csv`) and a valid `--baseline-json` (because `robust_dev` depends on baseline medians/MADs).
- Splits are strictly grouped by session file (`session_id`) so adjacent, nearly identical telemetry rows never leak across train/validation/test sets.
- Minimum 2 independent sessions are required for classification training; with 3+ sessions, 1 session group is held out and remaining sessions undergo grouped cross-validation. Missing required classes or insufficient sessions raise an explicit error instead of reporting misleading metrics.

## 5. Model Metadata Validation
`ml/models/metadata.json` records `model_version`, `feature_schema_version`, ordered `feature_names`, `windows_s`, `use_laser_features`, `baseline_fingerprint`, `training_sessions`, `validation_sessions`, `held_out_sessions`, `class_distribution`, `missing_classes`, `trained_at`, `sklearn_version`, `dependency_versions`, `model_type`, and `training_config`.

On load, `MlAdvisor` verifies schema version, exact `feature_names` ordering, `windows_s`, `scikit-learn` runtime version, and (when `ml.enforce_baseline_match: true`) the active baseline fingerprint. On any mismatch, corruption, or inference exception, `MlAdvisor` disables itself safely and the backend continues in rules-only mode (`ml: null`).

## 6. Exact Commands

### Install dependencies
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements\parth.txt
```

### Train models (example using real labeled sessions + baseline)
```powershell
python ml/train_models.py data/sessions/s1.csv data/sessions/s2.csv --baseline-json path/to/baseline.json
# Anomaly-only mode (skip Random Forest):
python ml/train_models.py data/sessions/s1.csv --baseline-json path/to/baseline.json --no-rf
# Pipeline test with synthetic/simulator data (never reported as accuracy):
python ml/train_models.py data/sessions/sim.csv --baseline-json contract/api_examples/baseline.json --no-rf --simulator
```
Artifacts are written to `ml/models/` (`anomaly_model.joblib`, optional `level_model.joblib`, `metadata.json`). Do not commit simulator-trained artifacts or claim real-world accuracy from synthetic/simulator runs.

### Evaluate rule engine + ML models separately
```powershell
python ml/evaluate.py data/sessions/s1.csv data/sessions/s2.csv --baseline-json path/to/baseline.json
python ml/repeatability.py data/sessions/s1.csv --runs 10 --baseline-json path/to/baseline.json
python ml/soak_test.py --duration-min 30 --baseline-json contract/api_examples/baseline.json
```

### Run backend & replay
```powershell
# Normal backend (uses ml.models_dir from backend/server_config.yaml; falls back to rules-only if absent)
cd backend; uvicorn app.main:app --reload

# Deterministic CSV replay (writes to isolated data/db/replay.db by default)
cd backend; python -m app.replay ..\data\sessions\s1.csv --speed 10 --baseline-json ..\path\to\baseline.json
```

### Enable / Disable ML
In `backend/server_config.yaml`:
- Enable: `ml.enabled: true` (with valid artifacts in `ml.models_dir`).
- Disable (rules-only): set `ml.enabled: false` (or remove/omit artifacts in `ml/models/`).

## 7. Real Sessions (`data/sessions/`), Synthetic Dev Gap-Fill, and Production Retraining
- **Strict Real-Only Rule for `data/sessions/`:** `data/sessions/` holds only real ESP32 hardware sessions indexed in `data/sessions/MANIFEST.csv`. Synthetic sessions are never placed inside `data/sessions/`.
- **Segregated Dev Gap-Fill (`ml/synthetic_dev_sessions/`):** While real MPU6050 sessions (`tilt_*`, `tap_test`, `shake`), `water_0`, `wifi_off`, and repeat runs (`2/3` & `3/3`) are pending hardware collection, `ml/generate_synthetic_dev.py` generates `SYNTHETIC_*.csv` dev files and `ml/models/baseline_dev.json` (`calibrated_h1: false`). Models trained on mixed real + synthetic data record `data_source: "mixed_real_and_synthetic_dev"` and `production_ready: false` in `ml/models/metadata.json` and `MlAdvisor.status_report()`.
- **Physical State Label Mapping:** Physical labels from real bench CSVs map to 4-class severity (`Safe`, `Moderate`, `High`, `Critical`) via `PHYSICAL_STATE_LEVEL_MAP` in `ml/common.py` (following `docs/state_level_map.md`). `unlabeled`, `transition`, `*_recovery`, `soil_air` (unless `--include-soil-air`), and `buffered=True` packets are excluded from ground-truth training and evaluation.
- **Production Retraining (once all real sessions + H1 baseline arrive):**
```powershell
# Re-train on real-only sessions with an exported H1 baseline:
.\.venv\Scripts\python.exe ml\train_models.py data\sessions\2026*.csv --baseline-json path\to\exported_h1_baseline.json --out-dir ml\models
# Evaluate on real-only sessions:
.\.venv\Scripts\python.exe ml\evaluate.py data\sessions\2026*.csv --baseline-json path\to\exported_h1_baseline.json --models-dir ml\models --out docs\accuracy_log.md
```


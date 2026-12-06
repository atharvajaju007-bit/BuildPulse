# BuildPulse FF-180 Proposed State-to-Level Map

> **Status: PROPOSAL — awaiting joint approval by Atharva and Parth. NOT applied to any recorded data.**

## Policy & Ground Rules

1. **Session CSVs keep physical-state labels:** Every CSV in `data/sessions/` stores the physical condition observed at the bench (e.g., `healthy`, `rain_wet`, `tilt_2`), **never** a risk-level label.
2. **Applied only at training time:** This mapping is applied **only inside Parth's ML training/evaluation loader** once approved. Raw session CSVs are append-only and are never relabeled.
3. **Independent of the rule engine:** Proposed levels below are based on physical hazard severity for structural/environmental monitoring, **not** derived from the rule engine's current uncalibrated thresholds.
4. **Non-steady-state labels excluded by default:** `unlabeled`, `transition`, and `*_recovery` rows capture setup changes or settling transients and should be excluded from supervised class training unless explicitly approved otherwise.

---

## Proposed Physical-State to Risk-Level Table

| Physical State Label | What It Represents | Proposed Expected Level | Rationale | Status |
| :--- | :--- | :--- | :--- | :--- |
| `healthy` | Undisturbed rig in normal ambient conditions (30+ min continuous soak) | **Safe** | Baseline normal structural and environmental state with no hazard stimulus | PROPOSED, needs approval |
| `rain_dry` | Rain plate dry (no precipitation) | **Safe** | Normal dry environmental state | PROPOSED, needs approval |
| `rain_wet` | Rain plate lightly sprayed / wet | **Moderate** | Moisture exposure begins; environmental precursor without structural movement | PROPOSED, needs approval |
| `soil_air` | Soil probe held in open air (reference zero-contact state) | **Safe** *(or exclude)* | Bench calibration reference rather than an in-ground hazard; confirm whether to train as Safe or exclude | PROPOSED, needs approval |
| `soil_dry` | Soil probe in dry soil | **Safe** | Normal dry foundation soil condition | PROPOSED, needs approval |
| `soil_moist` | Soil probe in damp/moist soil | **Moderate** | Elevated soil moisture increases seepage/subsidence risk when combined with rain/water | PROPOSED, needs approval |
| `water_0` | Water sensor dry (`0 mm` depth) | **Safe** | No standing water detected | PROPOSED, needs approval |
| `water_low` | Water sensor tip submerged at low depth mark | **Moderate** | Shallow water accumulation; early warning level | PROPOSED, needs approval |
| `water_high` | Water sensor submerged at high depth mark | **High** | Significant water pooling / flood risk around structure base | PROPOSED, needs approval |
| `wifi_off` | Hotspot turned off for 60 s then restored (connectivity stress test) | **Safe** | Communications/buffering stress test; physical structure remains undisturbed | PROPOSED, needs approval |
| `load_switch` | Buzzer or laser load plugged/activated briefly (power rail check) | **Safe** | Electrical load test to verify sensor rails stay steady; not a structural hazard | PROPOSED, needs approval |
| `gas_clean` | MQ-2 in clean ambient air | **Safe** | Baseline clean air (no combustible gas/smoke) | PROPOSED, needs approval |
| `gas_test` | Brief exposure to unlit lighter gas (well-ventilated, no flame/spark) | **High** | Elevated combustible gas/smoke concentration; confirm High vs Critical threshold with team | PROPOSED, needs approval |
| `tilt_0p5` | Structure tilted `0.5°` (wedge + inclinometer) | **Moderate** | Minor measurable inclination beyond normal baseline noise | PROPOSED, needs approval |
| `tilt_1` | Structure tilted `1.0°` (wedge + inclinometer) | **Moderate** | Noticeable progressive tilt; confirm Moderate vs High boundary at H2 | PROPOSED, needs approval |
| `tilt_2` | Structure tilted `2.0°` (wedge + inclinometer) | **High** | Significant structural tilt requiring immediate attention | PROPOSED, needs approval |
| `tilt_5` | Structure tilted `5.0°` (wedge + inclinometer) | **Critical** | Severe structural lean indicating acute instability/failure risk | PROPOSED, needs approval |
| `tap_test` | Repeated impulsive taps on structure / piezo | **Moderate** | Transient impact excitation; confirm Moderate vs High depending on impulse amplitude | PROPOSED, needs approval |
| `shake` | Sustained structural shaking / vibration | **Critical** | Active seismic/vibration event across accelerometer and piezo channels | PROPOSED, needs approval |
| `unlabeled` | Default label before operator starts a step | *Exclude* | Ground-truth state unknown | PROPOSED, needs approval |
| `transition` | Operator changing physical setup between states | *Exclude* | Mechanical handling noise; not a steady physical state | PROPOSED, needs approval |
| `*_recovery` | Settling window after removing stimulus (e.g., `rain_wet_recovery`) | *Exclude* | Post-stimulus transient while sensors return toward baseline | PROPOSED, needs approval |

---

## What Parth Needs

### 1. Labels List
- **Steady-state physical labels (19):** `healthy`, `rain_dry`, `rain_wet`, `soil_air`, `soil_dry`, `soil_moist`, `water_0`, `water_low`, `water_high`, `wifi_off`, `load_switch`, `gas_clean`, `gas_test`, `tilt_0p5`, `tilt_1`, `tilt_2`, `tilt_5`, `tap_test`, `shake`.
- **Excluded meta/transient labels:** `unlabeled`, `transition`, and any `<label>_recovery`.
- **Sensor health & buffer filtering:** Loader must **drop `buffered=True` rows** and **honour `ok_*` flags** (`ok_rain`, `ok_soil`, `ok_water`, `ok_mq2`, `ok_dht`, `ok_mpu`, `ok_piezo`): whenever `ok_<sensor>` is `False` (or the cell is empty/`null`), that sensor reading must be treated as missing, never imputed as `0`.

### 2. Minimum Session Counts
- **`healthy`:** At least **3 independent sessions** of **30+ continuous minutes** each, recorded in separate session files (ideally across separate runs/times).
- **Every other training state:** At least **3 independent sessions** per state intended for training, each recorded as a separate session file.
- **Readiness tracking:** Check `data/sessions/MANIFEST.csv` and `data/sessions/READINESS.md` (generated by `tools/make_manifest.py`) for exact counts and any states blocked by pending sensors.

### 3. Baseline Fingerprint Note
- Baselines come from the backend SQLite **`baselines` table** / **`GET /api/baseline`** (or `<session>_baseline.json` exported from it via `tools/export_baseline.py`), **not** from a static `baseline.json` file.
- **Re-baselining changes the baseline fingerprint** (timestamp `ts` plus per-sensor `median` and `mad` values). Features computed relative to baseline (`z-scores`, deltas) depend on that active baseline fingerprint, so model metadata and inference must stay aligned with the active `baselines` record.

### 4. Data Provenance
- Every session committed under `data/sessions/` has **`data_source: real`** (recorded by `tools/logger.py` / `tools/session_runner.py` directly from the ESP32 over serial/MQTT). No synthetic or simulated data is placed in `data/sessions/`.

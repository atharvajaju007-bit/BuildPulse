"""Tests for ML Phase E: training checks, metadata validation, fault tolerance, and anomaly-only mode."""

from __future__ import annotations

import csv
import json
import logging
from pathlib import Path

import pytest

from backend.app.config import load_config
from backend.app.features import compute_rolling_features, vibration_rms_without_gravity
from backend.app.ml_advisor import MlAdvisor, build_feature_names, vectorize_rolling_features
from backend.app.risk_engine import RiskPipeline
from backend.app.storage import StorageManager
from ml.train_models import train_models

ALL_OK = {k: "ok" for k in ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo", "laser")}


def _write_session(path: Path, shift: float = 0.0, *, all_safe: bool = False, start_ts: int = 1_796_432_000) -> None:
    rows = []
    for i in range(10):
        is_crit = (not all_safe) and (i >= 6)
        rows.append({
            "seq": i, "ts": start_ts + i * 3, "uptime_ms": (i + 1) * 3000,
            "rain_raw": 3100 if not is_crit else 900,
            "soil_raw": 2400 if not is_crit else 1500,
            "water_raw": 0, "mq2_raw": 1500, "temp_c": 28.4, "humidity": 55.2,
            "tilt_x_deg": (0.02 + shift) if not is_crit else 1.5,
            "tilt_y_deg": -0.03,
            "vib_g": 0.004 if not is_crit else 0.35,
            "piezo_peak": None, "piezo_bursts": None,
            "mode": "normal", "local_alert": is_crit, "fw": "0.1.0",
            "label": "Safe" if not is_crit else "Critical",
        })
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _baseline(cfg) -> dict:
    base = json.loads((cfg.stub_dir / "baseline.json").read_text(encoding="utf-8"))
    base["sensors"]["piezo_peak"] = {"median": 120.0, "mad": 50.0}
    return base


def test_training_validation_guards_and_session_splits(tmp_path) -> None:
    cfg = load_config()
    base = _baseline(cfg)
    s1, s2, s3 = tmp_path / "sess1.csv", tmp_path / "sess2.csv", tmp_path / "sess3.csv"
    _write_session(s1, shift=0.0, start_ts=1_796_432_000)
    _write_session(s2, shift=0.01, start_ts=1_796_433_000)
    _write_session(s3, shift=0.02, start_ts=1_796_434_000)

    # 1. Missing baseline rejected
    with pytest.raises(ValueError, match="baseline"):
        train_models([s1, s2], tmp_path / "m_nobase", baseline=None)

    # 2. Insufficient sessions rejected
    with pytest.raises(ValueError, match="Insufficient independent sessions"):
        train_models([s1], tmp_path / "m_1sess", baseline=base, min_sessions=2)

    # 3. Missing required training class rejected
    s_safe_only = tmp_path / "safe1.csv"
    s_safe_only2 = tmp_path / "safe2.csv"
    _write_session(s_safe_only, all_safe=True)
    _write_session(s_safe_only2, all_safe=True)
    with pytest.raises(ValueError, match="Missing required training classes"):
        train_models([s_safe_only, s_safe_only2], tmp_path / "m_nocrit", baseline=base)

    # 4. 3 sessions -> disjoint held_out_sessions + cross-val folds + class imbalance metadata
    models_dir = tmp_path / "m_ok"
    meta = train_models([s1, s2, s3], models_dir, baseline=base, is_simulator=False)
    assert set(meta["held_out_sessions"]).isdisjoint(set(meta["training_sessions"]))
    assert meta["class_distribution"] == {"Safe": 18, "Critical": 12}
    assert set(meta["missing_classes"]) == {"Moderate", "High"}
    assert meta["imbalance_ratio"] == 1.5
    assert meta["validation_metrics"]["folds"]
    for fold in meta["validation_metrics"]["folds"]:
        assert set(fold["train_sessions"]).isdisjoint(set(fold["val_sessions"]))


def test_ml_advisor_fault_tolerance_and_metadata_checks(tmp_path) -> None:
    cfg = load_config()
    base = _baseline(cfg)
    s1, s2 = tmp_path / "s1.csv", tmp_path / "s2.csv"
    _write_session(s1)
    _write_session(s2, shift=0.01)

    models_dir = tmp_path / "models"
    assert MlAdvisor(models_dir).available is False  # missing models

    meta = train_models([s1, s2], models_dir, baseline=base, is_simulator=True)
    assert MlAdvisor(models_dir, enabled=False).status == "disabled"
    assert MlAdvisor(models_dir, baseline=base).available is True

    # Baseline mismatch disables safely
    other_base = json.loads(json.dumps(base))
    other_base["sensors"]["rain"]["median"] = 1234.0
    assert MlAdvisor(models_dir, baseline=other_base, enforce_baseline_match=True).available is False

    # Schema mismatch disables safely
    assert MlAdvisor(models_dir, expected_schema_version=999, baseline=base).available is False

    # Version mismatch disables safely
    (models_dir / "metadata.json").write_text(json.dumps(dict(meta, sklearn_version="0.0.0")), encoding="utf-8")
    assert MlAdvisor(models_dir, baseline=base).available is False
    (models_dir / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")

    # Corrupted artifacts disable gracefully without crashing
    bad_dir = tmp_path / "corrupt"
    bad_dir.mkdir()
    (bad_dir / "metadata.json").write_text("{broken json", encoding="utf-8")
    (bad_dir / "anomaly_model.joblib").write_bytes(b"not joblib")
    assert MlAdvisor(bad_dir).status == "degraded"

    # Dimension mismatch during advise() disables safely
    adv = MlAdvisor(models_dir, baseline=base)
    adv.feature_names = ["wrong_dim"]
    assert adv.advise({}, "Safe", baseline=base) is None and adv.available is False


def test_anomaly_only_mode_rf_only_mode_and_inference_exceptions(tmp_path, caplog) -> None:
    cfg = load_config()
    base = _baseline(cfg)
    s1, s2 = tmp_path / "s1.csv", tmp_path / "s2.csv"
    _write_session(s1)
    _write_session(s2, shift=0.01)

    # Anomaly-only mode must NOT manufacture 4-class severity labels
    anom_dir = tmp_path / "anom_only"
    train_models([s1, s2], anom_dir, baseline=base, train_rf=False, is_simulator=True)
    anom_adv = MlAdvisor(anom_dir, baseline=base)
    assert anom_adv.status == "anomaly_only"

    pkt = {
        "ts": 1000, "recv_ts": 1000.0, "rain_raw": 3100, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500,
        "temp_c": 28.4, "humidity": 55.2, "tilt_x_deg": 0.02, "tilt_y_deg": -0.03, "vib_g": 0.004,
        "piezo_peak": None, "piezo_bursts": None,
        "ok": {k: (k != "piezo") for k in ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo")},
    }
    rolling = compute_rolling_features([pkt], base, cfg.feature_windows_s, now=1000.0)
    anom_res = anom_adv.advise(rolling, "Safe", baseline=base)
    assert anom_res is not None
    assert anom_res["anomaly_only"] is True
    assert anom_res["severity_available"] is False
    assert anom_res["level"] is None
    assert anom_res["agrees"] is None

    # Invalid/non-finite anomaly score disables anomaly model safely
    anom_adv._anomaly_model = type("NanAnom", (), {"decision_function": staticmethod(lambda X: [float("nan")])})()
    assert anom_adv.advise(rolling, "Safe", baseline=base) is None

    # Both models + disagreement never overwrites rule level + RF-only mode + inference exception
    both_dir = tmp_path / "both"
    train_models([s1, s2], both_dir, baseline=base, train_rf=True, is_simulator=True)

    # Disagreement keeps rule level Safe
    adv_disagree = MlAdvisor(both_dir, baseline=base)
    adv_disagree._level_model = type("CritRF", (), {"predict": staticmethod(lambda X: ["Critical"])})()
    dis_res = adv_disagree.advise(rolling, "Safe", baseline=base)
    assert dis_res is not None and dis_res["level"] == "Critical" and dis_res["agrees"] is False and dis_res["review"] is True

    # RF-only mode (anomaly artifact absent)
    rf_only_dir = tmp_path / "rf_only"
    train_models([s1, s2], rf_only_dir, baseline=base, train_rf=True, is_simulator=True)
    (rf_only_dir / "anomaly_model.joblib").unlink()
    rf_only = MlAdvisor(rf_only_dir, baseline=base)
    assert rf_only.status == "classifier_only"
    rf_res = rf_only.advise(rolling, "Safe", baseline=base)
    assert rf_res is not None and rf_res["anomaly_score"] is None and rf_res["level"] in {"Safe", "Critical"}

    adv_both = MlAdvisor(both_dir, baseline=base)
    adv_both._level_model = type("BoomRF", (), {"predict": staticmethod(lambda X: (_ for _ in ()).throw(RuntimeError("boom")))})()
    adv_both._anomaly_model = type("BoomIF", (), {"decision_function": staticmethod(lambda X: (_ for _ in ()).throw(RuntimeError("boom")))})()

    from types import SimpleNamespace
    from backend.app.mqtt_client import BuildPulseMqttClient
    mqtt_cfg = load_config()
    mqtt_storage = StorageManager(tmp_path / "mqtt_ml.db")
    mqtt_client = BuildPulseMqttClient(mqtt_cfg, clock=lambda: 1000.0, storage=mqtt_storage)
    mqtt_storage.start()
    mqtt_client.risk_pipeline.ml_advisor = adv_both
    try:
        mqtt_storage.enqueue_baseline(base, json.dumps(base))
        assert mqtt_storage.flush() is True
        full_pkt = json.loads((mqtt_cfg.repo_root / "contract" / "examples" / "healthy_full.json").read_text(encoding="utf-8"))
        with caplog.at_level(logging.WARNING, logger="buildpulse.ml"):
            mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(full_pkt).encode()))
        assert mqtt_client.health_snapshot()["packets_received"] == 1
        assert mqtt_client.risk_pipeline.latest_result["level"] == "Safe"
        assert mqtt_client.risk_pipeline.latest_result["ml"] is None
        assert adv_both.available is False
    finally:
        mqtt_storage.stop()

    # Verify missing piezo sensor has _avail=0.0 instead of 0.0 measurement, and gravity removal helper
    names = build_feature_names(cfg.feature_windows_s)
    vec = dict(zip(names, vectorize_rolling_features(rolling, names)))
    assert vec["w30_piezo_peak_avail"] == 0.0
    assert vec["w30_rain_raw_avail"] == 1.0
    assert vibration_rms_without_gravity([1.0, 1.0, 1.0]) == 0.0


def test_real_p7_state_mapping_recovery_exclusion_and_ok_mpu_false_nulls(tmp_path) -> None:
    """Verify P7 state_level_map mapping, *_recovery/buffered/soil_air exclusions, and ok_mpu=False nulls."""
    from ml.common import map_label_to_level
    from ml.train_models import extract_session_dataset

    assert map_label_to_level("healthy") == "Safe"
    assert map_label_to_level("rain_wet") == "Moderate"
    assert map_label_to_level("gas_test") == "High"
    assert map_label_to_level("tilt_5") == "Critical"
    assert map_label_to_level("rain_wet_recovery") is None
    assert map_label_to_level("transition") is None
    assert map_label_to_level("unlabeled") is None
    assert map_label_to_level("soil_air") is None
    assert map_label_to_level("soil_air", include_soil_air=True) == "Safe"

    cfg = load_config()
    base = _baseline(cfg)
    p7_csv = tmp_path / "p7_real_like.csv"
    rows = [
        {"seq": 0, "ts": 0, "recv_ts": 1000.0, "uptime_ms": 2500, "rain_raw": 4095, "soil_raw": 4095, "water_raw": 335, "mq2_raw": 655, "temp_c": 29.7, "humidity": 60.8, "tilt_x_deg": 99.0, "tilt_y_deg": "", "vib_g": "", "piezo_peak": 0, "piezo_bursts": 0, "ok_rain": True, "ok_soil": True, "ok_water": True, "ok_mq2": True, "ok_dht": True, "ok_mpu": False, "ok_piezo": True, "mode": "normal", "local_alert": False, "fw": "0.1.0", "buffered": "", "label": "healthy"},
        {"seq": 1, "ts": 0, "recv_ts": 1002.5, "uptime_ms": 5000, "rain_raw": 1900, "soil_raw": 4095, "water_raw": 335, "mq2_raw": 655, "temp_c": 29.7, "humidity": 60.8, "tilt_x_deg": "", "tilt_y_deg": "", "vib_g": "", "piezo_peak": 0, "piezo_bursts": 0, "ok_rain": True, "ok_soil": True, "ok_water": True, "ok_mq2": True, "ok_dht": True, "ok_mpu": False, "ok_piezo": True, "mode": "normal", "local_alert": False, "fw": "0.1.0", "buffered": "", "label": "rain_wet"},
        {"seq": 2, "ts": 0, "recv_ts": 1005.0, "uptime_ms": 7500, "rain_raw": 3500, "soil_raw": 4095, "water_raw": 335, "mq2_raw": 655, "temp_c": 29.7, "humidity": 60.8, "tilt_x_deg": "", "tilt_y_deg": "", "vib_g": "", "piezo_peak": 0, "piezo_bursts": 0, "ok_rain": True, "ok_soil": True, "ok_water": True, "ok_mq2": True, "ok_dht": True, "ok_mpu": False, "ok_piezo": True, "mode": "normal", "local_alert": False, "fw": "0.1.0", "buffered": "", "label": "rain_wet_recovery"},
        {"seq": 3, "ts": 0, "recv_ts": 1007.5, "uptime_ms": 10000, "rain_raw": 3500, "soil_raw": 4095, "water_raw": 335, "mq2_raw": 655, "temp_c": 29.7, "humidity": 60.8, "tilt_x_deg": "", "tilt_y_deg": "", "vib_g": "", "piezo_peak": 0, "piezo_bursts": 0, "ok_rain": True, "ok_soil": True, "ok_water": True, "ok_mq2": True, "ok_dht": True, "ok_mpu": False, "ok_piezo": True, "mode": "normal", "local_alert": False, "fw": "0.1.0", "buffered": "True", "label": "healthy"},
        {"seq": 4, "ts": 0, "recv_ts": 1010.0, "uptime_ms": 12500, "rain_raw": 4095, "soil_raw": 4095, "water_raw": 335, "mq2_raw": 655, "temp_c": 29.7, "humidity": 60.8, "tilt_x_deg": "", "tilt_y_deg": "", "vib_g": "", "piezo_peak": 0, "piezo_bursts": 0, "ok_rain": True, "ok_soil": True, "ok_water": True, "ok_mq2": True, "ok_dht": True, "ok_mpu": False, "ok_piezo": True, "mode": "normal", "local_alert": False, "fw": "0.1.0", "buffered": "", "label": "soil_air"},
    ]
    with p7_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    X, y, _, feat_names, fstats = extract_session_dataset([p7_csv], base, cfg.feature_windows_s, cfg.node_id)
    assert y == ["Safe", "Moderate"]  # recovery, buffered, and soil_air excluded
    assert fstats["excluded_buffered"] == 1
    assert fstats["excluded_non_gt_labels"] == 2
    # Even though tilt_x_deg=99.0 in row 0, ok_mpu=False must keep tilt unavailable (avail=0.0, median=NaN)
    row0 = dict(zip(feat_names, X[0]))
    assert row0["w30_tilt_x_deg_avail"] == 0.0
    assert row0["w30_tilt_x_deg_median"] != row0["w30_tilt_x_deg_median"]  # NaN
    assert row0["w30_rain_raw_avail"] == 1.0

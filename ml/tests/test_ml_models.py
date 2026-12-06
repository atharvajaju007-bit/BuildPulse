"""Tests for ML Phase E: B5 feature reuse, group-aware training, version fallback, and advisory review."""

from __future__ import annotations

import csv
import json
import logging
import subprocess
import sys
from dataclasses import replace

from backend.app.config import load_config
from backend.app.ml_advisor import MlAdvisor
from backend.app.risk_engine import RiskPipeline
from backend.app.storage import StorageManager
from ml.train_models import train_models

ALL_OK = {k: "ok" for k in ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo", "laser")}


def _write_session(path, shift: float = 0.0) -> None:
    rows = []
    for i in range(10):
        is_crit = i >= 6
        rows.append({
            "seq": i, "ts": 1_796_432_000 + i * 3, "uptime_ms": (i + 1) * 3000,
            "rain_raw": 3100 if not is_crit else 900,
            "soil_raw": 2400 if not is_crit else 1500,
            "water_raw": 0, "mq2_raw": 1500, "temp_c": 28.4, "humidity": 55.2,
            "tilt_x_deg": (0.02 + shift) if not is_crit else 1.5,
            "tilt_y_deg": -0.03,
            "vib_g": 0.004 if not is_crit else 0.35,
            "piezo_peak": 120, "piezo_bursts": 0,
            "mode": "normal", "local_alert": is_crit, "fw": "0.1.0",
            "label": "Safe" if not is_crit else "Critical",
        })
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def test_train_load_version_fallback_and_advisory_disagreement(tmp_path, caplog) -> None:
    cfg = load_config()
    base = json.loads((cfg.stub_dir / "baseline.json").read_text(encoding="utf-8"))
    base["sensors"]["piezo_peak"] = {"median": 120.0, "mad": 50.0}

    s1, s2 = tmp_path / "sess_a.csv", tmp_path / "sess_b.csv"
    _write_session(s1, shift=0.0)
    _write_session(s2, shift=0.01)

    models_dir = tmp_path / "models"
    # Missing models -> graceful fallback to rules alone (ml=None)
    missing = MlAdvisor(models_dir)
    assert missing.available is False

    meta = train_models([s1, s2], models_dir, baseline=base, is_simulator=True)
    assert meta["is_simulator_pipeline_only"] is True
    assert meta["group_split_accuracy"] is None  # never report simulator accuracy
    assert (models_dir / "anomaly_model.joblib").exists()
    assert (models_dir / "level_model.joblib").exists()
    assert (models_dir / "metadata.json").exists()

    advisor = MlAdvisor(models_dir)
    assert advisor.available is True

    # Version mismatch -> falls back to rules alone without crashing
    bad_meta = dict(meta, sklearn_version="0.0.0-mismatch")
    (models_dir / "metadata.json").write_text(json.dumps(bad_meta), encoding="utf-8")
    assert MlAdvisor(models_dir).available is False
    (models_dir / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")

    # Advisory disagreement sets review=True and logs warning, NEVER changing rule level
    storage = StorageManager(tmp_path / "ml_pipe.db")
    storage.start()
    try:
        pipe = RiskPipeline(storage, "pillar1", cfg.risk, ml_advisor=advisor)
        # Force ML model to disagree by stubbing _level_model.predict
        advisor._level_model = type("StubRF", (), {"predict": staticmethod(lambda X: ["Critical"])})()
        pkt = {
            "ts": 1000, "uptime_ms": 300_000,
            "rain_raw": 3100, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500,
            "temp_c": 28.4, "humidity": 55.2, "tilt_x_deg": 0.02, "tilt_y_deg": -0.03,
            "vib_g": 0.004, "piezo_peak": 120, "piezo_bursts": 0,
            "ok": {k: True for k in ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo")},
        }
        with caplog.at_level(logging.WARNING, logger="buildpulse.ml"):
            res = pipe.on_live_telemetry(pkt, ALL_OK, base)
        assert res["level"] == "Safe"  # rules decide! ML cannot alter rule level
        assert res["ml"]["level"] == "Critical"
        assert res["ml"]["agrees"] is False and res["ml"]["review"] is True
        assert "disagreement" in caplog.text.lower()
    finally:
        storage.stop()


def test_train_models_cli_simulator_label_and_help(tmp_path) -> None:
    cfg = load_config()
    help_proc = subprocess.run(
        [sys.executable, str(cfg.repo_root / "ml" / "train_models.py"), "--help"],
        cwd=str(cfg.repo_root), capture_output=True, text=True, check=False,
    )
    assert help_proc.returncode == 0 and "usage:" in help_proc.stdout.lower()

    s1 = tmp_path / "sim.csv"
    _write_session(s1)
    run_proc = subprocess.run(
        [
            sys.executable, str(cfg.repo_root / "ml" / "train_models.py"),
            str(s1), "--out-dir", str(tmp_path / "out_models"), "--simulator",
        ],
        cwd=str(cfg.repo_root), capture_output=True, text=True, check=False,
    )
    assert run_proc.returncode == 0, run_proc.stderr
    assert "pipeline test only, not an accuracy result" in run_proc.stdout.lower()

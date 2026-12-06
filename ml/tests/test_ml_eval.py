"""Tests for ML Phase D scripts: genuine ML vs rule evaluation, FAULT/NO DATA, repeatability, soak."""

from __future__ import annotations

import csv
import json
import subprocess
import sys

from backend.app.config import load_config
from ml.evaluate import evaluate_sessions, score_session
from ml.repeatability import check_repeatability
from ml.soak_test import run_soak
from ml.train_models import train_models


def _write_labeled_csv(path, vib_crit: float = 0.32, start_ts: int = 1_796_432_000) -> None:
    rows = []
    for i in range(8):
        is_crit = i >= 4
        rows.append({
            "seq": i, "ts": start_ts + i * 3, "uptime_ms": (i + 1) * 3000,
            "rain_raw": 3100 if not is_crit else 900,
            "soil_raw": 2400 if not is_crit else 1500,
            "water_raw": 0, "mq2_raw": 1500,
            "temp_c": 28.4, "humidity": 55.2,
            "tilt_x_deg": 0.02 if not is_crit else 0.9,
            "tilt_y_deg": -0.03,
            "vib_g": 0.004 if not is_crit else vib_crit,
            "piezo_peak": 120, "piezo_bursts": 0,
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


def test_evaluate_runs_real_ml_models_and_separates_rule_vs_ml_metrics(tmp_path) -> None:
    cfg = load_config()
    base = _baseline(cfg)
    s1, s2 = tmp_path / "sess1.csv", tmp_path / "sess2.csv"
    _write_labeled_csv(s1, vib_crit=0.32, start_ts=1_796_432_000)
    _write_labeled_csv(s2, vib_crit=0.38, start_ts=1_796_433_000)

    models_dir = tmp_path / "models"
    train_models([s1, s2], models_dir, baseline=base, is_simulator=True)

    ev = evaluate_sessions([s1, s2], baseline=base, models_dir=models_dir, is_simulator=True)
    assert ev["is_simulator_pipeline_only"] is True
    assert ev["ml_advisor_status"]["available"] is True
    assert ev["ml_advisor_status"]["status"] == "enabled"
    assert len(ev["per_session"]) == 2
    for sess in ev["per_session"]:
        assert sess["rule_metrics"]["evaluated_samples"] == 8
        assert sess["ml_metrics"]["evaluated_samples"] == 8
        assert "f1" in sess["ml_metrics"]["per_class"]["Critical"]
        assert sess["rule_metrics"]["critical_detection_delay_s"] == 0.0
    assert ev["rule_spread"]["false_alarm_rate"]["mean"] == 0.0
    assert ev["rule_spread"]["missed_detection_rate"]["mean"] == 0.0
    assert ev["ml_spread"]["accuracy"]["mean"] is not None

    rep = check_repeatability(s1, runs=5, baseline=base)
    assert rep["passed"] is True and rep["matching_runs"] == 5

    soak = run_soak(duration_min=30.0, baseline=base)
    assert soak["passed"] is True and soak["packets"] == 720 and soak["alert_transitions"] == 0


def test_score_session_counts_fault_no_data_and_unavailable_ml_explicitly() -> None:
    timeline = [
        {"t": 100.0, "level": "Safe", "ml": {"level": "Safe", "is_anomaly": False}, "label": "Safe"},
        {"t": 103.0, "level": "FAULT", "ml": None, "label": "Critical"},
        {"t": 106.0, "level": "NO DATA", "ml": None, "label": "Critical"},
        {"t": 109.0, "level": "Critical", "ml": {"level": None, "is_anomaly": True}, "label": "Critical"},
    ]
    res = score_session(timeline, skipped_invalid=2, session_name="fault_test")
    assert res["skipped_or_invalid_samples"] == 2
    assert res["rule_metrics"]["fault_count"] == 1
    assert res["rule_metrics"]["no_data_count"] == 1
    assert res["rule_metrics"]["abstained_or_unavailable_predictions"] == 2
    assert res["rule_metrics"]["evaluated_samples"] == 2
    assert res["ml_metrics"]["abstained_or_unavailable_predictions"] == 3  # 2 None + 1 anomaly-only (level=None)
    assert res["rule_metrics"]["critical_detection_delay_s"] == 6.0


def test_ml_cli_help_flags() -> None:
    cfg = load_config()
    for script in ("ml/evaluate.py", "ml/repeatability.py", "ml/soak_test.py", "ml/train_models.py"):
        proc = subprocess.run(
            [sys.executable, str(cfg.repo_root / script), "--help"],
            cwd=str(cfg.repo_root),
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert "usage:" in proc.stdout.lower()

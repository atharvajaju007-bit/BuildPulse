"""Tests for ML Phase D scripts: evaluate, repeatability, soak_test, and CLI --help."""

from __future__ import annotations

import csv
import json
import subprocess
import sys

from backend.app.config import load_config
from ml.evaluate import evaluate_sessions
from ml.repeatability import check_repeatability
from ml.soak_test import run_soak


def _write_labeled_csv(path, vib_crit: float = 0.32) -> None:
    rows = []
    for i in range(8):
        is_crit = i >= 4
        rows.append({
            "seq": i, "ts": 1_796_432_000 + i * 3, "uptime_ms": (i + 1) * 3000,
            "rain_raw": 3100, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500,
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


def test_evaluate_repeatability_and_soak(tmp_path) -> None:
    cfg = load_config()
    base = _baseline(cfg)
    s1, s2 = tmp_path / "sess1.csv", tmp_path / "sess2.csv"
    _write_labeled_csv(s1, vib_crit=0.32)
    _write_labeled_csv(s2, vib_crit=0.38)

    ev = evaluate_sessions([s1, s2], baseline=base, is_simulator=True)
    assert ev["is_simulator_pipeline_only"] is True
    assert len(ev["per_session"]) == 2
    assert ev["spread"]["false_alarm_rate"]["mean"] == 0.0
    assert ev["spread"]["missed_detection_rate"]["mean"] == 0.0

    rep = check_repeatability(s1, runs=5, baseline=base)
    assert rep["passed"] is True and rep["matching_runs"] == 5

    soak = run_soak(duration_min=30.0, baseline=base)
    assert soak["passed"] is True and soak["packets"] == 720 and soak["alert_transitions"] == 0


def test_ml_cli_help_flags() -> None:
    cfg = load_config()
    for script in ("ml/evaluate.py", "ml/repeatability.py", "ml/soak_test.py"):
        proc = subprocess.run(
            [sys.executable, str(cfg.repo_root / script), "--help"],
            cwd=str(cfg.repo_root),
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert "usage:" in proc.stdout.lower()

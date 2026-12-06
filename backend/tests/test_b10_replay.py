"""Tests for B10: deterministic CSV replay mode via injectable clock."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from dataclasses import replace

from backend.app.config import load_config
from backend.app.replay import replay_csv


def _write_session_csv(path) -> None:
    rows = []
    for i in range(6):
        rows.append({
            "seq": i,
            "ts": 1_796_432_000 + i * 3,
            "uptime_ms": (i + 1) * 3000,
            "rain_raw": 3100 if i < 3 else 1200,
            "soil_raw": 2400 - i * 100,
            "water_raw": 0,
            "mq2_raw": 1500,
            "temp_c": 28.4,
            "humidity": 55.2,
            "tilt_x_deg": 0.02 + (0.0 if i < 3 else 0.15 * (i - 2)),
            "tilt_y_deg": -0.03,
            "vib_g": 0.004 if i < 4 else 0.30,
            "piezo_peak": 120,
            "piezo_bursts": 0,
            "mode": "normal",
            "local_alert": False,
            "fw": "0.1.0",
            "label": "Safe" if i < 3 else "Critical",
        })
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def test_replay_is_deterministic_across_runs_and_speeds(tmp_path) -> None:
    csv_path = tmp_path / "session.csv"
    _write_session_csv(csv_path)
    cfg = load_config()
    base = json.loads((cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8"))
    base["sensors"]["piezo_peak"] = {"median": 120.0, "mad": 50.0}

    t1 = replay_csv(csv_path, replace(cfg, db_path=tmp_path / "run1.db"), baseline=base, speed=1.0)
    t2 = replay_csv(csv_path, replace(cfg, db_path=tmp_path / "run2.db"), baseline=base, speed=10.0)
    assert len(t1) == 6
    assert t1 == t2


def test_replay_cli_runs_from_backend_directory(tmp_path) -> None:
    csv_path = tmp_path / "cli_session.csv"
    _write_session_csv(csv_path)
    cfg = load_config()
    base_path = cfg.repo_root / "contract" / "api_examples" / "baseline.json"
    proc = subprocess.run(
        [
            sys.executable, "-m", "app.replay",
            str(csv_path), "--speed", "10",
            "--baseline-json", str(base_path),
            "--db", str(tmp_path / "cli.db"),
        ],
        cwd=str(cfg.repo_root / "backend"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Replayed 6 live packet(s)" in proc.stdout

"""Tests for B10: deterministic CSV replay, speed, timestamps, ML-enabled replay, invalid CSV."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from dataclasses import replace

import pytest

from backend.app.config import load_config
from backend.app.ml_advisor import MlAdvisor
from backend.app.replay import replay_csv, replay_rows
from backend.app.storage import StorageManager
from ml.train_models import train_models


def _write_session_csv(path, start_ts: int = 1_796_432_000) -> None:
    rows = []
    for i in range(6):
        is_crit = i >= 3
        rows.append({
            "seq": i,
            "ts": start_ts + i * 3,
            "uptime_ms": (i + 1) * 3000,
            "rain_raw": 3100 if not is_crit else 1200,
            "soil_raw": 2400 - i * 100,
            "water_raw": 0,
            "mq2_raw": 1500,
            "temp_c": 28.4,
            "humidity": 55.2,
            "tilt_x_deg": 0.02 if not is_crit else 0.9,
            "tilt_y_deg": -0.03,
            "vib_g": 0.004 if not is_crit else 0.30,
            "piezo_peak": 120,
            "piezo_bursts": 0,
            "mode": "normal",
            "local_alert": False,
            "fw": "0.1.0",
            "label": "Safe" if not is_crit else "Critical",
        })
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def test_replay_is_deterministic_and_applies_speed_and_timestamps(tmp_path) -> None:
    csv_path = tmp_path / "session.csv"
    _write_session_csv(csv_path)
    cfg = load_config()
    base = json.loads((cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8"))
    base["sensors"]["piezo_peak"] = {"median": 120.0, "mad": 50.0}

    sleeps_1x: list[float] = []
    sleeps_10x: list[float] = []
    t1 = replay_csv(
        csv_path, replace(cfg, db_path=tmp_path / "run1.db"), baseline=base,
        speed=1.0, realtime=True, sleep_fn=sleeps_1x.append,
    )
    t2 = replay_csv(
        csv_path, replace(cfg, db_path=tmp_path / "run2.db"), baseline=base,
        speed=10.0, realtime=True, sleep_fn=sleeps_10x.append,
    )
    assert len(t1) == 6
    assert [x["level"] for x in t1] == [x["level"] for x in t2]
    assert [x["t"] for x in t1] == [x["t"] for x in t2]
    assert sleeps_1x == [3.0, 3.0, 3.0, 3.0, 3.0]
    assert sleeps_10x == [0.3, 0.3, 0.3, 0.3, 0.3]

    with pytest.raises(ValueError):
        replay_csv(csv_path, replace(cfg, db_path=tmp_path / "bad_spd.db"), speed=0.0)
    with pytest.raises(ValueError):
        replay_csv(csv_path, replace(cfg, db_path=tmp_path / "bad_nan.db"), speed=float("nan"))


def test_replay_handles_invalid_csv_rows_ts0_and_ml_advisor(tmp_path) -> None:
    cfg = load_config()
    base = json.loads((cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8"))
    base["sensors"]["piezo_peak"] = {"median": 120.0, "mad": 50.0}

    s1, s2 = tmp_path / "s1.csv", tmp_path / "s2.csv"
    _write_session_csv(s1, start_ts=1_796_432_000)
    _write_session_csv(s2, start_ts=1_796_433_000)
    models_dir = tmp_path / "models"
    train_models([s1, s2], models_dir, baseline=base, is_simulator=True)
    advisor = MlAdvisor(models_dir, baseline=base)

    # Row 0 has ts=0 -> falls back to recv_ts; row 1 has invalid schema (rain_raw=9999) -> rejected
    rows = [
        {"seq": 0, "ts": 0, "recv_ts": 5000.0, "rain_raw": 3100, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500, "temp_c": 28.4, "humidity": 55.2, "tilt_x_deg": 0.02, "tilt_y_deg": -0.03, "vib_g": 0.004, "mode": "normal", "local_alert": False, "fw": "0.1.0"},
        {"seq": 1, "ts": 5003, "rain_raw": 9999, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500, "temp_c": 28.4, "humidity": 55.2, "mode": "normal", "local_alert": False, "fw": "0.1.0"},
        {"seq": 2, "ts": 5006, "rain_raw": 3100, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500, "temp_c": 28.4, "humidity": 55.2, "tilt_x_deg": 0.9, "tilt_y_deg": -0.03, "vib_g": 0.35, "mode": "earthquake", "local_alert": True, "fw": "0.1.0"},
    ]
    stats: dict[str, int] = {}
    storage = StorageManager(tmp_path / "replay_ml.db")
    storage.start()
    try:
        tl = replay_rows(
            rows, replace(cfg, db_path=tmp_path / "replay_ml.db"),
            baseline=base, storage=storage, ml_advisor=advisor, session_id="replay:test", stats_out=stats,
        )
        assert stats["skipped_invalid"] == 1 and stats["replayed_live"] == 2
        assert tl[0]["t"] == 5000.0
        assert tl[1]["level"] == "Critical"
        assert tl[1]["ml"] is not None and "anomaly_score" in tl[1]["ml"]
        assert storage.query("SELECT COUNT(*) FROM rejected")[0][0] == 1
        assert storage.query("SELECT session_id FROM labels")[0][0] == "replay:test"
    finally:
        storage.stop()


def test_replay_cli_runs_from_backend_directory(tmp_path) -> None:
    csv_path = tmp_path / "cli_session.csv"
    _write_session_csv(csv_path)
    cfg = load_config()
    base_path = cfg.repo_root / "contract" / "api_examples" / "baseline.json"
    proc = subprocess.run(
        [
            sys.executable, "-m", "app.replay",
            str(csv_path), "--speed", "10", "--no-ml",
            "--baseline-json", str(base_path),
            "--db", str(tmp_path / "cli.db"),
        ],
        cwd=str(cfg.repo_root / "backend"),
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Replayed 6 live packet(s)" in proc.stdout

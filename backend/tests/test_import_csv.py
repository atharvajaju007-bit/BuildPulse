"""Tests for tools/import_csv.py: session_format columns, label spans, buffered rules, and idempotency."""

from __future__ import annotations

import csv
import json
import random
import subprocess
import sys
from pathlib import Path

from backend.app.config import load_config
from backend.app.storage import StorageManager
from simulator.simulator import apply_scenario, build_base_values, build_packet, load_config as load_sim_config
from tools.import_csv import import_csv_file
from tools.logger import SessionLogger

SESSION_FORMAT_COLUMNS = [
    "schema_version", "node_id", "seq", "ts", "uptime_ms",
    "rain_raw", "soil_raw", "water_raw", "mq2_raw",
    "temp_c", "humidity", "tilt_x_deg", "tilt_y_deg", "vib_g",
    "piezo_peak", "piezo_bursts",
    "ok_rain", "ok_soil", "ok_water", "ok_mq2", "ok_dht", "ok_mpu", "ok_piezo",
    "mode", "local_alert", "fw",
    "buffered", "rssi_dbm", "free_heap", "boot_count",
    "label", "session_id", "recv_ts", "recv_iso",
]


def _make_row(
    seq: int,
    recv_ts: float,
    label: str,
    *,
    ts: int | None = None,
    buffered: str = "",
    ok_rain: str = "True",
    rain_raw: str | int = 3100,
    session_id: str = "143000",
) -> dict[str, object]:
    return {
        "schema_version": 1,
        "node_id": "pillar1",
        "seq": seq,
        "ts": int(recv_ts) if ts is None else ts,
        "uptime_ms": (seq + 1) * 2500,
        "rain_raw": rain_raw,
        "soil_raw": 2400,
        "water_raw": 0,
        "mq2_raw": 1500,
        "temp_c": 28.4,
        "humidity": 55.2,
        "tilt_x_deg": 0.02,
        "tilt_y_deg": -0.03,
        "vib_g": 0.004,
        "piezo_peak": "",
        "piezo_bursts": "",
        "ok_rain": ok_rain,
        "ok_soil": "True",
        "ok_water": "True",
        "ok_mq2": "True",
        "ok_dht": "True",
        "ok_mpu": "True",
        "ok_piezo": "False",
        "mode": "normal",
        "local_alert": "False",
        "fw": "0.1.0",
        "buffered": buffered,
        "rssi_dbm": -58,
        "free_heap": 180000,
        "boot_count": 3,
        "label": label,
        "session_id": session_id,
        "recv_ts": recv_ts,
        "recv_iso": "2026-12-06T14:30:00.000+00:00",
    }


def test_import_csv_loads_telemetry_and_label_ranges_and_is_idempotent(tmp_path) -> None:
    csv_path = tmp_path / "2026-12-06_143000.csv"
    rows = [
        _make_row(0, 1000.0, "healthy"),
        _make_row(1, 1002.5, "healthy"),
        # Buffered offline packet arrives late with misleading label -> stored in telemetry, excluded from labels
        _make_row(2, 1003.0, "transition", buffered="True"),
        _make_row(3, 1005.0, "healthy"),
        # Empty sensor value with ok_rain=False + ts=0 before NTP sync
        _make_row(4, 1007.5, "rain_wet", ts=0, ok_rain="False", rain_raw=""),
        _make_row(5, 1010.0, "rain_wet"),
        # Invalid schema row -> skipped cleanly without aborting import
        _make_row(6, 1012.5, "rain_wet", rain_raw=99999),
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SESSION_FORMAT_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    cfg = load_config()
    db_path = tmp_path / "import_test.db"

    first = import_csv_file(csv_path, cfg, db_path=db_path)
    assert first["inserted_telemetry"] == 6
    assert first["inserted_labels"] == 2
    assert first["skipped_invalid"] == 1
    assert first["skipped_duplicate_telemetry"] == 0
    assert first["skipped_duplicate_labels"] == 0

    # Re-running the same import must produce zero duplicates in telemetry and labels
    second = import_csv_file(csv_path, cfg, db_path=db_path)
    assert second["inserted_telemetry"] == 0
    assert second["inserted_labels"] == 0
    assert second["skipped_duplicate_telemetry"] == 6
    assert second["skipped_duplicate_labels"] == 2
    assert second["skipped_invalid"] == 1

    storage = StorageManager(db_path)
    storage.start()
    try:
        tel = storage.query("SELECT seq, ts, recv_ts, rain_raw, raw_json FROM telemetry ORDER BY id")
        assert len(tel) == 6
        assert tel[4]["ts"] == 0 and tel[4]["recv_ts"] == 1007.5 and tel[4]["rain_raw"] is None
        assert json.loads(tel[2]["raw_json"])["buffered"] is True

        labels = storage.query("SELECT session_id, start_ts, end_ts, label FROM labels ORDER BY id")
        assert [(r["session_id"], r["start_ts"], r["end_ts"], r["label"]) for r in labels] == [
            ("143000", 1000.0, 1005.0, "healthy"),
            ("143000", 1007.5, 1010.0, "rain_wet"),
        ]
    finally:
        storage.stop()


def test_import_csv_accepts_tools_logger_output_and_cli_runs_cleanly(tmp_path) -> None:
    cfg = load_config()
    sim_cfg = load_sim_config(cfg.repo_root / "simulator" / "scenarios.yaml")
    csv_path = tmp_path / "2026-12-06_logger_cli.csv"
    db_path = tmp_path / "cli_import.db"

    logger = SessionLogger(csv_path, session_id="logger_cli", initial_label="healthy")
    rng = random.Random(7)
    for idx, label in enumerate(("healthy", "healthy", "tilt_2")):
        logger.set_label(label)
        bv = build_base_values(rng, sim_cfg)
        vals, ok_flags, mode, la, _, _ = apply_scenario("healthy", idx * 2.5, bv, sim_cfg)
        pkt = build_packet(
            seq=idx + 1, uptime_ms=(idx + 1) * 2500, values=vals,
            ok_flags=ok_flags, mode=mode, local_alert=la, cfg=sim_cfg,
        )
        pkt["ts"] = 1_796_432_000 + idx * 3
        logger.process_line(json.dumps(pkt))
    logger.close()

    for run_no in (1, 2):
        proc = subprocess.run(
            [sys.executable, str(cfg.repo_root / "tools" / "import_csv.py"), str(csv_path), "--db", str(db_path)],
            cwd=str(tmp_path),
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        if run_no == 1:
            assert "telemetry +3" in proc.stdout and "labels +2" in proc.stdout
        else:
            assert "telemetry +0 (dup=3)" in proc.stdout and "labels +0 (dup=2)" in proc.stdout

"""Unit tests for session-safety fixes in tools/logger.py."""

from __future__ import annotations

import csv
import json
import sys
import threading
from pathlib import Path

import pytest

from tools.logger import DEFAULT_OK_KEYS, SessionLogger, main, run_serial_mode


def _pkt(seq: int = 1, ts: int = 1796550000, extra_ok: dict | None = None) -> str:
    ok = {k: True for k in DEFAULT_OK_KEYS}
    ok["mpu"] = False
    if extra_ok is not None:
        ok = extra_ok
    return json.dumps(
        {
            "schema_version": 1,
            "node_id": "pillar1",
            "seq": seq,
            "ts": ts,
            "uptime_ms": 1000,
            "rain_raw": 4095,
            "soil_raw": 4095,
            "water_raw": 300,
            "mq2_raw": 700,
            "temp_c": 29.0,
            "humidity": 60.0,
            "tilt_x_deg": None,
            "tilt_y_deg": None,
            "vib_g": None,
            "piezo_peak": 0,
            "piezo_bursts": 0,
            "ok": ok,
            "mode": "normal",
            "local_alert": False,
            "fw": "0.1.0",
        }
    )


def test_logger_opens_csv_exclusively_never_truncates(tmp_path: Path) -> None:
    csv_path = tmp_path / "existing.csv"
    csv_path.write_text("already here\n", encoding="utf-8")
    sl = SessionLogger(csv_path, session_id="s1", initial_label="healthy")
    with pytest.raises(FileExistsError):
        sl.process_line(_pkt())
    assert csv_path.read_text(encoding="utf-8") == "already here\n"


def test_logger_requires_seq_and_ts(tmp_path: Path) -> None:
    csv_path = tmp_path / "req.csv"
    sl = SessionLogger(csv_path, session_id="s1", initial_label="healthy")
    assert sl.process_line(json.dumps({"node_id": "pillar1", "ts": 10})) is False
    assert sl.process_line(json.dumps({"node_id": "pillar1", "seq": 1})) is False
    assert sl.process_line(_pkt(seq=2, ts=0)) is True
    sl.close()
    assert sl.valid_count == 1
    assert sl.skipped_count == 2


def test_logger_uses_fixed_ok_keys(tmp_path: Path) -> None:
    csv_path = tmp_path / "fixed_ok.csv"
    sl = SessionLogger(csv_path, session_id="s1", initial_label="healthy")
    assert sl.process_line(_pkt(extra_ok={"imu": True, "rain": True})) is True
    sl.close()
    with csv_path.open("r", encoding="utf-8") as f:
        header = next(csv.reader(f))
    for k in DEFAULT_OK_KEYS:
        assert f"ok_{k}" in header
    assert "ok_imu" not in header


def test_logger_records_label_changes_and_validates_labels(tmp_path: Path) -> None:
    csv_path = tmp_path / "labels.csv"
    with pytest.raises(ValueError):
        SessionLogger(csv_path, session_id="s1", initial_label="bogus", validate_labels=True)

    sl = SessionLogger(csv_path, session_id="s1", initial_label="healthy", validate_labels=True)
    sl.set_label("rain_wet")
    sl.set_label("rain_wet_recovery")
    with pytest.raises(ValueError):
        sl.set_label("not_a_real_label")
    changes, _ = sl.get_metadata_extras()
    assert [c["label"] for c in changes] == ["healthy", "rain_wet", "rain_wet_recovery"]


def test_logger_cli_requires_operator_and_writes_sidecar_extras(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "in.jsonl"
    src.write_text(_pkt(seq=0, ts=0) + "\n", encoding="utf-8")

    monkeypatch.setattr(sys, "argv", ["logger.py", "--file", str(src), "--out-dir", str(tmp_path)])
    with pytest.raises(SystemExit):
        main()

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "logger.py",
            "--file",
            str(src),
            "--out-dir",
            str(tmp_path),
            "--operator",
            "Atharva",
            "--session-id",
            "optest",
            "--label",
            "healthy",
        ],
    )
    assert main() == 0
    meta_files = list(tmp_path.glob("*_optest.json"))
    assert len(meta_files) == 1
    meta = json.loads(meta_files[0].read_text(encoding="utf-8"))
    assert meta["operator"] == "Atharva"
    assert meta["sensors_missing"] == ["mpu"]
    assert meta["label_changes"][0]["label"] == "healthy"


def test_serial_line_buffering_reassembles_split_chunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = (_pkt(seq=5, ts=100) + "\n").encode("utf-8")
    chunks = [line[:25], line[25:80], line[80:]]
    stop_event = threading.Event()

    class ChunkSerial:
        def __init__(self) -> None:
            self.port = None
            self.baudrate = None
            self.timeout = None
            self.dsrdtr = True
            self.rtscts = True
            self.dtr = True
            self.rts = True
            self.in_waiting = 0

        def open(self) -> None:
            pass

        def read(self, size: int = 1) -> bytes:
            if chunks:
                return chunks.pop(0)
            stop_event.set()
            return b""

        def close(self) -> None:
            pass

    monkeypatch.setattr("tools.logger.serial.Serial", ChunkSerial)
    csv_path = tmp_path / "serial_buf.csv"
    sl = SessionLogger(csv_path, session_id="sb1", initial_label="healthy")
    run_serial_mode("COM9", 115200, sl, stop_event)
    sl.close()
    assert sl.valid_count == 1

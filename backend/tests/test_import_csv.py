"""Comprehensive tests for tools/import_csv.py, StorageManager transactions, and docs/session_format.md."""

from __future__ import annotations

import csv
import json
import random
import re
import sqlite3
import subprocess
import sys
import threading
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.app.config import load_config
from backend.app.replay import row_to_packet
from backend.app.storage import StorageManager, TransactionTimeoutError
from simulator.simulator import apply_scenario, build_base_values, build_packet, load_config as load_sim_config
from tools.import_csv import CsvImportError, import_csv_file, main as import_csv_main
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
    recv_ts: float | str,
    label: str,
    *,
    ts: object = None,
    uptime_ms: object = None,
    boot_count: object = 3,
    buffered: str = "",
    ok_rain: str = "True",
    rain_raw: object = 3100,
    session_id: str = "143000",
    recv_iso: str = "2026-12-06T14:30:00.000+00:00",
    **overrides: object,
) -> dict[str, object]:
    row: dict[str, object] = {
        "schema_version": 1,
        "node_id": "pillar1",
        "seq": seq,
        "ts": (int(recv_ts) if isinstance(recv_ts, (int, float)) else 1_796_432_000) if ts is None else ts,
        "uptime_ms": (seq + 1) * 2500 if uptime_ms is None else uptime_ms,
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
        "boot_count": boot_count,
        "label": label,
        "session_id": session_id,
        "recv_ts": recv_ts,
        "recv_iso": recv_iso,
    }
    row.update(overrides)
    return row


def _write_csv(path: Path, rows: list[dict[str, object]], fieldnames: list[str] = SESSION_FORMAT_COLUMNS, *, encoding: str = "utf-8") -> None:
    with path.open("w", encoding=encoding, newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_import_csv_explicit_health_flags_and_legacy_compat(tmp_path) -> None:
    cfg = load_config()
    csv_missing_cell = tmp_path / "missing_ok_cell.csv"
    _write_csv(csv_missing_cell, [_make_row(0, 1000.0, "healthy", ok_rain="")])

    res = import_csv_file(csv_missing_cell, cfg, db_path=tmp_path / "h1.db")
    assert res["inserted_telemetry"] == 0
    assert res["error_counts"] == {"missing_health_flag": 1}

    # Legacy CSV lacking all 7 ok_* headers is rejected by default
    legacy_cols = [c for c in SESSION_FORMAT_COLUMNS if not c.startswith("ok_")]
    csv_legacy = tmp_path / "legacy.csv"
    with csv_legacy.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=legacy_cols)
        writer.writeheader()
        row = {k: v for k, v in _make_row(0, 1000.0, "healthy").items() if k in legacy_cols}
        writer.writerow(row)

    with pytest.raises(CsvImportError) as exc_info:
        import_csv_file(csv_legacy, cfg, db_path=tmp_path / "h2.db")
    assert exc_info.value.error_type == "missing_header"

    # Under compat_legacy_ok=True, missing health defaults to False (never silently True!)
    compat_db = tmp_path / "h3.db"
    compat_res = import_csv_file(csv_legacy, cfg, db_path=compat_db, compat_legacy_ok=True)
    assert compat_res["inserted_telemetry"] == 1
    storage = StorageManager(compat_db)
    storage.start()
    try:
        ok_map = json.loads(storage.query("SELECT ok_json FROM telemetry")[0]["ok_json"])
        assert all(v is False for v in ok_map.values())
    finally:
        storage.stop()


def test_import_csv_strict_numeric_parsing_and_replay_compat(tmp_path) -> None:
    cfg = load_config()
    csv_path = tmp_path / "bad_nums.csv"
    rows = [
        {**_make_row(0, 1000.0, "healthy"), "seq": "1.0"},
        _make_row(1, 1002.5, "healthy", rain_raw="3100.5"),
        _make_row(2, 1005.0, "healthy", ts="1796432005.0"),
        _make_row(3, 1007.5, "healthy", boot_count="2.0"),
        _make_row(4, 1010.0, "healthy", temp_c="nan"),
        _make_row(5, 1012.5, "healthy", vib_g="inf"),
        _make_row(6, 1015.0, "healthy"),
    ]
    _write_csv(csv_path, rows)

    res = import_csv_file(csv_path, cfg, db_path=tmp_path / "strict_num.db")
    assert res["inserted_telemetry"] == 1
    assert res["skipped_invalid"] == 6
    assert res["error_counts"] == {"invalid_int": 4, "invalid_float": 2}
    assert [e["line"] for e in res["errors"]] == [2, 3, 4, 5, 6, 7]

    # Backward compatibility guard: replay.row_to_packet still accepts float-formatted integers
    pkt, _, _ = row_to_packet({"seq": "1.0", "ts": "1000.0", "rain_raw": "3100.0"}, "pillar1", 0)
    assert pkt["seq"] == 1 and pkt["rain_raw"] == 3100


def test_import_csv_file_header_and_strict_error_reporting(tmp_path) -> None:
    cfg = load_config()
    with pytest.raises(FileNotFoundError):
        import_csv_file(tmp_path / "does_not_exist.csv", cfg, db_path=tmp_path / "e0.db")

    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("", encoding="utf-8")
    with pytest.raises(CsvImportError, match="empty"):
        import_csv_file(empty_csv, cfg, db_path=tmp_path / "e1.db")

    dup_hdr = tmp_path / "dup_header.csv"
    dup_hdr.write_text(",".join(SESSION_FORMAT_COLUMNS + ["seq"]) + "\n", encoding="utf-8")
    with pytest.raises(CsvImportError, match="Duplicate"):
        import_csv_file(dup_hdr, cfg, db_path=tmp_path / "e2.db")

    # UTF-8 BOM + malformed row (extra column) + strict abort leaves DB empty
    bom_malformed = tmp_path / "bom_malformed.csv"
    _write_csv(
        bom_malformed,
        [_make_row(0, 1000.0, "healthy"), _make_row(1, 1002.5, "healthy")],
        encoding="utf-8-sig",
    )
    with bom_malformed.open("a", encoding="utf-8", newline="") as f:
        f.write("1,pillar1,bad_short_row\n")

    strict_db = tmp_path / "strict.db"
    with pytest.raises(CsvImportError) as exc_info:
        import_csv_file(bom_malformed, cfg, db_path=strict_db, strict=True)
    assert exc_info.value.line == 4 and exc_info.value.error_type == "malformed_row"

    storage = StorageManager(strict_db)
    storage.start()
    try:
        assert storage.query("SELECT COUNT(*) FROM telemetry")[0][0] == 0
    finally:
        storage.stop()

    # Normal mode imports the 2 valid rows despite UTF-8 BOM and reports line 4 malformed_row
    ok_res = import_csv_file(bom_malformed, cfg, db_path=tmp_path / "bom_ok.db", strict=False)
    assert ok_res["inserted_telemetry"] == 2
    assert ok_res["error_counts"] == {"malformed_row": 1}


def test_import_csv_timestamp_timezones_and_fallback_distinction(tmp_path) -> None:
    cfg = load_config()
    csv_path = tmp_path / "tz_test.csv"
    naive_utc = datetime(2026, 12, 6, 14, 30, 0, tzinfo=timezone.utc).timestamp()

    rows = [
        # 1. Explicit recv_iso with Z while recv_ts is empty and packet ts=0 (pre-NTP)
        _make_row(0, "", "healthy", ts=0, recv_iso="2026-12-06T14:30:00Z"),
        # 2. Explicit offset +05:30 representing the exact same instant shifted by +2.5s
        _make_row(1, "", "healthy", ts=0, recv_iso="2026-12-06T20:00:02.500+05:30"),
        # 3. Naive ISO string must be interpreted as UTC (NOT local machine timezone)
        _make_row(2, "", "healthy", ts=0, recv_iso="2026-12-06T14:30:05"),
        # 4. Fallback to positive packet ts when both recv_ts and recv_iso are empty
        _make_row(3, "", "healthy", ts=1_796_500_000, recv_iso=""),
    ]
    _write_csv(csv_path, rows)

    # require_tz_aware_iso rejects row 3 (CSV line 4)
    with pytest.raises(CsvImportError) as exc_info:
        import_csv_file(csv_path, cfg, db_path=tmp_path / "tz_strict.db", strict=True, require_tz_aware_iso=True)
    assert exc_info.value.line == 4 and exc_info.value.error_type == "invalid_timestamp"

    db_path = tmp_path / "tz_ok.db"
    res = import_csv_file(csv_path, cfg, db_path=db_path)
    assert res["inserted_telemetry"] == 4

    storage = StorageManager(db_path)
    storage.start()
    try:
        stored = storage.query("SELECT seq, ts, recv_ts FROM telemetry ORDER BY id")
        assert (stored[0]["ts"], stored[0]["recv_ts"]) == (0, naive_utc)
        assert (stored[1]["ts"], stored[1]["recv_ts"]) == (0, naive_utc + 2.5)
        assert (stored[2]["ts"], stored[2]["recv_ts"]) == (0, naive_utc + 5.0)
        assert (stored[3]["ts"], stored[3]["recv_ts"]) == (1_796_500_000, 1_796_500_000.0)
    finally:
        storage.stop()


def test_import_csv_boot_identity_partial_reimports_unlabeled_and_buffered(tmp_path) -> None:
    cfg = load_config()
    csv1 = tmp_path / "part1.csv"
    rows1 = [
        _make_row(0, 1000.0, "unlabeled", boot_count=3, uptime_ms=2500),
        _make_row(1, 1002.5, "healthy", boot_count=3, uptime_ms=5000),
        _make_row(2, 1003.0, "transition", boot_count=3, uptime_ms=5500, buffered="True"),
        _make_row(3, 1005.0, "healthy", boot_count=3, uptime_ms=7500),
    ]
    _write_csv(csv1, rows1)

    db_path = tmp_path / "dup_partial.db"
    r1 = import_csv_file(csv1, cfg, db_path=db_path, session_id="sess_override")
    assert r1["inserted_telemetry"] == 4
    # 'unlabeled' row 0 and 'buffered' row 2 excluded; rows 1 & 3 coalesce into 1 'healthy' span
    assert r1["inserted_labels"] == 1

    # Partial re-import: row 3 re-imported at 1005.0 (plus another copy with altered recv_ts 1005.999 -> both dupes!),
    # row 4 continues 'healthy' at 1007.5 (extends existing [1002.5, 1005.0] span without overlap),
    # row 5 is a reboot (boot_count=4, seq=0 -> NOT duplicate!), plus row 6 without boot_count
    csv2 = tmp_path / "part2.csv"
    rows2 = [
        _make_row(3, 1005.0, "healthy", boot_count=3, uptime_ms=7500),
        _make_row(3, 1005.999, "healthy", boot_count=3, uptime_ms=7500),
        _make_row(4, 1007.5, "healthy", boot_count=3, uptime_ms=10000),
        _make_row(0, 1010.0, "rain_wet", boot_count=4, uptime_ms=2500),
        _make_row(1, 1012.5, "rain_wet", boot_count="", uptime_ms=5000, ts=1012),
    ]
    _write_csv(csv2, rows2)

    r2 = import_csv_file(csv2, cfg, db_path=db_path, session_id="sess_override")
    assert r2["inserted_telemetry"] == 3 and r2["skipped_duplicate_telemetry"] == 2
    assert r2["merged_labels"] == 1 and r2["inserted_labels"] == 1

    # Re-importing part2 without boot_count hits fallback identity cleanly
    r3 = import_csv_file(csv2, cfg, db_path=db_path, session_id="sess_override")
    assert r3["inserted_telemetry"] == 0 and r3["skipped_duplicate_telemetry"] == 5
    assert r3["inserted_labels"] == 0 and r3["skipped_duplicate_labels"] == 2

    storage = StorageManager(db_path)
    storage.start()
    try:
        tel = storage.query("SELECT seq, recv_ts FROM telemetry ORDER BY id")
        assert len(tel) == 7
        assert tel[3]["recv_ts"] == 1005.0  # original recv_ts preserved!
        lbls = storage.query("SELECT session_id, start_ts, end_ts, label FROM labels ORDER BY start_ts")
        assert [(r["session_id"], r["start_ts"], r["end_ts"], r["label"]) for r in lbls] == [
            ("sess_override", 1002.5, 1007.5, "healthy"),
            ("sess_override", 1010.0, 1012.5, "rain_wet"),
        ]
    finally:
        storage.stop()


def test_import_csv_db_flush_failure_rollback_and_concurrency(tmp_path, monkeypatch) -> None:
    cfg = load_config()
    csv_path = tmp_path / "db_fail.csv"
    _write_csv(csv_path, [_make_row(i, 1000.0 + i * 2.5, "healthy") for i in range(5)])

    # 1. Flush returning False must raise and never claim success
    db_flush_path = tmp_path / "flush_fail.db"
    storage_flush = StorageManager(db_flush_path)
    storage_flush.start()
    try:
        monkeypatch.setattr(storage_flush, "flush", lambda timeout=5.0: False)
        with pytest.raises(RuntimeError, match="flush"):
            import_csv_file(csv_path, cfg, storage=storage_flush)
    finally:
        storage_flush.stop()

    # 2. SQLite failure mid-transaction must rollback cleanly (0 partial rows)
    db_rb_path = tmp_path / "rollback.db"
    storage_rb = StorageManager(db_rb_path)
    storage_rb.start()
    try:
        def _install_fail_trigger(conn: sqlite3.Connection) -> None:
            conn.execute(
                "CREATE TRIGGER fail_labels BEFORE INSERT ON labels "
                "BEGIN SELECT RAISE(ABORT, 'simulated sqlite disk full'); END;"
            )
        storage_rb.run_transaction(_install_fail_trigger)
        with pytest.raises(sqlite3.DatabaseError, match="simulated sqlite disk full"):
            import_csv_file(csv_path, cfg, storage=storage_rb)
        assert storage_rb.write_errors >= 1
        assert storage_rb.query("SELECT COUNT(*) FROM telemetry")[0][0] == 0
        assert storage_rb.query("SELECT COUNT(*) FROM labels")[0][0] == 0
    finally:
        storage_rb.stop()

    # 3. Concurrent duplicate imports across threads must produce exact count with zero duplicates
    db_conc = tmp_path / "concurrent.db"
    errors: list[BaseException] = []
    results: list[dict] = []
    lock = threading.Lock()

    def _worker() -> None:
        try:
            r = import_csv_file(csv_path, cfg, db_path=db_conc)
            with lock:
                results.append(r)
        except BaseException as exc:  # noqa: BLE001
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    assert not errors
    assert sum(r["inserted_telemetry"] for r in results) == 5
    storage_c = StorageManager(db_conc)
    storage_c.start()
    try:
        assert storage_c.query("SELECT COUNT(*) FROM telemetry")[0][0] == 5
        assert storage_c.query("SELECT COUNT(*) FROM labels")[0][0] == 1
    finally:
        storage_c.stop()


def test_import_csv_logger_simulator_tilt2_and_doc_agreement_and_large_file(tmp_path) -> None:
    cfg = load_config()
    # 1. Verify docs/session_format.md matches tools/logger.py exact header order
    doc_text = (cfg.repo_root / "docs" / "session_format.md").read_text(encoding="utf-8")
    doc_cols: list[str] = []
    in_tbl = False
    for line in doc_text.splitlines():
        s = line.strip()
        if s == "## CSV Columns":
            in_tbl = True
            continue
        if in_tbl and s.startswith("## "):
            break
        if in_tbl and s.startswith("| `"):
            m = re.match(r"^\|\s*`([^`]+)`\s*\|", s)
            if m:
                doc_cols.append(m.group(1))
    assert doc_cols == SESSION_FORMAT_COLUMNS

    # 2. Real SessionLogger CSV using matching scenarios ('healthy' vs 'rain_to_tilt' at t=380s -> real tilt >= 2 deg!)
    sim_cfg = load_sim_config(cfg.repo_root / "simulator" / "scenarios.yaml")
    csv_path = tmp_path / "2026-12-06_sim_logger.csv"
    db_path = tmp_path / "sim_logger.db"

    logger = SessionLogger(csv_path, session_id="sim_logger", initial_label="healthy")
    rng = random.Random(7)
    samples = [
        ("healthy", 0.0, "healthy"),
        ("healthy", 2.5, "healthy"),
        ("rain_to_tilt", 380.0, "tilt_2"),
    ]
    for idx, (sc_name, t_s, op_label) in enumerate(samples):
        if idx > 0:
            time.sleep(0.015)
        logger.set_label(op_label)
        bv = build_base_values(rng, sim_cfg)
        vals, ok_flags, mode, la, _, _ = apply_scenario(sc_name, t_s, bv, sim_cfg)
        pkt = build_packet(
            seq=idx + 1, uptime_ms=(idx + 1) * 2500, values=vals,
            ok_flags=ok_flags, mode=mode, local_alert=la, cfg=sim_cfg,
        )
        pkt["ts"] = 1_796_432_000 + idx * 3
        logger.process_line(json.dumps(pkt))
    logger.close()

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    assert header == SESSION_FORMAT_COLUMNS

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
            assert "telemetry +0 (dup=3)" in proc.stdout and "merged=0, dup=2" in proc.stdout

    # 3. Large CSV bounded-memory streaming check (5,000 rows)
    large_csv = tmp_path / "large_5000.csv"
    large_db = tmp_path / "large_5000.db"
    with large_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SESSION_FORMAT_COLUMNS)
        writer.writeheader()
        for i in range(5000):
            lbl = "healthy" if i < 4000 else "rain_wet"
            writer.writerow(_make_row(i, 1_796_432_000.0 + i * 0.5, lbl, ts=1_796_432_000 + i))

    tracemalloc.start()
    try:
        t0 = time.monotonic()
        res_large = import_csv_file(large_csv, cfg, db_path=large_db)
        elapsed = time.monotonic() - t0
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert res_large["inserted_telemetry"] == 5000
    assert res_large["persisted_telemetry_total"] == 5000
    assert res_large["inserted_labels"] == 2
    assert elapsed < 10.0, f"5,000-row import took too long: {elapsed:.2f}s"
    assert peak_bytes < 8 * 1024 * 1024, f"Peak allocation too large for bounded streaming: {peak_bytes} bytes"


def test_import_csv_session_id_validation_and_compat_fallback(tmp_path) -> None:
    cfg = load_config()
    csv_blank = tmp_path / "2026-12-06_fallback_name.csv"
    _write_csv(
        csv_blank,
        [
            _make_row(0, 1000.0, "healthy", session_id=""),
            _make_row(1, 1002.5, "healthy", session_id="   \t  "),
            _make_row(2, 1005.0, "healthy", session_id="valid_sess"),
        ],
    )

    # Blank / whitespace-only CLI override rejected
    with pytest.raises(CsvImportError, match="session_id override"):
        import_csv_file(csv_blank, cfg, db_path=tmp_path / "s0.db", session_id="   ")

    # Normal mode rejects blank and whitespace-only CSV session IDs
    res_norm = import_csv_file(csv_blank, cfg, db_path=tmp_path / "s_norm.db", compat_legacy_ok=False)
    assert res_norm["inserted_telemetry"] == 1
    assert res_norm["error_counts"] == {"invalid_session_id": 2}

    # Explicit compat mode allows filename fallback and trims CLI session_id override
    res_compat = import_csv_file(csv_blank, cfg, db_path=tmp_path / "s_compat.db", compat_legacy_ok=True)
    assert res_compat["inserted_telemetry"] == 3
    st = StorageManager(tmp_path / "s_compat.db")
    st.start()
    try:
        sess_ids = [r["session_id"] for r in st.query("SELECT session_id FROM labels ORDER BY start_ts")]
        assert sess_ids == ["2026-12-06_fallback_name", "valid_sess"]
    finally:
        st.stop()

    res_trim = import_csv_file(
        csv_blank, cfg, db_path=tmp_path / "s_trim.db", session_id="  trimmed_sess  ", compat_legacy_ok=True
    )
    assert res_trim["inserted_telemetry"] == 3
    st2 = StorageManager(tmp_path / "s_trim.db")
    st2.start()
    try:
        assert [r["session_id"] for r in st2.query("SELECT session_id FROM labels")] == ["trimmed_sess"]
    finally:
        st2.stop()


def test_import_csv_syntax_errors_malformed_quotes_and_cli_exit(tmp_path, capsys, monkeypatch) -> None:
    cfg = load_config()
    bad_quotes = tmp_path / "bad_quotes.csv"
    # Malformed RFC-4180 quoting triggers csv.Error with strict=True
    bad_quotes.write_text(",".join(SESSION_FORMAT_COLUMNS) + '\n1,"pillar1"unexpected,bad\n', encoding="utf-8")

    with pytest.raises(CsvImportError) as exc_info:
        import_csv_file(bad_quotes, cfg, db_path=tmp_path / "q1.db")
    assert exc_info.value.error_type == "csv_syntax_error" and exc_info.value.line == 2

    # Unclosed quote across EOF triggers csv_syntax_error cleanly with line number
    unclosed = tmp_path / "unclosed.csv"
    unclosed.write_text(",".join(SESSION_FORMAT_COLUMNS) + '\n1,"pillar1,unclosed\n', encoding="utf-8")
    with pytest.raises(CsvImportError) as exc_unc:
        import_csv_file(unclosed, cfg, db_path=tmp_path / "q2.db")
    assert exc_unc.value.error_type == "csv_syntax_error" and exc_unc.value.line == 2

    # CLI catches errors cleanly and returns non-zero status
    monkeypatch.setattr(sys, "argv", ["import_csv.py", str(bad_quotes), "--db", str(tmp_path / "q1.db")])
    rc = import_csv_main()
    captured = capsys.readouterr()
    assert rc == 1 and "[error]" in captured.err


def test_storage_startup_failure_dead_writer_and_timeout_safety(tmp_path) -> None:
    # 1. Startup failure propagates cleanly and does not mark StorageManager as started
    bad_file_dir = tmp_path / "not_a_dir"
    bad_file_dir.write_text("file blocking parent mkdir", encoding="utf-8")
    bad_storage = StorageManager(bad_file_dir / "db.sqlite")
    with pytest.raises(OSError):
        bad_storage.start()
    assert bad_storage.is_alive() is False

    # Also test SQLite open error inside writer thread (path is an existing directory)
    dir_as_db = tmp_path / "dir_as_db"
    dir_as_db.mkdir()
    bad_db_storage = StorageManager(dir_as_db)
    with pytest.raises(sqlite3.Error):
        bad_db_storage.start()
    assert bad_db_storage.is_alive() is False

    # 2. Dead writer thread detection blocks flush() and prevents queuing transactions
    ok_db = tmp_path / "dead_writer.db"
    dead_storage = StorageManager(ok_db)
    dead_storage.start()
    dead_storage._queue.put(None)  # cause writer thread to exit behind StorageManager's back
    dead_storage._thread.join(timeout=2.0)  # type: ignore[union-attr]
    assert dead_storage.is_alive() is False
    assert dead_storage.flush() is False
    with pytest.raises(RuntimeError, match="dead"):
        dead_storage.run_transaction(lambda conn: None)

    # 3. Transaction timeout before execution cancels safely and never commits late
    tx_db = tmp_path / "timeout_safety.db"
    st = StorageManager(tx_db)
    st.start()
    gate = threading.Event()
    try:
        def _blocker(conn: sqlite3.Connection) -> None:
            gate.wait(timeout=2.0)

        blocker_thread = threading.Thread(target=lambda: st.run_transaction(_blocker, timeout=5.0))
        blocker_thread.start()
        time.sleep(0.05)  # blocker is now actively inside writer loop

        committed_marker: list[bool] = []
        with pytest.raises(TransactionTimeoutError) as exc_info:
            st.run_transaction(
                lambda conn: (
                    conn.execute("INSERT INTO labels (session_id, start_ts, end_ts, label, notes) VALUES ('t', 1, 2, 'healthy', '')"),
                    committed_marker.append(True),
                ),
                timeout=0.05,
            )
        assert exc_info.value.outcome == "cancelled"
        gate.set()
        blocker_thread.join(timeout=2.0)
        assert st.flush() is True
        assert committed_marker == []
        assert st.query("SELECT COUNT(*) FROM labels")[0][0] == 0

        # 4. Transaction timeout during execution requests rollback (aborted) and commits zero rows
        gate2 = threading.Event()
        with pytest.raises(TransactionTimeoutError) as exc_exec:
            def _slow_write(conn: sqlite3.Connection) -> None:
                conn.execute("INSERT INTO labels (session_id, start_ts, end_ts, label, notes) VALUES ('t', 1, 2, 'healthy', '')")
                gate2.wait(timeout=1.0)
            st.run_transaction(_slow_write, timeout=0.05)
        assert exc_exec.value.outcome == "aborted"
        gate2.set()
        assert st.flush() is True
        assert st.query("SELECT COUNT(*) FROM labels")[0][0] == 0
    finally:
        gate.set()
        st.stop()


def test_import_csv_label_conflicts_strict_rollback_normal_reporting_and_ml_exclusions(tmp_path) -> None:
    cfg = load_config()
    db_path = tmp_path / "conflicts_ml.db"

    csv_base = tmp_path / "base.csv"
    rows_base = [
        _make_row(0, 1000.0, "unlabeled"),
        _make_row(1, 1002.5, "healthy"),
        _make_row(2, 1005.0, "transition"),
        _make_row(3, 1007.5, "healthy"),
        _make_row(4, 1008.0, "rain_wet", buffered="True"),
    ]
    _write_csv(csv_base, rows_base)
    res1 = import_csv_file(csv_base, cfg, db_path=db_path)
    assert res1["inserted_telemetry"] == 5  # all valid telemetry kept for historical inspection
    assert res1["excluded_unlabeled"] == 1
    assert res1["excluded_transition"] == 1
    assert res1["excluded_buffered"] == 1
    assert res1["inserted_labels"] == 2  # rows 1 & 3 split by transition row 2 (buffered excluded)

    st = StorageManager(db_path)
    st.start()
    try:
        lbls = [(r["start_ts"], r["end_ts"], r["label"]) for r in st.query("SELECT start_ts, end_ts, label FROM labels ORDER BY start_ts")]
        assert lbls == [(1002.5, 1002.5, "healthy"), (1007.5, 1007.5, "healthy")]
    finally:
        st.stop()

    # Conflicting overlap CSV: new row 5 telemetry + conflicting label 'rain_wet' over [1002.5, 1003.5]
    csv_conf = tmp_path / "conflict.csv"
    _write_csv(csv_conf, [_make_row(5, 1002.5, "rain_wet")])

    # strict=True rolls back ALL telemetry & label inserts on conflicting label overlap
    with pytest.raises(CsvImportError) as exc_conf:
        import_csv_file(csv_conf, cfg, db_path=db_path, strict=True)
    assert exc_conf.value.error_type == "conflicting_label_overlap"
    st_check = StorageManager(db_path)
    st_check.start()
    try:
        assert st_check.query("SELECT COUNT(*) FROM telemetry")[0][0] == 5
    finally:
        st_check.stop()

    # Normal mode keeps conflicting_label_overlaps separate from skipped_invalid (telemetry errors)
    res_norm = import_csv_file(csv_conf, cfg, db_path=db_path, strict=False)
    assert res_norm["skipped_invalid"] == 0
    assert res_norm["conflicting_label_overlaps"] == 1
    assert len(res_norm["label_conflicts"]) == 1
    assert res_norm["label_conflicts"][0]["existing_label"] == "healthy"

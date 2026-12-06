"""Pytest suite for Phase 1 session tools (temp dirs and in-test fixtures only)."""

from __future__ import annotations

import csv
import hashlib
import json
import queue
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock
import urllib.error

import pytest

from tools.export_baseline import export_baseline_for_session
from tools.make_manifest import MANIFEST_COLUMNS, build_manifest
from tools.session_check import EXPECTED_COLUMNS, check_session
from tools.session_runner import (
    DEFAULT_PROTOCOL_PATH,
    FileLineSource,
    SafeSessionRecorder,
    SerialSource,
    is_within_baseline,
    load_protocol,
    run_protocol,
)


def _make_row(
    seq: int,
    recv_ts: float,
    label: str = "healthy",
    mode: str = "normal",
    rain_raw: int | str = 4095,
    soil_raw: int | str = 3200,
    water_raw: int | str = 500,
    mq2_raw: int | str = 1200,
    ok_rain: bool = True,
    ok_mpu: bool = False,
    tilt_x: float | str = "",
    uptime_ms: int | None = None,
    buffered: str = "",
    session_id: str = "120000",
) -> dict[str, object]:
    return {
        "schema_version": 1,
        "node_id": "pillar1",
        "seq": seq,
        "ts": int(recv_ts),
        "uptime_ms": uptime_ms if uptime_ms is not None else seq * 1000,
        "rain_raw": rain_raw,
        "soil_raw": soil_raw,
        "water_raw": water_raw,
        "mq2_raw": mq2_raw,
        "temp_c": 26.5,
        "humidity": 55.0,
        "tilt_x_deg": tilt_x,
        "tilt_y_deg": "" if not ok_mpu else 0.0,
        "vib_g": "" if not ok_mpu else 0.01,
        "piezo_peak": "",
        "piezo_bursts": "",
        "ok_rain": ok_rain,
        "ok_soil": True,
        "ok_water": True,
        "ok_mq2": True,
        "ok_dht": True,
        "ok_mpu": ok_mpu,
        "ok_piezo": False,
        "mode": mode,
        "local_alert": False,
        "fw": "0.1.0",
        "buffered": buffered,
        "rssi_dbm": -58,
        "free_heap": 180000,
        "boot_count": 1,
        "label": label,
        "session_id": session_id,
        "recv_ts": f"{recv_ts:.3f}",
        "recv_iso": "2026-12-06T12:00:00.000+00:00",
    }


def _write_csv(path: Path, rows: list[dict[str, object]], columns: list[str] | None = None) -> Path:
    cols = columns or EXPECTED_COLUMNS
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})
    return path


def _packet_json(
    seq: int,
    rain_raw: int = 4095,
    ok_mq2: bool = True,
    ok_mpu: bool = False,
) -> str:
    pkt = {
        "schema_version": 1,
        "node_id": "pillar1",
        "seq": seq,
        "ts": 1796550000 + seq,
        "uptime_ms": (seq + 1) * 1000,
        "rain_raw": rain_raw,
        "soil_raw": 3200,
        "water_raw": 500,
        "mq2_raw": 1200 if ok_mq2 else None,
        "temp_c": 26.5,
        "humidity": 55.0,
        "tilt_x_deg": 0.1 if ok_mpu else None,
        "tilt_y_deg": 0.0 if ok_mpu else None,
        "vib_g": 0.01 if ok_mpu else None,
        "piezo_peak": None,
        "piezo_bursts": None,
        "ok": {
            "rain": True,
            "soil": True,
            "water": True,
            "mq2": ok_mq2,
            "dht": True,
            "mpu": ok_mpu,
            "piezo": False,
        },
        "mode": "normal",
        "local_alert": False,
        "fw": "0.1.0",
    }
    return json.dumps(pkt) + "\n"


# --- session_check.py tests ---


def test_session_check_pass_and_recovery_label(tmp_path: Path) -> None:
    t0 = 1796550000.0
    rows = [_make_row(i, t0 + i, label="rain_dry" if i < 5 else "rain_wet_recovery") for i in range(10)]
    csv_path = _write_csv(tmp_path / "good.csv", rows)

    res = check_session(csv_path)
    assert res["verdict"] == "PASS"
    assert res["columns_match"] is True
    assert res["rows"] == 10
    assert res["median_interval_s"] == 1.0
    assert res["biggest_gap_s"] == 1.0
    assert "rain_wet_recovery" in res["labels"]
    assert "rain_raw" in res["constant_columns"]


def test_session_check_fails_on_column_mismatch(tmp_path: Path) -> None:
    bad_cols = [c if c != "ok_mpu" else "ok_imu" for c in EXPECTED_COLUMNS]
    rows = [_make_row(0, 1796550000.0)]
    csv_path = _write_csv(tmp_path / "bad_cols.csv", rows, columns=bad_cols)

    res = check_session(csv_path)
    assert res["verdict"] == "FAIL"
    assert res["columns_match"] is False


def test_session_check_fails_on_gap_in_normal_mode(tmp_path: Path) -> None:
    t0 = 1796550000.0
    rows = [_make_row(0, t0), _make_row(1, t0 + 1.0), _make_row(2, t0 + 8.5)]
    csv_path = _write_csv(tmp_path / "gap.csv", rows)

    res = check_session(csv_path)
    assert res["verdict"] == "FAIL"
    assert res["biggest_gap_s"] == 7.5
    assert any("gap" in r.lower() for r in res["fail_reasons"])


def test_session_check_fails_on_ok_true_with_null_and_unknown_label(tmp_path: Path) -> None:
    t0 = 1796550000.0
    rows = [
        _make_row(0, t0, rain_raw="", ok_rain=True, label="made_up_label"),
        _make_row(1, t0 + 1.0, rain_raw=4000, ok_rain=True, label="healthy"),
    ]
    csv_path = _write_csv(tmp_path / "null_and_label.csv", rows)

    res = check_session(csv_path)
    assert res["verdict"] == "FAIL"
    assert any("ok_rain=True" in r for r in res["fail_reasons"])
    assert any("Unknown label" in r for r in res["fail_reasons"])


def test_session_check_warns_on_late_label_and_reboot(tmp_path: Path) -> None:
    t0 = 1796550000.0
    rows = []
    # 10 steady baseline rows with tiny +/-2 jitter so MAD is small (>0)
    for i in range(10):
        val = 3000 + (i % 3)
        rows.append(_make_row(i, t0 + i, label="rain_dry", rain_raw=val, uptime_ms=(i + 1) * 1000))
    # Label changes at i=10, then huge jump 2 s later at i=12 (< 5 s!) plus seq/uptime reset at i=13
    rows.append(_make_row(10, t0 + 10.0, label="rain_wet", rain_raw=3001, uptime_ms=11000))
    rows.append(_make_row(11, t0 + 11.0, label="rain_wet", rain_raw=3000, uptime_ms=12000))
    rows.append(_make_row(12, t0 + 12.0, label="rain_wet", rain_raw=1200, uptime_ms=13000))
    rows.append(_make_row(1, t0 + 13.0, label="rain_wet", rain_raw=1202, uptime_ms=1000))

    csv_path = _write_csv(tmp_path / "warn.csv", rows)
    res = check_session(csv_path)
    assert res["verdict"] == "WARN"
    assert len(res["sudden_jumps"]) >= 1
    assert len(res["late_label_warnings"]) >= 1
    assert len(res["seq_non_monotonic"]) == 1
    assert len(res["uptime_non_monotonic"]) == 1


# --- session_protocol.yaml & session_runner.py tests ---


def test_protocol_yaml_has_required_steps_and_defaults() -> None:
    defaults, steps = load_protocol(DEFAULT_PROTOCOL_PATH)
    assert defaults["stimulus_s"] == 60
    assert defaults["recovery_max_s"] == 180
    names = {s["name"] for s in steps}
    expected = {
        "healthy",
        "rain_dry",
        "rain_wet",
        "soil_air",
        "soil_dry",
        "soil_moist",
        "water_0",
        "water_low",
        "water_high",
        "wifi_off",
        "load_switch",
        "gas_clean",
        "gas_test",
        "tilt_0p5",
        "tilt_1",
        "tilt_2",
        "tilt_5",
        "tap_test",
        "shake",
    }
    assert expected.issubset(names)
    healthy = next(s for s in steps if s["name"] == "healthy")
    assert healthy["stimulus_s"] >= 1800


def test_serial_source_sets_dtr_rts_false_once(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []

    class FakeSerial:
        def __init__(self) -> None:
            self.port = None
            self.baudrate = None
            self.timeout = None
            self.dsrdtr = True
            self.rtscts = True
            self._dtr = True
            self._rts = True
            self.is_open = False

        def open(self) -> None:
            self.is_open = True
            events.append("open")

        @property
        def dtr(self) -> bool:
            return self._dtr

        @dtr.setter
        def dtr(self, v: bool) -> None:
            self._dtr = v
            events.append(f"dtr={v}")

        @property
        def rts(self) -> bool:
            return self._rts

        @rts.setter
        def rts(self, v: bool) -> None:
            self._rts = v
            events.append(f"rts={v}")

        def readline(self) -> bytes:
            return b""

        def close(self) -> None:
            self.is_open = False
            events.append("close")

    monkeypatch.setattr("tools.session_runner.serial.Serial", FakeSerial)
    src = SerialSource("COM9", 115200)
    src.close()
    assert events == ["open", "dtr=False", "rts=False", "close"]


def test_safe_session_recorder_never_overwrites_existing(tmp_path: Path) -> None:
    rec = SafeSessionRecorder(tmp_path, operator="Atharva", mode="file:test", initial_label="healthy", session_id="s1")
    rec.process_line(_packet_json(0))
    rec.close()
    with pytest.raises(FileExistsError):
        SafeSessionRecorder(tmp_path, operator="Atharva", mode="file:test", initial_label="healthy", session_id="s1")


def test_runner_safety_refusals_and_redo_creates_aborted_file(tmp_path: Path) -> None:
    # Live packets have ok_mq2=False and ok_mpu=False
    packets = [_packet_json(i, ok_mq2=False, ok_mpu=False) for i in range(250)]
    source = FileLineSource(packets, delay_s=0.005)

    steps = [
        {
            "name": "gas_test",
            "label": "gas_test",
            "instruction": "gas",
            "sensors": ["mq2"],
            "requires_ok": ["mq2"],
            "safety_confirm": "gas",
            "stimulus_s": 0.1,
            "recovery_max_s": 0,
        },
        {
            "name": "tilt_1",
            "label": "tilt_1",
            "instruction": "tilt",
            "sensors": ["mpu"],
            "requires_ok": ["mpu"],
            "stimulus_s": 0.1,
            "recovery_max_s": 0,
        },
        {
            "name": "rain_wet",
            "label": "rain_wet",
            "instruction": "spray",
            "sensors": ["rain"],
            "pre_wait_s": 0.05,
            "stimulus_s": 0.05,
            "recovery_max_s": 0.1,
            "settle_window_s": 0.05,
            "settle_hold_s": 0.05,
            "watch_columns": ["rain_raw"],
        },
    ]

    # Responses: gas READY -> refused automatically; tilt READY -> refused automatically;
    # rain READY -> DONE ('r' to redo) -> READY -> DONE (Enter to save)
    prompts = iter(["", "", "", "r", "", ""])
    logs: list[str] = []

    res = run_protocol(
        source=source,
        defaults={"pre_wait_s": 0.05, "stimulus_s": 0.05, "recovery_max_s": 0.1},
        steps=steps,
        out_dir=tmp_path,
        operator="Atharva",
        mode="file:fixture",
        prompt_fn=lambda _: next(prompts, ""),
        out_fn=logs.append,
    )

    assert "gas_test" in res["skipped"]
    assert "tilt_1" in res["skipped"]
    assert len(res["sessions"]) == 1
    assert any("_aborted" in a["csv"] for a in res["aborted"])
    assert any("NOW apply rain_wet" in line for line in logs)
    assert any("rain_wet_recovery" in line for line in logs)

    saved_meta = json.loads(Path(res["sessions"][0]["json"]).read_text(encoding="utf-8"))
    assert saved_meta["operator"] == "Atharva"
    assert saved_meta["data_source"] == "real"
    assert res["sessions"][0]["rows"] >= 1
    labels_recorded = [c["label"] for c in saved_meta["label_changes"]]
    assert labels_recorded == ["rain_wet", "rain_wet_recovery"]
    assert "mpu" in saved_meta["sensors_missing"]
    assert "mq2" in saved_meta["sensors_missing"]


def test_runner_gas_requires_exact_yes_even_when_ok_mq2_true(tmp_path: Path) -> None:
    packets = [_packet_json(i, ok_mq2=True, ok_mpu=True) for i in range(150)]
    source = FileLineSource(packets, delay_s=0.005)
    steps = [
        {
            "name": "gas_test",
            "label": "gas_test",
            "instruction": "gas",
            "sensors": ["mq2"],
            "requires_ok": ["mq2"],
            "safety_confirm": "gas",
            "stimulus_s": 0.05,
            "recovery_max_s": 0,
        },
        {
            "name": "gas_clean",
            "label": "gas_clean",
            "instruction": "clean",
            "sensors": ["mq2"],
            "requires_ok": ["mq2"],
            "safety_confirm": "gas",
            "stimulus_s": 0.05,
            "recovery_max_s": 0,
        },
    ]
    # gas_test: Enter (ready), "no" (refused); gas_clean: Enter (ready), "YES" (accepted), Enter (done)
    prompts = iter(["", "no", "", "YES", ""])
    res = run_protocol(
        source=source,
        defaults={"pre_wait_s": 0.03, "stimulus_s": 0.05, "recovery_max_s": 0},
        steps=steps,
        out_dir=tmp_path,
        operator="Atharva",
        mode="file:fixture",
        prompt_fn=lambda _: next(prompts, ""),
        out_fn=lambda _: None,
    )
    assert "gas_test" in res["skipped"]
    assert len(res["sessions"]) == 1
    assert res["sessions"][0]["step"] == "gas_clean"


def test_is_within_baseline_helper() -> None:
    assert is_within_baseline([100.0, 102.0, 98.0, 100.0], [101.0, 99.0], mad_k=3.0) is True
    assert is_within_baseline([100.0, 102.0, 98.0, 100.0], [150.0, 155.0], mad_k=3.0) is False


# --- make_manifest.py tests ---


def test_make_manifest_and_readiness(tmp_path: Path) -> None:
    t0 = 1796550000.0
    # One 31-minute healthy session (sampled every 60s? No, keep dt<=5s so it passes: use 400 rows at 5s -> 33.3 min)
    h_rows = [_make_row(i, t0 + i * 5.0, label="healthy", ok_mpu=False) for i in range(400)]
    h_csv = _write_csv(tmp_path / "2026-12-06_100000.csv", h_rows)
    (tmp_path / "2026-12-06_100000.json").write_text(
        json.dumps(
            {
                "session_id": "100000",
                "date": "2026-12-06",
                "operator": "Atharva",
                "sensors_missing": ["mpu"],
                "data_source": "real",
            }
        ),
        encoding="utf-8",
    )

    # An aborted file that must be ignored
    _write_csv(tmp_path / "2026-12-06_100000_aborted.csv", h_rows[:5])

    rows, readiness = build_manifest(tmp_path)
    assert len(rows) == 1
    assert rows[0]["file"] == h_csv.name
    assert rows[0]["session_check_verdict"] == "PASS"
    assert rows[0]["sha256"] == hashlib.sha256(h_csv.read_bytes()).hexdigest()
    assert rows[0]["data_source"] == "real"

    with (tmp_path / "MANIFEST.csv").open("r", encoding="utf-8") as f:
        header = next(csv.reader(f))
    assert header == MANIFEST_COLUMNS
    assert "Qualifying `healthy` 30+ min sessions: **1 / 3**" in readiness
    assert "tilt_0p5" in readiness and "BLOCKED" in readiness


# --- export_baseline.py tests ---


def test_export_baseline_saves_when_200_and_writes_nothing_on_404(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = {"node_id": "pillar1", "baseline_id": "b-1", "rain_med": 4095.0}

    class FakeResp:
        status = 200

        def __init__(self, data: bytes) -> None:
            self._buf = BytesIO(data)

        def read(self) -> bytes:
            return self._buf.read()

        def __enter__(self) -> "FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            pass

    monkeypatch.setattr(
        "tools.export_baseline.urllib.request.urlopen",
        lambda req, timeout=3.0: FakeResp(json.dumps(body).encode("utf-8")),
    )
    sess = tmp_path / "2026-12-06_120000.csv"
    out = export_baseline_for_session(sess, base_url="http://127.0.0.1:8000")
    assert out == tmp_path / "2026-12-06_120000_baseline.json"
    assert json.loads(out.read_text(encoding="utf-8"))["baseline_id"] == "b-1"

    def raise_404(req: object, timeout: float = 3.0) -> None:
        raise urllib.error.HTTPError(
            url="http://127.0.0.1:8000/api/baseline",
            code=404,
            msg="Not Found",
            hdrs=MagicMock(),
            fp=None,
        )

    monkeypatch.setattr("tools.export_baseline.urllib.request.urlopen", raise_404)
    sess2 = tmp_path / "2026-12-06_130000.csv"
    assert export_baseline_for_session(sess2, base_url="http://127.0.0.1:8000") is None
    assert not (tmp_path / "2026-12-06_130000_baseline.json").exists()

    def raise_conn(req: object, timeout: float = 3.0) -> None:
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr("tools.export_baseline.urllib.request.urlopen", raise_conn)
    sess3 = tmp_path / "2026-12-06_140000.csv"
    assert export_baseline_for_session(sess3, base_url="http://127.0.0.1:8000") is None
    assert not (tmp_path / "2026-12-06_140000_baseline.json").exists()

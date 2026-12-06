"""Tests for B8: alert hook on level changes only, off-thread execution, and DB storage."""

from __future__ import annotations

import json
import sys
import threading
import types
from dataclasses import replace

from fastapi.testclient import TestClient

from backend.app.alert_hook import AlertHook, resolve_notify_fn
from backend.app.config import load_config
from backend.app.main import create_app
from backend.app.risk_engine import RiskPipeline
from backend.app.storage import StorageManager

ALL_OK = {k: "ok" for k in ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo", "laser")}


def _baseline(cfg) -> dict:
    base = json.loads((cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8"))
    base["sensors"]["piezo_peak"] = {"median": 120.0, "mad": 50.0}
    base["sensors"]["laser"] = {"median": 0.0, "mad": 0.05}
    return base


def _packet(**overrides) -> dict:
    pkt = {
        "ts": 1000, "uptime_ms": 300_000,
        "rain_raw": 3100, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500,
        "temp_c": 28.4, "humidity": 55.2, "tilt_x_deg": 0.02, "tilt_y_deg": -0.03,
        "vib_g": 0.004, "piezo_peak": 120, "piezo_bursts": 0,
        "ok": {k: True for k in ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo")},
    }
    pkt.update(overrides)
    return pkt


def test_critical_triggers_exactly_one_notify_and_flapping_does_not_spam(tmp_path) -> None:
    cfg = replace(load_config(), db_path=tmp_path / "b8.db")
    base = _baseline(cfg)
    calls: list[tuple[str, str, str]] = []

    def _fake_notify(level: str, title: str, details: str) -> dict:
        calls.append((level, title, details))
        return {"telegram": {"ok": True, "detail": "ok"}, "email": {"ok": None, "detail": "disabled"}, "sms": {"ok": None, "detail": "disabled"}}

    app = create_app(config=cfg, clock=lambda: 5000.0, start_mqtt=False)
    hook = AlertHook(app.state.storage, notify_fn=_fake_notify, clock=lambda: 5000.0)
    app.state.mqtt_client.risk_pipeline.on_result = hook.on_risk_result

    with TestClient(app) as client:
        pipe = app.state.mqtt_client.risk_pipeline
        # Flapping around cut-off 25 stays Safe -> 0 notify calls
        mod_pkt = _packet(tilt_x_deg=0.25, vib_g=0.05, rain_raw=2600, soil_raw=2150)
        for pkt in (_packet(), mod_pkt, mod_pkt, _packet(), mod_pkt, mod_pkt):
            pipe.on_live_telemetry(pkt, ALL_OK, base)
        hook.flush()
        assert len(calls) == 0

        # 3+ packets into Critical -> exactly ONE notify call
        crit_pkt = _packet(vib_g=0.35, tilt_x_deg=0.8)
        for _ in range(5):
            pipe.on_live_telemetry(crit_pkt, ALL_OK, base)
        hook.flush()
        assert len(calls) == 1
        assert calls[0][0] == "Critical"

        assert app.state.storage.flush() is True
        alerts = client.get("/api/alerts?limit=10").json()["alerts"]
        assert len(alerts) == 1 and alerts[0]["level"] == "Critical"
        hook.close()


def test_slow_or_failing_notify_never_blocks_or_crashes_pipeline(tmp_path) -> None:
    cfg = replace(load_config(), db_path=tmp_path / "b8_err.db")
    base = _baseline(cfg)
    storage = StorageManager(cfg.db_path)
    storage.start()
    gate = threading.Event()
    try:
        def _failing_slow_notify(level: str, title: str, details: str) -> dict:
            gate.wait(timeout=2.0)
            raise RuntimeError("SMTP down")

        hook = AlertHook(storage, notify_fn=_failing_slow_notify, clock=lambda: 6000.0)
        pipe = RiskPipeline(storage, "pillar1", cfg.risk, on_result=hook.on_risk_result)
        # Must return immediately even though gate is not set yet
        res = pipe.on_live_telemetry(_packet(vib_g=0.35, tilt_x_deg=0.8), ALL_OK, base)
        assert res["level"] == "Critical"
        gate.set()
        hook.flush()
        assert storage.flush() is True
        rows = storage.query("SELECT level, channels_json FROM alerts")
        assert len(rows) == 1 and json.loads(rows[0]["channels_json"])["telegram"]["ok"] is False
        hook.close()
    finally:
        storage.stop()


def test_resolve_notify_switches_automatically_when_alerts_module_exists(monkeypatch) -> None:
    def _real_notify(level: str, title: str, details: str) -> dict:
        return {"telegram": {"ok": True, "detail": "real"}}

    fake_mod = types.ModuleType("alerts")
    fake_mod.notify = _real_notify  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "alerts", fake_mod)
    assert resolve_notify_fn() is _real_notify

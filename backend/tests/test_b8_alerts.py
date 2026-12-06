"""Tests for B8: alert hook transitions, recovery, restart persistence, timeouts, and failures."""

from __future__ import annotations

import json
import sys
import threading
import types
from dataclasses import replace

import pytest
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
        mod_pkt = _packet(tilt_x_deg=0.25, vib_g=0.05, rain_raw=2600, soil_raw=2150)
        for pkt in (_packet(), mod_pkt, mod_pkt, _packet(), mod_pkt, mod_pkt):
            pipe.on_live_telemetry(pkt, ALL_OK, base)
        hook.flush()
        assert len(calls) == 0

        crit_pkt = _packet(vib_g=0.35, tilt_x_deg=0.8)
        for _ in range(5):
            pipe.on_live_telemetry(crit_pkt, ALL_OK, base)
        hook.flush()
        assert len(calls) == 1 and calls[0][0] == "Critical"

        assert app.state.storage.flush() is True
        alerts = client.get("/api/alerts?limit=10").json()["alerts"]
        assert len(alerts) == 1 and alerts[0]["level"] == "Critical"
        hook.close()


def test_severity_increase_downgrade_recovery_and_restart_dedup(tmp_path) -> None:
    storage = StorageManager(tmp_path / "b8_trans.db")
    storage.start()
    calls: list[tuple[str, str]] = []

    def _notify(level: str, title: str, details: str) -> dict:
        calls.append((level, title))
        return {"telegram": {"ok": True, "detail": "ok"}}

    try:
        hook1 = AlertHook(storage, notify_fn=_notify, clock=lambda: 1000.0)
        assert hook1.status_report()["mode"] == "enabled"

        hook1.on_risk_result({"level": "Safe", "risk_index": 2.0})
        hook1.on_risk_result({"level": "High", "risk_index": 60.0, "rules_fired": []})
        hook1.on_risk_result({"level": "Critical", "risk_index": 85.0, "rules_fired": []})
        hook1.on_risk_result({"level": "High", "risk_index": 55.0, "rules_fired": []})
        hook1.on_risk_result({"level": "Safe", "risk_index": 5.0, "rules_fired": []})
        hook1.flush()
        assert [c[0] for c in calls] == ["High", "Critical", "High", "Safe"]
        assert "Downgraded" in calls[2][1] and "Recovered" in calls[3][1]
        hook1.close()

        # Put Critical in DB, restart AlertHook -> repeated Critical must be suppressed
        hook2 = AlertHook(storage, notify_fn=_notify, clock=lambda: 2000.0)
        hook2.on_risk_result({"level": "Critical", "risk_index": 85.0, "rules_fired": []})
        assert storage.flush() is True
        hook2.flush()
        hook2.close()

        calls.clear()
        hook3 = AlertHook(storage, notify_fn=_notify, clock=lambda: 3000.0)
        hook3.on_risk_result({"level": "Critical", "risk_index": 86.0, "rules_fired": []})
        hook3.flush()
        assert calls == []  # restored Critical state suppresses duplicate after restart
        hook3.close()
    finally:
        storage.stop()


def test_provider_timeout_and_exception_do_not_block_or_stall_shutdown(tmp_path) -> None:
    cfg = replace(load_config(), db_path=tmp_path / "b8_err.db")
    base = _baseline(cfg)
    storage = StorageManager(cfg.db_path)
    storage.start()
    gate = threading.Event()
    try:
        def _timeout_notify(level: str, title: str, details: str) -> dict:
            gate.wait(timeout=2.0)
            return {"telegram": {"ok": True, "detail": "late"}}

        hook = AlertHook(storage, notify_fn=_timeout_notify, clock=lambda: 6000.0, provider_timeout_s=0.05, shutdown_wait_s=0.1)
        pipe = RiskPipeline(storage, "pillar1", cfg.risk, on_result=hook.on_risk_result)
        res = pipe.on_live_telemetry(_packet(vib_g=0.35, tilt_x_deg=0.8), ALL_OK, base)
        assert res["level"] == "Critical"
        hook.flush()
        assert hook.status_report()["mode"] == "failing"
        assert storage.flush() is True
        rows = storage.query("SELECT level, channels_json FROM alerts")
        assert len(rows) == 1 and "timeout" in json.loads(rows[0]["channels_json"])["telegram"]["detail"]
        hook.close()

        def _boom_notify(level: str, title: str, details: str) -> dict:
            raise RuntimeError("SMTP down")

        hook_err = AlertHook(storage, notify_fn=_boom_notify, clock=lambda: 7000.0)
        hook_err.on_risk_result({"level": "High", "risk_index": 60.0, "rules_fired": []})
        hook_err.flush()
        assert hook_err.status_report()["mode"] == "failing"
        hook_err.close()

        disabled_hook = AlertHook(storage, enabled=False)
        assert disabled_hook.status_report()["mode"] == "disabled"
        disabled_hook.close()
    finally:
        gate.set()
        storage.stop()


def test_resolve_notify_switches_automatically_when_alerts_module_exists(monkeypatch) -> None:
    def _real_notify(level: str, title: str, details: str) -> dict:
        return {"telegram": {"ok": True, "detail": "real"}}

    fake_mod = types.ModuleType("alerts")
    fake_mod.notify = _real_notify  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "alerts", fake_mod)
    assert resolve_notify_fn() is _real_notify


def test_real_alerts_notify_channel_failures_report_failing_and_cooldown_does_not(tmp_path, monkeypatch) -> None:
    alerts_notify = pytest.importorskip("alerts.notify")
    alerts_notify.reset_cooldown()
    cfg = replace(load_config(), db_path=tmp_path / "b8_real.db")
    storage = StorageManager(cfg.db_path)
    storage.start()
    try:
        # Missing credentials in alerts.notify returns ok=False without raising; AlertHook surfaces failing.
        monkeypatch.setattr(alerts_notify, "load_dotenv", lambda: False)
        for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "EMAIL_ADDRESS", "EMAIL_APP_PASSWORD", "EMAIL_TO"):
            monkeypatch.delenv(key, raising=False)

        hook = AlertHook(storage, clock=lambda: 8000.0)
        assert hook.status_report()["mode"] == "enabled"
        hook.on_risk_result({"level": "Critical", "risk_index": 90.0, "rules_fired": []})
        hook.flush()
        status = hook.status_report()
        assert status["mode"] == "failing"
        assert "ValueError" in str(status["last_error"])

        # Cooldown skip returned cleanly by alerts.notify stays enabled once succeeded.
        hook._notify = lambda lvl, title, details: {
            "telegram": {"ok": False, "detail": "skipped for cooldown (110s remaining)"},
            "email": {"ok": False, "detail": "skipped for cooldown (110s remaining)"},
            "sms": {"ok": None, "detail": "disabled"},
        }
        hook.on_risk_result({"level": "High", "risk_index": 65.0, "rules_fired": []})
        hook.flush()
        assert hook.status_report()["mode"] == "enabled"
        hook.close()
    finally:
        alerts_notify.reset_cooldown()
        storage.stop()

"""Tests for B7b: fake_device, POST /api/cmd, auth, restart IDs, publish failure, late ack, laser-off, real MQTT."""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import paho.mqtt.client as mqtt
import pytest
from fastapi.testclient import TestClient

from backend.app.config import load_config
from backend.app.main import create_app
from backend.tests.fake_device import FakeDevice

AUTH_HEADERS = {"Authorization": "Bearer test-cmd-secret"}


class FakeClock:
    def __init__(self, initial: float = 1_796_432_500.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _cfg_with_auth(tmp_path: Path, name: str = "b7b.db"):
    base_cfg = load_config()
    return replace(
        base_cfg,
        db_path=tmp_path / name,
        commands=replace(base_cfg.commands, auth_token="test-cmd-secret"),
    )


def _wire_fake_device(app, device: FakeDevice):
    published: list[dict] = []
    mqtt_client = app.state.mqtt_client
    mqtt_client._connected = True

    def _fake_publish(topic: str, payload: str, qos: int = 0, retain: bool = False):
        published.append({"topic": topic, "payload": payload, "qos": qos, "retain": retain})
        ack_bytes = device.handle_command_bytes(payload.encode("utf-8"))
        if ack_bytes is not None:
            app.state.command_manager.on_ack(ack_bytes)
        return SimpleNamespace(rc=mqtt.MQTT_ERR_SUCCESS)

    mqtt_client.client.publish = _fake_publish
    return published


def test_all_four_commands_against_fake_device_and_db_storage(tmp_path) -> None:
    clock = FakeClock()
    cfg = _cfg_with_auth(tmp_path)
    device = FakeDevice()
    app = create_app(config=cfg, clock=clock, start_mqtt=False, wait_fn=lambda ev, t: ev.is_set())

    with TestClient(app) as client:
        published = _wire_fake_device(app, device)
        bodies = [
            {"cmd": "rebaseline", "token": "CONFIRM"},
            {"cmd": "mode", "value": "earthquake"},
            {"cmd": "buzzer_test"},
            {"cmd": "laser", "value": True},
        ]
        for idx, body in enumerate(bodies):
            resp = client.post("/api/cmd", json=body, headers=AUTH_HEADERS)
            assert resp.status_code == 200
            data = resp.json()
            assert data["id"] == f"c-{101 + idx}"
            assert data["sent"] is True and data["timeout"] is False
            assert data["ack"]["id"] == data["id"] and data["ack"]["ok"] is True

        assert all(p["qos"] == 1 and p["retain"] is False for p in published)
        assert app.state.storage.flush() is True
        rows = app.state.storage.query("SELECT cmd_json, ack_json FROM commands ORDER BY id")
        assert len(rows) == 4
        assert json.loads(rows[0]["cmd_json"])["id"] == "c-101"
        assert json.loads(rows[0]["ack_json"])["ok"] is True


def test_command_id_persists_across_backend_restarts(tmp_path) -> None:
    cfg = _cfg_with_auth(tmp_path, "restart.db")
    dev = FakeDevice()
    app1 = create_app(config=cfg, clock=FakeClock(), start_mqtt=False, wait_fn=lambda ev, t: ev.is_set())
    with TestClient(app1) as c1:
        _wire_fake_device(app1, dev)
        assert c1.post("/api/cmd", json={"cmd": "buzzer_test"}).json()["id"] == "c-101"
        assert c1.post("/api/cmd", json={"cmd": "mode", "value": "normal"}, headers=AUTH_HEADERS).json()["id"] == "c-102"
        assert app1.state.storage.flush() is True

    # Restart backend on same SQLite DB -> must continue at c-103, never reuse c-101
    app2 = create_app(config=cfg, clock=FakeClock(), start_mqtt=False, wait_fn=lambda ev, t: ev.is_set())
    with TestClient(app2) as c2:
        _wire_fake_device(app2, dev)
        assert c2.post("/api/cmd", json={"cmd": "buzzer_test"}).json()["id"] == "c-103"


def test_auth_enforced_on_protected_commands(tmp_path) -> None:
    cfg = _cfg_with_auth(tmp_path, "auth.db")
    app = create_app(config=cfg, start_mqtt=False, wait_fn=lambda ev, t: ev.is_set())
    with TestClient(app) as client:
        _wire_fake_device(app, FakeDevice())
        for body in (
            {"cmd": "rebaseline", "token": "CONFIRM"},
            {"cmd": "mode", "value": "earthquake"},
            {"cmd": "laser", "value": True},
        ):
            assert client.post("/api/cmd", json=body).status_code == 401
            assert client.post("/api/cmd", json=body, headers={"X-API-Key": "wrong"}).status_code == 403
            assert client.post("/api/cmd", json=body, headers={"X-API-Key": "test-cmd-secret"}).status_code == 200


def test_publish_failure_returns_sent_false(tmp_path) -> None:
    cfg = _cfg_with_auth(tmp_path, "pubfail.db")
    app = create_app(config=cfg, start_mqtt=False, wait_fn=lambda ev, t: False)
    with TestClient(app) as client:
        app.state.mqtt_client._connected = True
        app.state.mqtt_client.client.publish = lambda *a, **kw: SimpleNamespace(rc=mqtt.MQTT_ERR_NO_CONN)
        resp = client.post("/api/cmd", json={"cmd": "buzzer_test"})
        assert resp.status_code == 200
        assert resp.json() == {"id": "c-101", "sent": False, "timeout": False, "ack": None}


def test_silent_device_timeout_retry_and_late_ack_updates_db(tmp_path) -> None:
    clock = FakeClock()
    cfg = _cfg_with_auth(tmp_path, "late.db")
    device = FakeDevice(silent=True)
    waits: list[float] = []

    def _timeout_wait(ev, timeout_s: float) -> bool:
        waits.append(timeout_s)
        clock.advance(timeout_s)
        return False

    app = create_app(config=cfg, clock=clock, start_mqtt=False, wait_fn=_timeout_wait)
    with TestClient(app) as client:
        published = _wire_fake_device(app, device)
        resp = client.post("/api/cmd", json={"cmd": "mode", "value": "normal"}, headers=AUTH_HEADERS)
        assert resp.status_code == 200
        assert resp.json() == {"id": "c-101", "sent": True, "timeout": True, "ack": None}
        assert len(published) == 2 and waits == [5.0, 5.0]
        assert json.loads(published[0]["payload"])["id"] == "c-101"
        assert json.loads(published[1]["payload"])["id"] == "c-101"
        assert app.state.storage.flush() is True
        assert app.state.storage.query("SELECT ack_json FROM commands")[0]["ack_json"] is None

        # Late ack arrives after HTTP timeout -> stored command row must be updated
        late_ack = json.dumps({"id": "c-101", "ok": True, "detail": "mode set to normal"})
        app.state.command_manager.on_ack(late_ack.encode("utf-8"))
        assert app.state.storage.flush() is True
        updated = app.state.storage.query("SELECT ack_json FROM commands")[0]["ack_json"]
        assert json.loads(updated) == {"id": "c-101", "ok": True, "detail": "mode set to normal"}


def test_laser_off_command_marks_laser_unavailable_in_risk_and_api(tmp_path) -> None:
    clock = FakeClock(1_796_432_003.0)
    cfg = _cfg_with_auth(tmp_path, "laser.db")
    app = create_app(config=cfg, clock=clock, start_mqtt=False, wait_fn=lambda ev, t: ev.is_set())
    mqtt_client = app.state.mqtt_client

    with TestClient(app) as client:
        _wire_fake_device(app, FakeDevice())
        base = json.loads((cfg.repo_root / "contract" / "message_examples" / "baseline_stable.json").read_text(encoding="utf-8"))
        base["sensors"]["tilt_x_deg"] = {"median": 0.02, "mad": 0.01}
        base["sensors"]["tilt_y_deg"] = {"median": -0.03, "mad": 0.01}
        base["sensors"]["vib_g"] = {"median": 0.004, "mad": 0.001}
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.baseline_topic, payload=json.dumps(base).encode()))
        assert app.state.storage.flush() is True

        vis = json.loads((cfg.repo_root / "contract" / "message_examples" / "vision_ok.json").read_text(encoding="utf-8"))
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.vision_topic, payload=json.dumps(vis).encode()))

        # Turn laser OFF -> laser must become unavailable even with recent vision packet
        assert client.post("/api/cmd", json={"cmd": "laser", "value": False}, headers=AUTH_HEADERS).status_code == 200
        pkt = json.loads((cfg.repo_root / "contract" / "examples" / "healthy_full.json").read_text(encoding="utf-8"))
        pkt["ts"] = int(clock())
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(pkt).encode()))
        assert app.state.storage.flush() is True

        assert client.get("/api/latest").json()["sensor_health"]["laser"] != "ok"
        laser_c = [c for c in client.get("/api/explain").json()["contributions"] if c["sensor"] == "laser"][0]
        assert laser_c["available"] is False and laser_c["contribution"] == 0.0


def test_fake_device_duplicate_id_caches_last_8_without_rerunning() -> None:
    device = FakeDevice()
    cmd = json.dumps({"id": "c-201", "cmd": "buzzer_test"}).encode("utf-8")
    assert json.loads(device.handle_command_bytes(cmd)) == json.loads(device.handle_command_bytes(cmd))
    assert len(device.executed_cmds) == 1 and device.duplicate_count == 1


def test_cmd_422_validation_and_503_disconnected(tmp_path) -> None:
    cfg = _cfg_with_auth(tmp_path, "err.db")
    app = create_app(config=cfg, start_mqtt=False, wait_fn=lambda ev, t: False)
    with TestClient(app) as client:
        assert client.post("/api/cmd", json={"cmd": "rebaseline"}, headers=AUTH_HEADERS).status_code == 422
        assert client.post("/api/cmd", json={"cmd": "rebaseline", "token": "NOPE"}, headers=AUTH_HEADERS).status_code == 422
        assert client.post("/api/cmd", json={"cmd": "format_flash"}).status_code == 422
        assert client.post("/api/cmd", json={"cmd": "mode", "value": "panic"}, headers=AUTH_HEADERS).status_code == 422
        assert client.post("/api/cmd", json={"cmd": "buzzer_test"}).status_code == 503


def test_real_mqtt_broker_cmd_and_ack_roundtrip(tmp_path) -> None:
    mosquitto_bin = shutil.which("mosquitto") or (
        r"C:\Program Files\mosquitto\mosquitto.exe" if Path(r"C:\Program Files\mosquitto\mosquitto.exe").exists() else None
    )
    if mosquitto_bin is None:
        pytest.skip("mosquitto binary not installed")

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    conf = tmp_path / "mosq.conf"
    conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\n", encoding="utf-8")
    broker = subprocess.Popen([mosquitto_bin, "-c", str(conf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    device = FakeDevice()
    try:
        base_cfg = _cfg_with_auth(tmp_path, "real_mqtt.db")
        cfg = replace(base_cfg, mqtt=replace(base_cfg.mqtt, host="127.0.0.1", port=port))
        app = create_app(config=cfg, start_mqtt=True)
        with TestClient(app) as client:
            deadline = time.monotonic() + 5.0
            while not app.state.mqtt_client.is_connected() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert app.state.mqtt_client.is_connected(), "Backend did not connect to Mosquitto"
            device.start("127.0.0.1", port)
            time.sleep(0.2)

            resp = client.post("/api/cmd", json={"cmd": "mode", "value": "earthquake"}, headers=AUTH_HEADERS)
            assert resp.status_code == 200
            body = resp.json()
            assert body["sent"] is True and body["timeout"] is False and body["ack"]["ok"] is True
    finally:
        device.stop()
        broker.terminate()
        broker.wait(timeout=5)

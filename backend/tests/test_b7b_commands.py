"""Tests for B7b: fake_device and POST /api/cmd (all 4 commands, timeout/retry, 422, 503)."""

from __future__ import annotations

import json
from dataclasses import replace

from fastapi.testclient import TestClient

from backend.app.config import load_config
from backend.app.main import create_app
from backend.tests.fake_device import FakeDevice


class FakeClock:
    def __init__(self, initial: float = 1_796_432_500.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _wire_fake_device(app, device: FakeDevice, clock: FakeClock):
    published: list[dict] = []
    mqtt_client = app.state.mqtt_client
    mqtt_client._connected = True

    def _fake_publish(topic: str, payload: str, qos: int = 0, retain: bool = False):
        published.append({"topic": topic, "payload": payload, "qos": qos, "retain": retain})
        ack_bytes = device.handle_command_bytes(payload.encode("utf-8"))
        if ack_bytes is not None:
            app.state.command_manager.on_ack(ack_bytes)

    mqtt_client.client.publish = _fake_publish
    return published


def test_all_four_commands_against_fake_device_and_db_storage(tmp_path) -> None:
    clock = FakeClock()
    cfg = replace(load_config(), db_path=tmp_path / "b7b.db")
    device = FakeDevice()

    def _instant_wait(ev, timeout_s: float) -> bool:
        return ev.is_set()

    app = create_app(config=cfg, clock=clock, start_mqtt=False, wait_fn=_instant_wait)
    with TestClient(app) as client:
        published = _wire_fake_device(app, device, clock)
        bodies = [
            {"cmd": "rebaseline", "token": "CONFIRM"},
            {"cmd": "mode", "value": "earthquake"},
            {"cmd": "buzzer_test"},
            {"cmd": "laser", "value": True},
        ]
        for idx, body in enumerate(bodies):
            resp = client.post("/api/cmd", json=body)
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


def test_fake_device_duplicate_id_caches_last_8_without_rerunning() -> None:
    device = FakeDevice()
    cmd = json.dumps({"id": "c-201", "cmd": "buzzer_test"}).encode("utf-8")
    ack1 = json.loads(device.handle_command_bytes(cmd))
    ack2 = json.loads(device.handle_command_bytes(cmd))
    assert ack1 == ack2
    assert len(device.executed_cmds) == 1
    assert device.duplicate_count == 1


def test_silent_device_retries_once_with_same_id_and_times_out(tmp_path) -> None:
    clock = FakeClock()
    cfg = replace(load_config(), db_path=tmp_path / "b7b_timeout.db")
    device = FakeDevice(silent=True)
    waited_timeouts: list[float] = []

    def _timeout_wait(ev, timeout_s: float) -> bool:
        waited_timeouts.append(timeout_s)
        clock.advance(timeout_s)
        return False

    app = create_app(config=cfg, clock=clock, start_mqtt=False, wait_fn=_timeout_wait)
    with TestClient(app) as client:
        published = _wire_fake_device(app, device, clock)
        resp = client.post("/api/cmd", json={"cmd": "mode", "value": "normal"})
        assert resp.status_code == 200
        assert resp.json() == {"id": "c-101", "sent": True, "timeout": True, "ack": None}
        assert len(published) == 2
        assert json.loads(published[0]["payload"])["id"] == "c-101"
        assert json.loads(published[1]["payload"])["id"] == "c-101"
        assert waited_timeouts == [5.0, 5.0]
        assert app.state.storage.flush() is True
        rows = app.state.storage.query("SELECT cmd_json, ack_json FROM commands")
        assert len(rows) == 1 and rows[0]["ack_json"] is None


def test_cmd_422_validation_and_503_disconnected(tmp_path) -> None:
    cfg = replace(load_config(), db_path=tmp_path / "b7b_err.db")
    app = create_app(config=cfg, start_mqtt=False, wait_fn=lambda ev, t: False)
    with TestClient(app) as client:
        assert client.post("/api/cmd", json={"cmd": "rebaseline"}).status_code == 422
        assert client.post("/api/cmd", json={"cmd": "rebaseline", "token": "NOPE"}).status_code == 422
        assert client.post("/api/cmd", json={"cmd": "format_flash"}).status_code == 422
        assert client.post("/api/cmd", json={"cmd": "mode", "value": "panic"}).status_code == 422
        # Valid body while MQTT is disconnected -> 503
        assert client.post("/api/cmd", json={"cmd": "buzzer_test"}).status_code == 503

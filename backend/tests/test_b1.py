"""Tests for B1: config loading, health endpoint, stub API, and MQTT logging."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app.config import load_config
from backend.app.main import create_app


class FakeClock:
    """Deterministic injectable clock without sleeping."""

    def __init__(self, initial: float = 1_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_load_config_works_from_any_cwd(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    cfg = load_config()
    assert cfg.node_id == "pillar1"
    assert (cfg.mqtt.host, cfg.mqtt.port) == ("localhost", 1883)
    assert (cfg.telemetry_interval_s, cfg.stale_intervals, cfg.stuck_window_packets) == (2.5, 3, 20)
    assert cfg.db_path == cfg.repo_root / "data" / "db" / "buildpulse.db"
    assert cfg.expected_sensors == {"rain": True, "soil": True, "water": True, "mq2": True, "dht": True, "mpu": False, "piezo": False}
    assert (cfg.sensor_ranges["rain_raw"].min_val, cfg.sensor_ranges["rain_raw"].max_val) == (0, 4095)


def test_health_and_mqtt_message_tracking(caplog, tmp_path) -> None:
    clock = FakeClock(2000.0)
    cfg = replace(load_config(), db_path=tmp_path / "b1.db")
    app = create_app(config=cfg, clock=clock, start_mqtt=False)
    mqtt_client = app.state.mqtt_client
    assert mqtt_client.subscribed_topics() == [
        f"buildpulse/pillar1/{t}" for t in ("telemetry", "vision", "baseline", "status", "ack")
    ]
    with TestClient(app) as client:
        assert client.get("/health").json() == {
            "mqtt_connected": False, "packets_received": 0, "packets_rejected": 0, "last_packet_age_s": None,
        }
        sample = (app.state.config.repo_root / "contract" / "examples" / "healthy.json").read_bytes()
        with caplog.at_level(logging.INFO, logger="buildpulse.mqtt"):
            mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic="buildpulse/pillar1/status", payload=b"online"))
            mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic="buildpulse/pillar1/telemetry", payload=sample))
        assert "buildpulse/pillar1/status" in caplog.text and "online" in caplog.text and "buildpulse/pillar1/telemetry" in caplog.text
        clock.advance(4.25)
        assert client.get("/health").json() == {
            "mqtt_connected": False, "packets_received": 2, "packets_rejected": 0, "last_packet_age_s": 4.25,
        }


def test_stub_endpoints_return_contract_api_examples(tmp_path) -> None:
    cfg = replace(load_config(), stub_mode=True, db_path=tmp_path / "b1_stub.db")
    app = create_app(config=cfg, start_mqtt=False)
    endpoints = [
        ("/api/latest", "latest.json"), ("/api/history?minutes=30", "history.json"),
        ("/api/explain", "explain.json"), ("/api/alerts?limit=50", "alerts.json"), ("/api/baseline", "baseline.json"),
    ]
    with TestClient(app) as client:
        for url, filename in endpoints:
            resp = client.get(url)
            assert resp.status_code == 200
            assert resp.json() == json.loads((cfg.stub_dir / filename).read_text(encoding="utf-8"))


def test_stub_mode_off_returns_real_responses(tmp_path) -> None:
    app = create_app(config=replace(load_config(), stub_mode=False, db_path=tmp_path / "b1_nostub.db"), start_mqtt=False)
    with TestClient(app) as client:
        assert client.get("/api/latest").json()["level"] == "NO DATA"
        assert client.get("/api/baseline").status_code == 404
        assert client.get("/health").status_code == 200

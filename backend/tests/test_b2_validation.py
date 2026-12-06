"""Tests for B2: schema validation, range/ok flags, stale, stuck, seq gaps, and reboots."""

from __future__ import annotations

import copy
import json
import logging
from dataclasses import replace
from types import SimpleNamespace

from backend.app.config import SensorRange, load_config
from backend.app.mqtt_client import BuildPulseMqttClient
from backend.app.validation import (
    TelemetryValidator,
    check_seq_and_reboot,
    detect_stuck_sensors,
    evaluate_sensor_health,
    is_node_stale,
    load_telemetry_validator,
    validate_telemetry_json,
)


class FakeClock:
    def __init__(self, initial: float = 1_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _sample(name: str = "healthy_full.json") -> dict:
    cfg = load_config()
    return json.loads((cfg.repo_root / "contract" / "examples" / name).read_text(encoding="utf-8"))


def test_schema_accepts_examples_and_rejects_broken() -> None:
    cfg = load_config()
    validator = load_telemetry_validator(cfg.telemetry_schema_path)

    for path in sorted((cfg.repo_root / "contract" / "examples").glob("*.json")):
        pkt, err = validate_telemetry_json(path.read_bytes(), validator)
        assert pkt is not None and err is None

    assert validate_telemetry_json(b"{not json", validator)[1].startswith("invalid json")
    missing_seq = _sample()
    del missing_seq["seq"]
    assert "seq" in validate_telemetry_json(json.dumps(missing_seq), validator)[1]

    bad_adc = _sample()
    bad_adc["rain_raw"] = 5000
    assert "rain_raw" in validate_telemetry_json(json.dumps(bad_adc), validator)[1]


def test_range_and_ok_flag_rules_without_rejecting_packet() -> None:
    cfg = load_config()
    tight_ranges = dict(cfg.sensor_ranges)
    tight_ranges["temp_c"] = SensorRange(0.0, 50.0)
    custom_cfg = replace(cfg, sensor_ranges=tight_ranges)
    tv = TelemetryValidator(custom_cfg, clock=FakeClock())

    pkt = _sample("healthy.json")
    pkt["temp_c"] = 60.0  # valid per schema (-40..80), out of site range (0..50)
    pkt["piezo_peak"] = 3900  # ok.piezo is false & piezo not expected -> must be ignored
    res = tv.process_telemetry(json.dumps(pkt))
    assert res.accepted is True
    assert res.sensor_health["dht"] == "fault"
    assert res.sensor_health["rain"] == "ok"
    assert res.sensor_health["mpu"] == "fault"  # mpu is expected and ok.mpu is false
    assert res.sensor_health["piezo"] == "not_fitted"

    fault_pkt = _sample("sensor_fault.json")
    health = evaluate_sensor_health(fault_pkt, cfg.expected_sensors, cfg.sensor_ranges)
    assert health["soil"] == "fault"  # expected sensor with ok=false -> fault
    assert health["piezo"] == "not_fitted"  # unexpected sensor with ok=false -> ignored


def test_stale_watchdog_and_buffered_packets() -> None:
    clock = FakeClock(100.0)
    cfg = load_config()
    tv = TelemetryValidator(cfg, clock=clock)
    assert tv.is_online() is False  # no packet yet

    pkt = _sample("healthy.json")
    tv.process_telemetry(json.dumps(pkt))
    assert tv.is_online() is True

    clock.advance(7.5)
    assert tv.is_online() is True  # exactly 3 * 2.5 s is not > 7.5
    clock.advance(0.1)
    assert tv.is_online() is False
    assert tv.current_health()["rain"] == "stale"

    # Buffered packets must not mark node live
    buffered = copy.deepcopy(pkt)
    buffered["seq"] += 1
    buffered["uptime_ms"] += 2500
    buffered["buffered"] = True
    res = tv.process_telemetry(json.dumps(buffered))
    assert res.accepted is True and res.buffered is True
    assert tv.is_online() is False

    # status offline marks node offline even with fresh live packet
    live = copy.deepcopy(pkt)
    live["seq"] += 2
    live["uptime_ms"] += 5000
    tv.process_telemetry(json.dumps(live))
    assert tv.is_online() is True
    tv.set_status("offline")
    assert tv.is_online() is False
    assert is_node_stale(100.0, 102.0, 2.5, 3, status_online=False) is True


def test_stuck_sensor_detection() -> None:
    cfg = replace(load_config(), stuck_window_packets=20)
    base = _sample("healthy.json")
    window = []
    for i in range(20):
        p = copy.deepcopy(base)
        p["seq"] = i
        p["uptime_ms"] = i * 2500
        p["mq2_raw"] = 1500 + i  # changes across window
        window.append(p)

    stuck = detect_stuck_sensors(window, cfg.stuck_window_packets)
    assert {"rain", "soil", "water", "dht"}.issubset(stuck)
    assert "mq2" not in stuck
    assert "mpu" not in stuck  # ok=false is ignored

    # If nothing changed across all sensors, nothing is flagged stuck
    static_window = [copy.deepcopy(base) for _ in range(20)]
    assert detect_stuck_sensors(static_window, 20) == set()


def test_seq_gap_and_reboot_logging_and_mqtt_rejected_counter(caplog) -> None:
    clock = FakeClock(500.0)
    cfg = load_config()
    client = BuildPulseMqttClient(cfg, clock=clock)
    pkt = _sample("healthy.json")

    with caplog.at_level(logging.WARNING, logger="buildpulse.validation"):
        # Bad JSON increments packets_rejected
        client._on_message(client.client, None, SimpleNamespace(topic=client.telemetry_topic, payload=b"{bad"))
        assert client.health_snapshot()["packets_rejected"] == 1

        # seq 10 -> 13 (2 missing), then reboot seq 0 / lower uptime
        p1 = dict(pkt, seq=10, uptime_ms=10000)
        p2 = dict(pkt, seq=13, uptime_ms=17500)
        p3 = dict(pkt, seq=0, uptime_ms=500)
        for p in (p1, p2, p3):
            client._on_message(client.client, None, SimpleNamespace(topic=client.telemetry_topic, payload=json.dumps(p).encode()))

    assert client.validator.total_missing_packets == 2
    assert client.validator.reboot_count == 1
    assert "seq gap" in caplog.text.lower()
    assert "reboot" in caplog.text.lower()
    assert check_seq_and_reboot(50, 50000, 51, 4000) == (51, True)

"""Tests for B7a: real GET endpoints, key-set parity with contract examples, NO DATA, and FAULT."""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app.config import load_config
from backend.app.main import create_app


class FakeClock:
    def __init__(self, initial: float = 1_796_432_003.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _assert_keys_match(actual, expected) -> None:
    if isinstance(expected, dict):
        assert isinstance(actual, dict)
        assert set(actual.keys()) == set(expected.keys())
        for k, exp_v in expected.items():
            if isinstance(exp_v, dict) and isinstance(actual[k], dict):
                _assert_keys_match(actual[k], exp_v)
            elif isinstance(exp_v, list) and exp_v and isinstance(actual[k], list) and actual[k]:
                _assert_keys_match(actual[k][0], exp_v[0])
    elif isinstance(expected, list) and expected and isinstance(actual, list) and actual:
        _assert_keys_match(actual[0], expected[0])


def _seed_live(app, clock: FakeClock) -> None:
    cfg = app.state.config
    mqtt_client = app.state.mqtt_client
    ex_dir = cfg.repo_root / "contract" / "examples"
    msg_dir = cfg.repo_root / "contract" / "message_examples"
    base = json.loads((cfg.repo_root / "contract" / "message_examples" / "baseline_stable.json").read_text(encoding="utf-8"))
    base["sensors"].update({
        "tilt_x_deg": {"median": 0.02, "mad": 0.01},
        "tilt_y_deg": {"median": -0.03, "mad": 0.01},
        "vib_g": {"median": 0.004, "mad": 0.001},
    })
    mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.baseline_topic, payload=json.dumps(base).encode()))
    assert app.state.storage.flush() is True
    mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.vision_topic, payload=(msg_dir / "vision_ok.json").read_bytes()))
    pkt = json.loads((ex_dir / "healthy_full.json").read_text(encoding="utf-8"))
    pkt["ts"] = int(clock())
    mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(pkt).encode()))
    app.state.storage._queue.put(
        (
            "INSERT INTO alerts (ts, level, title, channels_json, result_json) VALUES (?, ?, ?, ?, ?)",
            (
                clock(),
                "Moderate",
                "Moderate: rain detected",
                json.dumps({"telegram": {"ok": True, "detail": "ok"}, "email": {"ok": None, "detail": "disabled"}, "sms": {"ok": None, "detail": "disabled"}}),
                json.dumps({"details": "test alert"}),
            ),
        )
    )
    assert app.state.storage.flush() is True


def test_real_endpoints_match_contract_key_sets(tmp_path) -> None:
    clock = FakeClock(1_796_432_003.0)
    cfg = replace(load_config(), db_path=tmp_path / "b7a.db")
    assert cfg.stub_mode is False
    app = create_app(config=cfg, clock=clock, start_mqtt=False)

    with TestClient(app) as client:
        _seed_live(app, clock)
        clock.advance(0.4)

        latest = client.get("/api/latest").json()
        history = client.get("/api/history?minutes=30").json()
        explain = client.get("/api/explain").json()
        alerts = client.get("/api/alerts?limit=50").json()
        baseline = client.get("/api/baseline").json()

        for resp, filename in (
            (latest, "latest.json"),
            (history, "history.json"),
            (explain, "explain.json"),
            (alerts, "alerts.json"),
            (baseline, "baseline.json"),
        ):
            expected = json.loads((cfg.stub_dir / filename).read_text(encoding="utf-8"))
            _assert_keys_match(resp, expected)
        assert latest["level"] == "Safe"
        assert latest["last_packet_age_s"] == 0.4


def test_no_data_fault_and_history_ok_masking_and_downsampling(tmp_path) -> None:
    clock = FakeClock(10_000.0)
    cfg = replace(load_config(), db_path=tmp_path / "b7a_states.db", history_max_points=50)
    app = create_app(config=cfg, clock=clock, start_mqtt=False)
    mqtt_client = app.state.mqtt_client

    with TestClient(app) as client:
        # Fresh empty DB -> NO DATA
        empty = client.get("/api/latest").json()
        assert empty["level"] == "NO DATA" and empty["risk_index"] is None

        # Seed baseline + fault telemetry (2 essential sensors ok:false -> FAULT)
        base = json.loads((cfg.repo_root / "contract" / "message_examples" / "baseline_stable.json").read_text(encoding="utf-8"))
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.baseline_topic, payload=json.dumps(base).encode()))
        assert app.state.storage.flush() is True
        fault_pkt = json.loads((cfg.repo_root / "contract" / "examples" / "sensor_fault.json").read_text(encoding="utf-8"))
        fault_pkt["ok"]["rain"] = False
        fault_pkt["rain_raw"] = 1234  # must be masked to None in history!
        fault_pkt["ts"] = int(clock())
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(fault_pkt).encode()))
        assert app.state.storage.flush() is True

        fault_resp = client.get("/api/latest").json()
        assert fault_resp["level"] == "FAULT" and fault_resp["risk_index"] is None

        hist = client.get("/api/history?minutes=30").json()
        assert len(hist["points"]) == 1
        assert hist["points"][0]["rain_raw"] is None and hist["points"][0]["soil_raw"] is None

        # Advance > 10 s -> NO DATA
        clock.advance(10.5)
        stale_resp = client.get("/api/latest").json()
        assert stale_resp["level"] == "NO DATA"
        assert stale_resp["last_packet_age_s"] == 10.5

        # Downsampling caps at history_max_points (50) and preserves High/Critical peaks
        for i in range(80):
            p = dict(fault_pkt, seq=2000 + i, ts=int(clock()) + i)
            app.state.storage.enqueue_telemetry(p, recv_ts=clock() + i, raw_json=json.dumps(p))
        assert app.state.storage.flush() is True
        clock.advance(80)
        capped = client.get("/api/history?minutes=30").json()
        assert len(capped["points"]) <= 50


def test_b7a_vision_freshness_offline_not_fitted_peaks_and_async_memory_priority(tmp_path) -> None:
    import threading

    clock = FakeClock(20_000.0)
    cfg = load_config()
    assert cfg.stub_mode is False
    assert cfg.history_max_points == 720
    assert cfg.stale_check_interval_s == 1.0
    assert cfg.risk.overrides.gas_critical_raw == 3800
    assert cfg.expected_sensors["mpu"] is True
    assert cfg.expected_sensors["piezo"] is False

    test_cfg = replace(cfg, db_path=tmp_path / "b7a_extra.db", history_max_points=5)
    app = create_app(config=test_cfg, clock=clock, start_mqtt=False)
    mqtt_client = app.state.mqtt_client

    with TestClient(app) as client:
        _seed_live(app, clock)
        # Send dot_found=False vision -> laser must be fault and not available in explain
        no_dot = json.loads((cfg.repo_root / "contract" / "message_examples" / "vision_no_dot.json").read_text(encoding="utf-8"))
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.vision_topic, payload=json.dumps(no_dot).encode()))
        pkt = json.loads((cfg.repo_root / "contract" / "examples" / "healthy.json").read_text(encoding="utf-8"))
        pkt["ts"] = int(clock())
        pkt["ok"]["mpu"] = True
        pkt["tilt_x_deg"], pkt["tilt_y_deg"], pkt["vib_g"] = 0.02, -0.03, 0.004
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(pkt).encode()))
        assert app.state.storage.flush() is True

        latest_nodot = client.get("/api/latest").json()
        assert latest_nodot["sensor_health"]["laser"] == "fault"
        laser_c = [c for c in client.get("/api/explain").json()["contributions"] if c["sensor"] == "laser"][0]
        assert laser_c["available"] is False and laser_c["contribution"] == 0.0

        # Send valid vision, then age > 10 s on vision while telemetry stays fresh -> laser becomes stale & unavailable
        ok_vis = json.loads((cfg.repo_root / "contract" / "message_examples" / "vision_ok.json").read_text(encoding="utf-8"))
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.vision_topic, payload=json.dumps(ok_vis).encode()))
        clock.advance(11.0)
        pkt["seq"] += 1
        pkt["ts"] = int(clock())
        pkt["uptime_ms"] += 11_000
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(pkt).encode()))
        assert app.state.storage.flush() is True
        assert client.get("/api/latest").json()["sensor_health"]["laser"] == "stale"
        laser_stale = [c for c in client.get("/api/explain").json()["contributions"] if c["sensor"] == "laser"][0]
        assert laser_stale["available"] is False

        # Async DB lag: block writer thread with an Event, send immediate Critical override -> latest & explain see Critical immediately!
        gate = threading.Event()
        app.state.storage._queue.put(("SELECT 1", ()))  # ensure thread active
        def _block_writer():
            gate.wait(timeout=2.0)
        # Put a barrier Event before next write by monkeypatching enqueue_risk_event briefly, or blocking writer via custom item:
        orig_conn_exec = app.state.storage._queue.put
        delayed_items = []
        app.state.storage._queue.put = lambda item: delayed_items.append(item)
        try:
            crit_pkt = dict(pkt, seq=pkt["seq"] + 1, ts=int(clock()), uptime_ms=pkt["uptime_ms"] + 2500, vib_g=0.35, tilt_x_deg=0.8)
            mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(crit_pkt).encode()))
            assert client.get("/api/latest").json()["level"] == "Critical"
            assert client.get("/api/explain").json()["level"] == "Critical"
        finally:
            app.state.storage._queue.put = orig_conn_exec
            for item in delayed_items:
                app.state.storage._queue.put(item)
            gate.set()
            assert app.state.storage.flush() is True

        # Offline transition preserves piezo=not_fitted while fitted sensors become stale
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.status_topic, payload=b"offline"))
        assert app.state.storage.flush() is True
        offline = client.get("/api/latest").json()
        assert offline["level"] == "NO DATA"
        assert offline["sensor_health"]["piezo"] == "not_fitted"
        assert offline["sensor_health"]["rain"] == "stale"
        assert offline["sensor_health"]["mpu"] == "stale"

        # History downsampling preserves High/Critical peak inside bucket even when followed by Safe
        base_t = int(clock()) + 10
        for i in range(12):
            t_i = base_t + i * 10
            p_i = dict(pkt, seq=5000 + i, ts=t_i)
            lvl = "Critical" if i == 3 else "Safe"
            r_idx = 88.0 if i == 3 else 1.5
            app.state.storage.enqueue_telemetry(p_i, recv_ts=float(t_i), raw_json=json.dumps(p_i))
            app.state.storage.enqueue_risk_event(float(t_i), r_idx, lvl, 1.0, [], [], None)
        assert app.state.storage.flush() is True
        clock.advance(200.0)
        hist = client.get("/api/history?minutes=30").json()
        assert len(hist["points"]) <= 5
        assert any(pt["level"] == "Critical" and pt["risk_index"] == 88.0 for pt in hist["points"])

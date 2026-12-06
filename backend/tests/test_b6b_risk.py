"""Tests for B6b: hard overrides, hysteresis, FAULT, NO DATA, and risk_events storage."""

from __future__ import annotations

import json
import math
from dataclasses import replace

from backend.app.config import load_config
from backend.app.risk_engine import RiskPipeline, RiskState, evaluate_risk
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


def test_fault_and_no_data_never_show_safe() -> None:
    cfg = load_config()
    base = _baseline(cfg)

    no_data_offline, _ = evaluate_risk("pillar1", _packet(), None, {}, ALL_OK, base, cfg.risk, node_online=False, last_live_age_s=1.0)
    no_data_stale, _ = evaluate_risk("pillar1", _packet(), None, {}, ALL_OK, base, cfg.risk, node_online=True, last_live_age_s=10.5)
    assert no_data_offline["level"] == "NO DATA" and no_data_offline["risk_index"] is None
    assert no_data_stale["level"] == "NO DATA" and no_data_stale["risk_index"] is None

    # 2 of 4 essential sensors down -> FAULT; 1 down -> NOT FAULT
    one_down = dict(ALL_OK, rain="fault")
    res_one, _ = evaluate_risk("pillar1", _packet(), None, {}, one_down, base, cfg.risk)
    assert res_one["level"] != "FAULT" and res_one["confidence"] < 1.0

    two_down = dict(ALL_OK, rain="fault", soil="fault")
    res_two, _ = evaluate_risk("pillar1", _packet(), None, {}, two_down, base, cfg.risk)
    assert res_two["level"] == "FAULT" and res_two["risk_index"] is None


def test_hard_overrides_fire_immediately_even_from_safe_state() -> None:
    cfg = load_config()
    base = _baseline(cfg)
    base["sensors"]["mq2"] = {"median": 3200.0, "mad": 15.0}
    safe_state = RiskState(level="Safe")

    # Clean bench MQ-2 reading (~3190-3202) after warmup must NOT trigger gas override
    bench_ok, _ = evaluate_risk("pillar1", _packet(mq2_raw=3202, uptime_ms=200_000), None, {}, ALL_OK, base, cfg.risk, safe_state)
    assert bench_ok["level"] == "Safe"
    assert not any(r["id"] == "gas_critical_override" for r in bench_ok["rules_fired"])

    # Gas override ignored during warmup, fires IMMEDIATELY from Safe after warmup
    warmup_gas, _ = evaluate_risk("pillar1", _packet(mq2_raw=3900, uptime_ms=10_000), None, {}, ALL_OK, base, cfg.risk, safe_state)
    assert warmup_gas["level"] == "Safe"
    hot_gas, next_state = evaluate_risk("pillar1", _packet(mq2_raw=3900, uptime_ms=200_000), None, {}, ALL_OK, base, cfg.risk, safe_state)
    assert hot_gas["level"] in {"High", "Critical"} and next_state.level == hot_gas["level"]
    assert any(r["id"] == "gas_critical_override" for r in hot_gas["rules_fired"])

    # Water and vibration+tilt overrides must bypass 3-packet raise delay when starting in Safe
    water_res, _ = evaluate_risk("pillar1", _packet(water_raw=2000), None, {}, ALL_OK, base, cfg.risk, safe_state)
    assert water_res["level"] in {"High", "Critical"} and any(r["id"] == "water_critical_override" for r in water_res["rules_fired"])

    vib_tilt, next_crit = evaluate_risk("pillar1", _packet(vib_g=0.35, tilt_x_deg=0.8), None, {}, ALL_OK, base, cfg.risk, safe_state)
    assert vib_tilt["level"] == "Critical" and next_crit.level == "Critical"
    assert any(r["id"] == "vib_tilt_override" for r in vib_tilt["rules_fired"])


def test_hysteresis_prevents_flicker_and_requires_3_up_10_down_with_margin() -> None:
    cfg = load_config()
    base = _baseline(cfg)
    state = RiskState(level="Safe")

    # Noisy oscillation around cut-off 25 (alternating Safe/Moderate) must stay Safe
    mod_pkt = _packet(tilt_x_deg=0.25, vib_g=0.05, rain_raw=2600, soil_raw=2150)
    safe_pkt = _packet()
    for pkt in (mod_pkt, mod_pkt, safe_pkt, mod_pkt, mod_pkt):
        res, state = evaluate_risk("pillar1", pkt, None, {}, ALL_OK, base, cfg.risk, state)
        assert res["level"] == "Safe"

    # 3rd consecutive Moderate packet (after 2 prior above -> wait: reset by safe_pkt, now 3 consecutive) raises to Moderate
    state = RiskState(level="Safe")
    for i in range(3):
        res, state = evaluate_risk("pillar1", mod_pkt, None, {}, ALL_OK, base, cfg.risk, state)
        if i < 2:
            assert res["level"] == "Safe"
    assert res["level"] == "Moderate"

    # Values between 20 and 25 (inside 5-point margin below 25) never lower Moderate
    margin_pkt = _packet(tilt_x_deg=0.20, vib_g=0.05, rain_raw=2620)  # risk ~22-24
    for _ in range(12):
        res, state = evaluate_risk("pillar1", margin_pkt, None, {}, ALL_OK, base, cfg.risk, state)
        assert 20.0 < res["risk_index"] < 25.0
        assert res["level"] == "Moderate"

    # 9 packets well below 20 stay Moderate; 10th lowers to Safe
    for i in range(9):
        res, state = evaluate_risk("pillar1", safe_pkt, None, {}, ALL_OK, base, cfg.risk, state)
        assert res["level"] == "Moderate"
    res, state = evaluate_risk("pillar1", safe_pkt, None, {}, ALL_OK, base, cfg.risk, state)
    assert res["level"] == "Safe"


def test_risk_pipeline_writes_risk_events_with_identity_and_optional_ml(tmp_path) -> None:
    cfg = replace(load_config(), db_path=tmp_path / "b6b.db")
    base = _baseline(cfg)
    storage = StorageManager(cfg.db_path)
    storage.start()
    try:
        t = [2000.0]
        pipe = RiskPipeline(storage, "pillar1", cfg.risk, clock=lambda: t[0])
        ml_advice = {"anomaly_score": 0.12, "level": "Safe", "agrees": True, "review": False}
        res = pipe.on_live_telemetry(_packet(), ALL_OK, base, ml_output=ml_advice)
        assert storage.flush() is True

        rows = storage.query("SELECT recv_ts, risk_index, level, confidence, contributions_json, rules_fired_json, ml_json FROM risk_events")
        assert len(rows) == 1
        row = rows[0]
        contribs = json.loads(row["contributions_json"])
        assert len(contribs) == 9
        assert math.isclose(row["risk_index"], min(100.0, sum(c["contribution"] for c in contribs) + res["bonus_points"]), abs_tol=1e-6)
        assert json.loads(row["ml_json"]) == ml_advice
    finally:
        storage.stop()


def test_offline_status_and_stale_watchdog_record_no_data_once(tmp_path) -> None:
    from types import SimpleNamespace
    from backend.app.mqtt_client import BuildPulseMqttClient

    t = [1000.0]
    cfg = replace(load_config(), db_path=tmp_path / "b6b_nodata.db")
    storage = StorageManager(cfg.db_path)
    storage.start()
    try:
        mqtt_client = BuildPulseMqttClient(cfg, clock=lambda: t[0], storage=storage)
        base_msg = json.loads((cfg.repo_root / "contract" / "message_examples" / "baseline_stable.json").read_text(encoding="utf-8"))
        pkt = json.loads((cfg.repo_root / "contract" / "examples" / "healthy.json").read_text(encoding="utf-8"))

        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.baseline_topic, payload=json.dumps(base_msg).encode()))
        assert storage.flush() is True
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(pkt).encode()))
        assert storage.flush() is True
        assert storage.query("SELECT level FROM risk_events ORDER BY id")[-1]["level"] == "Safe"

        # 1) Offline status immediately records NO DATA in risk_events
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.status_topic, payload=b"offline"))
        assert storage.flush() is True
        rows = storage.query("SELECT level, risk_index FROM risk_events ORDER BY id")
        assert len(rows) == 2 and rows[-1]["level"] == "NO DATA" and rows[-1]["risk_index"] is None

        # 2) Recover online with live packet, then go stale -> periodic watchdog check records NO DATA once
        t[0] += 2.5
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.status_topic, payload=b"online"))
        pkt["seq"] += 1
        pkt["uptime_ms"] += 2500
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=json.dumps(pkt).encode()))
        t[0] += 11.0
        assert mqtt_client.check_stale_transition() is not None
        assert mqtt_client.check_stale_transition() is None  # no duplicate NO DATA rows
        assert storage.flush() is True
        levels = [r["level"] for r in storage.query("SELECT level FROM risk_events ORDER BY id")]
        assert levels == ["Safe", "NO DATA", "Safe", "NO DATA"]
    finally:
        storage.stop()

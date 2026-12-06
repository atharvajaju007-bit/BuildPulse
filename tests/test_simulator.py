"""Offline contract and rule tests for simulator/simulator.py."""

import json
import random
from pathlib import Path

import jsonschema

from simulator import simulator as sim


REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((REPO_ROOT / "contract" / "schema.json").read_text(encoding="utf-8"))
VALIDATOR = jsonschema.Draft7Validator(SCHEMA)


def test_all_six_scenarios_match_schema_and_payload_limit() -> None:
    """Every scenario produces valid telemetry packets under 1000 bytes."""
    cfg = sim.load_config(sim.DEFAULT_YAML_PATH)
    rng = random.Random(1)
    seq = 0
    for name in ("healthy", "rain_to_tilt", "earthquake", "gas_leak", "sensor_fault", "wifi_gap"):
        for t in (0.0, 4.5, 12.0, 160.0, 300.0):
            seq += 1
            base = sim.build_base_values(rng, cfg)
            vals, ok_flags, mode, alert, _level, _pub = sim.apply_scenario(name, t, base, cfg)
            pkt = sim.build_packet(seq, int(t * 1000), vals, ok_flags, mode, alert, cfg)
            assert list(VALIDATOR.iter_errors(pkt)) == []
            assert len(json.dumps(pkt, separators=(",", ":"))) < 1000


def test_essential_fault_and_wifi_gap_no_data_rules() -> None:
    """FAULT happens only when <3 of 4 essential sensors are ok; wifi_gap goes NO DATA."""
    cfg = sim.load_config(sim.DEFAULT_YAML_PATH)
    rng = random.Random(2)

    cfg["scenarios"]["sensor_fault"]["fault_sensors"] = ["rain"]
    _, ok1, mode1, _, lvl1, _ = sim.apply_scenario("sensor_fault", 10.0, sim.build_base_values(rng, cfg), cfg)
    assert ok1["rain"] is False and mode1 == "fault" and lvl1 == "Safe"

    cfg["scenarios"]["sensor_fault"]["fault_sensors"] = ["rain", "soil"]
    _, ok2, _, _, lvl2, _ = sim.apply_scenario("sensor_fault", 10.0, sim.build_base_values(rng, cfg), cfg)
    assert ok2["rain"] is False and ok2["soil"] is False and lvl2 == "FAULT"

    _, _, _, _, lvl_gap, pub_gap = sim.apply_scenario(
        "wifi_gap", 20.0, sim.build_base_values(rng, cfg), cfg, last_published_t=4.8, last_real_level="Safe"
    )
    assert pub_gap is False and lvl_gap == "NO DATA"

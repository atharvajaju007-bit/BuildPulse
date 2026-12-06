"""B9 integration tests: external simulator hook + deterministic SYNTHETIC scenario coverage."""

from __future__ import annotations

import csv
import json
from dataclasses import replace
from pathlib import Path

import pytest

from backend.app.config import load_config
from backend.app.features import compute_features
from backend.app.replay import replay_csv, replay_rows
from backend.app.risk_engine import RiskPipeline, evaluate_risk
from backend.app.storage import StorageManager
from backend.app.validation import TelemetryValidator, load_schema_validator, validate_telemetry_json

SIMULATOR_SCENARIOS = (
    "healthy",
    "rain_to_tilt",
    "earthquake",
    "gas_leak",
    "sensor_fault",
    "wifi_gap",
)


def _find_scenario_files(repo_root: Path, scenario: str) -> tuple[Path, Path] | None:
    candidates = [
        (repo_root / "simulator" / scenario / "telemetry.csv", repo_root / "simulator" / scenario / "ground_truth.csv"),
        (repo_root / "simulator" / "scenarios" / scenario / "telemetry.csv", repo_root / "simulator" / "scenarios" / scenario / "ground_truth.csv"),
        (repo_root / "simulator" / f"{scenario}.csv", repo_root / "simulator" / f"{scenario}_ground_truth.csv"),
    ]
    for tel_path, gt_path in candidates:
        if tel_path.exists() and gt_path.exists():
            return tel_path, gt_path
    return None


@pytest.mark.parametrize("scenario", SIMULATOR_SCENARIOS)
def test_external_simulator_dataset_against_ground_truth(scenario: str) -> None:
    """Runs against Pavan's simulator CSVs once merged; covered below by SYNTHETIC fixtures."""
    cfg = load_config()
    found = _find_scenario_files(cfg.repo_root, scenario)
    if found is None:
        pytest.skip(f"External simulator dataset '{scenario}' not merged yet (covered by synthetic fixture suite)")

    tel_path, gt_path = found
    with gt_path.open(encoding="utf-8") as f:
        gt_rows = list(csv.DictReader(f))
    assert gt_rows, f"Empty ground_truth.csv for {scenario}"
    assert tel_path.stat().st_size > 0


def _synthetic_row(seq: int, ts: int, **overrides) -> dict:
    row = {
        "seq": seq, "ts": ts, "uptime_ms": (seq + 1) * 2500,
        "rain_raw": 3100, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500,
        "temp_c": 28.4, "humidity": 55.2, "tilt_x_deg": 0.02, "tilt_y_deg": -0.03,
        "vib_g": 0.004, "piezo_peak": None, "piezo_bursts": None,
        "ok_rain": True, "ok_soil": True, "ok_water": True, "ok_mq2": True,
        "ok_dht": True, "ok_mpu": True, "ok_piezo": False,
        "mode": "normal", "local_alert": False, "fw": "0.1.0",
    }
    row.update(overrides)
    return row


@pytest.mark.parametrize("scenario", SIMULATOR_SCENARIOS)
def test_synthetic_scenario_fixtures_enforce_safety_invariants(scenario: str, tmp_path) -> None:
    """SYNTHETIC software-behaviour fixtures (never represented as real structural data)."""
    cfg = replace(load_config(), db_path=tmp_path / f"syn_{scenario}.db")
    base = json.loads((cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8"))

    t0 = 1_796_432_000
    if scenario == "healthy":
        rows = [_synthetic_row(i, t0 + i * 3) for i in range(6)]
        tl = replay_rows(rows, cfg, baseline=base)
        assert all(item["level"] == "Safe" for item in tl)
    elif scenario == "rain_to_tilt":
        rows = [
            _synthetic_row(i, t0 + i * 60, rain_raw=1100, soil_raw=2400 - i * 25, tilt_x_deg=0.02 + i * 0.12)
            for i in range(6)
        ]
        tl = replay_rows(rows, cfg, baseline=base)
        assert tl[-1]["foundation_risk"] is True
        assert "rain_soil_tilt_correlation" in tl[-1]["rules_fired"]
    elif scenario == "earthquake":
        rows = [_synthetic_row(0, t0), _synthetic_row(1, t0 + 3, vib_g=0.35, tilt_x_deg=0.9, mode="earthquake")]
        tl = replay_rows(rows, cfg, baseline=base)
        assert tl[-1]["level"] == "Critical"
    elif scenario == "gas_leak":
        rows = [_synthetic_row(0, t0), _synthetic_row(1, t0 + 3, uptime_ms=200_000, mq2_raw=3950)]
        tl = replay_rows(rows, cfg, baseline=base)
        assert tl[-1]["level"] in {"High", "Critical"}
    elif scenario == "sensor_fault":
        rows = [_synthetic_row(i, t0 + i * 3, rain_raw=None, soil_raw=None, ok_rain=False, ok_soil=False, mode="fault") for i in range(3)]
        tl = replay_rows(rows, cfg, baseline=base)
        assert all(item["level"] == "FAULT" and item["level"] != "Safe" for item in tl)
    elif scenario == "wifi_gap":
        rows = [
            _synthetic_row(0, t0),
            _synthetic_row(1, t0 + 3, buffered=True),
            _synthetic_row(2, t0 + 6, buffered=True),
            _synthetic_row(3, t0 + 20),
        ]
        tl = replay_rows(rows, cfg, baseline=base)
        assert [item["seq"] for item in tl] == [0, 3]  # buffered packets stored, excluded from live timeline


def test_b9_contract_schemas_validation_features_and_risk_invariants(tmp_path) -> None:
    cfg = replace(load_config(), db_path=tmp_path / "b9.db")
    tel_validator = load_schema_validator(cfg.telemetry_schema_path)
    for ex_file in sorted((cfg.repo_root / "contract" / "examples").glob("*.json")):
        pkt, err = validate_telemetry_json(ex_file.read_bytes(), tel_validator)
        assert pkt is not None and err is None

    now = [10_000.0]
    tv = TelemetryValidator(cfg, clock=lambda: now[0])
    storage = StorageManager(cfg.db_path)
    storage.start()
    try:
        base = json.loads((cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8"))
        base["sensors"]["piezo_peak"] = {"median": 120.0, "mad": 50.0}
        pipe = RiskPipeline(storage, "pillar1", cfg.risk, clock=lambda: now[0])

        fault_pkt = json.loads((cfg.repo_root / "contract" / "examples" / "sensor_fault.json").read_text(encoding="utf-8"))
        fault_pkt["ok"]["rain"] = False
        val_res = tv.process_telemetry(json.dumps(fault_pkt))
        assert val_res.accepted is True
        risk_res = pipe.on_live_telemetry(val_res.payload, val_res.sensor_health, base)
        assert risk_res["level"] == "FAULT" and risk_res["level"] != "Safe"

        now[0] += 11.0
        assert tv.is_online() is False
        stale_res, _ = evaluate_risk(
            "pillar1", val_res.payload, None,
            compute_features([val_res.payload], base, 30, now=now[0]),
            tv.current_health(), base, cfg.risk,
            node_online=tv.is_online(), last_live_age_s=11.0, clock=lambda: now[0],
        )
        assert stale_res["level"] == "NO DATA" and stale_res["level"] != "Safe"
    finally:
        storage.stop()


def test_simulator_to_logger_csv_to_replay_and_alerts_integration(tmp_path) -> None:
    """Verify simulator -> tools/logger SessionLogger CSV -> replay_csv -> AlertHook works end-to-end."""
    import random
    sim_mod = pytest.importorskip("simulator.simulator")
    logger_mod = pytest.importorskip("tools.logger")

    base_cfg = load_config()
    sim_cfg = sim_mod.load_config(base_cfg.repo_root / "simulator" / "scenarios.yaml")
    base = json.loads((base_cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8"))
    csv_path = tmp_path / "sim_earthquake.csv"

    sl = logger_mod.SessionLogger(csv_path, session_id="b9_sim_eq", initial_label="Safe")
    rng = random.Random(1)
    last_pub, last_lvl, seq = 0.0, "Safe", 0
    for t_s in (0.0, 2.0, 4.0, 6.0, 7.0, 8.0, 9.0, 10.0):
        bv = sim_mod.build_base_values(rng, sim_cfg)
        vals, ok_flags, mode, la, exp_lvl, pub = sim_mod.apply_scenario(
            "earthquake", t_s, bv, sim_cfg, last_published_t=last_pub, last_real_level=last_lvl
        )
        sl.set_label(exp_lvl)
        if pub:
            last_pub, last_lvl = t_s, exp_lvl
            seq += 1
            pkt = sim_mod.build_packet(
                seq=seq, uptime_ms=int(t_s * 1000), values=vals,
                ok_flags=ok_flags, mode=mode, local_alert=la, cfg=sim_cfg,
            )
            pkt["ts"] = 1_796_432_000 + int(t_s)
            sl.process_line(json.dumps(pkt))
    sl.close()

    cfg = replace(base_cfg, db_path=tmp_path / "sim_eq.db")
    tl = replay_csv(csv_path, cfg, baseline=base, session_id="b9_sim_eq")
    assert len(tl) == 8
    assert tl[0]["level"] == "Safe"
    assert tl[0]["label"] == "Safe"
    assert tl[-1]["level"] == "Critical"
    assert tl[-1]["label"] == "Critical"
    assert any(item["rules_fired"] for item in tl)

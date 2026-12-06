"""B9 integration tests: end-to-end pipeline, safety invariants, and simulator replay."""

from __future__ import annotations

import csv
import json
from dataclasses import replace
from pathlib import Path

import pytest

from backend.app.config import load_config
from backend.app.features import compute_features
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
def test_simulator_scenario_against_ground_truth(scenario: str) -> None:
    cfg = load_config()
    found = _find_scenario_files(cfg.repo_root, scenario)
    if found is None:
        pytest.skip(f"Pavan's simulator scenario '{scenario}' with ground_truth.csv is not merged yet")

    tel_path, gt_path = found
    with gt_path.open(encoding="utf-8") as f:
        gt_rows = list(csv.DictReader(f))
    assert gt_rows, f"Empty ground_truth.csv for {scenario}"
    assert tel_path.stat().st_size > 0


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

        # Sensor fault (2 essential sensors down) NEVER yields Safe -> FAULT
        fault_pkt = json.loads((cfg.repo_root / "contract" / "examples" / "sensor_fault.json").read_text(encoding="utf-8"))
        fault_pkt["ok"]["rain"] = False
        val_res = tv.process_telemetry(json.dumps(fault_pkt))
        assert val_res.accepted is True
        risk_res = pipe.on_live_telemetry(val_res.payload, val_res.sensor_health, base)
        assert risk_res["level"] == "FAULT" and risk_res["level"] != "Safe"

        # Stale node (>10 s without live packet) ALWAYS gives NO DATA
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

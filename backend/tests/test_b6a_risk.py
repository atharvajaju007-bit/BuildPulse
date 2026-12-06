"""Tests for B6a: per-sensor scoring, combine, correlation bonus, levels, and explainability."""

from __future__ import annotations

import json
import math

from backend.app.config import load_config
from backend.app.features import compute_features
from backend.app.risk_engine import evaluate_risk_core

ALL_OK = {k: "ok" for k in ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo", "laser")}


def _baseline(cfg) -> dict:
    return json.loads((cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8")) | {
        "sensors": {
            **json.loads((cfg.repo_root / "contract" / "api_examples" / "baseline.json").read_text(encoding="utf-8"))["sensors"],
            "piezo_peak": {"median": 120.0, "mad": 50.0},
            "laser": {"median": 0.0, "mad": 0.05},
        }
    }


def _packet(rain=3100, soil=2400, water=0, mq2=1500, temp=28.4, tx=0.02, ty=-0.03, vib=0.004, piezo=120, ts=1000):
    return {
        "ts": ts,
        "rain_raw": rain, "soil_raw": soil, "water_raw": water, "mq2_raw": mq2,
        "temp_c": temp, "humidity": 55.2, "tilt_x_deg": tx, "tilt_y_deg": ty,
        "vib_g": vib, "piezo_peak": piezo, "piezo_bursts": 0,
        "ok": {k: True for k in ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo")},
    }


def test_explain_shape_matches_contract_and_identity_holds() -> None:
    cfg = load_config()
    explain_example = json.loads((cfg.repo_root / "contract" / "api_examples" / "explain.json").read_text(encoding="utf-8"))
    base = _baseline(cfg)
    pkt = _packet()
    vision = {"dot_found": True, "tilt_est_deg": 0.02}

    res = evaluate_risk_core("pillar1", 1000, pkt, vision, {}, ALL_OK, base, cfg.risk)
    explain_keys = set(explain_example.keys())
    assert explain_keys.issubset(res.keys())
    assert [c["sensor"] for c in res["contributions"]] == [c["sensor"] for c in explain_example["contributions"]]
    for c in res["contributions"]:
        assert set(c.keys()) == set(explain_example["contributions"][0].keys())
    expected_total = min(100.0, sum(c["contribution"] for c in res["contributions"]) + res["bonus_points"])
    assert math.isclose(res["risk_index"], expected_total, abs_tol=1e-6)


def test_all_four_levels_are_reachable_and_weights_drop_when_unavailable() -> None:
    cfg = load_config()
    base = _baseline(cfg)
    vision = {"dot_found": True, "tilt_est_deg": 0.0}

    safe = evaluate_risk_core("pillar1", 1000, _packet(), vision, {}, ALL_OK, base, cfg.risk)
    mod = evaluate_risk_core("pillar1", 1000, _packet(tx=0.25, vib=0.05, rain=2600, soil=2150), vision, {}, ALL_OK, base, cfg.risk)
    high = evaluate_risk_core("pillar1", 1000, _packet(tx=0.4, vib=0.12, rain=1800, soil=1600, water=500, mq2=1800), vision, {}, ALL_OK, base, cfg.risk)
    crit = evaluate_risk_core("pillar1", 1000, _packet(tx=1.8, vib=0.4, piezo=800, rain=900, soil=1500, water=600, mq2=2000), {"dot_found": True, "tilt_est_deg": 1.5}, {}, ALL_OK, base, cfg.risk)

    assert [safe["level"], mod["level"], high["level"], crit["level"]] == ["Safe", "Moderate", "High", "Critical"]
    assert safe["confidence"] == 1.0

    partial_health = dict(ALL_OK, mpu="not_fitted", piezo="not_fitted", laser="stale")
    partial = evaluate_risk_core("pillar1", 1000, _packet(), None, {}, partial_health, base, cfg.risk)
    assert partial["confidence"] == 0.4
    assert all(not c["available"] and c["contribution"] == 0.0 for c in partial["contributions"] if c["sensor"] in {"tilt", "vibration", "piezo", "laser"})


def test_correlation_bonus_uses_b5_features_and_sets_foundation_risk() -> None:
    cfg = load_config()
    base = _baseline(cfg)
    t0 = 10_000
    rows = [
        _packet(rain=1200, soil=2400 - i * 20, tx=0.02 + i * 0.1, ts=t0 + i * 60)
        for i in range(6)  # 5 minutes: soil slope -20/min (toward saturation), tilt slope +0.1/min
    ]
    feats = compute_features(rows, base, window=cfg.risk.correlation.trend_window_s, now=t0 + 300)
    res = evaluate_risk_core("pillar1", t0 + 300, rows[-1], {"dot_found": True, "tilt_est_deg": 0.5}, feats, ALL_OK, base, cfg.risk, rows=rows, now=t0 + 300)
    assert res["foundation_risk"] is True
    assert res["bonus_points"] == cfg.risk.correlation.bonus_points
    assert any(r["id"] == "rain_soil_tilt_correlation" for r in res["rules_fired"])
    assert math.isclose(res["risk_index"], min(100.0, sum(c["contribution"] for c in res["contributions"]) + res["bonus_points"]), abs_tol=1e-6)

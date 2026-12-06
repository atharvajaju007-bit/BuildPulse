"""Pure rule-based risk scoring, weighted combination, correlation bonus, and explainability."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .config import RiskConfig, RiskSensorConfig
from .features import compute_features

# Maps risk contribution sensor name -> (health_map key, [(packet_or_vision_field, baseline_key), ...], is_vision)
RISK_INPUT_MAP: dict[str, tuple[str, tuple[tuple[str, str], ...], bool]] = {
    "tilt": ("mpu", (("tilt_x_deg", "tilt_x_deg"), ("tilt_y_deg", "tilt_y_deg")), False),
    "vibration": ("mpu", (("vib_g", "vib_g"),), False),
    "piezo": ("piezo", (("piezo_peak", "piezo_peak"),), False),
    "laser": ("laser", (("tilt_est_deg", "laser"),), True),
    "rain": ("rain", (("rain_raw", "rain"),), False),
    "soil": ("soil", (("soil_raw", "soil"),), False),
    "water": ("water", (("water_raw", "water"),), False),
    "gas": ("mq2", (("mq2_raw", "mq2"),), False),
    "temperature": ("dht", (("temp_c", "temp_c"),), False),
}


def compute_sensor_z(value: float, baseline_median: float, baseline_spread: float, cfg: RiskSensorConfig) -> float:
    """Compute directional z-score: (x - median) * dir / max(spread, min_spread)."""
    denom = max(float(baseline_spread), cfg.min_spread)
    diff = value - baseline_median
    signed = abs(diff) if cfg.direction == 0 else diff * cfg.direction
    return signed / denom


def score_from_z(z: float, z_warn: float, z_crit: float) -> float:
    """Map z-score linearly into [0, 1] between z_warn and z_crit."""
    if z_crit <= z_warn:
        return 1.0 if z >= z_crit else 0.0
    return max(0.0, min(1.0, (z - z_warn) / (z_crit - z_warn)))


def classify_level(risk_index: float, risk_cfg: RiskConfig) -> str:
    """Map risk index [0, 100] to Safe, Moderate, High, or Critical."""
    if risk_index >= risk_cfg.critical_cutoff:
        return "Critical"
    if risk_index >= risk_cfg.high_cutoff:
        return "High"
    if risk_index >= risk_cfg.moderate_cutoff:
        return "Moderate"
    return "Safe"


def _sensor_z_for_group(
    name: str,
    packet: Mapping[str, Any] | None,
    vision: Mapping[str, Any] | None,
    health_map: Mapping[str, str],
    baseline: Mapping[str, Any] | None,
    cfg: RiskSensorConfig,
) -> tuple[bool, float]:
    health_key, fields, is_vision = RISK_INPUT_MAP[name]
    if health_map.get(health_key) != "ok":
        return False, 0.0
    src = vision if is_vision else packet
    if src is None or (is_vision and not src.get("dot_found", False)):
        return False, 0.0

    b_sensors = (baseline or {}).get("sensors", {})
    z_vals: list[float] = []
    for val_key, base_key in fields:
        val = src.get(val_key)
        if val is None:
            return False, 0.0
        b_entry = b_sensors.get(base_key)
        if b_entry is None:
            if not is_vision:
                return False, 0.0
            b_med, b_spread = 0.0, cfg.min_spread
        else:
            b_med, b_spread = float(b_entry["median"]), float(b_entry["mad"])
        z_vals.append(compute_sensor_z(float(val), b_med, b_spread, cfg))
    return True, max(z_vals)


def evaluate_correlation_bonus(
    rows: Sequence[Mapping[str, Any]],
    features: Mapping[str, Mapping[str, Any]],
    baseline: Mapping[str, Any] | None,
    health_map: Mapping[str, str],
    risk_cfg: RiskConfig,
    now: float,
) -> tuple[float, bool, list[dict[str, str]]]:
    """Check rain-within-R-min + soil saturation trend + tilt trend -> bonus B & foundation_risk."""
    corr = risk_cfg.correlation
    b_sensors = (baseline or {}).get("sensors", {})
    rain_base = b_sensors.get("rain")
    rain_cfg = risk_cfg.sensors["rain"]

    rain_wet = False
    if rain_base is not None:
        rain_feats = compute_features(rows, baseline, corr.rain_window_min * 60.0, now=now)
        if rain_feats["rain_raw"]["count"] > 0:
            cutoff = now - corr.rain_window_min * 60.0
            for r in rows:
                t = float(r["ts"] if (r.get("ts") or 0) > 0 else r.get("recv_ts", 0))
                if cutoff <= t <= now and r.get("ok", {}).get("rain", False) and r.get("rain_raw") is not None:
                    z_r = compute_sensor_z(float(r["rain_raw"]), float(rain_base["median"]), float(rain_base["mad"]), rain_cfg)
                    if z_r >= corr.rain_wet_z:
                        rain_wet = True
                        break

    soil_slope = features.get("soil_raw", {}).get("slope_per_min")
    soil_dir = risk_cfg.sensors["soil"].direction
    soil_trending = soil_slope is not None and (float(soil_slope) * soil_dir) >= corr.soil_trend_min

    tx_slope = features.get("tilt_x_deg", {}).get("slope_per_min")
    ty_slope = features.get("tilt_y_deg", {}).get("slope_per_min")
    tilt_slopes = [abs(float(s)) for s in (tx_slope, ty_slope) if s is not None]
    tilt_trending = bool(tilt_slopes) and max(tilt_slopes) >= corr.tilt_trend_min and health_map.get("mpu") == "ok"

    if rain_wet and soil_trending and tilt_trending:
        return (
            corr.bonus_points,
            True,
            [{
                "id": "rain_soil_tilt_correlation",
                "description": (
                    f"Rain was wet in the last {corr.rain_window_min:g} min, "
                    "soil is saturating and tilt is trending: foundation risk"
                ),
            }],
        )
    return 0.0, False, []


def evaluate_risk_core(
    node_id: str,
    ts: int,
    packet: Mapping[str, Any] | None,
    vision: Mapping[str, Any] | None,
    features: Mapping[str, Mapping[str, Any]],
    health_map: Mapping[str, str],
    baseline: Mapping[str, Any] | None,
    risk_cfg: RiskConfig,
    rows: Sequence[Mapping[str, Any]] = (),
    now: float | None = None,
) -> dict[str, Any]:
    """Compute per-sensor scores, weighted contributions, correlation bonus, and explain payload."""
    total_weight = sum(s.weight for s in risk_cfg.sensors.values())
    raw_entries: list[tuple[str, RiskSensorConfig, bool, float, float]] = []
    available_weight = 0.0

    for name, scfg in risk_cfg.sensors.items():
        avail, z = _sensor_z_for_group(name, packet, vision, health_map, baseline, scfg)
        sc = score_from_z(z, scfg.z_warn, scfg.z_crit) if avail else 0.0
        if avail:
            available_weight += scfg.weight
        raw_entries.append((name, scfg, avail, z, sc))

    contributions: list[dict[str, Any]] = []
    for name, scfg, avail, z, sc in raw_entries:
        contrib = round(sc * (scfg.weight / available_weight) * 100.0, 2) if avail and available_weight > 0 else 0.0
        contributions.append({
            "sensor": name,
            "group": scfg.group,
            "z": round(z, 2),
            "score": round(sc, 4),
            "weight": scfg.weight,
            "available": avail,
            "contribution": contrib,
        })

    ref_now = float(ts if now is None else now)
    bonus_points, foundation_risk, rules_fired = evaluate_correlation_bonus(
        rows, features, baseline, health_map, risk_cfg, ref_now
    )
    bonus_points = round(float(bonus_points), 2)
    risk_index = round(min(100.0, sum(c["contribution"] for c in contributions) + bonus_points), 2)
    confidence = round(available_weight / total_weight, 2) if total_weight > 0 else 0.0
    level = classify_level(risk_index, risk_cfg)

    return {
        "node_id": node_id,
        "ts": int(ts),
        "risk_index": risk_index,
        "level": level,
        "confidence": confidence,
        "contributions": contributions,
        "bonus_points": bonus_points,
        "rules_fired": rules_fired,
        "foundation_risk": foundation_risk,
    }

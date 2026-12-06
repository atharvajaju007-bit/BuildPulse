"""Pure rule-based risk scoring, weighted combination, correlation bonus, and explainability."""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping, Sequence

from .config import RiskConfig, RiskSensorConfig
from .features import compute_features, compute_rolling_features

LEVEL_ORDER: dict[str, int] = {"Safe": 0, "Moderate": 1, "High": 2, "Critical": 3}
logger = logging.getLogger("buildpulse.risk")
ESSENTIAL_HEALTH_KEY: dict[str, str] = {"gas": "mq2"}


@dataclass(frozen=True)
class RiskState:
    """Hysteresis and persistence state across live telemetry packets."""

    level: str | None = None
    raise_target: str | None = None
    raise_streak: int = 0
    lower_streak: int = 0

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


def evaluate_hard_overrides(
    level: str,
    packet: Mapping[str, Any] | None,
    health_map: Mapping[str, str],
    baseline: Mapping[str, Any] | None,
    risk_cfg: RiskConfig,
) -> tuple[str, list[dict[str, str]]]:
    """Apply gas, water, and vibration+tilt safety overrides."""
    if packet is None:
        return level, []
    ovr = risk_cfg.overrides
    rules: list[dict[str, str]] = []
    cur = level

    uptime_ms = int(packet.get("uptime_ms", 0))
    mq2 = packet.get("mq2_raw")
    if health_map.get("mq2") == "ok" and mq2 is not None and uptime_ms >= ovr.gas_warmup_s * 1000 and float(mq2) >= ovr.gas_critical_raw:
        if LEVEL_ORDER[cur] < LEVEL_ORDER["High"]:
            cur = "High"
        rules.append({"id": "gas_critical_override", "description": "Gas above critical threshold after warm-up: High"})

    water = packet.get("water_raw")
    if health_map.get("water") == "ok" and water is not None and float(water) >= ovr.water_critical_raw:
        if LEVEL_ORDER[cur] < LEVEL_ORDER["High"]:
            cur = "High"
        rules.append({"id": "water_critical_override", "description": "Water at critical threshold: High"})

    vib = packet.get("vib_g")
    tx, ty = packet.get("tilt_x_deg"), packet.get("tilt_y_deg")
    if health_map.get("mpu") == "ok" and vib is not None and float(vib) >= ovr.vib_spike_g and tx is not None and ty is not None:
        b_sensors = (baseline or {}).get("sensors", {})
        bx = float(b_sensors.get("tilt_x_deg", {}).get("median", 0.0))
        by = float(b_sensors.get("tilt_y_deg", {}).get("median", 0.0))
        if max(abs(float(tx) - bx), abs(float(ty) - by)) >= ovr.tilt_change_deg:
            cur = "Critical"
            rules.append({"id": "vib_tilt_override", "description": "Vibration spike together with a tilt change: Critical"})
    return cur, rules


def _cutoff_for_level(level: str, risk_cfg: RiskConfig) -> float:
    return {"Moderate": risk_cfg.moderate_cutoff, "High": risk_cfg.high_cutoff, "Critical": risk_cfg.critical_cutoff}[level]


def apply_hysteresis(
    candidate_level: str,
    risk_index: float,
    prev_state: RiskState | None,
    risk_cfg: RiskConfig,
) -> tuple[str, RiskState]:
    """Raise only after N agreeing packets; lower only after M packets and margin below cut-off."""
    if prev_state is None or prev_state.level not in LEVEL_ORDER:
        return candidate_level, RiskState(level=candidate_level)

    cur = prev_state.level
    cand_rank, cur_rank = LEVEL_ORDER[candidate_level], LEVEL_ORDER[cur]
    hyst = risk_cfg.hysteresis

    if cand_rank > cur_rank:
        streak = (prev_state.raise_streak + 1) if prev_state.raise_target == candidate_level else 1
        if streak >= hyst.raise_packets:
            return candidate_level, RiskState(level=candidate_level)
        return cur, replace(prev_state, raise_target=candidate_level, raise_streak=streak, lower_streak=0)

    if cand_rank < cur_rank:
        if risk_index <= (_cutoff_for_level(cur, risk_cfg) - hyst.margin):
            streak = prev_state.lower_streak + 1
            if streak >= hyst.lower_packets:
                return candidate_level, RiskState(level=candidate_level)
            return cur, RiskState(level=cur, lower_streak=streak)
        return cur, RiskState(level=cur)

    return cur, RiskState(level=cur)


def evaluate_risk(
    node_id: str,
    packet: Mapping[str, Any] | None,
    vision: Mapping[str, Any] | None,
    features: Mapping[str, Mapping[str, Any]],
    health_map: Mapping[str, str],
    baseline: Mapping[str, Any] | None,
    risk_cfg: RiskConfig,
    prev_state: RiskState | None = None,
    *,
    node_online: bool = True,
    last_live_age_s: float | None = 0.0,
    rows: Sequence[Mapping[str, Any]] = (),
    ml_output: Mapping[str, Any] | None = None,
    clock: Callable[[], float] = time.time,
) -> tuple[dict[str, Any], RiskState]:
    """Full pure risk evaluation handling NO DATA, FAULT, scoring, overrides, and hysteresis."""
    now = float(clock())
    ts_val = int((packet or {}).get("ts") or now)

    if not node_online or last_live_age_s is None or last_live_age_s > risk_cfg.max_live_age_s or packet is None:
        return {
            "node_id": node_id, "ts": ts_val, "risk_index": None, "level": "NO DATA",
            "confidence": 0.0, "reason": "Node offline or last live packet too old",
            "contributions": [], "bonus_points": 0.0, "rules_fired": [],
            "foundation_risk": False, "ml": dict(ml_output) if ml_output is not None else None,
        }, RiskState()

    bad_essential = [
        s for s in risk_cfg.essential_sensors
        if health_map.get(ESSENTIAL_HEALTH_KEY.get(s, s)) != "ok"
    ]
    ok_essential = len(risk_cfg.essential_sensors) - len(bad_essential)
    if ok_essential < risk_cfg.essential_min_ok or baseline is None:
        reason = (
            "No stable baseline available"
            if baseline is None and ok_essential >= risk_cfg.essential_min_ok
            else f"Essential sensors not ok: {', '.join(bad_essential)}"
        )
        core = evaluate_risk_core(node_id, ts_val, packet, vision, features, health_map, baseline, risk_cfg, rows=rows, now=now)
        return {
            "node_id": node_id, "ts": ts_val, "risk_index": None, "level": "FAULT",
            "confidence": core["confidence"], "reason": reason,
            "contributions": core["contributions"], "bonus_points": 0.0, "rules_fired": [],
            "foundation_risk": False, "ml": dict(ml_output) if ml_output is not None else None,
        }, RiskState()

    core = evaluate_risk_core(node_id, ts_val, packet, vision, features, health_map, baseline, risk_cfg, rows=rows, now=now)
    hyst_level, next_state = apply_hysteresis(core["level"], float(core["risk_index"]), prev_state, risk_cfg)
    final_level, ovr_rules = evaluate_hard_overrides(hyst_level, packet, health_map, baseline, risk_cfg)
    if LEVEL_ORDER[final_level] > LEVEL_ORDER[hyst_level]:
        next_state = RiskState(level=final_level)
    core["level"] = final_level
    core["reason"] = None
    core["rules_fired"] = core["rules_fired"] + ovr_rules
    core["ml"] = dict(ml_output) if ml_output is not None else None
    return core, next_state


class RiskPipeline:
    """Thin stateful wrapper running evaluate_risk on live packets and storing risk_events."""

    def __init__(
        self,
        storage,
        node_id: str,
        risk_cfg: RiskConfig,
        clock: Callable[[], float] = time.time,
        on_result: Callable[[dict[str, Any]], None] | None = None,
        feature_windows_s: tuple[int, ...] = (30, 300, 1800),
        ml_advisor: Any = None,
    ) -> None:
        self.storage = storage
        self.node_id = node_id
        self.risk_cfg = risk_cfg
        self._clock = clock
        self.on_result = on_result
        self.feature_windows_s = feature_windows_s
        self.ml_advisor = ml_advisor
        self.state = RiskState()
        self.recent_rows: deque[dict[str, Any]] = deque(maxlen=1000)
        self.latest_vision: dict[str, Any] | None = None
        self.latest_vision_ts: float | None = None
        self.latest_packet: dict[str, Any] | None = None
        self.latest_packet_ts: float | None = None
        self.latest_result: dict[str, Any] | None = None
        self.laser_disabled: bool = False
        self._last_recorded_level: str | None = None

    def set_laser_enabled(self, enabled: bool) -> None:
        """Mark laser disabled/enabled based on command acks."""
        self.laser_disabled = not enabled

    def update_vision(self, vision_pkt: dict[str, Any], recv_ts: float) -> None:
        """Record latest vision payload and its receive timestamp."""
        self.latest_vision = vision_pkt
        self.latest_vision_ts = float(recv_ts)

    def fresh_vision(self, now: float) -> tuple[dict[str, Any] | None, str]:
        """Return (vision_for_scoring, laser_health); stale, disabled, or dot_found=False never scores."""
        if self.laser_disabled:
            return None, "not_fitted"
        if self.latest_vision is None or self.latest_vision_ts is None:
            return None, "stale"
        if (now - self.latest_vision_ts) > self.risk_cfg.max_live_age_s:
            return None, "stale"
        if not self.latest_vision.get("dot_found", False):
            return None, "fault"
        return self.latest_vision, "ok"

    def on_live_telemetry(
        self,
        packet: dict[str, Any],
        health_map: Mapping[str, str],
        baseline: Mapping[str, Any] | None,
        *,
        node_online: bool = True,
        last_live_age_s: float = 0.0,
        ml_output: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Evaluate risk on a live packet (never buffered) and persist to risk_events."""
        now = float(self._clock())
        self.latest_packet = packet
        self.latest_packet_ts = now
        row = dict(packet, recv_ts=now)
        self.recent_rows.append(row)
        vision_for_eval, laser_health = self.fresh_vision(now)
        effective_health = dict(health_map)
        if effective_health.get("laser") != "not_fitted":
            effective_health["laser"] = laser_health
        trend_w = self.risk_cfg.correlation.trend_window_s
        windows = tuple(dict.fromkeys((*self.feature_windows_s, trend_w)))
        rolling = compute_rolling_features(list(self.recent_rows), baseline, windows, now=now)
        feats = rolling[trend_w]
        result, self.state = evaluate_risk(
            self.node_id, packet, vision_for_eval, feats, effective_health, baseline, self.risk_cfg,
            self.state, node_online=node_online, last_live_age_s=last_live_age_s,
            rows=list(self.recent_rows), ml_output=ml_output, clock=self._clock,
        )
        if ml_output is None and self.ml_advisor is not None:
            try:
                result["ml"] = self.ml_advisor.advise(rolling, result["level"], baseline=baseline)
            except Exception as exc:  # noqa: BLE001
                logger.warning("ML advisor exception ignored (rules-only kept): %s", exc)
                result["ml"] = None
        result["recv_ts"] = now
        self.latest_result = result
        self._last_recorded_level = result["level"]
        self.storage.enqueue_risk_event(
            now, result["risk_index"], result["level"], result["confidence"],
            result["contributions"], result["rules_fired"], result.get("ml"),
        )
        if self.on_result is not None:
            self.on_result(result)
        return result

    def check_no_data(self, validator, last_live_age_s: float | None) -> dict[str, Any] | None:
        """Record a NO DATA risk event once when the node transitions offline or stale."""
        is_stale = (
            not validator.is_online()
            or last_live_age_s is None
            or last_live_age_s > self.risk_cfg.max_live_age_s
        )
        if not is_stale or self._last_recorded_level == "NO DATA":
            return None
        now = float(self._clock())
        result, self.state = evaluate_risk(
            self.node_id, self.latest_packet, None, {}, validator.current_health(),
            None, self.risk_cfg, self.state, node_online=False, last_live_age_s=last_live_age_s,
            clock=self._clock,
        )
        result["recv_ts"] = now
        self.latest_result = result
        self._last_recorded_level = "NO DATA"
        self.storage.enqueue_risk_event(
            now, None, "NO DATA", 0.0, [], [], None,
        )
        return result

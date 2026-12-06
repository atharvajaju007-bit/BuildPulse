"""Real database and risk-state query builders for FastAPI GET endpoints."""

from __future__ import annotations

import json
import time
from bisect import bisect_right
from typing import Any, Callable

from .baselines import get_active_baseline
from .config import AppConfig
from .mqtt_client import BuildPulseMqttClient
from .storage import StorageManager

ALL_HEALTH_SENSORS = ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo", "laser")
HISTORY_FIELD_OK_MAP: tuple[tuple[str, str], ...] = (
    ("rain_raw", "rain"),
    ("soil_raw", "soil"),
    ("water_raw", "water"),
    ("mq2_raw", "mq2"),
    ("temp_c", "dht"),
    ("humidity", "dht"),
    ("tilt_x_deg", "mpu"),
    ("tilt_y_deg", "mpu"),
    ("vib_g", "mpu"),
)


def _latest_vision(storage: StorageManager, now: float, max_age_s: float) -> tuple[dict[str, Any] | None, str]:
    rows = storage.query(
        "SELECT recv_ts, dot_found, dx_mm, dy_mm, confidence, tilt_est_deg FROM vision ORDER BY id DESC LIMIT 1"
    )
    if not rows:
        return None, "stale"
    r = rows[0]
    age_s = round(max(0.0, now - float(r["recv_ts"])), 1)
    vision_obj = {
        "dot_found": bool(r["dot_found"]),
        "dx_mm": r["dx_mm"],
        "dy_mm": r["dy_mm"],
        "tilt_est_deg": r["tilt_est_deg"],
        "confidence": r["confidence"],
        "age_s": age_s,
    }
    return vision_obj, ("ok" if age_s <= max_age_s else "stale")


def _live_age_and_online(
    storage: StorageManager,
    mqtt_client: BuildPulseMqttClient,
    cfg: AppConfig,
    now: float,
) -> tuple[float | None, bool, dict[str, Any] | None]:
    pkt_rows = storage.query(
        "SELECT recv_ts, raw_json FROM telemetry WHERE node_id = ? ORDER BY id DESC LIMIT 1",
        (cfg.node_id,),
    )
    latest_packet = json.loads(pkt_rows[0]["raw_json"]) if pkt_rows else None
    age_s = mqtt_client.health_snapshot()["last_packet_age_s"]
    if age_s is None and pkt_rows and not (latest_packet or {}).get("buffered", False):
        age_s = round(max(0.0, now - float(pkt_rows[0]["recv_ts"])), 3)
    stale_limit = cfg.stale_intervals * cfg.telemetry_interval_s
    node_online = (
        mqtt_client.validator._status_online
        and age_s is not None
        and age_s <= stale_limit
        and age_s <= cfg.risk.max_live_age_s
    )
    return age_s, node_online, latest_packet


def build_latest_response(
    storage: StorageManager,
    mqtt_client: BuildPulseMqttClient,
    cfg: AppConfig,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Build GET /api/latest from live validator, risk_events, telemetry, vision, and baseline."""
    now = float(clock())
    age_s, node_online, latest_packet = _live_age_and_online(storage, mqtt_client, cfg, now)
    active_base = get_active_baseline(storage, cfg.node_id, clock=clock)
    base_summary = (
        {"ts": active_base["ts"], "age_s": active_base["age_s"], "stable": active_base["stable"]}
        if active_base is not None
        else None
    )
    vision_obj, laser_health = _latest_vision(storage, now, cfg.risk.max_live_age_s)

    if not node_online or age_s is None:
        reason = "No packet received yet; node is offline" if age_s is None else f"No packet for {round(age_s)} s; node is offline"
        return {
            "node_id": cfg.node_id,
            "server_time": round(now, 3),
            "node_online": False,
            "last_packet_age_s": age_s,
            "level": "NO DATA",
            "risk_index": None,
            "confidence": 0.0,
            "reason": reason,
            "foundation_risk": False,
            "baseline": base_summary,
            "sensor_health": {k: "stale" for k in ALL_HEALTH_SENSORS},
            "packet": latest_packet,
            "vision": vision_obj,
            "ml": None,
        }

    risk_rows = storage.query(
        "SELECT risk_index, level, confidence, rules_fired_json, ml_json FROM risk_events ORDER BY id DESC LIMIT 1"
    )
    live_res = mqtt_client.risk_pipeline.latest_result if mqtt_client.risk_pipeline else None
    if risk_rows:
        rr = risk_rows[0]
        level = rr["level"]
        risk_index = rr["risk_index"] if level not in ("FAULT", "NO DATA") else None
        confidence = float(rr["confidence"])
        rules_fired = json.loads(rr["rules_fired_json"]) if rr["rules_fired_json"] else []
        ml_obj = json.loads(rr["ml_json"]) if rr["ml_json"] else None
    elif live_res:
        level, risk_index, confidence = live_res["level"], live_res["risk_index"], live_res["confidence"]
        rules_fired, ml_obj = live_res["rules_fired"], live_res.get("ml")
    else:
        level, risk_index, confidence, rules_fired, ml_obj = "FAULT", None, 0.0, [], None

    health = dict(mqtt_client.validator.current_health())
    health["laser"] = laser_health
    reason = None
    if level == "FAULT":
        bad = [k for k in cfg.risk.essential_sensors if health.get("mq2" if k == "gas" else k) != "ok"]
        reason = (live_res or {}).get("reason") or (
            f"Essential sensors not ok: {', '.join(bad)}" if bad else "No stable baseline available"
        )
    foundation_risk = (level not in ("FAULT", "NO DATA")) and any(
        r.get("id") == "rain_soil_tilt_correlation" for r in rules_fired
    )
    return {
        "node_id": cfg.node_id,
        "server_time": round(now, 3),
        "node_online": True,
        "last_packet_age_s": age_s,
        "level": level,
        "risk_index": risk_index,
        "confidence": confidence,
        "reason": reason,
        "foundation_risk": foundation_risk,
        "baseline": base_summary,
        "sensor_health": {k: health.get(k, "not_fitted") for k in ALL_HEALTH_SENSORS},
        "packet": latest_packet,
        "vision": vision_obj,
        "ml": ml_obj,
    }


def build_history_response(
    storage: StorageManager,
    cfg: AppConfig,
    minutes: int,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Build GET /api/history with ok:false masking and downsampling <= history_max_points."""
    now = float(clock())
    cutoff = now - minutes * 60.0
    tel_rows = storage.query(
        """
        SELECT ts, recv_ts, ok_json, rain_raw, soil_raw, water_raw, mq2_raw,
               temp_c, humidity, tilt_x_deg, tilt_y_deg, vib_g
        FROM telemetry
        WHERE node_id = ? AND (CASE WHEN ts > 0 THEN ts ELSE recv_ts END) BETWEEN ? AND ?
        ORDER BY (CASE WHEN ts > 0 THEN ts ELSE recv_ts END) ASC, id ASC
        """,
        (cfg.node_id, cutoff, now),
    )
    risk_rows = storage.query(
        "SELECT recv_ts, risk_index, level FROM risk_events WHERE recv_ts BETWEEN ? AND ? ORDER BY recv_ts ASC, id ASC",
        (cutoff - 5.0, now + 5.0),
    )
    risk_ts = [float(r["recv_ts"]) for r in risk_rows]

    points: list[dict[str, Any]] = []
    for row in tel_rows:
        t_val = int(row["ts"] if row["ts"] and int(row["ts"]) > 0 else row["recv_ts"])
        ok_map = json.loads(row["ok_json"]) if row["ok_json"] else {}
        idx = bisect_right(risk_ts, float(row["recv_ts"])) - 1
        r_info = risk_rows[idx] if idx >= 0 else None
        pt: dict[str, Any] = {
            "t": t_val,
            "risk_index": r_info["risk_index"] if r_info else None,
            "level": r_info["level"] if r_info else "NO DATA",
        }
        for col, ok_key in HISTORY_FIELD_OK_MAP:
            pt[col] = row[col] if bool(ok_map.get(ok_key, False)) else None
        points.append(pt)

    max_pts = cfg.history_max_points
    if len(points) > max_pts:
        step_s = max(1, round((minutes * 60) / max_pts))
        buckets: dict[int, dict[str, Any]] = {}
        for pt in points:
            b_idx = min(max_pts - 1, max(0, int((pt["t"] - cutoff) / step_s)))
            buckets[b_idx] = pt
        points = [buckets[k] for k in sorted(buckets)]
    else:
        step_s = round(cfg.telemetry_interval_s, 2)

    return {"minutes": int(minutes), "step_s": step_s, "points": points}


def build_explain_response(
    storage: StorageManager,
    mqtt_client: BuildPulseMqttClient,
    cfg: AppConfig,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Build GET /api/explain matching contract/api_examples/explain.json."""
    now = float(clock())
    age_s, node_online, latest_packet = _live_age_and_online(storage, mqtt_client, cfg, now)
    risk_rows = storage.query(
        "SELECT recv_ts, risk_index, level, confidence, contributions_json, rules_fired_json FROM risk_events ORDER BY id DESC LIMIT 1"
    )
    if not node_online or age_s is None or not risk_rows:
        return {
            "node_id": cfg.node_id,
            "ts": int((latest_packet or {}).get("ts") or now),
            "risk_index": None,
            "level": "NO DATA",
            "confidence": 0.0,
            "contributions": [],
            "bonus_points": 0.0,
            "rules_fired": [],
        }

    rr = risk_rows[0]
    contributions = json.loads(rr["contributions_json"]) if rr["contributions_json"] else []
    rules_fired = json.loads(rr["rules_fired_json"]) if rr["rules_fired_json"] else []
    bonus_points = (
        cfg.risk.correlation.bonus_points
        if any(r.get("id") == "rain_soil_tilt_correlation" for r in rules_fired)
        else 0.0
    )
    ts_val = int((latest_packet or {}).get("ts") or rr["recv_ts"])
    return {
        "node_id": cfg.node_id,
        "ts": ts_val,
        "risk_index": rr["risk_index"],
        "level": rr["level"],
        "confidence": float(rr["confidence"]),
        "contributions": contributions,
        "bonus_points": bonus_points,
        "rules_fired": rules_fired,
    }


def build_alerts_response(storage: StorageManager, limit: int) -> dict[str, Any]:
    """Build GET /api/alerts newest-first matching contract/api_examples/alerts.json."""
    rows = storage.query(
        "SELECT id, ts, level, title, channels_json, result_json FROM alerts ORDER BY ts DESC, id DESC LIMIT ?",
        (int(limit),),
    )
    items: list[dict[str, Any]] = []
    for row in rows:
        channels = json.loads(row["channels_json"]) if row["channels_json"] else {}
        details = ""
        if row["result_json"]:
            parsed = json.loads(row["result_json"])
            details = parsed.get("details", "") if isinstance(parsed, dict) else str(parsed)
        items.append({
            "id": int(row["id"]),
            "ts": float(row["ts"]),
            "level": row["level"],
            "title": row["title"],
            "details": details,
            "channels": channels,
        })
    return {"alerts": items}

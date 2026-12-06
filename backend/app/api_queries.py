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
LEVEL_PRIORITY: dict[str, int] = {
    "Critical": 5,
    "High": 4,
    "Moderate": 3,
    "FAULT": 2,
    "NO DATA": 1,
    "Safe": 0,
}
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


def _latest_vision(
    storage: StorageManager,
    mqtt_client: BuildPulseMqttClient,
    now: float,
    max_age_s: float,
) -> tuple[dict[str, Any] | None, str]:
    rows = storage.query(
        "SELECT recv_ts, dot_found, dx_mm, dy_mm, confidence, tilt_est_deg FROM vision ORDER BY id DESC LIMIT 1"
    )
    pipe = mqtt_client.risk_pipeline
    mem_v = pipe.latest_vision if pipe else None
    mem_ts = pipe.latest_vision_ts if pipe else None

    if mem_v is not None and mem_ts is not None and (not rows or mem_ts >= float(rows[0]["recv_ts"])):
        age_s = round(max(0.0, now - mem_ts), 1)
        dot_found = bool(mem_v["dot_found"])
        vision_obj = {
            "dot_found": dot_found,
            "dx_mm": mem_v.get("dx_mm"),
            "dy_mm": mem_v.get("dy_mm"),
            "tilt_est_deg": mem_v.get("tilt_est_deg"),
            "confidence": mem_v.get("confidence"),
            "age_s": age_s,
        }
    elif rows:
        r = rows[0]
        age_s = round(max(0.0, now - float(r["recv_ts"])), 1)
        dot_found = bool(r["dot_found"])
        vision_obj = {
            "dot_found": dot_found,
            "dx_mm": r["dx_mm"],
            "dy_mm": r["dy_mm"],
            "tilt_est_deg": r["tilt_est_deg"],
            "confidence": r["confidence"],
            "age_s": age_s,
        }
    else:
        return None, "stale"

    if pipe is not None and pipe.laser_disabled:
        return vision_obj, "not_fitted"
    if age_s > max_age_s:
        return vision_obj, "stale"
    return vision_obj, ("ok" if dot_found else "fault")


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
    db_packet = json.loads(pkt_rows[0]["raw_json"]) if pkt_rows else None
    db_recv_ts = float(pkt_rows[0]["recv_ts"]) if pkt_rows else None

    pipe = mqtt_client.risk_pipeline
    if pipe is not None and pipe.latest_packet is not None and pipe.latest_packet_ts is not None:
        if db_recv_ts is None or pipe.latest_packet_ts >= db_recv_ts:
            latest_packet = pipe.latest_packet
        else:
            latest_packet = db_packet
    else:
        latest_packet = db_packet

    age_s = mqtt_client.health_snapshot()["last_packet_age_s"]
    if age_s is None and pkt_rows and not (db_packet or {}).get("buffered", False):
        age_s = round(max(0.0, now - db_recv_ts), 3)
    stale_limit = cfg.stale_intervals * cfg.telemetry_interval_s
    node_online = (
        mqtt_client.validator._status_online
        and age_s is not None
        and age_s <= stale_limit
        and age_s <= cfg.risk.max_live_age_s
    )
    return age_s, node_online, latest_packet


def _select_latest_risk(
    storage: StorageManager,
    mqtt_client: BuildPulseMqttClient,
) -> dict[str, Any] | None:
    """Prefer newer in-memory risk_pipeline.latest_result over lagging async DB writes."""
    risk_rows = storage.query(
        "SELECT recv_ts, risk_index, level, confidence, contributions_json, rules_fired_json, ml_json "
        "FROM risk_events ORDER BY id DESC LIMIT 1"
    )
    live_res = mqtt_client.risk_pipeline.latest_result if mqtt_client.risk_pipeline else None

    if live_res is not None:
        live_ts = float(live_res.get("recv_ts") or 0.0)
        if not risk_rows or live_ts >= float(risk_rows[0]["recv_ts"]):
            return live_res

    if not risk_rows:
        return None
    rr = risk_rows[0]
    return {
        "recv_ts": float(rr["recv_ts"]),
        "risk_index": rr["risk_index"],
        "level": rr["level"],
        "confidence": float(rr["confidence"]),
        "contributions": json.loads(rr["contributions_json"]) if rr["contributions_json"] else [],
        "rules_fired": json.loads(rr["rules_fired_json"]) if rr["rules_fired_json"] else [],
        "ml": json.loads(rr["ml_json"]) if rr["ml_json"] else None,
        "reason": None,
    }


def build_latest_response(
    storage: StorageManager,
    mqtt_client: BuildPulseMqttClient,
    cfg: AppConfig,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Build GET /api/latest from live validator, in-memory/DB risk_events, vision, and baseline."""
    now = float(clock())
    age_s, node_online, latest_packet = _live_age_and_online(storage, mqtt_client, cfg, now)
    active_base = get_active_baseline(storage, cfg.node_id, clock=clock)
    base_summary = (
        {"ts": active_base["ts"], "age_s": active_base["age_s"], "stable": active_base["stable"]}
        if active_base is not None
        else None
    )
    vision_obj, laser_health = _latest_vision(storage, mqtt_client, now, cfg.risk.max_live_age_s)

    if not node_online or age_s is None:
        reason = "No packet received yet; node is offline" if age_s is None else f"No packet for {round(age_s)} s; node is offline"
        offline_health = dict(mqtt_client.validator.current_health())
        offline_health["laser"] = "stale" if (vision_obj is not None or cfg.expected_sensors.get("laser", False)) else "not_fitted"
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
            "sensor_health": {k: offline_health.get(k, "not_fitted") for k in ALL_HEALTH_SENSORS},
            "packet": latest_packet,
            "vision": vision_obj,
            "ml": None,
        }

    selected = _select_latest_risk(storage, mqtt_client)
    if selected is not None:
        level = selected["level"]
        risk_index = selected["risk_index"] if level not in ("FAULT", "NO DATA") else None
        confidence = float(selected["confidence"])
        rules_fired = selected["rules_fired"]
        raw_ml = selected.get("ml")
        ml_obj = (
            {k: raw_ml.get(k) for k in ("anomaly_score", "level", "agrees", "review")}
            if isinstance(raw_ml, dict)
            else None
        )
    else:
        level, risk_index, confidence, rules_fired, ml_obj = "FAULT", None, 0.0, [], None

    health = dict(mqtt_client.validator.current_health())
    health["laser"] = laser_health
    reason = None
    if level == "FAULT":
        bad = [k for k in cfg.risk.essential_sensors if health.get("mq2" if k == "gas" else k) != "ok"]
        reason = (selected or {}).get("reason") or (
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


def _bucket_rank(pt: dict[str, Any]) -> tuple[int, float, int]:
    return (
        LEVEL_PRIORITY.get(str(pt.get("level")), 0),
        float(pt["risk_index"]) if pt.get("risk_index") is not None else -1.0,
        int(pt["t"]),
    )


def build_history_response(
    storage: StorageManager,
    cfg: AppConfig,
    minutes: int,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Build GET /api/history with ok:false masking and peak/severity-preserving downsampling."""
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
            existing = buckets.get(b_idx)
            if existing is None or _bucket_rank(pt) > _bucket_rank(existing):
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
    """Build GET /api/explain matching contract/api_examples/explain.json (prefers fresher memory)."""
    now = float(clock())
    age_s, node_online, latest_packet = _live_age_and_online(storage, mqtt_client, cfg, now)
    selected = _select_latest_risk(storage, mqtt_client)
    if not node_online or age_s is None or selected is None:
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

    contributions = selected["contributions"]
    rules_fired = selected["rules_fired"]
    bonus_points = selected.get("bonus_points")
    if bonus_points is None:
        bonus_points = (
            cfg.risk.correlation.bonus_points
            if any(r.get("id") == "rain_soil_tilt_correlation" for r in rules_fired)
            else 0.0
        )
    ts_val = int((latest_packet or {}).get("ts") or selected["recv_ts"])
    return {
        "node_id": cfg.node_id,
        "ts": ts_val,
        "risk_index": selected["risk_index"],
        "level": selected["level"],
        "confidence": float(selected["confidence"]),
        "contributions": contributions,
        "bonus_points": float(bonus_points),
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

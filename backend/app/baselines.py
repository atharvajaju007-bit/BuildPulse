"""Baseline storage queries, active baseline lookup, and offline session computation."""

from __future__ import annotations

import json
import statistics
import time
from typing import Any, Callable

from .storage import StorageManager

# Maps baseline sensor key -> (telemetry column, ok_json key)
BASELINE_SENSOR_MAP: dict[str, tuple[str, str]] = {
    "rain": ("rain_raw", "rain"),
    "soil": ("soil_raw", "soil"),
    "water": ("water_raw", "water"),
    "mq2": ("mq2_raw", "mq2"),
    "temp_c": ("temp_c", "dht"),
    "tilt_x_deg": ("tilt_x_deg", "mpu"),
    "tilt_y_deg": ("tilt_y_deg", "mpu"),
    "vib_g": ("vib_g", "mpu"),
    "piezo_peak": ("piezo_peak", "piezo"),
}


def _median_and_mad(values: list[float]) -> dict[str, float]:
    med = float(statistics.median(values))
    mad = float(statistics.median([abs(v - med) for v in values]))
    return {"median": round(med, 6), "mad": round(mad, 6)}


def get_active_baseline(
    storage: StorageManager,
    node_id: str,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any] | None:
    """Return the latest stable baseline formatted for GET /api/baseline."""
    rows = storage.query(
        """
        SELECT node_id, ts, stable, n_samples, fw, data_json
        FROM baselines
        WHERE node_id = ? AND stable = 1
        ORDER BY ts DESC, id DESC
        LIMIT 1
        """,
        (node_id,),
    )
    if not rows:
        return None
    row = rows[0]
    payload = json.loads(row["data_json"])
    sensors = payload["sensors"] if isinstance(payload, dict) and "sensors" in payload else payload
    source = payload.get("source", "esp32") if isinstance(payload, dict) else "esp32"
    ts_val = int(row["ts"])
    age_s = round(max(0.0, clock() - ts_val), 1) if ts_val > 0 else None
    return {
        "node_id": row["node_id"],
        "ts": ts_val,
        "age_s": age_s,
        "stable": bool(row["stable"]),
        "n_samples": int(row["n_samples"]),
        "fw": row["fw"],
        "source": source,
        "sensors": sensors,
    }


def compute_baseline_from_session(
    storage: StorageManager,
    node_id: str,
    start_ts: float,
    end_ts: float,
    fw: str = "offline",
    save: bool = False,
) -> dict[str, Any]:
    """Compute per-sensor median and MAD over telemetry in [start_ts, end_ts]."""
    cols = ", ".join({col for col, _ in BASELINE_SENSOR_MAP.values()})
    rows = storage.query(
        f"""
        SELECT ts, recv_ts, ok_json, {cols}
        FROM telemetry
        WHERE node_id = ?
          AND (CASE WHEN ts > 0 THEN ts ELSE recv_ts END) BETWEEN ? AND ?
        ORDER BY (CASE WHEN ts > 0 THEN ts ELSE recv_ts END) ASC, id ASC
        """,
        (node_id, float(start_ts), float(end_ts)),
    )
    if not rows:
        raise ValueError(f"No telemetry rows found for {node_id} in [{start_ts}, {end_ts}]")

    collected: dict[str, list[float]] = {key: [] for key in BASELINE_SENSOR_MAP}
    for row in rows:
        ok_map = json.loads(row["ok_json"]) if row["ok_json"] else {}
        for key, (col_name, ok_key) in BASELINE_SENSOR_MAP.items():
            if not bool(ok_map.get(ok_key, False)):
                continue
            val = row[col_name]
            if val is not None:
                collected[key].append(float(val))

    sensors = {key: _median_and_mad(vals) for key, vals in collected.items() if vals}
    last_row = rows[-1]
    effective_ts = int(last_row["ts"] if last_row["ts"] > 0 else last_row["recv_ts"])
    baseline_doc = {
        "schema_version": 1,
        "node_id": node_id,
        "ts": effective_ts,
        "stable": True,
        "n_samples": len(rows),
        "fw": fw,
        "source": "offline",
        "sensors": sensors,
    }
    if save:
        storage.enqueue_baseline(baseline_doc, json.dumps(baseline_doc, separators=(",", ":")))
        storage.flush()
    return baseline_doc

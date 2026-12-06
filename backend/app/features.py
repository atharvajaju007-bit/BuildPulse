"""Pure rolling-window feature extraction shared by risk engine, ML, and replay."""

from __future__ import annotations

import json
import math
import statistics
import time
from typing import Any, Callable, Mapping, Sequence


def vibration_rms_without_gravity(samples_g: Sequence[float]) -> float | None:
    """Compute RMS vibration after subtracting mean DC gravity component."""
    clean = [float(x) for x in samples_g if x is not None and math.isfinite(float(x))]
    if not clean:
        return None
    mean_g = sum(clean) / len(clean)
    return math.sqrt(sum((x - mean_g) ** 2 for x in clean) / len(clean))

# Maps telemetry numeric field -> (ok_json key, baseline sensors key)
FIELD_SENSOR_MAP: dict[str, tuple[str, str]] = {
    "rain_raw": ("rain", "rain"),
    "soil_raw": ("soil", "soil"),
    "water_raw": ("water", "water"),
    "mq2_raw": ("mq2", "mq2"),
    "temp_c": ("dht", "temp_c"),
    "humidity": ("dht", "humidity"),
    "tilt_x_deg": ("mpu", "tilt_x_deg"),
    "tilt_y_deg": ("mpu", "tilt_y_deg"),
    "vib_g": ("mpu", "vib_g"),
    "piezo_peak": ("piezo", "piezo_peak"),
    "piezo_bursts": ("piezo", "piezo_bursts"),
}


def _row_ts(row: Mapping[str, Any]) -> float | None:
    ts = row.get("ts") if hasattr(row, "get") else row["ts"]
    recv_ts = row.get("recv_ts") if hasattr(row, "get") else (row["recv_ts"] if "recv_ts" in row.keys() else None)
    if ts is not None and float(ts) > 0:
        return float(ts)
    if recv_ts is not None:
        return float(recv_ts)
    return None


def _row_ok_map(row: Mapping[str, Any]) -> dict[str, Any]:
    if "ok" in row and isinstance(row["ok"], dict):
        return row["ok"]
    ok_raw = row["ok_json"] if "ok_json" in row else None
    if isinstance(ok_raw, str) and ok_raw:
        return json.loads(ok_raw)
    return {}


def _ols_slope_per_min(times: list[float], values: list[float]) -> float | None:
    t0 = times[0]
    x = [(t - t0) / 60.0 for t in times]
    x_mean = sum(x) / len(x)
    denom = sum((xi - x_mean) ** 2 for xi in x)
    if denom == 0.0:
        return None
    y_mean = sum(values) / len(values)
    numer = sum((xi - x_mean) * (yi - y_mean) for xi, yi in zip(x, values))
    return numer / denom


def _robust_dev(median_val: float, baseline: Mapping[str, Any] | None, field: str, base_key: str) -> float | None:
    if not baseline:
        return None
    sensors = baseline.get("sensors", {})
    entry = sensors.get(base_key) or sensors.get(field)
    if not entry:
        return None
    b_med = float(entry["median"])
    b_mad = float(entry["mad"])
    if b_mad > 0.0:
        return (median_val - b_med) / b_mad
    return 0.0 if median_val == b_med else None


def _empty_stats() -> dict[str, float | int | None]:
    return {
        "count": 0,
        "latest": None,
        "median": None,
        "std": None,
        "slope_per_min": None,
        "robust_dev": None,
        "rate_of_change": None,
    }


def compute_features(
    rows: Sequence[Mapping[str, Any]],
    baseline: Mapping[str, Any] | None,
    window: float,
    now: float | None = None,
    *,
    clock: Callable[[], float] = time.time,
) -> dict[str, dict[str, float | int | None]]:
    """Compute per-sensor stats over [now - window, now], ignoring ok:false values.

    rate_of_change is (last - first) / dt_seconds; slope_per_min is OLS slope per minute.
    """
    ref_now = float(clock() if now is None else now)
    cutoff = ref_now - float(window)

    points: dict[str, list[tuple[float, float]]] = {field: [] for field in FIELD_SENSOR_MAP}
    for row in rows:
        t = _row_ts(row)
        if t is None or t < cutoff or t > ref_now:
            continue
        ok_map = _row_ok_map(row)
        for field, (ok_key, _) in FIELD_SENSOR_MAP.items():
            if not bool(ok_map.get(ok_key, False)):
                continue
            val = row[field] if field in row else None
            if val is not None:
                points[field].append((t, float(val)))

    result: dict[str, dict[str, float | int | None]] = {}
    for field, (_, base_key) in FIELD_SENSOR_MAP.items():
        series = sorted(points[field], key=lambda item: item[0])
        if not series:
            result[field] = _empty_stats()
            continue
        ts_list = [p[0] for p in series]
        vals = [p[1] for p in series]
        med = float(statistics.median(vals))
        latest = vals[-1]
        rdev = _robust_dev(med, baseline, field, base_key)
        if len(vals) == 1:
            result[field] = {
                "count": 1,
                "latest": latest,
                "median": med,
                "std": None,
                "slope_per_min": None,
                "robust_dev": rdev,
                "rate_of_change": None,
            }
            continue
        dt_s = ts_list[-1] - ts_list[0]
        result[field] = {
            "count": len(vals),
            "latest": latest,
            "median": med,
            "std": float(statistics.stdev(vals)),
            "slope_per_min": _ols_slope_per_min(ts_list, vals),
            "robust_dev": rdev,
            "rate_of_change": ((vals[-1] - vals[0]) / dt_s) if dt_s > 0.0 else None,
        }
    return result


def compute_rolling_features(
    rows: Sequence[Mapping[str, Any]],
    baseline: Mapping[str, Any] | None,
    windows: Sequence[int] = (30, 300, 1800),
    now: float | None = None,
    *,
    clock: Callable[[], float] = time.time,
) -> dict[int, dict[str, dict[str, float | int | None]]]:
    """Compute features across all configured rolling windows (30 s, 5 min, 30 min)."""
    ref_now = float(clock() if now is None else now)
    return {int(w): compute_features(rows, baseline, float(w), ref_now) for w in windows}

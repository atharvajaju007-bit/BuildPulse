"""Tests for B5: rolling-window pure feature computation."""

from __future__ import annotations

import math

from backend.app.config import load_config
from backend.app.features import compute_features, compute_rolling_features


def _row(ts: float, soil_raw: float | None = 2400.0, soil_ok: bool = True, rain_raw: float | None = 3100.0) -> dict:
    return {
        "ts": ts,
        "rain_raw": rain_raw,
        "soil_raw": soil_raw,
        "water_raw": 0,
        "mq2_raw": 1500,
        "temp_c": 28.4,
        "humidity": 55.2,
        "tilt_x_deg": 0.0,
        "tilt_y_deg": 0.0,
        "vib_g": 0.0,
        "piezo_peak": None,
        "piezo_bursts": None,
        "ok": {
            "rain": True,
            "soil": soil_ok,
            "water": True,
            "mq2": True,
            "dht": True,
            "mpu": True,
            "piezo": False,
        },
    }


def test_synthetic_ramp_exact_slope_per_minute() -> None:
    baseline = {
        "sensors": {
            "soil": {"median": 2000.0, "mad": 10.0},
            "rain": {"median": 3100.0, "mad": 5.0},
        }
    }
    # 5-minute synthetic ramp: soil decreases by 60.0 per minute (slope_per_min == -60.0)
    t0 = 10_000.0
    rows = [_row(t0 + i * 30.0, soil_raw=2400.0 - 30.0 * i) for i in range(11)]  # 0..300 s

    feats = compute_features(rows, baseline, window=300, now=t0 + 300.0)
    soil = feats["soil_raw"]
    assert soil["count"] == 11
    assert math.isclose(soil["slope_per_min"], -60.0, rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(soil["rate_of_change"], -1.0, rel_tol=1e-9, abs_tol=1e-9)
    assert soil["median"] == 2250.0
    assert math.isclose(soil["robust_dev"], (2250.0 - 2000.0) / 10.0, rel_tol=1e-9)
    assert soil["std"] is not None and soil["std"] > 0.0


def test_empty_single_row_and_ok_false_handling() -> None:
    baseline = {"sensors": {"rain": {"median": 3100.0, "mad": 5.0}, "water": {"median": 0.0, "mad": 0.0}}}
    assert compute_features([], baseline, window=30, now=1000.0)["rain_raw"]["count"] == 0
    assert compute_features([], baseline, window=30, now=1000.0)["rain_raw"]["median"] is None

    single = compute_features([_row(995.0)], baseline, window=30, now=1000.0)
    assert single["rain_raw"]["count"] == 1
    assert single["rain_raw"]["median"] == 3100.0
    assert single["rain_raw"]["std"] is None
    assert single["rain_raw"]["slope_per_min"] is None
    assert single["water_raw"]["robust_dev"] == 0.0  # mad==0 at baseline median does not crash

    # ok=false values must be ignored completely
    rows = [
        _row(1000.0, soil_raw=2000.0, soil_ok=True),
        _row(1030.0, soil_raw=9999.0, soil_ok=False),
        _row(1060.0, soil_raw=2060.0, soil_ok=True),
    ]
    feats = compute_features(rows, baseline, window=300, now=1060.0)
    assert feats["soil_raw"]["count"] == 2
    assert math.isclose(feats["soil_raw"]["slope_per_min"], 60.0, rel_tol=1e-9)
    assert feats["piezo_peak"]["count"] == 0  # ok.piezo is false


def test_rolling_windows_from_config_and_injectable_clock() -> None:
    cfg = load_config()
    assert cfg.feature_windows_s == (30, 300, 1800)
    now = 5000.0
    rows = [_row(now - 1000.0, rain_raw=3000.0), _row(now - 10.0, rain_raw=3100.0)]
    rolled = compute_rolling_features(rows, None, windows=cfg.feature_windows_s, clock=lambda: now)
    assert rolled[30]["rain_raw"]["count"] == 1
    assert rolled[300]["rain_raw"]["count"] == 1
    assert rolled[1800]["rain_raw"]["count"] == 2

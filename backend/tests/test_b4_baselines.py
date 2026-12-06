"""Tests for B4: baseline history, latest stable wins, offline helper, and /api/baseline."""

from __future__ import annotations

import json
from dataclasses import replace

from fastapi.testclient import TestClient

from backend.app.baselines import compute_baseline_from_session, get_active_baseline
from backend.app.config import load_config
from backend.app.main import create_app
from backend.app.storage import StorageManager


class FakeClock:
    def __init__(self, initial: float = 1_796_434_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _baseline_msg(ts: int, stable: bool, rain_median: float = 3100.0) -> dict:
    return {
        "schema_version": 1,
        "node_id": "pillar1",
        "ts": ts,
        "fw": "0.1.0",
        "n_samples": 60,
        "stable": stable,
        "sensors": {
            "rain": {"median": rain_median, "mad": 6},
            "soil": {"median": 2400, "mad": 8},
            "water": {"median": 0, "mad": 0},
            "mq2": {"median": 1500, "mad": 12},
            "temp_c": {"median": 28.4, "mad": 0.2},
        },
    }


def test_latest_stable_wins_and_unstable_stored_but_unused(tmp_path) -> None:
    clock = FakeClock(1_796_434_000.0)
    cfg = replace(load_config(), stub_mode=False, db_path=tmp_path / "b4.db")
    app = create_app(config=cfg, clock=clock, start_mqtt=False)
    storage: StorageManager = app.state.storage

    with TestClient(app) as client:
        assert client.get("/api/baseline").status_code == 404

        b1 = _baseline_msg(1_796_432_000, stable=True, rain_median=3050)
        b2 = _baseline_msg(1_796_433_000, stable=True, rain_median=3100)
        b3_unstable = _baseline_msg(1_796_433_500, stable=False, rain_median=999)
        for b in (b1, b2, b3_unstable):
            storage.enqueue_baseline(b, json.dumps(b))
        assert storage.flush() is True

        # Full history is kept in SQLite
        assert storage.query("SELECT COUNT(*) FROM baselines")[0][0] == 3

        resp = client.get("/api/baseline")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ts"] == 1_796_433_000
        assert body["age_s"] == 1000.0
        assert body["stable"] is True
        assert body["source"] == "esp32"
        assert body["sensors"]["rain"]["median"] == 3100

        clock.advance(12.5)
        assert client.get("/api/baseline").json()["age_s"] == 1012.5


def test_offline_baseline_helper_ignores_bad_ok_and_saves_when_requested(tmp_path) -> None:
    cfg = load_config()
    storage = StorageManager(tmp_path / "b4_offline.db")
    storage.start()
    try:
        base_pkt = json.loads((cfg.repo_root / "contract" / "examples" / "healthy.json").read_text(encoding="utf-8"))
        # 3 samples inside [1000, 1010] and 1 outside
        samples = [
            (1000, 3100, 2400, True),
            (1005, 3110, 9999, False),  # soil ok=false -> ignored; rain ok=true
            (1010, 3120, 2420, True),
            (2000, 500, 500, True),  # outside session range
        ]
        for idx, (ts, rain, soil, soil_ok) in enumerate(samples):
            pkt = dict(base_pkt)
            pkt["seq"] = idx
            pkt["ts"] = ts
            pkt["rain_raw"] = rain
            pkt["soil_raw"] = soil
            pkt["ok"] = dict(base_pkt["ok"], soil=soil_ok)
            storage.enqueue_telemetry(pkt, recv_ts=float(ts), raw_json=json.dumps(pkt))
        assert storage.flush() is True

        computed = compute_baseline_from_session(storage, "pillar1", 1000.0, 1010.0, save=False)
        assert computed["n_samples"] == 3
        assert computed["sensors"]["rain"] == {"median": 3110.0, "mad": 10.0}
        assert computed["sensors"]["soil"] == {"median": 2410.0, "mad": 10.0}
        assert "tilt_x_deg" not in computed["sensors"]  # mpu ok=false
        assert get_active_baseline(storage, "pillar1") is None

        compute_baseline_from_session(storage, "pillar1", 1000.0, 1010.0, save=True)
        active = get_active_baseline(storage, "pillar1", clock=FakeClock(1050.0))
        assert active is not None
        assert active["source"] == "offline"
        assert active["age_s"] == 40.0
        assert active["sensors"]["rain"]["median"] == 3110.0
    finally:
        storage.stop()

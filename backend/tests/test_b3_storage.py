"""Tests for B3: SQLite WAL mode, exact schema, single-writer queue, and append-only storage."""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from types import SimpleNamespace

from backend.app.config import load_config
from backend.app.mqtt_client import BuildPulseMqttClient
from backend.app.storage import StorageManager

EXPECTED_COLUMNS = {
    "telemetry": [
        "id", "node_id", "seq", "ts", "recv_ts", "uptime_ms",
        "rain_raw", "soil_raw", "water_raw", "mq2_raw",
        "temp_c", "humidity", "tilt_x_deg", "tilt_y_deg", "vib_g",
        "piezo_peak", "piezo_bursts", "ok_json", "mode", "local_alert", "fw", "raw_json",
    ],
    "vision": ["id", "recv_ts", "ts", "dot_found", "dx_mm", "dy_mm", "confidence", "tilt_est_deg"],
    "baselines": ["id", "node_id", "ts", "stable", "n_samples", "fw", "data_json"],
    "risk_events": ["id", "recv_ts", "risk_index", "level", "confidence", "contributions_json", "rules_fired_json", "ml_json"],
    "alerts": ["id", "ts", "level", "title", "channels_json", "result_json"],
    "commands": ["id", "ts", "cmd_json", "ack_json"],
    "labels": ["id", "session_id", "start_ts", "end_ts", "label", "notes"],
    "rejected": ["id", "recv_ts", "topic", "reason", "payload"],
}


class FakeClock:
    def __init__(self, initial: float = 5_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_sqlite_wal_and_exact_schema(tmp_path) -> None:
    db_path = tmp_path / "buildpulse.db"
    storage = StorageManager(db_path)
    storage.start()
    try:
        assert storage.query("PRAGMA journal_mode;")[0][0].lower() == "wal"
        assert storage.writer_pragmas["journal_mode"].lower() == "wal"
        assert storage.writer_pragmas["synchronous"] == 1  # NORMAL
        indexes = [r[1] for r in storage.query("PRAGMA index_list('telemetry');")]
        assert "idx_telemetry_recv" in indexes
        for table, expected_cols in EXPECTED_COLUMNS.items():
            cols = [r[1] for r in storage.query(f"PRAGMA table_info('{table}');")]
            assert cols == expected_cols
    finally:
        storage.stop()


def test_append_only_telemetry_vision_baseline_and_rejected(tmp_path) -> None:
    cfg = replace(load_config(), db_path=tmp_path / "buildpulse.db")
    clock = FakeClock(12345.5)
    storage = StorageManager(cfg.db_path)
    storage.start()
    try:
        mqtt_client = BuildPulseMqttClient(cfg, clock=clock, storage=storage)
        ex_dir = cfg.repo_root / "contract" / "examples"
        msg_dir = cfg.repo_root / "contract" / "message_examples"

        healthy_raw = (ex_dir / "healthy_full.json").read_text(encoding="utf-8")
        unsynced = json.loads((ex_dir / "healthy.json").read_text(encoding="utf-8"))
        unsynced["ts"] = 0
        unsynced_raw = json.dumps(unsynced)
        vision_raw = (msg_dir / "vision_ok.json").read_text(encoding="utf-8")
        baseline_raw = (msg_dir / "baseline_stable.json").read_text(encoding="utf-8")

        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=healthy_raw.encode()))
        clock.advance(2.5)
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=unsynced_raw.encode()))
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.telemetry_topic, payload=b"{bad json"))
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.vision_topic, payload=vision_raw.encode()))
        mqtt_client._on_message(mqtt_client.client, None, SimpleNamespace(topic=mqtt_client.baseline_topic, payload=baseline_raw.encode()))
        assert storage.flush() is True

        rows = storage.query("SELECT node_id, seq, ts, recv_ts, local_alert, raw_json FROM telemetry ORDER BY id")
        assert len(rows) == 2
        assert (rows[0]["seq"], rows[0]["recv_ts"], rows[0]["raw_json"]) == (1043, 12345.5, healthy_raw)
        assert (rows[1]["ts"], rows[1]["recv_ts"], rows[1]["raw_json"]) == (0, 12348.0, unsynced_raw)

        rej = storage.query("SELECT recv_ts, topic, reason, payload FROM rejected")
        assert len(rej) == 1
        assert rej[0]["topic"] == mqtt_client.telemetry_topic
        assert "invalid json" in rej[0]["reason"]
        assert rej[0]["payload"] == "{bad json"

        vis = storage.query("SELECT dot_found, dx_mm, confidence FROM vision")
        assert len(vis) == 1 and vis[0]["dot_found"] == 1
        base = storage.query("SELECT node_id, stable, n_samples FROM baselines")
        assert len(base) == 1 and base[0]["stable"] == 1 and base[0]["n_samples"] == 60
    finally:
        storage.stop()


def test_concurrent_enqueues_never_lock_database(tmp_path) -> None:
    cfg = load_config()
    storage = StorageManager(tmp_path / "concurrent.db")
    storage.start()
    try:
        pkt = json.loads((cfg.repo_root / "contract" / "examples" / "healthy.json").read_text(encoding="utf-8"))
        raw = json.dumps(pkt)

        def _worker(offset: int) -> None:
            for i in range(10):
                p = dict(pkt, seq=offset * 10 + i)
                storage.enqueue_telemetry(p, recv_ts=1000.0 + i, raw_json=raw)

        threads = [threading.Thread(target=_worker, args=(t,)) for t in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert storage.flush() is True
        assert storage.query("SELECT COUNT(*) FROM telemetry")[0][0] == 50
    finally:
        storage.stop()

"""Deterministic CSV replay through validation, B5 features, B6 risk engine, and B3 storage."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from .baselines import get_active_baseline
from .config import AppConfig, load_config
from .risk_engine import RiskPipeline
from .storage import StorageManager
from .validation import SENSOR_FIELDS, TelemetryValidator

INT_FIELDS = {"schema_version", "seq", "ts", "uptime_ms", "rain_raw", "soil_raw", "water_raw", "mq2_raw", "piezo_peak", "piezo_bursts", "rssi_dbm", "free_heap", "boot_count"}
FLOAT_FIELDS = {"temp_c", "humidity", "tilt_x_deg", "tilt_y_deg", "vib_g"}
BOOL_FIELDS = {"local_alert", "buffered"}


class ReplayClock:
    """Deterministic injectable clock driven by replayed packet timestamps."""

    def __init__(self, start_ts: float = 0.0) -> None:
        self.now = start_ts

    def __call__(self) -> float:
        return self.now

    def set(self, ts: float) -> None:
        self.now = float(ts)


def _parse_cell(key: str, raw: Any) -> Any:
    if raw is None:
        return None
    if isinstance(raw, str):
        s = raw.strip()
        if s == "" or s.lower() in ("nan", "null", "none"):
            return None
        if key in INT_FIELDS:
            return int(float(s))
        if key in FLOAT_FIELDS:
            val = float(s)
            return None if math.isnan(val) else val
        if key in BOOL_FIELDS:
            return s.lower() in ("1", "true", "yes")
        return s
    if isinstance(raw, float) and math.isnan(raw):
        return None
    return raw


def row_to_packet(row: Mapping[str, Any], default_node_id: str, seq_fallback: int) -> tuple[dict[str, Any], float, str | None]:
    """Convert a CSV row mapping into a contract telemetry dict, timestamp, and optional label."""
    if row.get("raw_json"):
        pkt = json.loads(str(row["raw_json"]))
        ts_val = float(pkt.get("ts") or row.get("recv_ts") or 0.0)
        label = str(row["label"]).strip() if row.get("label") not in (None, "") else None
        return pkt, ts_val, label

    pkt: dict[str, Any] = {
        "schema_version": _parse_cell("schema_version", row.get("schema_version")) or 1,
        "node_id": str(row.get("node_id") or default_node_id),
        "seq": _parse_cell("seq", row.get("seq")),
        "ts": _parse_cell("ts", row.get("ts")) or 0,
        "uptime_ms": _parse_cell("uptime_ms", row.get("uptime_ms")) or seq_fallback * 2500,
        "mode": str(row.get("mode") or "normal"),
        "local_alert": bool(_parse_cell("local_alert", row.get("local_alert")) or False),
        "fw": str(row.get("fw") or "0.1.0"),
    }
    if pkt["seq"] is None:
        pkt["seq"] = seq_fallback
    for f in ("rain_raw", "soil_raw", "water_raw", "mq2_raw", "temp_c", "humidity", "tilt_x_deg", "tilt_y_deg", "vib_g", "piezo_peak", "piezo_bursts"):
        pkt[f] = _parse_cell(f, row.get(f))
    for opt in ("buffered", "rssi_dbm", "free_heap", "boot_count"):
        if opt in row and row.get(opt) not in (None, ""):
            pkt[opt] = _parse_cell(opt, row.get(opt))

    if row.get("ok_json"):
        pkt["ok"] = json.loads(str(row["ok_json"]))
    else:
        ok_map: dict[str, bool] = {}
        for sensor, fields in SENSOR_FIELDS.items():
            col = f"ok_{sensor}"
            if col in row and row.get(col) not in (None, ""):
                ok_map[sensor] = str(row[col]).strip().lower() in ("1", "true", "yes")
            else:
                ok_map[sensor] = all(pkt.get(f) is not None for f in fields)
        pkt["ok"] = ok_map

    recv_ts = _parse_cell("temp_c", row.get("recv_ts"))
    ts_val = float(pkt["ts"] if pkt["ts"] > 0 else (recv_ts if recv_ts is not None else seq_fallback * 2.5))
    label = str(row["label"]).strip() if row.get("label") not in (None, "") else None
    return pkt, ts_val, label


def load_csv_rows(csv_path: Path) -> list[dict[str, str]]:
    """Read CSV rows from disk."""
    with csv_path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def replay_rows(
    rows: Sequence[Mapping[str, Any]],
    config: AppConfig,
    *,
    baseline: Mapping[str, Any] | None = None,
    storage: StorageManager | None = None,
    speed: float = 1.0,
) -> list[dict[str, Any]]:
    """Deterministically replay rows through validation, features, risk engine, and storage."""
    if speed <= 0:
        raise ValueError("speed must be > 0")
    own_storage = storage is None
    db = storage or StorageManager(config.db_path)
    if own_storage:
        db.start()
    try:
        clock = ReplayClock(0.0)
        validator = TelemetryValidator(config, clock=clock)
        pipeline = RiskPipeline(db, config.node_id, config.risk, clock=clock)
        active_base = baseline or get_active_baseline(db, config.node_id, clock=clock)

        timeline: list[dict[str, Any]] = []
        base_t: float | None = None
        for idx, row in enumerate(rows):
            pkt, row_t, label = row_to_packet(row, config.node_id, idx)
            if base_t is None:
                base_t = row_t
            # Deterministic virtual clock scaled by speed; independent of wall-clock time
            clock.set(base_t + (row_t - base_t))
            raw_json = json.dumps(pkt, separators=(",", ":"))
            val_res = validator.process_telemetry(raw_json)
            if not val_res.accepted or val_res.payload is None:
                db.enqueue_rejected(clock(), f"{config.mqtt.topic_prefix}/{config.node_id}/telemetry", val_res.reason or "rejected", raw_json)
                continue
            db.enqueue_telemetry(val_res.payload, recv_ts=clock(), raw_json=raw_json)
            if val_res.buffered:
                continue
            res = pipeline.on_live_telemetry(val_res.payload, val_res.sensor_health, active_base)
            timeline.append({
                "t": clock(),
                "seq": int(val_res.payload["seq"]),
                "level": res["level"],
                "risk_index": res["risk_index"],
                "confidence": res["confidence"],
                "foundation_risk": res["foundation_risk"],
                "rules_fired": [r["id"] for r in res["rules_fired"]],
                "label": label,
            })
        db.flush()
        return timeline
    finally:
        if own_storage:
            db.stop()


def replay_csv(
    csv_path: Path,
    config: AppConfig | None = None,
    *,
    baseline: Mapping[str, Any] | None = None,
    storage: StorageManager | None = None,
    speed: float = 1.0,
) -> list[dict[str, Any]]:
    """Load a CSV session file and replay it deterministically."""
    cfg = config or load_config()
    return replay_rows(load_csv_rows(csv_path), cfg, baseline=baseline, storage=storage, speed=speed)


def main() -> None:
    ap = argparse.ArgumentParser(description="Replay a recorded BuildPulse session CSV through the backend pipeline")
    ap.add_argument("csv_path", type=Path, help="Path to session CSV file")
    ap.add_argument("--speed", type=float, default=1.0, help="Replay speed multiplier (virtual clock)")
    ap.add_argument("--baseline-json", type=Path, default=None, help="Optional baseline JSON file")
    ap.add_argument("--db", type=Path, default=None, help="Optional SQLite DB path override")
    args = ap.parse_args()

    cfg = load_config()
    if args.db is not None:
        from dataclasses import replace
        cfg = replace(cfg, db_path=args.db)
    base = json.loads(args.baseline_json.read_text(encoding="utf-8")) if args.baseline_json else None
    timeline = replay_csv(args.csv_path, cfg, baseline=base, speed=args.speed)
    print(f"Replayed {len(timeline)} live packet(s) at speed={args.speed}x")
    for item in timeline:
        print(f"t={item['t']:.1f} seq={item['seq']} level={item['level']} risk={item['risk_index']}")


if __name__ == "__main__":
    main()

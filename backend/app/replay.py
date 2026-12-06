"""Deterministic CSV replay through validation, B5 features, B6 risk engine, optional ML, and storage."""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .baselines import get_active_baseline
from .config import AppConfig, load_config
from .ml_advisor import MlAdvisor
from .risk_engine import RiskPipeline
from .storage import StorageManager
from .validation import SENSOR_FIELDS, TelemetryValidator

INT_FIELDS = {
    "schema_version", "seq", "ts", "uptime_ms", "rain_raw", "soil_raw",
    "water_raw", "mq2_raw", "piezo_peak", "piezo_bursts", "rssi_dbm", "free_heap", "boot_count",
}
FLOAT_FIELDS = {"temp_c", "humidity", "tilt_x_deg", "tilt_y_deg", "vib_g"}
BOOL_FIELDS = {"local_alert", "buffered"}


class ReplayClock:
    """Deterministic injectable clock driven exclusively by replayed packet timestamps."""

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
            return None if not math.isfinite(val) else val
        if key in BOOL_FIELDS:
            return s.lower() in ("1", "true", "yes")
        return s
    if isinstance(raw, float) and not math.isfinite(raw):
        return None
    return raw


def row_to_packet(
    row: Mapping[str, Any],
    default_node_id: str,
    seq_fallback: int,
) -> tuple[dict[str, Any], float, str | None]:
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
    for f in (
        "rain_raw", "soil_raw", "water_raw", "mq2_raw", "temp_c", "humidity",
        "tilt_x_deg", "tilt_y_deg", "vib_g", "piezo_peak", "piezo_bursts",
    ):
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
    ml_advisor: MlAdvisor | None = None,
    speed: float = 1.0,
    realtime: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
    session_id: str | None = None,
    stats_out: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Deterministically replay rows through validation, B5 features, B6 risk engine, optional ML, and storage.

    Note: `speed` scales optional pacing delays (`dt / speed`) while keeping virtual sensor
    timestamps (`t`) exact so B5 30 s / 5 min / 30 min rolling windows remain physically accurate.
    """
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError(f"speed must be > 0 and finite, got {speed}")

    own_storage = storage is None
    db = storage or StorageManager(config.db_path)
    if own_storage:
        db.start()
    try:
        clock = ReplayClock(0.0)
        validator = TelemetryValidator(config, clock=clock)
        pipeline = RiskPipeline(
            db,
            config.node_id,
            config.risk,
            clock=clock,
            feature_windows_s=config.feature_windows_s,
            ml_advisor=ml_advisor,
        )
        active_base = baseline or get_active_baseline(db, config.node_id, clock=clock)

        timeline: list[dict[str, Any]] = []
        skipped_invalid = 0
        prev_t: float | None = None
        first_t: float | None = None
        last_t: float | None = None

        for idx, row in enumerate(rows):
            try:
                pkt, row_t, label = row_to_packet(row, config.node_id, idx)
                if not math.isfinite(row_t) or row_t < 0:
                    raise ValueError(f"invalid timestamp {row_t}")
                raw_json = json.dumps(pkt, separators=(",", ":"))
            except Exception as exc:  # noqa: BLE001
                skipped_invalid += 1
                db.enqueue_rejected(
                    clock(),
                    f"{config.mqtt.topic_prefix}/{config.node_id}/telemetry",
                    f"replay parse error row={idx}: {exc}",
                    json.dumps(dict(row), default=str),
                )
                continue

            if prev_t is not None and row_t > prev_t:
                pace_dt = (row_t - prev_t) / speed
                if realtime:
                    sleep_fn(pace_dt)
            elif prev_t is None:
                pace_dt = 0.0
            else:
                pace_dt = 0.0

            clock.set(row_t)
            if first_t is None:
                first_t = row_t
            last_t = row_t
            prev_t = row_t

            val_res = validator.process_telemetry(raw_json)
            if not val_res.accepted or val_res.payload is None:
                skipped_invalid += 1
                db.enqueue_rejected(
                    clock(),
                    f"{config.mqtt.topic_prefix}/{config.node_id}/telemetry",
                    val_res.reason or "rejected",
                    raw_json,
                )
                continue

            db.enqueue_telemetry(val_res.payload, recv_ts=clock(), raw_json=raw_json)
            if val_res.buffered:
                continue

            res = pipeline.on_live_telemetry(val_res.payload, val_res.sensor_health, active_base)
            timeline.append({
                "t": clock(),
                "paced_delay_s": round(pace_dt, 6),
                "seq": int(val_res.payload["seq"]),
                "level": res["level"],
                "risk_index": res["risk_index"],
                "confidence": res["confidence"],
                "foundation_risk": res["foundation_risk"],
                "rules_fired": [r["id"] for r in res["rules_fired"]],
                "ml": res.get("ml"),
                "label": label,
            })

        if session_id and first_t is not None and last_t is not None:
            db.enqueue_label_session(session_id, first_t, last_t, "REPLAY_SESSION", f"speed={speed}")
        if stats_out is not None:
            stats_out["total_rows"] = len(rows)
            stats_out["replayed_live"] = len(timeline)
            stats_out["skipped_invalid"] = skipped_invalid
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
    ml_advisor: MlAdvisor | None = None,
    speed: float = 1.0,
    realtime: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
    session_id: str | None = None,
    stats_out: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Load a CSV session file and replay it deterministically."""
    cfg = config or load_config()
    return replay_rows(
        load_csv_rows(csv_path),
        cfg,
        baseline=baseline,
        storage=storage,
        ml_advisor=ml_advisor,
        speed=speed,
        realtime=realtime,
        sleep_fn=sleep_fn,
        session_id=session_id or f"replay:{csv_path.stem}",
        stats_out=stats_out,
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Replay a recorded BuildPulse session CSV through the backend pipeline")
    ap.add_argument("csv_path", type=Path, help="Path to session CSV file")
    ap.add_argument("--speed", type=float, default=1.0, help="Replay speed multiplier (>0)")
    ap.add_argument("--realtime", action="store_true", help="Sleep dt/speed between packets")
    ap.add_argument("--baseline-json", type=Path, default=None, help="Optional baseline JSON file")
    ap.add_argument("--models-dir", type=Path, default=None, help="Optional ML models directory")
    ap.add_argument("--no-ml", action="store_true", help="Disable ML advisor during replay")
    ap.add_argument("--db", type=Path, default=None, help="SQLite DB path (defaults to isolated data/db/replay.db)")
    args = ap.parse_args()

    cfg = load_config()
    isolated_db = args.db or (cfg.repo_root / "data" / "db" / "replay.db")
    cfg = replace(cfg, db_path=isolated_db)
    base = json.loads(args.baseline_json.read_text(encoding="utf-8")) if args.baseline_json else None
    advisor = None if args.no_ml else MlAdvisor(
        args.models_dir or cfg.ml_models_dir,
        enabled=cfg.ml.enabled,
        expected_windows_s=cfg.feature_windows_s,
        expected_schema_version=cfg.ml.feature_schema_version,
        enforce_baseline_match=cfg.ml.enforce_baseline_match,
        use_laser_features=cfg.ml.use_laser_features,
        baseline=base,
    )
    timeline = replay_csv(
        args.csv_path, cfg, baseline=base, ml_advisor=advisor, speed=args.speed, realtime=args.realtime
    )
    print(f"Replayed {len(timeline)} live packet(s) at speed={args.speed}x (db={isolated_db})")
    for item in timeline:
        ml_str = item["ml"]["level"] if item.get("ml") else None
        print(f"t={item['t']:.1f} seq={item['seq']} rule={item['level']} risk={item['risk_index']} ml={ml_str}")


if __name__ == "__main__":
    main()

"""Import session CSV files matching docs/session_format.md into SQLite cleanly and idempotently."""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app.config import AppConfig, load_config
from backend.app.replay import _parse_cell
from backend.app.storage import StorageManager
from backend.app.validation import SENSOR_FIELDS, load_schema_validator, validate_telemetry_json

REQUIRED_CSV_COLUMNS = ("schema_version", "node_id", "seq", "ts", "uptime_ms", "mode", "local_alert", "fw")
OPTIONAL_EXTRA_FIELDS = ("buffered", "rssi_dbm", "free_heap", "boot_count")


def _parse_bool(raw: Any) -> bool | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text == "" or text in ("nan", "null", "none"):
        return None
    if text in ("1", "true", "yes"):
        return True
    if text in ("0", "false", "no"):
        return False
    raise ValueError(f"invalid boolean value '{raw}'")


def _parse_recv_ts(row: Mapping[str, Any], pkt_ts: int) -> float:
    raw_ts = row.get("recv_ts")
    if raw_ts not in (None, ""):
        val = float(str(raw_ts).strip())
        if not math.isfinite(val) or val < 0:
            raise ValueError(f"invalid recv_ts '{raw_ts}'")
        return val
    raw_iso = str(row.get("recv_iso") or "").strip()
    if raw_iso:
        return datetime.fromisoformat(raw_iso.replace("Z", "+00:00")).timestamp()
    if pkt_ts > 0:
        return float(pkt_ts)
    raise ValueError("missing valid recv_ts, recv_iso, or positive ts")


def parse_session_row(
    row: Mapping[str, Any],
    validator: Any,
    default_session_id: str,
) -> tuple[dict[str, Any], float, str, str]:
    """Parse and contract-validate one session_format CSV row into (packet, recv_ts, session_id, label)."""
    for req in REQUIRED_CSV_COLUMNS:
        if row.get(req) in (None, ""):
            raise ValueError(f"missing required column '{req}'")

    node_id = str(row["node_id"]).strip()
    schema_version = _parse_cell("schema_version", row["schema_version"])
    seq = _parse_cell("seq", row["seq"])
    ts = _parse_cell("ts", row["ts"])
    uptime_ms = _parse_cell("uptime_ms", row["uptime_ms"])
    local_alert = _parse_bool(row["local_alert"])
    if local_alert is None:
        raise ValueError("missing required column 'local_alert'")

    pkt: dict[str, Any] = {
        "schema_version": schema_version,
        "node_id": node_id,
        "seq": seq,
        "ts": ts,
        "uptime_ms": uptime_ms,
        "mode": str(row["mode"]).strip(),
        "local_alert": local_alert,
        "fw": str(row["fw"]).strip(),
    }

    for field_name in (
        "rain_raw", "soil_raw", "water_raw", "mq2_raw", "temp_c", "humidity",
        "tilt_x_deg", "tilt_y_deg", "vib_g", "piezo_peak", "piezo_bursts",
    ):
        pkt[field_name] = _parse_cell(field_name, row.get(field_name))

    for opt in OPTIONAL_EXTRA_FIELDS:
        if opt in row and row.get(opt) not in (None, ""):
            if opt == "buffered":
                bval = _parse_bool(row.get(opt))
                if bval is not None:
                    pkt[opt] = bval
            else:
                pkt[opt] = _parse_cell(opt, row.get(opt))

    ok_map: dict[str, bool] = {}
    for sensor, fields in SENSOR_FIELDS.items():
        col = f"ok_{sensor}"
        if col in row and row.get(col) not in (None, ""):
            parsed_ok = _parse_bool(row.get(col))
            if parsed_ok is None:
                raise ValueError(f"invalid ok flag '{col}'")
            ok_map[sensor] = parsed_ok
        else:
            ok_map[sensor] = all(pkt.get(f) is not None for f in fields)
    pkt["ok"] = ok_map

    recv_ts = _parse_recv_ts(row, int(ts))
    validated, err = validate_telemetry_json(json.dumps(pkt, separators=(",", ":")), validator)
    if validated is None or err is not None:
        raise ValueError(err or "schema validation failed")

    session_id = str(row.get("session_id") or "").strip() or default_session_id
    label = str(row.get("label") or "").strip() or "unlabeled"
    return validated, recv_ts, session_id, label


def _telemetry_key(node_id: str, recv_ts: float, seq: int) -> tuple[str, float, int]:
    return (str(node_id), round(float(recv_ts), 6), int(seq))


def _label_key(session_id: str, start_ts: float, end_ts: float, label: str) -> tuple[str, float, float, str]:
    return (str(session_id), round(float(start_ts), 6), round(float(end_ts), 6), str(label))


def _build_label_ranges(live_points: list[tuple[str, float, str]]) -> list[tuple[str, float, float, str, int]]:
    """Group consecutive live points with identical (session_id, label) into spans."""
    ranges: list[tuple[str, float, float, str, int]] = []
    cur_sess: str | None = None
    cur_label: str | None = None
    start_ts = 0.0
    end_ts = 0.0
    count = 0

    for sess, rts, label in live_points:
        if sess == cur_sess and label == cur_label:
            start_ts = min(start_ts, rts)
            end_ts = max(end_ts, rts)
            count += 1
        else:
            if cur_sess is not None and cur_label is not None:
                ranges.append((cur_sess, start_ts, end_ts, cur_label, count))
            cur_sess, cur_label = sess, label
            start_ts = end_ts = rts
            count = 1
    if cur_sess is not None and cur_label is not None:
        ranges.append((cur_sess, start_ts, end_ts, cur_label, count))
    return ranges


def import_csv_file(
    csv_path: Path,
    config: AppConfig | None = None,
    *,
    db_path: Path | None = None,
    session_id: str | None = None,
    storage: StorageManager | None = None,
) -> dict[str, int]:
    """Import one session CSV into SQLite `telemetry` and `labels` without duplicates on re-run."""
    cfg = config or load_config()
    validator = load_schema_validator(cfg.telemetry_schema_path)
    own_storage = storage is None
    db = storage or StorageManager(db_path or cfg.db_path)
    if own_storage:
        db.start()

    try:
        existing_tel = {
            _telemetry_key(r["node_id"], r["recv_ts"], r["seq"])
            for r in db.query("SELECT node_id, recv_ts, seq FROM telemetry")
        }
        existing_labels = {
            _label_key(r["session_id"], r["start_ts"], r["end_ts"], r["label"])
            for r in db.query("SELECT session_id, start_ts, end_ts, label FROM labels")
        }

        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))

        default_sess = session_id or csv_path.stem
        live_label_points: list[tuple[str, float, str]] = []
        counts = {
            "total_rows": len(rows),
            "inserted_telemetry": 0,
            "skipped_duplicate_telemetry": 0,
            "inserted_labels": 0,
            "skipped_duplicate_labels": 0,
            "skipped_invalid": 0,
        }

        for row in rows:
            try:
                pkt, recv_ts, row_sess, label = parse_session_row(row, validator, default_sess)
            except Exception:  # noqa: BLE001
                counts["skipped_invalid"] += 1
                continue

            eff_sess = session_id or row_sess
            if not pkt.get("buffered", False):
                live_label_points.append((eff_sess, recv_ts, label))

            tkey = _telemetry_key(pkt["node_id"], recv_ts, pkt["seq"])
            if tkey in existing_tel:
                counts["skipped_duplicate_telemetry"] += 1
                continue

            existing_tel.add(tkey)
            raw_json = json.dumps(pkt, separators=(",", ":"))
            db.enqueue_telemetry(pkt, recv_ts=recv_ts, raw_json=raw_json)
            counts["inserted_telemetry"] += 1

        for sess, s_ts, e_ts, lbl, n_rows in _build_label_ranges(live_label_points):
            lkey = _label_key(sess, s_ts, e_ts, lbl)
            if lkey in existing_labels:
                counts["skipped_duplicate_labels"] += 1
                continue
            existing_labels.add(lkey)
            db.enqueue_label_session(sess, s_ts, e_ts, lbl, f"source={csv_path.name};rows={n_rows}")
            counts["inserted_labels"] += 1

        db.flush()
        return counts
    finally:
        if own_storage:
            db.stop()


def main() -> int:
    ap = argparse.ArgumentParser(description="Import BuildPulse logger CSV files into SQLite idempotently")
    ap.add_argument("csv_paths", nargs="+", type=Path, help="One or more session CSV paths")
    ap.add_argument("--db", type=Path, default=None, help="Target SQLite DB path (defaults to server_config.yaml)")
    ap.add_argument("--session-id", default=None, help="Override session_id stored in labels")
    args = ap.parse_args()

    cfg = load_config()
    target_db = args.db or cfg.db_path
    for path in args.csv_paths:
        res = import_csv_file(path, cfg, db_path=target_db, session_id=args.session_id)
        print(
            f"Imported {path.name} -> db={target_db}: "
            f"telemetry +{res['inserted_telemetry']} (dup={res['skipped_duplicate_telemetry']}), "
            f"labels +{res['inserted_labels']} (dup={res['skipped_duplicate_labels']}), "
            f"invalid={res['skipped_invalid']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

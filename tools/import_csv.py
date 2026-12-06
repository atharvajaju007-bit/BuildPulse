"""Strict, bounded-memory, transactional CSV importer matching docs/session_format.md."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app.config import AppConfig, load_config
from backend.app.storage import (
    StorageManager,
    TransactionTimeoutError,
    _LABEL_SQL,
    _TELEMETRY_SQL,
)
from backend.app.validation import load_schema_validator

HEALTH_SENSORS: tuple[str, ...] = ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo")
OK_COLUMNS: tuple[str, ...] = tuple(f"ok_{s}" for s in HEALTH_SENSORS)

REQUIRED_TELEMETRY_HEADERS: tuple[str, ...] = (
    "schema_version",
    "node_id",
    "seq",
    "ts",
    "uptime_ms",
    "rain_raw",
    "soil_raw",
    "water_raw",
    "mq2_raw",
    "temp_c",
    "humidity",
    "tilt_x_deg",
    "tilt_y_deg",
    "vib_g",
    "piezo_peak",
    "piezo_bursts",
    "mode",
    "local_alert",
    "fw",
)

STRICT_FLOAT_FIELDS: tuple[str, ...] = ("temp_c", "humidity", "tilt_x_deg", "tilt_y_deg", "vib_g")
NON_GROUND_TRUTH_LABELS: frozenset[str] = frozenset({"", "unlabeled", "transition"})

_INT_RE = re.compile(r"^[+-]?\d+$")
_NULL_TOKENS = {"", "null", "none"}
_MAX_RECORDED_ERRORS = 500

_IDENTITY_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_telemetry_identity "
    "ON telemetry(node_id, seq, uptime_ms);"
)
_IDENTITY_LOOKUP_SQL = (
    "SELECT ts, recv_ts, raw_json FROM telemetry "
    "WHERE node_id = ? AND seq = ? AND uptime_ms = ?"
)


class CsvImportError(ValueError):
    """Raised on file-level, header-level, strict row-level, or strict label-conflict failures."""

    def __init__(self, message: str, *, line: int | None = None, error_type: str = "csv_error") -> None:
        super().__init__(message)
        self.line = line
        self.error_type = error_type


class _RowParseError(ValueError):
    def __init__(self, error_type: str, message: str) -> None:
        super().__init__(message)
        self.error_type = error_type


def is_ground_truth_label(label: str) -> bool:
    """Return True iff label is a steady-state ground-truth class (excludes unlabeled/transition/*_recovery)."""
    cleaned = label.strip().lower()
    if cleaned in NON_GROUND_TRUTH_LABELS or cleaned.endswith("_recovery"):
        return False
    return True


def _is_null_token(raw: Any) -> bool:
    if raw is None:
        return True
    if isinstance(raw, str):
        return raw.strip().lower() in _NULL_TOKENS
    return False


def parse_strict_int(raw: Any, field_name: str, *, nullable: bool = True) -> int | None:
    """Parse an integer strictly; reject decimals, scientific notation, booleans, NaN, and non-digits."""
    if _is_null_token(raw):
        if nullable:
            return None
        raise _RowParseError("missing_required_field", f"missing integer field '{field_name}'")
    if isinstance(raw, bool):
        raise _RowParseError("invalid_int", f"boolean not allowed for integer '{field_name}': {raw!r}")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        raise _RowParseError("invalid_int", f"float not allowed for integer '{field_name}': {raw!r}")
    text = str(raw).strip()
    if not _INT_RE.fullmatch(text):
        raise _RowParseError("invalid_int", f"invalid strict integer for '{field_name}': {raw!r}")
    return int(text)


def parse_strict_float(raw: Any, field_name: str, *, nullable: bool = True) -> float | None:
    """Parse a finite float strictly; reject NaN, +/-inf, booleans, and non-numeric strings."""
    if _is_null_token(raw):
        if nullable:
            return None
        raise _RowParseError("missing_required_field", f"missing float field '{field_name}'")
    if isinstance(raw, bool):
        raise _RowParseError("invalid_float", f"boolean not allowed for float '{field_name}': {raw!r}")
    text = str(raw).strip()
    if text.lower() in ("true", "false"):
        raise _RowParseError("invalid_float", f"boolean string not allowed for float '{field_name}': {raw!r}")
    try:
        val = float(text)
    except ValueError as exc:
        raise _RowParseError("invalid_float", f"invalid float for '{field_name}': {raw!r}") from exc
    if not math.isfinite(val):
        raise _RowParseError("invalid_float", f"non-finite float for '{field_name}': {raw!r}")
    return val


def parse_strict_bool(raw: Any, field_name: str, *, nullable: bool = True) -> bool | None:
    """Parse explicit boolean tokens (True/False/1/0/yes/no)."""
    if _is_null_token(raw):
        if nullable:
            return None
        raise _RowParseError("missing_required_field", f"missing boolean field '{field_name}'")
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ("1", "true", "yes"):
        return True
    if text in ("0", "false", "no"):
        return False
    raise _RowParseError("invalid_bool", f"invalid boolean for '{field_name}': {raw!r}")


def parse_recv_ts(
    row: Mapping[str, Any],
    pkt_ts: int,
    *,
    require_tz_aware_iso: bool = False,
) -> float:
    """Resolve laptop receive UTC timestamp with explicit fallback order:

    1. `recv_ts` (finite UTC epoch float > 0)
    2. `recv_iso` (ISO-8601 UTC timestamp; timezone-free strings explicitly treated as UTC unless strict)
    3. `pkt_ts` (ESP32 packet UTC epoch > 0, kept semantically distinct from missing receive timestamps)
    """
    raw_ts = row.get("recv_ts")
    if not _is_null_token(raw_ts):
        try:
            val = float(str(raw_ts).strip())
        except ValueError as exc:
            raise _RowParseError("invalid_timestamp", f"invalid recv_ts '{raw_ts}'") from exc
        if not math.isfinite(val) or val <= 0:
            raise _RowParseError("invalid_timestamp", f"recv_ts must be finite and > 0, got '{raw_ts}'")
        return val

    raw_iso = str(row.get("recv_iso") or "").strip()
    if raw_iso and raw_iso.lower() not in _NULL_TOKENS:
        normalized = raw_iso[:-1] + "+00:00" if raw_iso.endswith(("Z", "z")) else raw_iso
        try:
            dt = datetime.fromisoformat(normalized)
        except ValueError as exc:
            raise _RowParseError("invalid_timestamp", f"invalid ISO recv_iso '{raw_iso}'") from exc
        if dt.tzinfo is None:
            if require_tz_aware_iso:
                raise _RowParseError("invalid_timestamp", f"recv_iso must include timezone offset: '{raw_iso}'")
            # Explicitly interpret naive ISO timestamps as UTC (never host local timezone).
            dt = dt.replace(tzinfo=timezone.utc)
        epoch = dt.astimezone(timezone.utc).timestamp()
        if not math.isfinite(epoch) or epoch <= 0:
            raise _RowParseError("invalid_timestamp", f"recv_iso resolved to non-positive timestamp '{raw_iso}'")
        return epoch

    if pkt_ts > 0:
        return float(pkt_ts)
    raise _RowParseError("invalid_timestamp", "missing recv_ts/recv_iso and packet ts is 0")


def _extract_health_map(row: Mapping[str, Any], *, compat_legacy_ok: bool) -> dict[str, bool]:
    """Require all 7 explicit ok_* flags by default; never infer health from non-null values."""
    if compat_legacy_ok and row.get("ok_json") not in (None, ""):
        try:
            raw_ok = json.loads(str(row["ok_json"]))
        except json.JSONDecodeError as exc:
            raise _RowParseError("missing_health_flag", f"invalid ok_json: {exc}") from exc
        if not isinstance(raw_ok, dict):
            raise _RowParseError("missing_health_flag", "ok_json must decode to JSON object")
        return {s: bool(raw_ok[s]) if isinstance(raw_ok.get(s), bool) else False for s in HEALTH_SENSORS}

    ok_map: dict[str, bool] = {}
    for sensor in HEALTH_SENSORS:
        col = f"ok_{sensor}"
        raw_val = row.get(col)
        if _is_null_token(raw_val):
            if not compat_legacy_ok:
                raise _RowParseError("missing_health_flag", f"missing explicit health flag '{col}'")
            ok_map[sensor] = False
        else:
            parsed = parse_strict_bool(raw_val, col, nullable=False)
            ok_map[sensor] = bool(parsed)
    return ok_map


def parse_session_row(
    row: Mapping[str, Any],
    validator: Any | None,
    compat_fallback_session_id: str | None,
    *,
    session_override: str | None = None,
    compat_legacy_ok: bool = False,
    require_tz_aware_iso: bool = False,
) -> tuple[dict[str, Any], float, str, str]:
    """Parse and contract-validate one CSV row into (packet, recv_ts, session_id, label)."""
    node_raw = row.get("node_id")
    if _is_null_token(node_raw):
        raise _RowParseError("missing_required_field", "missing required field 'node_id'")
    mode_raw = row.get("mode")
    if _is_null_token(mode_raw):
        raise _RowParseError("missing_required_field", "missing required field 'mode'")
    fw_raw = row.get("fw")
    if _is_null_token(fw_raw):
        raise _RowParseError("missing_required_field", "missing required field 'fw'")

    # Reject blank or whitespace-only session IDs in normal mode (filename fallback only under compat_legacy_ok).
    row_sess = str(row.get("session_id") or "").strip()
    if not row_sess and not compat_legacy_ok:
        raise _RowParseError("invalid_session_id", "blank or whitespace-only session_id in normal mode")
    effective_sess = session_override or row_sess or compat_fallback_session_id or ""
    if not effective_sess:
        raise _RowParseError("invalid_session_id", "missing session_id")

    schema_version = parse_strict_int(row.get("schema_version"), "schema_version", nullable=False)
    seq = parse_strict_int(row.get("seq"), "seq", nullable=False)
    ts = parse_strict_int(row.get("ts"), "ts", nullable=False)
    uptime_ms = parse_strict_int(row.get("uptime_ms"), "uptime_ms", nullable=False)
    local_alert = parse_strict_bool(row.get("local_alert"), "local_alert", nullable=False)

    pkt: dict[str, Any] = {
        "schema_version": schema_version,
        "node_id": str(node_raw).strip(),
        "seq": seq,
        "ts": ts,
        "uptime_ms": uptime_ms,
        "mode": str(mode_raw).strip(),
        "local_alert": local_alert,
        "fw": str(fw_raw).strip(),
    }

    for field_name in ("rain_raw", "soil_raw", "water_raw", "mq2_raw", "piezo_peak", "piezo_bursts"):
        pkt[field_name] = parse_strict_int(row.get(field_name), field_name, nullable=True)

    for field_name in STRICT_FLOAT_FIELDS:
        pkt[field_name] = parse_strict_float(row.get(field_name), field_name, nullable=True)

    for opt in ("rssi_dbm", "free_heap", "boot_count"):
        if opt in row and not _is_null_token(row.get(opt)):
            pkt[opt] = parse_strict_int(row.get(opt), opt, nullable=False)

    if "buffered" in row and not _is_null_token(row.get("buffered")):
        pkt["buffered"] = bool(parse_strict_bool(row.get("buffered"), "buffered", nullable=False))

    pkt["ok"] = _extract_health_map(row, compat_legacy_ok=compat_legacy_ok)

    recv_ts = parse_recv_ts(row, int(ts), require_tz_aware_iso=require_tz_aware_iso)
    if validator is not None and not validator.is_valid(pkt):
        errors_list = sorted(validator.iter_errors(pkt), key=lambda e: list(e.path))
        err = errors_list[0]
        path_str = "/".join(map(str, err.path)) or "(root)"
        raise _RowParseError("schema_error", f"schema error at {path_str}: {err.message}")
    validated = pkt

    label_raw = str(row.get("label") or "").strip()
    label = label_raw if label_raw else "unlabeled"
    return validated, recv_ts, effective_sess, label


def packet_identity(pkt: Mapping[str, Any], recv_ts: float) -> tuple[Any, ...]:
    """Stable telemetry identity using (node_id, boot_count, seq, uptime_ms) or deterministic fallback."""
    node_id = str(pkt["node_id"])
    seq = int(pkt["seq"])
    uptime_ms = int(pkt["uptime_ms"])
    boot_count = pkt.get("boot_count")
    if boot_count is not None:
        return ("boot", node_id, int(boot_count), seq, uptime_ms)
    ts_val = int(pkt["ts"])
    if ts_val > 0:
        return ("ts", node_id, seq, uptime_ms, ts_val)
    return ("recv", node_id, seq, uptime_ms, round(float(recv_ts), 6))


def _row_identity_from_lookup(node_id: str, seq: int, uptime_ms: int, row: sqlite3.Row) -> tuple[Any, ...]:
    boot_count = None
    raw_json = row["raw_json"]
    if raw_json:
        try:
            decoded = json.loads(raw_json)
            if isinstance(decoded, dict):
                boot_count = decoded.get("boot_count")
        except json.JSONDecodeError:
            boot_count = None
    return packet_identity(
        {"node_id": node_id, "seq": seq, "ts": row["ts"], "uptime_ms": uptime_ms, "boot_count": boot_count},
        float(row["recv_ts"]),
    )


def _validate_and_read_headers(
    header: Sequence[str] | None,
    *,
    compat_legacy_ok: bool,
) -> list[str]:
    if not header or all(h.strip() == "" for h in header):
        raise CsvImportError("CSV file is empty (missing header row)", line=1, error_type="empty_file")

    cleaned = [h.strip() for h in header]
    if "" in cleaned:
        raise CsvImportError("CSV header contains an empty column name", line=1, error_type="invalid_header")

    counts = Counter(cleaned)
    dups = sorted(col for col, n in counts.items() if n > 1)
    if dups:
        raise CsvImportError(f"Duplicate CSV header column(s): {', '.join(dups)}", line=1, error_type="duplicate_header")

    header_set = set(cleaned)
    required = list(REQUIRED_TELEMETRY_HEADERS)
    required.append("label")
    if not compat_legacy_ok:
        required.extend(OK_COLUMNS)
        required.append("session_id")

    missing = [col for col in required if col not in header_set]
    if missing:
        raise CsvImportError(
            f"CSV missing required header column(s): {', '.join(missing)}",
            line=1,
            error_type="missing_header",
        )

    if not compat_legacy_ok and "recv_ts" not in header_set and "recv_iso" not in header_set:
        raise CsvImportError(
            "CSV must include 'recv_ts' or 'recv_iso' header column",
            line=1,
            error_type="missing_header",
        )
    return cleaned


class _LabelSpanAccumulator:
    """Streaming O(1) accumulator building non-overlapping ground-truth label intervals."""

    def __init__(self) -> None:
        self.spans: list[tuple[str, float, float, str, int]] = []
        self._cur_sess: str | None = None
        self._cur_label: str | None = None
        self._start_ts = 0.0
        self._end_ts = 0.0
        self._count = 0

    def add_point(self, sess: str, rts: float, label: str) -> None:
        if sess == self._cur_sess and label == self._cur_label:
            self._start_ts = min(self._start_ts, rts)
            self._end_ts = max(self._end_ts, rts)
            self._count += 1
        else:
            self.break_span()
            self._cur_sess = sess
            self._cur_label = label
            self._start_ts = self._end_ts = rts
            self._count = 1

    def break_span(self) -> None:
        if self._cur_sess is not None and self._cur_label is not None:
            self.spans.append((self._cur_sess, self._start_ts, self._end_ts, self._cur_label, self._count))
        self._cur_sess = None
        self._cur_label = None
        self._count = 0

    def finalize(self) -> list[tuple[str, float, float, str, int]]:
        self.break_span()
        return self.spans


def _telemetry_params(pkt: Mapping[str, Any], recv_ts: float, raw_json: str) -> tuple[Any, ...]:
    return (
        pkt["node_id"],
        int(pkt["seq"]),
        int(pkt["ts"]),
        float(recv_ts),
        int(pkt["uptime_ms"]),
        pkt.get("rain_raw"),
        pkt.get("soil_raw"),
        pkt.get("water_raw"),
        pkt.get("mq2_raw"),
        pkt.get("temp_c"),
        pkt.get("humidity"),
        pkt.get("tilt_x_deg"),
        pkt.get("tilt_y_deg"),
        pkt.get("vib_g"),
        pkt.get("piezo_peak"),
        pkt.get("piezo_bursts"),
        json.dumps(pkt["ok"], separators=(",", ":")),
        pkt["mode"],
        1 if pkt["local_alert"] else 0,
        pkt["fw"],
        raw_json,
    )


def _iter_csv_rows(csv_path: Path, compat_legacy_ok: bool):
    """Stream validated header + (line_no, raw_cells) tuples, wrapping csv.Error cleanly."""
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        try:
            header = _validate_and_read_headers(next(reader, None), compat_legacy_ok=compat_legacy_ok)
        except csv.Error as exc:
            raise CsvImportError(
                f"Line {reader.line_num} [csv_syntax_error]: {exc}",
                line=reader.line_num,
                error_type="csv_syntax_error",
            ) from exc
        yield header
        while True:
            try:
                raw_cells = next(reader)
            except StopIteration:
                break
            except csv.Error as exc:
                raise CsvImportError(
                    f"Line {reader.line_num} [csv_syntax_error]: {exc}",
                    line=reader.line_num,
                    error_type="csv_syntax_error",
                ) from exc
            yield reader.line_num, raw_cells


def import_csv_file(
    csv_path: Path,
    config: AppConfig | None = None,
    *,
    db_path: Path | None = None,
    session_id: str | None = None,
    storage: StorageManager | None = None,
    compat_legacy_ok: bool = False,
    strict: bool = False,
    require_tz_aware_iso: bool = False,
    tx_timeout_s: float = 60.0,
) -> dict[str, Any]:
    """Validate and atomically import a session CSV in bounded memory without duplicates."""
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")
    if not csv_path.is_file():
        raise CsvImportError(f"CSV path is not a regular file: {csv_path}", error_type="unreadable_file")

    session_override: str | None = None
    if session_id is not None:
        trimmed = session_id.strip()
        if not trimmed:
            raise CsvImportError(
                "session_id override cannot be blank or whitespace-only",
                error_type="invalid_session_id",
            )
        session_override = trimmed

    cfg = config or load_config()
    validator = load_schema_validator(cfg.telemetry_schema_path)
    compat_fallback_sess = csv_path.stem if compat_legacy_ok else None

    errors: list[dict[str, Any]] = []
    error_counts: Counter[str] = Counter()
    invalid_lines: set[int] = set()
    span_acc = _LabelSpanAccumulator()
    total_rows = 0
    valid_rows = 0
    excluded_unlabeled = 0
    excluded_transition = 0
    excluded_buffered = 0

    # Pass 1: Bounded-memory streaming validation & label-span accumulation (no row buffering).
    try:
        stream = _iter_csv_rows(csv_path, compat_legacy_ok=compat_legacy_ok)
        header = next(stream)
        num_cols = len(header)
        for line_no, raw_cells in stream:
            total_rows += 1
            if len(raw_cells) != num_cols:
                etype = "malformed_row"
                msg = f"expected {num_cols} columns, got {len(raw_cells)}"
                invalid_lines.add(line_no)
                error_counts[etype] += 1
                if len(errors) < _MAX_RECORDED_ERRORS:
                    errors.append({"line": line_no, "error_type": etype, "reason": msg})
                if strict:
                    raise CsvImportError(f"Line {line_no} [{etype}]: {msg}", line=line_no, error_type=etype)
                continue

            row_dict = dict(zip(header, raw_cells))
            try:
                pkt, recv_ts, eff_sess, label = parse_session_row(
                    row_dict,
                    validator,
                    compat_fallback_sess,
                    session_override=session_override,
                    compat_legacy_ok=compat_legacy_ok,
                    require_tz_aware_iso=require_tz_aware_iso,
                )
            except _RowParseError as exc:
                invalid_lines.add(line_no)
                error_counts[exc.error_type] += 1
                if len(errors) < _MAX_RECORDED_ERRORS:
                    errors.append({"line": line_no, "error_type": exc.error_type, "reason": str(exc)})
                if strict:
                    raise CsvImportError(
                        f"Line {line_no} [{exc.error_type}]: {exc}",
                        line=line_no,
                        error_type=exc.error_type,
                    ) from exc
                continue

            valid_rows += 1
            if pkt.get("buffered", False):
                excluded_buffered += 1
                continue
            low_lbl = label.strip().lower()
            if low_lbl in ("", "unlabeled"):
                excluded_unlabeled += 1
                span_acc.break_span()
                continue
            if low_lbl == "transition" or low_lbl.endswith("_recovery"):
                excluded_transition += 1
                span_acc.break_span()
                continue
            span_acc.add_point(eff_sess, recv_ts, label)
    except (OSError, UnicodeDecodeError) as exc:
        raise CsvImportError(f"Cannot read CSV file '{csv_path}': {exc}", error_type="unreadable_file") from exc

    candidate_labels = span_acc.finalize()

    own_storage = storage is None
    db = storage or StorageManager(db_path or cfg.db_path)
    if own_storage:
        db.start()

    try:
        if not db.is_alive():
            raise RuntimeError("StorageManager writer thread is not alive")
        if not db.flush():
            raise RuntimeError("StorageManager.flush() failed or timed out before import")
        err_before = db.write_errors
        label_conflicts: list[dict[str, Any]] = []

        # Pass 2: Streaming transactional write with indexed DB duplicate lookup (O(1) memory).
        def _tx(conn: sqlite3.Connection) -> dict[str, Any]:
            cur = conn.cursor()
            cur.row_factory = sqlite3.Row
            cur.execute(_IDENTITY_INDEX_SQL)

            tel_before = int(cur.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0])
            lbl_before = int(cur.execute("SELECT COUNT(*) FROM labels").fetchone()[0])

            inserted_tel = 0
            dup_tel = 0

            stream2 = _iter_csv_rows(csv_path, compat_legacy_ok=compat_legacy_ok)
            hdr2 = next(stream2)
            n_cols2 = len(hdr2)
            for line_no2, raw_cells in stream2:
                if line_no2 in invalid_lines or len(raw_cells) != n_cols2:
                    continue
                row_dict = dict(zip(hdr2, raw_cells))
                try:
                    pkt, recv_ts, _, _ = parse_session_row(
                        row_dict,
                        None,
                        compat_fallback_sess,
                        session_override=session_override,
                        compat_legacy_ok=compat_legacy_ok,
                        require_tz_aware_iso=require_tz_aware_iso,
                    )
                except _RowParseError:
                    continue

                ident = packet_identity(pkt, recv_ts)
                matches = cur.execute(
                    _IDENTITY_LOOKUP_SQL,
                    (pkt["node_id"], int(pkt["seq"]), int(pkt["uptime_ms"])),
                ).fetchall()
                if any(
                    _row_identity_from_lookup(pkt["node_id"], int(pkt["seq"]), int(pkt["uptime_ms"]), m) == ident
                    for m in matches
                ):
                    dup_tel += 1
                    continue

                raw_json = json.dumps(pkt, separators=(",", ":"))
                cur.execute(_TELEMETRY_SQL, _telemetry_params(pkt, recv_ts, raw_json))
                inserted_tel += 1

            inserted_lbl = 0
            dup_lbl = 0
            merged_lbl = 0
            net_lbl_delta = 0
            local_conflicts: list[dict[str, Any]] = []

            for sess, s_ts, e_ts, lbl, n_rows in candidate_labels:
                sess_rows = cur.execute(
                    "SELECT id, start_ts, end_ts, label FROM labels WHERE session_id = ? ORDER BY start_ts ASC, id ASC",
                    (sess,),
                ).fetchall()
                same_overlaps = [
                    r for r in sess_rows
                    if str(r["label"]) == lbl and float(r["start_ts"]) <= e_ts and s_ts <= float(r["end_ts"])
                ]
                diff_overlaps = [
                    r for r in sess_rows
                    if str(r["label"]) != lbl and float(r["start_ts"]) <= e_ts and s_ts <= float(r["end_ts"])
                ]
                if diff_overlaps:
                    ex = diff_overlaps[0]
                    detail = {
                        "session_id": sess,
                        "new_label": lbl,
                        "new_span": [s_ts, e_ts],
                        "existing_label": str(ex["label"]),
                        "existing_span": [float(ex["start_ts"]), float(ex["end_ts"])],
                    }
                    if strict:
                        raise CsvImportError(
                            f"Conflicting label overlap in session '{sess}': "
                            f"new '{lbl}' [{s_ts}, {e_ts}] overlaps existing '{ex['label']}' "
                            f"[{ex['start_ts']}, {ex['end_ts']}]",
                            error_type="conflicting_label_overlap",
                        )
                    local_conflicts.append(detail)
                    continue

                if same_overlaps:
                    if (
                        len(same_overlaps) == 1
                        and float(same_overlaps[0]["start_ts"]) <= s_ts
                        and e_ts <= float(same_overlaps[0]["end_ts"])
                    ):
                        dup_lbl += 1
                        continue
                    new_start = min([s_ts] + [float(r["start_ts"]) for r in same_overlaps])
                    new_end = max([e_ts] + [float(r["end_ts"]) for r in same_overlaps])
                    keep_id = int(same_overlaps[0]["id"])
                    cur.execute(
                        "UPDATE labels SET start_ts = ?, end_ts = ?, notes = ? WHERE id = ?",
                        (new_start, new_end, f"source={csv_path.name};merged", keep_id),
                    )
                    for extra in same_overlaps[1:]:
                        cur.execute("DELETE FROM labels WHERE id = ?", (int(extra["id"]),))
                        net_lbl_delta -= 1
                    merged_lbl += 1
                else:
                    cur.execute(_LABEL_SQL, (sess, s_ts, e_ts, lbl, f"source={csv_path.name};rows={n_rows}"))
                    inserted_lbl += 1
                    net_lbl_delta += 1

            tel_after = int(cur.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0])
            lbl_after = int(cur.execute("SELECT COUNT(*) FROM labels").fetchone()[0])
            if (tel_after - tel_before) != inserted_tel:
                raise RuntimeError(
                    f"Telemetry persisted count mismatch: expected +{inserted_tel}, actual +{tel_after - tel_before}"
                )
            if (lbl_after - lbl_before) != net_lbl_delta:
                raise RuntimeError(
                    f"Labels persisted count mismatch: expected {net_lbl_delta:+d}, actual {lbl_after - lbl_before:+d}"
                )
            label_conflicts.extend(local_conflicts)
            return {
                "inserted_telemetry": inserted_tel,
                "skipped_duplicate_telemetry": dup_tel,
                "inserted_labels": inserted_lbl,
                "merged_labels": merged_lbl,
                "skipped_duplicate_labels": dup_lbl,
                "conflicting_label_overlaps": len(local_conflicts),
                "label_conflicts": local_conflicts,
                "persisted_telemetry_total": tel_after,
                "persisted_labels_total": lbl_after,
            }

        tx_res = db.run_transaction(_tx, timeout=tx_timeout_s)
        if db.write_errors > err_before:
            raise RuntimeError(f"SQLite write error during import: {db.last_write_error}")

        return {
            "total_rows": total_rows,
            "valid_rows": valid_rows,
            **tx_res,
            "skipped_invalid": sum(error_counts.values()),
            "excluded_unlabeled": excluded_unlabeled,
            "excluded_transition": excluded_transition,
            "excluded_buffered": excluded_buffered,
            "error_counts": dict(error_counts),
            "errors": errors,
        }
    finally:
        if own_storage:
            db.stop()


def main() -> int:
    ap = argparse.ArgumentParser(description="Import BuildPulse logger CSV files into SQLite idempotently")
    ap.add_argument("csv_paths", nargs="+", type=Path, help="One or more session CSV paths")
    ap.add_argument("--db", type=Path, default=None, help="Target SQLite DB path (defaults to server_config.yaml)")
    ap.add_argument("--session-id", default=None, help="Override session_id stored in labels (trimmed non-empty)")
    ap.add_argument("--strict", action="store_true", help="Abort cleanly on first invalid row or label conflict")
    ap.add_argument(
        "--compat-legacy-ok",
        action="store_true",
        help="Allow legacy CSVs without all 7 ok_* headers or blank session_id (missing health -> False, session -> filename)",
    )
    ap.add_argument(
        "--require-tz-iso",
        action="store_true",
        help="Reject timezone-naive recv_iso timestamps instead of assuming UTC",
    )
    args = ap.parse_args()

    cfg = load_config()
    target_db = args.db or cfg.db_path
    try:
        for path in args.csv_paths:
            res = import_csv_file(
                path,
                cfg,
                db_path=target_db,
                session_id=args.session_id,
                compat_legacy_ok=args.compat_legacy_ok,
                strict=args.strict,
                require_tz_aware_iso=args.require_tz_iso,
            )
            for err in res["errors"]:
                print(f"[warn] {path.name}:{err['line']} [{err['error_type']}] {err['reason']}", file=sys.stderr)
            for conf in res["label_conflicts"]:
                print(
                    f"[warn] {path.name} label conflict in session '{conf['session_id']}': "
                    f"skipped '{conf['new_label']}' {conf['new_span']} overlapping existing "
                    f"'{conf['existing_label']}' {conf['existing_span']}",
                    file=sys.stderr,
                )
            print(
                f"Imported {path.name} -> db={target_db}: "
                f"telemetry +{res['inserted_telemetry']} (dup={res['skipped_duplicate_telemetry']}), "
                f"labels +{res['inserted_labels']} (merged={res['merged_labels']}, "
                f"dup={res['skipped_duplicate_labels']}, conflicts={res['conflicting_label_overlaps']}), "
                f"invalid={res['skipped_invalid']} errors_by_type={res['error_counts']}"
            )
    except TransactionTimeoutError as exc:
        print(f"[error] Database transaction timeout (outcome={exc.outcome}): {exc}", file=sys.stderr)
        return 1
    except (FileNotFoundError, CsvImportError, sqlite3.Error, TimeoutError, RuntimeError, OSError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""BuildPulse FF-180 Session CSV Quality & Contract Checker.

Checks a recorded session CSV against docs/session_format.md rules, timing
continuity, sensor health flags vs nulls, sudden jumps, seq/uptime monotonicity,
and label discipline, returning PASS, WARN, or FAIL.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any


EXPECTED_COLUMNS: list[str] = [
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
    "ok_rain",
    "ok_soil",
    "ok_water",
    "ok_mq2",
    "ok_dht",
    "ok_mpu",
    "ok_piezo",
    "mode",
    "local_alert",
    "fw",
    "buffered",
    "rssi_dbm",
    "free_heap",
    "boot_count",
    "label",
    "session_id",
    "recv_ts",
    "recv_iso",
]

BASE_LABELS: set[str] = {
    "unlabeled",
    "transition",
    "healthy",
    "rain_dry",
    "rain_wet",
    "soil_air",
    "soil_dry",
    "soil_moist",
    "water_0",
    "water_low",
    "water_high",
    "gas_clean",
    "gas_test",
    "tilt_0p5",
    "tilt_1",
    "tilt_2",
    "tilt_5",
    "tap_test",
    "shake",
    "wifi_off",
    "load_switch",
}

STIMULUS_RECOVERY_BASES: set[str] = BASE_LABELS - {"unlabeled", "transition"}
VALID_LABELS: set[str] = BASE_LABELS | {f"{lbl}_recovery" for lbl in STIMULUS_RECOVERY_BASES}

SENSOR_OK_MAP: dict[str, str] = {
    "rain_raw": "ok_rain",
    "soil_raw": "ok_soil",
    "water_raw": "ok_water",
    "mq2_raw": "ok_mq2",
    "temp_c": "ok_dht",
    "humidity": "ok_dht",
    "tilt_x_deg": "ok_mpu",
    "tilt_y_deg": "ok_mpu",
    "vib_g": "ok_mpu",
    "piezo_peak": "ok_piezo",
    "piezo_bursts": "ok_piezo",
}

ADC_CLIP_COLUMNS: set[str] = {"rain_raw", "soil_raw", "water_raw", "mq2_raw", "piezo_peak"}
NUMERIC_SENSOR_COLUMNS: list[str] = list(SENSOR_OK_MAP.keys())


def is_valid_label(label: str) -> bool:
    """Return True if label is in the documented P7 vocabulary or *_recovery."""
    return label in VALID_LABELS


def _is_empty(val: str | None) -> bool:
    if val is None:
        return True
    s = val.strip().lower()
    return s == "" or s in {"nan", "null", "none"}


def _parse_bool(val: str | None) -> bool | None:
    if val is None:
        return None
    s = val.strip().lower()
    if s in {"true", "1"}:
        return True
    if s in {"false", "0"}:
        return False
    return None


def _parse_float(val: str | None) -> float | None:
    if _is_empty(val):
        return None
    try:
        x = float(val)  # type: ignore[arg-type]
    except ValueError:
        return None
    return None if math.isnan(x) else x


def _median_and_mad(values: list[float]) -> tuple[float, float]:
    med = statistics.median(values)
    abs_devs = [abs(v - med) for v in values]
    mad = statistics.median(abs_devs)
    return med, mad


def check_session(csv_path: Path) -> dict[str, Any]:
    """Inspect a session CSV file and return structured metrics and verdict."""
    if not csv_path.exists():
        return {
            "file": str(csv_path),
            "verdict": "FAIL",
            "fail_reasons": [f"File not found: {csv_path}"],
            "warnings": [],
            "rows": 0,
            "columns_match": False,
        }

    with csv_path.open("r", newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    columns_match = fieldnames == EXPECTED_COLUMNS
    fail_reasons: list[str] = []
    warnings: list[str] = []

    if not columns_match:
        missing = [c for c in EXPECTED_COLUMNS if c not in fieldnames]
        extra = [c for c in fieldnames if c not in EXPECTED_COLUMNS]
        fail_reasons.append(
            f"Columns mismatch (missing={missing}, extra={extra}, order_match={fieldnames == EXPECTED_COLUMNS})"
        )

    n_rows = len(rows)
    if n_rows == 0:
        fail_reasons.append("CSV has 0 data rows")
        return {
            "file": str(csv_path),
            "verdict": "FAIL",
            "fail_reasons": fail_reasons,
            "warnings": warnings,
            "rows": 0,
            "live_rows": 0,
            "buffered_rows": 0,
            "duration_min": 0.0,
            "median_interval_s": None,
            "biggest_gap_s": None,
            "nan_rate_per_column": {},
            "constant_columns": [],
            "sudden_jumps": [],
            "labels": {},
            "late_label_warnings": [],
            "seq_non_monotonic": [],
            "uptime_non_monotonic": [],
            "seq_gaps": [],
            "columns_match": columns_match,
        }

    # Separate live rows vs buffered rows using buffered column if present
    live_indices: list[int] = []
    buffered_count = 0
    for idx, row in enumerate(rows):
        if _parse_bool(row.get("buffered")) is True:
            buffered_count += 1
        else:
            live_indices.append(idx)

    # Timing stats on live rows (fall back to all rows if all are buffered)
    timing_indices = live_indices if live_indices else list(range(n_rows))
    recv_times: list[tuple[int, float]] = []
    for idx in timing_indices:
        t = _parse_float(rows[idx].get("recv_ts"))
        if t is not None:
            recv_times.append((idx, t))

    duration_min = 0.0
    median_interval_s: float | None = None
    biggest_gap_s: float | None = None
    gaps_over_5s: list[dict[str, Any]] = []

    if len(recv_times) >= 2:
        duration_min = (recv_times[-1][1] - recv_times[0][1]) / 60.0
        intervals: list[float] = []
        for k in range(1, len(recv_times)):
            prev_idx, prev_t = recv_times[k - 1]
            cur_idx, cur_t = recv_times[k]
            dt = cur_t - prev_t
            intervals.append(dt)
            if dt > 5.0:
                mode_prev = (rows[prev_idx].get("mode") or "").strip().lower()
                mode_cur = (rows[cur_idx].get("mode") or "").strip().lower()
                gap_info = {
                    "prev_row": prev_idx,
                    "row": cur_idx,
                    "gap_s": round(dt, 3),
                    "mode_prev": mode_prev,
                    "mode_cur": mode_cur,
                }
                gaps_over_5s.append(gap_info)
                if mode_prev == "normal" or mode_cur == "normal":
                    fail_reasons.append(
                        f"Missing rows: gap of {dt:.2f} s (>5 s) in normal mode between rows {prev_idx} and {cur_idx}"
                    )
                else:
                    warnings.append(
                        f"Gap of {dt:.2f} s (>5 s) in non-normal mode ({mode_prev}/{mode_cur}) at row {cur_idx}"
                    )
        median_interval_s = round(statistics.median(intervals), 3)
        biggest_gap_s = round(max(intervals), 3)

    # NaN rate per column & constant columns
    nan_rate_per_column: dict[str, float] = {}
    constant_columns: list[str] = []
    for col in fieldnames:
        empty_cnt = sum(1 for r in rows if _is_empty(r.get(col)))
        nan_rate_per_column[col] = round(100.0 * empty_cnt / n_rows, 2)
        non_empty = [r.get(col, "").strip() for r in rows if not _is_empty(r.get(col))]
        if non_empty and len(set(non_empty)) == 1:
            constant_columns.append(col)

    # ok_* vs null checks
    ok_true_null_violations: dict[str, int] = {}
    for sensor_col, ok_col in SENSOR_OK_MAP.items():
        if sensor_col not in fieldnames or ok_col not in fieldnames:
            continue
        ok_true_rows = [i for i, r in enumerate(rows) if _parse_bool(r.get(ok_col)) is True]
        if not ok_true_rows:
            continue
        null_in_ok = [i for i in ok_true_rows if _is_empty(rows[i].get(sensor_col))]
        if null_in_ok:
            ok_true_null_violations[sensor_col] = len(null_in_ok)
            pct = 100.0 * len(null_in_ok) / len(ok_true_rows)
            fail_reasons.append(
                f"{sensor_col} has {len(null_in_ok)}/{len(ok_true_rows)} ({pct:.1f}%) null/NaN rows while {ok_col}=True"
            )
            if pct > 5.0:
                fail_reasons.append(
                    f"{sensor_col} NaN rate {pct:.1f}% exceeds 5% while {ok_col}=True"
                )

    # Label stats & unknown label check
    labels_summary: dict[str, dict[str, Any]] = {}
    unknown_labels: set[str] = set()
    label_change_events: list[tuple[int, float, str]] = []  # (row_idx, recv_ts, new_label)
    prev_label: str | None = None

    for k, idx in enumerate(timing_indices):
        row = rows[idx]
        lbl = (row.get("label") or "").strip()
        if not is_valid_label(lbl):
            unknown_labels.add(lbl)
        t = _parse_float(row.get("recv_ts"))
        if prev_label is not None and lbl != prev_label and t is not None:
            label_change_events.append((idx, t, lbl))
        prev_label = lbl

    # Also check any buffered rows for unknown labels
    for row in rows:
        lbl = (row.get("label") or "").strip()
        if not is_valid_label(lbl):
            unknown_labels.add(lbl)

    if unknown_labels:
        fail_reasons.append(f"Unknown label(s): {sorted(unknown_labels)}")

    # Compute rows & minutes per label over all live rows (or all rows)
    for k, idx in enumerate(timing_indices):
        lbl = (rows[idx].get("label") or "").strip()
        entry = labels_summary.setdefault(lbl, {"rows": 0, "seconds": 0.0, "minutes": 0.0})
        entry["rows"] += 1
        if k + 1 < len(timing_indices):
            t0 = _parse_float(rows[idx].get("recv_ts"))
            t1 = _parse_float(rows[timing_indices[k + 1]].get("recv_ts"))
            if t0 is not None and t1 is not None and t1 >= t0:
                entry["seconds"] += (t1 - t0)
    for entry in labels_summary.values():
        entry["minutes"] = round(entry["seconds"] / 60.0, 3)

    # Monotonic seq & uptime_ms + seq gaps (on live rows)
    seq_non_monotonic: list[dict[str, Any]] = []
    uptime_non_monotonic: list[dict[str, Any]] = []
    seq_gaps: list[dict[str, Any]] = []

    prev_seq: int | None = None
    prev_uptime: int | None = None
    for idx in timing_indices:
        row = rows[idx]
        seq_f = _parse_float(row.get("seq"))
        up_f = _parse_float(row.get("uptime_ms"))
        seq_v = int(seq_f) if seq_f is not None else None
        up_v = int(up_f) if up_f is not None else None

        if seq_v is not None and prev_seq is not None:
            if seq_v <= prev_seq:
                seq_non_monotonic.append({"row": idx, "prev_seq": prev_seq, "seq": seq_v})
            elif seq_v - prev_seq > 1:
                seq_gaps.append({"row": idx, "prev_seq": prev_seq, "seq": seq_v, "missed": seq_v - prev_seq - 1})
        if seq_v is not None:
            prev_seq = seq_v

        if up_v is not None and prev_uptime is not None:
            if up_v < prev_uptime:
                uptime_non_monotonic.append({"row": idx, "prev_uptime_ms": prev_uptime, "uptime_ms": up_v})
        if up_v is not None:
            prev_uptime = up_v

    if seq_non_monotonic:
        warnings.append(f"Non-monotonic seq (possible reboot) at {len(seq_non_monotonic)} point(s)")
    if uptime_non_monotonic:
        warnings.append(f"Non-monotonic uptime_ms (reboot) at {len(uptime_non_monotonic)} point(s)")
    if seq_gaps:
        warnings.append(f"Detected {len(seq_gaps)} seq gap(s)")

    # Sudden jumps (> 6 MAD between consecutive rows, ignoring 0..4095 clipping)
    sudden_jumps: list[dict[str, Any]] = []
    for col in NUMERIC_SENSOR_COLUMNS:
        if col not in fieldnames:
            continue
        ok_col = SENSOR_OK_MAP[col]
        series: list[tuple[int, float, float | None]] = []
        for idx in timing_indices:
            if ok_col in fieldnames and _parse_bool(rows[idx].get(ok_col)) is False:
                continue
            v = _parse_float(rows[idx].get(col))
            if v is not None:
                series.append((idx, v, _parse_float(rows[idx].get("recv_ts"))))

        if len(series) < 4:
            continue

        diffs: list[float] = []
        diff_records: list[tuple[int, float, float, float | None, float]] = []
        for k in range(1, len(series)):
            prev_idx, v0, _ = series[k - 1]
            cur_idx, v1, t1 = series[k]
            if col in ADC_CLIP_COLUMNS and ((v0 <= 0 and v1 <= 0) or (v0 >= 4095 and v1 >= 4095)):
                continue
            d = abs(v1 - v0)
            diffs.append(d)
            diff_records.append((cur_idx, v0, v1, t1, d))

        if len(diffs) < 3:
            continue
        _, mad = _median_and_mad(diffs)
        _, val_mad = _median_and_mad([x[1] for x in series])
        scale_mad = max(mad, val_mad)
        if scale_mad <= 0.0:
            continue
        threshold = 6.0 * scale_mad
        for cur_idx, v0, v1, t1, d in diff_records:
            if d > threshold:
                sudden_jumps.append(
                    {
                        "column": col,
                        "row": cur_idx,
                        "recv_ts": t1,
                        "prev": v0,
                        "curr": v1,
                        "delta": round(d, 4),
                        "threshold_6mad": round(threshold, 4),
                    }
                )

    if sudden_jumps:
        warnings.append(f"Detected {len(sudden_jumps)} sudden sensor jump(s) (> 6 MAD)")

    # Late-label warnings: a label change less than 5 s before a large jump in a sensor
    late_label_warnings: list[dict[str, Any]] = []
    for ch_idx, ch_t, new_lbl in label_change_events:
        for jmp in sudden_jumps:
            jt = jmp.get("recv_ts")
            if jt is None:
                continue
            dt_after_change = jt - ch_t
            if 0.0 <= dt_after_change < 5.0:
                late_label_warnings.append(
                    {
                        "label": new_lbl,
                        "label_change_row": ch_idx,
                        "jump_row": jmp["row"],
                        "column": jmp["column"],
                        "seconds_between": round(dt_after_change, 3),
                    }
                )
    if late_label_warnings:
        warnings.append(
            f"Late-label warning: {len(late_label_warnings)} label change(s) < 5 s before a large sensor jump"
        )

    if fail_reasons:
        verdict = "FAIL"
    elif warnings:
        verdict = "WARN"
    else:
        verdict = "PASS"

    return {
        "file": str(csv_path),
        "verdict": verdict,
        "fail_reasons": fail_reasons,
        "warnings": warnings,
        "rows": n_rows,
        "live_rows": len(live_indices),
        "buffered_rows": buffered_count,
        "duration_min": round(duration_min, 3),
        "median_interval_s": median_interval_s,
        "biggest_gap_s": biggest_gap_s,
        "nan_rate_per_column": nan_rate_per_column,
        "constant_columns": constant_columns,
        "sudden_jumps": sudden_jumps,
        "labels": labels_summary,
        "late_label_warnings": late_label_warnings,
        "seq_non_monotonic": seq_non_monotonic,
        "uptime_non_monotonic": uptime_non_monotonic,
        "seq_gaps": seq_gaps,
        "columns_match": columns_match,
    }


def format_report(res: dict[str, Any]) -> str:
    """Format a human-readable summary of check_session() results."""
    lines = [
        f"File:                 {res['file']}",
        f"Verdict:              {res['verdict']}",
        f"Columns match spec:   {res['columns_match']}",
        f"Rows (live/buffered): {res['rows']} ({res.get('live_rows', res['rows'])}/{res.get('buffered_rows', 0)})",
        f"Duration (min):       {res.get('duration_min', 0.0):.3f}",
        f"Median interval (s):  {res.get('median_interval_s')}",
        f"Biggest gap (s):      {res.get('biggest_gap_s')}",
        f"Constant columns:     {', '.join(res.get('constant_columns', [])) or 'none'}",
        f"Seq non-monotonic:    {len(res.get('seq_non_monotonic', []))}",
        f"Uptime non-monotonic: {len(res.get('uptime_non_monotonic', []))}",
        f"Seq gaps:             {len(res.get('seq_gaps', []))}",
        f"Sudden jumps (>6MAD): {len(res.get('sudden_jumps', []))}",
        f"Late-label warnings:  {len(res.get('late_label_warnings', []))}",
        "Labels:",
    ]
    for lbl, info in sorted(res.get("labels", {}).items()):
        lines.append(f"  - {lbl}: {info['rows']} rows, {info['minutes']:.3f} min")

    non_zero_nan = {k: v for k, v in res.get("nan_rate_per_column", {}).items() if v > 0}
    lines.append(f"NaN rates (>0%):      {non_zero_nan or 'all 0%'}")

    if res.get("fail_reasons"):
        lines.append("FAIL reasons:")
        for reason in res["fail_reasons"]:
            lines.append(f"  * {reason}")
    if res.get("warnings"):
        lines.append("Warnings:")
        for warn in res["warnings"]:
            lines.append(f"  * {warn}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate BuildPulse session CSV quality and schema")
    parser.add_argument("csv_path", type=Path, help="Path to session CSV file")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of text report")
    args = parser.parse_args(argv)

    result = check_session(args.csv_path)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_report(result))
    return 1 if result["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())

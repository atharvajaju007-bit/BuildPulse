"""BuildPulse FF-180 Session Manifest & Training Readiness Generator.

Scans data/sessions/ for non-aborted session CSVs, runs tools/session_check.py,
computes SHA-256 hashes, writes data/sessions/MANIFEST.csv and
data/sessions/READINESS.md.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.session_check import check_session  # noqa: E402

DEFAULT_SESSIONS_DIR = REPO_ROOT / "data" / "sessions"
MANIFEST_COLUMNS = [
    "file",
    "session_id",
    "date",
    "labels",
    "minutes_per_label",
    "rows",
    "sha256",
    "session_check_verdict",
    "operator",
    "sensors_missing",
    "data_source",
]

MIN_HEALTHY_SESSIONS = 3
MIN_HEALTHY_MINUTES = 30.0
MIN_SESSIONS_PER_STATE = 3

TRAINING_STATES = [
    "healthy",
    "rain_dry",
    "rain_wet",
    "soil_air",
    "soil_dry",
    "soil_moist",
    "water_0",
    "water_low",
    "water_high",
    "wifi_off",
    "load_switch",
    "gas_clean",
    "gas_test",
    "tilt_0p5",
    "tilt_1",
    "tilt_2",
    "tilt_5",
    "tap_test",
    "shake",
]

SENSOR_BLOCKED_STATES: dict[str, list[str]] = {
    "mpu": ["tilt_0p5", "tilt_1", "tilt_2", "tilt_5", "tap_test", "shake"],
    "mq2": ["gas_clean", "gas_test"],
    "piezo": ["tap_test", "shake"],
    "rain": ["rain_dry", "rain_wet"],
    "soil": ["soil_air", "soil_dry", "soil_moist"],
    "water": ["water_0", "water_low", "water_high"],
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _detect_false_ok_sensors(csv_path: Path) -> set[str]:
    """Return sensor names whose ok_* column is False in every row (or any row)."""
    false_sensors: set[str] = set()
    ok_cols = ["ok_rain", "ok_soil", "ok_water", "ok_mq2", "ok_dht", "ok_mpu", "ok_piezo"]
    with csv_path.open("r", newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    if not rows:
        return false_sensors
    for col in ok_cols:
        if col not in (reader.fieldnames or []):
            continue
        vals = [(r.get(col) or "").strip().lower() for r in rows]
        if vals and all(v in {"false", "0", ""} for v in vals):
            false_sensors.add(col.removeprefix("ok_"))
    return false_sensors


def build_manifest(sessions_dir: Path) -> tuple[list[dict[str, Any]], str]:
    """Scan sessions_dir, write MANIFEST.csv and READINESS.md, return rows & markdown."""
    sessions_dir.mkdir(parents=True, exist_ok=True)
    csv_files = sorted(
        p
        for p in sessions_dir.glob("*.csv")
        if p.name != "MANIFEST.csv" and "_aborted" not in p.stem
    )

    manifest_rows: list[dict[str, Any]] = []
    state_sessions: dict[str, set[str]] = defaultdict(set)
    state_minutes: dict[str, float] = defaultdict(float)
    healthy_30m_sessions: set[str] = set()
    all_missing_sensors: set[str] = set()

    for csv_path in csv_files:
        chk = check_session(csv_path)
        verdict = chk["verdict"]
        labels_dict = chk.get("labels") or {}
        labels_list = sorted(labels_dict.keys())
        minutes_map = {k: round(v.get("minutes", 0.0), 3) for k, v in sorted(labels_dict.items())}

        meta_path = csv_path.with_suffix(".json")
        meta: dict[str, Any] = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                meta = {}

        session_id = str(meta.get("session_id") or "")
        date_str = str(meta.get("date") or "")
        operator = str(meta.get("operator") or "")
        data_source = str(meta.get("data_source") or "unknown")
        meta_missing = meta.get("sensors_missing")
        if isinstance(meta_missing, list):
            missing_set = {str(s) for s in meta_missing}
        else:
            missing_set = _detect_false_ok_sensors(csv_path)
        all_missing_sensors |= missing_set

        digest = sha256_file(csv_path)
        manifest_rows.append(
            {
                "file": csv_path.name,
                "session_id": session_id,
                "date": date_str,
                "labels": ";".join(labels_list),
                "minutes_per_label": json.dumps(minutes_map, separators=(",", ":")),
                "rows": chk.get("rows", 0),
                "sha256": digest,
                "session_check_verdict": verdict,
                "operator": operator,
                "sensors_missing": ";".join(sorted(missing_set)),
                "data_source": data_source,
            }
        )

        # Count non-FAIL sessions toward training readiness
        if verdict != "FAIL":
            for lbl, info in labels_dict.items():
                if lbl in {"unlabeled", "transition"} or lbl.endswith("_recovery"):
                    continue
                mins = float(info.get("minutes", 0.0))
                state_sessions[lbl].add(csv_path.name)
                state_minutes[lbl] += mins
                if lbl == "healthy" and mins >= MIN_HEALTHY_MINUTES:
                    healthy_30m_sessions.add(csv_path.name)

    manifest_path = sessions_dir / "MANIFEST.csv"
    with manifest_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        writer.writerows(manifest_rows)

    blocked_states: dict[str, list[str]] = {}
    for sensor in sorted(all_missing_sensors):
        for st in SENSOR_BLOCKED_STATES.get(sensor, []):
            blocked_states.setdefault(st, []).append(sensor)

    lines: list[str] = [
        "# BuildPulse Training Data Readiness",
        "",
        "## Minimum Requirements",
        f"- At least **{MIN_HEALTHY_SESSIONS} independent `healthy` sessions** of **{MIN_HEALTHY_MINUTES:.0f}+ continuous minutes** each (separate session files).",
        f"- At least **{MIN_SESSIONS_PER_STATE} independent sessions** for every state intended for training (separate session files).",
        "",
        "## What Is Present",
        f"- Total non-aborted session files scanned: **{len(manifest_rows)}**",
        f"- Qualifying `healthy` 30+ min sessions: **{len(healthy_30m_sessions)} / {MIN_HEALTHY_SESSIONS}**"
        + (f" ({', '.join(sorted(healthy_30m_sessions))})" if healthy_30m_sessions else ""),
        "",
        "| State Label | Independent Sessions | Total Minutes | Status vs Min (3) |",
        "| --- | ---: | ---: | --- |",
    ]

    all_observed = sorted(set(TRAINING_STATES) | set(state_sessions.keys()))
    missing_items: list[str] = []

    if len(healthy_30m_sessions) < MIN_HEALTHY_SESSIONS:
        need_h = MIN_HEALTHY_SESSIONS - len(healthy_30m_sessions)
        missing_items.append(
            f"`healthy` (30+ min continuous): have {len(healthy_30m_sessions)}, need {need_h} more independent 30+ min session(s)."
        )

    for st in all_observed:
        cnt = len(state_sessions.get(st, set()))
        mins = round(state_minutes.get(st, 0.0), 2)
        if st in blocked_states:
            status = f"BLOCKED (missing/broken: {', '.join(sorted(blocked_states[st]))})"
        elif st == "healthy":
            status = "READY" if len(healthy_30m_sessions) >= MIN_HEALTHY_SESSIONS else f"NEED {MIN_HEALTHY_SESSIONS - len(healthy_30m_sessions)} MORE (30+ min)"
        elif cnt >= MIN_SESSIONS_PER_STATE:
            status = "READY"
        else:
            need = MIN_SESSIONS_PER_STATE - cnt
            status = f"NEED {need} MORE"
            missing_items.append(f"`{st}`: have {cnt}/{MIN_SESSIONS_PER_STATE} session(s), need {need} more.")
        lines.append(f"| `{st}` | {cnt} | {mins:.2f} | {status} |")

    lines.extend(["", "## What Is Missing"])
    if missing_items:
        for item in missing_items:
            lines.append(f"- {item}")
    else:
        lines.append("- All unblocked training state minimums are satisfied.")

    lines.extend(["", "## Blocked States (Non-Working Sensors)"])
    if blocked_states:
        for st, sensors in sorted(blocked_states.items()):
            lines.append(f"- `{st}`: blocked by non-working sensor(s) `{', '.join(sorted(sensors))}`")
    else:
        lines.append("- None (no non-working sensors reported in scanned sessions).")

    readiness_md = "\n".join(lines) + "\n"
    (sessions_dir / "READINESS.md").write_text(readiness_md, encoding="utf-8")
    return manifest_rows, readiness_md


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate MANIFEST.csv and READINESS.md for data/sessions/")
    parser.add_argument("--sessions-dir", type=Path, default=DEFAULT_SESSIONS_DIR)
    args = parser.parse_args(argv)
    rows, readiness = build_manifest(args.sessions_dir)
    print(f"Wrote {len(rows)} session(s) to {args.sessions_dir / 'MANIFEST.csv'}")
    print(readiness)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

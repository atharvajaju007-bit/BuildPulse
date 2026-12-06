"""Soak test: replay-based healthy run (>=30 min virtual time) counting unexpected alerts."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.common import ALERT_CLASSES, write_accuracy_snippet
from backend.app.config import load_config
from backend.app.replay import replay_csv, replay_rows


def _generate_healthy_rows(duration_min: float, interval_s: float) -> list[dict]:
    count = max(1, int((duration_min * 60.0) / interval_s))
    return [
        {
            "schema_version": 1, "node_id": "pillar1", "seq": i,
            "ts": 1_796_432_000 + int(i * interval_s),
            "uptime_ms": int((i + 1) * interval_s * 1000),
            "rain_raw": 3100, "soil_raw": 2400, "water_raw": 0, "mq2_raw": 1500,
            "temp_c": 28.4, "humidity": 55.2, "tilt_x_deg": 0.02, "tilt_y_deg": -0.03,
            "vib_g": 0.004, "piezo_peak": 120, "piezo_bursts": 0,
            "mode": "normal", "local_alert": False, "fw": "0.1.0",
        }
        for i in range(count)
    ]


def run_soak(
    duration_min: float = 30.0,
    csv_path: Path | None = None,
    baseline: dict | None = None,
) -> dict:
    """Run healthy soak test using replay/injectable clock and count alerts/faults."""
    cfg = load_config()
    with tempfile.TemporaryDirectory() as tmpdir:
        run_cfg = replace(cfg, db_path=Path(tmpdir) / "soak.db")
        if csv_path is not None:
            timeline = replay_csv(csv_path, run_cfg, baseline=baseline, speed=100.0)
        else:
            rows = _generate_healthy_rows(duration_min, cfg.telemetry_interval_s)
            timeline = replay_rows(rows, run_cfg, baseline=baseline, speed=100.0)

    alert_transitions = 0
    prev_level = None
    faults = 0
    for item in timeline:
        lvl = item["level"]
        if lvl == "FAULT":
            faults += 1
        if lvl != prev_level and lvl in ALERT_CLASSES:
            alert_transitions += 1
        prev_level = lvl

    return {
        "duration_min": duration_min,
        "packets": len(timeline),
        "alert_transitions": alert_transitions,
        "fault_packets": faults,
        "passed": alert_transitions == 0 and faults == 0 and len(timeline) > 0,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Run a >=30-minute healthy soak test (fast replay mode)")
    ap.add_argument("--duration-min", type=float, default=30.0, help="Virtual soak duration in minutes (default 30)")
    ap.add_argument("--csv", type=Path, default=None, help="Optional healthy session CSV to replay")
    ap.add_argument("--baseline-json", type=Path, default=None, help="Optional baseline JSON file")
    ap.add_argument("--out", type=Path, default=None, help="Optional markdown snippet output path")
    args = ap.parse_args()

    cfg = load_config()
    base_path = args.baseline_json or (cfg.stub_dir / "baseline.json")
    base = json.loads(base_path.read_text(encoding="utf-8"))
    res = run_soak(duration_min=args.duration_min, csv_path=args.csv, baseline=base)
    status = "PASS" if res["passed"] else "FAIL"
    summary = f"{status}: {res['packets']} packets, {res['alert_transitions']} alerts, {res['fault_packets']} faults"
    block = write_accuracy_snippet(
        args.out,
        args.csv.stem if args.csv else f"healthy_soak_{args.duration_min:g}m",
        1, summary,
        f"- Virtual duration: {args.duration_min:g} min | Packets: {res['packets']} | Alerts: {res['alert_transitions']}",
        is_simulator=(args.csv is None),
    )
    print(block)
    if not res["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

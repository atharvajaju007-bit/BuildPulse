"""Evaluate replayed sessions by session (never random row splits) against labels."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.common import ALERT_CLASSES, CLASSES, write_accuracy_snippet
from backend.app.config import load_config
from backend.app.replay import replay_csv


def score_session(timeline: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute per-session confusion matrix, precision/recall, FAR, MDR, and detection delay."""
    labeled = [item for item in timeline if item.get("label") in CLASSES]
    if not labeled:
        raise ValueError("Session contains no labeled rows matching Safe/Moderate/High/Critical")

    cm = {g: {p: 0 for p in CLASSES} for g in CLASSES}
    for item in labeled:
        gt, pred = item["label"], item["level"]
        if pred in CLASSES:
            cm[gt][pred] += 1

    per_class: dict[str, dict[str, float | None]] = {}
    for cls in CLASSES:
        tp = cm[cls][cls]
        fp = sum(cm[g][cls] for g in CLASSES if g != cls)
        fn = sum(cm[cls][p] for p in CLASSES if p != cls)
        per_class[cls] = {
            "precision": (tp / (tp + fp)) if (tp + fp) > 0 else None,
            "recall": (tp / (tp + fn)) if (tp + fn) > 0 else None,
        }

    safe_rows = [r for r in labeled if r["label"] == "Safe"]
    alert_rows = [r for r in labeled if r["label"] in ALERT_CLASSES]
    false_alarms = sum(1 for r in safe_rows if r["level"] in ALERT_CLASSES)
    missed = sum(1 for r in alert_rows if r["level"] not in ALERT_CLASSES)

    far = (false_alarms / len(safe_rows)) if safe_rows else None
    mdr = (missed / len(alert_rows)) if alert_rows else None

    first_gt_alert_t = next((r["t"] for r in labeled if r["label"] in ALERT_CLASSES), None)
    first_pred_alert_t = next(
        (r["t"] for r in labeled if first_gt_alert_t is not None and r["t"] >= first_gt_alert_t and r["level"] in ALERT_CLASSES),
        None,
    )
    delay_s = (first_pred_alert_t - first_gt_alert_t) if (first_gt_alert_t is not None and first_pred_alert_t is not None) else None
    return {
        "n_labeled": len(labeled),
        "confusion_matrix": cm,
        "per_class": per_class,
        "false_alarm_rate": far,
        "missed_detection_rate": mdr,
        "detection_delay_s": delay_s,
    }


def evaluate_sessions(
    session_paths: list[Path],
    baseline: dict[str, Any] | None = None,
    *,
    is_simulator: bool = False,
) -> dict[str, Any]:
    """Replay each session independently and report metrics plus spread across sessions."""
    cfg = load_config()
    per_session = [score_session(replay_csv(p, cfg, baseline=baseline)) for p in session_paths]

    def _spread(key: str) -> dict[str, float | None]:
        vals = [s[key] for s in per_session if s[key] is not None]
        if not vals:
            return {"mean": None, "std": None, "min": None, "max": None}
        return {
            "mean": statistics.mean(vals),
            "std": statistics.pstdev(vals) if len(vals) > 1 else 0.0,
            "min": min(vals),
            "max": max(vals),
        }

    return {
        "is_simulator_pipeline_only": is_simulator,
        "sessions": [str(p) for p in session_paths],
        "per_session": per_session,
        "spread": {
            "false_alarm_rate": _spread("false_alarm_rate"),
            "missed_detection_rate": _spread("missed_detection_rate"),
            "detection_delay_s": _spread("detection_delay_s"),
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate BuildPulse pipeline by session CSV (never random row splits)")
    ap.add_argument("sessions", nargs="+", type=Path, help="One or more labeled session CSV files")
    ap.add_argument("--baseline-json", type=Path, default=None, help="Optional baseline JSON file")
    ap.add_argument("--simulator", action="store_true", help="Mark output as simulator pipeline test only, not accuracy")
    ap.add_argument("--out", type=Path, default=None, help="Optional output markdown snippet path")
    args = ap.parse_args()

    base = json.loads(args.baseline_json.read_text(encoding="utf-8")) if args.baseline_json else None
    report = evaluate_sessions(args.sessions, baseline=base, is_simulator=args.simulator)
    sp = report["spread"]
    summary = (
        f"FAR={sp['false_alarm_rate']['mean']} (std={sp['false_alarm_rate']['std']}), "
        f"MDR={sp['missed_detection_rate']['mean']} (std={sp['missed_detection_rate']['std']}), "
        f"delay_s={sp['detection_delay_s']['mean']}"
    )
    block = write_accuracy_snippet(
        args.out,
        scenario=", ".join(p.stem for p in args.sessions),
        runs=len(args.sessions),
        summary_line=summary,
        details=f"```json\n{json.dumps(report, indent=2)}\n```",
        is_simulator=args.simulator,
    )
    print(block)


if __name__ == "__main__":
    main()

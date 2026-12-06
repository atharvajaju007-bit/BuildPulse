"""Evaluate replayed sessions by session with SEPARATE rule-based and ML metrics."""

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

from backend.app.config import load_config
from backend.app.ml_advisor import MlAdvisor
from backend.app.replay import replay_csv
from ml.common import ALERT_CLASSES, CLASSES, map_label_to_level, write_accuracy_snippet


def _compute_metrics_from_preds(
    labeled: list[dict[str, Any]],
    pred_extractor,
) -> dict[str, Any]:
    cm = {g: {p: 0 for p in CLASSES} for g in CLASSES}
    abstained = 0
    fault_count = 0
    no_data_count = 0
    evaluated = 0
    correct = 0

    for item in labeled:
        gt = item["label"]
        pred = pred_extractor(item)
        if pred == "FAULT":
            fault_count += 1
            abstained += 1
            continue
        if pred == "NO DATA":
            no_data_count += 1
            abstained += 1
            continue
        if pred not in CLASSES:
            abstained += 1
            continue
        evaluated += 1
        cm[gt][pred] += 1
        if pred == gt:
            correct += 1

    per_class: dict[str, dict[str, float | None]] = {}
    for cls in CLASSES:
        tp = cm[cls][cls]
        fp = sum(cm[g][cls] for g in CLASSES if g != cls)
        fn = sum(cm[cls][p] for p in CLASSES if p != cls)
        prec = (tp / (tp + fp)) if (tp + fp) > 0 else None
        rec = (tp / (tp + fn)) if (tp + fn) > 0 else None
        f1 = (2 * prec * rec / (prec + rec)) if (prec is not None and rec is not None and (prec + rec) > 0) else None
        per_class[cls] = {"precision": prec, "recall": rec, "f1": f1}

    safe_eval = [r for r in labeled if r["label"] == "Safe" and pred_extractor(r) in CLASSES]
    alert_eval = [r for r in labeled if r["label"] in ALERT_CLASSES and pred_extractor(r) in CLASSES]
    false_alarms = sum(1 for r in safe_eval if pred_extractor(r) in ALERT_CLASSES)
    missed = sum(1 for r in alert_eval if pred_extractor(r) not in ALERT_CLASSES)

    far = (false_alarms / len(safe_eval)) if safe_eval else None
    mdr = (missed / len(alert_eval)) if alert_eval else None

    first_gt_crit_t = next((r["t"] for r in labeled if r["label"] == "Critical"), None)
    first_pred_crit_t = next(
        (
            r["t"]
            for r in labeled
            if first_gt_crit_t is not None and r["t"] >= first_gt_crit_t and pred_extractor(r) == "Critical"
        ),
        None,
    )
    crit_delay_s = (
        (first_pred_crit_t - first_gt_crit_t)
        if (first_gt_crit_t is not None and first_pred_crit_t is not None)
        else None
    )

    return {
        "evaluated_samples": evaluated,
        "abstained_or_unavailable_predictions": abstained,
        "fault_count": fault_count,
        "no_data_count": no_data_count,
        "accuracy": (correct / evaluated) if evaluated > 0 else None,
        "confusion_matrix": cm,
        "per_class": per_class,
        "false_alarm_rate": far,
        "missed_detection_rate": mdr,
        "critical_detection_delay_s": crit_delay_s,
    }


def score_session(
    timeline: list[dict[str, Any]],
    *,
    skipped_invalid: int = 0,
    session_name: str = "session",
    include_soil_air: bool = False,
) -> dict[str, Any]:
    """Compute separate rule-based, ML classifier, and ML anomaly metrics for one session."""
    labeled: list[dict[str, Any]] = []
    for item in timeline:
        mapped = map_label_to_level(item.get("label"), include_soil_air=include_soil_air)
        if mapped in CLASSES:
            labeled.append(dict(item, label=mapped, raw_label=item.get("label")))
    if not labeled:
        raise ValueError("Session contains no labeled rows matching docs/state_level_map.md or Safe/Moderate/High/Critical")

    unlabeled = len(timeline) - len(labeled)
    rule_metrics = _compute_metrics_from_preds(labeled, lambda r: r.get("level"))
    ml_metrics = _compute_metrics_from_preds(
        labeled, lambda r: (r["ml"]["level"] if isinstance(r.get("ml"), dict) else None)
    )

    anom_items = [r for r in labeled if isinstance(r.get("ml"), dict) and r["ml"].get("is_anomaly") is not None]
    safe_anom = [r for r in anom_items if r["label"] == "Safe"]
    alert_anom = [r for r in anom_items if r["label"] in ALERT_CLASSES]
    ml_anomaly_metrics = {
        "evaluated_samples": len(anom_items),
        "safe_anomaly_rate": (sum(1 for r in safe_anom if r["ml"]["is_anomaly"]) / len(safe_anom)) if safe_anom else None,
        "alert_anomaly_rate": (sum(1 for r in alert_anom if r["ml"]["is_anomaly"]) / len(alert_anom)) if alert_anom else None,
    }

    return {
        "session": session_name,
        "n_labeled": len(labeled),
        "skipped_or_invalid_samples": skipped_invalid + unlabeled,
        "rule_metrics": rule_metrics,
        "ml_metrics": ml_metrics,
        "ml_anomaly_metrics": ml_anomaly_metrics,
    }


def _spread(per_session: list[dict[str, Any]], block: str, metric: str) -> dict[str, float | None]:
    vals = [s[block][metric] for s in per_session if s[block][metric] is not None]
    if not vals:
        return {"mean": None, "std": None, "min": None, "max": None}
    return {
        "mean": statistics.mean(vals),
        "std": statistics.pstdev(vals) if len(vals) > 1 else 0.0,
        "min": min(vals),
        "max": max(vals),
    }


def evaluate_sessions(
    session_paths: list[Path],
    baseline: dict[str, Any] | None = None,
    *,
    models_dir: Path | None = None,
    attach_ml: bool = True,
    is_simulator: bool = False,
) -> dict[str, Any]:
    """Replay each session independently with MlAdvisor attached and report rule vs ML metrics."""
    cfg = load_config()
    advisor = (
        MlAdvisor(
            models_dir or cfg.ml_models_dir,
            enabled=cfg.ml.enabled,
            expected_windows_s=cfg.feature_windows_s,
            expected_schema_version=cfg.ml.feature_schema_version,
            enforce_baseline_match=cfg.ml.enforce_baseline_match,
            use_laser_features=cfg.ml.use_laser_features,
            baseline=baseline,
        )
        if attach_ml
        else None
    )

    per_session: list[dict[str, Any]] = []
    for path in session_paths:
        stats: dict[str, int] = {}
        timeline = replay_csv(path, cfg, baseline=baseline, ml_advisor=advisor, stats_out=stats)
        per_session.append(
            score_session(
                timeline,
                skipped_invalid=stats.get("skipped_invalid", 0),
                session_name=path.stem,
            )
        )

    return {
        "is_simulator_pipeline_only": is_simulator,
        "ml_advisor_status": advisor.status_report() if advisor is not None else {"available": False, "status": "disabled"},
        "sessions": [str(p) for p in session_paths],
        "per_session": per_session,
        "rule_spread": {
            m: _spread(per_session, "rule_metrics", m)
            for m in ("accuracy", "false_alarm_rate", "missed_detection_rate", "critical_detection_delay_s")
        },
        "ml_spread": {
            m: _spread(per_session, "ml_metrics", m)
            for m in ("accuracy", "false_alarm_rate", "missed_detection_rate", "critical_detection_delay_s")
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Evaluate BuildPulse rule engine and ML models by session CSV")
    ap.add_argument("sessions", nargs="+", type=Path, help="One or more labeled session CSV files")
    ap.add_argument("--baseline-json", type=Path, default=None, help="Optional baseline JSON file")
    ap.add_argument("--models-dir", type=Path, default=None, help="ML models directory (default from server_config)")
    ap.add_argument("--no-ml", action="store_true", help="Run rule-only evaluation without attaching ML")
    ap.add_argument("--simulator", action="store_true", help="Mark output as simulator pipeline test only, not accuracy")
    ap.add_argument("--out", type=Path, default=None, help="Optional output markdown snippet path")
    args = ap.parse_args()

    base = json.loads(args.baseline_json.read_text(encoding="utf-8")) if args.baseline_json else None
    report = evaluate_sessions(
        args.sessions,
        baseline=base,
        models_dir=args.models_dir,
        attach_ml=not args.no_ml,
        is_simulator=args.simulator,
    )
    rs, ms = report["rule_spread"], report["ml_spread"]
    summary = (
        f"Rules[acc={rs['accuracy']['mean']}, FAR={rs['false_alarm_rate']['mean']}, MDR={rs['missed_detection_rate']['mean']}] | "
        f"ML[acc={ms['accuracy']['mean']}, FAR={ms['false_alarm_rate']['mean']}, MDR={ms['missed_detection_rate']['mean']}]"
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

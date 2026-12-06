"""Train advisory ML models (IsolationForest + RandomForest) using B5 rolling features.

Choice notes:
- Anomaly model: IsolationForest trained ONLY on healthy ('Safe') observations.
  Captures multivariate non-linear boundaries on standardized B5 rolling features
  without requiring failure labels, complementing rule-based univariate z-scores.
- Classifier: RandomForestClassifier evaluated with session-grouped cross-validation
  and/or a held-out session set (never random row splits, because neighbouring rows leak).
- Label mapping: Applies docs/state_level_map.md physical-state mapping, excludes
  unlabeled / transition / *_recovery / soil_air (by default) and buffered=True rows,
  and honors all ok_* flags and null sensor values cleanly via B5 rolling features.
- Baseline consistency: requires a valid baseline whenever baseline-dependent
  features (`robust_dev`) are enabled, and records `baseline_fingerprint` in metadata.
- Future work: LSTM sequence model skipped for v1 (per cut-list).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score
from sklearn.model_selection import GroupKFold, GroupShuffleSplit, LeaveOneGroupOut
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app.config import load_config
from backend.app.features import compute_rolling_features
from backend.app.ml_advisor import (
    FEATURE_SCHEMA_VERSION,
    build_feature_names,
    compute_baseline_fingerprint,
    vectorize_rolling_features,
)
from backend.app.replay import load_csv_rows, row_to_packet
from ml.common import CLASSES, current_git_commit, load_manifest_index, map_label_to_level


def _manifest_git_commit() -> str:
    manifest = _REPO_ROOT / "data" / "sessions" / "MANIFEST.csv"
    if not manifest.exists():
        return current_git_commit()
    commit = current_git_commit(manifest)
    return commit if commit != "unknown" else current_git_commit()


def extract_session_dataset(
    session_paths: list[Path],
    baseline: dict[str, Any] | None,
    windows_s: tuple[int, ...],
    node_id: str,
    *,
    use_laser_features: bool = False,
    require_baseline: bool = True,
    include_soil_air: bool = False,
) -> tuple[np.ndarray, list[str], list[str], list[str], dict[str, int]]:
    """Convert labeled session CSVs into (X, y, session_groups, feature_names, filter_stats)."""
    if require_baseline and (not baseline or not isinstance(baseline.get("sensors"), dict) or not baseline["sensors"]):
        raise ValueError("A valid baseline with sensors is required for training baseline-dependent features")

    feature_names = build_feature_names(windows_s, use_laser_features=use_laser_features)
    rows_x: list[list[float]] = []
    labels_y: list[str] = []
    groups: list[str] = []
    stats = {"total_rows": 0, "excluded_buffered": 0, "excluded_non_gt_labels": 0, "kept_rows": 0}

    for s_path in session_paths:
        raw_rows = load_csv_rows(s_path)
        history: list[dict[str, Any]] = []
        for idx, raw in enumerate(raw_rows):
            stats["total_rows"] += 1
            pkt, t_val, label = row_to_packet(raw, node_id, idx)
            if pkt.get("buffered", False):
                stats["excluded_buffered"] += 1
                continue
            pkt["recv_ts"] = t_val
            history.append(pkt)
            mapped_label = map_label_to_level(label, include_soil_air=include_soil_air)
            if mapped_label not in CLASSES:
                stats["excluded_non_gt_labels"] += 1
                continue
            rolling = compute_rolling_features(history, baseline, windows=windows_s, now=t_val)
            rows_x.append(vectorize_rolling_features(rolling, feature_names))
            labels_y.append(mapped_label)
            groups.append(s_path.stem)
            stats["kept_rows"] += 1

    if not rows_x:
        raise ValueError("No eligible ground-truth labeled rows found across provided session CSVs")
    return np.asarray(rows_x, dtype=float), labels_y, groups, feature_names, stats


def _validate_session_splits(
    X: np.ndarray,
    y: list[str],
    groups: list[str],
    *,
    min_sessions: int = 2,
    required_classes: tuple[str, ...] = ("Safe", "Critical"),
) -> dict[str, Any]:
    """Run session-grouped validation without row leakage and report class/data checks."""
    unique_groups = sorted(set(groups))
    counts = dict(Counter(y))
    missing_req = [c for c in required_classes if counts.get(c, 0) == 0]
    missing_all = [c for c in CLASSES if counts.get(c, 0) == 0]

    if len(unique_groups) < min_sessions:
        raise ValueError(
            f"Insufficient independent sessions for grouped validation: got {len(unique_groups)}, need >= {min_sessions}"
        )
    if missing_req:
        raise ValueError(f"Missing required training classes: {missing_req}; observed={counts}")

    max_cls = max(counts.values())
    min_cls = min(counts.values())
    imbalance_ratio = round(max_cls / min_cls, 2) if min_cls > 0 else None

    held_out_sessions: list[str] = []
    train_val_indices = np.arange(len(y))
    held_out_acc: float | None = None

    if len(unique_groups) >= 3:
        gss = GroupShuffleSplit(n_splits=1, test_size=max(1, len(unique_groups) // 5), random_state=42)
        tv_idx, ho_idx = next(gss.split(X, y, groups=groups))
        train_val_indices = tv_idx
        held_out_sessions = sorted({groups[i] for i in ho_idx})
        rf_ho = Pipeline([
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("rf", RandomForestClassifier(n_estimators=100, random_state=42, class_weight="balanced")),
        ])
        rf_ho.fit(X[tv_idx], [y[i] for i in tv_idx])
        held_out_acc = float(accuracy_score([y[i] for i in ho_idx], rf_ho.predict(X[ho_idx])))

    tv_groups = [groups[i] for i in train_val_indices]
    tv_unique = sorted(set(tv_groups))
    splitter = GroupKFold(n_splits=min(3, len(tv_unique))) if len(tv_unique) >= 3 else LeaveOneGroupOut()

    fold_reports: list[dict[str, Any]] = []
    for f_idx, (tr_rel, va_rel) in enumerate(
        splitter.split(X[train_val_indices], [y[i] for i in train_val_indices], groups=tv_groups)
    ):
        tr_idx = train_val_indices[tr_rel]
        va_idx = train_val_indices[va_rel]
        tr_y = [y[i] for i in tr_idx]
        va_y = [y[i] for i in va_idx]
        tr_sess = sorted({groups[i] for i in tr_idx})
        va_sess = sorted({groups[i] for i in va_idx})
        assert set(tr_sess).isdisjoint(set(va_sess)), "Session leakage detected"

        rf_fold = Pipeline([
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("rf", RandomForestClassifier(n_estimators=100, random_state=42, class_weight="balanced")),
        ])
        rf_fold.fit(X[tr_idx], tr_y)
        va_preds = rf_fold.predict(X[va_idx])
        fold_reports.append({
            "fold": f_idx,
            "train_sessions": tr_sess,
            "val_sessions": va_sess,
            "train_class_dist": dict(Counter(tr_y)),
            "val_class_dist": dict(Counter(va_y)),
            "accuracy": float(accuracy_score(va_y, va_preds)),
        })

    return {
        "training_sessions": sorted({groups[i] for i in train_val_indices}),
        "validation_sessions": sorted({s for fr in fold_reports for s in fr["val_sessions"]}),
        "held_out_sessions": held_out_sessions,
        "class_distribution": counts,
        "missing_classes": missing_all,
        "imbalance_ratio": imbalance_ratio,
        "folds": fold_reports,
        "held_out_accuracy": held_out_acc,
    }


def train_models(
    session_paths: list[Path],
    out_dir: Path,
    baseline: dict[str, Any] | None = None,
    *,
    train_rf: bool = True,
    is_simulator: bool = False,
    min_sessions: int = 2,
    required_classes: tuple[str, ...] = ("Safe", "Critical"),
    require_baseline: bool = True,
    include_soil_air: bool = False,
) -> dict[str, Any]:
    """Train IsolationForest (healthy only) and optional RandomForest (session-grouped validation)."""
    cfg = load_config()
    X, y, groups, feature_names, filter_stats = extract_session_dataset(
        session_paths,
        baseline,
        cfg.feature_windows_s,
        cfg.node_id,
        use_laser_features=cfg.ml.use_laser_features,
        require_baseline=require_baseline,
        include_soil_air=include_soil_air,
    )

    healthy_mask = np.asarray([lbl == "Safe" for lbl in y], dtype=bool)
    if not np.any(healthy_mask):
        raise ValueError("At least one healthy ('Safe') sample is required to train IsolationForest")

    anomaly_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("scaler", StandardScaler()),
        ("iforest", IsolationForest(contamination=0.02, random_state=42)),
    ])
    anomaly_pipe.fit(X[healthy_mask])

    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(anomaly_pipe, out_dir / "anomaly_model.joblib")

    val_summary: dict[str, Any] = {
        "training_sessions": sorted(set(groups)),
        "validation_sessions": [],
        "held_out_sessions": [],
        "class_distribution": dict(Counter(y)),
        "missing_classes": [c for c in CLASSES if c not in set(y)],
        "imbalance_ratio": None,
        "folds": [],
        "held_out_accuracy": None,
    }
    if train_rf:
        val_summary = _validate_session_splits(
            X, y, groups, min_sessions=min_sessions, required_classes=required_classes
        )
        rf_pipe = Pipeline([
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("rf", RandomForestClassifier(n_estimators=100, random_state=42, class_weight="balanced")),
        ])
        rf_pipe.fit(X, y)
        joblib.dump(rf_pipe, out_dir / "level_model.joblib")

    manifest_idx = load_manifest_index()
    real_sessions = [
        {
            "file": p.name,
            "session_id": manifest_idx[p.name].get("session_id"),
            "labels": manifest_idx[p.name].get("labels"),
            "rows": int(manifest_idx[p.name]["rows"]) if manifest_idx[p.name].get("rows") else None,
            "sha256": manifest_idx[p.name].get("sha256"),
            "data_source": manifest_idx[p.name].get("data_source", "real"),
        }
        for p in session_paths
        if p.name in manifest_idx and not p.name.startswith("SYNTHETIC_")
    ]
    synthetic_sessions = [p.name for p in session_paths if p.name not in manifest_idx or p.name.startswith("SYNTHETIC_")]
    if real_sessions and synthetic_sessions:
        data_source = "mixed_real_and_synthetic_dev"
    elif is_simulator or (synthetic_sessions and not real_sessions):
        data_source = "synthetic_pipeline_only"
    elif real_sessions:
        data_source = "real"
    else:
        data_source = "synthetic_pipeline_only"

    baseline_calibrated = bool((baseline or {}).get("calibrated_h1", True))
    production_ready = bool(
        data_source == "real"
        and train_rf
        and not val_summary["missing_classes"]
        and baseline_calibrated
        and len(real_sessions) >= 12
    )

    metadata = {
        "model_version": 1,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "feature_names": feature_names,
        "windows_s": list(cfg.feature_windows_s),
        "use_laser_features": cfg.ml.use_laser_features,
        "baseline_fingerprint": compute_baseline_fingerprint(baseline),
        "baseline_source": (baseline or {}).get("source", "unknown"),
        "baseline_calibrated_h1": baseline_calibrated,
        "data_source": data_source,
        "production_ready": production_ready,
        "validation_status": "validated" if production_ready else "unvalidated_dev_pipeline_only",
        "source_manifest_commit": _manifest_git_commit(),
        "git_commit": current_git_commit(),
        "real_sessions": real_sessions,
        "synthetic_sessions": synthetic_sessions,
        "training_sessions": val_summary["training_sessions"],
        "validation_sessions": val_summary["validation_sessions"],
        "held_out_sessions": val_summary["held_out_sessions"],
        "class_distribution": val_summary["class_distribution"],
        "missing_classes": val_summary["missing_classes"],
        "imbalance_ratio": val_summary["imbalance_ratio"],
        "filter_stats": filter_stats,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "sklearn_version": sklearn.__version__,
        "dependency_versions": {
            "scikit-learn": sklearn.__version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "joblib": joblib.__version__,
        },
        "model_type": "IsolationForest + RandomForestClassifier" if train_rf else "IsolationForest only",
        "training_config": {
            "contamination": 0.02,
            "rf_n_estimators": 100 if train_rf else 0,
            "imputer": "median",
            "min_sessions": min_sessions,
            "include_soil_air": include_soil_air,
        },
        "classes": list(CLASSES),
        "future_work": "LSTM sequence model skipped for v1",
        "is_simulator_pipeline_only": is_simulator or (data_source != "real"),
        "validation_metrics": None if (is_simulator or not production_ready) and not val_summary["folds"] else {
            "folds": val_summary["folds"],
            "held_out_accuracy": val_summary["held_out_accuracy"],
        },
    }
    (out_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def main() -> None:
    ap = argparse.ArgumentParser(description="Train BuildPulse advisory ML models from labeled session CSVs")
    ap.add_argument("sessions", nargs="+", type=Path, help="Labeled session CSV paths")
    ap.add_argument("--baseline-json", type=Path, required=True, help="Baseline JSON file (required for consistency)")
    ap.add_argument("--out-dir", type=Path, default=None, help="Output directory (default: ml/models)")
    ap.add_argument("--no-rf", action="store_true", help="Train anomaly model only (skip RandomForest)")
    ap.add_argument("--min-sessions", type=int, default=2, help="Minimum independent sessions required (default 2)")
    ap.add_argument("--include-soil-air", action="store_true", help="Include soil_air as Safe (excluded by default)")
    ap.add_argument("--simulator", action="store_true", help="Mark run as simulator pipeline test only")
    args = ap.parse_args()

    cfg = load_config()
    out_dir = args.out_dir or cfg.ml_models_dir
    base = json.loads(args.baseline_json.read_text(encoding="utf-8"))
    meta = train_models(
        args.sessions,
        out_dir,
        baseline=base,
        train_rf=not args.no_rf,
        is_simulator=args.simulator,
        min_sessions=args.min_sessions,
        include_soil_air=args.include_soil_air,
    )
    if meta["is_simulator_pipeline_only"]:
        print("pipeline test only, not an accuracy result")
    print(
        f"Saved {meta['model_type']} + metadata.json to {out_dir} "
        f"(data_source={meta['data_source']}, production_ready={meta['production_ready']}, "
        f"sklearn={meta['sklearn_version']}, classes={meta['class_distribution']})"
    )


if __name__ == "__main__":
    main()

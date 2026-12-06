"""Train advisory ML models (IsolationForest + RandomForest) using B5 rolling features.

Choice notes:
- Anomaly model: IsolationForest trained ONLY on healthy ('Safe') rows/sessions.
  Captures multivariate non-linear boundaries on standardized B5 rolling features
  without requiring failure labels, complementing rule-based univariate z-scores.
- Classifier: RandomForestClassifier evaluated with session-level GroupShuffleSplit
  (never random row splits, because neighbouring rows are nearly identical).
- Future work: LSTM sequence model skipped for v1 (per cut-list).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.app.config import load_config
from backend.app.features import compute_rolling_features
from backend.app.ml_advisor import build_feature_names, vectorize_rolling_features
from backend.app.replay import load_csv_rows, row_to_packet
from ml.common import CLASSES


def extract_session_dataset(
    session_paths: list[Path],
    baseline: dict[str, Any] | None,
    windows_s: tuple[int, ...],
    node_id: str,
) -> tuple[np.ndarray, list[str], list[str], list[str]]:
    """Convert labeled session CSVs into (X, y, session_groups, feature_names) via B5 features."""
    feature_names = build_feature_names(windows_s)
    rows_x: list[list[float]] = []
    labels_y: list[str] = []
    groups: list[str] = []

    for s_path in session_paths:
        raw_rows = load_csv_rows(s_path)
        history: list[dict[str, Any]] = []
        for idx, raw in enumerate(raw_rows):
            pkt, t_val, label = row_to_packet(raw, node_id, idx)
            pkt["recv_ts"] = t_val
            history.append(pkt)
            if label not in CLASSES:
                continue
            rolling = compute_rolling_features(history, baseline, windows=windows_s, now=t_val)
            rows_x.append(vectorize_rolling_features(rolling, feature_names))
            labels_y.append(label)
            groups.append(s_path.stem)

    if not rows_x:
        raise ValueError("No labeled rows found across provided session CSVs")
    return np.asarray(rows_x, dtype=float), labels_y, groups, feature_names


def train_models(
    session_paths: list[Path],
    out_dir: Path,
    baseline: dict[str, Any] | None = None,
    *,
    train_rf: bool = True,
    is_simulator: bool = False,
) -> dict[str, Any]:
    """Train IsolationForest (healthy only) and optional RandomForest (group-aware split)."""
    cfg = load_config()
    X, y, groups, feature_names = extract_session_dataset(
        session_paths, baseline, cfg.feature_windows_s, cfg.node_id
    )

    healthy_mask = np.asarray([lbl == "Safe" for lbl in y], dtype=bool)
    if not np.any(healthy_mask):
        raise ValueError("At least one healthy ('Safe') sample is required to train IsolationForest")

    anomaly_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="constant", fill_value=0.0, keep_empty_features=True)),
        ("scaler", StandardScaler()),
        ("iforest", IsolationForest(contamination=0.02, random_state=42)),
    ])
    anomaly_pipe.fit(X[healthy_mask])

    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(anomaly_pipe, out_dir / "anomaly_model.joblib")

    group_eval_acc: float | None = None
    unique_groups = sorted(set(groups))
    if train_rf:
        rf_pipe = Pipeline([
            ("imputer", SimpleImputer(strategy="constant", fill_value=0.0, keep_empty_features=True)),
            ("rf", RandomForestClassifier(n_estimators=100, random_state=42, class_weight="balanced")),
        ])
        if len(unique_groups) >= 2:
            splitter = GroupShuffleSplit(n_splits=1, test_size=max(1, len(unique_groups) // 4), random_state=42)
            tr_idx, te_idx = next(splitter.split(X, y, groups=groups))
            rf_pipe.fit(X[tr_idx], [y[i] for i in tr_idx])
            preds = rf_pipe.predict(X[te_idx])
            group_eval_acc = float(accuracy_score([y[i] for i in te_idx], preds))
        rf_pipe.fit(X, y)
        joblib.dump(rf_pipe, out_dir / "level_model.joblib")

    metadata = {
        "feature_names": feature_names,
        "training_sessions": [p.name for p in session_paths],
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "sklearn_version": sklearn.__version__,
        "classes": list(CLASSES),
        "anomaly_choice": "IsolationForest on standardized B5 rolling features (healthy sessions only)",
        "future_work": "LSTM sequence model skipped for v1",
        "is_simulator_pipeline_only": is_simulator,
        "group_split_accuracy": None if is_simulator else group_eval_acc,
    }
    (out_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def main() -> None:
    ap = argparse.ArgumentParser(description="Train BuildPulse advisory ML models from labeled session CSVs")
    ap.add_argument("sessions", nargs="+", type=Path, help="Labeled session CSV paths")
    ap.add_argument("--baseline-json", type=Path, default=None, help="Optional baseline JSON file")
    ap.add_argument("--out-dir", type=Path, default=None, help="Output directory (default: ml/models)")
    ap.add_argument("--no-rf", action="store_true", help="Train anomaly model only (skip RandomForest)")
    ap.add_argument("--simulator", action="store_true", help="Mark run as simulator pipeline test only")
    args = ap.parse_args()

    cfg = load_config()
    out_dir = args.out_dir or cfg.ml_models_dir
    base = json.loads(args.baseline_json.read_text(encoding="utf-8")) if args.baseline_json else None
    meta = train_models(args.sessions, out_dir, baseline=base, train_rf=not args.no_rf, is_simulator=args.simulator)
    if args.simulator:
        print("pipeline test only, not an accuracy result")
    print(f"Saved ML models + metadata.json to {out_dir} (sklearn={meta['sklearn_version']})")


if __name__ == "__main__":
    main()

"""Advisory-only ML loader reusing B5 rolling features; falls back cleanly to rules alone."""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import joblib
import sklearn

from .features import FIELD_SENSOR_MAP

logger = logging.getLogger("buildpulse.ml")

ML_STATS: tuple[str, ...] = ("median", "std", "slope_per_min", "robust_dev", "rate_of_change")


def build_feature_names(windows_s: Sequence[int]) -> list[str]:
    """Deterministic feature column ordering derived from B5 rolling windows and fields."""
    names: list[str] = []
    for w in windows_s:
        for field in FIELD_SENSOR_MAP:
            for stat in ML_STATS:
                names.append(f"w{int(w)}_{field}_{stat}")
    return names


def vectorize_rolling_features(
    rolling: Mapping[int, Mapping[str, Mapping[str, Any]]],
    feature_names: Sequence[str],
) -> list[float]:
    """Flatten B5 compute_rolling_features output into an ordered numeric vector."""
    flat: dict[str, float] = {}
    for w, fields_map in rolling.items():
        for field, stats in fields_map.items():
            for stat in ML_STATS:
                val = stats.get(stat)
                flat[f"w{int(w)}_{field}_{stat}"] = float(val) if val is not None else float("nan")
    return [flat.get(name, float("nan")) for name in feature_names]


class MlAdvisor:
    """Advisory ML wrapper (IsolationForest anomaly + optional RandomForest level)."""

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self.available = False
        self.feature_names: list[str] = []
        self._anomaly_model: Any = None
        self._level_model: Any = None
        self._load()

    def _load(self) -> None:
        meta_path = self.models_dir / "metadata.json"
        anom_path = self.models_dir / "anomaly_model.joblib"
        if not meta_path.exists() or not anom_path.exists():
            logger.info("ML models not found in %s; running rules-only", self.models_dir)
            return
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Invalid ML metadata.json (%s); falling back to rules-only", exc)
            return

        if meta.get("sklearn_version") != sklearn.__version__:
            logger.warning(
                "ML sklearn version mismatch (model=%s, runtime=%s); falling back to rules-only",
                meta.get("sklearn_version"), sklearn.__version__,
            )
            return

        try:
            self._anomaly_model = joblib.load(anom_path)
            level_path = self.models_dir / "level_model.joblib"
            if level_path.exists():
                self._level_model = joblib.load(level_path)
            self.feature_names = list(meta["feature_names"])
            self.available = True
            logger.info("Loaded advisory ML model(s) from %s", self.models_dir)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to load ML models (%s); falling back to rules-only", exc)
            self.available = False

    def advise(
        self,
        rolling_features: Mapping[int, Mapping[str, Mapping[str, Any]]],
        rule_level: str,
    ) -> dict[str, Any] | None:
        """Return advisory {anomaly_score, level, agrees, review} or None if unavailable."""
        if not self.available or self._anomaly_model is None:
            return None
        if rule_level in ("FAULT", "NO DATA"):
            return None

        vec = [vectorize_rolling_features(rolling_features, self.feature_names)]
        # IsolationForest decision_function: positive=inlier, negative=outlier -> sigmoid to [0, 1]
        raw_df = float(self._anomaly_model.decision_function(vec)[0])
        anomaly_score = round(1.0 / (1.0 + math.exp(5.0 * raw_df)), 4)

        if self._level_model is not None:
            ml_level = str(self._level_model.predict(vec)[0])
        else:
            ml_level = "Critical" if anomaly_score >= 0.75 else ("Moderate" if anomaly_score >= 0.5 else "Safe")

        agrees = ml_level == rule_level
        review = not agrees
        if review:
            logger.warning(
                "ML disagreement (advisory only): rules=%s ml=%s anomaly_score=%.4f",
                rule_level, ml_level, anomaly_score,
            )
        return {
            "anomaly_score": anomaly_score,
            "level": ml_level,
            "agrees": agrees,
            "review": review,
        }

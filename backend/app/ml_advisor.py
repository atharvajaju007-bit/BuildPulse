"""Advisory-only ML loader reusing B5 rolling features; falls back cleanly to rules alone."""

from __future__ import annotations

import hashlib
import json
import logging
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    import joblib
    import sklearn
    _HAS_ML_DEPS = True
except ImportError:  # pragma: no cover - optional ML deps fallback
    joblib = None  # type: ignore[assignment]
    sklearn = None  # type: ignore[assignment]
    _HAS_ML_DEPS = False

from .features import FIELD_SENSOR_MAP

logger = logging.getLogger("buildpulse.ml")

FEATURE_SCHEMA_VERSION = 2
VALID_SEVERITY_CLASSES = frozenset({"Safe", "Moderate", "High", "Critical"})
ML_STATS: tuple[str, ...] = ("median", "std", "slope_per_min", "robust_dev", "rate_of_change")
VISION_ML_FIELDS: tuple[str, ...] = ("vision_dx_mm", "vision_dy_mm", "vision_tilt_est_deg")


def compute_baseline_fingerprint(baseline: Mapping[str, Any] | None) -> str | None:
    """Compute a deterministic SHA-256 fingerprint of baseline sensor medians and MADs."""
    if not baseline or not isinstance(baseline.get("sensors"), Mapping):
        return None
    canonical = json.dumps(baseline["sensors"], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def build_feature_names(windows_s: Sequence[int], *, use_laser_features: bool = False) -> list[str]:
    """Deterministic feature column ordering derived from B5 rolling windows and fields."""
    fields = list(FIELD_SENSOR_MAP.keys())
    if use_laser_features:
        fields.extend(VISION_ML_FIELDS)
    names: list[str] = []
    for w in windows_s:
        for field in fields:
            names.append(f"w{int(w)}_{field}_avail")
            for stat in ML_STATS:
                names.append(f"w{int(w)}_{field}_{stat}")
    return names


def vectorize_rolling_features(
    rolling: Mapping[int, Mapping[str, Mapping[str, Any]]],
    feature_names: Sequence[str],
) -> list[float]:
    """Flatten B5 compute_rolling_features output into an ordered numeric vector.

    Missing or faulty sensors get `<field>_avail = 0.0` and `NaN` for stats so they are
    never confused with healthy zero-valued measurements.
    """
    flat: dict[str, float] = {}
    for w, fields_map in rolling.items():
        for field, stats in fields_map.items():
            count = int(stats.get("count") or 0)
            flat[f"w{int(w)}_{field}_avail"] = 1.0 if count > 0 else 0.0
            for stat in ML_STATS:
                val = stats.get(stat)
                if val is None:
                    flat[f"w{int(w)}_{field}_{stat}"] = float("nan")
                else:
                    fval = float(val)
                    flat[f"w{int(w)}_{field}_{stat}"] = fval if math.isfinite(fval) else float("nan")
    return [flat.get(name, float("nan")) for name in feature_names]


class MlAdvisor:
    """Fault-tolerant advisory ML wrapper (IsolationForest anomaly + optional RandomForest level)."""

    def __init__(
        self,
        models_dir: Path,
        *,
        enabled: bool = True,
        expected_windows_s: Sequence[int] = (30, 300, 1800),
        expected_schema_version: int = FEATURE_SCHEMA_VERSION,
        enforce_baseline_match: bool = True,
        use_laser_features: bool = False,
        baseline: Mapping[str, Any] | None = None,
    ) -> None:
        self.models_dir = models_dir
        self.enabled = enabled
        self.expected_windows_s = tuple(int(w) for w in expected_windows_s)
        self.expected_schema_version = int(expected_schema_version)
        self.enforce_baseline_match = bool(enforce_baseline_match)
        self.use_laser_features = bool(use_laser_features)
        self.expected_feature_names = build_feature_names(
            self.expected_windows_s, use_laser_features=self.use_laser_features
        )
        self.available = False
        self.status = "disabled"
        self.status_reason = "not initialized"
        self.feature_names: list[str] = []
        self.metadata: dict[str, Any] = {}
        self._anomaly_model: Any = None
        self._level_model: Any = None
        self._warned_keys: set[str] = set()
        self._load(baseline)

    def _warn_once(self, key: str, msg: str, *args: Any) -> None:
        if key not in self._warned_keys:
            self._warned_keys.add(key)
            logger.warning(msg, *args)

    def _disable(self, status: str, reason: str, warn: bool = True) -> None:
        self.available = False
        self.status = status
        self.status_reason = reason
        self._anomaly_model = None
        self._level_model = None
        if warn:
            self._warn_once(f"disable:{status}:{reason}", "ML disabled (%s): %s; using rules-only", status, reason)
        else:
            logger.info("ML %s: %s; using rules-only", status, reason)

    def _validate_metadata(self, meta: Any, baseline: Mapping[str, Any] | None) -> str | None:
        if not isinstance(meta, dict):
            return "metadata.json must be a JSON object"
        if meta.get("feature_schema_version") != self.expected_schema_version:
            return f"feature_schema_version mismatch (model={meta.get('feature_schema_version')}, expected={self.expected_schema_version})"
        if meta.get("sklearn_version") != sklearn.__version__:
            return f"sklearn_version mismatch (model={meta.get('sklearn_version')}, runtime={sklearn.__version__})"
        if list(meta.get("windows_s", [])) != list(self.expected_windows_s):
            return f"windows_s mismatch (model={meta.get('windows_s')}, expected={list(self.expected_windows_s)})"
        if list(meta.get("feature_names", [])) != self.expected_feature_names:
            return "feature_names ordering or schema mismatch against live B5 features"
        if self.enforce_baseline_match and baseline is not None:
            model_fp = meta.get("baseline_fingerprint")
            live_fp = compute_baseline_fingerprint(baseline)
            if not model_fp or model_fp != live_fp:
                return f"baseline fingerprint mismatch (model={model_fp}, live={live_fp})"
        return None

    def _load(self, baseline: Mapping[str, Any] | None) -> None:
        if not self.enabled:
            self._disable("disabled", "ml.enabled is false", warn=False)
            return
        if not _HAS_ML_DEPS:
            self._disable("disabled", "scikit-learn/joblib not installed")
            return

        meta_path = self.models_dir / "metadata.json"
        anom_path = self.models_dir / "anomaly_model.joblib"
        level_path = self.models_dir / "level_model.joblib"
        if not meta_path.exists():
            self._disable("disabled", f"missing metadata.json in {self.models_dir}", warn=False)
            return
        if not anom_path.exists() and not level_path.exists():
            self._disable("disabled", f"no model artifacts in {self.models_dir}", warn=False)
            return

        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            self._disable("degraded", f"corrupted metadata.json: {exc}")
            return

        err = self._validate_metadata(meta, baseline)
        if err is not None:
            self._disable("disabled", err)
            return

        anom_model = None
        if anom_path.exists():
            try:
                anom_model = joblib.load(anom_path)
            except Exception as exc:  # noqa: BLE001
                self._warn_once("load_anom", "Failed to load anomaly_model.joblib (%s)", exc)

        level_model = None
        if level_path.exists():
            try:
                level_model = joblib.load(level_path)
            except Exception as exc:  # noqa: BLE001
                self._warn_once("load_rf", "Failed to load level_model.joblib (%s)", exc)

        if anom_model is None and level_model is None:
            self._disable("degraded", "all ML model artifacts failed to load")
            return

        self.metadata = meta
        self.feature_names = list(meta["feature_names"])
        self._anomaly_model = anom_model
        self._level_model = level_model
        self.available = True
        self.status = "enabled" if (anom_model is not None and level_model is not None) else (
            "anomaly_only" if anom_model is not None else "classifier_only"
        )
        self.status_reason = "ok"
        logger.info("ML advisor ready (%s) from %s", self.status, self.models_dir)

    def check_baseline_compatibility(self, baseline: Mapping[str, Any] | None) -> bool:
        """Verify live baseline still matches loaded model fingerprint when enforced."""
        if not self.available or not self.enforce_baseline_match or baseline is None:
            return self.available
        model_fp = self.metadata.get("baseline_fingerprint")
        live_fp = compute_baseline_fingerprint(baseline)
        if not model_fp or model_fp != live_fp:
            self._disable("disabled", f"live baseline mismatch (model={model_fp}, live={live_fp})")
            return False
        return True

    def status_report(self) -> dict[str, Any]:
        """Return diagnostic status summary."""
        return {
            "available": self.available,
            "status": self.status,
            "reason": self.status_reason,
            "has_anomaly_model": self._anomaly_model is not None,
            "has_level_model": self._level_model is not None,
            "data_source": self.metadata.get("data_source", "unknown"),
            "production_ready": bool(self.metadata.get("production_ready", False)),
        }

    def advise(
        self,
        rolling_features: Mapping[int, Mapping[str, Mapping[str, Any]]],
        rule_level: str,
        *,
        baseline: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Return advisory ML dict or None on unavailable/FAULT/NO DATA/failure.

        Never manufactures 4-class severity in anomaly-only mode and never alters rule_level.
        """
        if not self.available:
            return None
        if rule_level in ("FAULT", "NO DATA"):
            return None
        if not self.check_baseline_compatibility(baseline):
            return None

        try:
            vec_1d = vectorize_rolling_features(rolling_features, self.feature_names)
        except Exception as exc:  # noqa: BLE001
            self._warn_once("vec_err", "ML feature vectorization failed: %s", exc)
            return None

        if len(vec_1d) != len(self.feature_names) or not self.feature_names:
            self._warn_once("dim_err", "ML feature dimension mismatch (%d != %d)", len(vec_1d), len(self.feature_names))
            self._disable("degraded", "feature dimension mismatch")
            return None

        vec = [vec_1d]
        anomaly_score: float | None = None
        is_anomaly: bool | None = None
        if self._anomaly_model is not None:
            try:
                raw_df = float(self._anomaly_model.decision_function(vec)[0])
                if not math.isfinite(raw_df):
                    raise ValueError(f"non-finite decision_function={raw_df}")
                clamped = max(-20.0, min(20.0, raw_df))
                anomaly_score = round(1.0 / (1.0 + math.exp(5.0 * clamped)), 4)
                if hasattr(self._anomaly_model, "predict"):
                    is_anomaly = int(self._anomaly_model.predict(vec)[0]) == -1
                else:
                    is_anomaly = raw_df < 0.0
            except Exception as exc:  # noqa: BLE001
                self._warn_once("anom_err", "IsolationForest inference failed (%s); disabling anomaly model", exc)
                self._anomaly_model = None

        ml_level: str | None = None
        if self._level_model is not None:
            try:
                pred = str(self._level_model.predict(vec)[0])
                if pred not in VALID_SEVERITY_CLASSES:
                    raise ValueError(f"unexpected predicted class '{pred}'")
                ml_level = pred
            except Exception as exc:  # noqa: BLE001
                self._warn_once("rf_err", "RandomForest inference failed (%s); disabling classifier", exc)
                self._level_model = None

        if anomaly_score is None and ml_level is None:
            self._disable("degraded", "both anomaly and classifier inference failed")
            return None

        agrees: bool | None = (ml_level == rule_level) if ml_level is not None else None
        review = bool((agrees is False) or (is_anomaly is True))
        if agrees is False:
            self._warn_once(
                f"disagree:{rule_level}:{ml_level}",
                "ML disagreement (advisory only): rules=%s ml=%s anomaly_score=%s",
                rule_level, ml_level, anomaly_score,
            )

        return {
            "anomaly_score": anomaly_score,
            "is_anomaly": is_anomaly,
            "level": ml_level,
            "severity_available": ml_level is not None,
            "anomaly_only": ml_level is None and anomaly_score is not None,
            "agrees": agrees,
            "review": review,
        }

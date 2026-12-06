"""Shared helpers for ML training, evaluation, repeatability, and soak scripts."""

from __future__ import annotations

import csv
import json
import math
import shutil
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CLASSES = ("Safe", "Moderate", "High", "Critical")
ALERT_CLASSES = ("Moderate", "High", "Critical")

# Maps physical bench state labels (docs/state_level_map.md) + direct severity classes
# to 4-class supervised labels. Meta/transient labels map to None (excluded from ML training).
PHYSICAL_STATE_LEVEL_MAP: dict[str, str | None] = {
    "Safe": "Safe",
    "Moderate": "Moderate",
    "High": "High",
    "Critical": "Critical",
    "healthy": "Safe",
    "rain_dry": "Safe",
    "soil_dry": "Safe",
    "water_0": "Safe",
    "gas_clean": "Safe",
    "wifi_off": "Safe",
    "load_switch": "Safe",
    "rain_wet": "Moderate",
    "soil_moist": "Moderate",
    "water_low": "Moderate",
    "tilt_0p5": "Moderate",
    "tilt_1": "Moderate",
    "tap_test": "Moderate",
    "water_high": "High",
    "gas_test": "High",
    "tilt_2": "High",
    "tilt_5": "Critical",
    "shake": "Critical",
    # Non-ground-truth / transient / bench-reference labels (excluded by default)
    "unlabeled": None,
    "transition": None,
    "soil_air": None,
}

# Baseline sensor keys used across B4/B5/B6 -> (CSV field, ok_* flag)
_CSV_BASELINE_MAP: dict[str, tuple[str, str]] = {
    "rain": ("rain_raw", "ok_rain"),
    "soil": ("soil_raw", "ok_soil"),
    "water": ("water_raw", "ok_water"),
    "mq2": ("mq2_raw", "ok_mq2"),
    "temp_c": ("temp_c", "ok_dht"),
    "humidity": ("humidity", "ok_dht"),
    "tilt_x_deg": ("tilt_x_deg", "ok_mpu"),
    "tilt_y_deg": ("tilt_y_deg", "ok_mpu"),
    "vib_g": ("vib_g", "ok_mpu"),
    "piezo_peak": ("piezo_peak", "ok_piezo"),
    "piezo_bursts": ("piezo_bursts", "ok_piezo"),
}


def map_label_to_level(raw_label: str | None, *, include_soil_air: bool = False) -> str | None:
    """Map physical state or severity label to Safe/Moderate/High/Critical, or None if excluded."""
    if not raw_label:
        return None
    cleaned = str(raw_label).strip()
    if not cleaned:
        return None
    low = cleaned.lower()
    if low.endswith("_recovery"):
        return None
    if low == "soil_air":
        return "Safe" if include_soil_air else None
    if cleaned in PHYSICAL_STATE_LEVEL_MAP:
        return PHYSICAL_STATE_LEVEL_MAP[cleaned]
    if low in PHYSICAL_STATE_LEVEL_MAP:
        return PHYSICAL_STATE_LEVEL_MAP[low]
    return None


def load_manifest_index(manifest_path: Path | None = None) -> dict[str, dict[str, str]]:
    """Load data/sessions/MANIFEST.csv keyed by CSV filename, if present."""
    path = manifest_path or (REPO_ROOT / "data" / "sessions" / "MANIFEST.csv")
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        return {str(row["file"]).strip(): dict(row) for row in csv.DictReader(handle) if row.get("file")}


def compute_baseline_from_csv(
    csv_path: Path,
    *,
    node_id: str = "pillar1",
    only_label: str = "healthy",
    include_mpu_fallback: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Compute per-sensor median and MAD from real healthy CSV rows, respecting ok_* flags."""
    collected: dict[str, list[float]] = {key: [] for key in _CSV_BASELINE_MAP}
    total_used = 0
    last_ts = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if str(row.get("buffered") or "").strip().lower() in ("1", "true", "yes"):
                continue
            if str(row.get("label") or "").strip() != only_label:
                continue
            total_used += 1
            raw_ts = row.get("ts") or "0"
            try:
                ts_int = int(float(raw_ts))
            except ValueError:
                ts_int = 0
            if ts_int == 0 and row.get("recv_ts"):
                ts_int = int(float(row["recv_ts"]))
            last_ts = max(last_ts, ts_int)

            for base_key, (col_name, ok_col) in _CSV_BASELINE_MAP.items():
                if str(row.get(ok_col) or "").strip().lower() not in ("1", "true", "yes"):
                    continue
                raw_val = row.get(col_name)
                if raw_val in (None, "", "null", "none", "None"):
                    continue
                fval = float(raw_val)
                if math.isfinite(fval):
                    collected[base_key].append(fval)

    if total_used == 0:
        raise ValueError(f"No live '{only_label}' rows found in {csv_path}")

    sensors: dict[str, dict[str, float]] = {}
    for key, vals in collected.items():
        if vals:
            med = float(statistics.median(vals))
            mad = float(statistics.median([abs(v - med) for v in vals]))
            sensors[key] = {"median": round(med, 6), "mad": round(mad, 6)}

    if include_mpu_fallback:
        for k, v in include_mpu_fallback.items():
            sensors.setdefault(k, dict(v))

    return {
        "schema_version": 1,
        "node_id": node_id,
        "ts": last_ts,
        "stable": True,
        "n_samples": total_used,
        "fw": "0.1.0",
        "source": f"offline_dev_from_{csv_path.name}",
        "calibrated_h1": False,
        "sensors": sensors,
    }


def current_git_commit(target_path: Path | None = None) -> str:
    """Return short git commit SHA (for repo HEAD or last commit touching target_path)."""
    git_bin = shutil.which("git") or (
        r"C:\Program Files\Git\cmd\git.exe" if Path(r"C:\Program Files\Git\cmd\git.exe").exists() else None
    )
    if git_bin is None:
        return "unknown"
    try:
        cmd = (
            [git_bin, "log", "-n", "1", "--format=%h", "--", str(target_path)]
            if target_path is not None
            else [git_bin, "rev-parse", "--short", "HEAD"]
        )
        out = subprocess.check_output(cmd, cwd=str(REPO_ROOT), stderr=subprocess.DEVNULL, text=True).strip()
        return out or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def write_accuracy_snippet(
    out_path: Path | None,
    scenario: str,
    runs: int,
    summary_line: str,
    details: str,
    *,
    is_simulator: bool = False,
) -> str:
    """Format and optionally write a markdown block ready to paste into docs/accuracy_log.md."""
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    commit = current_git_commit()
    tag = " *(pipeline test only, not an accuracy result)*" if is_simulator else ""
    block = (
        f"### {date_str} — {scenario}{tag}\n"
        f"- **Commit:** `{commit}` | **Runs:** {runs} | **Summary:** {summary_line}\n"
        f"{details}\n"
    )
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(block, encoding="utf-8")
    return block

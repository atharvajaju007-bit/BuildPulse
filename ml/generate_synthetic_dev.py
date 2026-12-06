"""Generate segregated SYNTHETIC dev gap-fill CSV sessions strictly under ml/synthetic_dev_sessions/.

NEVER places synthetic files inside data/sessions/ (which must remain 100% real hardware sessions).
These synthetic files only fill the remaining session counts and blocked MPU6050 classes until
real hardware sessions + H1 calibration arrive.
"""

from __future__ import annotations

import csv
import json
import random
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.common import compute_baseline_from_csv
from tools.logger import DEFAULT_OK_KEYS, FIELDS_AFTER_OK, FIELDS_BEFORE_OK, LOGGER_FIELDS, OPTIONAL_FIELDS

CSV_COLUMNS = (
    list(FIELDS_BEFORE_OK)
    + [f"ok_{k}" for k in DEFAULT_OK_KEYS]
    + list(FIELDS_AFTER_OK)
    + list(OPTIONAL_FIELDS)
    + list(LOGGER_FIELDS)
)

# How many synthetic dev sessions to generate for each physical state (supplementing existing 1 real session where present)
SYNTHETIC_PLAN: dict[str, int] = {
    "healthy": 2,
    "rain_dry": 2,
    "rain_wet": 2,
    "soil_dry": 2,
    "soil_moist": 2,
    "water_0": 3,
    "water_low": 2,
    "water_high": 2,
    "wifi_off": 3,
    "load_switch": 2,
    "gas_clean": 2,
    "gas_test": 2,
    "tilt_0p5": 2,
    "tilt_1": 2,
    "tilt_2": 2,
    "tilt_5": 2,
    "tap_test": 3,
    "shake": 3,
}


def _compute_real_mpu_rest_fallback(sessions_dir: Path) -> dict[str, dict[str, float]]:
    """Derive resting MPU6050 baseline from real *_recovery rows where ok_mpu=True."""
    tx, ty, vg = [], [], []
    for path in sorted(sessions_dir.glob("2026*.csv")):
        if "_aborted" in path.stem:
            continue
        with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            for row in csv.DictReader(handle):
                if (row.get("ok_mpu") or "").strip().lower() not in {"true", "1"}:
                    continue
                if not (row.get("label") or "").strip().endswith("_recovery"):
                    continue
                try:
                    tx.append(float(row["tilt_x_deg"]))
                    ty.append(float(row["tilt_y_deg"]))
                    vg.append(float(row["vib_g"]))
                except (KeyError, TypeError, ValueError):
                    continue
    if not tx:
        return {
            "tilt_x_deg": {"median": 0.0, "mad": 0.03},
            "tilt_y_deg": {"median": 0.0, "mad": 0.03},
            "vib_g": {"median": 0.01, "mad": 0.004},
        }
    mx, my, mv = statistics.median(tx), statistics.median(ty), statistics.median(vg)
    return {
        "tilt_x_deg": {"median": round(mx, 4), "mad": round(max(0.03, statistics.median([abs(v - mx) for v in tx])), 4)},
        "tilt_y_deg": {"median": round(my, 4), "mad": round(max(0.03, statistics.median([abs(v - my) for v in ty])), 4)},
        "vib_g": {"median": round(mv, 4), "mad": round(max(0.002, statistics.median([abs(v - mv) for v in vg])), 4)},
    }


def _synth_row(
    rng: random.Random,
    base_sensors: dict[str, dict[str, float]],
    seq: int,
    t_epoch: float,
    state_label: str,
    session_id: str,
) -> dict[str, Any]:
    rain = int(round(base_sensors["rain"]["median"] + rng.gauss(0, 6)))
    soil = int(round(base_sensors["soil"]["median"] + rng.gauss(0, 6)))
    water = int(round(base_sensors["water"]["median"] + rng.gauss(0, 3)))
    mq2 = int(round(base_sensors["mq2"]["median"] + rng.gauss(0, 8)))
    temp = round(base_sensors["temp_c"]["median"] + rng.gauss(0, 0.08), 2)
    hum = round(base_sensors["humidity"]["median"] + rng.gauss(0, 0.25), 2)
    piezo_p = int(round(max(0, base_sensors.get("piezo_peak", {}).get("median", 0) + abs(rng.gauss(0, 2)))))
    piezo_b = 0

    base_tx = base_sensors.get("tilt_x_deg", {}).get("median", 0.0)
    base_ty = base_sensors.get("tilt_y_deg", {}).get("median", 0.0)
    base_vib = base_sensors.get("vib_g", {}).get("median", 0.01)

    ok_mpu = state_label in ("tilt_0p5", "tilt_1", "tilt_2", "tilt_5", "tap_test", "shake")
    tx = round(base_tx + rng.gauss(0.0, 0.12), 2) if ok_mpu else ""
    ty = round(base_ty + rng.gauss(0.0, 0.12), 2) if ok_mpu else ""
    vib = round(max(0.0, base_vib + rng.gauss(0, 0.003)), 3) if ok_mpu else ""
    mode = "normal"
    local_alert = False

    if state_label == "rain_wet":
        rain = int(round(max(300, base_sensors["rain"]["median"] - 1700 + rng.gauss(0, 40))))
    elif state_label == "soil_moist":
        soil = int(round(max(400, base_sensors["soil"]["median"] - 1400 + rng.gauss(0, 40))))
    elif state_label == "water_0":
        water = int(round(max(0, abs(rng.gauss(0, 2)))))
    elif state_label == "water_low":
        water = int(round(min(4095, base_sensors["water"]["median"] + 450 + rng.gauss(0, 25))))
    elif state_label == "water_high":
        water = int(round(min(4095, base_sensors["water"]["median"] + 1350 + rng.gauss(0, 40))))
        local_alert = True
    elif state_label == "gas_test":
        mq2 = int(round(min(4095, base_sensors["mq2"]["median"] + 2300 + rng.gauss(0, 60))))
    elif state_label == "tilt_0p5":
        tx = round(base_tx + 0.55 + rng.gauss(0, 0.08), 2)
    elif state_label == "tilt_1":
        tx = round(base_tx + 1.10 + rng.gauss(0, 0.10), 2)
    elif state_label == "tilt_2":
        tx = round(base_tx + 2.20 + rng.gauss(0, 0.12), 2)
        ty = round(base_ty + 0.80 + rng.gauss(0, 0.10), 2)
    elif state_label == "tilt_5":
        tx = round(base_tx - 5.10 + rng.gauss(0, 0.18), 2)
        ty = round(base_ty - 2.60 + rng.gauss(0, 0.15), 2)
        local_alert = True
    elif state_label == "tap_test":
        piezo_p = int(round(1200 + abs(rng.gauss(0, 150))))
        piezo_b = 4
        vib = round(base_vib + 0.08 + abs(rng.gauss(0, 0.015)), 3)
    elif state_label == "shake":
        vib = round(base_vib + 0.55 + abs(rng.gauss(0, 0.08)), 3)
        tx = round(base_tx + 2.70 + rng.gauss(0, 0.25), 2)
        piezo_p = int(round(2400 + abs(rng.gauss(0, 200))))
        piezo_b = 12
        mode = "earthquake"
        local_alert = True

    rain = max(0, min(4095, rain))
    soil = max(0, min(4095, soil))
    water = max(0, min(4095, water))
    mq2 = max(0, min(4095, mq2))

    iso = datetime.fromtimestamp(t_epoch, tz=timezone.utc).isoformat(timespec="milliseconds")
    return {
        "schema_version": 1,
        "node_id": "pillar1",
        "seq": seq,
        "ts": 0,
        "uptime_ms": (seq + 1) * 2500,
        "rain_raw": rain,
        "soil_raw": soil,
        "water_raw": water,
        "mq2_raw": mq2,
        "temp_c": temp,
        "humidity": hum,
        "tilt_x_deg": tx,
        "tilt_y_deg": ty,
        "vib_g": vib,
        "piezo_peak": piezo_p,
        "piezo_bursts": piezo_b,
        "ok_rain": True,
        "ok_soil": True,
        "ok_water": True,
        "ok_mq2": True,
        "ok_dht": True,
        "ok_mpu": ok_mpu,
        "ok_piezo": True,
        "mode": mode,
        "local_alert": local_alert,
        "fw": "0.1.0",
        "buffered": "",
        "rssi_dbm": "",
        "free_heap": 319000,
        "boot_count": 99,
        "label": state_label,
        "session_id": session_id,
        "recv_ts": round(t_epoch, 3),
        "recv_iso": iso,
    }


def generate_all(out_dir: Path, real_healthy_csv: Path, seed: int = 42) -> tuple[list[Path], Path]:
    """Generate baseline_dev.json + segregated SYNTHETIC_*.csv files in out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old_syn in out_dir.glob("SYNTHETIC_*.csv"):
        old_syn.unlink()
    mpu_rest = _compute_real_mpu_rest_fallback(real_healthy_csv.parent)
    dev_base = compute_baseline_from_csv(
        real_healthy_csv,
        node_id="pillar1",
        only_label="healthy",
        include_mpu_fallback=mpu_rest,
    )
    models_dir = _REPO_ROOT / "ml" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    base_out = models_dir / "baseline_dev.json"
    base_out.write_text(json.dumps(dev_base, indent=2), encoding="utf-8")

    rng = random.Random(seed)
    paths: list[Path] = []
    base_epoch = 1_796_560_000.0
    offset_s = 0.0

    for state, n_sessions in SYNTHETIC_PLAN.items():
        n_rows = 30 if state == "healthy" else 20
        for copy_idx in range(1, n_sessions + 1):
            sess_id = f"SYNTHETIC_{state}_{copy_idx}"
            csv_path = out_dir / f"{sess_id}.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
                writer.writeheader()
                for seq in range(n_rows):
                    t_cur = base_epoch + offset_s + seq * 2.5
                    writer.writerow(_synth_row(rng, dev_base["sensors"], seq, t_cur, state, sess_id))
            paths.append(csv_path)
            offset_s += 100.0

    return paths, base_out


if __name__ == "__main__":
    real_healthy = _REPO_ROOT / "data" / "sessions" / "2026-12-06_170835_761869.csv"
    generated, base_file = generate_all(_REPO_ROOT / "ml" / "synthetic_dev_sessions", real_healthy)
    print(f"Generated {len(generated)} SYNTHETIC_* dev CSVs and {base_file.name} (never touching data/sessions/)")

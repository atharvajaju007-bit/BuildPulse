"""BuildPulse FF-180 MQTT Scenario Simulator.

Publishes realistic telemetry packets to buildpulse/pillar1/telemetry over MQTT
using curves and thresholds loaded from simulator/scenarios.yaml, and writes
a DRAFT ground_truth.csv (t, expected_level) for each run.
"""

import argparse
import csv
import json
import random
import time
from pathlib import Path

import paho.mqtt.client as mqtt
import yaml


OK_SENSORS = ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo")
SENSOR_FIELDS = {
    "rain": ("rain_raw",),
    "soil": ("soil_raw",),
    "water": ("water_raw",),
    "mq2": ("mq2_raw",),
    "dht": ("temp_c", "humidity"),
    "mpu": ("tilt_x_deg", "tilt_y_deg", "vib_g"),
    "piezo": ("piezo_peak", "piezo_bursts"),
}
DEFAULT_YAML_PATH = Path(__file__).with_name("scenarios.yaml")


def load_config(yaml_path: Path) -> dict:
    """Load scenario numbers and defaults from scenarios.yaml."""
    with yaml_path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def ramp(t: float, start_s: float, duration_s: float) -> float:
    """Return a smooth 0.0 to 1.0 progress fraction between start and end."""
    if t <= start_s or duration_s <= 0:
        return 0.0
    if t >= start_s + duration_s:
        return 1.0
    return (t - start_s) / duration_s


def clamp_adc(value: float, cfg: dict) -> int:
    """Keep ADC sensor counts as whole numbers between adc_min and adc_max."""
    adc_min = int(cfg["defaults"]["adc_min"])
    adc_max = int(cfg["defaults"]["adc_max"])
    return max(adc_min, min(adc_max, int(round(value))))


def build_base_values(rng: random.Random, cfg: dict) -> dict:
    """Create one baseline reading with small seeded random noise."""
    base = cfg["defaults"]["baseline"]
    noise = cfg["defaults"]["noise"]
    return {
        "rain_raw": clamp_adc(base["rain_raw"] + rng.gauss(0.0, noise["rain_raw"]), cfg),
        "soil_raw": clamp_adc(base["soil_raw"] + rng.gauss(0.0, noise["soil_raw"]), cfg),
        "water_raw": clamp_adc(base["water_raw"] + abs(rng.gauss(0.0, noise["water_raw"])), cfg),
        "mq2_raw": clamp_adc(base["mq2_raw"] + rng.gauss(0.0, noise["mq2_raw"]), cfg),
        "temp_c": round(base["temp_c"] + rng.gauss(0.0, noise["temp_c"]), 2),
        "humidity": round(base["humidity"] + rng.gauss(0.0, noise["humidity"]), 2),
        "tilt_x_deg": round(base["tilt_x_deg"] + rng.gauss(0.0, noise["tilt_x_deg"]), 2),
        "tilt_y_deg": round(base["tilt_y_deg"] + rng.gauss(0.0, noise["tilt_y_deg"]), 2),
        "vib_g": round(max(0.0, base["vib_g"] + rng.gauss(0.0, noise["vib_g"])), 3),
        "piezo_peak": base["piezo_peak"],
        "piezo_bursts": base["piezo_bursts"],
    }


def is_sensor_fitted(scenario_name: str, sensor: str, cfg: dict) -> bool:
    """Return True if a sensor is fitted for this scenario (defaults to false for mpu/piezo)."""
    if sensor not in ("mpu", "piezo"):
        return True
    key = f"{sensor}_fitted"
    sc = cfg["scenarios"][scenario_name]
    return bool(sc.get(key, cfg["defaults"].get(key, False)))


def apply_scenario(
    scenario_name: str,
    t: float,
    values: dict,
    cfg: dict,
    last_published_t: float = 0.0,
    last_real_level: str = "Safe",
) -> tuple[dict, dict, str, bool, str, bool]:
    """Modify sensor values for the chosen scenario at simulated time t (seconds).

    Returns: (values, ok_flags, mode, local_alert, expected_level, should_publish)
    """
    sc = cfg["scenarios"][scenario_name]
    wet_dir = float(cfg["defaults"]["wet_direction"])
    ok_flags = {sensor: True for sensor in OK_SENSORS}
    mode = sc.get("mode", "normal")
    local_alert = bool(sc.get("local_alert", False))
    expected_level = sc.get("expected_level", "Safe")
    should_publish = True

    if scenario_name == "healthy":
        pass

    elif scenario_name == "rain_to_tilt":
        rain_p = ramp(t, sc["rain_start_s"], sc["rain_ramp_s"])
        soil_p = ramp(t, sc["soil_start_s"], sc["soil_ramp_s"])
        water_p = ramp(t, sc["water_start_s"], sc["water_ramp_s"])
        tilt_p = ramp(t, sc["tilt_start_s"], sc["tilt_ramp_s"])

        values["rain_raw"] = clamp_adc(values["rain_raw"] + wet_dir * sc["rain_delta"] * rain_p, cfg)
        values["soil_raw"] = clamp_adc(values["soil_raw"] + wet_dir * sc["soil_delta"] * soil_p, cfg)
        if sc.get("water_rises", False):
            values["water_raw"] = clamp_adc(values["water_raw"] + sc["water_delta"] * water_p, cfg)
        else:
            # Keep water_raw strictly at baseline (0) when water_rises is false.
            values["water_raw"] = int(cfg["defaults"]["baseline"]["water_raw"])
        values["tilt_x_deg"] = round(values["tilt_x_deg"] + sc["tilt_x_target"] * tilt_p, 2)
        values["tilt_y_deg"] = round(values["tilt_y_deg"] + sc["tilt_y_target"] * tilt_p, 2)
        values["vib_g"] = round(values["vib_g"] + sc["vib_increase"] * tilt_p, 3)

        levels = sc["levels"]
        if t < sc["normal_end_s"]:
            expected_level = levels["normal"]
        elif t < sc["soil_start_s"]:
            expected_level = levels["rain"]
        elif t < sc["tilt_start_s"]:
            expected_level = levels["soil_wet"]
        else:
            expected_level = levels["tilt_alert"]
        local_alert = t >= sc["alert_start_s"]

    elif scenario_name == "earthquake":
        start = sc["event_start_s"]
        if t < start:
            mode = sc["pre_mode"]
            expected_level = sc["pre_level"]
            local_alert = False
        else:
            mode = sc["event_mode"]
            expected_level = sc["event_level"]
            local_alert = True
            values["tilt_x_deg"] = round(values["tilt_x_deg"] + sc["tilt_x_step_deg"], 2)
            values["tilt_y_deg"] = round(values["tilt_y_deg"] + sc["tilt_y_step_deg"], 2)
            if t < start + sc["burst_duration_s"]:
                values["vib_g"] = round(values["vib_g"] + sc["burst_vib_g"], 3)
            else:
                values["vib_g"] = round(values["vib_g"] + sc["post_vib_g"], 3)

    elif scenario_name == "gas_leak":
        leak_p = ramp(t, sc["leak_start_s"], sc["leak_ramp_s"])
        base_mq2 = cfg["defaults"]["baseline"]["mq2_raw"]
        delta = sc["mq2_target"] - base_mq2
        values["mq2_raw"] = clamp_adc(values["mq2_raw"] + delta * leak_p, cfg)

        th = sc["thresholds"]
        mq2 = values["mq2_raw"]
        if mq2 >= th["critical_mq2"]:
            expected_level = "Critical"
        elif mq2 >= th["high_mq2"]:
            expected_level = "High"
        elif mq2 >= th["moderate_mq2"]:
            expected_level = "Moderate"
        else:
            expected_level = "Safe"
        local_alert = mq2 >= th["alert_mq2"]

    elif scenario_name == "sensor_fault":
        if t < sc["fault_start_s"]:
            mode = sc["pre_mode"]
            expected_level = sc["pre_level"]
            local_alert = False
        else:
            mode = sc["fault_mode"]
            # Keep the remaining sensors' level (not FAULT unless <3 essential ok).
            expected_level = sc.get("remaining_level", "Safe")
            for fault_sensor in sc.get("fault_sensors", []):
                if fault_sensor in SENSOR_FIELDS:
                    ok_flags[fault_sensor] = False
                    for field in SENSOR_FIELDS[fault_sensor]:
                        values[field] = None
            local_alert = False

    elif scenario_name == "wifi_gap":
        gap_start = sc["gap_start_s"]
        gap_end = gap_start + sc["gap_duration_s"]
        stale_after = sc["stale_after_s"]
        should_publish = not (gap_start <= t < gap_end)
        if should_publish:
            expected_level = sc["expected_level"]
        elif (t - last_published_t) >= stale_after:
            # Mark data as stale once stale_after_s has passed without a packet.
            expected_level = "NO DATA"
        else:
            expected_level = last_real_level

    # Enforce unfitted sensor rules: null values and ok=false when not fitted.
    mpu_fitted = is_sensor_fitted(scenario_name, "mpu", cfg)
    piezo_fitted = is_sensor_fitted(scenario_name, "piezo", cfg)
    fitted_map = {
        "rain": True,
        "soil": True,
        "water": True,
        "mq2": True,
        "dht": True,
        "mpu": mpu_fitted,
        "piezo": piezo_fitted,
    }
    for sensor_name, is_fitted in fitted_map.items():
        if not is_fitted:
            for field in SENSOR_FIELDS[sensor_name]:
                values[field] = None
            ok_flags[sensor_name] = False

    # Whenever any value of a sensor is null, its ok flag must be false.
    for sensor_name, fields in SENSOR_FIELDS.items():
        if any(values[field] is None for field in fields):
            ok_flags[sensor_name] = False

    # New ground_truth expected_level rules (final rules must be confirmed by Atharva):
    # - Essential sensors are rain, soil, water, and mq2 (gas).
    # - FAULT only when fewer than essential_min_ok (3) of the 4 essential sensors are ok.
    # - One failed sensor keeps the remaining sensors' level (not FAULT).
    # - Sensors that are simply not fitted (mpu_fitted/piezo_fitted false) count as
    #   neither failed nor a fault; FAULT and NO DATA are never Safe.
    essential = cfg["defaults"]["essential_sensors"]
    min_ok = int(cfg["defaults"]["essential_min_ok"])
    essential_ok_count = sum(1 for sensor in essential if ok_flags.get(sensor, False))
    if expected_level != "NO DATA" and essential_ok_count < min_ok:
        expected_level = "FAULT"

    return values, ok_flags, mode, local_alert, expected_level, should_publish


def build_packet(
    seq: int, uptime_ms: int, values: dict, ok_flags: dict, mode: str, local_alert: bool, cfg: dict
) -> dict:
    """Assemble the exact section 3.3 telemetry JSON packet."""
    defaults = cfg["defaults"]
    return {
        "schema_version": defaults["schema_version"],
        "node_id": defaults["node_id"],
        "seq": seq,
        "ts": int(time.time()),
        "uptime_ms": uptime_ms,
        "rain_raw": values["rain_raw"],
        "soil_raw": values["soil_raw"],
        "water_raw": values["water_raw"],
        "mq2_raw": values["mq2_raw"],
        "temp_c": values["temp_c"],
        "humidity": values["humidity"],
        "tilt_x_deg": values["tilt_x_deg"],
        "tilt_y_deg": values["tilt_y_deg"],
        "vib_g": values["vib_g"],
        "piezo_peak": values["piezo_peak"],
        "piezo_bursts": values["piezo_bursts"],
        "ok": ok_flags,
        "mode": mode,
        "local_alert": local_alert,
        "fw": defaults["fw"],
    }


def write_ground_truth(
    csv_path: Path, scenario_name: str, rows: list[tuple[float, str]]
) -> Path:
    """Write ground_truth.csv (t, expected_level) plus a DRAFT sidecar note."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["t", "expected_level"])
        writer.writerows(rows)

    note_path = csv_path.with_suffix(".note.txt")
    note_path.write_text(
        f"DRAFT expected levels for scenario '{scenario_name}'.\n"
        "These labels (Safe / Moderate / High / Critical / FAULT / NO DATA) are DRAFT values\n"
        "generated by simulator.py and the final file must be confirmed by Atharva.\n"
        "Rules: FAULT only when <3 of the 4 essential sensors (rain, soil, water, mq2) are ok;\n"
        "one failed sensor keeps the remaining sensors' level (not FAULT); NO DATA after 10 s\n"
        "without a live packet; not-fitted sensors (mpu_fitted/piezo_fitted false) are neither\n"
        "failed nor a fault; FAULT and NO DATA are never Safe.\n",
        encoding="utf-8",
    )
    return note_path


def parse_args(scenario_names: list[str]) -> argparse.Namespace:
    """Parse command-line flags for the scenario simulator."""
    parser = argparse.ArgumentParser(description="BuildPulse FF-180 MQTT scenario simulator")
    parser.add_argument(
        "--scenario",
        required=True,
        choices=scenario_names,
        help="Scenario name from scenarios.yaml",
    )
    parser.add_argument("--rate", type=float, default=2.5, help="Publish rate in Hz")
    parser.add_argument("--duration", type=float, default=300.0, help="Run duration in seconds")
    parser.add_argument("--seed", type=int, default=1, help="Random seed for repeatability")
    parser.add_argument("--broker", default="localhost", help="MQTT broker host")
    parser.add_argument("--port", type=int, default=1883, help="MQTT broker port")
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_YAML_PATH,
        help="Path to scenarios.yaml",
    )
    parser.add_argument(
        "--ground-truth",
        type=Path,
        default=Path("ground_truth.csv"),
        help="Output CSV path for expected levels",
    )
    parser.add_argument(
        "--time-scale",
        type=float,
        default=1.0,
        help="Speed multiplier for scenario clock (default 1.0 = real time)",
    )
    parser.add_argument(
        "--fault-sensors",
        default=None,
        help="Comma-separated sensors to fault in sensor_fault (e.g. rain,soil)",
    )
    return parser.parse_args()


def main() -> int:
    """Connect to MQTT, publish scenario packets, and write ground_truth.csv."""
    cfg = load_config(DEFAULT_YAML_PATH)
    args = parse_args(list(cfg["scenarios"].keys()))
    if args.config != DEFAULT_YAML_PATH:
        cfg = load_config(args.config)
    if args.fault_sensors and "sensor_fault" in cfg["scenarios"]:
        cfg["scenarios"]["sensor_fault"]["fault_sensors"] = [
            s.strip() for s in args.fault_sensors.split(",") if s.strip()
        ]

    topic = cfg["defaults"]["topic"]
    mpu_fitted = is_sensor_fitted(args.scenario, "mpu", cfg)
    piezo_fitted = is_sensor_fitted(args.scenario, "piezo", cfg)
    if mpu_fitted or piezo_fitted:
        print(
            f"[note] Scenario '{args.scenario}' uses mpu_fitted={mpu_fitted}, "
            f"piezo_fitted={piezo_fitted} (tilt/vibration requires MPU6050).",
            flush=True,
        )

    rng = random.Random(args.seed)
    step_s = 1.0 / args.rate
    total_steps = max(1, int(round(args.duration * args.rate)))

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect(args.broker, args.port, keepalive=60)
    client.loop_start()

    seq = 0
    published_count = 0
    last_published_t = 0.0
    last_real_level = "Safe"
    gt_rows: list[tuple[float, str]] = []
    start_wall = time.monotonic()

    try:
        for i in range(total_steps):
            real_t = round(i * step_s, 3)
            sim_t = round(real_t * args.time_scale, 3)
            base_vals = build_base_values(rng, cfg)
            vals, ok_flags, mode, local_alert, level, should_publish = apply_scenario(
                args.scenario,
                sim_t,
                base_vals,
                cfg,
                last_published_t=last_published_t,
                last_real_level=last_real_level,
            )
            gt_rows.append((sim_t, level))

            if should_publish:
                last_published_t = sim_t
                last_real_level = level
                seq += 1
                base_uptime_ms = 200_000 if args.scenario == "gas_leak" else 0
                packet = build_packet(
                    seq=seq,
                    uptime_ms=base_uptime_ms + int(real_t * 1000),
                    values=vals,
                    ok_flags=ok_flags,
                    mode=mode,
                    local_alert=local_alert,
                    cfg=cfg,
                )
                # Telemetry topic uses QoS 0 to match contract/topics.md.
                info = client.publish(topic, json.dumps(packet), qos=0)
                info.wait_for_publish()
                published_count += 1
                if published_count == 1 or published_count % 25 == 0:
                    print(
                        f"[{args.scenario}] sim_t={sim_t}s seq={seq} level={level} "
                        f"mode={mode} alert={local_alert}",
                        flush=True,
                    )

            next_tick = start_wall + (i + 1) * step_s
            sleep_for = next_tick - time.monotonic()
            if sleep_for > 0:
                time.sleep(sleep_for)
    finally:
        client.loop_stop()
        client.disconnect()

    note_path = write_ground_truth(args.ground_truth, args.scenario, gt_rows)
    print(
        f"[done] scenario={args.scenario} published={published_count} "
        f"last_seq={seq} ground_truth={args.ground_truth} note={note_path}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

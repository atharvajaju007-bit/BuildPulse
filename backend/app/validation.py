"""Pure validation, health tracking, stale/stuck checks, and seq/reboot detection."""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from jsonschema import Draft7Validator

from .config import AppConfig, SensorRange

logger = logging.getLogger("buildpulse.validation")

SENSOR_FIELDS: dict[str, tuple[str, ...]] = {
    "rain": ("rain_raw",),
    "soil": ("soil_raw",),
    "water": ("water_raw",),
    "mq2": ("mq2_raw",),
    "dht": ("temp_c", "humidity"),
    "mpu": ("tilt_x_deg", "tilt_y_deg", "vib_g"),
    "piezo": ("piezo_peak", "piezo_bursts"),
}


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of validating one telemetry message."""

    accepted: bool
    reason: str | None = None
    payload: dict[str, Any] | None = None
    sensor_health: dict[str, str] = field(default_factory=dict)
    buffered: bool = False
    missing_packets: int = 0
    rebooted: bool = False


def load_schema_validator(schema_path: Path) -> Draft7Validator:
    """Load Draft-07 JSON Schema validator from disk."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return Draft7Validator(schema)


def load_telemetry_validator(schema_path: Path) -> Draft7Validator:
    """Load Draft-07 JSON Schema validator for telemetry packets."""
    return load_schema_validator(schema_path)


def validate_telemetry_json(
    raw_payload: bytes | str,
    validator: Draft7Validator,
) -> tuple[dict[str, Any] | None, str | None]:
    """Decode JSON and validate against contract/schema.json."""
    text = raw_payload.decode("utf-8", errors="replace") if isinstance(raw_payload, bytes) else raw_payload
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError) as exc:
        return None, f"invalid json: {exc}"
    if not isinstance(data, dict):
        return None, "schema error: root payload must be a JSON object"
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
    if errors:
        err = errors[0]
        path = "/".join(map(str, err.path)) or "(root)"
        return None, f"schema error at {path}: {err.message}"
    return data, None


def evaluate_sensor_health(
    packet: dict[str, Any],
    expected_sensors: dict[str, bool],
    sensor_ranges: dict[str, SensorRange],
) -> dict[str, str]:
    """Check ok flags and config ranges without rejecting packets on out-of-range values."""
    ok_map: dict[str, Any] = packet.get("ok", {})
    health: dict[str, str] = {}
    for sensor, fields in SENSOR_FIELDS.items():
        if not bool(ok_map.get(sensor, False)):
            health[sensor] = "fault" if expected_sensors.get(sensor, False) else "not_fitted"
            continue
        in_range = True
        for field_name in fields:
            val = packet.get(field_name)
            bounds = sensor_ranges.get(field_name)
            if val is None or (bounds is not None and (val < bounds.min_val or val > bounds.max_val)):
                in_range = False
                break
        health[sensor] = "ok" if in_range else "fault"
    return health


def is_node_stale(
    last_live_ts: float | None,
    now: float,
    interval_s: float,
    stale_intervals: int,
    status_online: bool = True,
) -> bool:
    """Return True if node is offline or exceeded stale_intervals * interval_s."""
    if not status_online or last_live_ts is None:
        return True
    return (now - last_live_ts) > (stale_intervals * interval_s)


def detect_stuck_sensors(window: Sequence[dict[str, Any]], stuck_window: int) -> set[str]:
    """Flag sensors with identical values for N packets while another sensor changed."""
    if stuck_window < 2 or len(window) < stuck_window:
        return set()
    recent = window[-stuck_window:]
    constant_sensors: set[str] = set()
    any_changed = False
    for sensor, fields in SENSOR_FIELDS.items():
        series: list[tuple[Any, ...]] = []
        valid_all = True
        for pkt in recent:
            if not bool(pkt.get("ok", {}).get(sensor, False)):
                valid_all = False
                break
            vals = tuple(pkt.get(f) for f in fields)
            if any(v is None for v in vals):
                valid_all = False
                break
            series.append(vals)
        if not valid_all:
            continue
        if len(set(series)) == 1:
            constant_sensors.add(sensor)
        else:
            any_changed = True
    return constant_sensors if any_changed else set()


def check_seq_and_reboot(
    prev_seq: int | None,
    prev_uptime_ms: int | None,
    seq: int,
    uptime_ms: int,
) -> tuple[int, bool]:
    """Detect missing packet gaps and device reboots (seq or uptime_ms drops)."""
    if prev_seq is None or prev_uptime_ms is None:
        return 0, False
    if seq < prev_seq or uptime_ms < prev_uptime_ms:
        return max(0, seq), True
    if seq > prev_seq:
        return seq - prev_seq - 1, False
    return 0, False


class TelemetryValidator:
    """Stateful telemetry validator combining schema, range, stale, stuck, and seq rules."""

    def __init__(self, config: AppConfig, clock: Callable[[], float] = time.time) -> None:
        self.config = config
        self._clock = clock
        self._schema_validator = load_schema_validator(config.telemetry_schema_path)
        self._vision_validator = load_schema_validator(config.vision_schema_path)
        self._baseline_validator = load_schema_validator(config.baseline_schema_path)
        self._window: deque[dict[str, Any]] = deque(maxlen=config.stuck_window_packets)
        self._sensor_health: dict[str, str] = {
            s: ("stale" if exp else "not_fitted") for s, exp in config.expected_sensors.items()
        }
        self._status_online = True
        self._last_live_ts: float | None = None
        self._prev_seq: int | None = None
        self._prev_uptime_ms: int | None = None
        self.total_missing_packets = 0
        self.reboot_count = 0

    def set_status(self, payload_text: str) -> None:
        """Update node MQTT last-will/status state ('online' or 'offline')."""
        cleaned = payload_text.strip().lower()
        if cleaned == "online":
            self._status_online = True
        elif cleaned == "offline":
            self._status_online = False

    def is_online(self) -> bool:
        """Return False when status is offline or live telemetry is stale."""
        return not is_node_stale(
            self._last_live_ts,
            self._clock(),
            self.config.telemetry_interval_s,
            self.config.stale_intervals,
            self._status_online,
        )

    def current_health(self) -> dict[str, str]:
        """Return in-memory sensor health map, reflecting stale state when offline."""
        if not self.is_online():
            return {k: ("not_fitted" if v == "not_fitted" else "stale") for k, v in self._sensor_health.items()}
        return dict(self._sensor_health)

    def validate_vision(self, raw_payload: bytes | str) -> tuple[dict[str, Any] | None, str | None]:
        """Validate a vision topic payload against vision.schema.json."""
        return validate_telemetry_json(raw_payload, self._vision_validator)

    def validate_baseline(self, raw_payload: bytes | str) -> tuple[dict[str, Any] | None, str | None]:
        """Validate a baseline topic payload against baseline.schema.json."""
        return validate_telemetry_json(raw_payload, self._baseline_validator)

    def process_telemetry(self, raw_payload: bytes | str) -> ValidationResult:
        """Validate a telemetry payload and update health, stuck, stale, and seq tracking."""
        packet, error = validate_telemetry_json(raw_payload, self._schema_validator)
        if packet is None:
            logger.warning("Rejected telemetry packet: %s", error)
            return ValidationResult(accepted=False, reason=error)

        seq = int(packet["seq"])
        uptime_ms = int(packet["uptime_ms"])
        gap, rebooted = check_seq_and_reboot(self._prev_seq, self._prev_uptime_ms, seq, uptime_ms)
        if rebooted:
            self.reboot_count += 1
            logger.warning("Node reboot detected (prev_seq=%s seq=%s, prev_uptime=%s uptime=%s)", self._prev_seq, seq, self._prev_uptime_ms, uptime_ms)
        if gap > 0:
            self.total_missing_packets += gap
            logger.warning("Telemetry seq gap detected: %d missing packet(s) before seq=%s", gap, seq)
        self._prev_seq = seq
        self._prev_uptime_ms = uptime_ms

        buffered = bool(packet.get("buffered", False))
        health = evaluate_sensor_health(packet, self.config.expected_sensors, self.config.sensor_ranges)

        if not buffered:
            self._last_live_ts = self._clock()
            self._window.append(packet)
            for stuck_sensor in detect_stuck_sensors(list(self._window), self.config.stuck_window_packets):
                if health.get(stuck_sensor) == "ok":
                    health[stuck_sensor] = "stuck"
            self._sensor_health = health

        return ValidationResult(
            accepted=True,
            payload=packet,
            sensor_health=health,
            buffered=buffered,
            missing_packets=gap,
            rebooted=rebooted,
        )

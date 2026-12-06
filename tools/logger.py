"""BuildPulse FF-180 Telemetry Logger.

Reads JSON telemetry messages from a serial port (--serial), an MQTT broker
(--mqtt), or a local JSON-lines test file (--file), adds the current label,
session ID, and laptop receive time, and saves every row to a CSV file with a
matching .json session metadata file.
"""

import argparse
import csv
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
import serial


# Telemetry fields from the BuildPulse plan (split around "ok" so the 7 ok
# flags sit right where "ok" belongs in the column order).
FIELDS_BEFORE_OK = (
    "schema_version",
    "node_id",
    "seq",
    "ts",
    "uptime_ms",
    "rain_raw",
    "soil_raw",
    "water_raw",
    "mq2_raw",
    "temp_c",
    "humidity",
    "tilt_x_deg",
    "tilt_y_deg",
    "vib_g",
    "piezo_peak",
    "piezo_bursts",
)

# Default names for the 7 sensor health flags if a message omits "ok".
DEFAULT_OK_KEYS = ("rain", "soil", "water", "mq2", "dht", "mpu", "piezo")

VALID_BASE_LABELS = frozenset(
    {
        "unlabeled",
        "transition",
        "healthy",
        "rain_dry",
        "rain_wet",
        "soil_air",
        "soil_dry",
        "soil_moist",
        "water_0",
        "water_low",
        "water_high",
        "gas_clean",
        "gas_test",
        "tilt_0p5",
        "tilt_1",
        "tilt_2",
        "tilt_5",
        "tap_test",
        "shake",
        "wifi_off",
        "load_switch",
    }
)
VALID_LABELS = VALID_BASE_LABELS | frozenset(
    f"{lbl}_recovery" for lbl in VALID_BASE_LABELS - {"unlabeled", "transition"}
)


def is_valid_label(label: str) -> bool:
    """Return True if label is in the documented session vocabulary or *_recovery."""
    return label in VALID_LABELS


FIELDS_AFTER_OK = ("mode", "local_alert", "fw")
# Optional fields from contract/schema.json (left blank if absent in a packet).
OPTIONAL_FIELDS = ("buffered", "rssi_dbm", "free_heap", "boot_count")
LOGGER_FIELDS = ("label", "session_id", "recv_ts", "recv_iso")


class SessionLogger:
    """Thread-safe helper that validates JSON lines and writes rows to CSV."""

    def __init__(
        self,
        csv_path: Path,
        session_id: str,
        initial_label: str,
        validate_labels: bool = False,
    ) -> None:
        if validate_labels and not is_valid_label(initial_label):
            raise ValueError(f"Unknown label: {initial_label!r}")
        self.csv_path = csv_path
        self.session_id = session_id
        self.current_label = initial_label
        self.validate_labels = validate_labels
        self.valid_count = 0
        self.skipped_count = 0
        self.label_changes: list[dict[str, object]] = [
            {"ts": round(time.time(), 3), "label": initial_label}
        ]
        self._sensors_false: set[str] = set()

        self._lock = threading.Lock()
        self._csv_file = None
        self._writer = None
        self._ok_keys = list(DEFAULT_OK_KEYS)

    def set_label(self, new_label: str) -> None:
        """Update the active label safely from the keyboard thread."""
        if self.validate_labels and not is_valid_label(new_label):
            raise ValueError(f"Unknown label: {new_label!r}")
        with self._lock:
            self.current_label = new_label
            self.label_changes.append({"ts": round(time.time(), 3), "label": new_label})

    def get_stats(self) -> tuple[int, int, str]:
        """Return (saved_count, skipped_count, current_label) safely."""
        with self._lock:
            return self.valid_count, self.skipped_count, self.current_label

    def get_metadata_extras(self) -> tuple[list[dict[str, object]], list[str]]:
        """Return (label_changes, sensors_missing) safely."""
        with self._lock:
            return list(self.label_changes), sorted(self._sensors_false)

    def _open_csv_with_header(self, ok_value: object) -> None:
        """Open CSV exclusively ('x') using the fixed 7 ok_* column names."""
        self._ok_keys = list(DEFAULT_OK_KEYS)

        ok_columns = [f"ok_{key}" for key in self._ok_keys]
        fieldnames = (
            list(FIELDS_BEFORE_OK)
            + ok_columns
            + list(FIELDS_AFTER_OK)
            + list(OPTIONAL_FIELDS)
            + list(LOGGER_FIELDS)
        )

        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        self._csv_file = self.csv_path.open("x", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._csv_file, fieldnames=fieldnames)
        self._writer.writeheader()
        self._csv_file.flush()

    def _flatten_ok(self, ok_value: object) -> dict[str, object]:
        """Turn the nested 'ok' flags into flat ok_<name> columns."""
        flat = {}
        if isinstance(ok_value, dict):
            for key in self._ok_keys:
                flat[f"ok_{key}"] = ok_value.get(key)
        elif isinstance(ok_value, (list, tuple)):
            for idx, key in enumerate(self._ok_keys):
                flat[f"ok_{key}"] = ok_value[idx] if idx < len(ok_value) else None
        else:
            for key in self._ok_keys:
                flat[f"ok_{key}"] = None
        return flat

    def process_line(self, raw_line: str) -> bool:
        """Parse one JSON line and write it to CSV. Returns True if saved."""
        text = raw_line.strip()
        if not text:
            return False

        # Skip anything that is not a valid JSON object (for example, boot logs).
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            with self._lock:
                self.skipped_count += 1
            print(f"[skip] Invalid JSON ({exc.msg}): {text[:80]}", flush=True)
            return False

        if not isinstance(data, dict):
            with self._lock:
                self.skipped_count += 1
            print(f"[skip] JSON is not an object: {text[:80]}", flush=True)
            return False

        seq_val = data.get("seq")
        ts_val = data.get("ts")
        if (
            seq_val is None
            or ts_val is None
            or isinstance(seq_val, bool)
            or isinstance(ts_val, bool)
            or not isinstance(seq_val, int)
            or not isinstance(ts_val, int)
        ):
            with self._lock:
                self.skipped_count += 1
            print(f"[skip] Missing or non-integer seq/ts: {text[:80]}", flush=True)
            return False

        # Store laptop receive time as UTC epoch seconds (float) plus readable UTC text.
        recv_ts = round(time.time(), 3)
        recv_iso = datetime.fromtimestamp(recv_ts, tz=timezone.utc).isoformat(timespec="milliseconds")

        with self._lock:
            if self._writer is None:
                self._open_csv_with_header(data.get("ok"))

            ok_val = data.get("ok")
            if isinstance(ok_val, dict):
                for key in self._ok_keys:
                    if ok_val.get(key) is False:
                        self._sensors_false.add(key)

            row = {}
            for field in FIELDS_BEFORE_OK:
                row[field] = data.get(field)
            row.update(self._flatten_ok(data.get("ok")))
            for field in FIELDS_AFTER_OK:
                row[field] = data.get(field)
            for field in OPTIONAL_FIELDS:
                row[field] = data.get(field)

            row["label"] = self.current_label
            row["session_id"] = self.session_id
            row["recv_ts"] = recv_ts
            row["recv_iso"] = recv_iso

            # Write and immediately flush so no data is lost if power drops.
            self._writer.writerow(row)
            self._csv_file.flush()
            self.valid_count += 1

        return True

    def close(self) -> None:
        """Close the CSV file cleanly when the session ends."""
        with self._lock:
            if self._csv_file is not None:
                self._csv_file.flush()
                self._csv_file.close()
                self._csv_file = None
                self._writer = None


def write_session_metadata(
    json_path: Path,
    csv_path: Path,
    args: argparse.Namespace,
    session_date: str,
    session_id: str,
    mode: str,
    started_at: str,
    logger: SessionLogger | None = None,
    ended_at: str | None = None,
) -> None:
    """Save a small JSON file beside the CSV describing the recording session."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    label_changes, sensors_missing = (
        logger.get_metadata_extras() if logger is not None else ([], [])
    )
    data_source = "file" if mode.startswith("file:") else "real"
    metadata = {
        "operator": args.operator,
        "date": session_date,
        "session_id": session_id,
        "mode": mode,
        "hardware_state": args.hardware_state,
        "notes": args.notes,
        "csv_file": csv_path.name,
        "started_at": started_at,
        "data_source": data_source,
        "sensors_missing": sensors_missing,
        "label_changes": label_changes,
    }
    if ended_at is not None and logger is not None:
        saved, skipped, final_label = logger.get_stats()
        metadata["ended_at"] = ended_at
        metadata["saved_rows"] = saved
        metadata["skipped_lines"] = skipped
        metadata["last_label"] = final_label

    if ended_at is None:
        with json_path.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(metadata, indent=2) + "\n")
    else:
        json_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


def keyboard_worker(logger: SessionLogger, stop_event: threading.Event) -> None:
    """Background thread: reads labels from keyboard; 'q' quits."""
    print("Type a label and press Enter to switch labels, or 'q' + Enter to quit.", flush=True)
    while not stop_event.is_set():
        try:
            user_input = sys.stdin.readline()
        except OSError:
            break

        # Empty string means stdin closed (EOF), so stop reading keyboard.
        if user_input == "":
            break

        cleaned = user_input.strip()
        if not cleaned:
            continue
        if cleaned.lower() == "q":
            print("[input] 'q' received, stopping logger...", flush=True)
            stop_event.set()
            break

        if not is_valid_label(cleaned):
            print(f"[label] Rejected unknown label '{cleaned}'.", flush=True)
            continue
        logger.set_label(cleaned)
        print(f"[label] Changed current label to: '{cleaned}'", flush=True)


def stats_worker(logger: SessionLogger, stop_event: threading.Event) -> None:
    """Background thread: prints saved and skipped counters every 10 seconds."""
    while not stop_event.wait(10.0):
        saved, skipped, label = logger.get_stats()
        print(
            f"[stats] saved={saved} skipped={skipped} label='{label}'",
            flush=True,
        )


def run_serial_mode(
    port: str, baud: int, logger: SessionLogger, stop_event: threading.Event
) -> None:
    """Read complete JSON lines from serial using explicit line buffering."""
    ser = None
    buf = bytearray()
    while not stop_event.is_set():
        try:
            if ser is None:
                print(f"[serial] Connecting to {port} at {baud} baud...", flush=True)
                ser = serial.Serial()
                ser.port = port
                ser.baudrate = baud
                ser.timeout = 0.5
                ser.dsrdtr = False
                ser.rtscts = False
                ser.open()
                ser.dtr = False
                ser.rts = False
                buf.clear()
                print(f"[serial] Connected to {port}.", flush=True)

            chunk = ser.read(getattr(ser, "in_waiting", 0) or 1)
            if not chunk:
                continue
            buf.extend(chunk)
            while b"\n" in buf:
                raw_line, _, rest = buf.partition(b"\n")
                buf = bytearray(rest)
                line = raw_line.decode("utf-8", errors="replace")
                logger.process_line(line)

        except (serial.SerialException, OSError) as exc:
            print(
                f"[serial] Port {port} error ({exc}). Retrying in 2s...",
                flush=True,
            )
            if ser is not None:
                try:
                    ser.close()
                except OSError:
                    pass
                ser = None
            stop_event.wait(2.0)

    if ser is not None:
        try:
            ser.close()
        except OSError:
            pass


def run_mqtt_mode(
    host: str, port: int, topic: str, logger: SessionLogger, stop_event: threading.Event
) -> None:
    """Subscribe to the MQTT topic using paho-mqtt 2.x and log each message."""
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

    def on_connect(client_obj, userdata, flags, reason_code, properties):
        print(f"[mqtt] Connected to {host}:{port} ({reason_code}).", flush=True)
        client_obj.subscribe(topic)

    def on_subscribe(client_obj, userdata, mid, reason_code_list, properties):
        print(f"[mqtt] Subscribed to '{topic}'.", flush=True)

    def on_message(client_obj, userdata, msg):
        line = msg.payload.decode("utf-8", errors="replace")
        logger.process_line(line)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message

    client.connect(host, port, keepalive=60)
    client.loop_start()
    try:
        while not stop_event.is_set():
            stop_event.wait(0.2)
    finally:
        client.loop_stop()
        client.disconnect()


def run_file_mode(
    file_path: Path, logger: SessionLogger, stop_event: threading.Event
) -> None:
    """Read a JSON-lines text file line by line (useful for offline tests)."""
    print(f"[file] Reading test lines from {file_path}...", flush=True)
    with file_path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if stop_event.is_set():
                break
            logger.process_line(line)
    stop_event.set()


def parse_args() -> argparse.Namespace:
    """Define and parse command-line arguments."""
    parser = argparse.ArgumentParser(description="BuildPulse FF-180 telemetry logger")
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--serial", metavar="PORT", help="Serial port (e.g. COM5)")
    mode_group.add_argument(
        "--mqtt", action="store_true", help="Subscribe to MQTT telemetry topic"
    )
    mode_group.add_argument(
        "--file", type=Path, help="Read JSON lines from a test file"
    )

    parser.add_argument("--baud", type=int, default=115200, help="Serial baud rate")
    parser.add_argument("--host", default="localhost", help="MQTT broker host")
    parser.add_argument("--port", type=int, default=1883, help="MQTT broker port")
    parser.add_argument(
        "--topic",
        default="buildpulse/pillar1/telemetry",
        help="MQTT topic to subscribe to",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("data/sessions"),
        help="Folder for output CSV and JSON files",
    )
    parser.add_argument("--session-id", default=None, help="Optional session ID")
    parser.add_argument("--label", default="unlabeled", help="Starting label")
    parser.add_argument("--operator", required=True, help="Operator name for metadata")
    parser.add_argument(
        "--hardware-state", default="bench_test", help="Hardware state description"
    )
    parser.add_argument("--notes", default="", help="Optional session notes")
    args = parser.parse_args()
    if not is_valid_label(args.label):
        parser.error(f"Unknown label: {args.label!r}")
    return args


def main() -> int:
    """Entry point: set up files, start helper threads, and run chosen mode."""
    args = parse_args()
    now = datetime.now()
    session_date = now.strftime("%Y-%m-%d")
    session_id = args.session_id or now.strftime("%H%M%S")
    started_at = now.isoformat(timespec="seconds")

    if args.serial:
        mode_name = f"serial:{args.serial}"
    elif args.mqtt:
        mode_name = f"mqtt:{args.host}:{args.port}"
    else:
        mode_name = f"file:{args.file}"

    base_name = f"{session_date}_{session_id}"
    csv_path = args.out_dir / f"{base_name}.csv"
    json_path = args.out_dir / f"{base_name}.json"

    logger = SessionLogger(
        csv_path=csv_path,
        session_id=session_id,
        initial_label=args.label,
        validate_labels=True,
    )
    write_session_metadata(
        json_path=json_path,
        csv_path=csv_path,
        args=args,
        session_date=session_date,
        session_id=session_id,
        mode=mode_name,
        started_at=started_at,
    )
    print(f"[session] CSV:  {csv_path}", flush=True)
    print(f"[session] Meta: {json_path}", flush=True)

    stop_event = threading.Event()

    # In --file mode we do not block waiting for stdin after reading the file,
    # while in --serial / --mqtt modes the keyboard thread lets the user label data.
    if not args.file:
        kb_thread = threading.Thread(
            target=keyboard_worker, args=(logger, stop_event), daemon=True
        )
        kb_thread.start()

    stats_thread = threading.Thread(
        target=stats_worker, args=(logger, stop_event), daemon=True
    )
    stats_thread.start()

    try:
        if args.serial:
            run_serial_mode(args.serial, args.baud, logger, stop_event)
        elif args.mqtt:
            run_mqtt_mode(args.host, args.port, args.topic, logger, stop_event)
        else:
            run_file_mode(args.file, logger, stop_event)
    except KeyboardInterrupt:
        print("\n[exit] Interrupted by Ctrl+C.", flush=True)
        stop_event.set()
    finally:
        stop_event.set()
        logger.close()
        ended_at = datetime.now().isoformat(timespec="seconds")
        write_session_metadata(
            json_path=json_path,
            csv_path=csv_path,
            args=args,
            session_date=session_date,
            session_id=session_id,
            mode=mode_name,
            started_at=started_at,
            logger=logger,
            ended_at=ended_at,
        )
        saved, skipped, label = logger.get_stats()
        print(
            f"[done] saved={saved} skipped={skipped} last_label='{label}'",
            flush=True,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""BuildPulse FF-180 Live & Offline Telemetry Schema Checker.

Validates JSON telemetry packets against contract/schema.json from either a
live MQTT topic (--broker) or a JSON-lines text file (--file), printing
running passed/failed counts and the reason for any failure.
"""

import argparse
import json
import sys
from pathlib import Path

import jsonschema
import paho.mqtt.client as mqtt


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA_PATH = REPO_ROOT / "contract" / "schema.json"


def load_validator(schema_path: Path) -> jsonschema.Draft7Validator:
    """Load contract/schema.json and create a Draft-07 jsonschema validator."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return jsonschema.Draft7Validator(schema)


class SchemaStats:
    """Keeps track of how many packets passed or failed schema checks."""

    def __init__(self, validator: jsonschema.Draft7Validator) -> None:
        self.validator = validator
        self.passed = 0
        self.failed = 0

    def check_line(self, raw_text: str) -> bool:
        """Validate one JSON string and print the updated pass/fail counts."""
        text = raw_text.strip()
        if not text:
            return True

        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            self.failed += 1
            print(
                f"[FAIL] passed={self.passed} failed={self.failed} "
                f"reason=Invalid JSON ({exc.msg})",
                flush=True,
            )
            return False

        # Convert path elements to strings so mixed list/dict error paths sort safely.
        errors = sorted(self.validator.iter_errors(data), key=lambda err: [str(p) for p in err.path])
        if errors:
            self.failed += 1
            first = errors[0]
            location = ".".join(str(part) for part in first.path) or "<root>"
            print(
                f"[FAIL] passed={self.passed} failed={self.failed} "
                f"reason={location}: {first.message}",
                flush=True,
            )
            return False

        self.passed += 1
        seq = data.get("seq", "?") if isinstance(data, dict) else "?"
        print(
            f"[PASS] passed={self.passed} failed={self.failed} seq={seq}",
            flush=True,
        )
        return True


def check_file(file_path: Path, stats: SchemaStats) -> int:
    """Validate every non-empty line in a JSON-lines text file."""
    with file_path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            stats.check_line(line)
    print(f"[summary] passed={stats.passed} failed={stats.failed}", flush=True)
    return 0 if stats.failed == 0 else 1


def check_mqtt(broker: str, port: int, topic: str, stats: SchemaStats) -> int:
    """Subscribe to MQTT and validate each arriving telemetry message."""
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

    def on_connect(client_obj, userdata, flags, reason_code, properties):
        print(f"[mqtt] Connected to {broker}:{port} ({reason_code}).", flush=True)
        client_obj.subscribe(topic)

    def on_subscribe(client_obj, userdata, mid, reason_code_list, properties):
        print(f"[mqtt] Listening on '{topic}'...", flush=True)

    def on_message(client_obj, userdata, msg):
        payload = msg.payload.decode("utf-8", errors="replace")
        stats.check_line(payload)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    client.connect(broker, port, keepalive=60)

    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print(f"\n[summary] passed={stats.passed} failed={stats.failed}", flush=True)
    finally:
        client.disconnect()

    return 0 if stats.failed == 0 else 1


def parse_args() -> argparse.Namespace:
    """Parse CLI options for live MQTT mode or offline --file mode."""
    parser = argparse.ArgumentParser(description="Validate BuildPulse telemetry against contract schema")
    parser.add_argument("--broker", default="localhost", help="MQTT broker host (default: localhost)")
    parser.add_argument("--port", type=int, default=1883, help="MQTT broker port (default: 1883)")
    parser.add_argument(
        "--topic",
        default="buildpulse/pillar1/telemetry",
        help="MQTT topic to subscribe to",
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help="Path to contract/schema.json",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Validate JSON lines from a text file instead of MQTT",
    )
    return parser.parse_args()


def main() -> int:
    """Entry point: load schema and run either --file or live MQTT check."""
    args = parse_args()
    validator = load_validator(args.schema)
    stats = SchemaStats(validator)

    if args.file is not None:
        return check_file(args.file, stats)
    return check_mqtt(args.broker, args.port, args.topic, stats)


if __name__ == "__main__":
    raise SystemExit(main())

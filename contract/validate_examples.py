"""Validate every contract example. Run from the repo root:

    python contract/validate_examples.py

Exit code 0 means everything is consistent.
"""
import copy
import glob
import json
import os
import sys

from jsonschema import Draft7Validator

HERE = os.path.dirname(os.path.abspath(__file__))
LEVELS = {"Safe", "Moderate", "High", "Critical", "FAULT", "NO DATA"}
failures = []


def load(*parts):
    with open(os.path.join(HERE, *parts), encoding="utf-8") as f:
        return json.load(f)


def errors(schema, data):
    return sorted(Draft7Validator(schema).iter_errors(data), key=lambda e: list(e.path))


def report(name, errs):
    if errs:
        failures.append(name)
        print("FAIL", name)
        for e in errs:
            print("     ", "/".join(map(str, e.path)) or "(root)", "-", e.message)
    else:
        print("ok  ", name)


def expect(name, cond, msg):
    if cond:
        print("ok  ", name)
    else:
        failures.append(name)
        print("FAIL", name, "-", msg)


telemetry = load("schema.json")
schemas = {
    "vision": load("schemas", "vision.schema.json"),
    "baseline": load("schemas", "baseline.schema.json"),
    "cmd": load("schemas", "cmd.schema.json"),
    "ack": load("schemas", "ack.schema.json"),
}

# 1. telemetry examples
for path in sorted(glob.glob(os.path.join(HERE, "examples", "*.json"))):
    data = json.load(open(path, encoding="utf-8"))
    name = "examples/" + os.path.basename(path)
    report(name, errors(telemetry, data))
    size = len(json.dumps(data, separators=(",", ":")))
    expect(name + " size", size < 1000, f"{size} bytes, must be under 1000")

# 2. other message examples, schema chosen by file-name prefix
for path in sorted(glob.glob(os.path.join(HERE, "message_examples", "*.json"))):
    base = os.path.basename(path)
    key = base.split("_")[0]
    data = json.load(open(path, encoding="utf-8"))
    report("message_examples/" + base, errors(schemas[key], data))

# 3. the schemas must reject broken data (negative tests)
good = load("examples", "healthy_full.json")
broken = copy.deepcopy(good)
del broken["seq"]
expect("rejects missing seq", bool(errors(telemetry, broken)), "schema accepted a packet without seq")
broken = copy.deepcopy(good)
broken["rain_raw"] = 5000
expect("rejects ADC above 4095", bool(errors(telemetry, broken)), "schema accepted rain_raw=5000")
broken = copy.deepcopy(good)
broken["mode"] = "panic"
expect("rejects unknown mode", bool(errors(telemetry, broken)), "schema accepted mode=panic")
bad_cmd = {"id": "c-1", "cmd": "format_flash"}
expect("rejects unknown command", bool(errors(schemas["cmd"], bad_cmd)), "schema accepted an unknown command")
bad_cmd = {"id": "c-2", "cmd": "rebaseline"}
expect("rejects rebaseline without token", bool(errors(schemas["cmd"], bad_cmd)), "schema accepted it")

# 4. API examples
for path in sorted(glob.glob(os.path.join(HERE, "api_examples", "*.json"))):
    base = os.path.basename(path)
    try:
        data = json.load(open(path, encoding="utf-8"))
    except ValueError as e:
        failures.append(base)
        print("FAIL api_examples/" + base, "-", e)
        continue
    print("ok   api_examples/" + base + " (valid JSON)")

    if base.startswith("latest"):
        if data.get("packet"):
            report("api_examples/" + base + " packet", errors(telemetry, data["packet"]))
        expect(base + " level", data["level"] in LEVELS, "unknown level " + str(data["level"]))
        blind = (not data["node_online"]) or (data["last_packet_age_s"] is None) or data["last_packet_age_s"] > 10
        if blind:
            expect(base + " not Safe when blind", data["level"] == "NO DATA", "stale or offline node must be NO DATA")
        expect(
            base + " risk_index null only for FAULT/NO DATA",
            (data["risk_index"] is None) == (data["level"] in ("FAULT", "NO DATA")),
            "risk_index and level disagree",
        )
    if base.startswith("explain"):
        total = sum(c["contribution"] for c in data["contributions"]) + data["bonus_points"]
        expect(base + " identity", abs(min(100, total) - data["risk_index"]) < 0.06,
               f"sum+bonus={total:.2f} but risk_index={data['risk_index']}")

print()
if failures:
    print(f"{len(failures)} problem(s):", ", ".join(failures))
    sys.exit(1)
print("All contract checks passed.")

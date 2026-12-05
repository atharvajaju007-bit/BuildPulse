"""Publish the contract example packets to MQTT in a loop (about 30 lines of logic).

Lets the backend be built before the ESP32 or Pavan's simulator exists.
    python simulator/replay_examples.py --count 5
    python simulator/replay_examples.py --only healthy_full --interval 1
"""
import argparse
import glob
import json
import os
import time

import paho.mqtt.client as mqtt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "buildpulse/pillar1/"


def main():
    ap = argparse.ArgumentParser(description="Replay contract example packets to MQTT")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--interval", type=float, default=2.5, help="seconds between packets")
    ap.add_argument("--count", type=int, default=0, help="packets to send, 0 = forever")
    ap.add_argument("--only", help="one example name without .json, e.g. healthy_full")
    a = ap.parse_args()

    pattern = os.path.join(ROOT, "contract", "examples", (a.only or "*") + ".json")
    files = sorted(glob.glob(pattern))
    if not files:
        raise SystemExit("no examples match " + pattern)
    packets = [json.load(open(f, encoding="utf-8")) for f in files]

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="buildpulse-replay")
    client.will_set(BASE + "status", "offline", qos=1, retain=True)
    client.connect(a.host, a.port, 30)
    client.loop_start()
    client.publish(BASE + "status", "online", qos=1, retain=True)

    start, seq, sent = time.time(), 0, 0
    try:
        while a.count == 0 or sent < a.count:
            idx = sent % len(packets)
            pkt = dict(packets[idx])
            pkt["seq"] = seq
            pkt["ts"] = int(time.time())
            pkt["uptime_ms"] = int((time.time() - start) * 1000)
            client.publish(BASE + "telemetry", json.dumps(pkt, separators=(",", ":")), qos=0)
            print("sent seq", seq, "from", os.path.basename(files[idx]))
            seq += 1
            sent += 1
            time.sleep(a.interval)
    except KeyboardInterrupt:
        pass
    finally:
        client.publish(BASE + "status", "offline", qos=1, retain=True).wait_for_publish()
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()

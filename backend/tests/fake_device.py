"""Fake ESP32 MQTT command responder for B7b tests and manual dev testing."""

from __future__ import annotations

import argparse
import json
import time
from collections import deque
from typing import Any

import paho.mqtt.client as mqtt


class FakeDevice:
    """Simulates ESP32 cmd->ack handling, silent mode, and last-8 duplicate ID cache."""

    def __init__(self, node_id: str = "pillar1", topic_prefix: str = "buildpulse", silent: bool = False) -> None:
        self.node_id = node_id
        self.cmd_topic = f"{topic_prefix}/{node_id}/cmd"
        self.ack_topic = f"{topic_prefix}/{node_id}/ack"
        self.silent = silent
        self._recent_ids: deque[str] = deque(maxlen=8)
        self._ack_cache: dict[str, dict[str, Any]] = {}
        self.received_cmds: list[dict[str, Any]] = []
        self.executed_cmds: list[dict[str, Any]] = []
        self.duplicate_count = 0
        self._client: mqtt.Client | None = None

    def handle_command_bytes(self, payload: bytes) -> bytes | None:
        """Process one cmd JSON payload and return ack bytes, or None in silent mode."""
        data = json.loads(payload.decode("utf-8"))
        self.received_cmds.append(data)
        if self.silent:
            return None

        cmd_id = str(data["id"])
        if cmd_id in self._ack_cache:
            self.duplicate_count += 1
            return json.dumps(self._ack_cache[cmd_id], separators=(",", ":")).encode("utf-8")

        self.executed_cmds.append(data)
        ack = self._execute(cmd_id, data)
        if len(self._recent_ids) == self._recent_ids.maxlen:
            evicted = self._recent_ids.popleft()
            self._ack_cache.pop(evicted, None)
        self._recent_ids.append(cmd_id)
        self._ack_cache[cmd_id] = ack
        return json.dumps(ack, separators=(",", ":")).encode("utf-8")

    def _execute(self, cmd_id: str, data: dict[str, Any]) -> dict[str, Any]:
        cmd = data.get("cmd")
        if cmd == "rebaseline":
            if data.get("token") != "CONFIRM":
                return {"id": cmd_id, "ok": False, "detail": "missing CONFIRM token"}
            return {"id": cmd_id, "ok": True, "detail": "baseline started"}
        if cmd == "mode":
            val = data.get("value")
            if val not in ("normal", "earthquake"):
                return {"id": cmd_id, "ok": False, "detail": "invalid mode"}
            return {"id": cmd_id, "ok": True, "detail": f"mode set to {val}"}
        if cmd == "buzzer_test":
            return {"id": cmd_id, "ok": True, "detail": "buzzer ok"}
        if cmd == "laser":
            if not isinstance(data.get("value"), bool):
                return {"id": cmd_id, "ok": False, "detail": "invalid laser value"}
            return {"id": cmd_id, "ok": True, "detail": f"laser {'on' if data['value'] else 'off'}"}
        return {"id": cmd_id, "ok": False, "detail": "unknown command"}

    def start(self, host: str = "localhost", port: int = 1883) -> None:
        """Connect to MQTT broker and answer cmd messages on ack topic."""
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fake-esp32-{self.node_id}")

        def _on_connect(c: mqtt.Client, _u: Any, _f: Any, rc: mqtt.ReasonCode, _p: Any) -> None:
            if not rc.is_failure:
                c.subscribe(self.cmd_topic, qos=1)

        def _on_message(c: mqtt.Client, _u: Any, msg: mqtt.MQTTMessage) -> None:
            ack_bytes = self.handle_command_bytes(msg.payload)
            if ack_bytes is not None:
                c.publish(self.ack_topic, ack_bytes, qos=0, retain=False)

        client.on_connect = _on_connect
        client.on_message = _on_message
        client.connect(host, port, 30)
        client.loop_start()
        self._client = client

    def stop(self) -> None:
        if self._client is not None:
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None


def main() -> None:
    ap = argparse.ArgumentParser(description="Simulated ESP32 command responder")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--silent", action="store_true", help="Drop commands without acking")
    args = ap.parse_args()
    dev = FakeDevice(silent=args.silent)
    dev.start(args.host, args.port)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        dev.stop()


if __name__ == "__main__":
    main()

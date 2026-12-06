"""Command validation, QoS-1 non-retained MQTT dispatch, 5s ack wait + 1 retry, and DB logging."""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable

from fastapi import HTTPException

from .config import AppConfig
from .storage import StorageManager
from .validation import load_schema_validator

WaitFn = Callable[[threading.Event, float], bool]


def default_wait(event: threading.Event, timeout_s: float) -> bool:
    """Default wall-clock Event.wait wrapper."""
    return event.wait(timeout=timeout_s)


class CommandManager:
    """Handles POST /api/cmd lifecycle: validate, publish, await ack, retry once, store."""

    def __init__(
        self,
        config: AppConfig,
        storage: StorageManager,
        publish_fn: Callable[[str], None],
        is_connected_fn: Callable[[], bool],
        clock: Callable[[], float] = time.time,
        wait_fn: WaitFn = default_wait,
    ) -> None:
        self.config = config
        self.storage = storage
        self._publish = publish_fn
        self._is_connected = is_connected_fn
        self._clock = clock
        self._wait_fn = wait_fn
        self._cmd_validator = load_schema_validator(config.commands.cmd_schema_path)
        self._ack_validator = load_schema_validator(config.commands.ack_schema_path)
        self._lock = threading.Lock()
        self._next_num = config.commands.id_start
        self._pending: dict[str, tuple[threading.Event, list[dict[str, Any]]]] = {}

    def _allocate_id(self) -> str:
        with self._lock:
            cmd_id = f"{self.config.commands.id_prefix}{self._next_num}"
            self._next_num += 1
            return cmd_id

    def on_ack(self, raw_payload: bytes | str) -> None:
        """Process an incoming MQTT ack message and wake any waiting caller."""
        text = raw_payload.decode("utf-8", errors="replace") if isinstance(raw_payload, bytes) else raw_payload
        try:
            ack = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return
        if not isinstance(ack, dict) or list(self._ack_validator.iter_errors(ack)):
            return
        cmd_id = str(ack["id"])
        with self._lock:
            entry = self._pending.get(cmd_id)
            if entry is not None:
                ev, holder = entry
                holder.append(ack)
                ev.set()

    def send_command(self, body: dict[str, Any]) -> dict[str, Any]:
        """Validate body, publish at QoS 1 (not retained), retry once on timeout, and store."""
        if not isinstance(body, dict) or "id" in body:
            raise HTTPException(status_code=422, detail="Body must be a command object without id")

        probe = {"id": f"{self.config.commands.id_prefix}0", **body}
        errs = sorted(self._cmd_validator.iter_errors(probe), key=lambda e: list(e.path))
        if errs:
            raise HTTPException(status_code=422, detail=errs[0].message)

        if not self._is_connected():
            raise HTTPException(status_code=503, detail="MQTT broker not connected")

        cmd_id = self._allocate_id()
        cmd_payload = {"id": cmd_id, **body}
        payload_json = json.dumps(cmd_payload, separators=(",", ":"))
        event = threading.Event()
        holder: list[dict[str, Any]] = []
        with self._lock:
            self._pending[cmd_id] = (event, holder)

        ack: dict[str, Any] | None = None
        try:
            attempts = 1 + max(0, self.config.commands.max_retries)
            for _ in range(attempts):
                self._publish(payload_json)
                if self._wait_fn(event, self.config.commands.ack_timeout_s) and holder:
                    ack = holder[0]
                    break
        finally:
            with self._lock:
                self._pending.pop(cmd_id, None)

        self.storage.enqueue_command(
            float(self._clock()),
            payload_json,
            json.dumps(ack, separators=(",", ":")) if ack is not None else None,
        )
        return {"id": cmd_id, "sent": True, "timeout": ack is None, "ack": ack}

"""Command validation, authorization, QoS-1 MQTT publish/retry, and late-ack handling."""

from __future__ import annotations

import hmac
import json
import logging
import os
import threading
import time
from collections import deque
from typing import Any, Callable

from fastapi import HTTPException

from .config import AppConfig
from .storage import StorageManager
from .validation import load_schema_validator

logger = logging.getLogger("buildpulse.commands")
WaitFn = Callable[[threading.Event, float], bool]


def default_wait(event: threading.Event, timeout_s: float) -> bool:
    """Default wall-clock Event.wait wrapper."""
    return event.wait(timeout=timeout_s)


def _extract_token(authorization: str | None, api_key: str | None) -> str | None:
    if api_key:
        return api_key.strip()
    if authorization:
        parts = authorization.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
    return None


class CommandManager:
    """Handles POST /api/cmd lifecycle: auth, schema check, persistent IDs, publish/retry, late ack."""

    def __init__(
        self,
        config: AppConfig,
        storage: StorageManager,
        publish_fn: Callable[[str], bool],
        is_connected_fn: Callable[[], bool],
        clock: Callable[[], float] = time.time,
        wait_fn: WaitFn = default_wait,
        on_command_ack: Callable[[dict[str, Any], dict[str, Any]], None] | None = None,
    ) -> None:
        self.config = config
        self.storage = storage
        self._publish = publish_fn
        self._is_connected = is_connected_fn
        self._clock = clock
        self._wait_fn = wait_fn
        self._on_command_ack = on_command_ack
        self._cmd_validator = load_schema_validator(config.commands.cmd_schema_path)
        self._ack_validator = load_schema_validator(config.commands.ack_schema_path)
        self._lock = threading.Lock()
        self._next_num: int | None = None
        self._pending: dict[str, tuple[threading.Event, list[dict[str, Any]], dict[str, Any]]] = {}
        self._timed_out: dict[str, dict[str, Any]] = {}
        self._timed_out_order: deque[str] = deque(maxlen=max(1, config.commands.late_ack_window))

    def _allocate_id(self) -> str:
        with self._lock:
            if self._next_num is None:
                max_existing = self.storage.max_command_id_num(self.config.commands.id_prefix)
                start = self.config.commands.id_start
                self._next_num = (max_existing + 1) if (max_existing is not None and max_existing >= start) else start
            cmd_id = f"{self.config.commands.id_prefix}{self._next_num}"
            self._next_num += 1
            return cmd_id

    def _authorize(self, cmd_name: str, authorization: str | None, api_key: str | None) -> None:
        cc = self.config.commands
        if not cc.require_auth or cmd_name not in cc.protected_commands:
            return
        provided = _extract_token(authorization, api_key)
        if not provided:
            raise HTTPException(status_code=401, detail="Authentication required for command")
        expected = cc.auth_token or os.environ.get(cc.auth_token_env)
        if not expected or not hmac.compare_digest(provided, expected):
            raise HTTPException(status_code=403, detail="Invalid command credentials")

    def on_ack(self, raw_payload: bytes | str) -> None:
        """Process an incoming MQTT ack (on-time or late after HTTP timeout)."""
        text = raw_payload.decode("utf-8", errors="replace") if isinstance(raw_payload, bytes) else raw_payload
        try:
            ack = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return
        if not isinstance(ack, dict) or list(self._ack_validator.iter_errors(ack)):
            return
        cmd_id = str(ack["id"])

        late_cmd: dict[str, Any] | None = None
        with self._lock:
            entry = self._pending.get(cmd_id)
            if entry is not None:
                ev, holder, _ = entry
                holder.append(ack)
                ev.set()
                return
            late_cmd = self._timed_out.pop(cmd_id, None)

        if late_cmd is not None:
            logger.info("Late ack received for timed-out command %s: ok=%s", cmd_id, ack.get("ok"))
            self.storage.update_command_ack(cmd_id, json.dumps(ack, separators=(",", ":")))
            if self._on_command_ack is not None:
                self._on_command_ack(late_cmd, ack)

    def send_command(
        self,
        body: dict[str, Any],
        *,
        authorization: str | None = None,
        api_key: str | None = None,
    ) -> dict[str, Any]:
        """Authorize, validate body, publish QoS 1 non-retained, retry once on timeout, and store."""
        if not isinstance(body, dict) or "id" in body:
            raise HTTPException(status_code=422, detail="Body must be a command object without id")

        probe = {"id": f"{self.config.commands.id_prefix}0", **body}
        errs = sorted(self._cmd_validator.iter_errors(probe), key=lambda e: list(e.path))
        if errs:
            raise HTTPException(status_code=422, detail=errs[0].message)

        self._authorize(str(body["cmd"]), authorization, api_key)

        if not self._is_connected():
            raise HTTPException(status_code=503, detail="MQTT broker not connected")

        cmd_id = self._allocate_id()
        cmd_payload = {"id": cmd_id, **body}
        payload_json = json.dumps(cmd_payload, separators=(",", ":"))
        event = threading.Event()
        holder: list[dict[str, Any]] = []
        with self._lock:
            self._pending[cmd_id] = (event, holder, cmd_payload)

        ack: dict[str, Any] | None = None
        any_published = False
        try:
            attempts = 1 + max(0, self.config.commands.max_retries)
            for _ in range(attempts):
                if not self._publish(payload_json):
                    continue
                any_published = True
                if self._wait_fn(event, self.config.commands.ack_timeout_s) and holder:
                    ack = holder[0]
                    break
        finally:
            with self._lock:
                self._pending.pop(cmd_id, None)
                if any_published and ack is None:
                    if len(self._timed_out_order) == self._timed_out_order.maxlen:
                        evicted = self._timed_out_order.popleft()
                        self._timed_out.pop(evicted, None)
                    self._timed_out_order.append(cmd_id)
                    self._timed_out[cmd_id] = cmd_payload

        self.storage.enqueue_command(
            float(self._clock()),
            payload_json,
            json.dumps(ack, separators=(",", ":")) if ack is not None else None,
        )
        if ack is not None and self._on_command_ack is not None:
            self._on_command_ack(cmd_payload, ack)

        if not any_published:
            return {"id": cmd_id, "sent": False, "timeout": False, "ack": None}
        return {"id": cmd_id, "sent": True, "timeout": ack is None, "ack": ack}

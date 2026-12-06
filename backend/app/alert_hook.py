"""Non-blocking alert notification hook that triggers only on risk level changes."""

from __future__ import annotations

import importlib
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

from .storage import StorageManager

logger = logging.getLogger("buildpulse.alerts")

NotifyFn = Callable[[str, str, str], dict[str, Any]]


def _stub_notify(level: str, title: str, details: str) -> dict[str, Any]:
    """Fallback stub when Pavan's alerts module is not merged yet."""
    logger.info("ALERT STUB [%s] %s — %s", level, title, details)
    return {
        "telegram": {"ok": None, "detail": "disabled (stub)"},
        "email": {"ok": None, "detail": "disabled (stub)"},
        "sms": {"ok": None, "detail": "disabled (stub)"},
    }


def resolve_notify_fn() -> NotifyFn:
    """Import notify from Pavan's alerts module if present, else use logging stub."""
    for mod_name in ("alerts", "alerts.notify"):
        try:
            mod = importlib.import_module(mod_name)
            fn = getattr(mod, "notify", None)
            if callable(fn):
                return fn
        except ImportError:
            continue
    return _stub_notify


class AlertHook:
    """Calls notify(level, title, details) off-thread on committed level transitions."""

    def __init__(
        self,
        storage: StorageManager,
        notify_fn: NotifyFn | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.storage = storage
        self._notify = notify_fn or resolve_notify_fn()
        self._clock = clock
        self._lock = threading.Lock()
        self._last_level: str | None = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="alert-hook")
        self._futures: list[Future[None]] = []

    def on_risk_result(self, result: dict[str, Any]) -> None:
        """Queue notification if level changed (ignores initial Safe / NO DATA)."""
        level = str(result.get("level", ""))
        with self._lock:
            if level == self._last_level:
                return
            is_initial_quiet = self._last_level is None and level in ("Safe", "NO DATA")
            self._last_level = level
            if is_initial_quiet or level == "NO DATA":
                return

        rules = result.get("rules_fired") or []
        rule_tag = ", ".join(r.get("id", "") for r in rules if r.get("id"))
        risk_val = result.get("risk_index")
        title = f"{level}: {rule_tag}" if rule_tag else f"{level}: risk {risk_val}"
        details = result.get("reason") or (
            f"risk {risk_val}, foundation_risk {bool(result.get('foundation_risk'))}"
        )
        ts = float(self._clock())
        fut = self._executor.submit(self._dispatch, ts, level, title, details)
        with self._lock:
            self._futures = [f for f in self._futures if not f.done()]
            self._futures.append(fut)

    def _dispatch(self, ts: float, level: str, title: str, details: str) -> None:
        try:
            channels = self._notify(level, title, details)
            if not isinstance(channels, dict):
                channels = {"error": {"ok": False, "detail": "invalid notify response"}}
        except Exception as exc:  # noqa: BLE001
            logger.exception("Alert notify failed for %s: %s", level, exc)
            channels = {
                "telegram": {"ok": False, "detail": str(exc)},
                "email": {"ok": False, "detail": str(exc)},
                "sms": {"ok": False, "detail": str(exc)},
            }
        self.storage.enqueue_alert(ts, level, title, channels, details)

    def flush(self, timeout: float = 5.0) -> None:
        """Wait for all queued background notify calls to finish."""
        with self._lock:
            pending = list(self._futures)
        for fut in pending:
            fut.result(timeout=timeout)

    def close(self) -> None:
        """Shut down the background alert worker."""
        self._executor.shutdown(wait=True)

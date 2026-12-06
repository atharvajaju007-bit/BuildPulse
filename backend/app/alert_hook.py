"""Non-blocking alert notification hook with state restore, timeouts, and recovery."""

from __future__ import annotations

import importlib
import logging
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from pathlib import Path
from typing import Any, Callable

from .storage import StorageManager

logger = logging.getLogger("buildpulse.alerts")

NotifyFn = Callable[[str, str, str], dict[str, Any]]
SEVERITY_RANK: dict[str, int] = {"Safe": 0, "Moderate": 1, "High": 2, "Critical": 3, "FAULT": 2}


def _stub_notify(level: str, title: str, details: str) -> dict[str, Any]:
    """Development stub when Pavan's alerts module is not merged or configured."""
    logger.info("ALERT STUB [%s] %s — %s", level, title, details)
    return {
        "telegram": {"ok": None, "detail": "disabled (development stub)"},
        "email": {"ok": None, "detail": "disabled (development stub)"},
        "sms": {"ok": None, "detail": "disabled (development stub)"},
    }


def resolve_notify_with_mode() -> tuple[NotifyFn, str]:
    """Resolve Pavan's alerts.notify if available, reporting ('enabled' | 'stub')."""
    repo_root = Path(__file__).resolve().parents[2]
    if (repo_root / "alerts").is_dir() and str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    for mod_name in ("alerts", "alerts.notify"):
        try:
            mod = importlib.import_module(mod_name)
            fn = getattr(mod, "notify", None)
            if callable(fn):
                return fn, "enabled"
        except ImportError:
            continue
    return _stub_notify, "stub"


def resolve_notify_fn() -> NotifyFn:
    """Import notify from Pavan's alerts module if present, else use development stub."""
    fn, _ = resolve_notify_with_mode()
    return fn


class AlertHook:
    """Calls notify(level, title, details) off-thread on committed level transitions."""

    def __init__(
        self,
        storage: StorageManager,
        notify_fn: NotifyFn | None = None,
        clock: Callable[[], float] = time.time,
        *,
        enabled: bool = True,
        provider_timeout_s: float = 3.0,
        shutdown_wait_s: float = 1.0,
        notify_on_recovery: bool = True,
    ) -> None:
        self.storage = storage
        self._clock = clock
        self.enabled = enabled
        self.provider_timeout_s = float(provider_timeout_s)
        self.shutdown_wait_s = float(shutdown_wait_s)
        self.notify_on_recovery = bool(notify_on_recovery)
        if not enabled:
            self._notify = _stub_notify
            self.mode = "disabled"
        elif notify_fn is not None:
            self._notify = notify_fn
            self.mode = "enabled" if notify_fn is not _stub_notify else "stub"
        else:
            self._notify, self.mode = resolve_notify_with_mode()

        self._base_mode = self.mode
        self._last_error: str | None = None
        self._lock = threading.Lock()
        self._last_level: str | None = None
        self._restored = False
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="alert-hook")
        self._provider_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="alert-provider")
        self._futures: list[Future[None]] = []
        logger.info("AlertHook initialized (mode=%s, timeout=%.1fs)", self.mode, self.provider_timeout_s)

    def _ensure_restored_locked(self) -> None:
        if not self._restored:
            self._restored = True
            persisted = self.storage.latest_alert_level()
            if persisted is not None:
                self._last_level = persisted

    def status_report(self) -> dict[str, Any]:
        """Report whether alerts are enabled, disabled, stub, or failing."""
        return {"mode": self.mode, "base_mode": self._base_mode, "last_error": self._last_error}

    def on_risk_result(self, result: dict[str, Any]) -> None:
        """Queue notification on severity increase, FAULT, or recovery/downgrade (never duplicates)."""
        if not self.enabled:
            return
        level = str(result.get("level", ""))
        with self._lock:
            self._ensure_restored_locked()
            prev = self._last_level
            if level == prev:
                return
            is_initial_quiet = prev is None and level in ("Safe", "NO DATA")
            if level == "NO DATA":
                self._last_level = level
                return
            is_recovery = prev in ("Moderate", "High", "Critical", "FAULT") and level == "Safe"
            is_downgrade = (
                prev in SEVERITY_RANK and level in SEVERITY_RANK
                and SEVERITY_RANK[level] < SEVERITY_RANK[prev]
            )
            self._last_level = level
            if is_initial_quiet:
                return
            if (is_recovery or is_downgrade) and not self.notify_on_recovery:
                return

        rules = result.get("rules_fired") or []
        rule_tag = ", ".join(r.get("id", "") for r in rules if r.get("id"))
        risk_val = result.get("risk_index")
        if is_recovery:
            title = f"Recovered to {level}"
        elif is_downgrade:
            title = f"Downgraded to {level}: risk {risk_val}"
        else:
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
        call_fut = self._provider_pool.submit(self._notify, level, title, details)
        try:
            channels = call_fut.result(timeout=self.provider_timeout_s)
            if not isinstance(channels, dict):
                raise ValueError("notify returned non-dict channel map")
            non_disabled = [v for v in channels.values() if isinstance(v, dict) and v.get("ok") is not None]
            failures = [
                f"{name}: {v.get('detail')}"
                for name, v in channels.items()
                if isinstance(v, dict)
                and v.get("ok") is False
                and "cooldown" not in str(v.get("detail", "")).lower()
                and "skipped" not in str(v.get("detail", "")).lower()
            ]
            if non_disabled and failures and not any(v.get("ok") is True for v in non_disabled):
                self._last_error = "; ".join(failures)
                self.mode = "failing"
            else:
                self._last_error = None
                self.mode = self._base_mode
        except FuturesTimeoutError:
            call_fut.cancel()
            msg = f"provider timeout after {self.provider_timeout_s}s"
            logger.warning("Alert notify timed out for %s: %s", level, msg)
            self._last_error = msg
            self.mode = "failing"
            channels = {
                "telegram": {"ok": False, "detail": msg},
                "email": {"ok": False, "detail": msg},
                "sms": {"ok": False, "detail": msg},
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("Alert notify failed for %s: %s", level, exc)
            self._last_error = str(exc)
            self.mode = "failing"
            channels = {
                "telegram": {"ok": False, "detail": str(exc)},
                "email": {"ok": False, "detail": str(exc)},
                "sms": {"ok": False, "detail": str(exc)},
            }
        self.storage.enqueue_alert(ts, level, title, channels, details)

    def flush(self, timeout: float = 5.0) -> None:
        """Wait for currently queued background notify calls to finish."""
        with self._lock:
            pending = list(self._futures)
        for fut in pending:
            fut.result(timeout=timeout)

    def close(self) -> None:
        """Shut down workers without letting an alert backlog stall app shutdown."""
        deadline = time.monotonic() + self.shutdown_wait_s
        with self._lock:
            pending = list(self._futures)
        for fut in pending:
            rem = max(0.0, deadline - time.monotonic())
            try:
                fut.result(timeout=rem)
            except Exception:  # noqa: BLE001
                break
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._provider_pool.shutdown(wait=False, cancel_futures=True)

"""Offline unit tests for alerts/notify.py (dry-run and fake failures only)."""

from alerts import notify as notify_mod


def test_notify_disabled_channel_is_null_and_failures_isolate() -> None:
    """Disabled sms returns ok=None; one failing channel does not block others."""
    notify_mod.reset_cooldown()

    def fail_telegram() -> None:
        raise TimeoutError("secret-token-must-not-leak")

    res = notify_mod.notify(
        level="high",
        title="Test High",
        details="Unit test",
        dry_run=True,
        channel_overrides={"telegram": fail_telegram},
        now_fn=lambda: 100.0,
    )
    assert res["telegram"] == {"ok": False, "detail": "TimeoutError"}
    assert res["email"] == {"ok": True, "detail": "dry_run"}
    assert res["sms"] == {"ok": None, "detail": "disabled"}


def test_notify_cooldown_blocks_same_level_and_allows_escalation() -> None:
    """Cooldown skips repeated Moderate alerts, allows High escalation and Critical."""
    notify_mod.reset_cooldown()
    now = {"t": 1000.0}

    first = notify_mod.notify("moderate", "M1", "d1", dry_run=True, now_fn=lambda: now["t"])
    assert first["telegram"]["ok"] is True

    now["t"] = 1010.0
    skipped = notify_mod.notify("moderate", "M2", "d2", dry_run=True, now_fn=lambda: now["t"])
    assert skipped["telegram"]["ok"] is False
    assert "skipped for cooldown" in skipped["telegram"]["detail"]
    assert skipped["sms"] == {"ok": None, "detail": "disabled"}

    escalated = notify_mod.notify("high", "H1", "d3", dry_run=True, now_fn=lambda: now["t"])
    assert escalated["telegram"]["ok"] is True

    crit = notify_mod.notify("critical", "C1", "d4", dry_run=True, now_fn=lambda: now["t"])
    assert crit["telegram"]["ok"] is True

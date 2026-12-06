"""BuildPulse FF-180 Alert Notifier.

Sends alert messages to Telegram, Email (Gmail STARTTLS), and optional SMS
(Twilio) using settings from alerts/alerts_config.yaml and secrets from .env.
"""

import importlib.util
import os
import smtplib
import time
from email.message import EmailMessage
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv


DEFAULT_CONFIG_PATH = Path(__file__).with_name("alerts_config.yaml")

# Severity order used to decide whether a new alert is an escalation.
LEVEL_ORDER = {
    "safe": 0,
    "moderate": 1,
    "high": 2,
    "fault": 2,
    "critical": 3,
}

# Store the last sent alert in memory for cooldown checks.
_COOLDOWN_STATE: dict[str, object] = {
    "last_time": None,
    "last_level": None,
}


def reset_cooldown() -> None:
    """Clear the remembered cooldown state (handy for tests)."""
    _COOLDOWN_STATE["last_time"] = None
    _COOLDOWN_STATE["last_level"] = None


def load_alerts_config(config_path: Path = DEFAULT_CONFIG_PATH) -> dict:
    """Read channel switches, cooldown, and message templates from YAML."""
    with config_path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _normalize_level(level: str) -> str:
    """Standardize alert level capitalization for display."""
    cleaned = level.strip().lower()
    if cleaned == "fault":
        return "FAULT"
    if cleaned in ("safe", "moderate", "high", "critical"):
        return cleaned.capitalize()
    return level.strip()


def _should_skip_cooldown(level_key: str, cooldown_s: float, now: float) -> str | None:
    """Return a reason string if cooldown blocks this alert, or None to send it."""
    # Critical alerts are always urgent, so never skip them.
    if level_key == "critical":
        return None

    last_time = _COOLDOWN_STATE["last_time"]
    last_level = _COOLDOWN_STATE["last_level"]
    if last_time is None or last_level is None:
        return None

    elapsed = now - float(last_time)
    if elapsed >= cooldown_s:
        return None

    # Allow an escalation (for example Moderate -> High) even during cooldown.
    current_rank = LEVEL_ORDER.get(level_key, 1)
    previous_rank = LEVEL_ORDER.get(str(last_level), 1)
    if current_rank > previous_rank:
        return None

    remaining = max(0.0, cooldown_s - elapsed)
    return f"cooldown active ({remaining:.0f}s remaining, last={last_level})"


def _send_telegram(subject: str, body: str, timeout_s: float) -> None:
    """Send a message using the Telegram Bot API sendMessage endpoint."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise ValueError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID in .env")

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    response = requests.post(
        url,
        json={"chat_id": chat_id, "text": f"{subject}\n\n{body}"},
        timeout=timeout_s,
    )
    response.raise_for_status()


def _send_email(subject: str, body: str, email_cfg: dict, timeout_s: float) -> None:
    """Send an email over Gmail SMTP port 587 using STARTTLS."""
    sender = os.getenv("EMAIL_ADDRESS", "").strip()
    # Remove all whitespace in case the 16-char Gmail App Password was pasted with spaces.
    app_password = "".join(os.getenv("EMAIL_APP_PASSWORD", "").split())
    recipient = os.getenv("EMAIL_TO", "").strip()
    if not sender or not app_password or not recipient:
        raise ValueError("Missing EMAIL_ADDRESS, EMAIL_APP_PASSWORD, or EMAIL_TO in .env")

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)

    host = email_cfg.get("smtp_host", "smtp.gmail.com")
    port = int(email_cfg.get("smtp_port", 587))
    with smtplib.SMTP(host, port, timeout=timeout_s) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(sender, app_password)
        smtp.send_message(msg)


def _send_sms(subject: str, body: str, timeout_s: float) -> None:
    """Optional Twilio SMS sender; runs only if enabled and twilio is installed."""
    if importlib.util.find_spec("twilio") is None:
        raise RuntimeError("twilio package is not installed")

    from twilio.rest import Client  # imported only when SMS is enabled

    sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    from_num = os.getenv("TWILIO_FROM", "").strip()
    to_num = os.getenv("TWILIO_TO", "").strip()
    if not (sid and token and from_num and to_num):
        raise ValueError("Missing TWILIO_* environment variables in .env")

    client = Client(sid, token)
    client.http_client.timeout = timeout_s
    client.messages.create(body=f"{subject} - {body}", from_=from_num, to=to_num)


CHANNEL_NAMES = ("telegram", "email", "sms")


def _run_channel_with_retry(send_fn, retries: int) -> dict:
    """Call one channel sender and retry once if it fails (never leaks secrets)."""
    last_error_type = "UnknownError"
    for _ in range(1 + retries):
        start = time.monotonic()
        try:
            send_fn()
            elapsed = time.monotonic() - start
            return {"ok": True, "detail": f"sent in {elapsed:.1f} s"}
        except Exception as exc:  # noqa: BLE001 - isolate error and keep only type name
            last_error_type = type(exc).__name__
    return {"ok": False, "detail": last_error_type}


def notify(
    level: str,
    title: str,
    details: str,
    dry_run: bool = False,
    config_path: Path = DEFAULT_CONFIG_PATH,
    channel_overrides: dict | None = None,
    now_fn=time.monotonic,
) -> dict:
    """Send an alert to telegram, email, and sms returning {channel: {ok, detail}}."""
    load_dotenv()
    cfg = load_alerts_config(config_path)
    cooldown_s = float(cfg.get("cooldown_s", 120))
    timeout_s = float(cfg.get("timeout_s", 5))
    retries = int(cfg.get("retries", 1))

    display_level = _normalize_level(level)
    level_key = display_level.lower()
    now = now_fn()
    channels_cfg = cfg.get("channels", {})

    skip_reason = _should_skip_cooldown(level_key, cooldown_s, now)
    if skip_reason is not None:
        print(f"[cooldown] Skipped {display_level} alert: {skip_reason}", flush=True)
        return {
            ch: (
                {"ok": False, "detail": f"skipped for cooldown ({skip_reason})"}
                if channels_cfg.get(ch, {}).get("enabled", False)
                else {"ok": None, "detail": "disabled"}
            )
            for ch in CHANNEL_NAMES
        }

    templates = cfg.get("templates", {})
    subject = templates.get("subject", "[BuildPulse {level}] {title}").format(
        level=display_level, title=title, details=details
    )
    body = templates.get("body", "{title}\n{details}").format(
        level=display_level, title=title, details=details
    ).strip()

    overrides = channel_overrides or {}
    email_cfg = channels_cfg.get("email", {})
    sender_map = {
        "telegram": overrides.get("telegram") or (lambda: _send_telegram(subject, body, timeout_s)),
        "email": overrides.get("email") or (lambda: _send_email(subject, body, email_cfg, timeout_s)),
        "sms": overrides.get("sms") or (lambda: _send_sms(subject, body, timeout_s)),
    }

    results: dict[str, dict] = {}
    for name in CHANNEL_NAMES:
        if not channels_cfg.get(name, {}).get("enabled", False):
            # Disabled channels use ok=None (JSON null) matching contract/api.md.
            results[name] = {"ok": None, "detail": "disabled"}
            continue
        if dry_run:
            print(f"[dry-run:{name}] Subject: {subject}", flush=True)
            print(f"[dry-run:{name}] Body:\n{body}\n", flush=True)
            if name in overrides:
                # Allow dry-run tests to simulate a single channel failure cleanly.
                results[name] = _run_channel_with_retry(sender_map[name], retries=retries)
            else:
                results[name] = {"ok": True, "detail": "dry_run"}
        else:
            results[name] = _run_channel_with_retry(sender_map[name], retries=retries)

    # Remember this alert for cooldown only if at least one channel actually succeeded.
    if any(res.get("ok") is True for res in results.values()):
        _COOLDOWN_STATE["last_time"] = now
        _COOLDOWN_STATE["last_level"] = level_key

    return results

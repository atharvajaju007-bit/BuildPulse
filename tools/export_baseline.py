"""BuildPulse FF-180 Active Baseline Exporter.

Queries GET /api/baseline from a running BuildPulse backend and saves it next
to a session file as <session_stem>_baseline.json. If the backend or active
baseline is unavailable, writes nothing and prints that no baseline exists.
"""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def fetch_active_baseline(base_url: str, timeout_s: float = 3.0) -> dict[str, Any] | None:
    """Fetch GET <base_url>/api/baseline, returning dict on 200 OK else None."""
    url = base_url.rstrip("/") + "/api/baseline"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            payload = resp.read().decode("utf-8")
            data = json.loads(payload)
            return data if isinstance(data, dict) else None
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None


def export_baseline_for_session(
    session_path: Path,
    base_url: str = "http://localhost:8000",
    timeout_s: float = 3.0,
) -> Path | None:
    """Save active baseline as <session_stem>_baseline.json if available; else write nothing."""
    baseline = fetch_active_baseline(base_url=base_url, timeout_s=timeout_s)
    if baseline is None:
        print("No active baseline exists (backend or GET /api/baseline unavailable); wrote nothing.")
        return None

    out_path = session_path.with_name(f"{session_path.stem}_baseline.json")
    out_path.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
    print(f"Saved active baseline to {out_path}")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export active backend baseline next to a session file")
    parser.add_argument("session", type=Path, help="Session CSV path (or stem path) to save <stem>_baseline.json next to")
    parser.add_argument("--url", default="http://localhost:8000", help="Backend base URL")
    parser.add_argument("--timeout", type=float, default=3.0, help="HTTP request timeout in seconds")
    args = parser.parse_args(argv)

    out = export_baseline_for_session(args.session, base_url=args.url, timeout_s=args.timeout)
    return 0 if out is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())

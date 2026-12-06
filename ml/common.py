"""Shared helpers for ML evaluation, repeatability, and soak scripts."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CLASSES = ("Safe", "Moderate", "High", "Critical")
ALERT_CLASSES = ("Moderate", "High", "Critical")


def current_git_commit() -> str:
    """Return short git HEAD commit SHA or 'unknown'."""
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(REPO_ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def write_accuracy_snippet(
    out_path: Path | None,
    scenario: str,
    runs: int,
    summary_line: str,
    details: str,
    *,
    is_simulator: bool = False,
) -> str:
    """Format and optionally write a markdown block ready to paste into docs/accuracy_log.md."""
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    commit = current_git_commit()
    tag = " *(pipeline test only, not an accuracy result)*" if is_simulator else ""
    block = (
        f"### {date_str} — {scenario}{tag}\n"
        f"- **Commit:** `{commit}` | **Runs:** {runs} | **Summary:** {summary_line}\n"
        f"{details}\n"
    )
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(block, encoding="utf-8")
    return block

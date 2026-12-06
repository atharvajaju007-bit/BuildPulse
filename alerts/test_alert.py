"""CLI helper to test BuildPulse FF-180 alert notifications."""

import argparse
import json
import sys
from pathlib import Path

# Make sure imports work whether run as `python alerts/test_alert.py` or `-m`.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from alerts.notify import notify  # noqa: E402


def parse_args() -> argparse.Namespace:
    """Parse command-line options for the alert test script."""
    parser = argparse.ArgumentParser(description="Send a BuildPulse test alert")
    parser.add_argument(
        "--level",
        required=True,
        choices=["moderate", "high", "critical", "fault", "Moderate", "High", "Critical", "FAULT"],
        help="Alert level to test",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the alert message without sending over the network",
    )
    parser.add_argument(
        "--title",
        default="Test Alert from BuildPulse",
        help="Short alert title",
    )
    parser.add_argument(
        "--details",
        default="Simulated test alert triggered by test_alert.py.",
        help="Detailed alert text",
    )
    return parser.parse_args()


def main() -> int:
    """Trigger one alert and print the per-channel result JSON."""
    args = parse_args()
    result = notify(
        level=args.level,
        title=args.title,
        details=args.details,
        dry_run=args.dry_run,
    )
    print("Result:", json.dumps(result, indent=2))
    ok_any = any(v.get("ok") for v in result.values() if isinstance(v, dict))
    cooldown_skipped = any(
        "cooldown" in str(v.get("detail", ""))
        for v in result.values()
        if isinstance(v, dict)
    )
    return 0 if (ok_any or cooldown_skipped) else 1


if __name__ == "__main__":
    raise SystemExit(main())

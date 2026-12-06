"""Repeatability check: replay one scenario N times and verify identical level sequences."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.common import write_accuracy_snippet
from backend.app.config import load_config
from backend.app.replay import replay_csv


def check_repeatability(
    csv_path: Path,
    runs: int = 10,
    baseline: dict | None = None,
) -> dict:
    """Replay csv_path `runs` times on isolated temp DBs and compare level sequences."""
    cfg = load_config()
    sequences: list[list[str]] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        for i in range(runs):
            run_cfg = replace(cfg, db_path=Path(tmpdir) / f"rep_{i}.db")
            timeline = replay_csv(csv_path, run_cfg, baseline=baseline)
            sequences.append([str(item["level"]) for item in timeline])

    ref = sequences[0] if sequences else []
    matches = sum(1 for seq in sequences if seq == ref)
    return {
        "scenario": csv_path.stem,
        "runs": runs,
        "matching_runs": matches,
        "passed": matches == runs and runs > 0,
        "length": len(ref),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Verify replay determinism over N runs (target: N/N identical)")
    ap.add_argument("csv_path", type=Path, help="Session CSV file to replay")
    ap.add_argument("--runs", type=int, default=10, help="Number of repetitions (default 10)")
    ap.add_argument("--baseline-json", type=Path, default=None, help="Optional baseline JSON file")
    ap.add_argument("--simulator", action="store_true", help="Mark output as pipeline test only, not accuracy")
    ap.add_argument("--out", type=Path, default=None, help="Optional markdown snippet output path")
    args = ap.parse_args()

    base = json.loads(args.baseline_json.read_text(encoding="utf-8")) if args.baseline_json else None
    res = check_repeatability(args.csv_path, runs=args.runs, baseline=base)
    status = "PASS" if res["passed"] else "FAIL"
    summary = f"{status}: {res['matching_runs']}/{res['runs']} identical sequences ({res['length']} packets)"
    block = write_accuracy_snippet(
        args.out, args.csv_path.stem, args.runs, summary,
        f"- Identical level sequences: {res['matching_runs']} of {res['runs']}",
        is_simulator=args.simulator,
    )
    print(block)
    if not res["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

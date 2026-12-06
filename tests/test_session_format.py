"""Check that docs/session_format.md matches the exact CSV header written by tools/logger.py."""

import csv
import importlib.util
import json
import os
import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
DOC_PATH = REPO_ROOT / "docs" / "session_format.md"
DEFAULT_LOGGER_PATH = REPO_ROOT / "tools" / "logger.py"


def parse_doc_columns(doc_path: Path) -> list[str]:
    """Read the column names in order from the CSV Columns table in docs/session_format.md."""
    columns = []
    in_table = False
    for line in doc_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped == "## CSV Columns":
            in_table = True
            continue
        if in_table and stripped.startswith("## "):
            break
        if in_table and stripped.startswith("| `"):
            match = re.match(r"^\|\s*`([^`]+)`\s*\|", stripped)
            if match:
                columns.append(match.group(1))
    return columns


def load_logger_module(logger_path: Path):
    """Load tools/logger.py from disk (or a scratch copy before feature/logger merges)."""
    if not logger_path.exists():
        raise FileNotFoundError(
            f"Missing {logger_path}. Merge the feature/logger PR first or set SESSION_FORMAT_LOGGER_PATH."
        )
    spec = importlib.util.spec_from_file_location("buildpulse_logger", logger_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_session_format_matches_logger_header(tmp_path: Path) -> None:
    """Verify docs/session_format.md lists the exact CSV columns and order written by logger.py."""
    doc_columns = parse_doc_columns(DOC_PATH)
    assert len(doc_columns) > 0, "Could not find any columns in docs/session_format.md"

    # Default to tools/logger.py in the repo; allow an optional non-empty env override.
    override = os.environ.get("SESSION_FORMAT_LOGGER_PATH", "").strip()
    logger_path = Path(override) if override else DEFAULT_LOGGER_PATH
    logger_mod = load_logger_module(logger_path)

    # Write a real 1-row CSV using SessionLogger and read back its exact header row.
    csv_path = tmp_path / "sample.csv"
    session = logger_mod.SessionLogger(csv_path=csv_path, session_id="test", initial_label="unlabeled")
    sample_packet = {
        "schema_version": 1,
        "node_id": "pillar1",
        "seq": 1,
        "ts": 1796432000,
        "uptime_ms": 1000,
        "rain_raw": 3100,
        "soil_raw": 2400,
        "water_raw": 0,
        "mq2_raw": 1500,
        "temp_c": 28.4,
        "humidity": 55.2,
        "tilt_x_deg": None,
        "tilt_y_deg": None,
        "vib_g": None,
        "piezo_peak": None,
        "piezo_bursts": None,
        "ok": {
            "rain": True,
            "soil": True,
            "water": True,
            "mq2": True,
            "dht": True,
            "mpu": False,
            "piezo": False,
        },
        "mode": "normal",
        "local_alert": False,
        "fw": "0.1.0",
    }
    assert session.process_line(json.dumps(sample_packet)) is True
    session.close()

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        csv_header = next(csv.reader(handle))

    assert doc_columns == csv_header, (
        f"Mismatch between docs/session_format.md ({len(doc_columns)} cols) "
        f"and logger.py ({len(csv_header)} cols)"
    )

"""Pytest suite that checks every example JSON file against contract/schema.json."""

import json
from pathlib import Path

import jsonschema
import pytest


# Always find files relative to the repo root so pytest works from any folder.
REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "contract" / "schema.json"
EXAMPLES_DIR = REPO_ROOT / "contract" / "examples"

EXAMPLE_FILES = sorted(EXAMPLES_DIR.glob("*.json"))


@pytest.fixture(scope="module")
def telemetry_schema() -> dict:
    """Load the official BuildPulse telemetry JSON schema once for all tests."""
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("example_path", EXAMPLE_FILES, ids=lambda p: p.name)
def test_example_matches_schema(example_path: Path, telemetry_schema: dict) -> None:
    """Verify one example JSON file passes jsonschema validation."""
    packet = json.loads(example_path.read_text(encoding="utf-8"))
    jsonschema.validate(instance=packet, schema=telemetry_schema)

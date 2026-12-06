"""Tests for dashboard/app.py using Streamlit AppTest (MOCK=1) and live API checks."""

import json
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import app as dash_app


REPO_ROOT = Path(__file__).resolve().parent.parent
APP_PATH = str(REPO_ROOT / "dashboard" / "app.py")


def _extract_banner_level(at: AppTest) -> str:
    """Read the large banner level text from the rendered markdown block."""
    for block in at.markdown:
        if "Risk Index:" in block.value:
            match = re.search(r"font-weight:700[^>]*>([^<]+)</div>", block.value)
            if match:
                return match.group(1).strip()
    return ""


@pytest.mark.parametrize(
    ("mock_state", "expected_level"),
    [
        ("latest", "Safe"),
        ("latest_critical", "Critical"),
        ("latest_fault", "FAULT"),
        ("latest_no_data", "NO DATA"),
    ],
)
def test_mock_states_render_expected_banner_without_errors(
    monkeypatch: pytest.MonkeyPatch, mock_state: str, expected_level: str
) -> None:
    """All 4 mock states run cleanly and show the exact expected level banner."""
    monkeypatch.setenv("MOCK", "1")
    at = AppTest.from_file(APP_PATH).run(timeout=15)
    assert not at.exception

    at.sidebar.selectbox[0].set_value(mock_state).run(timeout=15)
    assert not at.exception

    banner_level = _extract_banner_level(at)
    assert banner_level == expected_level
    if expected_level in ("FAULT", "NO DATA"):
        assert "Safe" not in banner_level
        for block in at.markdown:
            if "Risk Index:" in block.value:
                assert "Safe" not in block.value


def test_stale_or_null_age_always_resolves_to_no_data() -> None:
    """last_packet_age_s of null or > 10 must show NO DATA, never Safe."""
    assert dash_app.resolve_banner_level({"level": "Safe", "node_online": True, "last_packet_age_s": None}) == "NO DATA"
    assert dash_app.resolve_banner_level({"level": "Safe", "node_online": True, "last_packet_age_s": 10.1}) == "NO DATA"
    assert dash_app.resolve_banner_level({"level": "Safe", "node_online": False, "last_packet_age_s": 1.0}) == "NO DATA"


def test_ok_false_sensor_hides_numeric_value() -> None:
    """When ok.<sensor> is False, the card must hide any numeric value present."""
    def _run_cards():
        import json
        from pathlib import Path
        from dashboard import app as dash_app

        latest_path = Path("contract") / "api_examples" / "latest.json"
        sample = json.loads(latest_path.read_text(encoding="utf-8"))
        sample["packet"]["rain_raw"] = 2999
        sample["packet"]["ok"]["rain"] = False
        sample["sensor_health"]["rain"] = "fault"
        dash_app.render_sensor_cards(sample, {})

    at = AppTest.from_function(_run_cards).run(timeout=15)
    assert not at.exception
    card_html = "\n".join(el.value for el in at.markdown)
    assert "2999 ADC" not in card_html
    assert "not fitted or failed" in card_html


def test_rebaseline_requires_exact_confirm_and_laser_preview(monkeypatch: pytest.MonkeyPatch) -> None:
    """Re-baseline stays disabled without CONFIRM, and laser preview sends bool value."""
    monkeypatch.setenv("MOCK", "1")
    at = AppTest.from_file(APP_PATH).run(timeout=15)
    assert not at.exception

    rebaseline_btn = next(btn for btn in at.button if btn.key == "btn_rebaseline")
    assert rebaseline_btn.disabled is True

    confirm_input = next(box for box in at.text_input if box.key == "confirm_rebaseline_text")
    confirm_input.set_value("confirm").run(timeout=15)
    assert next(btn for btn in at.button if btn.key == "btn_rebaseline").disabled is True

    confirm_input = next(box for box in at.text_input if box.key == "confirm_rebaseline_text")
    confirm_input.set_value("CONFIRM").run(timeout=15)
    assert next(btn for btn in at.button if btn.key == "btn_rebaseline").disabled is False

    # Laser toggle On -> {"cmd": "laser", "value": True}, Off -> False.
    laser_radio = next(r for r in at.radio if r.key == "laser_state")
    laser_radio.set_value("On").run(timeout=15)
    next(btn for btn in at.button if btn.key == "btn_laser").click().run(timeout=15)
    assert json.loads(at.json[0].value) == {"cmd": "laser", "value": True}

    laser_radio = next(r for r in at.radio if r.key == "laser_state")
    laser_radio.set_value("Off").run(timeout=15)
    next(btn for btn in at.button if btn.key == "btn_laser").click().run(timeout=15)
    assert json.loads(at.json[0].value) == {"cmd": "laser", "value": False}


def test_live_fetch_handles_baseline_404_and_sends_cmd_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live mode tolerates 404 on /api/baseline and attaches X-API-Key when configured."""
    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self) -> dict:
            return self._payload

    def fake_get(url: str, timeout: int = 5):
        if url.endswith("/api/baseline"):
            return _FakeResp(404, {"detail": "No stable baseline available"})
        return _FakeResp(200, {"alerts": [], "points": [], "contributions": [], "rules_fired": [], "level": "NO DATA"})

    monkeypatch.setattr(dash_app.requests, "get", fake_get)
    data, err = dash_app.fetch_dashboard_data(False, "http://localhost:8000", "latest")
    assert err is None
    assert data["baseline"] == {}

    sent_headers = {}

    def fake_post(url: str, json: dict, headers=None, timeout: int = 7):
        sent_headers["headers"] = headers
        return _FakeResp(200, {"id": "c-101", "sent": True, "timeout": False, "ack": {"ok": True, "detail": "ok"}})

    monkeypatch.setenv("BUILDPULSE_CMD_TOKEN", "test-only-placeholder")
    monkeypatch.setattr(dash_app.requests, "post", fake_post)
    monkeypatch.setattr(dash_app.st, "success", lambda *a, **kw: None)
    monkeypatch.setattr(dash_app.st, "json", lambda *a, **kw: None)
    dash_app.handle_command(False, "http://localhost:8000", {"cmd": "laser", "value": True})
    assert sent_headers["headers"] == {"X-API-Key": "test-only-placeholder"}

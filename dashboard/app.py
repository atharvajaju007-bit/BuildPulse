"""BuildPulse FF-180 Streamlit Dashboard.

Runs in MOCK mode (reading contract/api_examples/*.json) when MOCK=1 or
API_URL is unset, or in LIVE mode calling the backend REST API.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
from dotenv import load_dotenv


REPO_ROOT = Path(__file__).resolve().parent.parent
API_EXAMPLES_DIR = REPO_ROOT / "contract" / "api_examples"

# Mapping from the sidebar picker to matching example JSON files.
MOCK_STATE_FILES = {
    "latest": {
        "latest": "latest.json",
        "history": "history.json",
        "explain": "explain.json",
    },
    "latest_critical": {
        "latest": "latest_critical.json",
        "history": "history_critical.json",
        "explain": "explain_critical.json",
    },
    "latest_fault": {
        "latest": "latest_fault.json",
        "history": "history.json",
        "explain": "explain.json",
    },
    "latest_no_data": {
        "latest": "latest_no_data.json",
        "history": "history.json",
        "explain": "explain.json",
    },
}

# Plain banner colors for each BuildPulse risk/health level.
LEVEL_STYLES = {
    "Safe": {"bg": "#2e7d32", "fg": "#ffffff"},
    "Moderate": {"bg": "#f9a825", "fg": "#111111"},
    "High": {"bg": "#ef6c00", "fg": "#ffffff"},
    "Critical": {"bg": "#c62828", "fg": "#ffffff"},
    "FAULT": {"bg": "#4a148c", "fg": "#ffffff"},
    "NO DATA": {"bg": "#616161", "fg": "#ffffff"},
}

HEALTH_DOT_COLORS = {
    "ok": "#2e7d32",
    "not_fitted": "#757575",
}


def get_runtime_mode() -> tuple[bool, str]:
    """Read MOCK and API_URL from .env / environment without printing secrets."""
    load_dotenv(REPO_ROOT / ".env")
    mock_flag = os.getenv("MOCK", "").strip()
    api_url = os.getenv("API_URL", "").strip().rstrip("/")
    is_mock = (mock_flag == "1") or (not api_url)
    return is_mock, api_url


def resolve_banner_level(latest: dict) -> str:
    """Enforce NO DATA and FAULT safety rules so Safe is never shown wrongly."""
    age_s = latest.get("last_packet_age_s")
    node_online = latest.get("node_online")
    raw_level = str(latest.get("level") or "NO DATA")

    # Stale or offline nodes must always show NO DATA (never Safe).
    if raw_level == "NO DATA" or node_online is False or (age_s is not None and age_s > 10):
        return "NO DATA"
    if raw_level == "FAULT":
        return "FAULT"
    return raw_level


def format_sensor_value(value: object, unit: str) -> str:
    """Show 'not fitted or failed' when null instead of 0."""
    if value is None:
        return "not fitted or failed"
    return f"{value} {unit}".strip()


def format_epoch(ts: object) -> str:
    """Turn a UTC epoch second timestamp into a readable HH:MM:SS string."""
    if ts is None:
        return "N/A"
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _load_json_file(path: Path) -> dict:
    """Read one JSON file cleanly, raising a clear error if missing or broken."""
    if not path.exists():
        raise FileNotFoundError(f"Missing mock file: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def fetch_dashboard_data(is_mock: bool, api_url: str, mock_key: str) -> tuple[dict, str | None]:
    """Fetch latest, history, explain, alerts, and baseline from mock files or live API."""
    if is_mock:
        files = MOCK_STATE_FILES[mock_key]
        try:
            data = {
                "latest": _load_json_file(API_EXAMPLES_DIR / files["latest"]),
                "history": _load_json_file(API_EXAMPLES_DIR / files["history"]),
                "explain": _load_json_file(API_EXAMPLES_DIR / files["explain"]),
                "alerts": _load_json_file(API_EXAMPLES_DIR / "alerts.json"),
                "baseline": _load_json_file(API_EXAMPLES_DIR / "baseline.json"),
            }
            return data, None
        except (OSError, json.JSONDecodeError) as exc:
            return {}, f"Could not load mock JSON data: {exc}"

    endpoints = {
        "latest": f"{api_url}/api/latest",
        "history": f"{api_url}/api/history?minutes=30",
        "explain": f"{api_url}/api/explain",
        "alerts": f"{api_url}/api/alerts?limit=50",
        "baseline": f"{api_url}/api/baseline",
    }
    data = {}
    for key, url in endpoints.items():
        try:
            resp = requests.get(url, timeout=5)
            resp.raise_for_status()
            data[key] = resp.json()
        except (requests.RequestException, ValueError) as exc:
            return {}, f"API error calling {url}: {exc}"
    return data, None


def render_banner(latest: dict, baseline_data: dict) -> None:
    """Render the top status banner with level color, risk index, confidence, and baseline age."""
    level = resolve_banner_level(latest)
    style = LEVEL_STYLES.get(level, LEVEL_STYLES["NO DATA"])

    risk = latest.get("risk_index")
    risk_text = "N/A" if (risk is None or level in ("NO DATA", "FAULT")) else f"{risk:.2f}"
    confidence = latest.get("confidence")
    conf_text = "N/A" if confidence is None else f"{confidence * 100:.0f}%"

    latest_base = latest.get("baseline") or {}
    base_age = latest_base.get("age_s", baseline_data.get("age_s"))
    base_age_text = "N/A" if base_age is None else f"{float(base_age):.1f} s"
    reason = latest.get("reason")
    reason_line = f"<div style='margin-top:6px;font-size:14px;'>Reason: {reason}</div>" if reason else ""

    st.markdown(
        f"""
        <div style="background-color:{style['bg']};color:{style['fg']};padding:18px 22px;
                    border-radius:8px;margin-bottom:14px;">
            <div style="font-size:32px;font-weight:700;line-height:1.1;">{level}</div>
            <div style="margin-top:8px;font-size:16px;">
                <strong>Risk Index:</strong> {risk_text} &nbsp;|&nbsp;
                <strong>Confidence:</strong> {conf_text} &nbsp;|&nbsp;
                <strong>Baseline Age:</strong> {base_age_text}
            </div>
            {reason_line}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_node_status(latest: dict, baseline_data: dict) -> None:
    """Show whether the ESP32 node is online, last packet age, and active mode."""
    st.subheader("Node Status")
    online = latest.get("node_online")
    age_s = latest.get("last_packet_age_s")
    packet = latest.get("packet") or {}
    base_info = latest.get("baseline") or baseline_data or {}

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Node State", "Online" if online else "Offline")
    c2.metric("Last Packet Age", "N/A" if age_s is None else f"{age_s:.1f} s")
    c3.metric("Device Mode", str(packet.get("mode", "N/A")))
    c4.metric("Baseline Stable", str(base_info.get("stable", "N/A")))


def render_sensor_cards(latest: dict, history: dict) -> None:
    """Display one card per sensor with value, unit, health dot, and small trend chart."""
    st.subheader("Sensors")
    health = latest.get("sensor_health") or {}
    packet = latest.get("packet") or {}
    vision = latest.get("vision") or {}
    points = history.get("points") or []
    hist_df = pd.DataFrame(points) if points else pd.DataFrame()
    if not hist_df.empty and "t" in hist_df.columns:
        hist_df["time"] = pd.to_datetime(hist_df["t"], unit="s", utc=True)
        hist_df = hist_df.set_index("time")

    # Sensor definitions mapped directly from contract/api.md and schema.json.
    sensor_specs = [
        ("rain", "Rain", packet.get("rain_raw"), "ADC", "rain_raw"),
        ("soil", "Soil Moisture", packet.get("soil_raw"), "ADC", "soil_raw"),
        ("water", "Water Level", packet.get("water_raw"), "ADC", "water_raw"),
        ("mq2", "MQ-2 Gas", packet.get("mq2_raw"), "ADC", "mq2_raw"),
        ("dht", "Temperature", packet.get("temp_c"), "°C", "temp_c"),
        ("dht", "Humidity", packet.get("humidity"), "%", "humidity"),
        ("mpu", "Tilt X / Vibration", packet.get("tilt_x_deg"), "°", "tilt_x_deg"),
        ("piezo", "Piezo Peak", packet.get("piezo_peak"), "ADC", None),
        ("laser", "Laser Tilt Est.", vision.get("tilt_est_deg") if vision else None, "°", None),
    ]

    cols = st.columns(3)
    for idx, (health_key, title, val, unit, hist_col) in enumerate(sensor_specs):
        status = str(health.get(health_key, "not_fitted"))
        dot_color = HEALTH_DOT_COLORS.get(status, "#c62828")
        value_str = format_sensor_value(val, unit)

        with cols[idx % 3]:
            st.markdown(
                f"<div style='border:1px solid #ddd;border-radius:6px;padding:10px;margin-bottom:8px;'>"
                f"<div style='font-weight:600;'>"
                f"<span style='color:{dot_color};font-size:18px;'>&#9679;</span> "
                f"{title} <span style='font-weight:400;font-size:12px;color:#555;'>({status})</span>"
                f"</div>"
                f"<div style='font-size:20px;margin:4px 0;'>{value_str}</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            if hist_col and not hist_df.empty and hist_col in hist_df.columns:
                series = hist_df[[hist_col]].dropna()
                if not series.empty:
                    st.line_chart(series, height=110)
                else:
                    st.caption("No valid trend points")
            else:
                st.caption("No trend history in /api/history")


def render_risk_trend(history: dict) -> None:
    """Plot the risk index over the last 30 minutes using Streamlit's built-in chart."""
    st.subheader("Risk Index Trend (Last 30 Minutes)")
    points = history.get("points") or []
    if not points:
        st.info("No history points available.")
        return

    df = pd.DataFrame(points)
    df["time"] = pd.to_datetime(df["t"], unit="s", utc=True)
    chart_df = df.set_index("time")[["risk_index"]].dropna()
    if chart_df.empty:
        st.info("No risk index values in history.")
    else:
        st.line_chart(chart_df, height=240)


def render_explain_panel(explain: dict) -> None:
    """Show sensor contribution bar chart and rules_fired from /api/explain."""
    st.subheader("Why This Risk Score (/api/explain)")
    contributions = explain.get("contributions") or []
    if contributions:
        df = pd.DataFrame(contributions)[["sensor", "contribution"]].set_index("sensor")
        st.bar_chart(df, height=220)
    else:
        st.info("No contribution breakdown available.")

    bonus = explain.get("bonus_points", 0.0)
    st.caption(f"Correlation bonus points: {bonus}")

    rules = explain.get("rules_fired") or []
    if rules:
        for rule in rules:
            st.warning(f"**{rule.get('id', 'rule')}**: {rule.get('description', '')}")
    else:
        st.write("Rules fired: none")


def render_alerts_table(alerts_data: dict) -> None:
    """Show the alert log table from /api/alerts."""
    st.subheader("Alert Log")
    alerts = alerts_data.get("alerts") or []
    if not alerts:
        st.info("No alerts recorded.")
        return

    rows = []
    for item in alerts:
        channels = item.get("channels") or {}
        ch_summary = ", ".join(
            f"{name}:{'ok' if info.get('ok') is True else ('off' if info.get('ok') is None else 'fail')}"
            for name, info in channels.items()
        )
        rows.append(
            {
                "id": item.get("id"),
                "time": format_epoch(item.get("ts")),
                "level": item.get("level"),
                "title": item.get("title"),
                "details": item.get("details"),
                "channels": ch_summary,
            }
        )
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def handle_command(is_mock: bool, api_url: str, payload: dict) -> None:
    """Either preview the command payload in MOCK mode or POST to /api/cmd in LIVE mode."""
    if is_mock:
        st.info("MOCK mode active — request not sent. Payload that WOULD be sent to POST /api/cmd:")
        st.json(payload)
        return

    try:
        resp = requests.post(f"{api_url}/api/cmd", json=payload, timeout=7)
        if resp.status_code >= 400:
            st.error(f"Command rejected (HTTP {resp.status_code}): {resp.text}")
            return
        body = resp.json()
        if body.get("timeout"):
            st.warning("Command timed out waiting for ESP32 ack.")
        else:
            st.success("Command acknowledged by ESP32.")
        st.json(body)
    except (requests.RequestException, ValueError) as exc:
        st.error(f"Failed to send command to {api_url}/api/cmd: {exc}")


def render_command_panel(is_mock: bool, api_url: str) -> None:
    """Render re-baseline, earthquake mode toggle, and buzzer test controls."""
    st.subheader("Device Commands")
    col1, col2, col3 = st.columns(3)

    with col1:
        sure = st.checkbox("I am sure (re-baseline)", key="confirm_rebaseline")
        if st.button("Re-baseline", disabled=not sure, key="btn_rebaseline"):
            st.session_state["last_cmd_payload"] = {"cmd": "rebaseline", "token": "CONFIRM"}

    with col2:
        selected_mode = st.selectbox("Mode", ["normal", "earthquake"], key="select_mode")
        if st.button("Set Mode", key="btn_set_mode"):
            st.session_state["last_cmd_payload"] = {"cmd": "mode", "value": selected_mode}

    with col3:
        st.write("")
        st.write("")
        if st.button("Buzzer Test", key="btn_buzzer"):
            st.session_state["last_cmd_payload"] = {"cmd": "buzzer_test"}

    pending = st.session_state.pop("last_cmd_payload", None)
    if pending is not None:
        handle_command(is_mock, api_url, pending)


@st.fragment(run_every=2)
def render_live_dashboard(is_mock: bool, api_url: str, mock_key: str) -> None:
    """Auto-refreshing dashboard body (runs every 2 seconds via st.fragment)."""
    data, err = fetch_dashboard_data(is_mock, api_url, mock_key)
    if err:
        st.error(err)
        return

    latest = data["latest"]
    history = data["history"]
    explain = data["explain"]
    alerts_data = data["alerts"]
    baseline_data = data["baseline"]

    render_banner(latest, baseline_data)
    render_node_status(latest, baseline_data)
    st.divider()
    render_sensor_cards(latest, history)
    st.divider()

    left, right = st.columns(2)
    with left:
        render_risk_trend(history)
    with right:
        render_explain_panel(explain)

    st.divider()
    render_alerts_table(alerts_data)


def main() -> None:
    """Configure page, show active mode, render controls, and start auto-refresh."""
    st.set_page_config(page_title="BuildPulse FF-180 Dashboard", layout="wide")
    is_mock, api_url = get_runtime_mode()

    st.title("BuildPulse FF-180 Structural Health Monitor")
    if is_mock:
        st.info("Active Mode: **MOCK** (reading JSON examples from `contract/api_examples/`)")
        mock_key = st.sidebar.selectbox(
            "Mock State",
            options=list(MOCK_STATE_FILES.keys()),
            index=0,
        )
    else:
        st.success(f"Active Mode: **LIVE** ({api_url})")
        mock_key = "latest"

    render_live_dashboard(is_mock, api_url, mock_key)
    st.divider()
    render_command_panel(is_mock, api_url)


if __name__ == "__main__":
    main()

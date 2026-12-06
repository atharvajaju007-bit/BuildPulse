# BuildPulse FF-180

Structural health monitoring system combining ESP32 telemetry, MQTT messaging, a FastAPI risk backend, alerting, laser-dot vision tracking, and a Streamlit dashboard.

Start with `contract/README.md` for all MQTT topics, schemas, and API rules.

## 1. Setup (Windows / `.venv`)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements/pavan.txt
```

- For running the FastAPI backend (`backend/`), also install `requirements/parth.txt` in the backend environment.
- Copy `.env.example` to `.env` and fill in your local values (never commit `.env`):
  - Alerts: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD`, `EMAIL_TO`
  - Dashboard live mode: `MOCK=0`, `API_URL=http://localhost:8000`, and `BUILDPULSE_CMD_TOKEN` (when backend `require_auth: true` is enabled)

## 2. Quick Checks (No Hardware Needed)

```powershell
# Validate all contract examples and schemas
python contract/validate_examples.py

# Run Pavan & session pytest suites (use backend/tests/ in the backend env)
python -m pytest tests/

# Run the Streamlit dashboard in MOCK mode (reads contract/api_examples/)
python -m streamlit run dashboard/app.py

# Dry-run alert test (prints message without sending Telegram/email)
python -m alerts.test_alert --level high --dry-run
```

On Windows, always launch Streamlit via `python -m streamlit run dashboard/app.py`.

## 3. Running With Local MQTT (Mosquitto + Simulator + Logger)

Start the Mosquitto 2.x broker in Terminal 1:

```powershell
"C:\Program Files\mosquitto\mosquitto.exe" -c tools\mosquitto.conf -v
```

Run any tool in separate terminals:

```powershell
# Publish simulated telemetry (scenarios: healthy, rain_to_tilt, earthquake, gas_leak, sensor_fault, wifi_gap)
python -m simulator.simulator --scenario healthy

# Validate live MQTT packets against contract/schema.json
python -m tools.check_schema --broker localhost --port 1883

# Record labelled CSV + JSON session files to data/sessions/
python -m tools.logger --mqtt
```

Other logger modes:
- Offline JSONL test file: `python -m tools.logger --file <path-to-jsonl> --out-dir <dir>`
- USB serial from ESP32: `python -m tools.logger --serial COM5`

## 4. Running Live Mode (Backend + Dashboard)

1. Start Mosquitto (above).
2. Start the backend API:
   ```powershell
   python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
   ```
3. Set `MOCK=0` and `API_URL=http://localhost:8000` (and `BUILDPULSE_CMD_TOKEN` if needed) in `.env`.
4. Start the dashboard:
   ```powershell
   python -m streamlit run dashboard/app.py
   ```

## 5. Laser-Dot Vision Tool (`vision/`)

`vision/vision_config.yaml` ships with `calibrated: false` and placeholder values (`mm_per_px`, `reference_x0`, `reference_y0`). Before trusting real tilt measurements:

```powershell
# 1. Measure mm_per_px on graph paper (sets calibrated: true)
python -m vision.calibrate --camera 0

# 2. Capture healthy baseline dot pixel (x0, y0)
python -m vision.laser_tool --camera 0 --set-reference

# 3. Track and publish to buildpulse/pillar1/vision (add --dry-run to test without MQTT)
python -m vision.laser_tool --camera 0
```

## 6. Repository Map

| Folder / File | Purpose |
| --- | --- |
| `contract/` | JSON schemas (`schema.json`, `schemas/`), `topics.md`, `api.md`, examples, and `validate_examples.py` |
| `backend/` | FastAPI server, SQLite storage, risk engine, baseline lookup, and command handler |
| `dashboard/` | Streamlit UI (`app.py`) supporting `MOCK=1` and live backend API |
| `alerts/` | Telegram, Gmail STARTTLS, and optional Twilio SMS notifier (`notify.py`) with cooldown |
| `vision/` | OpenCV HSV laser dot tracker (`laser_tool.py`) and scale calibrator (`calibrate.py`) |
| `simulator/` | MQTT scenario generator (`simulator.py`, `scenarios.yaml`) and contract example replayer |
| `tools/` | Live/offline schema validator (`check_schema.py`), CSV logger (`logger.py`), session check/runner/importer (`session_check.py`, `session_runner.py`, `import_csv.py`), `mosquitto.conf` |
| `tests/` | Automated `pytest` checks for contract, session format & tools, dashboard, alerts, vision, and simulator |
| `docs/` | `decisions.md`, `session_format.md`, `state_level_map.md`, `lab_log.md`, `screenshots/` (mock dashboard PNGs), and setup notes |

## 7. Running Standalone on One Laptop (Hardware + Full Stack)

When running the entire system on a single machine with the ESP32 rig:

1. **Provision `secrets.h` locally on that laptop (never commit `secrets.h`):**
   - Enable a **2.4 GHz** Wi-Fi / Windows Mobile Hotspot on that laptop (ESP32 does not support 5 GHz) and find its IPv4 address via `ipconfig`.
   - Copy `firmware/buildpulse_firmware/secrets.h.example` to `firmware/buildpulse_firmware/secrets.h` and fill in `WIFI_SSID`, `WIFI_PASSWORD` (use `""` for open hotspots), and `MQTT_BROKER_IP`.
   - Flash `firmware/buildpulse_firmware/buildpulse_firmware.ino` once from that laptop (`115200` baud). The ESP32 will then connect directly to that laptop's Mosquitto broker on boot.
2. **Start the local stack (3 terminals):**
   - Mosquitto: `"C:\Program Files\mosquitto\mosquitto.exe" -c tools\mosquitto.conf -v`
   - Backend: `python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000`
   - Dashboard (`.env` with `MOCK=0`, `API_URL=http://localhost:8000`): `python -m streamlit run dashboard/app.py`
3. **USB Serial offline fallback (no Wi-Fi required):**
   - Firmware always emits Contract v1 JSON at `115200` baud over USB Serial (`python -m tools.logger --serial COMx`).

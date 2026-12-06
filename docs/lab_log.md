# BuildPulse FF-180 Lab & Verification Log

Chronological log of verified local runs and open hardware dependencies. *(Real P6 camera/laser accuracy numbers and P7/P8 physical sensor metrics belong in `docs/accuracy_log.md` once hardware sessions are complete.)*

## 2026-12-05 — Initial Environment & MQTT Setup
- Configured Python 3.12 `.venv`, Mosquitto 2.x broker (`listener 1883`, `allow_anonymous true`), and Windows Firewall rule.
- Verified local MQTT telemetry logging with `tools/logger.py` (`2026-12-05_mqtt1min.csv` / `.json`).

## 2026-12-06 — Software & Synthetic Verification (Pre-Hardware)
- **Contract checks:** `python contract/validate_examples.py` passed all telemetry, message, negative, and API example checks.
- **Schema checker & simulator:** Published 20 simulated seconds across all 6 scenarios (`healthy`, `rain_to_tilt`, `earthquake`, `gas_leak`, `sensor_fault`, `wifi_gap`) at QoS 0 over local Mosquitto into `tools/check_schema.py` (`53 passed, 0 failed`).
- **Logger:** Verified `--file` mode produces 34 CSV columns including UTC epoch `recv_ts` and ISO-8601 `recv_iso` (matching `docs/session_format.md` via `tests/test_session_format.py`).
- **Alerts:** Verified `--dry-run` and simulated channel failure tests (`ok: null` for disabled SMS, exception type name only on failure, escalation/critical cooldown handling). Live Telegram/email latency (~10 s) and `@BotFather` token rotation remain manual checks.
- **Dashboard:** Verified all 4 mock states (`latest`, `latest_critical`, `latest_fault`, `latest_no_data`), `NO DATA` safety rules, `ok: false` masking, `CONFIRM` re-baseline gate, and laser payload preview via `tests/test_dashboard.py`. Live-mode testing awaits running the FastAPI backend with `requirements/parth.txt`.
- **Vision (`vision/`):** Verified synthetic red-dot and blank-frame (`dot_found: false`, null `dx_mm`/`dy_mm`/`tilt_est_deg`, `confidence: 0.0`) output against `contract/schemas/vision.schema.json`, plus `calibrated: false` startup warning. Real calibration and 1/2/5/10 mm accuracy trials are **blocked** waiting on hardware team (laser colour, camera, tripod, graph paper).
- **Integration & session validation update:** Verified `docs/decisions.md` records the `alerts.notify()` cooldown-skip shape (`ok: false`), verified all 11 real bench CSVs in `data/sessions/` (`data/real-sessions-v1`) match `docs/session_format.md` (`5 PASS`, `6 WARN`, `0` errors), added dashboard mock screenshots under `docs/screenshots/`, and expanded `tests/test_contract.py` to cover all `contract/message_examples/*.json`.

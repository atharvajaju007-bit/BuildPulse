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
- **Vision (`vision/`):** Verified synthetic red-dot and blank-frame (`dot_found: false`, null `dx_mm`/`dy_mm`/`tilt_est_deg`, `confidence: 0.0`) output against `contract/schemas/vision.schema.json`, plus `calibrated: false` startup warning.
- **Vision Real Bench Trial (`vision/bench_sample/`):** Confirmed red laser on `GPIO18` at `L_mm = 1530.0 mm` (`153 cm`). Stabilized and cropped 4 bench clips into `vision/bench_sample/combined_bench_aligned.mp4` (`0 mm`, `+10 mm`, `+20 mm`, `blocked`) with `mm_per_px = 0.510204` (`vision_config_bench.yaml`, tuned `S >= 60, V >= 190`); `laser_tool.py` detected `153/154` (`0 mm`: `+0.05 mm`), `128/128` (`+10 mm`: `+11.11 mm`, `+0.4159 deg`), `170/170` (`+20 mm`: `+18.56 mm`, `+0.6950 deg`), and `0/128` false positives (`128/128 dot_found=false`) when blocked. Intermediate `+1 / +2 / +5 mm` steps remain unrecorded.
- **Live Rig End-to-End Check (`COM9` + Backend + Streamlit LIVE):** Bridged live `COM9` ESP32 telemetry + `laser_tool.py` vision packets over Mosquitto into FastAPI (`GET /health` `26` received / `0` rejected, `GET /api/latest` `Safe` risk index `20.93`, `GET /api/history` `5` points, `GET /api/explain`) and captured live UI screenshot at `docs/screenshots/dashboard_live_bench.png`.
- **Integration & session validation update:** Verified `docs/decisions.md` records the `alerts.notify()` cooldown-skip shape (`ok: false`), verified all 11 real bench CSVs in `data/sessions/` (`data/real-sessions-v1`) match `docs/session_format.md` (`5 PASS`, `6 WARN`, `0` errors), added dashboard mock screenshots under `docs/screenshots/`, and expanded `tests/test_contract.py` to cover all `contract/message_examples/*.json`.

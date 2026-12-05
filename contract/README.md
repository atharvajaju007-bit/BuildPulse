# BuildPulse contract v1

Everything the firmware, backend, dashboard, simulator, logger, vision tool and alerts code against.
Owner: Atharva. Any change needs Pavan's OK (rules at the bottom).

## Files

| File | What it is |
|---|---|
| `schema.json` | JSON Schema for the ESP32 telemetry packet |
| `schemas/` | Schemas for vision, baseline, cmd and ack messages |
| `topics.md` | MQTT topics, QoS, retained flags, payload rules, command flow |
| `api.md` | Backend REST API the dashboard uses |
| `examples/` | Telemetry packets (`healthy`, `healthy_full`, `rain`, `earthquake`, `sensor_fault`) and `serial_sample.txt` |
| `message_examples/` | Example vision, baseline, cmd and ack messages |
| `api_examples/` | One sample response per endpoint, plus Critical, FAULT and NO DATA states |
| `validate_examples.py` | Checks every example against the schemas. Run it before every commit that touches `contract/` |
| `CHANGELOG.md` | History of contract changes |

Check everything: `python contract/validate_examples.py`

## Conventions

- **Format:** UTF-8 JSON, compact, `snake_case` keys. Every MQTT payload must stay under 1000 bytes (the ESP32 buffer is 1024).
- **Time:** `ts` is UTC epoch **seconds** (integer) from NTP. It is `0` until the ESP32 clock has synced. The backend always stores its own receive time `recv_ts` too, and uses that whenever `ts` is `0`.
- **ADC values** (`*_raw`) are raw counts, 0 to 4095, averaged on the ESP32. Which direction means wet or dry, and what is dangerous, is decided in `backend/server_config.yaml`, never in firmware. The example values are illustrative only.
- **Tilt** is in degrees, `vib_g` in g (RMS of high-passed acceleration), `temp_c` in degrees C, `humidity` in percent.
- **`seq`** increases by 1 per packet and resets to 0 on reboot. A drop in `uptime_ms` also means a reboot.

### Nulls and the `ok` flags (the most important rule)

- A sensor that is not fitted, or that failed to read, sends `null` for its value(s) **and** `false` in `ok`.
- When `ok.<sensor>` is `false`, the backend must ignore that sensor's value, even if it is not `null`. A bad reading is never treated as a healthy one.
- The packet cannot tell "not fitted" from "failed". The backend config lists which sensors are *expected*. `ok:false` on an expected sensor is a fault, and on a sensor not in the list it is ignored.
- `mode` is `fault` when the firmware has declared a failure on a fitted sensor.
- **A blind system never shows Safe.** Levels `FAULT` and `NO DATA` exist for this reason.

### Optional fields

These are optional in v1, and readers must tolerate their absence:

| Field | Meaning |
|---|---|
| `buffered` | `true` on packets re-sent from the offline buffer. The backend stores them but does not use them for live risk or the stale check. |
| `rssi_dbm` | WiFi signal strength, for debugging |
| `free_heap` | Free heap in bytes, for the 8-hour soak |
| `boot_count` | Reboots counted in flash |

Unknown extra fields are allowed and must be ignored by readers.

## Clarifications to the team plan

- `laser` is not in the ESP32 telemetry. It arrives on its own `vision` topic (as the plan says).
- ESP32 publishes at QoS 0 because PubSubClient cannot publish QoS 1. See `topics.md`.
- `cmd` and `ack` are never retained.
- `status` payload is the plain text `online` or `offline`, not JSON.
- Extra examples were added: `healthy_full.json` (every sensor fitted), `earthquake.json`.

## Rules for changing the contract

1. Propose the change in the group chat first.
2. If it breaks existing readers or writers, increase `schema_version`.
3. Update `CHANGELOG.md`, the examples, and both people's tests in the same pull request.
4. Never rename or remove a field quietly. Add new fields as optional first.

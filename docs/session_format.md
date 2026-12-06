# BuildPulse FF-180 Session CSV Format

Every recording session produced by `tools/logger.py` creates two files with matching names:

- **CSV telemetry data:** `data/sessions/<date>_<session-id>.csv` (for example, `data/sessions/2026-12-06_143000.csv`)
- **JSON metadata sidecar:** `data/sessions/<date>_<session-id>.json` containing `operator`, `date`, `session_id`, `mode`, `hardware_state`, `notes`, `csv_file`, `started_at`, and summary counts on exit.

`tools/import_csv.py` is the canonical importer that loads these CSVs into SQLite (`telemetry` and `labels`).

## Key Rules

- **Encoding & CSV Integrity:** UTF-8 with optional BOM (`utf-8-sig`). Files must be non-empty, have unique header names, contain all required headers, and match column counts on every row.
- **Receive Time vs. ESP32 Packet Time:**
  - `recv_ts` (laptop UTC epoch seconds as float) is the primary receive-time column stored in `telemetry.recv_ts` and used for `labels` intervals (`start_ts`, `end_ts`).
  - `ts` (ESP32 UTC epoch int, `0` until NTP sync) is kept semantically distinct as the device packet timestamp in `telemetry.ts`.
  - **Importer timestamp fallback (`tools/import_csv.py`):**
    1. `recv_ts` when present (`> 0` and finite)
    2. `recv_iso` (ISO-8601; timezone-aware timestamps convert to UTC, and timezone-free timestamps are explicitly treated as UTC unless `--require-tz-iso` rejects them)
    3. Packet `ts` only when `recv_ts` and `recv_iso` are absent/empty and `ts > 0`.
- **Strict Types:** Integer columns (`schema_version`, `seq`, `ts`, `uptime_ms`, raw ADC counts, `piezo_*`, `rssi_dbm`, `free_heap`, `boot_count`) must contain exact integers (fractional values like `1.0` or `1.5` are rejected, never truncated). Float columns must be finite.
- **Explicit Sensor Health (`ok_*`):** All seven flags (`ok_rain`, `ok_soil`, `ok_water`, `ok_mq2`, `ok_dht`, `ok_mpu`, `ok_piezo`) are required on every row by default. A non-null reading never implies `True`; missing health flags are rejected unless `--compat-legacy-ok` is passed (where missing health defaults to `False`).
- **Nulls vs. `ok_*` flags:** Empty cells parse as `null` (`None`). When `ok_*` is `False`, readers must ignore the corresponding numeric values even if non-empty.
- **Session Identifiers & Label Ranges:**
  - `session_id` is required and must be non-blank on every row in normal mode (blank/whitespace `session_id` rows are rejected; filename fallback applies only under explicit `--compat-legacy-ok`). CLI `--session-id` overrides are trimmed and validated non-empty.
  - Consecutive steady-state live rows sharing `(session_id, label)` form `[start_ts, end_ts]` spans in `labels`.
  - Meta/transient labels (`unlabeled`, `transition`, and `*_recovery`) are stored in `telemetry` for historical inspection, **excluded** from `labels` ground-truth intervals and ML training, and break surrounding label spans.
  - Under `--strict`, conflicting label overlaps roll back the entire import; in normal mode, conflicts are reported explicitly in `label_conflicts` / `conflicting_label_overlaps` separately from invalid telemetry rows.
- **Buffered rows (`buffered=True`):** Offline buffer replays arrive late with inaccurate receive times and active operator labels. Valid `buffered=True` packets are stored append-only in `telemetry` with `"buffered": true` in `raw_json`, **excluded** from `labels` intervals, and excluded from ML training and timing metrics.
- **Duplicate Identity:** `tools/import_csv.py` streams CSVs in bounded memory and deduplicates inside a `BEGIN IMMEDIATE` SQLite transaction indexed on `(node_id, seq, uptime_ms)` using `(node_id, boot_count, seq, uptime_ms)` when `boot_count` is present, falling back deterministically to `(node_id, seq, uptime_ms, ts)` if `ts > 0` else `(node_id, seq, uptime_ms, recv_ts)`. Re-importing overlapping partial sessions coalesces overlapping same-label spans without creating duplicate or overlapping intervals.

## Required vs Optional Columns

- **Required telemetry & health headers:** `schema_version`, `node_id`, `seq`, `ts`, `uptime_ms`, all 11 sensor reading headers (`rain_raw` through `piezo_bursts`), all 7 `ok_*` headers (`ok_rain` through `ok_piezo`), `mode`, `local_alert`, `fw`, `label`, `session_id` (unless overridden), and `recv_ts` or `recv_iso`.
- **Optional telemetry headers (absent or empty when unused):** `buffered`, `rssi_dbm`, `free_heap`, `boot_count`, plus whichever of `recv_ts`/`recv_iso` is used as fallback.

## CSV Columns

| Name | Type | Unit | Meaning | When Empty |
| --- | --- | --- | --- | --- |
| `schema_version` | int | — | Telemetry schema version (always `1`) | Never in valid packets |
| `node_id` | string | — | Device identifier (`pillar1`) | Never in valid packets |
| `seq` | int | count | Monotonic packet sequence counter from the ESP32 | Never in valid packets |
| `ts` | int | s (epoch) | Device UTC epoch seconds (`0` until NTP sync completes) | Never in valid packets |
| `uptime_ms` | int | ms | Milliseconds since ESP32 boot | Never in valid packets |
| `rain_raw` | int | ADC (0–4095) | Raw rain sensor ADC count | When `null` in packet (`ok_rain` is `False`; ignore whenever `ok_rain` is `False`) |
| `soil_raw` | int | ADC (0–4095) | Raw soil moisture sensor ADC count | When `null` in packet (`ok_soil` is `False`; ignore whenever `ok_soil` is `False`) |
| `water_raw` | int | ADC (0–4095) | Raw water level sensor ADC count | When `null` in packet (`ok_water` is `False`; ignore whenever `ok_water` is `False`) |
| `mq2_raw` | int | ADC (0–4095) | Raw MQ-2 gas/smoke sensor ADC count | When `null` in packet (`ok_mq2` is `False`; ignore whenever `ok_mq2` is `False`) |
| `temp_c` | float | °C | Ambient temperature from DHT22 | When `null` in packet (`ok_dht` is `False`; ignore whenever `ok_dht` is `False`) |
| `humidity` | float | % | Relative humidity from DHT22 | When `null` in packet (`ok_dht` is `False`; ignore whenever `ok_dht` is `False`) |
| `tilt_x_deg` | float | ° | X-axis tilt angle from MPU6050 | When `null` in packet (`ok_mpu` is `False`; ignore whenever `ok_mpu` is `False`) |
| `tilt_y_deg` | float | ° | Y-axis tilt angle from MPU6050 | When `null` in packet (`ok_mpu` is `False`; ignore whenever `ok_mpu` is `False`) |
| `vib_g` | float | g | RMS of high-passed acceleration over the last window | When `null` in packet (`ok_mpu` is `False`; ignore whenever `ok_mpu` is `False`) |
| `piezo_peak` | int | ADC | Peak piezo vibration ADC reading | When `null` in packet (`ok_piezo` is `False`; ignore whenever `ok_piezo` is `False`) |
| `piezo_bursts` | int | count | Piezo threshold-crossing burst count | When `null` in packet (`ok_piezo` is `False`; ignore whenever `ok_piezo` is `False`) |
| `ok_rain` | bool | — | Explicit health flag for rain sensor (`True`/`False`) | Never in valid v1 CSVs |
| `ok_soil` | bool | — | Explicit health flag for soil sensor (`True`/`False`) | Never in valid v1 CSVs |
| `ok_water` | bool | — | Explicit health flag for water sensor (`True`/`False`) | Never in valid v1 CSVs |
| `ok_mq2` | bool | — | Explicit health flag for MQ-2 gas sensor (`True`/`False`) | Never in valid v1 CSVs |
| `ok_dht` | bool | — | Explicit health flag for DHT22 temp/humidity (`True`/`False`) | Never in valid v1 CSVs |
| `ok_mpu` | bool | — | Explicit health flag for MPU6050 tilt/vibration (`True`/`False`) | Never in valid v1 CSVs |
| `ok_piezo` | bool | — | Explicit health flag for piezo sensor (`True`/`False`) | Never in valid v1 CSVs |
| `mode` | string | — | Device mode (`normal`, `earthquake`, `baseline`, `fault`) | Never in valid packets |
| `local_alert` | bool | — | Whether the on-device fail-safe buzzer/RGB alert fired | Never in valid packets |
| `fw` | string | — | ESP32 firmware semantic version (for example `0.1.0`) | Never in valid packets |
| `buffered` | bool | — | `True` when replayed from the ESP32 offline buffer (exclude from labels/training) | Absent on live packets |
| `rssi_dbm` | int | dBm | Wi-Fi signal strength on the ESP32 | When omitted by packet |
| `free_heap` | int | bytes | Free ESP32 heap memory | When omitted by packet |
| `boot_count` | int | count | ESP32 persistent boot counter (used in duplicate packet identity) | When omitted by packet |
| `label` | string | — | Active operator ground-truth label (defaults to `unlabeled`) | Never |
| `session_id` | string | — | Session identifier written by logger | Never |
| `recv_ts` | float | s (epoch) | **Primary time column:** laptop UTC epoch seconds (`time.time()`) | Only if `recv_iso` / positive `ts` used |
| `recv_iso` | string | ISO-8601 UTC | Readable UTC receive timestamp (`+00:00` or `Z`) | Only if `recv_ts` / positive `ts` used |

## Labels Used in P7 Sessions

- `unlabeled`: Default starting label in `tools/logger.py`; stored in `telemetry` only and **excluded** from `labels` ground-truth intervals and ML training.
- `transition`: Frames captured while physically changing test state; stored in `telemetry` only and **excluded** from `labels` ground-truth intervals, calibration, and ML training.
- Exact P7 calibration and session condition labels: `unlabeled`, `transition`, `healthy`, `rain_dry`, `rain_wet`, `soil_air`, `soil_dry`, `soil_moist`, `water_0`, `water_low`, `water_high`, `gas_clean`, `gas_test`, `tilt_0p5`, `tilt_1`, `tilt_2`, `tilt_5`, `tap_test`, `shake`, `wifi_off`, `load_switch`.

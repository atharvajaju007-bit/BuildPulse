# BuildPulse FF-180 Session CSV Format

Every recording session produced by `tools/logger.py` creates two files with matching names:

- **CSV telemetry data:** `data/sessions/<date>_<session-id>.csv` (for example, `data/sessions/2026-12-06_143000.csv`)
- **JSON metadata sidecar:** `data/sessions/<date>_<session-id>.json` containing `operator`, `date`, `session_id`, `mode`, `hardware_state`, `notes`, `csv_file`, `started_at`, and summary counts on exit.

## Key Rules

- **Time column:** `recv_ts` (laptop UTC epoch seconds as a floating-point number, matching the backend SQLite database). `recv_iso` provides the same timestamp as a readable UTC ISO-8601 string.
- **Label column:** `label`. Labels can be changed live by typing a new label and pressing Enter while `tools/logger.py` is running, and the new label applies to every packet received from the moment it is typed.
- **Empty cells:** An empty cell means the field was `null` or missing in the JSON packet.
- **Booleans:** Written as `True` or `False`.
- **Sensor health vs. `null`:** When a sensor is not fitted or has failed, its sensor reading is `null` (empty cell in CSV) and its matching `ok_*` column is `False`.
- **Replayed offline packets:** Rows with `buffered=True` are older packets stored on the ESP32 while Wi-Fi/MQTT was offline and re-sent after reconnecting.

## CSV Columns

| Name | Type | Unit | Meaning | When Empty |
| --- | --- | --- | --- | --- |
| `schema_version` | int | — | Telemetry schema version (always `1`) | Never in valid packets |
| `node_id` | string | — | Device identifier (`pillar1`) | Never in valid packets |
| `seq` | int | count | Monotonic packet sequence counter from the ESP32 | Never in valid packets |
| `ts` | int | s (epoch) | Device UTC epoch seconds (`0` until NTP sync completes) | Never in valid packets |
| `uptime_ms` | int | ms | Milliseconds since ESP32 boot | Never in valid packets |
| `rain_raw` | int | ADC (0–4095) | Raw rain sensor ADC count | When `ok_rain` is `False` |
| `soil_raw` | int | ADC (0–4095) | Raw soil moisture sensor ADC count | When `ok_soil` is `False` |
| `water_raw` | int | ADC (0–4095) | Raw water level sensor ADC count | When `ok_water` is `False` |
| `mq2_raw` | int | ADC (0–4095) | Raw MQ-2 gas/smoke sensor ADC count | When `ok_mq2` is `False` |
| `temp_c` | float | °C | Ambient temperature from DHT22 | When `ok_dht` is `False` |
| `humidity` | float | % | Relative humidity from DHT22 | When `ok_dht` is `False` |
| `tilt_x_deg` | float | ° | X-axis tilt angle from MPU6050 | When `ok_mpu` is `False` |
| `tilt_y_deg` | float | ° | Y-axis tilt angle from MPU6050 | When `ok_mpu` is `False` |
| `vib_g` | float | g | Vibration acceleration magnitude from MPU6050 | When `ok_mpu` is `False` |
| `piezo_peak` | int | ADC | Peak piezo vibration ADC reading | When `ok_piezo` is `False` |
| `piezo_bursts` | int | count | Piezo threshold-crossing burst count | When `ok_piezo` is `False` |
| `ok_rain` | bool | — | Health flag for rain sensor (`True`/`False`) | When `ok` omitted |
| `ok_soil` | bool | — | Health flag for soil sensor (`True`/`False`) | When `ok` omitted |
| `ok_water` | bool | — | Health flag for water sensor (`True`/`False`) | When `ok` omitted |
| `ok_mq2` | bool | — | Health flag for MQ-2 gas sensor (`True`/`False`) | When `ok` omitted |
| `ok_dht` | bool | — | Health flag for DHT22 temp/humidity (`True`/`False`) | When `ok` omitted |
| `ok_mpu` | bool | — | Health flag for MPU6050 tilt/vibration (`True`/`False`) | When `ok` omitted |
| `ok_piezo` | bool | — | Health flag for piezo sensor (`True`/`False`) | When `ok` omitted |
| `mode` | string | — | Device mode (`normal`, `earthquake`, `baseline`, `fault`) | Never in valid packets |
| `local_alert` | bool | — | Whether the on-device fail-safe buzzer/RGB alert fired | Never in valid packets |
| `fw` | string | — | ESP32 firmware semantic version (for example `0.1.0`) | Never in valid packets |
| `buffered` | bool | — | `True` when replayed from the ESP32 offline buffer | Absent on live packets |
| `rssi_dbm` | int | dBm | Wi-Fi signal strength on the ESP32 | When omitted by packet |
| `free_heap` | int | bytes | Free ESP32 heap memory | When omitted by packet |
| `boot_count` | int | count | ESP32 persistent boot counter | When omitted by packet |
| `label` | string | — | Active operator ground-truth label (from keyboard) | Never (starts at default) |
| `session_id` | string | — | Session identifier matching the CSV filename | Never |
| `recv_ts` | float | s (epoch) | **Time column:** laptop UTC epoch seconds (`time.time()`) | Never |
| `recv_iso` | string | ISO-8601 UTC | Readable UTC receive timestamp (for human inspection) | Never |

## Labels Used in P7 Sessions

Use these exact label strings when recording P7 calibration and test sessions:

- `healthy`
- `rain_dry`
- `rain_wet`
- `soil_air`
- `soil_dry`
- `soil_moist`
- `water_0`
- `water_low`
- `water_high`
- `gas_clean`
- `gas_test`
- `tilt_0p5`
- `tilt_1`
- `tilt_2`
- `tilt_5`
- `tap_test`
- `shake`
- `wifi_off`
- `load_switch`

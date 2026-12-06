# BuildPulse FF-180 Hardware Pin Verification (`COM9`, ESP32 DevKit V1)

Verified on `2026-12-06` (`esp32:esp32:esp32doit-devkit-v1`, `COM9`, 115200 baud).

## Pin & Sensor Status

| Pin | Signal / Sensor | Status | Evidence & Notes |
| :--- | :--- | :--- | :--- |
| `GPIO33` | Rain sensor AO | **WORKING** | Stimulus check (`RESPONDS`): baseline `4095.0 ± 0.0` (`n=37`), wet `1935..2416` (`n=47`). Live F3 `ok.rain=true`. |
| `GPIO32` | Soil moisture AO | **WORKING** | Stimulus check (`RESPONDS`): baseline `4095.0 ± 0.0` (`n=37`), damp `2392..3405` (`n=46`). Live F3 `ok.soil=true`. |
| `GPIO36` | Water level signal (`VP`) | **WORKING** | Stimulus check (`RESPONDS`): baseline `679.3 ± 7.1` (`n=37`), submerged tip `1967..2217` (`n=31`). Live F3 `ok.water=true`. |
| `GPIO4` | DHT22 temperature & humidity | **WORKING** | Stimulus check (`RESPONDS`): RH `59.49 ± 0.05%` → `66.9%`, Temp `29.0°C` → `29.9°C` (`n=45`). Live F3 `ok.dht=true`. |
| `GPIO34` | MQ-2 gas AO *(via divider)* | **WORKING** | Reconnected through voltage divider; live F3 `ok.mq2=true` (`mq2_raw=768..850` in ambient air). Needs H2 calibration + 120 s warm-up. |
| `GPIO35` | Piezo vibration sensor | **WORKING** *(protected)* | Stimulus check (`0..4095` on tap); operator confirmed hardware protection installed and live F3 (`ENABLE_PIEZO true`) reads `piezo_peak=0`, `piezo_bursts=0` (`ok.piezo=true`) at rest. |
| `GPIO21` / `GPIO22` | MPU6050 I2C (`SDA` / `SCL`) | **PENDING** | I2C diagnostic (`Wire.begin(21,22)` and swapped `(22,21)` at `100k`/`50k`/`10k` Hz, pull-ups ON/OFF): lines idle `HIGH` & independent, `Err=2` (NACK) across `0x01..0x7F` (`NONE`). Re-check solder joints, jumpers, or replace module. Remains `ok.mpu=false` (`null`). |
| `GPIO21` / `GPIO22` | SSD1306 OLED (`0x3C`) | **PENDING** *(disconnected)* | Intentionally disconnected during bench checks. |
| `GPIO18` | Laser control | **PENDING** *(output)* | Not driven during input pin check; controlled in F3 via `cmd: laser`. |
| `GPIO23` / `19` / `13` | RGB status LED (`R/G/B`) | **PENDING** *(output)* | Not driven during input pin check; driven by F3 fail-safe priority. |
| `GPIO14` | Active buzzer | **PENDING** *(output)* | Not driven during input pin check; driven by F3 fail-safe / `buzzer_test`. |

## States Unlocked vs Blocked

- **Can be recorded now:** `healthy`, `rain_dry`, `rain_wet`, `soil_air`, `soil_dry`, `soil_moist`, `water_0`, `water_low`, `water_high`, `wifi_off`, `load_switch`, `gas_clean`, `gas_test` (well-ventilated + `YES` confirmation), plus piezo monitoring (`ok_piezo=true`).
- **Blocked until `MPU6050` (`ok_mpu=true`) is fixed:** `tilt_0p5`, `tilt_1`, `tilt_2`, `tilt_5`, `tap_test`, `shake` (MPU fields stay `null` with `ok_mpu=false`).

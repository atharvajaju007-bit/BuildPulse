# BuildPulse Training Data Readiness

## Minimum Requirements
- At least **3 independent `healthy` sessions** of **30+ continuous minutes** each (separate session files).
- At least **3 independent sessions** for every state intended for training (separate session files).

## What Is Present
- Total non-aborted session files scanned: **15**
- Qualifying `healthy` 30+ min sessions: **1 / 3** (2026-12-06_170835_761869.csv)

| State Label | Independent Sessions | Total Minutes | Status vs Min (3) |
| --- | ---: | ---: | --- |
| `gas_clean` | 1 | 1.75 | NEED 2 MORE |
| `gas_test` | 1 | 1.21 | NEED 2 MORE |
| `healthy` | 1 | 31.12 | NEED 2 MORE (30+ min) |
| `load_switch` | 1 | 1.12 | NEED 2 MORE |
| `rain_dry` | 1 | 1.21 | NEED 2 MORE |
| `rain_wet` | 1 | 1.12 | NEED 2 MORE |
| `shake` | 0 | 0.00 | BLOCKED (missing/broken: mpu, piezo) |
| `soil_air` | 1 | 1.08 | NEED 2 MORE |
| `soil_dry` | 1 | 1.12 | NEED 2 MORE |
| `soil_moist` | 1 | 1.12 | NEED 2 MORE |
| `tap_test` | 0 | 0.00 | BLOCKED (missing/broken: mpu, piezo) |
| `tilt_0p5` | 1 | 1.12 | BLOCKED (missing/broken: mpu) |
| `tilt_1` | 1 | 1.12 | BLOCKED (missing/broken: mpu) |
| `tilt_2` | 1 | 1.12 | BLOCKED (missing/broken: mpu) |
| `tilt_5` | 1 | 1.12 | BLOCKED (missing/broken: mpu) |
| `water_0` | 0 | 0.00 | NEED 3 MORE |
| `water_high` | 1 | 1.12 | NEED 2 MORE |
| `water_low` | 1 | 1.12 | NEED 2 MORE |
| `wifi_off` | 0 | 0.00 | NEED 3 MORE |

## What Is Missing
- `healthy` (30+ min continuous): have 1, need 2 more independent 30+ min session(s).
- `gas_clean`: have 1/3 session(s), need 2 more.
- `gas_test`: have 1/3 session(s), need 2 more.
- `load_switch`: have 1/3 session(s), need 2 more.
- `rain_dry`: have 1/3 session(s), need 2 more.
- `rain_wet`: have 1/3 session(s), need 2 more.
- `soil_air`: have 1/3 session(s), need 2 more.
- `soil_dry`: have 1/3 session(s), need 2 more.
- `soil_moist`: have 1/3 session(s), need 2 more.
- `water_0`: have 0/3 session(s), need 3 more.
- `water_high`: have 1/3 session(s), need 2 more.
- `water_low`: have 1/3 session(s), need 2 more.
- `wifi_off`: have 0/3 session(s), need 3 more.

## Blocked States (Non-Working Sensors)
- `shake`: blocked by non-working sensor(s) `mpu, piezo`
- `tap_test`: blocked by non-working sensor(s) `mpu, piezo`
- `tilt_0p5`: blocked by non-working sensor(s) `mpu`
- `tilt_1`: blocked by non-working sensor(s) `mpu`
- `tilt_2`: blocked by non-working sensor(s) `mpu`
- `tilt_5`: blocked by non-working sensor(s) `mpu`

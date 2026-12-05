# Backend REST API (contract v1)

Base URL: `http://localhost:8000`. Live, testable docs at `/docs` (FastAPI). All times are UTC epoch **seconds**. Every endpoint has sample responses in `api_examples/`, so the dashboard can be built before the backend exists (`MOCK=1` reads those files).

## Levels

`Safe`, `Moderate`, `High`, `Critical`, `FAULT`, `NO DATA`

| Level | Suggested colour | Notes |
|---|---|---|
| Safe | green | |
| Moderate | yellow | |
| High | orange | |
| Critical | red | |
| FAULT | purple | Too few essential sensors are ok. `risk_index` is `null`. |
| NO DATA | grey | Node offline or last packet too old. `risk_index` is `null`. |

Default cut-offs for the risk index: Safe below 25, Moderate 25 to 50, High 50 to 75, Critical 75 and above. The final values come from calibration.

**Invariant:** `Safe` is never returned when `node_online` is `false`, or when `last_packet_age_s` is above 10.

Sensor health values: `ok`, `fault`, `stale`, `stuck`, `warming_up`, `not_fitted`.

## GET /api/latest

Examples: `latest.json` (Safe), `latest_critical.json`, `latest_fault.json`, `latest_no_data.json`.

| Field | Type | Meaning |
|---|---|---|
| `node_id` | string | `pillar1` |
| `server_time` | number | Backend time when the response was built |
| `node_online` | bool | From the `status` topic and the stale rule |
| `last_packet_age_s` | number or null | Seconds since the last telemetry packet |
| `level` | string | One of the levels above |
| `risk_index` | number or null | 0 to 100 |
| `confidence` | number | 0 to 1, the fraction of total weight that is available |
| `reason` | string or null | Plain-words explanation, set for FAULT and NO DATA |
| `foundation_risk` | bool | The rain, soil and tilt correlation rule fired |
| `baseline` | object or null | `ts`, `age_s`, `stable` |
| `sensor_health` | object | Keys `rain, soil, water, mq2, dht, mpu, piezo, laser` |
| `packet` | object or null | Last known telemetry packet (it can be stale) |
| `vision` | object or null | Last vision message with `age_s` |
| `ml` | object or null | `anomaly_score`, `level`, `agrees`, `review`. `null` if no model is loaded. |

## GET /api/history?minutes=30

Default 30, maximum 1440. Points are downsampled to at most 720. Examples: `history.json`, `history_critical.json`.

`{ "minutes", "step_s", "points": [ {t, risk_index, level, rain_raw, soil_raw, water_raw, mq2_raw, temp_c, humidity, tilt_x_deg, tilt_y_deg, vib_g} ] }`

Sensor values in a point are `null` when that sensor was not ok at that time.

## GET /api/explain

The "why" panel for the latest risk value. Examples: `explain.json` (matches `latest.json`) and `explain_critical.json` (matches `latest_critical.json`).

- `contributions`: one entry per sensor group with `sensor`, `group` (`structural` or `environmental`), `z`, `score` (0 to 1), `weight`, `available`, and `contribution` in index points.
- `bonus_points`: extra points from the correlation rule.
- `rules_fired`: list of `{id, description}`.
- **Identity:** `risk_index = min(100, sum(contribution) + bonus_points)`. The tests check it.

## GET /api/alerts?limit=50

Newest first. Each alert has `id`, `ts`, `level`, `title`, `details` and `channels`. A channel is `{ "ok": true | false | null, "detail": string }`, with `null` meaning disabled. Example: `alerts.json`.

## GET /api/baseline

The active baseline plus `age_s`. Example: `baseline.json`.

## POST /api/cmd

Request body (the backend adds the command `id`): examples `cmd_request_rebaseline.json`, `cmd_request_mode.json`.

Response: `cmd_response.json` on success, `cmd_response_timeout.json` when no ack arrived within 5 s.

| HTTP code | When |
|---|---|
| 200 | Command sent. Check `ack` and `timeout` in the body. |
| 422 | Invalid body, for example `rebaseline` without the `CONFIRM` token |
| 503 | MQTT broker not connected |

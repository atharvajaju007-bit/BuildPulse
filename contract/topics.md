# MQTT topics (contract v1)

Broker: Mosquitto on the backend laptop, `localhost:1883` while developing. The ESP32 uses that laptop's IPv4 address. Start it with `tools/mosquitto.conf`.

| Topic | Publisher | QoS | Retained | Payload | Meaning |
|---|---|---|---|---|---|
| `buildpulse/pillar1/telemetry` | ESP32 | 0 | no | telemetry JSON (`schema.json`) | One packet about every 2.5 s |
| `buildpulse/pillar1/vision` | vision tool | 0 | no | `schemas/vision.schema.json` | Laser dot position about once per second |
| `buildpulse/pillar1/baseline` | ESP32 | 0 | **yes** | `schemas/baseline.schema.json` | Baseline captured on the device |
| `buildpulse/pillar1/status` | ESP32 | 1 (last-will) / 0 | **yes** | text `online` or `offline` | `online` on connect. The broker sends the last-will `offline` if the ESP32 dies |
| `buildpulse/pillar1/cmd` | backend | 1 | **no, never** | `schemas/cmd.schema.json` | Commands to the ESP32 |
| `buildpulse/pillar1/ack` | ESP32 | 0 | **no, never** | `schemas/ack.schema.json` | One acknowledgement per command |

## Why QoS 0 for ESP32 messages

PubSubClient on the ESP32 can only publish at QoS 0 (it can still subscribe at QoS 1, and set a last-will at QoS 1). So everything the ESP32 publishes is best-effort, and reliability comes from other mechanisms:

- **telemetry:** `seq` reveals gaps, and loss is acceptable.
- **baseline:** retained, so a restarted backend still gets the latest one. The ESP32 also re-publishes it after every reconnect.
- **ack:** the backend retries a command once if no ack arrives (below).

## Timing

- **Telemetry period:** 2.5 s in `normal` mode, about 1 s in `earthquake` mode.
- **Stale rule:** the backend marks the node stale after 3 missed intervals (7.5 s in normal mode). The dashboard shows `NO DATA` when the API says so, or when `last_packet_age_s` is above 10.
- **MQTT:** keepalive 30 s, `setBufferSize(1024)`, unique client ID per device (for example `buildpulse-pillar1-esp32`).

## Offline buffer (firmware milestone F6)

While MQTT is down the ESP32 keeps about 100 packets in RAM. After reconnecting it sends them in order with `"buffered": true`, then goes live. The backend stores buffered packets (raw data is never overwritten) and uses their `ts` (or `recv_ts` when `ts` is 0) for ordering. It must not use buffered packets for the live risk value or the stale check. The `seq` numbers stay continuous, so there is no gap.

## Commands

The backend publishes to `cmd`, then waits up to **5 s** for an `ack` with the same `id`.

```json
{"id":"c-001","cmd":"rebaseline","token":"CONFIRM"}
{"id":"c-002","cmd":"mode","value":"earthquake"}
{"id":"c-003","cmd":"buzzer_test"}
{"id":"c-004","cmd":"laser","value":true}
```

Ack:

```json
{"id":"c-001","ok":true,"detail":"baseline started"}
```

Rules:

- `rebaseline` is rejected (ack `ok:false`) unless `token` is exactly `CONFIRM`.
- `mode` values are `normal` or `earthquake`.
- `id` is unique per command. The ESP32 remembers the last 8 ids. If it sees a repeated id it sends the same ack again and **does not run the command twice**.
- If no ack arrives in 5 s, the backend resends once with the same `id`, then reports `timeout` to the dashboard.
- Commands are never retained, so a reconnecting ESP32 cannot replay an old command.
- The on-board fail-safe (buzzer and RGB thresholds) can never be disabled by any command.

## Quick checks with the mosquitto tools

```
mosquitto_sub -h localhost -t "buildpulse/#" -v
mosquitto_pub -h localhost -t buildpulse/pillar1/cmd -m "{\"id\":\"c-900\",\"cmd\":\"buzzer_test\"}"
```

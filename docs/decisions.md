# Decisions

One line each, newest at the bottom.

- 2026-12-05: Contract v1 was drafted by Atharva without a joint session, to save time. Pavan reads `contract/README.md` and raises objections in the group chat before building against it. Later changes follow the rules in `contract/README.md`.
- 2026-12-05: The Arduino sketch is `firmware/buildpulse_firmware/buildpulse_firmware.ino`. Arduino IDE needs the main .ino name to match its folder, so the plan's `main.ino` is not used.
- 2026-12-05: PubSubClient can only publish at QoS 0. ESP32-published topics are therefore best-effort; reliability comes from `seq` gap detection, the retained flag, and command retry with the same id (see `contract/topics.md`).
- 2026-12-05: `cmd` and `ack` are never retained, so a reconnecting ESP32 cannot replay an old command.
- 2026-12-06: Added `httpx2` to `requirements/parth.txt` for FastAPI/Starlette `TestClient`, and added `GET /health` plus `api.stub_mode` in `backend/server_config.yaml` so the dashboard can integrate before B7.
- 2026-12-06: AlertHook dispatches `alerts.notify` off-thread only on committed level transitions and persists failures to `alerts` so packet processing never blocks.
- 2026-12-06: `tools/import_csv.py` enforces strict types + all 7 `ok_*` flags, excludes `buffered=true` and `unlabeled` rows from `labels`, deduplicates atomically via `StorageManager.run_transaction` using `(node_id, boot_count, seq, uptime_ms)` (or `ts`/`recv_ts` fallback), and coalesces overlapping same-label spans.

# Decisions

One line each, newest at the bottom.

- 2026-12-05: Contract v1 was drafted by Atharva without a joint session, to save time. Pavan reads `contract/README.md` and raises objections in the group chat before building against it. Later changes follow the rules in `contract/README.md`.
- 2026-12-05: The Arduino sketch is `firmware/buildpulse_firmware/buildpulse_firmware.ino`. Arduino IDE needs the main .ino name to match its folder, so the plan's `main.ino` is not used.
- 2026-12-05: PubSubClient can only publish at QoS 0. ESP32-published topics are therefore best-effort; reliability comes from `seq` gap detection, the retained flag, and command retry with the same id (see `contract/topics.md`).
- 2026-12-05: `cmd` and `ack` are never retained, so a reconnecting ESP32 cannot replay an old command.
- 2026-12-06: Added `httpx2` to `requirements/parth.txt` for FastAPI/Starlette `TestClient`, and added `GET /health` plus `api.stub_mode` in `backend/server_config.yaml` so the dashboard can integrate before B7.
- 2026-12-06: AlertHook dispatches `alerts.notify` off-thread only on committed level transitions and persists failures to `alerts` so packet processing never blocks.
- 2026-12-06: `tools/import_csv.py` enforces strict types, 7 `ok_*` flags, non-blank `session_id`, and `unlabeled`/`transition`/`buffered` exclusion from `labels` in bounded-memory streaming passes via `StorageManager.run_transaction` (with cancel/unknown timeout outcomes).
- 2026-12-06: `alerts.notify()` cooldown skips keep `ok: false` with `"skipped for cooldown (...)"` in `detail` (leaving `ok: null` exclusively for disabled channels), and `AlertHook` treats `"skipped"`/`"cooldown"` details as healthy non-failures.
- 2026-12-06: Advisory ML uses IsolationForest (healthy sessions only) + RandomForestClassifier (session-grouped splits) on B5 rolling features; LSTM sequence modeling is skipped as future work for v1.

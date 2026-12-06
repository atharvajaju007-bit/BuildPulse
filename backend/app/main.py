"""FastAPI entrypoint for the BuildPulse backend."""

from __future__ import annotations

import json
import time
from contextlib import asynccontextmanager
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Query

from .baselines import get_active_baseline
from .config import AppConfig, load_config
from .mqtt_client import BuildPulseMqttClient
from .storage import StorageManager

STUB_ENDPOINTS = (("/api/latest", "latest.json"), ("/api/explain", "explain.json"))


def create_app(config: AppConfig | None = None, clock: Callable[[], float] = time.time, start_mqtt: bool = True) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = config or load_config()
    storage = StorageManager(cfg.db_path)
    mqtt_client = BuildPulseMqttClient(cfg, clock=clock, storage=storage)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        storage.start()
        if start_mqtt:
            mqtt_client.start()
        try:
            yield
        finally:
            if start_mqtt:
                mqtt_client.stop()
            storage.stop()

    fastapi_app = FastAPI(title="BuildPulse Backend", version="0.1.0", lifespan=lifespan)
    fastapi_app.state.config = cfg
    fastapi_app.state.mqtt_client = mqtt_client
    fastapi_app.state.storage = storage

    def _load_stub(filename: str) -> dict[str, Any]:
        if not cfg.stub_mode:
            raise HTTPException(status_code=501, detail="Stub mode is disabled")
        return json.loads((cfg.stub_dir / filename).read_text(encoding="utf-8"))

    @fastapi_app.get("/health")
    def get_health() -> dict[str, Any]:
        return mqtt_client.health_snapshot()

    for route_path, filename in STUB_ENDPOINTS:
        def _make_handler(stub_file: str) -> Callable[[], dict[str, Any]]:
            return lambda: _load_stub(stub_file)

        fastapi_app.add_api_route(route_path, _make_handler(filename), methods=["GET"])

    @fastapi_app.get("/api/history")
    def get_history(minutes: int = Query(default=cfg.history_default_minutes, ge=1, le=cfg.history_max_minutes)) -> dict[str, Any]:
        return _load_stub("history.json")

    @fastapi_app.get("/api/alerts")
    def get_alerts(limit: int = Query(default=cfg.alerts_default_limit, ge=1)) -> dict[str, Any]:
        return _load_stub("alerts.json")

    @fastapi_app.get("/api/baseline")
    def get_baseline() -> dict[str, Any]:
        active = get_active_baseline(storage, cfg.node_id, clock=clock)
        if active is not None:
            return active
        if cfg.stub_mode:
            return _load_stub("baseline.json")
        raise HTTPException(status_code=404, detail="No stable baseline available")

    return fastapi_app


app = create_app()

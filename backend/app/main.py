"""FastAPI entrypoint for the BuildPulse backend."""

from __future__ import annotations

import json
import time
from contextlib import asynccontextmanager
from typing import Any, Callable

from fastapi import FastAPI, Header, HTTPException, Query

from .alert_hook import AlertHook
from .api_queries import (
    build_alerts_response,
    build_explain_response,
    build_history_response,
    build_latest_response,
)
from .baselines import get_active_baseline
from .commands import CommandManager, WaitFn, default_wait
from .config import AppConfig, load_config
from .ml_advisor import MlAdvisor
from .mqtt_client import BuildPulseMqttClient
from .storage import StorageManager


def create_app(
    config: AppConfig | None = None,
    clock: Callable[[], float] = time.time,
    start_mqtt: bool = True,
    wait_fn: WaitFn = default_wait,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = config or load_config()
    storage = StorageManager(cfg.db_path)
    alert_hook = AlertHook(
        storage,
        clock=clock,
        provider_timeout_s=cfg.alerts.provider_timeout_s,
        shutdown_wait_s=cfg.alerts.shutdown_wait_s,
        notify_on_recovery=cfg.alerts.notify_on_recovery,
    )
    mqtt_client = BuildPulseMqttClient(cfg, clock=clock, storage=storage)
    if mqtt_client.risk_pipeline is not None:
        mqtt_client.risk_pipeline.on_result = alert_hook.on_risk_result
        mqtt_client.risk_pipeline.feature_windows_s = cfg.feature_windows_s
        mqtt_client.risk_pipeline.ml_advisor = MlAdvisor(
            cfg.ml_models_dir,
            enabled=cfg.ml.enabled,
            expected_windows_s=cfg.feature_windows_s,
            expected_schema_version=cfg.ml.feature_schema_version,
            enforce_baseline_match=cfg.ml.enforce_baseline_match,
            use_laser_features=cfg.ml.use_laser_features,
        )

    def _on_command_ack(cmd_payload: dict[str, Any], ack: dict[str, Any]) -> None:
        if cmd_payload.get("cmd") == "laser" and ack.get("ok") is True and mqtt_client.risk_pipeline is not None:
            mqtt_client.risk_pipeline.set_laser_enabled(bool(cmd_payload.get("value")))
    command_manager = CommandManager(
        cfg, storage, publish_fn=mqtt_client.publish_cmd,
        is_connected_fn=mqtt_client.is_connected, clock=clock, wait_fn=wait_fn,
        on_command_ack=_on_command_ack,
    )
    mqtt_client.on_ack_callback = command_manager.on_ack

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
            alert_hook.close()
            storage.stop()

    fastapi_app = FastAPI(title="BuildPulse Backend", version="0.1.0", lifespan=lifespan)
    fastapi_app.state.config = cfg
    fastapi_app.state.mqtt_client = mqtt_client
    fastapi_app.state.storage = storage
    fastapi_app.state.alert_hook = alert_hook
    fastapi_app.state.command_manager = command_manager

    def _load_stub(filename: str) -> dict[str, Any]:
        return json.loads((cfg.stub_dir / filename).read_text(encoding="utf-8"))

    @fastapi_app.get("/health")
    def get_health() -> dict[str, Any]:
        return mqtt_client.health_snapshot()

    @fastapi_app.get("/api/latest")
    def get_latest() -> dict[str, Any]:
        if cfg.stub_mode:
            return _load_stub("latest.json")
        return build_latest_response(storage, mqtt_client, cfg, clock=clock)

    @fastapi_app.get("/api/history")
    def get_history(
        minutes: int = Query(default=cfg.history_default_minutes, ge=1, le=cfg.history_max_minutes),
    ) -> dict[str, Any]:
        if cfg.stub_mode:
            return _load_stub("history.json")
        return build_history_response(storage, cfg, minutes, clock=clock)

    @fastapi_app.get("/api/explain")
    def get_explain() -> dict[str, Any]:
        if cfg.stub_mode:
            return _load_stub("explain.json")
        return build_explain_response(storage, mqtt_client, cfg, clock=clock)

    @fastapi_app.get("/api/alerts")
    def get_alerts(limit: int = Query(default=cfg.alerts_default_limit, ge=1)) -> dict[str, Any]:
        if cfg.stub_mode:
            return _load_stub("alerts.json")
        return build_alerts_response(storage, limit)

    @fastapi_app.get("/api/baseline")
    def get_baseline() -> dict[str, Any]:
        active = get_active_baseline(storage, cfg.node_id, clock=clock)
        if active is not None:
            return active
        if cfg.stub_mode:
            return _load_stub("baseline.json")
        raise HTTPException(status_code=404, detail="No stable baseline available")

    @fastapi_app.post("/api/cmd")
    def post_cmd(
        body: dict[str, Any],
        authorization: str | None = Header(default=None),
        x_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        return command_manager.send_command(body, authorization=authorization, api_key=x_api_key)

    return fastapi_app


app = create_app()

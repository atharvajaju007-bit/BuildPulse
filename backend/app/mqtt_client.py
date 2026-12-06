"""MQTT subscriber client for BuildPulse using paho-mqtt 2.x."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

import paho.mqtt.client as mqtt

from .baselines import get_active_baseline
from .config import AppConfig
from .risk_engine import RiskPipeline
from .storage import StorageManager
from .validation import TelemetryValidator

logger = logging.getLogger("buildpulse.mqtt")


def _configure_logging() -> None:
    if not logging.getLogger().handlers and not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


class BuildPulseMqttClient:
    """Manages MQTT connection, subscriptions, and health counters."""

    def __init__(
        self,
        config: AppConfig,
        clock: Callable[[], float] = time.time,
        storage: StorageManager | None = None,
    ) -> None:
        _configure_logging()
        self.config = config
        self._clock = clock
        self.storage = storage
        self.validator = TelemetryValidator(config, clock=clock)
        self.risk_pipeline = (
            RiskPipeline(storage, config.node_id, config.risk, clock=clock)
            if storage is not None
            else None
        )
        self._lock = threading.Lock()
        self._connected = False
        self._packets_received = 0
        self._packets_rejected = 0
        self._last_packet_ts: float | None = None
        self._started = False
        self.on_ack_callback: Callable[[bytes], None] | None = None
        self._stop_watchdog = threading.Event()
        self._watchdog_thread: threading.Thread | None = None

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=config.mqtt.client_id)
        self.client.reconnect_delay_set(
            min_delay=config.mqtt.reconnect_min_delay_s,
            max_delay=config.mqtt.reconnect_max_delay_s,
        )
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    @property
    def telemetry_topic(self) -> str:
        return f"{self.config.mqtt.topic_prefix}/{self.config.node_id}/telemetry"

    @property
    def vision_topic(self) -> str:
        return f"{self.config.mqtt.topic_prefix}/{self.config.node_id}/vision"

    @property
    def baseline_topic(self) -> str:
        return f"{self.config.mqtt.topic_prefix}/{self.config.node_id}/baseline"

    @property
    def status_topic(self) -> str:
        return f"{self.config.mqtt.topic_prefix}/{self.config.node_id}/status"

    @property
    def cmd_topic(self) -> str:
        return f"{self.config.mqtt.topic_prefix}/{self.config.node_id}/cmd"

    @property
    def ack_topic(self) -> str:
        return f"{self.config.mqtt.topic_prefix}/{self.config.node_id}/ack"

    def is_connected(self) -> bool:
        """Return current MQTT broker connection state."""
        with self._lock:
            return self._connected

    def publish_cmd(self, payload_json: str) -> bool:
        """Publish a command at QoS 1 and never retained; return True iff queued/accepted."""
        try:
            info = self.client.publish(self.cmd_topic, payload_json, qos=1, retain=False)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                logger.error("Failed to publish command on %s: rc=%s", self.cmd_topic, info.rc)
                return False
            return True
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to publish command on %s: %s", self.cmd_topic, exc)
            return False

    def subscribed_topics(self) -> list[str]:
        prefix = f"{self.config.mqtt.topic_prefix}/{self.config.node_id}"
        return [f"{prefix}/{suffix}" for suffix in self.config.mqtt.subscribe_topics]

    def start(self) -> None:
        if self._started:
            return
        self.client.connect_async(self.config.mqtt.host, self.config.mqtt.port, self.config.mqtt.keepalive_s)
        self.client.loop_start()
        self._stop_watchdog.clear()
        self._watchdog_thread = threading.Thread(target=self._watchdog_loop, name="stale-watchdog", daemon=True)
        self._watchdog_thread.start()
        self._started = True
        logger.info("MQTT client started for %s:%s", self.config.mqtt.host, self.config.mqtt.port)

    def stop(self) -> None:
        if not self._started:
            return
        self._stop_watchdog.set()
        if self._watchdog_thread is not None:
            self._watchdog_thread.join(timeout=2.0)
            self._watchdog_thread = None
        self.client.loop_stop()
        self.client.disconnect()
        with self._lock:
            self._connected = False
        self._started = False
        logger.info("MQTT client stopped")

    def health_snapshot(self) -> dict[str, Any]:
        """Return health metrics for GET /health."""
        now = self._clock()
        with self._lock:
            age = round(max(0.0, now - self._last_packet_ts), 3) if self._last_packet_ts is not None else None
            return {
                "mqtt_connected": self._connected,
                "packets_received": self._packets_received,
                "packets_rejected": self._packets_rejected,
                "last_packet_age_s": age,
            }

    def _on_connect(self, client: mqtt.Client, userdata: Any, flags: mqtt.ConnectFlags, reason_code: mqtt.ReasonCode, properties: mqtt.Properties | None) -> None:
        if reason_code.is_failure:
            logger.warning("MQTT connection failed: %s", reason_code)
            with self._lock:
                self._connected = False
            return
        with self._lock:
            self._connected = True
        for topic in self.subscribed_topics():
            client.subscribe(topic, qos=0)
            logger.info("Subscribed to %s", topic)

    def _on_disconnect(self, client: mqtt.Client, userdata: Any, flags: mqtt.DisconnectFlags, reason_code: mqtt.ReasonCode, properties: mqtt.Properties | None) -> None:
        with self._lock:
            self._connected = False
        logger.warning("MQTT disconnected: %s", reason_code)

    def check_stale_transition(self) -> dict[str, Any] | None:
        """Check whether telemetry went stale/offline and record NO DATA once."""
        if self.risk_pipeline is None:
            return None
        age = self.health_snapshot()["last_packet_age_s"]
        return self.risk_pipeline.check_no_data(self.validator, age)

    def _watchdog_loop(self) -> None:
        while not self._stop_watchdog.wait(timeout=self.config.stale_check_interval_s):
            self.check_stale_transition()

    def _on_message(self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        payload_text = msg.payload.decode("utf-8", errors="replace")
        logger.info("MQTT [%s] %s", msg.topic, payload_text)
        now = self._clock()
        rejected, update_live_ts = self._dispatch_message(msg.topic, msg.payload, payload_text, now)
        with self._lock:
            self._packets_received += 1
            if rejected:
                self._packets_rejected += 1
            if update_live_ts:
                self._last_packet_ts = now
        if msg.topic == self.status_topic:
            self.check_stale_transition()

    def _dispatch_message(self, topic: str, payload: bytes, payload_text: str, now: float) -> tuple[bool, bool]:
        if topic == self.status_topic:
            self.validator.set_status(payload_text)
            return False, False
        if topic == self.ack_topic:
            if self.on_ack_callback is not None:
                self.on_ack_callback(payload)
            return False, False
        if topic == self.telemetry_topic:
            result = self.validator.process_telemetry(payload)
            if self.storage is not None:
                if result.accepted and result.payload is not None:
                    self.storage.enqueue_telemetry(result.payload, recv_ts=now, raw_json=payload_text)
                    if self.risk_pipeline is not None and not result.buffered:
                        baseline = get_active_baseline(self.storage, self.config.node_id, clock=self._clock)
                        _, laser_health = self.risk_pipeline.fresh_vision(now)
                        health = dict(result.sensor_health)
                        health["laser"] = laser_health
                        self.risk_pipeline.on_live_telemetry(
                            result.payload, health, baseline,
                            node_online=self.validator.is_online(), last_live_age_s=0.0,
                        )
                else:
                    self.storage.enqueue_rejected(now, topic, result.reason or "rejected", payload_text)
            return (not result.accepted), (result.accepted and not result.buffered)

        handlers = {
            self.vision_topic: (self.validator.validate_vision, self._store_vision),
            self.baseline_topic: (self.validator.validate_baseline, lambda pkt: self.storage.enqueue_baseline(pkt, data_json=payload_text)),
        }
        if topic not in handlers:
            return False, False
        validate_fn, store_fn = handlers[topic]
        pkt, err = validate_fn(payload)
        if self.storage is not None:
            if pkt is not None:
                store_fn(pkt)
            else:
                self.storage.enqueue_rejected(now, topic, err or "rejected", payload_text)
        return (pkt is None), False

    def _store_vision(self, pkt: dict[str, Any]) -> None:
        now = self._clock()
        if self.storage is not None:
            self.storage.enqueue_vision(pkt, recv_ts=now)
        if self.risk_pipeline is not None:
            self.risk_pipeline.update_vision(pkt, recv_ts=now)

"""Configuration loader for the BuildPulse backend."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


def find_repo_root() -> Path:
    """Return the repository root path regardless of current working directory."""
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class MqttConfig:
    """MQTT broker and subscription settings."""

    host: str
    port: int
    keepalive_s: int
    topic_prefix: str
    client_id: str
    reconnect_min_delay_s: int
    reconnect_max_delay_s: int
    subscribe_topics: tuple[str, ...]


@dataclass(frozen=True)
class SensorRange:
    """Inclusive valid range for a telemetry field."""

    min_val: float
    max_val: float


@dataclass(frozen=True)
class RiskSensorConfig:
    """Scoring parameters for one risk contribution group (calibrated in H2)."""

    group: str
    weight: float
    direction: int
    min_spread: float
    z_warn: float
    z_crit: float


@dataclass(frozen=True)
class CorrelationConfig:
    """Rain-soil-tilt foundation risk correlation rule thresholds."""

    rain_window_min: float
    rain_wet_z: float
    soil_trend_min: float
    tilt_trend_min: float
    bonus_points: float
    trend_window_s: int


@dataclass(frozen=True)
class HysteresisConfig:
    """Persistence and hysteresis counts and margin."""

    raise_packets: int
    lower_packets: int
    margin: float


@dataclass(frozen=True)
class OverrideConfig:
    """Hard-override thresholds (calibrated in H2)."""

    gas_critical_raw: int
    gas_warmup_s: float
    water_critical_raw: int
    vib_spike_g: float
    tilt_change_deg: float


@dataclass(frozen=True)
class RiskConfig:
    """Risk engine cut-offs, correlation rule, and per-sensor scoring config."""

    max_live_age_s: float
    essential_sensors: tuple[str, ...]
    essential_min_ok: int
    moderate_cutoff: float
    high_cutoff: float
    critical_cutoff: float
    hysteresis: HysteresisConfig
    overrides: OverrideConfig
    correlation: CorrelationConfig
    sensors: dict[str, RiskSensorConfig]


@dataclass(frozen=True)
class CommandConfig:
    """Command dispatch, retry, auth, and ack timeout settings."""

    ack_timeout_s: float
    max_retries: int
    id_prefix: str
    id_start: int
    late_ack_window: int
    auth_token_env: str
    protected_commands: tuple[str, ...]
    require_auth: bool
    cmd_schema_path: Path
    ack_schema_path: Path
    auth_token: str | None = None


@dataclass(frozen=True)
class MlConfig:
    """Advisory ML loading and schema compatibility settings."""

    enabled: bool
    models_dir: Path
    feature_schema_version: int
    enforce_baseline_match: bool
    use_laser_features: bool


@dataclass(frozen=True)
class AlertsConfig:
    """Alert dispatch timeout, shutdown, and recovery settings."""

    provider_timeout_s: float
    shutdown_wait_s: float
    notify_on_recovery: bool


@dataclass(frozen=True)
class AppConfig:
    """Top-level backend configuration loaded from server_config.yaml."""

    repo_root: Path
    node_id: str
    mqtt: MqttConfig
    db_path: Path
    telemetry_schema_path: Path
    vision_schema_path: Path
    baseline_schema_path: Path
    telemetry_interval_s: float
    stale_intervals: int
    stale_check_interval_s: float
    stuck_window_packets: int
    feature_windows_s: tuple[int, ...]
    ml_models_dir: Path
    ml: MlConfig
    alerts: AlertsConfig
    expected_sensors: dict[str, bool]
    sensor_ranges: dict[str, SensorRange]
    stub_mode: bool
    stub_dir: Path
    history_default_minutes: int
    history_max_minutes: int
    history_max_points: int
    alerts_default_limit: int
    commands: CommandConfig
    risk: RiskConfig


def _resolve_path(repo_root: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else (repo_root / path).resolve()


def load_config(config_path: Path | None = None) -> AppConfig:
    """Load server_config.yaml into an AppConfig."""
    repo_root = find_repo_root()
    cfg_file = config_path or (repo_root / "backend" / "server_config.yaml")
    raw: dict[str, Any] = yaml.safe_load(cfg_file.read_text(encoding="utf-8"))
    m, t, a, r, c = raw["mqtt"], raw["timing"], raw["api"], raw["risk"], raw["commands"]
    v = raw["validation"]
    ml_raw = raw.get("ml", {})
    al_raw = raw.get("alerts", {})
    ml_models_dir = _resolve_path(repo_root, str(ml_raw.get("models_dir", "ml/models")))
    ml_cfg = MlConfig(
        enabled=bool(ml_raw.get("enabled", True)),
        models_dir=ml_models_dir,
        feature_schema_version=int(ml_raw.get("feature_schema_version", 2)),
        enforce_baseline_match=bool(ml_raw.get("enforce_baseline_match", True)),
        use_laser_features=bool(ml_raw.get("use_laser_features", False)),
    )
    alerts_cfg = AlertsConfig(
        provider_timeout_s=float(al_raw.get("provider_timeout_s", 3.0)),
        shutdown_wait_s=float(al_raw.get("shutdown_wait_s", 1.0)),
        notify_on_recovery=bool(al_raw.get("notify_on_recovery", True)),
    )
    cmd_cfg = CommandConfig(
        ack_timeout_s=float(c["ack_timeout_s"]),
        max_retries=int(c["max_retries"]),
        id_prefix=str(c["id_prefix"]),
        id_start=int(c["id_start"]),
        late_ack_window=int(c.get("late_ack_window", 64)),
        auth_token_env=str(c.get("auth_token_env", "BUILDPULSE_CMD_TOKEN")),
        protected_commands=tuple(str(x) for x in c.get("protected_commands", ("rebaseline", "mode", "laser"))),
        require_auth=bool(c.get("require_auth", True)),
        cmd_schema_path=_resolve_path(repo_root, str(v["cmd_schema"])),
        ack_schema_path=_resolve_path(repo_root, str(v["ack_schema"])),
    )
    cutoffs, corr, hyst, ovr = r["level_cutoffs"], r["correlation"], r["hysteresis"], r["overrides"]
    risk_cfg = RiskConfig(
        max_live_age_s=float(r["max_live_age_s"]),
        essential_sensors=tuple(str(x) for x in r["essential_sensors"]),
        essential_min_ok=int(r["essential_min_ok"]),
        moderate_cutoff=float(cutoffs["moderate"]),
        high_cutoff=float(cutoffs["high"]),
        critical_cutoff=float(cutoffs["critical"]),
        hysteresis=HysteresisConfig(
            raise_packets=int(hyst["raise_packets"]),
            lower_packets=int(hyst["lower_packets"]),
            margin=float(hyst["margin"]),
        ),
        overrides=OverrideConfig(
            gas_critical_raw=int(ovr["gas_critical_raw"]),
            gas_warmup_s=float(ovr["gas_warmup_s"]),
            water_critical_raw=int(ovr["water_critical_raw"]),
            vib_spike_g=float(ovr["vib_spike_g"]),
            tilt_change_deg=float(ovr["tilt_change_deg"]),
        ),
        correlation=CorrelationConfig(
            rain_window_min=float(corr["rain_window_min"]),
            rain_wet_z=float(corr["rain_wet_z"]),
            soil_trend_min=float(corr["soil_trend_min"]),
            tilt_trend_min=float(corr["tilt_trend_min"]),
            bonus_points=float(corr["bonus_points"]),
            trend_window_s=int(corr["trend_window_s"]),
        ),
        sensors={
            name: RiskSensorConfig(
                group=str(s["group"]), weight=float(s["weight"]), direction=int(s["direction"]),
                min_spread=float(s["min_spread"]), z_warn=float(s["z_warn"]), z_crit=float(s["z_crit"]),
            )
            for name, s in r["sensors"].items()
        },
    )
    return AppConfig(
        repo_root=repo_root,
        node_id=str(raw["node_id"]),
        mqtt=MqttConfig(
            host=str(m["host"]),
            port=int(m["port"]),
            keepalive_s=int(m["keepalive_s"]),
            topic_prefix=str(m["topic_prefix"]),
            client_id=str(m["client_id"]),
            reconnect_min_delay_s=int(m["reconnect_min_delay_s"]),
            reconnect_max_delay_s=int(m["reconnect_max_delay_s"]),
            subscribe_topics=tuple(str(x) for x in m["subscribe_topics"]),
        ),
        db_path=_resolve_path(repo_root, str(raw["storage"]["db_path"])),
        telemetry_schema_path=_resolve_path(repo_root, str(raw["validation"]["telemetry_schema"])),
        vision_schema_path=_resolve_path(repo_root, str(raw["validation"]["vision_schema"])),
        baseline_schema_path=_resolve_path(repo_root, str(raw["validation"]["baseline_schema"])),
        telemetry_interval_s=float(t["telemetry_interval_s"]),
        stale_intervals=int(t["stale_intervals"]),
        stale_check_interval_s=float(t.get("stale_check_interval_s", 1.0)),
        stuck_window_packets=int(t["stuck_window_packets"]),
        feature_windows_s=tuple(int(w) for w in raw.get("features", {}).get("windows_s", (30, 300, 1800))),
        ml_models_dir=ml_models_dir,
        ml=ml_cfg,
        alerts=alerts_cfg,
        expected_sensors={k: bool(v) for k, v in raw["expected_sensors"].items()},
        sensor_ranges={
            k: SensorRange(float(b["min"]), float(b["max"]))
            for k, b in raw["sensor_ranges"].items()
        },
        stub_mode=bool(a["stub_mode"]),
        stub_dir=_resolve_path(repo_root, str(a["stub_dir"])),
        history_default_minutes=int(a["history_default_minutes"]),
        history_max_minutes=int(a["history_max_minutes"]),
        history_max_points=int(a.get("history_max_points", 720)),
        alerts_default_limit=int(a["alerts_default_limit"]),
        commands=cmd_cfg,
        risk=risk_cfg,
    )

"""Load application settings from environment variables / .env."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # MQTT settings (confirmed with TV2 for Wokwi integration; override in .env for local Mosquitto)
    mqtt_host: str = "broker.hivemq.com"
    mqtt_port: int = 1883
    mqtt_broker_host: str = ""
    mqtt_broker_port: int | None = None
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_client_id: str = "tv3_nhom_iot_2026_subscriber"
    mqtt_keepalive: int = 60
    mqtt_topic_measurement: str = "nhom_iot_2026/health/+/measurement"
    mqtt_topic: str = ""
    mqtt_topic_status: str = "nhom_iot_2026/health/+/status"
    mqtt_qos: int = Field(default=0, ge=0, le=2)

    mqtt_tls_enabled: bool = False
    mqtt_ca_certs: str = ""
    mqtt_reconnect_min_delay: int = Field(default=1, ge=1)
    mqtt_reconnect_max_delay: int = Field(default=30, ge=1)

    # Logging & Spool
    log_level: str = "INFO"
    log_file: str = "logs/backend.log"
    rejected_log_path: str = "logs/rejected.jsonl"
    recv_log_path: str = "logs/recv_log.csv"
    spool_path: str = "logs/spool.jsonl"

    # Storage (SQLite for independent TV3 tests; switch to mssql after TV4 schema confirmation)
    database_backend: str = "sqlite"
    sqlite_path: str = "data/health.db"
    mssql_connection_string: str = ""

    # Device online/stale/offline thresholds in seconds (aligned with TV4: 10s / 30s for 4s interval)
    device_online_max_age_s: float = Field(default=10.0, gt=0)
    device_stale_max_age_s: float = Field(default=30.0, gt=0)

    @property
    def effective_mqtt_host(self) -> str:
        return self.mqtt_broker_host.strip() or self.mqtt_host.strip()

    @property
    def effective_mqtt_port(self) -> int:
        return self.mqtt_broker_port if self.mqtt_broker_port is not None else self.mqtt_port

    @property
    def effective_mqtt_topic(self) -> str:
        return self.mqtt_topic.strip() or self.mqtt_topic_measurement.strip()

    @property
    def effective_mqtt_status_topic(self) -> str:
        return self.mqtt_topic_status.strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()

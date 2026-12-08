"""Repository interface and shared helpers for processed physiological measurements."""
from abc import ABC, abstractmethod
from datetime import datetime, timezone

from app.schemas import ProcessedMeasurement


def to_naive_utc(dt: datetime) -> datetime:
    """Convert any datetime to timezone-naive UTC (matching SQL Server DATETIME2(3))."""
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def format_utc_z(value: datetime | str | None) -> str | None:
    """Format a UTC datetime or ISO string with trailing 'Z'."""
    if value is None:
        return None
    if isinstance(value, str):
        return value if value.endswith("Z") else f"{value}Z"
    dt = to_naive_utc(value)
    return dt.isoformat(timespec="milliseconds") + "Z"


def compute_node_status(age_seconds: float, online_max: float, stale_max: float) -> str:
    if age_seconds <= online_max:
        return "online"
    if age_seconds <= stale_max:
        return "stale"
    return "offline"


class MeasurementRepository(ABC):
    @abstractmethod
    def save(self, measurement: ProcessedMeasurement) -> bool:
        """Persist measurement idempotently; return False if duplicate."""
        raise NotImplementedError

    @abstractmethod
    def ping(self) -> bool:
        """Return True if database connection is healthy."""
        raise NotImplementedError

    @abstractmethod
    def latest(
        self,
        limit: int = 100,
        offset: int = 0,
        device_id: str | None = None,
        from_ts: datetime | None = None,
        to_ts: datetime | None = None,
        valid_only: bool = False,
        ascending: bool = False,
    ) -> list[dict]:
        """Query measurements with optional filters and ordering."""
        raise NotImplementedError

    @abstractmethod
    def latest_by_device(self, device_id: str) -> dict | None:
        """Return the latest measurement dict for a device, or None."""
        raise NotImplementedError

    @abstractmethod
    def list_devices_status(
        self,
        online_max_age_s: float = 10.0,
        stale_max_age_s: float = 30.0,
    ) -> list[dict]:
        """Return per-device status summary aligned with TV4 Section 5."""
        raise NotImplementedError

    @abstractmethod
    def update_device_lwt_status(
        self,
        device_id: str,
        lwt_status: str,
        updated_at: datetime,
    ) -> None:
        """Record MQTT online/offline LWT status for a device."""
        raise NotImplementedError

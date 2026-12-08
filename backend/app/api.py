"""FastAPI REST API for TV3 backend aligned with TV4 integration spec (Section 5)."""
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query

from app.config import Settings, get_settings
from app.storage.base import (
    MeasurementRepository,
    compute_node_status,
    format_utc_z,
)
from app.storage.mssql_repo import MSSQLRepository
from app.storage.sqlite_repo import SQLiteRepository

app = FastAPI(title="IoT Health Backend API (TV3)", version="0.3.0")


def get_repo(settings: Settings = Depends(get_settings)) -> MeasurementRepository:
    if settings.database_backend.strip().lower() == "mssql":
        return MSSQLRepository(settings.mssql_connection_string)
    return SQLiteRepository(settings.sqlite_path)


def _compute_age_and_status(
    received_at_value: object,
    online_max: float,
    stale_max: float,
) -> tuple[float | None, str]:
    if received_at_value is None:
        return None, "offline"
    if isinstance(received_at_value, datetime):
        dt = received_at_value
    else:
        dt = datetime.fromisoformat(str(received_at_value).replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    age_s = max(0.0, (now - dt).total_seconds())
    return round(age_s, 2), compute_node_status(age_s, online_max, stale_max)


@app.get("/health")
def health(
    settings: Settings = Depends(get_settings),
    repo: MeasurementRepository = Depends(get_repo),
):
    db_ok = repo.ping()
    payload = {
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "database_backend": settings.database_backend,
        "mqtt": "external_process",
        "time_utc": format_utc_z(datetime.now(timezone.utc)),
    }
    if not db_ok:
        raise HTTPException(status_code=503, detail=payload)
    return payload


@app.get("/measurements")
def legacy_measurements(
    limit: int = Query(default=100, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    device_id: str | None = Query(default=None),
    valid_only: bool = Query(default=False),
    repo: MeasurementRepository = Depends(get_repo),
):
    try:
        return repo.latest(
            limit=limit,
            offset=offset,
            device_id=device_id,
            valid_only=valid_only,
            ascending=False,
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@app.get("/api/v1/measurements")
def measurements(
    limit: int = Query(default=100, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    device_id: str | None = Query(default=None),
    from_ts: datetime | None = Query(default=None, alias="from"),
    to_ts: datetime | None = Query(default=None, alias="to"),
    valid_only: bool = Query(default=False),
    repo: MeasurementRepository = Depends(get_repo),
):
    try:
        items = repo.latest(
            limit=limit,
            offset=offset,
            device_id=device_id,
            from_ts=from_ts,
            to_ts=to_ts,
            valid_only=valid_only,
            ascending=True,
        )
        return {"device_id": device_id, "count": len(items), "items": items}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@app.get("/api/v1/measurements/latest")
def latest_measurement(
    device_id: str | None = Query(default=None),
    repo: MeasurementRepository = Depends(get_repo),
):
    try:
        rows = repo.latest(limit=1, device_id=device_id, ascending=False)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if not rows:
        raise HTTPException(status_code=404, detail="No measurements found")
    return rows[0]


@app.get("/api/v1/devices")
@app.get("/api/v1/devices/status")
def devices_status(
    settings: Settings = Depends(get_settings),
    repo: MeasurementRepository = Depends(get_repo),
):
    try:
        items = repo.list_devices_status(
            online_max_age_s=settings.device_online_max_age_s,
            stale_max_age_s=settings.device_stale_max_age_s,
        )
        return {"items": items}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@app.get("/api/v1/devices/{device_id}/latest")
def device_latest(
    device_id: str,
    settings: Settings = Depends(get_settings),
    repo: MeasurementRepository = Depends(get_repo),
):
    try:
        row = repo.latest_by_device(device_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc

    if row is None:
        raise HTTPException(status_code=404, detail=f"No measurements for device '{device_id}'")
    age_s, status = _compute_age_and_status(
        row.get("received_at"),
        settings.device_online_max_age_s,
        settings.device_stale_max_age_s,
    )
    return {**row, "age_seconds": age_s, "node_status": status}

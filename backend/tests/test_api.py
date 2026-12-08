from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
import pytest

from app.api import (
    app,
    device_latest,
    devices_status,
    health,
    latest_measurement,
    legacy_measurements,
    measurements,
)
from app.config import Settings
from app.schemas import ProcessedMeasurement
from app.storage.sqlite_repo import SQLiteRepository


def test_api_routes_aligned_with_tv4_contract(tmp_path):
    db_path = str(tmp_path / "api_test.db")
    repo = SQLiteRepository(db_path)
    settings = Settings(
        sqlite_path=db_path,
        database_backend="sqlite",
        device_online_max_age_s=10.0,
        device_stale_max_age_s=30.0,
    )

    schema = app.openapi()
    assert "/health" in schema["paths"]
    assert "/api/v1/measurements/latest" in schema["paths"]
    assert "/api/v1/measurements" in schema["paths"]
    assert "/api/v1/devices/status" in schema["paths"]

    h = health(settings=settings, repo=repo)
    assert h["status"] == "ok"
    assert h["db"] == "ok"
    assert h["time_utc"].endswith("Z")

    empty_hist = measurements(
        limit=100,
        offset=0,
        device_id="esp32_tv2",
        from_ts=None,
        to_ts=None,
        valid_only=False,
        repo=repo,
    )
    assert empty_hist == {"device_id": "esp32_tv2", "count": 0, "items": []}

    with pytest.raises(HTTPException) as exc1:
        latest_measurement(device_id=None, repo=repo)
    assert exc1.value.status_code == 404

    with pytest.raises(HTTPException) as exc2:
        device_latest(device_id="esp32_tv2", settings=settings, repo=repo)
    assert exc2.value.status_code == 404

    t0 = datetime.now(timezone.utc) - timedelta(seconds=8)
    t1 = datetime.now(timezone.utc)
    repo.save(
        ProcessedMeasurement(
            device_id="esp32_tv2",
            boot_id="a1b2c3d4",
            sequence=1,
            uptime_ms=4000,
            case="Clean 75 bpm",
            measured_at=t0,
            received_at=t0,
            heart_rate_bpm=74.8,
            spo2_percent=99.6,
            signal_quality="good",
            measurement_valid=True,
            error_code=0,
        )
    )
    repo.save(
        ProcessedMeasurement(
            device_id="esp32_tv2",
            boot_id="a1b2c3d4",
            sequence=2,
            uptime_ms=8000,
            case="No Finger",
            measured_at=t1,
            received_at=t1,
            heart_rate_bpm=0.0,
            spo2_percent=0.0,
            signal_quality="no_signal",
            measurement_valid=False,
            error_code=1,
        )
    )

    latest = latest_measurement(device_id="esp32_tv2", repo=repo)
    assert latest["sequence"] == 2
    assert latest["sim_case"] == "No Finger"
    assert latest["heart_rate_bpm"] is None
    assert latest["measurement_valid"] is False
    assert latest["measured_at"].endswith("Z")

    dev_latest = device_latest(device_id="esp32_tv2", settings=settings, repo=repo)
    assert dev_latest["node_status"] == "online"

    devs = devices_status(settings=settings, repo=repo)
    assert len(devs["items"]) == 1
    assert devs["items"][0]["status"] == "online"
    assert devs["items"][0]["last_boot_id"] == "a1b2c3d4"
    assert devs["items"][0]["last_sequence"] == 2

    hist = measurements(
        limit=10,
        offset=0,
        device_id="esp32_tv2",
        from_ts=None,
        to_ts=None,
        valid_only=False,
        repo=repo,
    )
    assert hist["count"] == 2
    assert [r["sequence"] for r in hist["items"]] == [1, 2]  # ascending per TV4 spec

    legacy = legacy_measurements(limit=10, offset=0, device_id="esp32_tv2", valid_only=True, repo=repo)
    assert len(legacy) == 1
    assert legacy[0]["sequence"] == 1

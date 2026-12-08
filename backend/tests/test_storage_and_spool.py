from datetime import datetime, timedelta, timezone

from app.schemas import ProcessedMeasurement
from app.spool import JsonlSpool
from app.storage.sqlite_repo import SQLiteRepository


def make_record(device_id="esp32_tv2", boot_id="B1", sequence=1, valid=True, age_s=0):
    now = datetime.now(timezone.utc) - timedelta(seconds=age_s)
    return ProcessedMeasurement(
        device_id=device_id,
        boot_id=boot_id,
        sequence=sequence,
        uptime_ms=sequence * 4000,
        case="Clean 75 bpm" if valid else "No Finger",
        measured_at=now,
        received_at=now,
        heart_rate_bpm=75.0 if valid else 0.0,
        spo2_percent=99.0 if valid else 0.0,
        signal_quality="good" if valid else "no_signal",
        measurement_valid=valid,
        error_code=0 if valid else 1,
    )


def test_sqlite_repo_idempotent_with_boot_id_and_null_invalid(tmp_path):
    repo = SQLiteRepository(str(tmp_path / "test.db"))
    assert repo.ping() is True

    r1 = make_record(boot_id="BOOT1", sequence=1, valid=True)
    assert repo.save(r1) is True
    assert repo.save(r1) is False  # duplicate (device_id, boot_id, sequence)

    # Reboot with new boot_id resets sequence=1 cleanly
    r2 = make_record(boot_id="BOOT2", sequence=1, valid=False)
    assert repo.save(r2) is True

    rows = repo.latest(limit=10)
    assert len(rows) == 2
    invalid_row = next(r for r in rows if r["boot_id"] == "BOOT2")
    assert invalid_row["sim_case"] == "No Finger"
    assert invalid_row["measurement_valid"] is False
    assert invalid_row["heart_rate_bpm"] is None
    assert invalid_row["spo2_percent"] is None
    assert invalid_row["error_code"] == 1


def test_sqlite_repo_filters_and_10s_30s_device_status(tmp_path):
    repo = SQLiteRepository(str(tmp_path / "test.db"))
    repo.save(make_record(device_id="d_online", sequence=1, age_s=2))
    repo.save(make_record(device_id="d_stale", sequence=1, age_s=18))
    repo.save(make_record(device_id="d_offline", sequence=1, age_s=45))

    statuses = {s["device_id"]: s for s in repo.list_devices_status(online_max_age_s=10.0, stale_max_age_s=30.0)}
    assert statuses["d_online"]["status"] == "online"
    assert statuses["d_stale"]["status"] == "stale"
    assert statuses["d_offline"]["status"] == "offline"


def test_spool_append_and_replay(tmp_path):
    repo = SQLiteRepository(str(tmp_path / "test.db"))
    spool = JsonlSpool(str(tmp_path / "spool.jsonl"))

    spool.append(make_record(sequence=10))
    spool.append(make_record(sequence=11))
    assert spool.pending_count() == 2

    replayed, remaining = spool.replay(repo)
    assert replayed == 2
    assert remaining == 0
    assert spool.pending_count() == 0
    assert len(repo.latest(limit=10)) == 2

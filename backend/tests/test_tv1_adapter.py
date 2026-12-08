import json
from pathlib import Path

from app.schemas import RawSignalPayload
from app.tv1_adapter import (
    build_processed_measurement,
    map_error_code_to_signal_quality,
    run_tv1_processing,
)


def test_tv1_adapter_on_clean_75_sample():
    raw = json.loads(Path("samples/clean_75.json").read_text(encoding="utf-8"))
    payload = RawSignalPayload.model_validate(raw)
    result = run_tv1_processing(payload)

    assert result.is_valid is True
    assert result.error_code == 0
    assert result.hr is not None and 70.0 <= result.hr <= 80.0
    assert result.spo2 is not None and 70.0 <= result.spo2 <= 100.0

    record = build_processed_measurement(payload, result)
    assert record.heart_rate_bpm == result.hr
    assert record.spo2_percent == result.spo2
    assert record.signal_quality == "good"
    assert record.measurement_valid is True


def test_tv1_adapter_no_finger_maps_zero_sentinels_to_null():
    payload = RawSignalPayload(
        schema_version="1.0",
        device_id="esp32_tv2",
        boot_id="BOOT01",
        sequence=1,
        uptime_ms=4000,
        case="No Finger",
        fs=100,
        sample_count=400,
        red=[4500] * 400,
        ir=[5000] * 400,
    )
    result = run_tv1_processing(payload)
    assert result.is_valid is False
    assert result.error_code == 1
    assert result.hr is None
    assert result.spo2 is None

    record = build_processed_measurement(payload, result)
    assert record.measurement_valid is False
    assert record.heart_rate_bpm is None
    assert record.spo2_percent is None
    assert record.signal_quality == "no_signal"


def test_signal_quality_mapping():
    assert map_error_code_to_signal_quality(True, 0) == "good"
    assert map_error_code_to_signal_quality(False, 1) == "no_signal"
    assert map_error_code_to_signal_quality(False, 2) == "poor"
    assert map_error_code_to_signal_quality(False, None) == "unknown"

import json
from pathlib import Path

import pytest

from app.schemas import ReasonCode, TV1ProcessingResult, ValidationStatus
from app.validator import (
    RejectedMessageLogger,
    extract_device_id_from_topic,
    validate_payload,
)


def make_valid_payload(**overrides):
    base = {
        "schema_version": "1.0",
        "device_id": "esp32_tv2",
        "boot_id": "A1B2C3D4",
        "sequence": 1,
        "uptime_ms": 4200,
        "case": "Clean 75 bpm",
        "fs": 100,
        "sample_count": 4,
        "red": [95000, 95010, 95020, 95015],
        "ir": [110000, 110020, 110040, 110010],
    }
    base.update(overrides)
    return base


def test_valid_payload_and_clean_75_sample():
    clean_path = Path("samples/clean_75.json")
    result = validate_payload(clean_path.read_bytes(), expected_device_id="esp32_tv2")
    assert result.valid is True
    assert result.status == ValidationStatus.ACCEPTED
    assert result.data is not None
    assert result.data.fs == 100
    assert result.data.sample_count == 400
    assert len(result.data.red) == 400
    assert len(result.data.ir) == 400
    assert result.received_at.tzinfo is not None


def test_case_field_is_optional():
    payload = make_valid_payload()
    del payload["case"]
    result = validate_payload(json.dumps(payload))
    assert result.valid is True
    assert result.data is not None
    assert result.data.case is None


def test_case_field_accepts_null():
    result = validate_payload(json.dumps(make_valid_payload(case=None)))
    assert result.valid is True


def test_invalid_utf8():
    result = validate_payload(b"\xff\xfe\x00")
    assert result.valid is False
    assert result.status == ValidationStatus.REJECTED
    assert ReasonCode.INVALID_UTF8 in result.reason_codes


def test_invalid_json_and_empty_payload():
    for raw in (b"{not json", b""):
        result = validate_payload(raw)
        assert result.valid is False
        assert ReasonCode.INVALID_JSON in result.reason_codes


def test_non_object_json_root():
    for raw in ("[1, 2, 3]", '"hello"', "123"):
        result = validate_payload(raw)
        assert result.valid is False
        assert ReasonCode.WRONG_ROOT_TYPE in result.reason_codes


@pytest.mark.parametrize(
    "missing_key",
    ["schema_version", "device_id", "boot_id", "sequence", "uptime_ms", "fs", "sample_count", "red", "ir"],
)
def test_missing_required_fields(missing_key):
    payload = make_valid_payload()
    del payload[missing_key]
    result = validate_payload(json.dumps(payload))
    assert result.valid is False
    assert ReasonCode.MISSING_FIELD in result.reason_codes


def test_invalid_schema_version():
    result = validate_payload(json.dumps(make_valid_payload(schema_version="2.0")))
    assert result.valid is False
    assert ReasonCode.INVALID_SCHEMA_VERSION in result.reason_codes


def test_extra_field_forbidden():
    result = validate_payload(json.dumps(make_valid_payload(unexpected=1)))
    assert result.valid is False
    assert ReasonCode.EXTRA_FIELD in result.reason_codes


def test_length_mismatch_red_and_ir():
    res_red = validate_payload(json.dumps(make_valid_payload(sample_count=4, red=[1, 2, 3])))
    assert res_red.valid is False
    assert ReasonCode.LENGTH_MISMATCH in res_red.reason_codes

    res_ir = validate_payload(json.dumps(make_valid_payload(sample_count=4, ir=[1, 2])))
    assert res_ir.valid is False
    assert ReasonCode.LENGTH_MISMATCH in res_ir.reason_codes


def test_bool_is_rejected_for_integer_fields():
    result = validate_payload(json.dumps(make_valid_payload(sequence=True)))
    assert result.valid is False
    assert ReasonCode.WRONG_TYPE in result.reason_codes


def test_wrong_type_string_instead_of_int():
    result = validate_payload(json.dumps(make_valid_payload(fs="100")))
    assert result.valid is False
    assert ReasonCode.WRONG_TYPE in result.reason_codes


def test_negative_or_out_of_range_values():
    for bad in (
        make_valid_payload(sequence=-1),
        make_valid_payload(uptime_ms=-10),
        make_valid_payload(fs=0),
        make_valid_payload(red=[-1, 2, 3, 4]),
        make_valid_payload(device_id="bad/id"),
    ):
        result = validate_payload(json.dumps(bad))
        assert result.valid is False
        assert ReasonCode.OUT_OF_RANGE in result.reason_codes


def test_device_id_topic_extraction_and_mismatch():
    assert extract_device_id_from_topic("iot/health/esp32_tv2/measurement") == "esp32_tv2"
    assert extract_device_id_from_topic("iot/health/esp32_tv2/other") is None

    result = validate_payload(
        json.dumps(make_valid_payload(device_id="esp32_tv2")),
        expected_device_id="esp32_other",
    )
    assert result.valid is False
    assert ReasonCode.DEVICE_MISMATCH in result.reason_codes


def test_invalid_samples_file_all_rejected():
    lines = Path("samples/invalid_samples.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 10
    for line in lines:
        assert validate_payload(line).valid is False


def test_rejected_message_logger_writes_jsonl(tmp_path):
    log_file = tmp_path / "rejected.jsonl"
    rej_logger = RejectedMessageLogger(path=str(log_file), preview_limit=20)
    raw = b"{broken json payload longer than 20 chars"
    res = validate_payload(raw)
    rej_logger.log("iot/health/esp32_tv2/measurement", raw, res)

    saved = json.loads(log_file.read_text(encoding="utf-8").strip())
    assert saved["status"] == "REJECTED"
    assert saved["reason_codes"] == ["INVALID_JSON"]
    assert len(saved["payload_preview"]) == 20


def test_tv1_output_contract_model():
    valid = TV1ProcessingResult(hr=75.0, spo2=97.0, is_valid=True, error_code=None)
    invalid = TV1ProcessingResult(hr=None, spo2=None, is_valid=False, error_code="NO_FINGER")
    assert valid.is_valid is True
    assert invalid.error_code == "NO_FINGER"

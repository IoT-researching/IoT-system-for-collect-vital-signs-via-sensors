"""Parse JSON, validate against the agreed TV2->TV3 schema, and log rejected payloads."""
from datetime import datetime, timezone
import json
from pathlib import Path

from pydantic import ValidationError

from app.schemas import (
    RawSignalPayload,
    ReasonCode,
    ValidationResult,
    ValidationStatus,
)


def extract_device_id_from_topic(
    topic: str,
    topic_pattern: str = "iot/health/+/measurement",
) -> str | None:
    """Extract device_id at the '+' wildcard segment if topic matches topic_pattern."""
    pattern_parts = topic_pattern.split("/")
    topic_parts = topic.split("/")
    if "+" not in pattern_parts or len(pattern_parts) != len(topic_parts):
        return None
    for pat, part in zip(pattern_parts, topic_parts):
        if pat != "+" and pat != part:
            return None
    idx = pattern_parts.index("+")
    candidate = topic_parts[idx].strip()
    return candidate or None


def _map_pydantic_error_to_reason(err: dict) -> ReasonCode:
    err_type = err.get("type", "")
    msg = str(err.get("msg", ""))
    loc = tuple(str(x) for x in err.get("loc", ()))

    if err_type == "missing":
        return ReasonCode.MISSING_FIELD
    if err_type == "extra_forbidden":
        return ReasonCode.EXTRA_FIELD
    if "schema_version must be" in msg or loc == ("schema_version",):
        if "type" in err_type:
            return ReasonCode.WRONG_TYPE
        return ReasonCode.INVALID_SCHEMA_VERSION
    if "does not match sample_count" in msg:
        return ReasonCode.LENGTH_MISMATCH
    if any(
        token in err_type
        for token in (
            "type",
            "int_from_float",
            "list_type",
            "string_type",
            "int_type",
        )
    ):
        return ReasonCode.WRONG_TYPE
    return ReasonCode.OUT_OF_RANGE


def _rejected(
    reason_codes: list[ReasonCode],
    errors: list[str],
    received_at: datetime,
) -> ValidationResult:
    deduped_codes = list(dict.fromkeys(reason_codes))
    return ValidationResult(
        valid=False,
        status=ValidationStatus.REJECTED,
        data=None,
        reason_codes=deduped_codes,
        errors=errors,
        received_at=received_at,
    )


def validate_payload(
    payload: bytes | str,
    expected_device_id: str | None = None,
) -> ValidationResult:
    """Safely decode, parse JSON, validate RawSignalPayload, and verify topic device_id."""
    received_at = datetime.now(timezone.utc)

    if isinstance(payload, bytes):
        try:
            raw = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            return _rejected([ReasonCode.INVALID_UTF8], [str(exc)], received_at)
    elif isinstance(payload, str):
        raw = payload
    else:
        return _rejected(
            [ReasonCode.WRONG_TYPE],
            [f"Expected bytes or str, got {type(payload).__name__}"],
            received_at,
        )

    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        return _rejected([ReasonCode.INVALID_JSON], [str(exc)], received_at)

    if not isinstance(obj, dict):
        return _rejected(
            [ReasonCode.WRONG_ROOT_TYPE],
            [f"JSON root must be an object, got {type(obj).__name__}"],
            received_at,
        )

    try:
        data = RawSignalPayload.model_validate(obj)
    except ValidationError as exc:
        codes = [_map_pydantic_error_to_reason(e) for e in exc.errors()]
        errors = [
            f"{'.'.join(map(str, e['loc'])) or 'root'}: {e['msg']}"
            for e in exc.errors()
        ]
        return _rejected(codes, errors, received_at)

    if expected_device_id is not None and data.device_id != expected_device_id:
        return _rejected(
            [ReasonCode.DEVICE_MISMATCH],
            [
                f"Topic device_id '{expected_device_id}' does not match "
                f"payload device_id '{data.device_id}'"
            ],
            received_at,
        )

    return ValidationResult(
        valid=True,
        status=ValidationStatus.ACCEPTED,
        data=data,
        reason_codes=[],
        errors=[],
        received_at=received_at,
    )


class RejectedMessageLogger:
    """Append rejected MQTT messages to a JSONL file with truncated payload previews."""

    def __init__(self, path: str = "logs/rejected.jsonl", preview_limit: int = 500):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.preview_limit = preview_limit

    def log(
        self,
        topic: str,
        raw_payload: bytes | str,
        result: ValidationResult,
    ) -> None:
        if isinstance(raw_payload, bytes):
            preview = raw_payload.decode("utf-8", errors="replace")[: self.preview_limit]
        else:
            preview = raw_payload[: self.preview_limit]

        record = {
            "received_at": result.received_at.isoformat(),
            "topic": topic,
            "status": result.status.value,
            "reason_codes": [code.value for code in result.reason_codes],
            "errors": result.errors,
            "payload_preview": preview,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

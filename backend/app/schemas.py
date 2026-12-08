"""Pydantic models for agreed TV2->TV3 raw payloads, TV1 output contract, and processed DB records."""
from datetime import datetime, timezone
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator


NonNegativeInt = Annotated[StrictInt, Field(ge=0)]
SampleInt = Annotated[StrictInt, Field(ge=0)]


class ValidationStatus(str, Enum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class ReasonCode(str, Enum):
    INVALID_UTF8 = "INVALID_UTF8"
    INVALID_JSON = "INVALID_JSON"
    WRONG_ROOT_TYPE = "WRONG_ROOT_TYPE"
    MISSING_FIELD = "MISSING_FIELD"
    WRONG_TYPE = "WRONG_TYPE"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    LENGTH_MISMATCH = "LENGTH_MISMATCH"
    INVALID_SCHEMA_VERSION = "INVALID_SCHEMA_VERSION"
    EXTRA_FIELD = "EXTRA_FIELD"
    DEVICE_MISMATCH = "DEVICE_MISMATCH"
    DUPLICATE = "DUPLICATE"


class RawSignalPayload(BaseModel):
    """Agreed TV2 -> TV3 raw RED/IR signal payload (schema_version 1.0)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: StrictStr = Field(min_length=1, max_length=16)
    device_id: StrictStr = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    boot_id: StrictStr = Field(min_length=1, max_length=64)
    sequence: NonNegativeInt
    uptime_ms: NonNegativeInt
    case: StrictStr | None = Field(default=None, max_length=128)
    fs: StrictInt = Field(ge=1, le=1000)
    sample_count: StrictInt = Field(ge=1, le=5000)
    red: list[SampleInt] = Field(min_length=1, max_length=5000)
    ir: list[SampleInt] = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def check_agreed_invariants(self) -> "RawSignalPayload":
        if self.schema_version != "1.0":
            raise ValueError("schema_version must be '1.0'")
        if len(self.red) != self.sample_count:
            raise ValueError(
                f"red length ({len(self.red)}) does not match sample_count ({self.sample_count})"
            )
        if len(self.ir) != self.sample_count:
            raise ValueError(
                f"ir length ({len(self.ir)}) does not match sample_count ({self.sample_count})"
            )
        return self


class TV1ProcessingResult(BaseModel):
    """Agreed TV1 signal-processing output contract (data model only; algorithm owned by TV1)."""

    model_config = ConfigDict(extra="forbid")

    hr: float | None = None
    spo2: float | None = None
    is_valid: bool
    error_code: int | str | None = None


class ProcessedMeasurement(BaseModel):
    """Processed record ready for storage/API (maps TV1 zero sentinels to NULL for DB safety)."""

    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=64)
    boot_id: str = Field(min_length=1, max_length=64)
    sequence: int = Field(ge=0)
    uptime_ms: int = Field(ge=0)
    case: str | None = None
    measured_at: datetime
    received_at: datetime
    heart_rate_bpm: float | None = None
    spo2_percent: float | None = None
    signal_quality: str = "unknown"
    measurement_valid: bool
    error_code: int | None = None

    @model_validator(mode="after")
    def enforce_null_when_invalid(self) -> "ProcessedMeasurement":
        if not self.measurement_valid:
            self.heart_rate_bpm = None
            self.spo2_percent = None
        return self


class ValidationResult(BaseModel):
    """Result returned by TV3 payload validation."""

    valid: bool
    status: ValidationStatus
    data: RawSignalPayload | None = None
    reason_codes: list[ReasonCode] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Measurement(BaseModel):
    """Legacy starter schema kept temporarily for reference."""

    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=1, max_length=64)
    timestamp: datetime
    heart_rate_bpm: float = Field(ge=0, le=300)
    spo2_percent: float = Field(ge=0, le=100)
    signal_quality: float | None = Field(default=None, ge=0, le=100)
    measurement_valid: bool = True
    sequence: int = Field(ge=0)

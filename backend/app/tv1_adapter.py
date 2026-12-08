"""Integration adapter for TV1's signal-processing module (signal_processing/ppg_algorithm.py).

TV1 owns the DSP algorithm in signal_processing/ppg_algorithm.py.
This adapter invokes TV1's functions and maps zero sentinels on invalid results
to NULL (None) as required by TV4's database CHECK constraints.
"""
from datetime import datetime, timezone

from app.schemas import ProcessedMeasurement, RawSignalPayload, TV1ProcessingResult
from signal_processing.ppg_algorithm import process_ppg, validate_output


def map_error_code_to_signal_quality(
    is_valid: bool,
    error_code: int | str | None,
) -> str:
    """PROPOSED mapping from TV1 (is_valid, error_code) to TV4 signal_quality string."""
    if is_valid:
        return "good"
    if error_code == 1:
        return "no_signal"
    if error_code == 2:
        return "poor"
    return "unknown"


def run_tv1_processing(payload: RawSignalPayload) -> TV1ProcessingResult:
    """Call TV1's process_ppg + validate_output without altering TV1's algorithm."""
    raw_result = process_ppg(payload.red, payload.ir, fs=payload.fs)
    clean = validate_output(raw_result)
    is_valid = bool(clean.get("is_valid", False))
    error_code = clean.get("error_code")

    return TV1ProcessingResult(
        hr=float(clean["hr"]) if is_valid else None,
        spo2=float(clean["spo2"]) if is_valid else None,
        is_valid=is_valid,
        error_code=int(error_code) if error_code is not None else None,
    )


def build_processed_measurement(
    payload: RawSignalPayload,
    tv1_result: TV1ProcessingResult,
    received_at: datetime | None = None,
) -> ProcessedMeasurement:
    """Build a storage-ready ProcessedMeasurement from TV2 payload and TV1 output."""
    recv_utc = received_at or datetime.now(timezone.utc)
    if recv_utc.tzinfo is None:
        recv_utc = recv_utc.replace(tzinfo=timezone.utc)
    else:
        recv_utc = recv_utc.astimezone(timezone.utc)

    err_int = int(tv1_result.error_code) if isinstance(tv1_result.error_code, int) else None
    quality = map_error_code_to_signal_quality(tv1_result.is_valid, tv1_result.error_code)

    # Note: TV2 sends uptime_ms (no NTP yet), so measured_at uses server UTC received_at
    # as a fallback until NTP or TV4 confirmation.
    return ProcessedMeasurement(
        device_id=payload.device_id,
        boot_id=payload.boot_id,
        sequence=payload.sequence,
        uptime_ms=payload.uptime_ms,
        case=payload.case,
        measured_at=recv_utc,
        received_at=recv_utc,
        heart_rate_bpm=tv1_result.hr if tv1_result.is_valid else None,
        spo2_percent=tv1_result.spo2 if tv1_result.is_valid else None,
        signal_quality=quality,
        measurement_valid=tv1_result.is_valid,
        error_code=err_int,
    )

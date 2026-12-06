"""Lớp CSDL: định nghĩa bảng (SQLAlchemy Core), kết nối và hàm ghi dùng chung.

Bảng chính thức trên SQL Server nên tạo bằng sql/01_create_schema.sql + sql/03_reference_tables.sql.
Hàm init_schema() chỉ tạo các bảng còn thiếu (an toàn khi chạy lại) và là đường tắt cho chế độ demo SQLite.
"""
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Index,
    Integer, MetaData, String, Table, UniqueConstraint, and_, create_engine, delete, select, update,
)
from sqlalchemy.dialects.mssql import DATETIME2

from . import config


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


metadata = MetaData()
PK = BigInteger().with_variant(Integer, "sqlite")
TS = DateTime().with_variant(DATETIME2(3), "mssql")

devices = Table(
    "devices", metadata,
    Column("device_id", String(50), primary_key=True),
    Column("display_name", String(100)),
    Column("created_at", TS, nullable=False, default=utcnow_naive),
)

measurements = Table(
    "measurements", metadata,
    Column("id", PK, primary_key=True, autoincrement=True),
    Column("device_id", String(50), ForeignKey("devices.device_id"), nullable=False),
    Column("boot_id", String(16), nullable=False),  # phiên khởi động ESP32 (8 ký tự hex)
    Column("measured_at", TS, nullable=False),  # UTC; khi chưa có NTP, TV3 tạm ghi bằng received_at
    Column("received_at", TS, nullable=False, default=utcnow_naive),  # UTC, đồng hồ server
    Column("uptime_ms", BigInteger),  # thời gian chạy từ lúc khởi động (TV2)
    Column("sim_case", String(50)),  # JSON "case": kịch bản mô phỏng, chỉ dùng kiểm thử
    Column("heart_rate_bpm", Float),  # NULL khi không hợp lệ (không dùng số 0)
    Column("spo2_percent", Float),  # NULL khi không hợp lệ
    Column("signal_quality", String(20), nullable=False, server_default="unknown"),  # good|fair|poor|no_signal|unknown
    Column("measurement_valid", Boolean, nullable=False),
    Column("sequence", BigInteger, nullable=False),
    Column("error_code", Integer),  # tùy chọn: mã lỗi từ thuật toán TV1 (0 = không lỗi)
    UniqueConstraint("device_id", "boot_id", "sequence", name="UQ_measurements_device_boot_seq"),
    CheckConstraint("heart_rate_bpm IS NULL OR (heart_rate_bpm >= 40 AND heart_rate_bpm <= 200)",
                    name="CK_measurements_hr"),
    CheckConstraint("spo2_percent IS NULL OR (spo2_percent >= 70 AND spo2_percent <= 100)",
                    name="CK_measurements_spo2"),
    CheckConstraint("measurement_valid = 1 OR (heart_rate_bpm IS NULL AND spo2_percent IS NULL)",
                    name="CK_measurements_invalid_null"),
    CheckConstraint("signal_quality IN ('good','fair','poor','no_signal','unknown')",
                    name="CK_measurements_quality"),
    Index("IX_measurements_device_time", "device_id", "measured_at"),
)

reference_records = Table(
    "reference_records", metadata,
    Column("record_id", String(30), primary_key=True),
    Column("source", String(30), nullable=False),  # BIDMC | SYNTHETIC
    Column("duration_s", Integer),
    Column("notes", String(500)),
    Column("imported_at", TS, nullable=False, default=utcnow_naive),
)

reference_signals = Table(
    "reference_signals", metadata,
    Column("id", PK, primary_key=True, autoincrement=True),
    Column("record_id", String(30), ForeignKey("reference_records.record_id"), nullable=False),
    Column("t_sec", Float, nullable=False),
    Column("hr_ecg_ref_bpm", Float),  # numerics HR (suy ra từ ECG)
    Column("pr_ppg_ref_bpm", Float),  # numerics PULSE (suy ra từ PPG)
    Column("spo2_ref_percent", Float),
    UniqueConstraint("record_id", "t_sec", name="UQ_refsig_record_t"),
)

hr_estimates = Table(
    "hr_estimates", metadata,
    Column("id", PK, primary_key=True, autoincrement=True),
    Column("record_id", String(30), ForeignKey("reference_records.record_id"), nullable=False),
    Column("t_sec", Float, nullable=False),  # thời điểm kết thúc cửa sổ, tính từ đầu bản ghi
    Column("hr_est_bpm", Float),  # NULL khi cửa sổ không hợp lệ
    Column("is_valid", Boolean, nullable=False),
    UniqueConstraint("record_id", "t_sec", name="UQ_hrest_record_t"),
)


def get_engine():
    url = config.build_db_url()
    if url.startswith("sqlite"):
        path = url.replace("sqlite:///", "", 1)
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(url)
    kwargs = {"pool_pre_ping": True}
    if url.startswith("mssql+pyodbc"):
        kwargs["fast_executemany"] = True
    return create_engine(url, **kwargs)


def init_schema(engine) -> None:
    metadata.create_all(engine)  # chỉ tạo bảng còn thiếu


def parse_ts(value) -> datetime:
    """Chuỗi ISO-8601 (có thể kết thúc bằng 'Z') -> datetime UTC không múi giờ."""
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def ensure_device(conn, device_id: str) -> None:
    row = conn.execute(select(devices.c.device_id).where(devices.c.device_id == device_id)).first()
    if row is None:
        conn.execute(devices.insert().values(device_id=device_id, display_name=device_id))


# Quy ước TV3 đề xuất, TV4 chấp nhận: signal_quality suy ra từ error_code của TV1 (TV1 không xuất quality).
ERROR_CODE_TO_QUALITY = {0: "good", 1: "no_signal", 2: "poor"}


def measurement_from_pipeline(raw: dict, result: dict, received_at=None) -> dict:
    """Ghép gói thô TV2 (device_id, boot_id, sequence, uptime_ms, case) với kết quả TV1
    (hr, spo2, is_valid, error_code) thành một dòng `measurements` theo quy ước đã chốt:
    hr/spo2 = 0.0 hoặc không hợp lệ -> NULL; measured_at tạm = received_at (chưa có NTP)."""
    received_at = received_at or utcnow_naive()
    hr, sp = result.get("hr"), result.get("spo2")
    valid = bool(result.get("is_valid", False))
    if valid and (hr is None or sp is None or hr <= 0 or sp <= 0):
        valid = False  # dữ liệu mâu thuẫn: coi là không hợp lệ
    code = result.get("error_code")
    return dict(
        device_id=raw["device_id"], boot_id=str(raw["boot_id"]), sequence=int(raw["sequence"]),
        uptime_ms=raw.get("uptime_ms"), sim_case=raw.get("case"),
        measured_at=received_at, received_at=received_at,
        heart_rate_bpm=float(hr) if valid else None, spo2_percent=float(sp) if valid else None,
        signal_quality=ERROR_CODE_TO_QUALITY.get(code, "good" if valid and code is None else "unknown"),
        measurement_valid=valid, error_code=code,
    )


def insert_measurement(conn, m: dict) -> bool:
    """Ghi một dòng đo (xem measurement_from_pipeline). False nếu trùng (device_id, boot_id, sequence)."""
    ensure_device(conn, m["device_id"])
    dup = conn.execute(
        select(measurements.c.id).where(and_(
            measurements.c.device_id == m["device_id"], measurements.c.boot_id == str(m["boot_id"]),
            measurements.c.sequence == int(m["sequence"])))
    ).first()
    if dup is not None:
        return False
    valid = bool(m["measurement_valid"])
    received = parse_ts(m["received_at"]) if m.get("received_at") else utcnow_naive()
    measured = parse_ts(m.get("measured_at") or m.get("timestamp") or received)
    conn.execute(measurements.insert().values(
        device_id=m["device_id"], boot_id=str(m["boot_id"]), measured_at=measured, received_at=received,
        uptime_ms=m.get("uptime_ms"), sim_case=m.get("sim_case"),
        heart_rate_bpm=m.get("heart_rate_bpm") if valid else None,
        spo2_percent=m.get("spo2_percent") if valid else None,
        signal_quality=m.get("signal_quality") or "unknown", measurement_valid=valid,
        sequence=int(m["sequence"]), error_code=m.get("error_code"),
    ))
    return True


def save_reference(conn, record_id, source=None, duration_s=None, notes=None, signals=None, estimates=None):
    """Tạo/cập nhật bản ghi tham chiếu; thay thế tín hiệu và/hoặc ước lượng nếu được truyền vào."""
    row = conn.execute(select(reference_records.c.record_id)
                       .where(reference_records.c.record_id == record_id)).first()
    if row is None:
        conn.execute(reference_records.insert().values(
            record_id=record_id, source=source or "BIDMC", duration_s=duration_s, notes=notes))
    else:
        values = {k: v for k, v in dict(source=source, duration_s=duration_s, notes=notes).items()
                  if v is not None}
        if values:
            conn.execute(update(reference_records).where(reference_records.c.record_id == record_id)
                         .values(**values))
    if signals is not None:
        conn.execute(delete(reference_signals).where(reference_signals.c.record_id == record_id))
        if signals:
            conn.execute(reference_signals.insert(), signals)
    if estimates is not None:
        conn.execute(delete(hr_estimates).where(hr_estimates.c.record_id == record_id))
        if estimates:
            conn.execute(hr_estimates.insert(), estimates)

"""SQL Server repository aligned 100% with TV4's HRSpO2Db schema (sql/01_create_schema.sql)."""
from datetime import datetime, timezone

import pyodbc

from app.schemas import ProcessedMeasurement
from app.storage.base import (
    MeasurementRepository,
    compute_node_status,
    format_utc_z,
    to_naive_utc,
)


class MSSQLRepository(MeasurementRepository):
    """Microsoft SQL Server repository using pyodbc and parameterized queries."""

    def __init__(self, connection_string: str):
        if not connection_string:
            raise ValueError("MSSQL_CONNECTION_STRING is empty")
        self.connection_string = connection_string

    def _connect(self):
        return pyodbc.connect(self.connection_string, timeout=5)

    def ping(self) -> bool:
        try:
            with self._connect() as conn:
                conn.cursor().execute("SELECT 1").fetchone()
            return True
        except Exception:
            return False

    def save(self, m: ProcessedMeasurement) -> bool:
        ensure_device_sql = """
        IF NOT EXISTS (SELECT 1 FROM dbo.devices WHERE device_id = ?)
            INSERT INTO dbo.devices (device_id, display_name) VALUES (?, ?);
        """
        insert_sql = """
        INSERT INTO dbo.measurements (
            device_id, boot_id, measured_at, received_at, uptime_ms, sim_case,
            heart_rate_bpm, spo2_percent, signal_quality, measurement_valid,
            sequence, error_code
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        measured_at = to_naive_utc(m.measured_at)
        received_at = to_naive_utc(m.received_at)

        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                cursor.execute(ensure_device_sql, m.device_id, m.device_id, m.device_id)
                cursor.execute(
                    insert_sql,
                    m.device_id,
                    m.boot_id,
                    measured_at,
                    received_at,
                    m.uptime_ms,
                    m.case,
                    m.heart_rate_bpm if m.measurement_valid else None,
                    m.spo2_percent if m.measurement_valid else None,
                    m.signal_quality,
                    int(m.measurement_valid),
                    m.sequence,
                    m.error_code,
                )
                conn.commit()
            return True
        except pyodbc.IntegrityError:
            # SQL Server duplicate unique key (2627/2601) -> idempotent ignore
            return False

    @staticmethod
    def _normalize_row(cols: list[str], row: tuple) -> dict:
        item = dict(zip(cols, row))
        item["measurement_valid"] = bool(item["measurement_valid"])
        item["measured_at"] = format_utc_z(item.get("measured_at"))
        item["received_at"] = format_utc_z(item.get("received_at"))
        return item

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
        clauses: list[str] = []
        params: list[object] = []

        if device_id:
            clauses.append("device_id = ?")
            params.append(device_id)
        if from_ts is not None:
            clauses.append("measured_at >= ?")
            params.append(to_naive_utc(from_ts))
        if to_ts is not None:
            clauses.append("measured_at <= ?")
            params.append(to_naive_utc(to_ts))
        if valid_only:
            clauses.append("measurement_valid = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_sql = "ORDER BY measured_at ASC, id ASC" if ascending else "ORDER BY measured_at DESC, id DESC"
        sql = (
            "SELECT id, device_id, boot_id, sequence, uptime_ms, sim_case, "
            "measured_at, received_at, heart_rate_bpm, spo2_percent, "
            "signal_quality, measurement_valid, error_code "
            f"FROM dbo.measurements {where_sql} {order_sql} "
            "OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
        )
        params.extend([offset, limit])

        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, *params)
            cols = [col[0] for col in cursor.description]
            return [self._normalize_row(cols, row) for row in cursor.fetchall()]

    def latest_by_device(self, device_id: str) -> dict | None:
        rows = self.latest(limit=1, device_id=device_id)
        return rows[0] if rows else None

    def list_devices_status(
        self,
        online_max_age_s: float = 10.0,
        stale_max_age_s: float = 30.0,
    ) -> list[dict]:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        sql = """
        WITH ranked AS (
            SELECT device_id, received_at, boot_id, sequence,
                   ROW_NUMBER() OVER (PARTITION BY device_id ORDER BY id DESC) AS rn
            FROM dbo.measurements
        )
        SELECT device_id, received_at AS last_received_at, boot_id AS last_boot_id, sequence AS last_sequence
        FROM ranked
        WHERE rn = 1
        ORDER BY device_id
        """
        with self._connect() as conn:
            cursor = conn.cursor()
            rows = cursor.execute(sql).fetchall()

        statuses: list[dict] = []
        for device_id, last_dt, boot_id, seq in rows:
            age_s = max(0.0, (now - last_dt).total_seconds())
            statuses.append(
                {
                    "device_id": device_id,
                    "last_received_at": format_utc_z(last_dt),
                    "age_seconds": round(age_s, 2),
                    "status": compute_node_status(age_s, online_max_age_s, stale_max_age_s),
                    "last_boot_id": boot_id,
                    "last_sequence": seq,
                }
            )
        return statuses

    def update_device_lwt_status(
        self,
        device_id: str,
        lwt_status: str,
        updated_at: datetime,
    ) -> None:
        # Ensure device exists in TV4's dbo.devices without altering TV4's schema.
        sql = """
        IF NOT EXISTS (SELECT 1 FROM dbo.devices WHERE device_id = ?)
            INSERT INTO dbo.devices (device_id, display_name) VALUES (?, ?);
        """
        with self._connect() as conn:
            conn.cursor().execute(sql, device_id, device_id, device_id)
            conn.commit()

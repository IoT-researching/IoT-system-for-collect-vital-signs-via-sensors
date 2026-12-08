"""SQLite repository matching TV4's HRSpO2Db column names and (device_id, boot_id, sequence) key."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from app.schemas import ProcessedMeasurement
from app.storage.base import (
    MeasurementRepository,
    compute_node_status,
    format_utc_z,
    to_naive_utc,
)


def _naive_utc_iso(dt: datetime) -> str:
    return to_naive_utc(dt).isoformat(timespec="milliseconds")


class SQLiteRepository(MeasurementRepository):
    """Local SQLite store aligned with TV4 dbo.measurements columns and UNIQUE key."""

    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    display_name TEXT,
                    created_at TEXT NOT NULL,
                    lwt_status TEXT,
                    lwt_updated_at TEXT
                )
                """
            )
            dev_cols = {row[1] for row in conn.execute("PRAGMA table_info(devices)").fetchall()}
            if "lwt_status" not in dev_cols:
                conn.execute("ALTER TABLE devices ADD COLUMN lwt_status TEXT")
            if "lwt_updated_at" not in dev_cols:
                conn.execute("ALTER TABLE devices ADD COLUMN lwt_updated_at TEXT")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS measurements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    boot_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    uptime_ms INTEGER,
                    sim_case TEXT,
                    measured_at TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    heart_rate_bpm REAL,
                    spo2_percent REAL,
                    signal_quality TEXT NOT NULL DEFAULT 'unknown',
                    measurement_valid INTEGER NOT NULL,
                    error_code INTEGER,
                    UNIQUE (device_id, boot_id, sequence)
                )
                """
            )
            cols = {row[1] for row in conn.execute("PRAGMA table_info(measurements)").fetchall()}
            if "sim_case" not in cols:
                conn.execute("ALTER TABLE measurements ADD COLUMN sim_case TEXT")
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS ix_measurements_device_time
                ON measurements (device_id, measured_at DESC)
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def ping(self) -> bool:
        try:
            with self._connect() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def save(self, m: ProcessedMeasurement) -> bool:
        measured_iso = _naive_utc_iso(m.measured_at)
        received_iso = _naive_utc_iso(m.received_at)
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO devices (device_id, display_name, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (m.device_id, m.device_id, received_iso),
                )
                conn.execute(
                    """
                    INSERT INTO measurements (
                        device_id, boot_id, sequence, uptime_ms, sim_case,
                        measured_at, received_at, heart_rate_bpm, spo2_percent,
                        signal_quality, measurement_valid, error_code
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        m.device_id,
                        m.boot_id,
                        m.sequence,
                        m.uptime_ms,
                        m.case,
                        measured_iso,
                        received_iso,
                        m.heart_rate_bpm if m.measurement_valid else None,
                        m.spo2_percent if m.measurement_valid else None,
                        m.signal_quality,
                        int(m.measurement_valid),
                        m.error_code,
                    ),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    @staticmethod
    def _normalize_row(row: sqlite3.Row) -> dict:
        item = dict(row)
        item["measurement_valid"] = bool(item["measurement_valid"])
        item["measured_at"] = format_utc_z(item.get("measured_at"))
        item["received_at"] = format_utc_z(item.get("received_at"))
        item.pop("case_label", None)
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
            params.append(_naive_utc_iso(from_ts))
        if to_ts is not None:
            clauses.append("measured_at <= ?")
            params.append(_naive_utc_iso(to_ts))
        if valid_only:
            clauses.append("measurement_valid = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_sql = "ORDER BY measured_at ASC, id ASC" if ascending else "ORDER BY measured_at DESC, id DESC"
        sql = (
            "SELECT id, device_id, boot_id, sequence, uptime_ms, sim_case, "
            "measured_at, received_at, heart_rate_bpm, spo2_percent, "
            "signal_quality, measurement_valid, error_code "
            f"FROM measurements {where_sql} {order_sql} LIMIT ? OFFSET ?"
        )
        params.extend([limit, offset])

        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(sql, params).fetchall()
            return [self._normalize_row(row) for row in rows]

    def latest_by_device(self, device_id: str) -> dict | None:
        rows = self.latest(limit=1, device_id=device_id)
        return rows[0] if rows else None

    def update_device_lwt_status(
        self,
        device_id: str,
        lwt_status: str,
        updated_at: datetime,
    ) -> None:
        updated_iso = _naive_utc_iso(updated_at)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO devices (device_id, display_name, created_at, lwt_status, lwt_updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    lwt_status = excluded.lwt_status,
                    lwt_updated_at = excluded.lwt_updated_at
                """,
                (device_id, device_id, updated_iso, lwt_status, updated_iso),
            )

    def list_devices_status(
        self,
        online_max_age_s: float = 10.0,
        stale_max_age_s: float = 30.0,
    ) -> list[dict]:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT d.device_id,
                       d.lwt_status,
                       d.lwt_updated_at,
                       m.received_at AS last_received_at,
                       m.boot_id AS last_boot_id,
                       m.sequence AS last_sequence
                FROM devices AS d
                LEFT JOIN (
                    SELECT m1.device_id, m1.received_at, m1.boot_id, m1.sequence
                    FROM measurements AS m1
                    INNER JOIN (
                        SELECT device_id, MAX(id) AS max_id
                        FROM measurements
                        GROUP BY device_id
                    ) AS latest ON latest.max_id = m1.id
                ) AS m ON m.device_id = d.device_id
                ORDER BY d.device_id
                """
            ).fetchall()

        statuses: list[dict] = []
        for row in rows:
            last_recv = row["last_received_at"]
            if last_recv is not None:
                last_dt = datetime.fromisoformat(last_recv)
                age_s: float | None = round(max(0.0, (now - last_dt).total_seconds()), 2)
                status = compute_node_status(age_s, online_max_age_s, stale_max_age_s)
            else:
                age_s = None
                status = row["lwt_status"] or "offline"
            statuses.append(
                {
                    "device_id": row["device_id"],
                    "last_received_at": format_utc_z(last_recv),
                    "age_seconds": age_s,
                    "status": status,
                    "last_boot_id": row["last_boot_id"],
                    "last_sequence": row["last_sequence"],
                    "lwt_status": row["lwt_status"],
                    "lwt_updated_at": format_utc_z(row["lwt_updated_at"]),
                }
            )
        return statuses

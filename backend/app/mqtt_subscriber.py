"""TV3 MQTT Subscriber: non-blocking queue worker -> validate -> dedupe -> TV1 -> DB/spool."""
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from pathlib import Path
import queue
from threading import Event, Lock, Thread

import paho.mqtt.client as mqtt

from app.config import Settings, get_settings
from app.dedupe import SequenceCheckResult, SequenceTracker
from app.schemas import RawSignalPayload, ReasonCode, TV1ProcessingResult
from app.spool import JsonlSpool
from app.storage.base import MeasurementRepository
from app.storage.mssql_repo import MSSQLRepository
from app.storage.sqlite_repo import SQLiteRepository
from app.tv1_adapter import build_processed_measurement, run_tv1_processing
from app.validator import (
    RejectedMessageLogger,
    extract_device_id_from_topic,
    validate_payload,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger("TV3_MQTT")

RECV_CSV_HEADERS = [
    "received_at",
    "topic",
    "device_id",
    "boot_id",
    "sequence",
    "uptime_ms",
    "case",
    "gap",
    "status",
    "reason",
    "hr",
    "spo2",
    "is_valid",
    "error_code",
]


class RecvCsvLogger:
    """Append message-level receipt, sequence, and TV1 summary fields to recv_log.csv."""

    def __init__(self, path: str = "logs/recv_log.csv"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()

    def _write_row(self, row: list[object]) -> None:
        with self._lock:
            write_header = not self.path.exists() or self.path.stat().st_size == 0
            with self.path.open("a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                if write_header:
                    writer.writerow(RECV_CSV_HEADERS)
                writer.writerow(row)

    def log_accepted(
        self,
        received_at: datetime,
        topic: str,
        payload: RawSignalPayload,
        seq_result: SequenceCheckResult,
        tv1_res: TV1ProcessingResult | None = None,
    ) -> None:
        self._write_row(
            [
                received_at.isoformat(),
                topic,
                payload.device_id,
                payload.boot_id,
                payload.sequence,
                payload.uptime_ms,
                payload.case or "",
                seq_result.gap,
                seq_result.status,
                seq_result.reason,
                "" if tv1_res is None or tv1_res.hr is None else tv1_res.hr,
                "" if tv1_res is None or tv1_res.spo2 is None else tv1_res.spo2,
                "" if tv1_res is None else tv1_res.is_valid,
                "" if tv1_res is None or tv1_res.error_code is None else tv1_res.error_code,
            ]
        )

    def log_rejected(
        self,
        received_at: datetime,
        topic: str,
        reason_codes: list[ReasonCode],
    ) -> None:
        reason = ",".join(code.value for code in reason_codes) or "REJECTED"
        self._write_row(
            [
                received_at.isoformat(),
                topic,
                "",
                "",
                "",
                "",
                "",
                0,
                "REJECTED",
                reason,
                "",
                "",
                "",
                "",
            ]
        )


def build_repository(settings: Settings) -> MeasurementRepository:
    backend = settings.database_backend.strip().lower()
    if backend == "mssql":
        return MSSQLRepository(settings.mssql_connection_string)
    return SQLiteRepository(settings.sqlite_path)


@dataclass
class SubscriberRuntime:
    settings: Settings
    tracker: SequenceTracker
    rejected_logger: RejectedMessageLogger
    recv_logger: RecvCsvLogger
    repo: MeasurementRepository
    spool: JsonlSpool
    message_queue: queue.Queue
    device_lwt_status: dict[str, str] = field(default_factory=dict)


def build_runtime(
    settings: Settings | None = None,
    repo: MeasurementRepository | None = None,
) -> SubscriberRuntime:
    cfg = settings or get_settings()
    repository = repo or build_repository(cfg)
    tracker = SequenceTracker()
    try:
        recent = repository.latest(limit=5000, ascending=True)
        known_keys = [
            (str(r["device_id"]), str(r["boot_id"]), int(r["sequence"]))
            for r in recent
            if r.get("device_id") and r.get("boot_id") is not None and r.get("sequence") is not None
        ]
        if known_keys:
            tracker.seed_known(known_keys)
    except Exception as exc:
        logger.warning("Could not seed dedupe tracker from DB on startup: %s", exc)

    return SubscriberRuntime(
        settings=cfg,
        tracker=tracker,
        rejected_logger=RejectedMessageLogger(cfg.rejected_log_path),
        recv_logger=RecvCsvLogger(cfg.recv_log_path),
        repo=repository,
        spool=JsonlSpool(cfg.spool_path),
        message_queue=queue.Queue(maxsize=5000),
    )


def _get_settings_from_userdata(userdata) -> Settings:
    if isinstance(userdata, SubscriberRuntime):
        return userdata.settings
    return get_settings()


def on_connect(client, userdata, flags, reason_code, properties):
    """Callback invoked when MQTT client connects to the broker."""
    cfg = _get_settings_from_userdata(userdata)
    topic = cfg.effective_mqtt_topic
    status_topic = cfg.effective_mqtt_status_topic
    qos = cfg.mqtt_qos

    if reason_code == 0:
        logger.info("Connected to MQTT Broker successfully!")
        subscriptions = [(topic, qos)]
        if status_topic:
            subscriptions.append((status_topic, qos))
        client.subscribe(subscriptions)
        logger.info("Subscribed to topic: %s | QoS=%s", topic, qos)
        if status_topic:
            logger.info("Subscribed to status topic: %s | QoS=%s", status_topic, qos)
    else:
        logger.error("Connection failed | reason_code=%s", reason_code)


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    """Callback invoked when MQTT client disconnects from the broker."""
    cfg = _get_settings_from_userdata(userdata)
    if reason_code == 0:
        logger.info("Disconnected from MQTT Broker cleanly.")
    else:
        logger.warning(
            "Unexpectedly disconnected from MQTT Broker | "
            "reason_code=%s | client_id=%s "
            "(check broker status or duplicate client_id)",
            reason_code,
            cfg.mqtt_client_id,
        )


def _persist_with_spool(record, runtime: SubscriberRuntime) -> bool:
    """Save record to DB; spool on DB error and replay spooled items on recovery."""
    try:
        saved = runtime.repo.save(record)
        if runtime.spool.pending_count() > 0:
            replayed, remaining = runtime.spool.replay(runtime.repo)
            if replayed > 0:
                logger.info("Replayed %d spooled records (remaining=%d)", replayed, remaining)
        return saved
    except Exception as exc:
        logger.error("DB write failed (%s); spooling record %s:%s:%s", exc, record.device_id, record.boot_id, record.sequence)
        runtime.spool.append(record)
        return False


def _handle_status_message(
    device_id: str,
    payload: bytes | str,
    runtime: SubscriberRuntime,
    retain: bool = False,
) -> bool:
    """Handle retained/live online|offline status messages from TV2 D13 LWT topic."""
    if isinstance(payload, bytes):
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            logger.warning("Invalid UTF-8 on status topic for %s: %s", device_id, exc)
            return False
    else:
        text = str(payload)

    status_value = text.strip().lower()
    if status_value == "":
        logger.info("Cleared retained status | device_id=%s | retained=%s", device_id, retain)
        return True
    if status_value not in ("online", "offline"):
        logger.warning(
            "Unknown status payload for device_id=%s: %r",
            device_id,
            text[:100],
        )
        return False

    runtime.device_lwt_status[device_id] = status_value
    try:
        runtime.repo.update_device_lwt_status(
            device_id,
            status_value,
            datetime.now(timezone.utc),
        )
    except Exception as exc:
        logger.warning("Failed to persist LWT status for %s: %s", device_id, exc)

    logger.info(
        "Device status updated | device_id=%s | status=%s | retained=%s",
        device_id,
        status_value,
        retain,
    )
    return True


def process_message(
    topic: str,
    qos: int,
    payload: bytes | str,
    runtime: SubscriberRuntime,
    retain: bool = False,
) -> bool:
    """Execute full TV3 pipeline on one message; return True if unique & processed."""
    logger.info("=" * 60)
    logger.info("Message received | topic=%s | qos=%s | retain=%s", topic, qos, retain)

    status_pattern = runtime.settings.effective_mqtt_status_topic
    if status_pattern:
        status_device_id = extract_device_id_from_topic(topic, status_pattern)
        if status_device_id is None and topic == status_pattern:
            parts = [p for p in topic.split("/") if p]
            status_device_id = parts[-2] if len(parts) >= 2 else parts[0]
        if status_device_id is not None:
            return _handle_status_message(status_device_id, payload, runtime, retain=retain)

    expected_device_id = extract_device_id_from_topic(
        topic,
        runtime.settings.effective_mqtt_topic,
    )
    validation = validate_payload(payload, expected_device_id=expected_device_id)

    if not validation.valid or validation.data is None:
        runtime.tracker.record_rejected()
        runtime.rejected_logger.log(topic, payload, validation)
        runtime.recv_logger.log_rejected(
            validation.received_at,
            topic,
            validation.reason_codes,
        )
        logger.warning(
            "Rejected message | topic=%s | reasons=%s | errors=%s",
            topic,
            [code.value for code in validation.reason_codes],
            validation.errors,
        )
        return False

    m = validation.data
    seq_result = runtime.tracker.check(m.device_id, m.boot_id, m.sequence)

    if seq_result.is_duplicate:
        runtime.recv_logger.log_accepted(validation.received_at, topic, m, seq_result)
        logger.info(
            "Duplicate ignored | device_id=%s | boot_id=%s | sequence=%s",
            m.device_id,
            m.boot_id,
            m.sequence,
        )
        return False

    if seq_result.new_boot:
        logger.info(
            "New boot session detected | device_id=%s | boot_id=%s | sequence=%s",
            m.device_id,
            m.boot_id,
            m.sequence,
        )
    if seq_result.gap > 0:
        logger.warning(
            "Sequence gap detected | device_id=%s | boot_id=%s | sequence=%s | missing=%d",
            m.device_id,
            m.boot_id,
            m.sequence,
            seq_result.gap,
        )
    if seq_result.out_of_order:
        logger.warning(
            "Out-of-order sequence | device_id=%s | boot_id=%s | sequence=%s",
            m.device_id,
            m.boot_id,
            m.sequence,
        )

    tv1_res = run_tv1_processing(m)
    record = build_processed_measurement(m, tv1_res, received_at=validation.received_at)
    saved = _persist_with_spool(record, runtime)
    runtime.recv_logger.log_accepted(validation.received_at, topic, m, seq_result, tv1_res=tv1_res)

    logger.info(
        "Processed | device_id=%s | boot_id=%s | seq=%s | hr=%s | spo2=%s | valid=%s | err=%s | db=%s",
        m.device_id,
        m.boot_id,
        m.sequence,
        record.heart_rate_bpm,
        record.spo2_percent,
        record.measurement_valid,
        record.error_code,
        "saved" if saved else "db_dup_or_spooled",
    )
    return True


def on_message(client, userdata, msg):
    """Queue incoming message immediately so Paho's network thread is never blocked."""
    retain = bool(getattr(msg, "retain", False))
    if isinstance(userdata, SubscriberRuntime):
        try:
            userdata.message_queue.put_nowait((msg.topic, msg.qos, msg.payload, retain))
        except queue.Full:
            logger.error("Message queue full; dropped message on topic=%s", msg.topic)
        return

    runtime = build_runtime()
    try:
        process_message(msg.topic, msg.qos, msg.payload, runtime, retain=retain)
    except Exception as exc:
        logger.exception("Unhandled error processing message on %s: %s", msg.topic, exc)


def _worker_loop(runtime: SubscriberRuntime, stop_event: Event) -> None:
    while not stop_event.is_set() or not runtime.message_queue.empty():
        try:
            topic, qos, payload, retain = runtime.message_queue.get(timeout=0.5)
        except queue.Empty:
            continue
        try:
            process_message(topic, qos, payload, runtime, retain=retain)
        except Exception as exc:
            logger.exception("Worker error processing message on %s: %s", topic, exc)
        finally:
            runtime.message_queue.task_done()


def create_mqtt_client(
    settings: Settings | None = None,
    runtime: SubscriberRuntime | None = None,
):
    cfg = settings or get_settings()
    rt = runtime or build_runtime(cfg)

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=cfg.mqtt_client_id,
        userdata=rt,
    )

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.reconnect_delay_set(
        min_delay=cfg.mqtt_reconnect_min_delay,
        max_delay=cfg.mqtt_reconnect_max_delay,
    )

    if cfg.mqtt_username:
        client.username_pw_set(cfg.mqtt_username, cfg.mqtt_password or "")

    if cfg.mqtt_tls_enabled:
        ca_certs = cfg.mqtt_ca_certs.strip() or None
        client.tls_set(ca_certs=ca_certs)

    return client


def main():
    settings = get_settings()
    host = settings.effective_mqtt_host
    port = settings.effective_mqtt_port
    topic = settings.effective_mqtt_topic

    if not host:
        logger.error("MQTT broker host is missing. Please configure it in .env")
        return

    runtime = build_runtime(settings)
    stop_event = Event()
    worker = Thread(target=_worker_loop, args=(runtime, stop_event), daemon=True)
    worker.start()

    client = create_mqtt_client(settings=settings, runtime=runtime)

    logger.info("Starting MQTT Subscriber (TV3 Pipeline)...")
    logger.info("Broker: %s:%s | TLS=%s", host, port, settings.mqtt_tls_enabled)
    logger.info("Topic: %s | QoS=%s | DB=%s", topic, settings.mqtt_qos, settings.database_backend)
    logger.info("Client ID: %s", settings.mqtt_client_id)

    try:
        client.connect(host, port, keepalive=settings.mqtt_keepalive)
        client.loop_forever()
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received.")
    except Exception as e:
        logger.exception("MQTT Subscriber error: %s", e)
    finally:
        client.disconnect()
        stop_event.set()
        worker.join(timeout=5.0)
        stats = runtime.tracker.get_stats()
        logger.info(
            "Subscriber stats | total=%d | accepted_unique=%d | duplicate=%d | rejected=%d | gap_events=%d | total_gaps=%d | boot_resets=%d",
            stats.received_total,
            stats.accepted_unique,
            stats.duplicate,
            stats.rejected,
            stats.gap_events,
            stats.total_gaps,
            stats.boot_resets,
        )
        logger.info("MQTT Subscriber stopped.")


if __name__ == "__main__":
    main()

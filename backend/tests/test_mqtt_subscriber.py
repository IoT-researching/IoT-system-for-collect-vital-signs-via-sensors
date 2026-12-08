import csv
import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from app import mqtt_subscriber
from app.config import Settings


def make_test_runtime(tmp_path):
    settings = Settings(
        mqtt_host="127.0.0.1",
        mqtt_port=1883,
        mqtt_topic="nhom_iot_2026/health/+/measurement",
        mqtt_client_id="tv3_test_client",
        mqtt_qos=0,
        rejected_log_path=str(tmp_path / "rejected.jsonl"),
        recv_log_path=str(tmp_path / "recv_log.csv"),
        spool_path=str(tmp_path / "spool.jsonl"),
        sqlite_path=str(tmp_path / "test.db"),
        database_backend="sqlite",
    )
    return settings, mqtt_subscriber.build_runtime(settings)


def make_valid_bytes(sequence=1, boot_id="BOOT01", device_id="esp32_tv2"):
    sample = json.loads(Path("samples/clean_75.json").read_text(encoding="utf-8"))
    sample["sequence"] = sequence
    sample["boot_id"] = boot_id
    sample["device_id"] = device_id
    return json.dumps(sample).encode("utf-8")


def test_on_connect_subscribes_on_success(tmp_path):
    settings, runtime = make_test_runtime(tmp_path)
    client = MagicMock()
    mqtt_subscriber.on_connect(client, runtime, None, 0, None)
    client.subscribe.assert_called_once_with(
        [
            (settings.effective_mqtt_topic, settings.mqtt_qos),
            (settings.effective_mqtt_status_topic, settings.mqtt_qos),
        ]
    )


def test_on_connect_does_not_subscribe_on_error(caplog, tmp_path):
    _, runtime = make_test_runtime(tmp_path)
    client = MagicMock()
    with caplog.at_level(logging.ERROR, logger="TV3_MQTT"):
        mqtt_subscriber.on_connect(client, runtime, None, 5, None)
    client.subscribe.assert_not_called()
    assert "Connection failed" in caplog.text


def test_on_disconnect_logs_clean_and_unexpected(caplog, tmp_path):
    _, runtime = make_test_runtime(tmp_path)
    client = MagicMock()
    with caplog.at_level(logging.INFO, logger="TV3_MQTT"):
        mqtt_subscriber.on_disconnect(client, runtime, None, 0, None)
        mqtt_subscriber.on_disconnect(client, runtime, None, 7, None)

    assert "Disconnected from MQTT Broker cleanly." in caplog.text
    assert "Unexpectedly disconnected from MQTT Broker" in caplog.text
    assert "reason_code=7" in caplog.text


def test_pipeline_accepts_processes_tv1_dedupes_and_saves_db(tmp_path):
    _, runtime = make_test_runtime(tmp_path)
    topic = "nhom_iot_2026/health/esp32_tv2/measurement"
    payload = make_valid_bytes(sequence=1, boot_id="B1")

    assert mqtt_subscriber.process_message(topic, 0, payload, runtime) is True
    assert mqtt_subscriber.process_message(topic, 0, payload, runtime) is False

    stats = runtime.tracker.get_stats()
    assert stats.received_total == 2
    assert stats.accepted_unique == 1
    assert stats.duplicate == 1

    saved_rows = runtime.repo.latest(limit=10)
    assert len(saved_rows) == 1
    assert saved_rows[0]["measurement_valid"] is True
    assert 70.0 <= saved_rows[0]["heart_rate_bpm"] <= 80.0

    with (tmp_path / "recv_log.csv").open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert rows[0]["status"] == "ACCEPTED"
    assert rows[1]["status"] == "DUPLICATE"


def test_pipeline_spools_when_db_raises_and_replays_on_recovery(tmp_path):
    _, runtime = make_test_runtime(tmp_path)
    topic = "nhom_iot_2026/health/esp32_tv2/measurement"
    real_save = runtime.repo.save

    def failing_save(_record):
        raise RuntimeError("DB offline")

    runtime.repo.save = failing_save
    assert mqtt_subscriber.process_message(topic, 0, make_valid_bytes(sequence=1), runtime) is True
    assert runtime.spool.pending_count() == 1

    runtime.repo.save = real_save
    assert mqtt_subscriber.process_message(topic, 0, make_valid_bytes(sequence=2), runtime) is True
    assert runtime.spool.pending_count() == 0
    assert len(runtime.repo.latest(limit=10)) == 2


def test_pipeline_rejects_bad_payloads_without_crash(tmp_path):
    _, runtime = make_test_runtime(tmp_path)
    topic = "nhom_iot_2026/health/esp32_tv2/measurement"

    for bad in (b"\xff\xfe\x00", b"{bad json", b"[1, 2, 3]", make_valid_bytes(device_id="wrong_dev")):
        assert mqtt_subscriber.process_message(topic, 0, bad, runtime) is False

    stats = runtime.tracker.get_stats()
    assert stats.rejected == 4
    rejected_lines = (tmp_path / "rejected.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(rejected_lines) == 4


def test_on_message_queues_when_runtime_provided(tmp_path):
    _, runtime = make_test_runtime(tmp_path)
    msg = SimpleNamespace(
        topic="nhom_iot_2026/health/esp32_tv2/measurement",
        qos=0,
        payload=make_valid_bytes(sequence=10, boot_id="B2"),
        retain=False,
    )
    mqtt_subscriber.on_message(None, runtime, msg)
    assert runtime.message_queue.qsize() == 1
    topic, qos, payload, retain = runtime.message_queue.get_nowait()
    assert mqtt_subscriber.process_message(topic, qos, payload, runtime, retain=retain) is True
    assert runtime.tracker.get_stats().accepted_unique == 1


def test_pipeline_handles_retained_status_online_and_offline(tmp_path):
    _, runtime = make_test_runtime(tmp_path)
    status_topic = "nhom_iot_2026/health/esp32_tv2/status"

    assert mqtt_subscriber.process_message(status_topic, 0, b"online", runtime, retain=True) is True
    assert runtime.device_lwt_status["esp32_tv2"] == "online"

    assert mqtt_subscriber.process_message(status_topic, 0, b"offline", runtime, retain=True) is True
    assert runtime.device_lwt_status["esp32_tv2"] == "offline"
    statuses = runtime.repo.list_devices_status()
    assert len(statuses) == 1
    assert statuses[0]["device_id"] == "esp32_tv2"
    assert statuses[0]["lwt_status"] == "offline"

    assert mqtt_subscriber.process_message(status_topic, 0, b"weird_state", runtime, retain=False) is False
    assert runtime.device_lwt_status["esp32_tv2"] == "offline"


def test_create_mqtt_client_registers_callbacks(tmp_path):
    settings, runtime = make_test_runtime(tmp_path)
    client = mqtt_subscriber.create_mqtt_client(settings=settings, runtime=runtime)
    assert client.on_connect is mqtt_subscriber.on_connect
    assert client.on_disconnect is mqtt_subscriber.on_disconnect
    assert client.on_message is mqtt_subscriber.on_message

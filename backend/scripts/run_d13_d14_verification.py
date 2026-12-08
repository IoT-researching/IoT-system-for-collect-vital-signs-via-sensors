"""PROPOSED (pending TV5 confirmation): Automated D13 & D14 local verification suite.

Runs real TV3 MQTT subscriber (local Mosquitto 127.0.0.1:1883), queue worker,
TV1 ppg_algorithm, SQLite repository, JsonlSpool replay, summarize_log, and FastAPI routes.
"""
import argparse
from pathlib import Path
import random
import tempfile
from threading import Event, Thread
import time
import json

import paho.mqtt.client as mqtt

from app.api import devices_status, health, latest_measurement, measurements
from app.config import Settings
from app.mqtt_subscriber import _worker_loop, build_runtime, create_mqtt_client
from scripts.fake_publisher import BASE_CASES, create_message
from scripts.summarize_log import summarize_recv_log


def _wait_until(predicate, timeout_s: float = 15.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def run_d13_resilience(host: str, port: int) -> dict:
    """Test duplicate rejection, reboot (new boot_id), gap detection, and DB outage spool replay."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp_p = Path(tmp)
        topic_pat = "nhom_iot_2026_d13_test/health/+/measurement"
        pub_topic = "nhom_iot_2026_d13_test/health/esp32_tv2/measurement"
        settings = Settings(
            mqtt_broker_host=host,
            mqtt_broker_port=port,
            mqtt_topic=topic_pat,
            mqtt_client_id="tv3_d13_verify_sub",
            mqtt_qos=0,
            rejected_log_path=str(tmp_p / "rejected.jsonl"),
            recv_log_path=str(tmp_p / "recv_log.csv"),
            spool_path=str(tmp_p / "spool.jsonl"),
            sqlite_path=str(tmp_p / "d13.db"),
            database_backend="sqlite",
        )
        runtime = build_runtime(settings)
        stop_ev = Event()
        worker = Thread(target=_worker_loop, args=(runtime, stop_ev), daemon=True)
        worker.start()

        sub = create_mqtt_client(settings=settings, runtime=runtime)
        sub.connect(host, port, keepalive=60)
        sub.loop_start()

        pub = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id="tv3_d13_verify_pub")
        pub.connect(host, port, keepalive=60)
        pub.loop_start()
        time.sleep(0.6)

        # Boot 1: seq 1..5 normal, then simulate DB outage on seq 6..7, recover on seq 8..10, plus 3 duplicates
        sent_boot1 = []
        for seq in range(1, 11):
            msg = create_message(BASE_CASES[(seq - 1) % len(BASE_CASES)], "AABB0001", seq, seq * 4000, seed=100 + seq)
            sent_boot1.append(msg)

        real_save = runtime.repo.save

        def fail_save(_record):
            raise RuntimeError("Simulated SQL Server outage")

        for idx, msg in enumerate(sent_boot1, start=1):
            if idx in (6, 7):
                runtime.repo.save = fail_save
            elif idx == 8:
                runtime.repo.save = real_save
            pub.publish(pub_topic, json.dumps(msg), qos=0).wait_for_publish()
            time.sleep(0.03)
            if idx in (2, 4, 9):  # inject 3 duplicates
                pub.publish(pub_topic, json.dumps(msg), qos=0).wait_for_publish()
                time.sleep(0.02)

        # Boot 2: reboot resets sequence=1..10, drop sequence=5 to trigger gap=1
        for seq in range(1, 11):
            if seq == 5:
                continue
            msg = create_message(BASE_CASES[(seq - 1) % len(BASE_CASES)], "AABB0002", seq, seq * 4000, seed=200 + seq)
            pub.publish(pub_topic, json.dumps(msg), qos=0).wait_for_publish()
            time.sleep(0.03)

        expected_total = 10 + 3 + 9  # 22 published messages
        _wait_until(lambda: runtime.tracker.get_stats().received_total >= expected_total, timeout_s=15.0)
        runtime.message_queue.join()

        pub.disconnect()
        pub.loop_stop()
        sub.disconnect()
        sub.loop_stop()
        stop_ev.set()
        worker.join(timeout=5)

        stats = runtime.tracker.get_stats()
        db_rows = runtime.repo.latest(limit=100)
        assert stats.accepted_unique == 19, f"Expected 19 unique, got {stats.accepted_unique}"
        assert stats.duplicate == 3, f"Expected 3 duplicates, got {stats.duplicate}"
        assert stats.boot_resets == 1, f"Expected 1 boot reset, got {stats.boot_resets}"
        assert stats.total_gaps == 1, f"Expected 1 gap, got {stats.total_gaps}"
        assert runtime.spool.pending_count() == 0, "Expected spool to be fully replayed"
        assert len(db_rows) == 19, f"Expected 19 DB rows, got {len(db_rows)}"

        return {
            "published": expected_total,
            "accepted_unique": stats.accepted_unique,
            "duplicate": stats.duplicate,
            "boot_resets": stats.boot_resets,
            "total_gaps": stats.total_gaps,
            "spool_pending_after_recovery": runtime.spool.pending_count(),
            "db_rows": len(db_rows),
        }


def run_d14_batch(host: str, port: int, attempts: int = 120) -> dict:
    """Test 100-200 message batch transmission, PDR summary, SQLite storage, and FastAPI responses."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp_p = Path(tmp)
        topic_pat = "nhom_iot_2026_d14_test/health/+/measurement"
        pub_topic = "nhom_iot_2026_d14_test/health/esp32_tv2/measurement"
        settings = Settings(
            mqtt_broker_host=host,
            mqtt_broker_port=port,
            mqtt_topic=topic_pat,
            mqtt_client_id="tv3_d14_verify_sub",
            mqtt_qos=0,
            rejected_log_path=str(tmp_p / "rejected.jsonl"),
            recv_log_path=str(tmp_p / "recv_log.csv"),
            spool_path=str(tmp_p / "spool.jsonl"),
            sqlite_path=str(tmp_p / "d14.db"),
            database_backend="sqlite",
        )
        runtime = build_runtime(settings)
        stop_ev = Event()
        worker = Thread(target=_worker_loop, args=(runtime, stop_ev), daemon=True)
        worker.start()

        sub = create_mqtt_client(settings=settings, runtime=runtime)
        sub.connect(host, port, keepalive=60)
        sub.loop_start()

        pub = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id="tv3_d14_verify_pub")
        pub.connect(host, port, keepalive=60)
        pub.loop_start()
        time.sleep(0.6)

        rng = random.Random(42)
        boot_id = "D14B0001"
        seq = 0
        published_msgs = 0
        dropped_msgs = 0
        duplicated_msgs = 0
        last_msg = None

        for idx in range(attempts):
            seq += 1
            msg = create_message(BASE_CASES[(seq - 1) % len(BASE_CASES)], boot_id, seq, seq * 4000, seed=1000 + idx)
            if rng.random() < 0.05:
                dropped_msgs += 1
                continue
            pub.publish(pub_topic, json.dumps(msg), qos=0).wait_for_publish()
            published_msgs += 1
            last_msg = msg
            time.sleep(0.01)

            if last_msg is not None and rng.random() < 0.12:
                pub.publish(pub_topic, json.dumps(last_msg), qos=0).wait_for_publish()
                published_msgs += 1
                duplicated_msgs += 1
                time.sleep(0.01)

        _wait_until(lambda: runtime.tracker.get_stats().received_total >= published_msgs, timeout_s=20.0)
        runtime.message_queue.join()

        pub.disconnect()
        pub.loop_stop()
        sub.disconnect()
        sub.loop_stop()
        stop_ev.set()
        worker.join(timeout=5)

        summary = summarize_recv_log(Path(settings.recv_log_path), sent_override=attempts)
        assert summary["accepted_unique"] == attempts - dropped_msgs
        assert summary["duplicate"] == duplicated_msgs
        assert summary["total_gaps"] == dropped_msgs

        # Verify TV4-aligned FastAPI routes against the populated SQLite DB
        h = health(settings=settings, repo=runtime.repo)
        latest = latest_measurement(device_id="esp32_tv2", repo=runtime.repo)
        hist = measurements(limit=500, offset=0, device_id="esp32_tv2", from_ts=None, to_ts=None, valid_only=False, repo=runtime.repo)
        devs = devices_status(settings=settings, repo=runtime.repo)
        assert h["status"] == "ok" and h["db"] == "ok"
        assert latest["device_id"] == "esp32_tv2"
        assert hist["count"] == summary["accepted_unique"]
        assert devs["items"][0]["status"] == "online"

        return {
            "attempts_n_sent": attempts,
            "simulated_drops": dropped_msgs,
            "simulated_duplicates": duplicated_msgs,
            "published_packets": published_msgs,
            "summary": summary,
            "api_history_count": hist["count"],
            "api_device_status": devs["items"][0],
        }


def main():
    parser = argparse.ArgumentParser(description="Run D13 & D14 local TV3/TV5 verification")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--attempts", type=int, default=120)
    args = parser.parse_args()

    print("=== D13 RESILIENCE TEST ===")
    d13 = run_d13_resilience(args.host, args.port)
    print(json.dumps(d13, indent=2))

    print("=== D14 BATCH & PDR TEST ===")
    d14 = run_d14_batch(args.host, args.port, attempts=args.attempts)
    print(json.dumps(d14, indent=2))


if __name__ == "__main__":
    main()

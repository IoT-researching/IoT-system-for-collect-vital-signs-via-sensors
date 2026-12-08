"""Day 26 soak and fault-injection verification for TV3 backend.

Tests:
1. Continuous mixed-case MQTT stream (Clean, Noisy, No Finger, duplicates, invalid payloads).
2. Subscriber stop & restart recovery (durable SQLite dedupe across restarts).
3. Simulated DB outage -> JsonlSpool buffering -> automatic idempotent replay on recovery.
4. Retained LWT online/offline status transitions.
"""
import argparse
import json
from pathlib import Path
import random
import tempfile
from threading import Event, Thread
import time

import paho.mqtt.client as mqtt

from app.config import Settings
from app.mqtt_subscriber import _worker_loop, build_runtime, create_mqtt_client
from scripts.fake_publisher import BASE_CASES, create_message
from scripts.summarize_log import summarize_recv_log


def _start_subscriber(settings: Settings):
    runtime = build_runtime(settings)
    stop_ev = Event()
    worker = Thread(target=_worker_loop, args=(runtime, stop_ev), daemon=True)
    worker.start()
    sub = create_mqtt_client(settings=settings, runtime=runtime)
    sub.connect(settings.effective_mqtt_host, settings.effective_mqtt_port, keepalive=60)
    sub.loop_start()
    time.sleep(0.5)
    return runtime, sub, stop_ev, worker


def _stop_subscriber(runtime, sub, stop_ev, worker):
    runtime.message_queue.join()
    sub.disconnect()
    sub.loop_stop()
    stop_ev.set()
    worker.join(timeout=5)


def run_d26_fault_suite(host: str = "127.0.0.1", port: int = 1883, total_valid: int = 200) -> dict:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp_p = Path(tmp)
        topic_meas = "nhom_iot_2026_d26_test/health/esp32_tv2/measurement"
        topic_stat = "nhom_iot_2026_d26_test/health/esp32_tv2/status"

        settings = Settings(
            mqtt_broker_host=host,
            mqtt_broker_port=port,
            mqtt_topic="nhom_iot_2026_d26_test/health/+/measurement",
            mqtt_topic_status="nhom_iot_2026_d26_test/health/+/status",
            mqtt_client_id="tv3_d26_soak_sub",
            mqtt_qos=0,
            rejected_log_path=str(tmp_p / "rejected.jsonl"),
            recv_log_path=str(tmp_p / "recv_log.csv"),
            spool_path=str(tmp_p / "spool.jsonl"),
            sqlite_path=str(tmp_p / "d26.db"),
            database_backend="sqlite",
        )

        pub = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, client_id="tv3_d26_soak_pub")
        pub.connect(host, port, keepalive=60)
        pub.loop_start()
        time.sleep(0.5)

        pub.publish(topic_stat, "online", qos=0, retain=True).wait_for_publish()
        runtime, sub, stop_ev, worker = _start_subscriber(settings)

        rng = random.Random(26)
        half = total_valid // 2
        boot_id = "D26SOAK1"
        bad_sent = 0
        dup_sent = 0

        # Phase 1: first half + DB outage fault injection + invalid burst
        real_save = runtime.repo.save
        outage_start = max(1, half - 10)
        outage_end = max(outage_start + 5, half - 4)

        def fail_save(_record):
            raise RuntimeError("Simulated DB outage")

        phase1_msgs = []
        for seq in range(1, half + 1):
            if seq == outage_start:
                runtime.repo.save = fail_save
            elif seq == outage_end:
                runtime.repo.save = real_save

            msg = create_message(BASE_CASES[(seq - 1) % len(BASE_CASES)], boot_id, seq, seq * 4000, seed=3000 + seq)
            phase1_msgs.append(msg)
            pub.publish(topic_meas, json.dumps(msg), qos=0).wait_for_publish()
            time.sleep(0.008)

            if rng.random() < 0.10:
                pub.publish(topic_meas, json.dumps(msg), qos=0).wait_for_publish()
                dup_sent += 1
                time.sleep(0.005)

        for bad in (b"{bad_json", b"\xff\xfe", b"[1,2,3]"):
            pub.publish(topic_meas, bad, qos=0).wait_for_publish()
            bad_sent += 1
            time.sleep(0.005)

        deadline = time.time() + 15
        while time.time() < deadline and runtime.tracker.get_stats().received_total < half + dup_sent + bad_sent:
            time.sleep(0.05)
        _stop_subscriber(runtime, sub, stop_ev, worker)
        phase1_stats = runtime.tracker.get_stats()

        # Phase 2: restart subscriber (durable SQLite dedupe + retained online status)
        runtime2, sub2, stop_ev2, worker2 = _start_subscriber(settings)
        time.sleep(0.4)
        assert runtime2.device_lwt_status.get("esp32_tv2") == "online"

        # Re-send last 3 Phase-1 messages across restart to prove durable SQLite dedupe
        replay_dups = 0
        for old_msg in phase1_msgs[-3:]:
            pub.publish(topic_meas, json.dumps(old_msg), qos=0).wait_for_publish()
            replay_dups += 1
            time.sleep(0.008)

        for seq in range(half + 1, total_valid + 1):
            msg = create_message(BASE_CASES[(seq - 1) % len(BASE_CASES)], boot_id, seq, seq * 4000, seed=3000 + seq)
            pub.publish(topic_meas, json.dumps(msg), qos=0).wait_for_publish()
            time.sleep(0.008)

        pub.publish(topic_stat, "offline", qos=0, retain=True).wait_for_publish()

        expected_p2 = replay_dups + (total_valid - half)
        deadline = time.time() + 15
        while time.time() < deadline and runtime2.tracker.get_stats().received_total < expected_p2:
            time.sleep(0.05)
        _stop_subscriber(runtime2, sub2, stop_ev2, worker2)

        # Clean up retained test topic on local broker
        pub.publish(topic_stat, b"", qos=0, retain=True).wait_for_publish()
        pub.disconnect()
        pub.loop_stop()

        db_rows = runtime2.repo.latest(limit=total_valid + 50)
        summary = summarize_recv_log(Path(settings.recv_log_path), sent_override=total_valid)

        assert len(db_rows) == total_valid, f"Expected {total_valid} unique DB rows, got {len(db_rows)}"
        assert summary["accepted_unique"] == total_valid, f"Expected {total_valid} unique log rows, got {summary['accepted_unique']}"
        assert summary["pdr_percent"] == 100.0, f"Expected 100.0% PDR, got {summary['pdr_percent']}"
        assert runtime2.spool.pending_count() == 0, "Expected spool to be empty after recovery"
        assert runtime2.device_lwt_status.get("esp32_tv2") == "offline"
        assert summary["rejected"] == bad_sent

        return {
            "total_unique_expected": total_valid,
            "db_rows_persisted": len(db_rows),
            "phase1_stats": phase1_stats.__dict__,
            "phase2_stats": runtime2.tracker.get_stats().__dict__,
            "spool_pending_final": runtime2.spool.pending_count(),
            "final_lwt_status": runtime2.device_lwt_status.get("esp32_tv2"),
            "recv_log_summary": summary,
        }


def main():
    parser = argparse.ArgumentParser(description="Run Day 26 TV3 soak & fault-injection suite")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--count", type=int, default=200)
    args = parser.parse_args()

    result = run_d26_fault_suite(args.host, args.port, total_valid=args.count)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

import csv
from pathlib import Path

from scripts.summarize_log import summarize_recv_log


def test_summarize_recv_log_computes_pdr_and_counts(tmp_path):
    csv_path = tmp_path / "recv_log.csv"
    rows = [
        ["2026-12-06T10:00:00+00:00", "t", "esp32_tv2", "B1", "1", "0", "Clean 75 bpm", "0", "ACCEPTED", "OK", "74.8", "99.6", "True", "0"],
        ["2026-12-06T10:00:04+00:00", "t", "esp32_tv2", "B1", "3", "8000", "No Finger", "1", "ACCEPTED", "GAP_DETECTED", "", "", "False", "1"],
        ["2026-12-06T10:00:05+00:00", "t", "esp32_tv2", "B1", "3", "8000", "No Finger", "0", "DUPLICATE", "DUPLICATE", "", "", "", ""],
        ["2026-12-06T10:00:06+00:00", "t", "", "", "", "", "", "0", "REJECTED", "INVALID_JSON", "", "", "", ""],
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["received_at", "topic", "device_id", "boot_id", "sequence", "uptime_ms", "case", "gap", "status", "reason", "hr", "spo2", "is_valid", "error_code"])
        w.writerows(rows)

    summary = summarize_recv_log(csv_path)
    assert summary["total_rows"] == 4
    assert summary["accepted_unique"] == 2
    assert summary["duplicate"] == 1
    assert summary["rejected"] == 1
    assert summary["total_gaps"] == 1
    assert summary["estimated_sent_by_sequence"] == 3
    assert summary["pdr_percent"] == 66.67
    assert summary["tv1_valid"] == 1
    assert summary["tv1_invalid"] == 1

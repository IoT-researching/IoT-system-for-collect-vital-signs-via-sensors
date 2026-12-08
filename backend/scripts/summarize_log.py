"""Summarize Day 14 transmission metrics (PDR, duplicates, gaps, TV1 validity) from recv_log.csv."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path


def summarize_recv_log(log_path: Path, sent_override: int | None = None) -> dict:
    if not log_path.exists():
        raise FileNotFoundError(f"Log file not found: {log_path}")

    with log_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    total_rows = len(rows)
    accepted_unique = 0
    duplicate = 0
    rejected = 0
    total_gaps = 0
    gap_events = 0
    tv1_valid = 0
    tv1_invalid = 0
    error_counts: Counter[str] = Counter()
    session_sequences: dict[tuple[str, str], list[int]] = defaultdict(list)

    for row in rows:
        status = (row.get("status") or "").strip()
        if status == "ACCEPTED":
            accepted_unique += 1
            device_id = (row.get("device_id") or "").strip()
            boot_id = (row.get("boot_id") or "").strip()
            seq_str = (row.get("sequence") or "").strip()
            if device_id and boot_id and seq_str.isdigit():
                session_sequences[(device_id, boot_id)].append(int(seq_str))

            gap_val = int(row.get("gap") or 0)
            if gap_val > 0:
                gap_events += 1
                total_gaps += gap_val

            is_valid_str = (row.get("is_valid") or "").strip().lower()
            if is_valid_str == "true":
                tv1_valid += 1
            elif is_valid_str == "false":
                tv1_invalid += 1

            err = (row.get("error_code") or "").strip()
            if err:
                error_counts[err] += 1
        elif status == "DUPLICATE":
            duplicate += 1
        elif status == "REJECTED":
            rejected += 1

    estimated_sent = 0
    for seqs in session_sequences.values():
        if seqs:
            estimated_sent += max(seqs) - min(seqs) + 1

    n_sent = sent_override if sent_override is not None else estimated_sent
    pdr = round((accepted_unique / n_sent) * 100.0, 2) if n_sent > 0 else None
    dup_rate = round((duplicate / total_rows) * 100.0, 2) if total_rows > 0 else None

    return {
        "total_rows": total_rows,
        "accepted_unique": accepted_unique,
        "duplicate": duplicate,
        "rejected": rejected,
        "gap_events": gap_events,
        "total_gaps": total_gaps,
        "sessions": len(session_sequences),
        "estimated_sent_by_sequence": estimated_sent,
        "n_sent_used": n_sent,
        "pdr_percent": pdr,
        "duplicate_rate_percent": dup_rate,
        "tv1_valid": tv1_valid,
        "tv1_invalid": tv1_invalid,
        "error_counts": dict(error_counts),
    }


def main():
    parser = argparse.ArgumentParser(description="Summarize TV3 recv_log.csv for D14 PDR reporting")
    parser.add_argument("--log", type=str, default="logs/recv_log.csv", help="Path to recv_log.csv")
    parser.add_argument("--sent", type=int, default=None, help="Optional exact N_sent from TV2 send log")
    args = parser.parse_args()

    path = Path(args.log)
    if not path.exists():
        print(f"No {path} yet")
        return

    summary = summarize_recv_log(path, sent_override=args.sent)
    print("===== TV3 RECV LOG SUMMARY (D14) =====")
    for key, val in summary.items():
        print(f"{key:28s}: {val}")
    print("Note: One-way latency is omitted unless ESP32 and server clocks are NTP-synchronized.")


if __name__ == "__main__":
    main()

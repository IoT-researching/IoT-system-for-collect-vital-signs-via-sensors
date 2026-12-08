import csv
import math

from app.storage.sqlite_repo import SQLiteRepository
from scripts.replay_bidmc import replay_bidmc_to_estimates


def test_replay_bidmc_exports_tv4_csv_and_handles_invalid_windows(tmp_path):
    in_csv = tmp_path / "bidmc_sample.csv"
    out_csv = tmp_path / "hr_estimates.csv"
    db_path = tmp_path / "bidmc.db"

    fs = 100
    with in_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Time [s]", "PLETH"])
        # 6 seconds clean 75 bpm sine, then 4 seconds flatline (no signal -> invalid)
        for i in range(600):
            t = i / fs
            val = 0.5 + 0.2 * math.sin(2 * math.pi * (75.0 / 60.0) * t)
            writer.writerow([f"{t:.3f}", f"{val:.6f}"])
        for i in range(600, 1000):
            t = i / fs
            writer.writerow([f"{t:.3f}", "0.500000"])

    summary = replay_bidmc_to_estimates(
        csv_path=in_csv,
        out_csv=out_csv,
        record_id="synth01",
        window_sec=4.0,
        step_sec=2.0,
        default_fs=100,
        sqlite_db=db_path,
    )
    assert summary["fs"] == 100
    assert summary["windows_total"] == 4
    assert summary["valid_windows"] >= 1
    assert summary["invalid_windows"] >= 1

    with out_csv.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 4
    assert any(r["is_valid"] == "true" and 72.0 <= float(r["hr_est_bpm"]) <= 78.0 for r in rows)
    assert any(r["is_valid"] == "false" and r["hr_est_bpm"] == "" for r in rows)

    repo = SQLiteRepository(str(db_path))
    assert len(repo.latest(limit=20, device_id="bidmc_synth01")) == 4

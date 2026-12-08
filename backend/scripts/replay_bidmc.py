"""Replay prepared BIDMC-derived PPG CSV through TV3->TV1 pipeline and export TV4 estimates CSV.

Outputs CSV columns `t_sec,hr_est_bpm,is_valid` compatible with TV4's `tools/import_bidmc.py`.
Notes:
- Single-channel BIDMC PLETH provides HR/PR estimation only; SpO2 cannot be validated from a
  single optical channel or uncalibrated scaling.
- Invalid windows write an empty `hr_est_bpm` (mapped to NULL by TV4) and `is_valid=false`.
"""
import argparse
import csv
from datetime import datetime, timezone
import math
from pathlib import Path

from app.schemas import RawSignalPayload
from app.storage.sqlite_repo import SQLiteRepository
from app.tv1_adapter import build_processed_measurement, run_tv1_processing


def _find_col(fieldnames: list[str], candidates: tuple[str, ...]) -> str | None:
    lower_map = {name.strip().lower(): name for name in fieldnames}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    return None


def load_bidmc_csv(
    csv_path: Path,
    default_fs: int = 125,
    pleth_dc: float = 100000.0,
    pleth_ac_scale: float = 1500.0,
) -> tuple[list[float], list[int], list[int], int]:
    """Load `t_sec`, `red`, `ir` arrays from a prepared CSV or BIDMC Signals CSV."""
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV file has no header")
        fields = list(reader.fieldnames)

        time_col = _find_col(fields, ("t_sec", "time [s]", "time_s", "time"))
        red_col = _find_col(fields, ("red",))
        ir_col = _find_col(fields, ("ir",))
        pleth_col = _find_col(fields, ("pleth", "ppg"))

        if red_col is None and ir_col is None and pleth_col is None:
            raise ValueError("CSV must contain either (red, ir) or a PLETH/PPG column")

        times: list[float] = []
        raw_red: list[float] = []
        raw_ir: list[float] = []

        for idx, row in enumerate(reader):
            t_val = float(row[time_col]) if time_col and row[time_col] else idx / float(default_fs)
            if red_col and ir_col:
                r_val = float(row[red_col])
                i_val = float(row[ir_col])
            else:
                p_val = float(row[pleth_col])
                r_val = p_val
                i_val = p_val
            if not (math.isfinite(t_val) and math.isfinite(r_val) and math.isfinite(i_val)):
                continue
            times.append(t_val)
            raw_red.append(r_val)
            raw_ir.append(i_val)

    if len(times) < 2:
        raise ValueError("Not enough finite samples in CSV")

    dt = times[1] - times[0]
    fs = int(round(1.0 / dt)) if dt > 0 else default_fs
    fs = max(1, min(fs, 1000))

    # If single-channel normalized PLETH (e.g. 0..1 or small floats), center into TV1 ADC scale
    if not (red_col and ir_col) and max(raw_ir) < 50000:
        mean_p = sum(raw_ir) / len(raw_ir)
        std_p = math.sqrt(sum((v - mean_p) ** 2 for v in raw_ir) / len(raw_ir)) or 1.0
        red = [max(0, int(round(pleth_dc + ((v - mean_p) / std_p) * pleth_ac_scale))) for v in raw_red]
        ir = [max(0, int(round(pleth_dc + ((v - mean_p) / std_p) * pleth_ac_scale))) for v in raw_ir]
    else:
        red = [max(0, int(round(v))) for v in raw_red]
        ir = [max(0, int(round(v))) for v in raw_ir]

    return times, red, ir, fs


def replay_bidmc_to_estimates(
    csv_path: Path,
    out_csv: Path,
    record_id: str = "bidmc01",
    window_sec: float = 4.0,
    step_sec: float = 2.0,
    default_fs: int = 125,
    sqlite_db: Path | None = None,
) -> dict:
    """Slide 4s windows over BIDMC CSV, run TV1 via TV3 adapter, and export TV4 CSV."""
    times, red, ir, fs = load_bidmc_csv(csv_path, default_fs=default_fs)
    win_n = max(1, int(round(window_sec * fs)))
    step_n = max(1, int(round(step_sec * fs)))

    repo = SQLiteRepository(str(sqlite_db)) if sqlite_db else None
    out_csv.parent.mkdir(parents=True, exist_ok=True)

    rows_out: list[list[object]] = []
    valid_count = 0
    invalid_count = 0
    seq = 0

    for start in range(0, len(times) - win_n + 1, step_n):
        end = start + win_n
        seq += 1
        t_end = round(times[end - 1], 3)
        payload = RawSignalPayload(
            schema_version="1.0",
            device_id=f"bidmc_{record_id}",
            boot_id="BIDMC001",
            sequence=seq,
            uptime_ms=int(round(t_end * 1000)),
            case=f"BIDMC_{record_id}",
            fs=fs,
            sample_count=win_n,
            red=red[start:end],
            ir=ir[start:end],
        )
        tv1_res = run_tv1_processing(payload)
        if tv1_res.is_valid and tv1_res.hr is not None:
            valid_count += 1
            rows_out.append([t_end, tv1_res.hr, "true"])
        else:
            invalid_count += 1
            rows_out.append([t_end, "", "false"])

        if repo is not None:
            rec = build_processed_measurement(payload, tv1_res, received_at=datetime.now(timezone.utc))
            repo.save(rec)

    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["t_sec", "hr_est_bpm", "is_valid"])
        writer.writerows(rows_out)

    return {
        "record_id": record_id,
        "fs": fs,
        "windows_total": len(rows_out),
        "valid_windows": valid_count,
        "invalid_windows": invalid_count,
        "output_csv": str(out_csv),
    }


def main():
    parser = argparse.ArgumentParser(description="Replay prepared BIDMC CSV through TV3/TV1 pipeline")
    parser.add_argument("--input", required=True, help="Path to prepared BIDMC/PPG CSV")
    parser.add_argument("--record", default="bidmc01", help="Record ID label (e.g. bidmc01)")
    parser.add_argument("--output", default="logs/hr_estimates_bidmc01.csv", help="Output estimates CSV for TV4")
    parser.add_argument("--window-sec", type=float, default=4.0)
    parser.add_argument("--step-sec", type=float, default=2.0)
    parser.add_argument("--fs", type=int, default=125)
    parser.add_argument("--sqlite-db", default=None, help="Optional SQLite DB path to also store records")
    args = parser.parse_args()

    summary = replay_bidmc_to_estimates(
        csv_path=Path(args.input),
        out_csv=Path(args.output),
        record_id=args.record,
        window_sec=args.window_sec,
        step_sec=args.step_sec,
        default_fs=args.fs,
        sqlite_db=Path(args.sqlite_db) if args.sqlite_db else None,
    )
    print("BIDMC_REPLAY_SUMMARY:", summary)


if __name__ == "__main__":
    main()

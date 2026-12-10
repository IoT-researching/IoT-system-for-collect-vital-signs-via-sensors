import pandas as pd
import numpy as np
from scipy.signal import butter, filtfilt, find_peaks
import matplotlib.pyplot as plt
import math

def bandpass_filter(signal, lowcut=0.5, highcut=4.0, fs=125, order=2):
    nyquist = 0.5 * fs
    b, a = butter(order, [lowcut / nyquist, highcut / nyquist], btype='band')
    return filtfilt(b, a, signal)

def process_ppg_bidmc(ppg_buffer, fs=125):
    try:
        if ppg_buffer is None:
            return {"hr": 0.0, "is_valid": False, "error_code": 2}
        sig = np.array(ppg_buffer, dtype=np.float64)
    except (TypeError, ValueError):
        return {"hr": 0.0, "is_valid": False, "error_code": 2}

    if len(sig) < 2 * fs or not np.all(np.isfinite(sig)):
        return {"hr": 0.0, "is_valid": False, "error_code": 2}

    # Kiểm tra tín hiệu phẳng trên dữ liệu BIDMC đã chuẩn hóa [0, 1]
    if np.std(sig) < 1e-4:
        return {"hr": 0.0, "is_valid": False, "error_code": 1}

    dc = np.mean(sig)
    ac_filtered = bandpass_filter(sig, lowcut=0.5, highcut=4.0, fs=fs)

    high_freq_noise = np.std((sig - dc) - ac_filtered)
    if np.std(ac_filtered) < 1e-5 or high_freq_noise > 1.5 * np.std(ac_filtered):
        return {"hr": 0.0, "is_valid": False, "error_code": 2}

    min_prominence = 0.3 * np.std(ac_filtered)
    peaks, _ = find_peaks(ac_filtered, distance=int(0.3 * fs), prominence=min_prominence)

    if len(peaks) < 2:
        return {"hr": 0.0, "is_valid": False, "error_code": 2}

    peak_intervals = np.diff(peaks) / fs
    if np.std(peak_intervals) > 0.25:
        return {"hr": 0.0, "is_valid": False, "error_code": 2}

    hr = 60.0 / np.mean(peak_intervals)
    if not math.isfinite(hr) or hr < 40.0 or hr > 200.0:
        return {"hr": 0.0, "is_valid": False, "error_code": 2}

    return {"hr": round(float(hr), 1), "is_valid": True, "error_code": 0}

if __name__ == "__main__":
    records = ["01", "02", "03"]
    fig, axes = plt.subplots(3, 1, figsize=(11, 8), sharex=True)

    for idx, rec in enumerate(records):
        sig_df = pd.read_csv(f"bidmc_{rec}_Signals.csv")
        num_df = pd.read_csv(f"bidmc_{rec}_Numerics.csv")
        sig_df.columns = [c.strip() for c in sig_df.columns]
        num_df.columns = [c.strip() for c in num_df.columns]

        pleth = sig_df["PLETH"].values
        fs = 125
        win_samples = 4 * fs  # 500 mẫu = 4 giây

        rows = []
        for t_end in range(4, 481):
            end_idx = t_end * fs
            start_idx = end_idx - win_samples
            res = process_ppg_bidmc(pleth[start_idx:end_idx], fs=fs)
            rows.append({
                "t_sec": t_end,
                "hr_est_bpm": res["hr"] if res["is_valid"] else np.nan,
                "is_valid": res["is_valid"]
            })

        est_df = pd.DataFrame(rows)

        # Xuất CSV đúng chuẩn (để trống ô nếu invalid)
        out_csv = pd.DataFrame({
            "t_sec": est_df["t_sec"],
            "hr_est_bpm": est_df["hr_est_bpm"].apply(lambda x: "" if pd.isna(x) else f"{x:.1f}"),
            "is_valid": est_df["is_valid"].apply(lambda x: "true" if x else "false")
        })
        out_csv.to_csv(f"hr_estimates_bidmc{rec}.csv", index=False)

        # Tính MAE / RMSE đối chiếu với cột PULSE (1 Hz)
        merged = pd.merge(est_df, num_df[["Time [s]", "PULSE"]], left_on="t_sec", right_on="Time [s]", how="inner")
        valid = merged[merged["is_valid"] & merged["PULSE"].notna() & (merged["PULSE"] > 0)]
        mae = np.mean(np.abs(valid["hr_est_bpm"] - valid["PULSE"]))
        rmse = np.sqrt(np.mean((valid["hr_est_bpm"] - valid["PULSE"]) ** 2))

        print(f"[BIDMC {rec}] Hợp lệ: {merged['is_valid'].mean()*100:.1f}% | MAE: {mae:.2f} bpm | RMSE: {rmse:.2f} bpm")

        ax = axes[idx]
        ax.plot(merged["t_sec"], merged["PULSE"], label="Tham chiếu PULSE (1 Hz)", color="#1f77b4", linewidth=1.5)
        ax.plot(merged["t_sec"], merged["hr_est_bpm"], label="Ước lượng PPG", color="#d62728", linestyle="--", linewidth=1.3)
        ax.set_ylabel("Nhịp mạch (bpm)")
        ax.set_title(f"BIDMC {rec}: MAE = {mae:.2f} bpm | RMSE = {rmse:.2f} bpm")
        ax.legend(loc="upper right")
        ax.grid(True, alpha=0.3)

    axes[-1].set_xlabel("Thời gian cuối cửa sổ t_sec (giây)")
    plt.tight_layout()
    plt.savefig("bidmc_hr_comparison.png", dpi=150)
    plt.show()
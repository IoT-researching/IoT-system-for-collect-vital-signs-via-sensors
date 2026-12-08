
import argparse
import json
import math
import random
import time
import uuid
from pathlib import Path


# ==============================
# 1. CONFIG
# ==============================

FS = 100
SAMPLE_COUNT = 400
WINDOW_SECONDS = SAMPLE_COUNT / FS

DEVICE_ID = "esp32_tv2"

BASE_CASES = [
    "Clean 60 bpm",
    "Clean 75 bpm",
    "Clean 90 bpm",
    "Noisy 75 bpm",
    "No Finger",
]

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = PROJECT_ROOT / "samples"
DEFAULT_OUTPUT = SAMPLES_DIR / "mock_messages.jsonl"


# ==============================
# 2. GENERATE SIGNAL
# ==============================

def generate_signal(case_name: str, seed: int | None = None):
    """
    Tạo tín hiệu RED/IR mô phỏng.
    Đây chỉ là dữ liệu giả để test Backend,
    không phải tín hiệu y tế thực tế.
    """

    rng = random.Random(seed)

    # Xác định HR từ tên kịch bản
    if "60 bpm" in case_name:
        hr = 60
    elif "75 bpm" in case_name:
        hr = 75
    elif "90 bpm" in case_name:
        hr = 90
    else:
        hr = 75

    red = []
    ir = []

    # No Finger: tín hiệu rất thấp
    if case_name == "No Finger":
        red_base = 1000
        ir_base = 1200
        pulse_amplitude = 10
    else:
        red_base = 95000
        ir_base = 110000
        pulse_amplitude = 500

    # Biến HR thành tần số dao động
    pulse_frequency = hr / 60.0

    for i in range(SAMPLE_COUNT):

        # Thời điểm của sample thứ i
        t = i / FS

        # Dao động mạch mô phỏng
        pulse = (
            math.sin(2 * math.pi * pulse_frequency * t)
            + 0.25 * math.sin(
                4 * math.pi * pulse_frequency * t
            )
        )

        # Nhiễu
        noise_level = 30

        if case_name.startswith("Noisy"):
            noise_level = 250

        red_noise = rng.gauss(0, noise_level)
        ir_noise = rng.gauss(0, noise_level)

        red_value = int(
            red_base
            + pulse_amplitude * pulse
            + red_noise
        )

        ir_value = int(
            ir_base
            + pulse_amplitude * 1.2 * pulse
            + ir_noise
        )

        # Đảm bảo dữ liệu không âm
        red_value = max(0, red_value)
        ir_value = max(0, ir_value)

        red.append(red_value)
        ir.append(ir_value)

    return red, ir


# ==============================
# 3. CREATE MESSAGE
# ==============================

def create_message(
    case_name: str,
    boot_id: str,
    sequence: int,
    uptime_ms: int,
    seed: int | None = None,
):
    red, ir = generate_signal(case_name, seed)

    message = {
        "schema_version": "1.0",
        "device_id": DEVICE_ID,
        "boot_id": boot_id,
        "sequence": sequence,
        "uptime_ms": uptime_ms,
        "case": case_name,
        "fs": FS,
        "sample_count": SAMPLE_COUNT,
        "red": red,
        "ir": ir,
    }

    return message


# ==============================
# 4. WRITE SAMPLE JSON
# ==============================

def create_sample_json():
    sample = create_message(
        case_name="Clean 75 bpm",
        boot_id="SAMPLE001",
        sequence=1,
        uptime_ms=0,
        seed=75
    )

    sample_path = PROJECT_ROOT / "samples" / "clean_75.json"

    sample_path.parent.mkdir(parents=True, exist_ok=True)

    with sample_path.open("w", encoding="utf-8") as f:
        json.dump(sample, f, indent=2, ensure_ascii=False)

    print(f"[SUCCESS] Sample created: {sample_path}")
    print(f"[INFO] RED samples: {len(sample['red'])}")
    print(f"[INFO] IR samples: {len(sample['ir'])}")

# ==============================
# 5. FAKE PUBLISHER
# ==============================

def run_publisher(
    count: int,
    interval: float,
    duplicate_rate: float,
    drop_rate: float,
    output_file: Path,
    seed: int | None = None,
):

    rng = random.Random(seed)

    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    # Mô phỏng một lần boot ESP32
    boot_id = uuid.uuid4().hex[:8].upper()

    sequence = 0
    uptime_ms = 0

    previous_message = None

    sent_count = 0
    dropped_count = 0
    duplicated_count = 0

    print("=" * 50)
    print("FAKE PUBLISHER - TV3 DAY 4")
    print("=" * 50)
    print(f"Device ID       : {DEVICE_ID}")
    print(f"Boot ID        : {boot_id}")
    print(f"Message count  : {count}")
    print(f"Interval       : {interval} seconds")
    print(f"Duplicate rate : {duplicate_rate}")
    print(f"Drop rate      : {drop_rate}")
    print(f"Output         : {output_file}")
    print("=" * 50)

    with output_file.open("w", encoding="utf-8") as f:

        for i in range(count):

            # Mô phỏng packet bị mất
            if rng.random() < drop_rate:
                dropped_count += 1

                print(
                    f"[DROP] Message attempt {i + 1}"
                )

                time.sleep(interval)
                continue

            # Mô phỏng duplicate
            if (
                previous_message is not None
                and rng.random() < duplicate_rate
            ):
                message = previous_message.copy()

                duplicated_count += 1

                print(
                    f"[DUPLICATE] "
                    f"sequence={message['sequence']}"
                )

            else:
                # Tạo message mới
                sequence += 1

                case_name = BASE_CASES[
                    (sequence - 1) % len(BASE_CASES)
                ]

                message = create_message(
                    case_name=case_name,
                    boot_id=boot_id,
                    sequence=sequence,
                    uptime_ms=uptime_ms,
                    seed=(seed or 0) + sequence,
                )

                previous_message = message.copy()

                uptime_ms += int(
                    WINDOW_SECONDS * 1000
                )

            # JSON serialization
            json_message = json.dumps(
                message,
                ensure_ascii=False,
            )

            # Ghi JSON Lines:
            # Mỗi dòng là một message độc lập
            f.write(json_message + "\n")
            f.flush()

            sent_count += 1

            print(
                f"[GENERATED] "
                f"sequence={message['sequence']} "
                f"case={message['case']} "
                f"RED={len(message['red'])} "
                f"IR={len(message['ir'])}"
            )

            time.sleep(interval)

    print("\n" + "=" * 50)
    print("SUMMARY")
    print("=" * 50)
    print(f"Generated messages : {sent_count}")
    print(f"Duplicate messages: {duplicated_count}")
    print(f"Dropped attempts  : {dropped_count}")
    print(f"File saved       : {output_file}")
    print("=" * 50)


# ==============================
# 6. MAIN
# ==============================

def main():

    parser = argparse.ArgumentParser(
        description="TV3 Fake PPG Publisher"
    )

    parser.add_argument(
        "--count",
        type=int,
        default=10,
        help="Number of message attempts",
    )

    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Interval between attempts in seconds",
    )

    parser.add_argument(
        "--duplicate-rate",
        type=float,
        default=0.0,
        help="Duplicate probability from 0 to 1",
    )

    parser.add_argument(
        "--drop-rate",
        type=float,
        default=0.0,
        help="Drop probability from 0 to 1",
    )

    parser.add_argument(
        "--output",
        type=str,
        default=str(DEFAULT_OUTPUT),
        help="Output JSONL file",
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility",
    )

    parser.add_argument(
        "--make-sample",
        action="store_true",
        help="Generate clean_75.json",
    )

    args = parser.parse_args()

    if args.count <= 0:
        parser.error("--count must be greater than 0")

    if args.interval < 0:
        parser.error("--interval cannot be negative")

    if not 0 <= args.duplicate_rate <= 1:
        parser.error("--duplicate-rate must be from 0 to 1")

    if not 0 <= args.drop_rate <= 1:
        parser.error("--drop-rate must be from 0 to 1")

    if args.make_sample:
        create_sample_json()

    run_publisher(
        count=args.count,
        interval=args.interval,
        duplicate_rate=args.duplicate_rate,
        drop_rate=args.drop_rate,
        output_file=Path(args.output),
        seed=args.seed,
    )


if __name__ == "__main__":
    main()

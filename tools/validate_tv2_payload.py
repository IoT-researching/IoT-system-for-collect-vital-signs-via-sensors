
import json
import re
from pathlib import Path

# Đường dẫn đến payload mẫu
PROJECT_ROOT = Path(__file__).resolve().parent.parent

PAYLOAD_FILE = (
    PROJECT_ROOT
    / "firmware"
    / "wokwi_esp32"
    / "test_data"
    / "tv2_clean_75bpm_metadata.json"
)

REQUIRED_FIELDS = {
    "schema_version",
    "device_id",
    "boot_id",
    "sequence",
    "uptime_ms",
    "fs",
    "sample_count",
    "red",
    "ir"
}

ALLOWED_FIELDS = REQUIRED_FIELDS | {"case"}


def validate_payload(data):
    errors = []

    if not isinstance(data, dict):
        return ["JSON phải là một object."]

    # Kiểm tra trường bắt buộc
    missing = REQUIRED_FIELDS - set(data.keys())
    if missing:
        errors.append(f"Thiếu trường: {sorted(missing)}")

    # Kiểm tra trường không được khai báo
    extra = set(data.keys()) - ALLOWED_FIELDS
    if extra:
        errors.append(f"Có trường không được phép: {sorted(extra)}")

    if errors:
        return errors

    # Kiểm tra metadata
    if data["schema_version"] != "1.0":
        errors.append("schema_version phải bằng '1.0'.")

    if not isinstance(data["device_id"], str) or not data["device_id"]:
        errors.append("device_id phải là chuỗi không rỗng.")

    boot_id = data["boot_id"]
    if not isinstance(boot_id, str) or not re.fullmatch(
        r"[0-9a-fA-F]{8}", boot_id
    ):
        errors.append("boot_id phải gồm đúng 8 ký tự hexadecimal.")

    for field in ("sequence", "uptime_ms", "fs", "sample_count"):
        if type(data[field]) is not int:
            errors.append(f"{field} phải là số nguyên.")

    if type(data["sequence"]) is int and data["sequence"] < 0:
        errors.append("sequence không được âm.")

    if type(data["uptime_ms"]) is int and data["uptime_ms"] < 0:
        errors.append("uptime_ms không được âm.")

    if data["fs"] != 100:
        errors.append("fs phải bằng 100.")

    if data["sample_count"] != 400:
        errors.append("sample_count phải bằng 400.")

    if "case" in data and not isinstance(data["case"], str):
        errors.append("case phải là chuỗi.")

    # Kiểm tra hai kênh PPG
    for channel in ("red", "ir"):
        values = data[channel]

        if not isinstance(values, list):
            errors.append(f"{channel} phải là một mảng.")
            continue

        if len(values) != 400:
            errors.append(
                f"{channel} phải có 400 phần tử, hiện có {len(values)}."
            )

        invalid_values = [
            value for value in values
            if type(value) is not int or value < 0
        ]

        if invalid_values:
            errors.append(
                f"{channel} có giá trị không phải số nguyên "
                "không âm."
            )

    return errors


def main():
    print("=== TV2 JSON PAYLOAD VALIDATOR ===")

    if not PAYLOAD_FILE.exists():
        print("[ERROR] Không tìm thấy file:")
        print(PAYLOAD_FILE)
        return

    try:
        with open(PAYLOAD_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError as error:
        print("[FAIL] JSON không hợp lệ:")
        print(error)
        return

    errors = validate_payload(data)

    if errors:
        print("[FAIL] Payload không đạt yêu cầu:")
        for error in errors:
            print("-", error)
    else:
        print("[PASS] Payload hợp lệ.")
        print("Device ID:", data["device_id"])
        print("Boot ID:", data["boot_id"])
        print("Case:", data.get("case", "Không có"))
        print("Sampling frequency:", data["fs"], "Hz")
        print("RED samples:", len(data["red"]))
        print("IR samples:", len(data["ir"]))


if __name__ == "__main__":
    main()

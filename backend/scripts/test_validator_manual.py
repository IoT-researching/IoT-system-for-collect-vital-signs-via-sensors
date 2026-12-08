"""Manual check script for the TV2->TV3 MQTT payload validator."""
import json
from pathlib import Path

from app.validator import validate_payload


def main():
    clean_bytes = Path("samples/clean_75.json").read_bytes()
    bad_sample = json.loads(clean_bytes.decode("utf-8"))
    bad_sample["red"] = bad_sample["red"][:10]  # mismatch sample_count=400

    tests = [
        ("VALID_CLEAN_75", clean_bytes),
        ("INVALID_JSON", b"not_json"),
        ("LENGTH_MISMATCH", json.dumps(bad_sample).encode("utf-8")),
    ]

    for name, payload in tests:
        result = validate_payload(payload, expected_device_id="esp32_tv2")
        print(f"\n===== {name} =====")
        print("status:", result.status.value, "| reasons:", [r.value for r in result.reason_codes])


if __name__ == "__main__":
    main()

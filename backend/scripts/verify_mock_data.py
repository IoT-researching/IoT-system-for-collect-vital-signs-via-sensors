
import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_FILE = PROJECT_ROOT / "samples" / "mock_messages.jsonl"


def verify_message(message, line_number):

    errors = []

    # Metadata
    if message.get("schema_version") != "1.0":
        errors.append("Invalid schema_version")

    if not message.get("device_id"):
        errors.append("Missing device_id")

    if not message.get("boot_id"):
        errors.append("Missing boot_id")

    if not isinstance(message.get("sequence"), int):
        errors.append("sequence must be integer")

    if message.get("sequence", -1) < 0:
        errors.append("sequence must be non-negative")

    # Sampling configuration
    if message.get("fs") != 100:
        errors.append("fs must be 100")

    if message.get("sample_count") != 400:
        errors.append("sample_count must be 400")

    # RED
    red = message.get("red")

    if not isinstance(red, list):
        errors.append("RED must be list")
    elif len(red) != 400:
        errors.append("RED must contain 400 samples")
    elif not all(
        isinstance(x, int) and x >= 0
        for x in red
    ):
        errors.append("RED contains invalid values")

    # IR
    ir = message.get("ir")

    if not isinstance(ir, list):
        errors.append("IR must be list")
    elif len(ir) != 400:
        errors.append("IR must contain 400 samples")
    elif not all(
        isinstance(x, int) and x >= 0
        for x in ir
    ):
        errors.append("IR contains invalid values")

    if errors:
        print(f"[FAIL] Line {line_number}")

        for error in errors:
            print(f"       - {error}")

        return False

    print(
        f"[PASS] Line {line_number} | "
        f"sequence={message['sequence']} | "
        f"case={message.get('case')} | "
        f"RED={len(red)} | IR={len(ir)}"
    )

    return True


def main():

    if not INPUT_FILE.exists():
        print("[ERROR] File does not exist")
        print(INPUT_FILE)
        return

    total = 0
    passed = 0
    failed = 0

    with INPUT_FILE.open(
        "r",
        encoding="utf-8"
    ) as file:

        for line_number, line in enumerate(
            file,
            start=1
        ):

            if not line.strip():
                continue

            total += 1

            try:
                message = json.loads(line)

                if verify_message(
                    message,
                    line_number
                ):
                    passed += 1
                else:
                    failed += 1

            except json.JSONDecodeError as e:
                print(
                    f"[FAIL] Line {line_number} "
                    f"JSON parse error: {e}"
                )

                failed += 1

    print("\n===== VERIFICATION SUMMARY =====")
    print(f"Total : {total}")
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")

    if failed == 0:
        print("RESULT: ALL MESSAGES VALID")
    else:
        print("RESULT: SOME MESSAGES INVALID")


if __name__ == "__main__":
    main()

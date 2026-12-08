"""Export latest SQLite measurements to CSV."""
import csv

from app.config import get_settings
from app.storage.sqlite_repo import SQLiteRepository


def main():
    rows = SQLiteRepository(get_settings().sqlite_path).latest(limit=10000)
    if not rows:
        print("No measurements to export")
        return
    with open("measurements_export.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Exported {len(rows)} rows to measurements_export.csv")


if __name__ == "__main__":
    main()

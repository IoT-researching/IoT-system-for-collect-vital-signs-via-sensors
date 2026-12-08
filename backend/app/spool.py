"""JSONL spool buffer for DB outages with idempotent replay support."""
from pathlib import Path
from threading import Lock

from app.schemas import ProcessedMeasurement
from app.storage.base import MeasurementRepository


class JsonlSpool:
    """Thread-safe local JSONL spool when DB writes fail."""

    def __init__(self, path: str = "logs/spool.jsonl"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()

    def append(self, measurement: ProcessedMeasurement) -> None:
        with self._lock:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(measurement.model_dump_json() + "\n")

    def pending_count(self) -> int:
        with self._lock:
            if not self.path.exists():
                return 0
            return sum(1 for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip())

    def replay(self, repo: MeasurementRepository) -> tuple[int, int]:
        """Replay spooled records into repo; keep only lines that still fail."""
        with self._lock:
            if not self.path.exists():
                return 0, 0
            lines = [line for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
            if not lines:
                return 0, 0

            replayed = 0
            remaining: list[str] = []
            for idx, line in enumerate(lines):
                try:
                    record = ProcessedMeasurement.model_validate_json(line)
                    repo.save(record)
                    replayed += 1
                except Exception:
                    remaining.extend(lines[idx:])
                    break

            if remaining:
                self.path.write_text("\n".join(remaining) + "\n", encoding="utf-8")
            else:
                self.path.unlink(missing_ok=True)

            return replayed, len(remaining)

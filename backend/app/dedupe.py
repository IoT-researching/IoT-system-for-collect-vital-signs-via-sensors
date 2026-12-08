"""In-memory LRU deduplication and boot-aware sequence tracking.

Uses the agreed deduplication key: (device_id, boot_id, sequence).
Note: DB UNIQUE constraint is still required when storage integration is finalized.
"""
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from typing import Hashable


DedupeKey = tuple[str, str, int]


class LRUCache:
    """Thread-safe bounded LRU cache for seen deduplication keys."""

    def __init__(self, capacity: int = 10_000):
        self.capacity = capacity
        self._items: OrderedDict[Hashable, bool] = OrderedDict()
        self._lock = Lock()

    def seen_or_add(self, key: Hashable) -> bool:
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return True
            self._items[key] = True
            if len(self._items) > self.capacity:
                self._items.popitem(last=False)
            return False


@dataclass(frozen=True)
class SequenceCheckResult:
    key: DedupeKey
    accepted: bool
    is_duplicate: bool
    new_boot: bool
    gap: int
    out_of_order: bool
    status: str
    reason: str


@dataclass
class PipelineStats:
    received_total: int = 0
    accepted_unique: int = 0
    duplicate: int = 0
    rejected: int = 0
    gap_events: int = 0
    total_gaps: int = 0
    out_of_order: int = 0
    boot_resets: int = 0


class SequenceTracker:
    """Track (device_id, boot_id, sequence) uniqueness, gaps, ordering, and reboots."""

    def __init__(self, capacity: int = 10_000):
        self._seen = LRUCache(capacity=capacity)
        self._active_boot: dict[str, str] = {}
        self._highest_seq: dict[tuple[str, str], int] = {}
        self._stats = PipelineStats()
        self._lock = Lock()

    def seed_known(self, keys: list[DedupeKey]) -> None:
        """Pre-populate seen keys (e.g. from DB on restart) without altering counters."""
        with self._lock:
            for device_id, boot_id, sequence in keys:
                self._seen.seen_or_add((device_id, boot_id, sequence))
                session = (device_id, boot_id)
                prev_high = self._highest_seq.get(session)
                if prev_high is None or sequence > prev_high:
                    self._highest_seq[session] = sequence
                self._active_boot[device_id] = boot_id

    def record_rejected(self) -> None:
        with self._lock:
            self._stats.received_total += 1
            self._stats.rejected += 1

    def check(self, device_id: str, boot_id: str, sequence: int) -> SequenceCheckResult:
        """Evaluate a validated message against (device_id, boot_id, sequence)."""
        key: DedupeKey = (device_id, boot_id, sequence)

        with self._lock:
            self._stats.received_total += 1

            if self._seen.seen_or_add(key):
                self._stats.duplicate += 1
                return SequenceCheckResult(
                    key=key,
                    accepted=False,
                    is_duplicate=True,
                    new_boot=False,
                    gap=0,
                    out_of_order=False,
                    status="DUPLICATE",
                    reason="DUPLICATE",
                )

            self._stats.accepted_unique += 1
            prev_boot = self._active_boot.get(device_id)
            new_boot = prev_boot is not None and prev_boot != boot_id
            if new_boot:
                self._stats.boot_resets += 1
            self._active_boot[device_id] = boot_id

            session = (device_id, boot_id)
            highest = self._highest_seq.get(session)

            gap = 0
            out_of_order = False
            reason = "NEW_BOOT" if new_boot else "OK"

            if highest is None:
                self._highest_seq[session] = sequence
            elif sequence > highest:
                gap = sequence - highest - 1
                if gap > 0:
                    self._stats.gap_events += 1
                    self._stats.total_gaps += gap
                    reason = "GAP_DETECTED"
                self._highest_seq[session] = sequence
            else:
                out_of_order = True
                self._stats.out_of_order += 1
                reason = "OUT_OF_ORDER"

            return SequenceCheckResult(
                key=key,
                accepted=True,
                is_duplicate=False,
                new_boot=new_boot,
                gap=gap,
                out_of_order=out_of_order,
                status="ACCEPTED",
                reason=reason,
            )

    def get_stats(self) -> PipelineStats:
        with self._lock:
            return PipelineStats(**self._stats.__dict__)

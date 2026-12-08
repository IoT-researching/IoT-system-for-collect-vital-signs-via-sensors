from app.dedupe import LRUCache, SequenceTracker


def test_lru_cache_eviction():
    cache = LRUCache(capacity=2)
    assert cache.seen_or_add(("d", "b1", 1)) is False
    assert cache.seen_or_add(("d", "b1", 2)) is False
    assert cache.seen_or_add(("d", "b1", 1)) is True  # refreshes 1
    assert cache.seen_or_add(("d", "b1", 3)) is False  # evicts 2
    assert cache.seen_or_add(("d", "b1", 2)) is False  # 2 was evicted


def test_sequence_tracker_dedupe_and_reboot():
    tracker = SequenceTracker()

    r1 = tracker.check("esp32_tv2", "BOOT_A", 1)
    assert r1.accepted is True
    assert r1.is_duplicate is False
    assert r1.gap == 0

    dup = tracker.check("esp32_tv2", "BOOT_A", 1)
    assert dup.accepted is False
    assert dup.is_duplicate is True
    assert dup.status == "DUPLICATE"

    # Reboot: new boot_id resets sequence to 1 without being treated as duplicate
    reboot = tracker.check("esp32_tv2", "BOOT_B", 1)
    assert reboot.accepted is True
    assert reboot.is_duplicate is False
    assert reboot.new_boot is True
    assert reboot.gap == 0

    # Delayed duplicate from previous boot is still caught by (device_id, boot_id, sequence)
    old_dup = tracker.check("esp32_tv2", "BOOT_A", 1)
    assert old_dup.accepted is False
    assert old_dup.is_duplicate is True


def test_sequence_tracker_gap_and_out_of_order():
    tracker = SequenceTracker()

    assert tracker.check("esp32_tv2", "BOOT_A", 1).gap == 0

    gapped = tracker.check("esp32_tv2", "BOOT_A", 4)
    assert gapped.accepted is True
    assert gapped.gap == 2
    assert gapped.reason == "GAP_DETECTED"

    ooo = tracker.check("esp32_tv2", "BOOT_A", 2)
    assert ooo.accepted is True
    assert ooo.out_of_order is True
    assert ooo.reason == "OUT_OF_ORDER"

    stats = tracker.get_stats()
    assert stats.received_total == 3
    assert stats.accepted_unique == 3
    assert stats.gap_events == 1
    assert stats.total_gaps == 2
    assert stats.out_of_order == 1

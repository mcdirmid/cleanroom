"""Unit tests for concrete RingBuffer singleton implementation."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from ring_buffer.lib_b import ring_buffer_impl
from ring_buffer.lib_b.ring_buffer import BufferEmptyError, BufferError


class RingBufferImplTest(LifecycleTestCase):
    """Unit test suite for bounded circular ring buffer implementation."""

    target = ring_buffer_impl.RingBuffer

    def test_initial_state_and_empty_snapshot(self) -> None:
        """Verify buffer initializes empty with default capacity 10."""
        self.assertEqual(self.sut.capacity, 10)
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:ring_buffer.snapshot_items.fifo_order]

    def test_push_within_capacity_stores_items_and_returns_none(self) -> None:
        """Verify pushing items below capacity stores them in FIFO order and returns None."""
        for index in range(5):
            evicted = self.sut.push(f"item-{index}")
            self.assertIsNone(evicted)  # [slug:ring_buffer.push.available_capacity]
            self.assertEqual(self.sut.size, index + 1)  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(
            self.sut.snapshot_items(),  # [slug:ring_buffer.snapshot_items.fifo_order]
            ["item-0", "item-1", "item-2", "item-3", "item-4"],
        )

    def test_push_at_capacity_evicts_oldest_item(self) -> None:
        """Verify pushing into a full buffer evicts the oldest item and keeps size at capacity."""
        for index in range(self.sut.capacity):
            self.assertIsNone(self.sut.push(index))  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(self.sut.size, self.sut.capacity)

        evicted_first = self.sut.push(100)
        self.assertEqual(evicted_first, 0)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(self.sut.size, self.sut.capacity)  # [slug:ring_buffer.push.overwrite_eviction]

        evicted_second = self.sut.push(101)
        self.assertEqual(evicted_second, 1)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(self.sut.size, self.sut.capacity)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(
            self.sut.snapshot_items(),  # [slug:ring_buffer.snapshot_items.fifo_order]
            [2, 3, 4, 5, 6, 7, 8, 9, 100, 101],
        )

    def test_pop_removes_oldest_and_decrements_size(self) -> None:
        """Verify popping removes items in FIFO order and decrements size."""
        self.sut.push("a")
        self.sut.push("b")
        self.sut.push("c")

        first = self.sut.pop()
        self.assertEqual(first, "a")  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(self.sut.size, 2)  # [slug:ring_buffer.pop.non_empty]

        second = self.sut.pop()
        self.assertEqual(second, "b")  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(self.sut.size, 1)  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(self.sut.snapshot_items(), ["c"])  # [slug:ring_buffer.snapshot_items.fifo_order]

    def test_pop_empty_buffer_raises_buffer_empty_error(self) -> None:
        """Verify popping from an empty buffer raises BufferEmptyError."""
        self.assertTrue(issubclass(BufferEmptyError, BufferError))
        with self.assertRaises(BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer]
            self.sut.pop()

    def test_clear_resets_size_and_removes_all_items(self) -> None:
        """Verify clearing removes all stored items and resets size to zero."""
        for value in ("x", "y", "z"):
            self.sut.push(value)
        self.sut.clear()
        self.assertEqual(self.sut.size, 0)  # [slug:ring_buffer.clear.reset_size]
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:ring_buffer.clear.reset_size] [slug:ring_buffer.snapshot_items.fifo_order]

    def test_snapshot_items_is_non_destructive_and_fresh_across_wraparound(self) -> None:
        """Verify snapshot returns a fresh FIFO list without mutating wrapped circular state."""
        for value in range(10):
            self.sut.push(value)
        for _ in range(4):
            self.sut.pop()
        for value in range(10, 14):
            self.assertIsNone(self.sut.push(value))  # [slug:ring_buffer.push.available_capacity]

        snap = self.sut.snapshot_items()
        self.assertEqual(snap, [4, 5, 6, 7, 8, 9, 10, 11, 12, 13])  # [slug:ring_buffer.snapshot_items.fifo_order]
        snap.append(999)
        self.assertEqual(self.sut.size, 10)  # [slug:ring_buffer.snapshot_items.fifo_order]
        self.assertEqual(
            self.sut.snapshot_items(),  # [slug:ring_buffer.snapshot_items.fifo_order]
            [4, 5, 6, 7, 8, 9, 10, 11, 12, 13],
        )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T19:16:53Z
# LAST_CHANGED: 2026-11-30T19:15:08Z
# CHANGES:
# - [2026-11-30T19:15:08Z] [kind:behavior] [Lines: NEW] Delta: New file (7 symbols): RingBufferImplTest.test_clear_resets_size_and_removes_all_items, RingBufferImplTest.test_initial_state_and_empty_snapshot, RingBufferImplTest.test_pop_empty_buffer_raises_buffer_
# COVERAGE_AUDIT: 2026-11-30T19:15:08Z
# CROSS_QA_A_AUDIT: 2026-11-30T19:16:52Z
# CROSS_QA_B_AUDIT: 2026-11-30T19:16:53Z
# QA_AUDIT: 2026-11-30T19:15:08Z
# TEST_REQ_AUDIT: 2026-11-30T19:15:27Z
# --- END AUTOFAB METADATA ---

"""Unit tests for bounded circular ring buffer implementation."""

from __future__ import annotations

import unittest

from ring_buffer.lib_a import ring_buffer_impl
from ring_buffer.lib_a.ring_buffer import BufferEmptyError
from support.lib.lifecycle import LifecycleTestCase


class RingBufferImplTest(LifecycleTestCase):
    """Unit tests verifying RingBuffer FIFO, eviction, clear, and snapshot contracts."""

    target = ring_buffer_impl.RingBuffer

    def test_initial_state_is_empty_with_default_capacity(self) -> None:
        """Verify buffer initializes empty with default capacity of 10."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        self.assertEqual(buf.capacity, 10)
        self.assertEqual(buf.size, 0)
        self.assertEqual(buf.snapshot_items(), [])  # [slug:ring_buffer.snapshot_items.fifo_order]

    def test_push_within_capacity_stores_items_and_returns_none(self) -> None:
        """Verify pushing below capacity stores items in FIFO order and returns None."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        for idx in range(5):
            result = buf.push(f"item-{idx}")
            self.assertIsNone(result)  # [slug:ring_buffer.push.available_capacity]
            self.assertEqual(buf.size, idx + 1)  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(
            buf.snapshot_items(),
            ["item-0", "item-1", "item-2", "item-3", "item-4"],
        )  # [slug:ring_buffer.snapshot_items.fifo_order]

    def test_push_at_capacity_evicts_oldest_item(self) -> None:
        """Verify pushing when full evicts oldest item and maintains size at capacity."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        for idx in range(buf.capacity):
            self.assertIsNone(buf.push(idx))  # [slug:ring_buffer.push.available_capacity]

        evicted_first = buf.push(10)
        self.assertEqual(evicted_first, 0)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(buf.size, buf.capacity)  # [slug:ring_buffer.push.overwrite_eviction]

        evicted_second = buf.push(11)
        self.assertEqual(evicted_second, 1)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(buf.size, buf.capacity)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(
            buf.snapshot_items(),
            [2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
        )  # [slug:ring_buffer.snapshot_items.fifo_order]

    def test_pop_returns_oldest_item_and_decrements_size(self) -> None:
        """Verify popping removes and returns oldest items in FIFO order across wrap-around."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        for idx in range(buf.capacity):
            buf.push(idx)
        buf.push(10)
        buf.push(11)

        first_popped = buf.pop()
        self.assertEqual(first_popped, 2)  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(buf.size, 9)  # [slug:ring_buffer.pop.non_empty]

        self.assertIsNone(buf.push(12))  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(buf.size, 10)  # [slug:ring_buffer.push.available_capacity]

        drained = [buf.pop() for _ in range(buf.size)]
        self.assertEqual(drained, [3, 4, 5, 6, 7, 8, 9, 10, 11, 12])  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(buf.size, 0)  # [slug:ring_buffer.pop.non_empty]

    def test_pop_empty_buffer_raises_buffer_empty_error(self) -> None:
        """Verify popping from an empty buffer raises BufferEmptyError."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        with self.assertRaises(BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer]
            buf.pop()

    def test_pop_after_draining_raises_buffer_empty_error(self) -> None:
        """Verify popping after removing all items raises BufferEmptyError."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        buf.push("only")
        self.assertEqual(buf.pop(), "only")  # [slug:ring_buffer.pop.non_empty]
        with self.assertRaises(BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer]
            buf.pop()

    def test_clear_resets_size_and_allows_reuse(self) -> None:
        """Verify clear removes all items, resets size to zero, and allows subsequent pushes."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        for idx in range(4):
            buf.push(idx)
        buf.clear()
        self.assertEqual(buf.size, 0)  # [slug:ring_buffer.clear.reset_size]
        self.assertEqual(buf.snapshot_items(), [])  # [slug:ring_buffer.clear.reset_size]

        self.assertIsNone(buf.push("fresh"))  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(buf.size, 1)  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(buf.pop(), "fresh")  # [slug:ring_buffer.pop.non_empty]

    def test_pop_after_clear_raises_buffer_empty_error(self) -> None:
        """Verify popping immediately after clear raises BufferEmptyError."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        buf.push("x")
        buf.clear()
        with self.assertRaises(BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer]
            buf.pop()

    def test_snapshot_items_is_non_destructive_and_returns_fresh_list(self) -> None:
        """Verify snapshot_items does not mutate buffer state and returns a fresh copy."""
        buf: ring_buffer_impl.RingBuffer = self.sut
        buf.push("a")
        buf.push("b")
        snap = buf.snapshot_items()
        self.assertEqual(snap, ["a", "b"])  # [slug:ring_buffer.snapshot_items.fifo_order]
        snap.append("mutated")
        snap.clear()

        self.assertEqual(buf.size, 2)  # [slug:ring_buffer.snapshot_items.fifo_order]
        self.assertEqual(buf.snapshot_items(), ["a", "b"])  # [slug:ring_buffer.snapshot_items.fifo_order]


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T19:16:53Z
# LAST_CHANGED: 2026-11-30T19:14:59Z
# CHANGES:
# - [2026-11-30T19:14:59Z] [kind:behavior] [Lines: NEW] Delta: New file (9 symbols): RingBufferImplTest.test_clear_resets_size_and_allows_reuse, RingBufferImplTest.test_initial_state_is_empty_with_default_capacity, RingBufferImplTest.test_pop_after_clear_raises_b
# COVERAGE_AUDIT: 2026-11-30T19:14:59Z
# CROSS_QA_A_AUDIT: 2026-11-30T19:16:52Z
# CROSS_QA_B_AUDIT: 2026-11-30T19:16:53Z
# QA_AUDIT: 2026-11-30T19:14:59Z
# TEST_REQ_AUDIT: 2026-11-30T19:15:26Z
# --- END AUTOFAB METADATA ---

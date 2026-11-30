from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from ring_buffer.lib import ring_buffer_impl
from ring_buffer.lib.ring_buffer import BufferEmptyError, BufferError


class RingBufferTest(LifecycleTestCase):
    """Unit tests for the concrete RingBuffer singleton."""

    target = ring_buffer_impl.RingBuffer

    def test_initial_state_is_empty_with_default_capacity(self) -> None:
        """Verify buffer initializes empty with default capacity of ten."""
        self.assertEqual(self.sut.capacity, 10)
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.snapshot_items(), [])

    def test_push_with_available_capacity_stores_in_fifo_order(self) -> None:
        """Verify push stores items in FIFO order and increments size while below capacity."""
        capacity = self.sut.capacity
        for i in range(capacity):
            evicted = self.sut.push(f"item-{i}")
            self.assertIsNone(evicted)  # [slug:ring_buffer.push.available_capacity]
            self.assertEqual(self.sut.size, i + 1)

        self.assertEqual(
            self.sut.snapshot_items(),
            [f"item-{i}" for i in range(capacity)],
        )

    def test_push_when_full_evicts_oldest_item(self) -> None:
        """Verify push on a full buffer evicts the oldest item and keeps size at capacity."""
        capacity = self.sut.capacity
        for i in range(capacity):
            self.assertIsNone(self.sut.push(i))

        evicted_first = self.sut.push(10)
        self.assertEqual(evicted_first, 0)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(self.sut.size, capacity)
        self.assertEqual(self.sut.snapshot_items(), list(range(1, capacity + 1)))

        evicted_second = self.sut.push(11)
        self.assertEqual(evicted_second, 1)
        self.assertEqual(self.sut.size, capacity)
        self.assertEqual(self.sut.snapshot_items(), list(range(2, capacity + 2)))

    def test_push_eviction_preserves_falsy_items(self) -> None:
        """Verify falsy items like zero and None are stored and returned on eviction."""
        self.assertIsNone(self.sut.push(None))
        self.assertIsNone(self.sut.push(0))
        for i in range(2, self.sut.capacity):
            self.assertIsNone(self.sut.push(i))

        self.assertIsNone(self.sut.push("extra-1"))
        self.assertEqual(self.sut.push("extra-2"), 0)
        self.assertEqual(self.sut.size, self.sut.capacity)

    def test_pop_empty_buffer_raises_buffer_empty_error(self) -> None:
        """Verify popping from an empty buffer raises BufferEmptyError."""
        self.assertTrue(issubclass(BufferEmptyError, BufferError))
        with self.assertRaises(BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer]
            self.sut.pop()

    def test_pop_non_empty_removes_and_returns_oldest_item(self) -> None:
        """Verify pop removes and returns items in FIFO order while decrementing size."""
        self.sut.push("alpha")
        self.sut.push("beta")
        self.sut.push("gamma")

        first = self.sut.pop()
        self.assertEqual(first, "alpha")  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(self.sut.size, 2)

        second = self.sut.pop()
        self.assertEqual(second, "beta")
        self.assertEqual(self.sut.size, 1)

        third = self.sut.pop()
        self.assertEqual(third, "gamma")
        self.assertEqual(self.sut.size, 0)

        with self.assertRaises(BufferEmptyError):
            self.sut.pop()

    def test_circular_wraparound_with_interleaved_push_and_pop(self) -> None:
        """Verify FIFO ordering and overwrite eviction across circular buffer wraparound."""
        capacity = self.sut.capacity
        for i in range(capacity):
            self.assertIsNone(self.sut.push(i))

        # Pop three oldest items (0, 1, 2) leaving 3..9
        self.assertEqual([self.sut.pop() for _ in range(3)], [0, 1, 2])
        self.assertEqual(self.sut.size, capacity - 3)

        # Push three new items (10, 11, 12) wrapping tail around without eviction
        for val in (10, 11, 12):
            self.assertIsNone(self.sut.push(val))
        self.assertEqual(self.sut.size, capacity)
        self.assertEqual(self.sut.snapshot_items(), [3, 4, 5, 6, 7, 8, 9, 10, 11, 12])

        # Push two more items (13, 14), evicting 3 and 4
        self.assertEqual(self.sut.push(13), 3)
        self.assertEqual(self.sut.push(14), 4)
        self.assertEqual(self.sut.size, capacity)
        self.assertEqual(self.sut.snapshot_items(), [5, 6, 7, 8, 9, 10, 11, 12, 13, 14])

        # Pop remaining items in FIFO order
        popped = [self.sut.pop() for _ in range(capacity)]
        self.assertEqual(popped, [5, 6, 7, 8, 9, 10, 11, 12, 13, 14])
        self.assertEqual(self.sut.size, 0)

    def test_clear_resets_size_and_removes_all_items(self) -> None:
        """Verify clear removes all stored items and resets buffer size to zero."""
        for i in range(5):
            self.sut.push(i)
        self.assertEqual(self.sut.size, 5)

        self.sut.clear()
        self.assertEqual(self.sut.size, 0)  # [slug:ring_buffer.clear.reset_size]
        self.assertEqual(self.sut.snapshot_items(), [])
        self.assertEqual(self.sut.capacity, 10)

        with self.assertRaises(BufferEmptyError):
            self.sut.pop()

        # Verify buffer remains usable after clear
        self.assertIsNone(self.sut.push("after-clear"))
        self.assertEqual(self.sut.size, 1)
        self.assertEqual(self.sut.pop(), "after-clear")

        # Clearing an already empty buffer is safe
        self.sut.clear()
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.snapshot_items(), [])

    def test_snapshot_items_returns_fresh_fifo_list_without_mutation(self) -> None:
        """Verify snapshot_items returns a fresh FIFO list without mutating buffer state."""
        self.sut.push("first")
        self.sut.push("second")
        self.sut.push("third")

        snapshot = self.sut.snapshot_items()
        self.assertEqual(snapshot, ["first", "second", "third"])  # [slug:ring_buffer.snapshot_items.fifo_order]
        self.assertEqual(self.sut.size, 3)

        # Mutating returned snapshot must not affect buffer state
        snapshot.append("mutated")
        snapshot.pop(0)
        self.assertEqual(self.sut.snapshot_items(), ["first", "second", "third"])
        self.assertEqual(self.sut.size, 3)
        self.assertEqual(self.sut.pop(), "first")


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:44:48Z
# LAST_CHANGED: 2026-11-19T22:42:52Z
# CHANGES:
# - [2026-11-19T22:42:52Z] [kind:new] [Lines: 4-6, 8-154] [Scope: RingBufferTest] Delta: Implement unit tests for RingBuffer covering push, pop, clear, snapshot_items, wraparound, and empty-buffer errors | Why: Verify all RingBuffer contracts, invariants, preconditions, and postconditions against low-level specifications
# COVERAGE_AUDIT: 2026-11-19T22:44:48Z
# QA_AUDIT: 2026-11-19T22:44:22Z
# TEST_REQ_AUDIT: 2026-11-19T22:43:07Z
# --- END AUTOFAB METADATA ---

"""Unit tests for the concrete bounded circular ring buffer."""

from __future__ import annotations

import unittest
from typing import Any, List

from support.lib.lifecycle import LifecycleTestCase

from ring_buffer.lib_a import ring_buffer
from ring_buffer.lib_a import ring_buffer_impl


DEFAULT_CAPACITY = 10


def push_range(buffer: Any, start: int, count: int) -> List[Any]:
    """Push a contiguous integer range and return every eviction result."""
    return [buffer.push(value) for value in range(start, start + count)]


class RingBufferImplTest(LifecycleTestCase):
    """Unit tests for the singleton bounded ring buffer implementation."""

    target = ring_buffer_impl.RingBuffer

    def test_fresh_buffer_has_default_capacity(self) -> None:
        """Verify a freshly realized buffer starts empty at the default capacity."""
        self.assertEqual(self.sut.capacity, DEFAULT_CAPACITY)  # [slug:edge.ring_buffer_impl.fresh_default_capacity]
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer_impl.fresh_default_capacity]

    def test_push_into_empty_buffer_stores_item(self) -> None:
        """Verify pushing into an empty buffer stores the item and reports no eviction."""
        result = self.sut.push("first")  # [slug:ring_buffer.push.available_capacity] [slug:edge.ring_buffer.push_into_empty]
        self.assertIsNone(result)  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(self.sut.size, 1)  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(self.sut.snapshot_items(), ["first"])  # [slug:ring_buffer.push.available_capacity]

    def test_push_fills_last_free_slot_without_eviction(self) -> None:
        """Verify filling the final free slot grows size to capacity without eviction."""
        results = push_range(self.sut, 0, DEFAULT_CAPACITY)  # [slug:ring_buffer.push.available_capacity] [slug:edge.ring_buffer.push_fills_last_slot]
        self.assertEqual(results[: DEFAULT_CAPACITY - 1], [None] * (DEFAULT_CAPACITY - 1))  # [slug:ring_buffer.push.available_capacity]
        self.assertIsNone(results[-1])  # [slug:edge.ring_buffer.push_fills_last_slot]
        self.assertEqual(self.sut.size, DEFAULT_CAPACITY)  # [slug:ring_buffer.push.available_capacity]
        self.assertEqual(self.sut.snapshot_items(), list(range(DEFAULT_CAPACITY)))  # [slug:edge.ring_buffer.push_fills_last_slot]

    def test_push_at_capacity_evicts_oldest_and_keeps_size(self) -> None:
        """Verify a saturated push evicts the oldest item while preserving capacity."""
        push_range(self.sut, 0, DEFAULT_CAPACITY)
        evicted = self.sut.push(DEFAULT_CAPACITY)  # [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer.push_full_evicts_one] [slug:edge.ring_buffer_impl.full_push_keeps_size]
        self.assertEqual(evicted, 0)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(self.sut.size, DEFAULT_CAPACITY)  # [slug:edge.ring_buffer_impl.full_push_keeps_size]
        self.assertEqual(self.sut.snapshot_items(), list(range(1, DEFAULT_CAPACITY + 1)))  # [slug:edge.ring_buffer_impl.full_push_keeps_size]

    def test_saturated_pushes_evict_in_arrival_order(self) -> None:
        """Verify repeated saturated pushes evict oldest arrivals rather than the newest item."""
        push_range(self.sut, 0, DEFAULT_CAPACITY)
        evictions = push_range(self.sut, DEFAULT_CAPACITY, 3)  # [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer.saturated_eviction_order]
        self.assertEqual(evictions, [0, 1, 2])  # [slug:edge.ring_buffer.saturated_eviction_order]
        self.assertEqual(self.sut.size, DEFAULT_CAPACITY)  # [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(self.sut.snapshot_items(), list(range(3, DEFAULT_CAPACITY + 3)))  # [slug:edge.ring_buffer.saturated_eviction_order]

    def test_push_none_with_free_space_stores_item(self) -> None:
        """Verify a stored None is a real item so its None result is not an eviction signal."""
        result = self.sut.push(None)  # [slug:ring_buffer.push.available_capacity] [slug:edge.ring_buffer.push_none_item_ambiguity]
        self.assertIsNone(result)  # [slug:edge.ring_buffer.push_none_item_ambiguity]
        self.assertEqual(self.sut.size, 1)  # [slug:edge.ring_buffer.push_none_item_ambiguity]
        self.assertEqual(self.sut.snapshot_items(), [None])  # [slug:edge.ring_buffer.push_none_item_ambiguity]

    def test_pop_empty_buffer_raises(self) -> None:
        """Verify popping an empty buffer raises the contracted error and changes no state."""
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer.pop_empty_raises]
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:edge.ring_buffer.pop_empty_raises]
        with self.assertRaises(ring_buffer.BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer.pop_empty_raises]
            self.sut.pop()
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer.pop_empty_raises]
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:edge.ring_buffer.pop_empty_raises]

    def test_pop_empty_error_is_catchable_as_base_error(self) -> None:
        """Verify the empty-buffer error is catchable through the base buffer error type."""
        with self.assertRaises(ring_buffer.BufferError):  # [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer_impl.pop_empty_error_hierarchy]
            self.sut.pop()
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer_impl.pop_empty_error_hierarchy]
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:edge.ring_buffer_impl.pop_empty_error_hierarchy]

    def test_pop_returns_oldest_and_decrements_size(self) -> None:
        """Verify popping removes the oldest stored item first and shrinks the size."""
        self.sut.push("a")
        self.sut.push("b")
        self.assertEqual(self.sut.pop(), "a")  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(self.sut.size, 1)  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(self.sut.snapshot_items(), ["b"])  # [slug:ring_buffer.pop.non_empty]

    def test_pop_to_empty_then_raises(self) -> None:
        """Verify popping the sole item empties the buffer and the next pop raises."""
        self.sut.push("only")
        self.assertEqual(self.sut.pop(), "only")  # [slug:ring_buffer.pop.non_empty] [slug:edge.ring_buffer.pop_to_empty]
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer.pop_to_empty]
        with self.assertRaises(ring_buffer.BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer]
            self.sut.pop()

    def test_duplicate_items_are_popped_in_arrival_order(self) -> None:
        """Verify equal-but-distinct items are removed oldest occurrence first."""
        first = [1]
        second = [1]
        self.sut.push(first)
        self.sut.push(second)
        popped = self.sut.pop()  # [slug:ring_buffer.pop.non_empty] [slug:edge.ring_buffer.duplicate_items_order]
        self.assertIs(popped, first)  # [slug:edge.ring_buffer.duplicate_items_order]
        self.assertIs(self.sut.pop(), second)  # [slug:ring_buffer.pop.non_empty] [slug:edge.ring_buffer.duplicate_items_order]

    def test_clear_empty_buffer_is_noop(self) -> None:
        """Verify clearing an empty buffer leaves it empty and still failing on pop."""
        self.sut.clear()  # [slug:ring_buffer.clear.reset_size] [slug:edge.ring_buffer.clear_empty_noop]
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer.clear_empty_noop]
        with self.assertRaises(ring_buffer.BufferEmptyError):  # [slug:edge.ring_buffer.clear_empty_noop]
            self.sut.pop()

    def test_clear_after_saturation_resets_buffer(self) -> None:
        """Verify clearing a saturated buffer discards every item and restarts cleanly."""
        push_range(self.sut, 0, DEFAULT_CAPACITY)
        self.sut.push(DEFAULT_CAPACITY)
        self.sut.clear()  # [slug:ring_buffer.clear.reset_size] [slug:edge.ring_buffer.clear_after_saturation]
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer.clear_after_saturation]
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:edge.ring_buffer.clear_after_saturation]
        self.assertIsNone(self.sut.push("fresh"))  # [slug:edge.ring_buffer.clear_after_saturation]

    def test_snapshot_empty_returns_fresh_list(self) -> None:
        """Verify snapshots of an empty buffer are fresh independent lists."""
        first = self.sut.snapshot_items()  # [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer.snapshot_empty_fresh_list]
        second = self.sut.snapshot_items()  # [slug:edge.ring_buffer.snapshot_empty_fresh_list]
        self.assertEqual(first, [])  # [slug:edge.ring_buffer.snapshot_empty_fresh_list]
        self.assertIsNot(first, second)  # [slug:edge.ring_buffer.snapshot_empty_fresh_list]
        first.append("mutated")  # [slug:edge.ring_buffer.snapshot_empty_fresh_list]
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:edge.ring_buffer.snapshot_empty_fresh_list]

    def test_snapshot_after_wraparound_returns_active_items(self) -> None:
        """Verify snapshots after wrap-around list only active items in arrival order."""
        push_range(self.sut, 0, DEFAULT_CAPACITY)
        push_range(self.sut, DEFAULT_CAPACITY, 3)
        snapshot = self.sut.snapshot_items()  # [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer.snapshot_after_wraparound]
        self.assertEqual(snapshot, list(range(3, DEFAULT_CAPACITY + 3)))  # [slug:edge.ring_buffer.snapshot_after_wraparound]

    def test_snapshot_is_non_destructive(self) -> None:
        """Verify repeated snapshots are equal and mutating a snapshot does not alter the buffer."""
        self.sut.push("a")
        self.sut.push("b")
        snapshot = self.sut.snapshot_items()  # [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer.snapshot_non_destructive]
        self.assertEqual(snapshot, ["a", "b"])  # [slug:edge.ring_buffer.snapshot_non_destructive]
        self.assertEqual(self.sut.snapshot_items(), snapshot)  # [slug:edge.ring_buffer.snapshot_non_destructive]
        snapshot.append("mutated")  # [slug:edge.ring_buffer.snapshot_non_destructive]
        self.assertEqual(self.sut.snapshot_items(), ["a", "b"])  # [slug:edge.ring_buffer.snapshot_non_destructive]
        self.assertEqual(self.sut.size, 2)  # [slug:edge.ring_buffer.snapshot_non_destructive]

    def test_snapshot_preserves_read_cursor(self) -> None:
        """Verify a snapshot over wrapped memory neither advances nor resets the cursors."""
        push_range(self.sut, 0, DEFAULT_CAPACITY)
        push_range(self.sut, DEFAULT_CAPACITY, 2)
        self.assertEqual(self.sut.snapshot_items(), list(range(2, DEFAULT_CAPACITY + 2)))  # [slug:edge.ring_buffer_impl.snapshot_preserves_cursors] [slug:ring_buffer.snapshot_items.fifo_order]
        self.assertEqual(self.sut.pop(), 2)  # [slug:edge.ring_buffer_impl.snapshot_preserves_cursors]
        self.assertIsNone(self.sut.push(DEFAULT_CAPACITY + 2))  # [slug:edge.ring_buffer_impl.snapshot_preserves_cursors]
        self.assertEqual(self.sut.snapshot_items(), list(range(3, DEFAULT_CAPACITY + 2)) + [DEFAULT_CAPACITY + 2])  # [slug:edge.ring_buffer_impl.snapshot_preserves_cursors]

    def test_singleton_shared_state_across_references(self) -> None:
        """Verify two references to the system-tier singleton observe the same state."""
        other = self.get_singleton(ring_buffer_impl.RingBuffer)  # [slug:edge.ring_buffer_impl.singleton_shared_state]
        self.sut.push("shared")  # [slug:edge.ring_buffer_impl.singleton_shared_state]
        self.assertEqual(other.size, 1)  # [slug:edge.ring_buffer_impl.singleton_shared_state]
        self.assertEqual(other.snapshot_items(), ["shared"])  # [slug:edge.ring_buffer_impl.singleton_shared_state]
        self.assertEqual(other.pop(), "shared")  # [slug:edge.ring_buffer_impl.singleton_shared_state]

    def test_pop_after_wraparound_returns_oldest_surviving_item(self) -> None:
        """Verify popping after wrap-around returns the oldest surviving arrival."""
        push_range(self.sut, 0, DEFAULT_CAPACITY)
        push_range(self.sut, DEFAULT_CAPACITY, 3)
        self.assertEqual(self.sut.pop(), 3)  # [slug:ring_buffer.pop.non_empty] [slug:edge.ring_buffer_impl.pop_after_wraparound]
        self.assertEqual(self.sut.pop(), 4)  # [slug:edge.ring_buffer_impl.pop_after_wraparound]

    def test_clear_then_refill_does_not_evict_until_full(self) -> None:
        """Verify clearing a saturated buffer resets cursors so a refill evicts nothing."""
        push_range(self.sut, 0, DEFAULT_CAPACITY)
        self.sut.push(DEFAULT_CAPACITY)
        self.sut.clear()  # [slug:ring_buffer.clear.reset_size] [slug:edge.ring_buffer_impl.clear_then_refill]
        refill = push_range(self.sut, 0, DEFAULT_CAPACITY)  # [slug:edge.ring_buffer_impl.clear_then_refill]
        self.assertEqual(refill, [None] * DEFAULT_CAPACITY)  # [slug:edge.ring_buffer_impl.clear_then_refill]
        self.assertEqual(self.sut.snapshot_items(), list(range(DEFAULT_CAPACITY)))  # [slug:edge.ring_buffer_impl.clear_then_refill]
        self.assertEqual(self.sut.push(DEFAULT_CAPACITY), 0)  # [slug:edge.ring_buffer_impl.clear_then_refill]

    def test_heterogeneous_items_preserve_order_and_identity(self) -> None:
        """Verify diverse item shapes keep arrival order and object identity."""
        mutable_first: List[Any] = [1]
        mutable_second: List[Any] = [1]
        items: List[Any] = [None, mutable_first, mutable_second, "text"]
        for item in items:
            self.sut.push(item)
        snapshot = self.sut.snapshot_items()  # [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer_impl.heterogeneous_items_order]
        self.assertEqual(snapshot, items)  # [slug:edge.ring_buffer_impl.heterogeneous_items_order]
        self.assertIs(snapshot[1], mutable_first)  # [slug:edge.ring_buffer_impl.heterogeneous_items_order]
        self.assertIs(snapshot[2], mutable_second)  # [slug:edge.ring_buffer_impl.heterogeneous_items_order]
        self.assertEqual([self.sut.pop() for _ in items], items)  # [slug:ring_buffer.pop.non_empty] [slug:edge.ring_buffer_impl.heterogeneous_items_order]

    def test_failed_pop_starts_from_empty_buffer(self) -> None:
        """Verify a failed pop on an emptied buffer leaves size and snapshot unchanged."""
        push_range(self.sut, 0, 2)
        self.sut.clear()
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer_impl.failed_pop_atomic]
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:edge.ring_buffer_impl.failed_pop_atomic]
        with self.assertRaises(ring_buffer.BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer_impl.failed_pop_atomic]
            self.sut.pop()
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer_impl.failed_pop_atomic]
        self.assertEqual(self.sut.snapshot_items(), [])  # [slug:edge.ring_buffer_impl.failed_pop_atomic]


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T19:38:44Z
# LAST_CHANGED: 2026-11-20T19:37:22Z
# CHANGES:
# - [2026-11-20T19:37:22Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T19:37:22Z
# CROSS_QA_AUDIT: 2026-11-20T19:38:44Z
# QA_AUDIT: 2026-11-20T19:37:22Z
# TEST_REQ_AUDIT: 2026-11-20T19:38:14Z
# --- END AUTOFAB METADATA ---

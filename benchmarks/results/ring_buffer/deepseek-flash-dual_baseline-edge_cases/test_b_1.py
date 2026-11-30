"""Unit tests for the concrete bounded circular ring buffer."""

from __future__ import annotations

import unittest
from typing import Any, List

from support.lib.lifecycle import LifecycleTestCase

from ring_buffer.lib_b.ring_buffer import BufferEmptyError, BufferError
from ring_buffer.lib_b.ring_buffer_impl import RingBuffer


class RingBufferImplTest(LifecycleTestCase):
    """Unit tests for the system-tier ring buffer singleton."""

    target = RingBuffer

    def _fill(self, items: List[Any]) -> None:
        """Push every item into the buffer in order."""
        for item in items:
            self.sut.push(item)

    def test_fresh_buffer_is_empty_with_default_capacity(self) -> None:
        """Verify a fresh buffer starts empty with capacity ten and never evicts before full."""
        self.assertEqual(self.sut.capacity, 10)  # [slug:edge.ring_buffer_impl.fresh_default_capacity]
        self.assertEqual(self.sut.size, 0)
        for item in range(self.sut.capacity - 1):
            self.assertIsNone(self.sut.push(item))  # [slug:edge.ring_buffer_impl.fresh_default_capacity]
        self.assertEqual(self.sut.size, 9)

    def test_push_into_empty_buffer(self) -> None:
        """Verify pushing into an empty buffer stores the item and returns None."""
        self.assertIsNone(self.sut.push("alpha"))  # [slug:edge.ring_buffer.push_into_empty] [slug:ring_buffer.push.available_capacity]
        self.assertEqual(self.sut.size, 1)
        self.assertEqual(self.sut.snapshot_items(), ["alpha"])

    def test_push_fills_last_slot_without_eviction(self) -> None:
        """Verify filling the final free slot returns None and reaches capacity without eviction."""
        self._fill(["a", "b", "c", "d", "e", "f", "g", "h", "i"])
        self.assertIsNone(self.sut.push("j"))  # [slug:edge.ring_buffer.push_fills_last_slot] [slug:ring_buffer.push.available_capacity]
        self.assertEqual(self.sut.size, self.sut.capacity)

    def test_push_full_evicts_oldest_item(self) -> None:
        """Verify pushing at saturation evicts exactly the oldest item and returns it."""
        self._fill(["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"])
        self.assertEqual(self.sut.push("k"), "a")  # [slug:edge.ring_buffer.push_full_evicts_one] [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(self.sut.size, self.sut.capacity)

    def test_saturated_pushes_evict_in_fifo_order(self) -> None:
        """Verify repeated saturated pushes evict the oldest item and never the newest."""
        self._fill(["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"])
        evicted = [self.sut.push("k"), self.sut.push("l")]  # [slug:edge.ring_buffer.saturated_eviction_order] [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(evicted, ["a", "b"])
        self.assertEqual(self.sut.size, self.sut.capacity)
        self.assertEqual(
            self.sut.snapshot_items(),
            ["c", "d", "e", "f", "g", "h", "i", "j", "k", "l"],
        )

    def test_full_push_keeps_size_at_capacity(self) -> None:
        """Verify a saturated push keeps the size fixed and makes the new item the newest."""
        self._fill([str(index) for index in range(10)])
        self.sut.push("latest")
        self.assertEqual(self.sut.size, self.sut.capacity)  # [slug:edge.ring_buffer_impl.full_push_keeps_size]
        self.assertEqual(self.sut.snapshot_items()[-1], "latest")

    def test_push_none_item_is_not_an_eviction_signal(self) -> None:
        """Verify a None item is a stored value whose None return does not imply eviction."""
        self.assertIsNone(self.sut.push(None))  # [slug:edge.ring_buffer.push_none_item_ambiguity]
        self.assertEqual(self.sut.size, 1)
        self.assertEqual(self.sut.snapshot_items(), [None])
        self.assertIsNone(self.sut.pop())

    def test_pop_empty_buffer_raises(self) -> None:
        """Verify popping an empty buffer raises BufferEmptyError."""
        with self.assertRaises(BufferEmptyError):  # [slug:edge.ring_buffer.pop_empty_raises] [slug:ring_buffer.pop.empty_buffer]
            self.sut.pop()

    def test_pop_empty_error_is_a_buffer_error(self) -> None:
        """Verify the empty-buffer error is catchable through the base buffer error type."""
        with self.assertRaises(BufferError):  # [slug:edge.ring_buffer_impl.pop_empty_error_hierarchy]
            self.sut.pop()

    def test_failed_pop_leaves_buffer_unchanged(self) -> None:
        """Verify an empty pop failure is an atomic no-op on size and stored items."""
        before = self.sut.snapshot_items()
        with self.assertRaises(BufferEmptyError):  # [slug:edge.ring_buffer_impl.failed_pop_atomic]
            self.sut.pop()
        self.assertEqual(self.sut.size, 0)  # [slug:edge.ring_buffer_impl.failed_pop_atomic]
        self.assertEqual(self.sut.snapshot_items(), before)

    def test_pop_sole_item_empties_buffer(self) -> None:
        """Verify popping the only item empties the buffer and the next pop raises."""
        self.sut.push("solo")
        self.assertEqual(self.sut.pop(), "solo")  # [slug:edge.ring_buffer.pop_to_empty] [slug:ring_buffer.pop.non_empty]
        self.assertEqual(self.sut.size, 0)
        with self.assertRaises(BufferEmptyError):
            self.sut.pop()

    def test_pop_after_wraparound_returns_oldest_survivor(self) -> None:
        """Verify a wrapped buffer pops the oldest surviving item, not the newest arrival."""
        self._fill(["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"])
        self.sut.push("k")
        self.assertEqual(self.sut.pop(), "b")  # [slug:edge.ring_buffer_impl.pop_after_wraparound] [slug:ring_buffer.pop.non_empty]
        self.assertEqual(self.sut.snapshot_items()[0], "c")

    def test_duplicate_items_pop_in_arrival_order(self) -> None:
        """Verify stored duplicates are popped oldest occurrence first."""
        self.sut.push("dup")
        self.sut.push("dup")
        self.sut.push("dup")
        self.assertEqual(self.sut.pop(), "dup")  # [slug:edge.ring_buffer.duplicate_items_order]
        self.assertEqual(self.sut.size, 2)  # [slug:edge.ring_buffer.duplicate_items_order] [slug:ring_buffer.pop.non_empty]

    def test_clear_on_empty_buffer_is_noop(self) -> None:
        """Verify clearing an empty buffer raises nothing and later pops still raise."""
        self.sut.clear()  # [slug:edge.ring_buffer.clear_empty_noop] [slug:ring_buffer.clear.reset_size]
        self.assertEqual(self.sut.size, 0)
        with self.assertRaises(BufferEmptyError):
            self.sut.pop()

    def test_clear_after_saturation_discards_all_items(self) -> None:
        """Verify clearing a saturated buffer empties it so later pushes do not evict early."""
        self._fill([str(index) for index in range(10)])
        self.sut.clear()  # [slug:edge.ring_buffer.clear_after_saturation] [slug:ring_buffer.clear.reset_size]
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.snapshot_items(), [])
        self.assertIsNone(self.sut.push("fresh"))

    def test_clear_then_refill_resets_cursors(self) -> None:
        """Verify a cleared buffer refills to capacity without eviction before a full push."""
        self._fill([str(index) for index in range(10)])
        self.sut.clear()
        for index in range(self.sut.capacity):
            self.assertIsNone(self.sut.push(index))  # [slug:edge.ring_buffer_impl.clear_then_refill]
        self.assertEqual(self.sut.size, self.sut.capacity)
        self.assertEqual(self.sut.push("next"), 0)

    def test_snapshot_on_empty_buffer_is_fresh_list(self) -> None:
        """Verify an empty snapshot is a fresh empty list that does not alias buffer state."""
        first = self.sut.snapshot_items()  # [slug:edge.ring_buffer.snapshot_empty_fresh_list] [slug:ring_buffer.snapshot_items.fifo_order]
        second = self.sut.snapshot_items()
        self.assertEqual(first, [])
        self.assertIsNot(first, second)

    def test_snapshot_after_wraparound_excludes_evicted_items(self) -> None:
        """Verify a wrapped snapshot lists only surviving items in arrival order."""
        self._fill([str(index) for index in range(10)])
        self.sut.push("k")
        self.sut.push("l")
        self.assertEqual(
            self.sut.snapshot_items(),
            ["2", "3", "4", "5", "6", "7", "8", "9", "k", "l"],
        )  # [slug:edge.ring_buffer.snapshot_after_wraparound] [slug:ring_buffer.snapshot_items.fifo_order]

    def test_snapshot_is_non_destructive(self) -> None:
        """Verify snapshots are repeatable and mutating the result never alters the buffer."""
        self._fill(["a", "b", "c"])
        first = self.sut.snapshot_items()  # [slug:edge.ring_buffer.snapshot_non_destructive] [slug:ring_buffer.snapshot_items.fifo_order]
        first.append("mutated")
        second = self.sut.snapshot_items()  # [slug:edge.ring_buffer.snapshot_non_destructive]
        self.assertEqual(second, ["a", "b", "c"])
        self.assertEqual(self.sut.size, 3)

    def test_snapshot_preserves_cursors(self) -> None:
        """Verify taking a snapshot neither advances nor resets the read cursor."""
        self._fill(["a", "b", "c"])
        self.sut.push("d")
        self.assertEqual(self.sut.snapshot_items()[0], "a")  # [slug:edge.ring_buffer_impl.snapshot_preserves_cursors]
        self.assertEqual(self.sut.pop(), "a")

    def test_heterogeneous_items_preserve_arrival_order(self) -> None:
        """Verify None, mutable objects, and equal-but-distinct instances keep their order."""
        mutable: List[int] = [1]
        first_equal: List[int] = [2]
        second_equal: List[int] = [2]
        self.sut.push(None)
        self.sut.push(mutable)
        self.sut.push(first_equal)
        self.sut.push(second_equal)
        snapshot = self.sut.snapshot_items()  # [slug:edge.ring_buffer_impl.heterogeneous_items_order]
        self.assertEqual(len(snapshot), 4)
        self.assertIsNone(snapshot[0])
        self.assertIs(snapshot[1], mutable)
        self.assertIs(snapshot[2], first_equal)
        self.assertIs(snapshot[3], second_equal)

    def test_singleton_shared_state_is_visible_across_references(self) -> None:
        """Verify two resolutions of the system singleton share the same buffer state."""
        other = self.get_singleton(RingBuffer)
        self.sut.push("shared")
        self.assertEqual(other.size, 1)  # [slug:edge.ring_buffer_impl.singleton_shared_state]
        self.assertEqual(other.pop(), "shared")
        self.assertEqual(self.sut.size, 0)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T19:38:44Z
# LAST_CHANGED: 2026-11-20T19:34:13Z
# CHANGES:
# - [2026-11-20T19:34:13Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T19:34:13Z
# CROSS_QA_AUDIT: 2026-11-20T19:38:44Z
# QA_AUDIT: 2026-11-20T19:34:13Z
# TEST_REQ_AUDIT: 2026-11-20T19:38:02Z
# --- END AUTOFAB METADATA ---

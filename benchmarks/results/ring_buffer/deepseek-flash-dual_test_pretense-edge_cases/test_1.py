"""Unit tests for the concrete bounded circular ring buffer."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from ring_buffer.lib_a import ring_buffer_impl
from ring_buffer.lib_a.ring_buffer import BufferEmptyError


class RingBufferTest(LifecycleTestCase):
    """Unit tests for the default-capacity singleton ring buffer."""

    target = ring_buffer_impl.RingBuffer

    def test_fresh_buffer_is_empty(self) -> None:
        """Verify a newly constructed buffer is empty with the default capacity."""
        buffer = self.sut
        self.assertEqual(buffer.capacity, 10)  # [slug:edge.ring_buffer_impl.fresh_empty]
        self.assertEqual(buffer.size, 0)
        self.assertEqual(buffer.snapshot_items(), [])  # [slug:edge.ring_buffer.snapshot_empty] [slug:edge.ring_buffer_impl.snapshot_empty]
        self.assertIsNot(buffer.snapshot_items(), buffer.snapshot_items())
        with self.assertRaises(BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer] [slug:edge.ring_buffer.pop_empty]
            buffer.pop()
        self.assertEqual(buffer.size, 0)  # [slug:edge.ring_buffer.pop_empty_atomic]
        self.assertEqual(buffer.snapshot_items(), [])

    def test_push_fills_without_eviction(self) -> None:  # [slug:edge.ring_buffer_impl.default_fill]
        """Verify pushing into available capacity stores items and returns None."""
        buffer = self.sut
        for index in range(10):
            self.assertIsNone(buffer.push(index))  # [slug:ring_buffer.push.available_capacity]
            self.assertEqual(buffer.size, index + 1)  # [slug:edge.ring_buffer.push_fill_boundary]
        self.assertEqual(buffer.snapshot_items(), list(range(10)))
        self.assertEqual(buffer.capacity, 10)

    def test_push_at_saturation_evicts_oldest(self) -> None:
        """Verify pushing onto a full buffer returns and removes the oldest item."""
        buffer = self.sut
        for index in range(10):
            buffer.push(index)
        self.assertEqual(buffer.push(10), 0)  # [slug:ring_buffer.push.overwrite_eviction] [slug:edge.ring_buffer.push_saturated]
        self.assertEqual(buffer.size, 10)
        self.assertEqual(buffer.snapshot_items(), list(range(1, 11)))

    def test_eviction_wraparound_retains_recent_items(self) -> None:
        """Verify repeated saturated pushes slide the retained window forward."""
        buffer = self.sut
        for index in range(15):
            evicted = buffer.push(index)  # [slug:edge.ring_buffer.eviction_wraparound]
            if index < 10:
                self.assertIsNone(evicted)
            else:
                self.assertEqual(evicted, index - 10)  # [slug:edge.ring_buffer_impl.default_wraparound]
        self.assertEqual(buffer.snapshot_items(), list(range(5, 15)))  # [slug:edge.ring_buffer.snapshot_after_wrap]

    def test_none_item_is_stored_and_popped(self) -> None:
        """Verify a stored None remains visible in the buffer contents."""
        buffer = self.sut
        self.assertIsNone(buffer.push(None))  # [slug:edge.ring_buffer.push_none_ambiguity] [slug:edge.ring_buffer_impl.none_item]
        self.assertEqual(buffer.size, 1)
        self.assertEqual(buffer.snapshot_items(), [None])  # [slug:ring_buffer.snapshot_items.fifo_order]
        self.assertIsNone(buffer.pop())
        self.assertEqual(buffer.size, 0)

    def test_stored_none_eviction_observed_through_state(self) -> None:
        """Verify evicting a stored None is observable through unchanged size and a shifted snapshot."""
        buffer = self.sut
        buffer.push(None)
        for index in range(9):
            buffer.push(index)
        self.assertIsNone(buffer.push(9))  # [slug:edge.ring_buffer_impl.none_eviction]
        self.assertEqual(buffer.size, 10)
        self.assertEqual(buffer.snapshot_items(), list(range(10)))

    def test_interleaved_push_pop_at_capacity(self) -> None:
        """Verify alternating push and pop across wraparound preserves FIFO order."""
        buffer = self.sut
        for index in range(10):
            buffer.push(index)
        self.assertEqual(buffer.push(10), 0)  # [slug:edge.ring_buffer.interleaved_wrap]
        self.assertEqual(buffer.pop(), 1)  # [slug:ring_buffer.pop.non_empty]
        self.assertEqual(buffer.size, 9)
        self.assertEqual(buffer.snapshot_items(), list(range(2, 11)))
        self.assertIsNone(buffer.push(11))
        self.assertEqual(buffer.snapshot_items(), list(range(2, 12)))

    def test_clear_on_empty_buffer_is_idempotent(self) -> None:
        """Verify clearing an already empty buffer succeeds and keeps it empty."""
        buffer = self.sut
        buffer.clear()  # [slug:edge.ring_buffer.clear_empty]
        buffer.clear()  # [slug:ring_buffer.clear.reset_size]
        self.assertEqual(buffer.size, 0)
        self.assertEqual(buffer.snapshot_items(), [])

    def test_clear_saturated_drops_all_items(self) -> None:
        """Verify clearing a saturated buffer removes every item."""
        buffer = self.sut
        for index in range(10):
            buffer.push(index)
        buffer.clear()  # [slug:edge.ring_buffer.clear_saturated] [slug:ring_buffer.clear.reset_size]
        self.assertEqual(buffer.size, 0)
        self.assertEqual(buffer.snapshot_items(), [])
        with self.assertRaises(BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer]
            buffer.pop()

    def test_clear_then_reuse_without_eviction(self) -> None:
        """Verify a cleared buffer accepts a new push without eviction."""
        buffer = self.sut
        for index in range(10):
            buffer.push(index)
        buffer.clear()
        self.assertIsNone(buffer.push("fresh"))  # [slug:edge.ring_buffer_impl.clear_reuse] [slug:ring_buffer.push.available_capacity]
        self.assertEqual(buffer.size, 1)
        self.assertEqual(buffer.snapshot_items(), ["fresh"])

    def test_snapshot_is_non_destructive(self) -> None:
        """Verify repeated snapshots are equal, fresh lists that do not advance FIFO state."""
        buffer = self.sut
        for item in ("a", "b", "c"):
            buffer.push(item)
        first = buffer.snapshot_items()  # [slug:edge.ring_buffer.snapshot_nondestructive]
        second = buffer.snapshot_items()  # [slug:ring_buffer.snapshot_items.fifo_order] [slug:edge.ring_buffer_impl.snapshot_then_pop]
        self.assertEqual(first, ["a", "b", "c"])
        self.assertEqual(second, first)
        self.assertIsNot(first, second)
        self.assertEqual(buffer.size, 3)
        self.assertEqual(buffer.pop(), "a")  # [slug:ring_buffer.pop.non_empty]

    def test_snapshot_aliasing_is_independent(self) -> None:
        """Verify mutating a returned snapshot does not alter buffer contents."""
        buffer = self.sut
        buffer.push("a")
        buffer.push("b")
        snapshot = buffer.snapshot_items()  # [slug:edge.ring_buffer.snapshot_aliasing]
        snapshot.append("c")
        snapshot[0] = "z"
        self.assertEqual(buffer.snapshot_items(), ["a", "b"])
        self.assertEqual(buffer.size, 2)

    def test_singleton_state_persists_across_accesses(self) -> None:
        """Verify mutations through one access are visible through a later access."""
        buffer = self.sut
        buffer.push("one")  # [slug:edge.ring_buffer_impl.singleton_state]
        same_buffer = self.get_singleton(ring_buffer_impl.RingBuffer)
        self.assertIs(same_buffer, buffer)
        self.assertEqual(same_buffer.size, 1)
        self.assertEqual(same_buffer.snapshot_items(), ["one"])

    def test_full_drain_preserves_arrival_order(self) -> None:
        """Verify popping every item drains the buffer in FIFO order."""
        buffer = self.sut
        for index in range(10):
            buffer.push(index)
        drained = [buffer.pop() for _ in range(10)]  # [slug:edge.ring_buffer.full_drain] [slug:edge.ring_buffer_impl.full_drain] [slug:ring_buffer.pop.non_empty]
        self.assertEqual(drained, list(range(10)))
        self.assertEqual(buffer.size, 0)
        with self.assertRaises(BufferEmptyError):  # [slug:ring_buffer.pop.empty_buffer]
            buffer.pop()
        self.assertIsNone(buffer.push("reuse"))
        self.assertEqual(buffer.snapshot_items(), ["reuse"])

    def test_size_and_capacity_invariants_hold(self) -> None:
        """Verify size stays within bounds and capacity never changes across operations."""
        buffer = self.sut
        for index in range(12):
            buffer.push(index)
            self.assertGreaterEqual(buffer.size, 0)  # [slug:edge.ring_buffer.size_invariants]
            self.assertLessEqual(buffer.size, buffer.capacity)
            self.assertEqual(buffer.capacity, 10)
        for _ in range(5):
            buffer.pop()
            self.assertGreaterEqual(buffer.size, 0)  # [slug:edge.ring_buffer.size_invariants]
            self.assertLessEqual(buffer.size, buffer.capacity)
            self.assertEqual(buffer.capacity, 10)
        buffer.clear()
        self.assertGreaterEqual(buffer.size, 0)
        self.assertLessEqual(buffer.size, buffer.capacity)
        self.assertEqual(buffer.capacity, 10)
        self.assertEqual(buffer.size, 0)

    def test_duplicate_value_eviction_removes_earliest_arrival(self) -> None:
        """Verify eviction with repeated equal values removes the earliest arrival."""
        buffer = self.sut
        for _ in range(9):
            buffer.push("a")
        buffer.push("b")
        self.assertEqual(buffer.push("a"), "a")  # [slug:edge.ring_buffer.eviction_duplicates] [slug:ring_buffer.push.overwrite_eviction]
        self.assertEqual(buffer.size, 10)
        self.assertEqual(buffer.snapshot_items(), ["a"] * 8 + ["b", "a"])


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T20:39:45Z
# LAST_CHANGED: 2026-11-20T20:38:54Z
# CHANGES:
# - [2026-11-20T20:38:54Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T20:38:54Z
# CROSS_QA_AUDIT: 2026-11-20T20:39:45Z
# QA_AUDIT: 2026-11-20T20:38:54Z
# TEST_REQ_AUDIT: 2026-11-20T20:38:59Z
# --- END AUTOFAB METADATA ---

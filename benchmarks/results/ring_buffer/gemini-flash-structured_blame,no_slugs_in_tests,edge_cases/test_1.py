"""Unit tests for the concrete RingBuffer singleton implementation."""

from __future__ import annotations

import unittest
from typing import Any
from support.lib.lifecycle import LifecycleTestCase
from ring_buffer.lib.ring_buffer import BufferEmptyError, BufferError
from ring_buffer.lib.ring_buffer_impl import RingBuffer


class RingBufferImplTest(LifecycleTestCase):
    """Unit tests verifying bounded circular FIFO ring buffer behavior."""

    target = RingBuffer

    def test_initial_empty_state_and_default_capacity(self) -> None:
        """Verify fresh singleton starts empty with capacity 10 and raises on pop."""
        self.assertIsNotNone(self.sut)
        self.assertEqual(self.sut.capacity, 10)
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.snapshot_items(), [])
        self.assertTrue(issubclass(BufferEmptyError, BufferError))
        with self.assertRaises(BufferEmptyError):
            self.sut.pop()

    def test_push_within_capacity_and_fifo_pop_until_empty(self) -> None:
        """Verify pushing within capacity increments size, returns None, and pops FIFO."""
        items = ["a", "b", "c"]
        for expected_size, item in enumerate(items, start=1):
            evicted = self.sut.push(item)
            self.assertIsNone(evicted)
            self.assertEqual(self.sut.size, expected_size)

        self.assertEqual(self.sut.snapshot_items(), ["a", "b", "c"])

        self.assertEqual(self.sut.pop(), "a")
        self.assertEqual(self.sut.size, 2)
        self.assertEqual(self.sut.pop(), "b")
        self.assertEqual(self.sut.size, 1)
        self.assertEqual(self.sut.pop(), "c")
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.snapshot_items(), [])

        with self.assertRaises(BufferEmptyError):
            self.sut.pop()

    def test_capacity_saturation_and_single_overwrite_eviction(self) -> None:
        """Verify 10th push fills without eviction and 11th push evicts oldest item."""
        for i in range(1, 10):
            self.assertIsNone(self.sut.push(i))
            self.assertEqual(self.sut.size, i)

        self.assertEqual(self.sut.size, self.sut.capacity - 1)
        self.assertIsNone(self.sut.push(10))
        self.assertEqual(self.sut.size, 10)
        self.assertEqual(self.sut.capacity, 10)

        evicted = self.sut.push(11)
        self.assertEqual(evicted, 1)
        self.assertEqual(self.sut.size, 10)
        self.assertEqual(self.sut.capacity, 10)
        self.assertEqual(self.sut.snapshot_items(), list(range(2, 12)))

    def test_multi_cycle_wraparound_overwrite_order(self) -> None:
        """Verify pushing 25 items evicts items 1..15 in order and retains 16..25."""
        evicted_items: list[Any] = []
        for i in range(1, 26):
            result = self.sut.push(i)
            if i <= 10:
                self.assertIsNone(result)
                self.assertEqual(self.sut.size, i)
            else:
                self.assertEqual(self.sut.size, 10)
                evicted_items.append(result)

        self.assertEqual(evicted_items, list(range(1, 16)))
        self.assertEqual(self.sut.snapshot_items(), list(range(16, 26)))

        popped = [self.sut.pop() for _ in range(10)]
        self.assertEqual(popped, list(range(16, 26)))
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.snapshot_items(), [])

    def test_interleaved_push_and_pop_wraparound_under_capacity(self) -> None:
        """Verify interleaved push and pop across >10 ops preserves FIFO without eviction."""
        for i in range(6):
            self.assertIsNone(self.sut.push(f"item-{i}"))

        self.assertEqual(self.sut.pop(), "item-0")
        self.assertEqual(self.sut.pop(), "item-1")
        self.assertEqual(self.sut.pop(), "item-2")
        self.assertEqual(self.sut.size, 3)

        for i in range(6, 12):
            self.assertIsNone(self.sut.push(f"item-{i}"))

        self.assertEqual(self.sut.size, 9)
        self.assertEqual(
            self.sut.snapshot_items(),
            [f"item-{i}" for i in range(3, 12)],
        )

        self.assertEqual(self.sut.pop(), "item-3")
        self.assertEqual(self.sut.pop(), "item-4")
        self.assertIsNone(self.sut.push("item-12"))
        self.assertIsNone(self.sut.push("item-13"))
        self.assertEqual(self.sut.size, 9)
        self.assertEqual(
            self.sut.snapshot_items(),
            [f"item-{i}" for i in range(5, 14)],
        )

        remaining = [self.sut.pop() for _ in range(9)]
        self.assertEqual(remaining, [f"item-{i}" for i in range(5, 14)])
        self.assertEqual(self.sut.size, 0)

    def test_pop_after_overwrite_frees_slot_for_non_evicting_push(self) -> None:
        """Verify popping a saturated wrapped buffer frees a slot so next push returns None."""
        for i in range(1, 15):
            self.sut.push(i)

        self.assertEqual(self.sut.size, 10)
        oldest_surviving = self.sut.pop()
        self.assertEqual(oldest_surviving, 5)
        self.assertEqual(self.sut.size, 9)

        evicted = self.sut.push(15)
        self.assertIsNone(evicted)
        self.assertEqual(self.sut.size, 10)
        self.assertEqual(self.sut.snapshot_items(), [6, 7, 8, 9, 10, 11, 12, 13, 14, 15])

    def test_clear_on_empty_partial_and_wrapped_buffers(self) -> None:
        """Verify clear resets size to zero across states and preserves capacity 10."""
        self.sut.clear()
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.capacity, 10)
        self.assertEqual(self.sut.snapshot_items(), [])

        for i in range(4):
            self.assertIsNone(self.sut.push(i))
        self.sut.clear()
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.snapshot_items(), [])

        for i in range(16):
            self.sut.push(i)
        self.assertEqual(self.sut.size, 10)
        self.sut.clear()
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.capacity, 10)
        self.assertEqual(self.sut.snapshot_items(), [])

        for i in range(100, 110):
            self.assertIsNone(self.sut.push(i))
        self.assertEqual(self.sut.size, 10)
        self.assertEqual(self.sut.snapshot_items(), list(range(100, 110)))

        self.sut.clear()
        self.assertEqual(self.sut.size, 0)
        with self.assertRaises(BufferEmptyError):
            self.sut.pop()

    def test_singleton_identity_and_state_reset_across_cycles(self) -> None:
        """Verify shared system singleton resets cleanly across repeated usage cycles."""
        singleton = self.get_singleton(RingBuffer)
        self.assertIs(singleton, self.sut)

        for i in range(14):
            singleton.push(f"cycle1-{i}")
        self.assertEqual(self.sut.size, 10)

        self.sut.clear()
        self.assertEqual(singleton.size, 0)
        self.assertEqual(singleton.capacity, 10)
        self.assertEqual(singleton.snapshot_items(), [])

        for i in range(3):
            self.assertIsNone(singleton.push(f"cycle2-{i}"))
        self.assertEqual(self.sut.size, 3)
        self.assertEqual(self.sut.snapshot_items(), ["cycle2-0", "cycle2-1", "cycle2-2"])

        singleton.clear()
        self.assertEqual(self.sut.size, 0)
        self.assertEqual(self.sut.capacity, 10)
        self.assertEqual(self.sut.snapshot_items(), [])

    def test_none_items_stored_popped_and_evicted_accurately(self) -> None:
        """Verify None values are tracked as valid items for size, pop, and eviction."""
        self.assertIsNone(self.sut.push(None))
        self.assertEqual(self.sut.size, 1)
        self.assertIsNone(self.sut.push("middle"))
        self.assertIsNone(self.sut.push(None))
        self.assertEqual(self.sut.size, 3)
        self.assertEqual(self.sut.snapshot_items(), [None, "middle", None])

        self.assertIsNone(self.sut.pop())
        self.assertEqual(self.sut.size, 2)
        self.assertEqual(self.sut.pop(), "middle")
        self.assertEqual(self.sut.size, 1)

        for i in range(1, 10):
            self.assertIsNone(self.sut.push(i))
        self.assertEqual(self.sut.size, 10)

        evicted_none = self.sut.push("overwrite")
        self.assertIsNone(evicted_none)
        self.assertEqual(self.sut.size, 10)
        self.assertEqual(self.sut.snapshot_items(), [1, 2, 3, 4, 5, 6, 7, 8, 9, "overwrite"])

    def test_snapshot_items_returns_isolated_fresh_list(self) -> None:
        """Verify mutating returned snapshot list does not affect buffer state or pop order."""
        self.sut.push("first")
        self.sut.push("second")
        self.sut.push("third")

        first_snapshot = self.sut.snapshot_items()
        second_snapshot = self.sut.snapshot_items()
        self.assertIsNot(first_snapshot, second_snapshot)
        self.assertEqual(first_snapshot, ["first", "second", "third"])

        first_snapshot.append("injected")
        first_snapshot[0] = "tampered"
        second_snapshot.clear()

        self.assertEqual(self.sut.size, 3)
        self.assertEqual(self.sut.snapshot_items(), ["first", "second", "third"])
        self.assertEqual(self.sut.pop(), "first")
        self.assertEqual(self.sut.pop(), "second")
        self.assertEqual(self.sut.pop(), "third")

    def test_duplicate_and_heterogeneous_mutable_items_preserve_identity(self) -> None:
        """Verify duplicate values and heterogeneous objects preserve multiplicity and identity."""
        dict_a: dict[str, int] = {"id": 1}
        list_b: list[int] = [1, 2]
        dict_c: dict[str, int] = {"id": 1}

        inputs: list[Any] = [
            dict_a,
            "dup",
            list_b,
            "dup",
            dict_c,
            42,
            42,
            (1, "x"),
            True,
            {"last": True},
        ]
        for item in inputs:
            self.assertIsNone(self.sut.push(item))

        snap = self.sut.snapshot_items()
        self.assertEqual(len(snap), 10)
        self.assertIs(snap[0], dict_a)
        self.assertEqual(snap[1], "dup")
        self.assertIs(snap[2], list_b)
        self.assertEqual(snap[3], "dup")
        self.assertIs(snap[4], dict_c)

        evicted_a = self.sut.push("new-1")
        self.assertIs(evicted_a, dict_a)
        evicted_dup = self.sut.push("new-2")
        self.assertEqual(evicted_dup, "dup")
        evicted_b = self.sut.push("new-3")
        self.assertIs(evicted_b, list_b)

        self.assertEqual(self.sut.pop(), "dup")
        popped_c = self.sut.pop()
        self.assertIs(popped_c, dict_c)
        self.assertEqual(self.sut.pop(), 42)
        self.assertEqual(self.sut.pop(), 42)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:49:46Z
# LAST_CHANGED: 2026-11-19T22:45:31Z
# CHANGES:
# - [2026-11-19T22:45:31Z] [kind:new] [Lines: 1-2, 6-273] [Scope: RingBufferImplTest] Delta: Author unit tests for RingBuffer singleton covering capacity 10, FIFO wraparound, overwrite eviction, clear reset, None items, duplicate/object identity, and snapshot isolation | Why: Verify all RingBuffer protocol and concrete singleton implementation contracts and edge cases
# COVERAGE_AUDIT: 2026-11-19T22:49:46Z
# QA_AUDIT: 2026-11-19T22:48:58Z
# TEST_REQ_AUDIT: 2026-11-19T22:45:54Z
# --- END AUTOFAB METADATA ---

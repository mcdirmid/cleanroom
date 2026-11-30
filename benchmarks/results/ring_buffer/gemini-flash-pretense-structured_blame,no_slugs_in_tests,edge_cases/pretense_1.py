# === File: ring_buffer_impl_pretense.py ===
"""Pretense implementation state machine and real-SUT tests for RingBuffer."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import (
    LifecycleRegistry,
    LifecycleTestCase,
    enter_phase,
    get_singleton,
    system,
)
from ring_buffer_gemini_flash_4.parts.ring_buffer.lib.ring_buffer import (
    BufferEmptyError,
    RingBuffer as RingBufferProtocol,
)
from ring_buffer_gemini_flash_4.parts.ring_buffer.lib.ring_buffer_impl import (
    RingBuffer,
)
from ring_buffer_gemini_flash_4.parts.ring_buffer.pretense.ring_buffer_pretense import (
    RingBufferStateMachine,
)


class RingBufferImplStateMachine(RingBufferStateMachine):
    """Implementation state machine binding RingBuffer contracts to the real SUT."""

    def inner_capacity(self) -> int:
        target: RingBuffer = sut(RingBuffer)
        ret = target.capacity
        assert ret == 10
        return ret

    def inner_size(self) -> int:
        target: RingBuffer = sut(RingBuffer)
        return target.size

    def inner_push(self, item: Any) -> Optional[Any]:
        target: RingBuffer = sut(RingBuffer)
        return target.push(item)

    def inner_pop(self) -> Any:
        target: RingBuffer = sut(RingBuffer)
        return target.pop()

    def inner_clear(self) -> None:
        target: RingBuffer = sut(RingBuffer)
        return target.clear()

    def inner_snapshot_items(self) -> List[Any]:
        target: RingBuffer = sut(RingBuffer)
        return target.snapshot_items()


class TestRingBufferImplReal(LifecycleTestCase):
    """Verifies concrete RingBuffer behavior against interface and impl contracts."""

    target = RingBuffer

    def setUp(self) -> None:
        super().setUp()
        self.sm = RingBufferImplStateMachine(
            singletons={RingBuffer: self.sut, RingBufferProtocol: self.sut}
        )
        self.checked = self.sm.as_checked(RingBufferProtocol, self.sut)

    def test_initial_state(self) -> None:
        assert self.checked.capacity == 10
        assert self.checked.size == 0
        assert list(self.checked.snapshot_items()) == []

    def test_push_pop_fifo_order(self) -> None:
        assert self.checked.push(None) is None
        assert self.checked.push("dup") is None
        assert self.checked.push("dup") is None
        assert self.checked.push("tail") is None
        assert self.checked.size == 4
        assert list(self.checked.snapshot_items()) == [None, "dup", "dup", "tail"]
        assert self.checked.pop() is None
        assert self.checked.pop() == "dup"
        assert self.checked.pop() == "dup"
        assert self.checked.pop() == "tail"
        assert self.checked.size == 0

    def test_final_slot_and_none_eviction(self) -> None:
        assert self.checked.push(None) is None
        for i in range(1, 9):
            assert self.checked.push(i) is None
        assert self.checked.size == 9
        # Fill final free slot (size == capacity - 1) with None
        assert self.checked.push(None) is None
        assert self.checked.size == 10
        assert list(self.checked.snapshot_items()) == [None, 1, 2, 3, 4, 5, 6, 7, 8, None]

        # Evicting oldest None returns None while storing new item
        assert self.checked.push("x") is None
        assert self.checked.size == 10
        # Evicting 1 while pushing None stores None at most recent position
        assert self.checked.push(None) == 1
        assert self.checked.size == 10
        assert list(self.checked.snapshot_items()) == [2, 3, 4, 5, 6, 7, 8, None, "x", None]

    def test_overwrite_eviction_and_wraparound(self) -> None:
        for i in range(6):
            assert self.checked.push(i) is None
        assert self.checked.pop() == 0
        assert self.checked.pop() == 1
        assert self.checked.pop() == 2
        assert self.checked.size == 3

        # Advance past capacity boundary via interleaved push/pop
        for i in range(6, 13):
            assert self.checked.push(i) is None
        assert self.checked.size == 10
        assert list(self.checked.snapshot_items()) == [3, 4, 5, 6, 7, 8, 9, 10, 11, 12]

        for i in range(13, 18):
            evicted = self.checked.push(i)
            assert evicted == i - 10
            assert self.checked.size == 10

        assert list(self.checked.snapshot_items()) == [8, 9, 10, 11, 12, 13, 14, 15, 16, 17]
        assert self.checked.pop() == 8
        assert self.checked.pop() == 9
        assert self.checked.size == 8

        assert self.checked.push(18) is None
        assert self.checked.push(19) is None
        assert self.checked.push(20) == 10
        assert list(self.checked.snapshot_items()) == [11, 12, 13, 14, 15, 16, 17, 18, 19, 20]

    def test_clear_resets_and_allows_reuse(self) -> None:
        self.checked.clear()
        assert self.checked.size == 0

        for i in range(12):
            self.checked.push(i)
        assert self.checked.size == 10

        self.checked.clear()
        assert self.checked.capacity == 10
        assert self.checked.size == 0
        assert list(self.checked.snapshot_items()) == []

        assert self.checked.push("after_clear") is None
        assert self.checked.size == 1
        assert self.checked.pop() == "after_clear"

    def test_snapshot_items_is_non_destructive_fresh_list(self) -> None:
        self.checked.push("a")
        self.checked.push("b")
        snap = self.checked.snapshot_items()
        assert list(snap) == ["a", "b"]
        snap.append("mutated")
        snap.pop(0)
        assert self.checked.size == 2
        assert list(self.checked.snapshot_items()) == ["a", "b"]
        assert self.checked.pop() == "a"
        assert self.checked.pop() == "b"

    def test_pop_empty_initial_raises(self) -> None:
        self.checked.violating(BufferEmptyError).pop()

    def test_pop_empty_after_drain_raises(self) -> None:
        self.checked.push("x")
        assert self.checked.pop() == "x"
        assert self.checked.size == 0
        self.checked.violating(BufferEmptyError).pop()

    def test_pop_empty_after_clear_raises(self) -> None:
        self.checked.push("x")
        self.checked.clear()
        assert self.checked.size == 0
        self.checked.violating(BufferEmptyError).pop()


def make_sut() -> Dict[type[Any], Any]:
    """Initializes a fresh lifecycle scope and resolves the RingBuffer singleton."""
    registry = LifecycleRegistry()
    registry.register_singleton(
        RingBuffer,
        keys=[RingBuffer, RingBufferProtocol],
        tier=system,
    )
    enter_phase(system, registry=registry).__enter__()
    instance = get_singleton(RingBuffer)
    return {RingBuffer: instance, RingBufferProtocol: instance}


RingBufferImplFuzzTest = compile_hypothesis_test_case(
    RingBufferImplStateMachine,
    sut_factory=make_sut,
    name="RingBufferImplFuzzTest",
)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:51:26Z
# LAST_CHANGED: 2026-11-19T22:49:31Z
# CHANGES:
# - [2026-11-19T22:46:06Z] [kind:new] [Lines: 1-2, 5, 7-14, 16-25, 28-55, 58-59, 61-76, 82, 86-87, 106, 116-117, 119, 121-124, 128-129, 134-160, 163-169, 176-177, 180-197, del@76] [Scope: RingBufferImplStateMachine,TestRingBufferImplReal,make_sut,RingBufferImplFuzzTest] Delta: Implement RingBufferImplStateMachine, TestRingBufferImplReal, make_sut, and RingBufferImplFuzzTest | Why: Bind RingBufferStateMachine to concrete RingBuffer singleton and verify capacity=10, FIFO push/pop, eviction, clear, snapshot_items, and BufferEmptyError
# - [2026-11-19T22:49:31Z] [kind:behavior] [Lines: 77-81, 83-85, 88-105, 107-115, 118, 120, 125-127, 130-133, 161-162, 170-175, del@76] [Scope: TestRingBufferImplReal] Delta: Expand TestRingBufferImplReal for final-slot/None eviction, duplicate FIFO pop, interleaved wraparound, post-clear pop error, and snapshot isolation | Why: Cover all edge cases documented in doc/ring_buffer.md
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T22:51:26Z
# PRETENSE_QA_AUDIT: 2026-11-19T22:50:59Z
# PRE_REQ_AUDIT: 2026-11-19T22:50:02Z
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_pretense.py ===
"""Pretense state machine, fake synthesis, and property fuzzing for RingBuffer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional
import unittest

from pretense import (
    StateMachine,
    require,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from ring_buffer_gemini_flash_4.parts.ring_buffer.lib.ring_buffer import (
    BufferEmptyError,
    RingBuffer,
)


class RingBufferStateMachine(StateMachine[Any]):
    """Stateless Pretense interface state machine for RingBuffer."""

    @transition(name="capacity")
    def capacity(self) -> int:
        ret: int = self.inner_capacity()
        assert ret > 0
        return ret

    def inner_capacity(self) -> int:
        ...

    @transition(name="size")
    def size(self) -> int:
        cap = self.inner_capacity()
        items = self.inner_snapshot_items()
        ret: int = self.inner_size()
        assert 0 <= ret <= cap
        assert ret == len(items)
        return ret

    def inner_size(self) -> int:
        ...

    @transition(RingBuffer.push)
    def push(self, item: Any) -> Optional[Any]:
        before_cap = self.inner_capacity()
        before_size = self.inner_size()
        before_items = self.inner_snapshot_items()
        ret: Optional[Any] = self.inner_push(item)
        after_cap = self.inner_capacity()
        after_size = self.inner_size()
        after_items = self.inner_snapshot_items()
        assert after_cap == before_cap
        if before_size < before_cap:
            assert ret is None
            assert after_size == before_size + 1
            assert after_items == before_items + [item]
        else:
            assert ret == before_items[0]
            assert after_size == before_cap
            assert after_items == before_items[1:] + [item]
        return ret

    def inner_push(self, item: Any) -> Optional[Any]:
        ...

    @transition(RingBuffer.pop)
    def pop(self) -> Any:
        require(self.inner_size() > 0, error=BufferEmptyError)
        before_cap = self.inner_capacity()
        before_size = self.inner_size()
        before_items = self.inner_snapshot_items()
        ret: Any = self.inner_pop()
        after_cap = self.inner_capacity()
        after_size = self.inner_size()
        after_items = self.inner_snapshot_items()
        assert after_cap == before_cap
        assert ret == before_items[0]
        assert after_size == before_size - 1
        assert after_items == before_items[1:]
        return ret

    def inner_pop(self) -> Any:
        ...

    @transition(RingBuffer.clear)
    def clear(self) -> None:
        before_cap = self.inner_capacity()
        ret = self.inner_clear()
        after_cap = self.inner_capacity()
        after_size = self.inner_size()
        after_items = self.inner_snapshot_items()
        assert ret is None
        assert after_cap == before_cap
        assert after_size == 0
        assert after_items == []
        return ret

    def inner_clear(self) -> None:
        ...

    @transition(RingBuffer.snapshot_items)
    def snapshot_items(self) -> List[Any]:
        before_cap = self.inner_capacity()
        before_size = self.inner_size()
        before_items = self.inner_snapshot_items()
        ret: List[Any] = self.inner_snapshot_items()
        after_cap = self.inner_capacity()
        after_size = self.inner_size()
        assert after_cap == before_cap
        assert after_size == before_size
        assert len(ret) == before_size
        assert ret == before_items
        assert ret is not before_items
        return ret

    def inner_snapshot_items(self) -> List[Any]:
        ...


@dataclass
class RingBufferState:
    """In-memory state for the fake RingBuffer."""

    capacity: int = 4
    items: List[Any] = field(default_factory=list)


class RingBufferFakeStateMachine(RingBufferStateMachine):
    """Stateful in-memory fake state machine for RingBuffer."""

    def make_initial_state(self) -> RingBufferState:
        return RingBufferState(capacity=4, items=[])

    @transition.initial_seeding()
    def seed_populated(self, capacity: int) -> None:
        valid(capacity, lambda: [1, 3, 5])
        self.state.capacity = capacity
        self.state.items = ([None] + list(range(capacity)))[: max(0, capacity - 1)]

    @transition.seeding()
    def seed_capacity(self, capacity: int) -> None:
        valid(capacity, lambda: [1, 2, 4, 8])
        self.state.capacity = capacity
        if len(self.state.items) > capacity:
            self.state.items = self.state.items[-capacity:]

    def inner_capacity(self) -> int:
        return self.state.capacity

    def inner_size(self) -> int:
        return len(self.state.items)

    def inner_push(self, item: Any) -> Optional[Any]:
        if len(self.state.items) < self.state.capacity:
            self.state.items.append(item)
            return None
        evicted = self.state.items[0]
        self.state.items = self.state.items[1:] + [item]
        return evicted

    def inner_pop(self) -> Any:
        return self.state.items.pop(0)

    def inner_clear(self) -> None:
        self.state.items.clear()
        return None

    def inner_snapshot_items(self) -> List[Any]:
        return list(self.state.items)


FakeRingBuffer = synthesize_fake(RingBufferFakeStateMachine)


def make_ring_buffer_fake(state: Optional[RingBufferState] = None) -> Any:
    """Synthesizes a fake RingBuffer instance."""
    return FakeRingBuffer(state=state)


class TestRingBufferFake(unittest.TestCase):
    """Covers normal RingBuffer transitions and edge cases on the synthesized fake."""

    def test_push_pop_evict_clear(self) -> None:
        fake = make_ring_buffer_fake(RingBufferState(capacity=2))
        assert fake.capacity == 2
        assert fake.size == 0
        fake.clear()
        assert fake.size == 0
        assert fake.push(None) is None
        assert fake.push("a") is None
        assert fake.size == 2
        assert fake.push("b") is None
        assert fake.push("b") == "a"
        assert fake.pop() == "b"
        assert fake.pop() == "b"
        assert fake.size == 0
        assert fake.push("x") is None
        assert fake.push("y") is None
        fake.clear()
        assert fake.size == 0
        assert fake.capacity == 2
        assert fake.push("z") is None
        assert fake.pop() == "z"

    def test_capacity_one_and_none_eviction(self) -> None:
        fake = make_ring_buffer_fake(RingBufferState(capacity=1))
        assert fake.capacity == 1
        assert fake.push(None) is None
        assert fake.size == 1
        assert fake.push("x") is None
        assert fake.size == 1
        assert fake.push(None) == "x"
        assert fake.size == 1
        assert fake.pop() is None
        assert fake.size == 0


FakeRingBufferFuzzTest = compile_hypothesis_test_case(
    RingBufferFakeStateMachine,
    name="FakeRingBufferFuzzTest",
)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:48:47Z
# LAST_CHANGED: 2026-11-19T22:48:28Z
# CHANGES:
# - [2026-11-19T22:44:06Z] [kind:new] [Lines: 1-2, 6, 17-141, 143-184, 186-190, 194, 196, 198, 213, 219-225, del@11, del@12, del@13, del@15] [Scope: RingBufferStateMachine,RingBufferFakeStateMachine,FakeRingBuffer,FakeRingBufferFuzzTest] Delta: Implement stateless RingBufferStateMachine, RingBufferFakeStateMachine, FakeRingBuffer, TestRingBufferFake, and FakeRingBufferFuzzTest | Why: Specify RingBuffer contracts, BufferEmptyError guard, FIFO eviction/pop/clear/snapshot postconditions, and in-memory fake
# - [2026-11-19T22:48:28Z] [kind:behavior] [Lines: 142, 185, 191-193, 195, 197, 199-212, 214-218] [Scope: RingBufferFakeStateMachine.seed_populated,TestRingBufferFake] Delta: Seed None items in seed_populated and expand TestRingBufferFake for capacity-1/None eviction, duplicates, wrap-around, and empty/full clear | Why: Cover edge cases documented in doc/ring_buffer.md
# PRE_REQ_AUDIT: 2026-11-19T22:48:47Z
# --- END AUTOFAB METADATA ---

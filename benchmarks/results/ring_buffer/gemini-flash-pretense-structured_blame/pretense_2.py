# === File: ring_buffer_impl_pretense.py ===
"""Pretense implementation bindings and real-SUT tests for RingBuffer."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from ring_buffer_gemini_flash_2.parts.ring_buffer.lib.ring_buffer import (
    BufferEmptyError,
    RingBuffer,
)
from ring_buffer_gemini_flash_2.parts.ring_buffer.lib.ring_buffer_impl import (
    RingBuffer as RingBufferImpl,
)
from ring_buffer_gemini_flash_2.parts.ring_buffer.pretense.ring_buffer_pretense import (
    RingBufferStateMachine,
)
from support.lib.lifecycle import (
    LifecycleRegistry,
    LifecycleTestCase,
    enter_phase,
    get_singleton,
    system,
)


class RingBufferImplStateMachine(RingBufferStateMachine):
    """Implementation binding for concrete RingBuffer singleton."""

    def inner_capacity(self) -> int:
        return sut(RingBuffer).capacity

    def inner_size(self) -> int:
        return sut(RingBuffer).size

    def inner_push(self, item: Any) -> Optional[Any]:
        return sut(RingBuffer).push(item)

    def inner_pop(self) -> Any:
        return sut(RingBuffer).pop()

    def inner_clear(self) -> None:
        sut(RingBuffer).clear()

    def inner_snapshot_items(self) -> List[Any]:
        return sut(RingBuffer).snapshot_items()


def make_sut() -> Dict[type[Any], Any]:
    """Constructs a fresh RingBuffer singleton inside an active system scope."""
    registry = LifecycleRegistry()
    registry.register_singleton(
        RingBufferImpl,
        keys=[RingBufferImpl, RingBuffer],
        tier=system,
    )
    scope = enter_phase(system, registry=registry)
    scope.__enter__()
    instance = get_singleton(RingBuffer)
    return {RingBuffer: instance, RingBufferImpl: instance}


RingBufferImplFuzzTest = compile_hypothesis_test_case(
    RingBufferImplStateMachine,
    sut_factory=make_sut,
    name="RingBufferImplFuzzTest",
)


class TestRingBufferImplReal(LifecycleTestCase):
    """Real-SUT verification scenarios for RingBuffer implementation."""

    target = RingBufferImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = RingBufferImplStateMachine(
            singletons={RingBufferImpl: self.sut, RingBuffer: self.sut},
        )
        self.checked = self.sm.as_checked(RingBuffer, self.sut)

    def test_initial_defaults_and_push_overwrite_pop_clear(self) -> None:
        assert self.checked.capacity == 10
        assert self.checked.size == 0
        assert list(self.checked.snapshot_items()) == []

        for idx in range(10):
            evicted = self.checked.push(f"item_{idx}")
            assert evicted is None

        assert self.checked.size == 10
        assert list(self.checked.snapshot_items()) == [f"item_{i}" for i in range(10)]

        evicted_oldest = self.checked.push("item_10")
        assert evicted_oldest == "item_0"
        assert self.checked.size == 10
        assert list(self.checked.snapshot_items()) == [f"item_{i}" for i in range(1, 11)]

        popped = self.checked.pop()
        assert popped == "item_1"
        assert self.checked.size == 9

        self.checked.clear()
        assert self.checked.size == 0
        assert list(self.checked.snapshot_items()) == []

    def test_pop_empty_raises(self) -> None:
        self.checked.violating(BufferEmptyError).pop()

    def test_pop_after_clear_raises(self) -> None:
        self.checked.push("x")
        self.checked.clear()
        self.checked.violating(BufferEmptyError).pop()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T19:11:51Z
# LAST_CHANGED: 2026-11-30T19:10:23Z
# CHANGES:
# - [2026-11-30T19:10:23Z] [kind:new] [Lines: 1-2, 5, 7-11, 13-25, 28-47, 50-61, 64-114] [Scope: RingBufferImplStateMachine,make_sut,RingBufferImplFuzzTest,TestRingBufferImplReal] Delta: Implement RingBufferImplStateMachine, make_sut, RingBufferImplFuzzTest, and TestRingBufferImplReal | Why: Bind RingBuffer implementation singleton to RingBufferStateMachine contracts and test real SUT behavior
# PRETENSE_COVERAGE_AUDIT: 2026-11-30T19:11:51Z
# PRETENSE_QA_AUDIT: 2026-11-30T19:11:28Z
# PRE_REQ_AUDIT: 2026-11-30T19:10:35Z
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_pretense.py ===
"""Pretense behavioral specification and in-memory fake for RingBuffer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional
import unittest

from pretense import (
    StateMachine,
    require,
    synthesize_fake,
    test_only,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from ring_buffer_gemini_flash_2.parts.ring_buffer.lib.ring_buffer import (
    BufferEmptyError,
    RingBuffer,
)


class RingBufferStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for RingBuffer."""

    @transition(name="capacity")
    def capacity(self) -> int:
        ret = self.inner_capacity()
        assert ret > 0
        return ret

    @transition(name="size")
    def size(self) -> int:
        ret = self.inner_size()
        cap = self.inner_capacity()
        assert 0 <= ret <= cap
        return ret

    @transition(RingBuffer.push)
    def push(self, item: Any) -> Optional[Any]:
        before_size = self.inner_size()
        cap = self.inner_capacity()
        before_items = self.inner_snapshot_items()
        ret = self.inner_push(item)
        after_size = self.inner_size()
        after_items = self.inner_snapshot_items()
        if before_size < cap:
            assert ret is None  # [slug:ring_buffer.push.available_capacity]
            assert after_size == before_size + 1  # [slug:ring_buffer.push.available_capacity]
            assert after_items == before_items + [item]  # [slug:ring_buffer.push.available_capacity]
        else:
            assert ret == before_items[0]  # [slug:ring_buffer.push.overwrite_eviction]
            assert after_size == cap  # [slug:ring_buffer.push.overwrite_eviction]
            assert after_items == before_items[1:] + [item]  # [slug:ring_buffer.push.overwrite_eviction]
        return ret

    @transition(RingBuffer.pop)
    def pop(self) -> Any:
        require(self.inner_size() > 0, error=BufferEmptyError)  # [slug:ring_buffer.pop.empty_buffer]
        before_size = self.inner_size()
        before_items = self.inner_snapshot_items()
        ret = self.inner_pop()
        after_size = self.inner_size()
        after_items = self.inner_snapshot_items()
        assert ret == before_items[0]  # [slug:ring_buffer.pop.non_empty]
        assert after_size == before_size - 1  # [slug:ring_buffer.pop.non_empty]
        assert after_items == before_items[1:]  # [slug:ring_buffer.pop.non_empty]
        return ret

    @transition(RingBuffer.clear)
    def clear(self) -> None:
        self.inner_clear()
        after_size = self.inner_size()
        after_items = self.inner_snapshot_items()
        assert after_size == 0  # [slug:ring_buffer.clear.reset_size]
        assert after_items == []  # [slug:ring_buffer.clear.reset_size]

    @transition(RingBuffer.snapshot_items)
    @test_only
    def snapshot_items(self) -> List[Any]:
        before_size = self.inner_size()
        ret = self.inner_snapshot_items()
        ret2 = self.inner_snapshot_items()
        after_size = self.inner_size()
        assert after_size == before_size  # [slug:ring_buffer.snapshot_items.fifo_order]
        assert len(ret) == before_size  # [slug:ring_buffer.snapshot_items.fifo_order]
        assert ret == ret2  # [slug:ring_buffer.snapshot_items.fifo_order]
        assert ret is not ret2  # [slug:ring_buffer.snapshot_items.fifo_order]
        return ret

    def inner_capacity(self) -> int: ...
    def inner_size(self) -> int: ...
    def inner_push(self, item: Any) -> Optional[Any]: ...
    def inner_pop(self) -> Any: ...
    def inner_clear(self) -> None: ...
    def inner_snapshot_items(self) -> List[Any]: ...


@dataclass
class RingBufferState:
    """In-memory model state owned exclusively by RingBufferFakeStateMachine."""

    capacity: int = 4
    items: List[Any] = field(default_factory=list)


class RingBufferFakeStateMachine(RingBufferStateMachine):
    """Stateful in-memory fake for RingBuffer."""

    def __init__(
        self,
        state: Optional[RingBufferState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(
            state=state if state is not None else self.make_initial_state(),
            singletons=singletons,
        )

    def make_initial_state(self) -> RingBufferState:
        return RingBufferState()

    @transition.initial_seeding()
    def seed_initial_buffer(self, capacity: int) -> None:
        valid(capacity, lambda: (2, 3, 4, 5))
        self.state.capacity = capacity
        self.state.items = ["seed_0", "seed_1"]

    @transition.seeding()
    def seed_full_buffer(self) -> None:
        self.state.capacity = 3
        self.state.items = ["a", "b", "c"]

    @transition.seeding()
    def seed_unit_capacity(self) -> None:
        self.state.capacity = 1
        self.state.items = []

    def inner_capacity(self) -> int:
        return self.state.capacity

    def inner_size(self) -> int:
        return len(self.state.items)

    def inner_push(self, item: Any) -> Optional[Any]:
        evicted: Optional[Any] = None
        if len(self.state.items) >= self.state.capacity:
            evicted = self.state.items.pop(0)
        self.state.items.append(item)
        return evicted

    def inner_pop(self) -> Any:
        return self.state.items.pop(0)

    def inner_clear(self) -> None:
        self.state.items.clear()

    def inner_snapshot_items(self) -> List[Any]:
        return list(self.state.items)


FakeRingBuffer = synthesize_fake(RingBufferFakeStateMachine)


def make_ring_buffer_fake(state: Optional[RingBufferState] = None) -> Any:
    """Constructs an in-memory fake RingBuffer."""
    return FakeRingBuffer(state=state)


FakeRingBufferFuzzTest = compile_hypothesis_test_case(
    RingBufferFakeStateMachine,
    name="FakeRingBufferFuzzTest",
)


class TestRingBufferFake(unittest.TestCase):
    """Fixed fake tests covering deterministic transitions."""

    def setUp(self) -> None:
        self.fake = make_ring_buffer_fake()

    def test_push_pop_clear_cycle(self) -> None:
        self.assertEqual(self.fake.capacity, 4)
        self.assertEqual(self.fake.size, 0)
        self.assertIsNone(self.fake.push("x"))
        self.assertEqual(self.fake.size, 1)
        self.assertEqual(self.fake.pop(), "x")
        self.fake.push("y")
        self.fake.clear()
        self.assertEqual(self.fake.size, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T19:09:01Z
# LAST_CHANGED: 2026-11-30T19:08:42Z
# CHANGES:
# - [2026-11-30T19:08:42Z] [kind:new] [Lines: 1-2, 6, 18-21, 24-97, 100-102, 104-105, 108-191, del@11, del@12, del@16] [Scope: RingBufferStateMachine,RingBufferState,RingBufferFakeStateMachine,FakeRingBuffer,FakeRingBufferFuzzTest] Delta: Implement RingBufferStateMachine, RingBufferFakeStateMachine, FakeRingBuffer, and FakeRingBufferFuzzTest | Why: Specify RingBuffer contracts with snapshot_items observability and stateful in-memory fake
# PRE_REQ_AUDIT: 2026-11-30T19:09:01Z
# --- END AUTOFAB METADATA ---

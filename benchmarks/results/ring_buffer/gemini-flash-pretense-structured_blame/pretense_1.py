# === File: ring_buffer_impl_pretense.py ===
from __future__ import annotations

from typing import Any, List, Optional

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from ring_buffer_gemini_flash_3.parts.ring_buffer.lib.ring_buffer import (
    BufferEmptyError,
    RingBuffer as RingBufferProto,
)
from ring_buffer_gemini_flash_3.parts.ring_buffer.lib.ring_buffer_impl import (
    RingBuffer as RingBufferImpl,
)
from ring_buffer_gemini_flash_3.parts.ring_buffer.pretense.ring_buffer_pretense import (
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
    """Implementation binding for RingBuffer."""

    def inner_capacity(self) -> int:
        cap = sut(RingBufferImpl).capacity
        assert cap == 10
        return cap

    def inner_size(self) -> int:
        return sut(RingBufferImpl).size

    def inner_push(self, item: Any) -> Optional[Any]:
        return sut(RingBufferImpl).push(item)

    def inner_pop(self) -> Any:
        return sut(RingBufferImpl).pop()

    def inner_clear(self) -> None:
        sut(RingBufferImpl).clear()

    def inner_snapshot_items(self) -> List[Any]:
        return sut(RingBufferImpl).snapshot_items()


def make_sut() -> dict[type[Any], Any]:
    registry = LifecycleRegistry()
    registry.register_singleton(
        RingBufferImpl,
        keys=[RingBufferImpl, RingBufferProto],
        tier=system,
    )
    enter_phase(system, registry=registry).__enter__()
    instance = get_singleton(RingBufferImpl)
    return {RingBufferImpl: instance, RingBufferProto: instance}


RingBufferImplFuzzTest = compile_hypothesis_test_case(
    RingBufferImplStateMachine,
    sut_factory=make_sut,
    name="RingBufferImplFuzzTest",
)


class TestRingBufferImplReal(LifecycleTestCase):
    """Real-SUT verification tests for RingBuffer implementation."""

    target = RingBufferImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = RingBufferImplStateMachine(
            singletons={RingBufferImpl: self.sut, RingBufferProto: self.sut}
        )
        self.checked = self.sm.as_checked(RingBufferProto, self.sut)

    def test_initial_state(self) -> None:
        self.assertEqual(self.checked.capacity, 10)
        self.assertEqual(self.checked.size, 0)
        self.assertEqual(list(self.checked.snapshot_items()), [])

    def test_pop_empty_raises(self) -> None:
        self.checked.violating(BufferEmptyError).pop()

    def test_push_pop_and_overwrite_wraparound(self) -> None:
        for i in range(10):
            self.assertIsNone(self.checked.push(i))
        self.assertEqual(self.checked.size, 10)
        self.assertEqual(self.checked.snapshot_items(), list(range(10)))

        self.assertEqual(self.checked.push(10), 0)
        self.assertEqual(self.checked.push(11), 1)
        self.assertEqual(self.checked.size, 10)
        self.assertEqual(self.checked.snapshot_items(), list(range(2, 12)))

        self.assertEqual(self.checked.pop(), 2)
        self.assertEqual(self.checked.pop(), 3)
        self.assertEqual(self.checked.pop(), 4)
        self.assertEqual(self.checked.size, 7)
        self.assertEqual(self.checked.snapshot_items(), list(range(5, 12)))

        self.assertIsNone(self.checked.push(12))
        self.assertIsNone(self.checked.push(13))
        self.assertIsNone(self.checked.push(14))
        self.assertEqual(self.checked.size, 10)
        self.assertEqual(self.checked.snapshot_items(), list(range(5, 15)))

        self.assertEqual(self.checked.push(15), 5)
        self.assertEqual(self.checked.size, 10)
        self.assertEqual(self.checked.snapshot_items(), list(range(6, 16)))

    def test_clear_and_reuse(self) -> None:
        self.checked.push("a")
        self.checked.push("b")
        self.checked.push("c")
        self.checked.clear()
        self.assertEqual(self.checked.size, 0)
        self.assertEqual(list(self.checked.snapshot_items()), [])

        self.checked.push("d")
        self.assertEqual(self.checked.size, 1)
        self.assertEqual(list(self.checked.snapshot_items()), ["d"])
        self.assertEqual(self.checked.pop(), "d")
        self.checked.violating(BufferEmptyError).pop()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:46:12Z
# LAST_CHANGED: 2026-11-19T22:44:40Z
# CHANGES:
# - [2026-11-19T22:44:40Z] [kind:new] [Lines: 3, 5-9, 11-23, 26-47, 50-59, 62-128] [Scope: RingBufferImplStateMachine,make_sut,RingBufferImplFuzzTest,TestRingBufferImplReal] Delta: Implement RingBufferImplStateMachine, make_sut, RingBufferImplFuzzTest, and TestRingBufferImplReal | Why: Bind RingBuffer implementation SUT to RingBufferStateMachine contract and verify grounding capacity 10 and FIFO/eviction/empty behavior
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T22:46:12Z
# PRETENSE_QA_AUDIT: 2026-11-19T22:45:47Z
# PRE_REQ_AUDIT: 2026-11-19T22:44:58Z
# --- END AUTOFAB METADATA ---


# === File: ring_buffer_pretense.py ===
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from pretense import (
    StateMachine,
    require,
    synthesize_fake,
    test_only,
    transition,
)
from pretense.compiler import compile_hypothesis_test_case
from ring_buffer_gemini_flash_3.parts.ring_buffer.lib.ring_buffer import (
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
        cap = self.inner_capacity()
        ret = self.inner_size()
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
            assert after_size == before_size + 1  # [slug:ring_buffer.push.available_capacity]
            assert ret is None  # [slug:ring_buffer.push.available_capacity]
            assert after_items == [*before_items, item]  # [slug:ring_buffer.push.available_capacity]
        else:
            assert after_size == cap  # [slug:ring_buffer.push.overwrite_eviction]
            assert ret == before_items[0]  # [slug:ring_buffer.push.overwrite_eviction]
            assert after_items == [*before_items[1:], item]  # [slug:ring_buffer.push.overwrite_eviction]
        return ret

    @transition(RingBuffer.pop)
    def pop(self) -> Any:
        require(self.inner_size() > 0, error=BufferEmptyError)  # [slug:ring_buffer.pop.empty_buffer]
        before_size = self.inner_size()
        before_items = self.inner_snapshot_items()
        ret = self.inner_pop()
        after_size = self.inner_size()
        after_items = self.inner_snapshot_items()
        assert after_size == before_size - 1  # [slug:ring_buffer.pop.non_empty]
        assert ret == before_items[0]  # [slug:ring_buffer.pop.non_empty]
        assert after_items == before_items[1:]  # [slug:ring_buffer.pop.non_empty]
        return ret

    @transition(RingBuffer.clear)
    def clear(self) -> None:
        self.inner_clear()
        after_size = self.inner_size()
        after_items = self.inner_snapshot_items()
        assert after_size == 0  # [slug:ring_buffer.clear.reset_size]
        assert after_items == []  # [slug:ring_buffer.clear.reset_size]

    @test_only
    @transition(RingBuffer.snapshot_items)
    def snapshot_items(self) -> List[Any]:
        before_size = self.inner_size()
        ret = self.inner_snapshot_items()
        ret_again = self.inner_snapshot_items()
        after_size = self.inner_size()
        assert len(ret) == before_size  # [slug:ring_buffer.snapshot_items.fifo_order]
        assert ret == ret_again  # [slug:ring_buffer.snapshot_items.fifo_order]
        assert ret is not ret_again  # [slug:ring_buffer.snapshot_items.fifo_order]
        assert after_size == before_size  # [slug:ring_buffer.snapshot_items.fifo_order]
        return ret

    def inner_capacity(self) -> int: ...
    def inner_size(self) -> int: ...
    def inner_push(self, item: Any) -> Optional[Any]: ...
    def inner_pop(self) -> Any: ...
    def inner_clear(self) -> None: ...
    def inner_snapshot_items(self) -> List[Any]: ...


@dataclass
class RingBufferState:
    """Model state owned exclusively by RingBufferFakeStateMachine."""
    capacity: int = 4
    items: List[Any] = field(default_factory=list)


class RingBufferFakeStateMachine(RingBufferStateMachine):
    """Stateful in-memory fake for RingBuffer."""

    def __init__(
        self,
        state: Optional[RingBufferState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(state=state or self.make_initial_state(), singletons=singletons)

    def make_initial_state(self) -> RingBufferState:
        return RingBufferState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.capacity = 3
        self.state.items = ["seed_a", "seed_b"]

    @transition.seeding()
    def seed_full_small(self) -> None:
        self.state.capacity = 2
        self.state.items = [1, 2]

    @transition.seeding()
    def seed_empty(self) -> None:
        self.state.capacity = 4
        self.state.items = []

    def inner_capacity(self) -> int:
        return self.state.capacity

    def inner_size(self) -> int:
        return len(self.state.items)

    def inner_push(self, item: Any) -> Optional[Any]:
        evicted: Optional[Any] = None
        if len(self.state.items) == self.state.capacity:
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
    return FakeRingBuffer(state=state)


FakeRingBufferFuzzTest = compile_hypothesis_test_case(
    RingBufferFakeStateMachine,
    name="FakeRingBufferFuzzTest",
)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T22:43:04Z
# LAST_CHANGED: 2026-11-19T22:42:42Z
# CHANGES:
# - [2026-11-19T22:42:42Z] [kind:new] [Lines: 4, 14-17, 20-93, 96-100, 103-164, del@8, del@9, del@12] [Scope: RingBufferStateMachine,RingBufferFakeStateMachine,FakeRingBuffer,make_ring_buffer_fake,FakeRingBufferFuzzTest] Delta: Implement RingBufferStateMachine, RingBufferState, RingBufferFakeStateMachine, FakeRingBuffer, make_ring_buffer_fake, and FakeRingBufferFuzzTest | Why: Satisfy all RingBuffer interface contracts and slugged invariants from low/ring_buffer.pyi
# PRE_REQ_AUDIT: 2026-11-19T22:43:04Z
# --- END AUTOFAB METADATA ---

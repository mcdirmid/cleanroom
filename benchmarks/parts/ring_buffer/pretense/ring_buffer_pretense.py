"""Pretense interface state machine, fake, and fuzzing for ring_buffer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional
import unittest

from pretense import (
    StateMachine,
    require,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.ring_buffer.lib.ring_buffer import BufferEmptyError, RingBuffer


class RingBufferStateMachine(StateMachine[Any]):
    """Stateless interface state machine for RingBuffer."""

    def inner_capacity(self) -> int:
        ...

    def inner_size(self) -> int:
        ...

    def inner_snapshot_items(self) -> List[Any]:
        ...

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
        valid(item, lambda: (1, "a", "b", 42))
        cap = self.inner_capacity()
        before = self.inner_snapshot_items()
        ret = self.inner_push(item)
        after = self.inner_snapshot_items()
        if len(before) < cap:
            assert ret is None  # [slug:ring_buffer.push.available_capacity]
            assert after == before + [item]
        else:
            assert ret == before[0]  # [slug:ring_buffer.push.overwrite_eviction]
            assert after == before[1:] + [item]
        return ret

    def inner_push(self, item: Any) -> Optional[Any]:
        ...

    @transition(RingBuffer.pop)
    def pop(self) -> Any:
        require(self.inner_size() > 0, error=BufferEmptyError)  # [slug:ring_buffer.pop.empty_buffer]
        before = self.inner_snapshot_items()
        ret = self.inner_pop()
        after = self.inner_snapshot_items()
        assert ret == before[0] and after == before[1:]  # [slug:ring_buffer.pop.non_empty]
        return ret

    def inner_pop(self) -> Any:
        ...

    @transition(RingBuffer.clear)
    def clear(self) -> None:
        self.inner_clear()
        sz = self.inner_size()
        items = self.inner_snapshot_items()
        assert sz == 0 and items == []  # [slug:ring_buffer.clear.reset_size]

    def inner_clear(self) -> None:
        ...

    @transition(name="snapshot_items")
    def snapshot_items(self) -> List[Any]:
        sz = self.inner_size()
        ret = self.inner_snapshot_items()
        assert len(ret) == sz  # [slug:ring_buffer.snapshot_items.fifo_order]
        return ret


@dataclass
class RingBufferState:
    capacity: int = 4
    items: List[Any] = field(default_factory=list)


class RingBufferFakeStateMachine(RingBufferStateMachine):
    """Stateful in-memory fake for RingBuffer."""

    def make_initial_state(self) -> RingBufferState:
        return RingBufferState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.capacity = 3
        self.state.items = ["seed_0", "seed_1"]

    @transition.seeding()
    def seed_full(self) -> None:
        self.state.capacity = 2
        self.state.items = [10, 20]

    def inner_capacity(self) -> int:
        return self.state.capacity

    def inner_size(self) -> int:
        return len(self.state.items)

    def inner_push(self, item: Any) -> Optional[Any]:
        if len(self.state.items) < self.state.capacity:
            self.state.items.append(item)
            return None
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

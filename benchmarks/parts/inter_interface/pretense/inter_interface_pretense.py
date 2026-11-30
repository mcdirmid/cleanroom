"""Pretense interface state machine, fake, and fuzzing for inter_interface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from pretense import (
    StateMachine,
    invalid,
    require,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.inter_interface.lib.inter_interface import (
    AllocationLimitError,
    Allocator,
    AllocatorError,
)


class AllocatorStateMachine(StateMachine[Any]):
    """Stateless interface state machine for Allocator."""

    def inner_allocated(self) -> int:
        ...

    @transition(name="allocated")
    def allocated(self) -> int:
        ret = self.inner_allocated()
        assert ret >= 0
        return ret

    @transition(Allocator.allocate)
    def allocate(self, amount: int) -> None:
        valid(amount, lambda: (1, 10, 25))
        invalid(amount, lambda: (0, -5))
        require_arg(amount > 0, error=AllocatorError)
        before = self.inner_allocated()
        self.inner_allocate(amount)
        after = self.inner_allocated()
        assert after == before + amount

    def inner_allocate(self, amount: int) -> None:
        ...

    @transition(Allocator.release)
    def release(self, amount: int) -> None:
        invalid(amount, lambda: (0, -1, self.inner_allocated() + 50))
        require(self.inner_allocated() > 0, error=AllocationLimitError)
        valid(amount, lambda: (1, self.inner_allocated()))
        require_arg(amount > 0, error=AllocatorError)
        require_arg(amount <= self.inner_allocated(), error=AllocationLimitError)
        before = self.inner_allocated()
        self.inner_release(amount)
        after = self.inner_allocated()
        assert after == before - amount

    def inner_release(self, amount: int) -> None:
        ...


@dataclass
class AllocatorState:
    allocated: int = 0


class AllocatorFakeStateMachine(AllocatorStateMachine):
    """Stateful in-memory fake for Allocator."""

    def make_initial_state(self) -> AllocatorState:
        return AllocatorState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.allocated = 20

    def inner_allocated(self) -> int:
        return self.state.allocated

    def inner_allocate(self, amount: int) -> None:
        self.state.allocated += amount

    def inner_release(self, amount: int) -> None:
        self.state.allocated -= amount


FakeAllocator = synthesize_fake(AllocatorFakeStateMachine)


def make_allocator_fake(state: Optional[AllocatorState] = None) -> Any:
    return FakeAllocator(state=state)


FakeAllocatorFuzzTest = compile_hypothesis_test_case(
    AllocatorFakeStateMachine,
    name="FakeAllocatorFuzzTest",
)

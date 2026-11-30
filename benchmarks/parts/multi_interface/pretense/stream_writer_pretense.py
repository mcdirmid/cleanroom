"""Pretense interface state machine, fake, and fuzzing for stream_writer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.multi_interface.lib.stream_writer import (
    PayloadEmptyError,
    StreamWriter,
)


class StreamWriterStateMachine(StateMachine[Any]):
    """Stateless interface state machine for StreamWriter."""

    def inner_written_count(self) -> int:
        ...

    @transition(name="written_count")
    def written_count(self) -> int:
        ret = self.inner_written_count()
        assert ret >= 0
        return ret

    @transition(StreamWriter.write)
    def write(self, payload: str) -> None:
        valid(payload, lambda: ("hello", "world"))
        invalid(payload, lambda: ("",))
        require_arg(len(payload) > 0, error=PayloadEmptyError)
        before = self.inner_written_count()
        self.inner_write(payload)
        after = self.inner_written_count()
        assert after == before + 1

    def inner_write(self, payload: str) -> None:
        ...

    @transition(StreamWriter.clear)
    def clear(self) -> None:
        self.inner_clear()
        after = self.inner_written_count()
        assert after == 0

    def inner_clear(self) -> None:
        ...


@dataclass
class StreamWriterState:
    items: List[str] = field(default_factory=list)


class StreamWriterFakeStateMachine(StreamWriterStateMachine):
    """Stateful in-memory fake for StreamWriter."""

    def make_initial_state(self) -> StreamWriterState:
        return StreamWriterState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.items = ["seed"]

    def inner_written_count(self) -> int:
        return len(self.state.items)

    def inner_write(self, payload: str) -> None:
        self.state.items.append(payload)

    def inner_clear(self) -> None:
        self.state.items.clear()


FakeStreamWriter = synthesize_fake(StreamWriterFakeStateMachine)


def make_stream_writer_fake(state: Optional[StreamWriterState] = None) -> Any:
    return FakeStreamWriter(state=state)


FakeStreamWriterFuzzTest = compile_hypothesis_test_case(
    StreamWriterFakeStateMachine,
    name="FakeStreamWriterFuzzTest",
)

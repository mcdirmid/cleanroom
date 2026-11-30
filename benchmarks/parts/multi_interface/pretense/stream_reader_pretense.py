"""Pretense interface state machine, fake, and fuzzing for stream_reader."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from pretense import StateMachine, synthesize_fake, transition
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.multi_interface.lib.stream_reader import StreamReader


class StreamReaderStateMachine(StateMachine[Any]):
    """Stateless interface state machine for StreamReader."""

    def inner_unread_count(self) -> int:
        ...

    @transition(name="unread_count")
    def unread_count(self) -> int:
        ret = self.inner_unread_count()
        assert ret >= 0
        return ret

    @transition(name="has_data")
    def has_data(self) -> bool:
        cnt = self.inner_unread_count()
        ret = self.inner_has_data()
        assert ret == (cnt > 0)
        return ret

    def inner_has_data(self) -> bool:
        ...

    @transition(StreamReader.read)
    def read(self) -> Optional[str]:
        before = self.inner_unread_count()
        ret = self.inner_read()
        after = self.inner_unread_count()
        if before > 0:
            assert after == before - 1
        else:
            assert ret is None and after == 0
        return ret

    def inner_read(self) -> Optional[str]:
        ...


@dataclass
class StreamReaderState:
    items: List[str] = field(default_factory=list)


class StreamReaderFakeStateMachine(StreamReaderStateMachine):
    """Stateful in-memory fake for StreamReader."""

    def make_initial_state(self) -> StreamReaderState:
        return StreamReaderState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.items = ["msg1", "msg2"]

    def inner_unread_count(self) -> int:
        return len(self.state.items)

    def inner_has_data(self) -> bool:
        return len(self.state.items) > 0

    def inner_read(self) -> Optional[str]:
        return self.state.items.pop(0) if self.state.items else None


FakeStreamReader = synthesize_fake(StreamReaderFakeStateMachine)


def make_stream_reader_fake(state: Optional[StreamReaderState] = None) -> Any:
    return FakeStreamReader(state=state)


FakeStreamReaderFuzzTest = compile_hypothesis_test_case(
    StreamReaderFakeStateMachine,
    name="FakeStreamReaderFuzzTest",
)

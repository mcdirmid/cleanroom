"""Pretense interface state machine, fake, and fuzzing for audit_journal."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple
import unittest

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    require_env,
    synthesize_fake,
    transition,
    valid,
    whenRaised,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.saga_coord.lib.audit_journal import (
    AuditJournal,
    EventId,
    JournalEvent,
    JournalEventKind,
    JournalIOException,
    TerminalSagaError,
)


class AuditJournalStateMachine(StateMachine[Any]):
    """Stateless interface state machine for AuditJournal."""

    def inner_event_count(self, saga_id: str) -> int:
        ...

    def inner_is_terminal(self, saga_id: str) -> bool:
        ...

    def inner_event_exists(self, saga_id: str, event_id: EventId) -> bool:
        ...

    def inner_is_writable(self) -> bool:
        ...

    def inner_append_event(
        self,
        saga_id: str,
        event_id: EventId,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> JournalEvent:
        ...

    def inner_read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
        ...

    def inner_mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent:
        ...

    @transition(AuditJournal.append_event)
    def append_event(
        self,
        saga_id: str,
        event_id: EventId,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> JournalEvent:
        valid(saga_id, lambda: ("s1", "s2"))
        valid(
            event_id,
            lambda: tuple(
                eid
                for eid in (EventId("e1"), EventId("e2"), EventId("e3"), EventId("e4"))
                if (not self.inner_is_terminal(saga_id)) or self.inner_event_exists(saga_id, eid)
            ),
        )
        invalid(event_id, lambda: (EventId("e_new_terminal"),))
        valid(kind, lambda: (JournalEventKind.SAGA_STARTED, JournalEventKind.STEP_COMPLETED))
        valid(step_id, lambda: ("step1", "step2"))
        valid(detail, lambda: ("ok",))
        require_arg(
            (not self.inner_is_terminal(saga_id)) or self.inner_event_exists(saga_id, event_id),
            error=TerminalSagaError,
        )  # [slug:audit_journal.append_event.terminal]
        before_count = self.inner_event_count(saga_id)
        existed = self.inner_event_exists(saga_id, event_id)
        require_env(self.inner_is_writable(), JournalIOException)  # [slug:audit_journal.append_event.io_error]
        ret = self.inner_append_event(saga_id, event_id, kind, step_id, detail)
        after_count = self.inner_event_count(saga_id)
        if existed:
            assert after_count == before_count  # [slug:audit_journal.append_event.idempotent]
            assert ret.event_id == event_id
        else:
            assert after_count == before_count + 1  # [slug:audit_journal.append_event.appended]
            assert ret.seq == before_count + 1
        with whenRaised(JournalIOException):
            assert self.inner_event_count(saga_id) == before_count
        return ret

    @transition(AuditJournal.read_saga_events)
    def read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
        valid(saga_id, lambda: ("s1", "s2", "s3"))
        require_env(self.inner_is_writable(), JournalIOException)  # [slug:audit_journal.read_saga_events.io_error]
        ret = self.inner_read_saga_events(saga_id)
        expected_len = self.inner_event_count(saga_id)
        assert len(ret) == expected_len  # [slug:audit_journal.read_saga_events.ordered]
        assert all(ret[i].seq < ret[i + 1].seq for i in range(len(ret) - 1))
        return ret

    @transition(AuditJournal.mark_terminal)
    def mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent:
        valid(saga_id, lambda: ("s1", "s2"))
        valid(
            event_id,
            lambda: tuple(
                eid
                for eid in (EventId("t1"), EventId("t2"))
                if (not self.inner_is_terminal(saga_id)) or self.inner_event_exists(saga_id, eid)
            ),
        )
        invalid(event_id, lambda: (EventId("t_conflict"),))
        valid(detail, lambda: ("completed",))
        require_arg(
            (not self.inner_is_terminal(saga_id)) or self.inner_event_exists(saga_id, event_id),
            error=TerminalSagaError,
        )  # [slug:audit_journal.mark_terminal.already_terminal]
        before_count = self.inner_event_count(saga_id)
        before_term = self.inner_is_terminal(saga_id)
        existed = self.inner_event_exists(saga_id, event_id)
        require_env(self.inner_is_writable(), JournalIOException)  # [slug:audit_journal.mark_terminal.io_error]
        ret = self.inner_mark_terminal(saga_id, event_id, detail)
        after_count = self.inner_event_count(saga_id)
        after_term = self.inner_is_terminal(saga_id)
        if existed:
            assert after_count == before_count  # [slug:audit_journal.mark_terminal.idempotent]
            assert ret.event_id == event_id
        else:
            assert after_term  # [slug:audit_journal.mark_terminal.sealed]
            assert after_count == before_count + 1
            assert ret.kind == JournalEventKind.SAGA_TERMINATED
        with whenRaised(JournalIOException):
            assert self.inner_event_count(saga_id) == before_count
            assert self.inner_is_terminal(saga_id) == before_term
        return ret


@dataclass
class AuditJournalState:
    events: Dict[str, List[JournalEvent]] = field(default_factory=dict)
    terminal_sagas: Set[str] = field(default_factory=set)
    writable: bool = True


class AuditJournalFakeStateMachine(AuditJournalStateMachine):
    """Stateful in-memory fake for AuditJournal."""

    def make_initial_state(self) -> AuditJournalState:
        return AuditJournalState(events={}, terminal_sagas=set(), writable=True)

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.events = {
            "s1": [
                JournalEvent(EventId("e1"), "s1", 1, JournalEventKind.SAGA_STARTED, "", "init"),
            ]
        }
        self.state.terminal_sagas = set()
        self.state.writable = True

    @transition.seeding()
    def seed_unwritable(self) -> None:
        self.state.writable = False

    @transition.seeding()
    def seed_writable(self) -> None:
        self.state.writable = True

    def inner_event_count(self, saga_id: str) -> int:
        return len(self.state.events.get(saga_id, []))

    def inner_is_terminal(self, saga_id: str) -> bool:
        return saga_id in self.state.terminal_sagas

    def inner_event_exists(self, saga_id: str, event_id: EventId) -> bool:
        return any(ev.event_id == event_id for ev in self.state.events.get(saga_id, []))

    def inner_is_writable(self) -> bool:
        return self.state.writable

    def inner_append_event(
        self,
        saga_id: str,
        event_id: EventId,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> JournalEvent:
        existing = self.state.events.get(saga_id, [])
        for ev in existing:
            if ev.event_id == event_id:
                return ev
        seq = len(existing) + 1
        ev = JournalEvent(event_id, saga_id, seq, kind, step_id, detail)
        self.state.events.setdefault(saga_id, []).append(ev)
        return ev

    def inner_read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
        return tuple(self.state.events.get(saga_id, []))

    def inner_mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent:
        existing = self.state.events.get(saga_id, [])
        for ev in existing:
            if ev.event_id == event_id:
                return ev
        seq = len(existing) + 1
        ev = JournalEvent(
            event_id, saga_id, seq, JournalEventKind.SAGA_TERMINATED, "", detail
        )
        self.state.events.setdefault(saga_id, []).append(ev)
        self.state.terminal_sagas.add(saga_id)
        return ev


FakeAuditJournal = synthesize_fake(AuditJournalFakeStateMachine)


def make_audit_journal_fake(state: Optional[AuditJournalState] = None) -> Any:
    return FakeAuditJournal(state=state)


def is_journal_fake_writable(fake_journal: Any) -> bool:
    return bool(fake_journal.state.writable)


FakeAuditJournalFuzzTest = compile_hypothesis_test_case(
    AuditJournalFakeStateMachine,
    name="FakeAuditJournalFuzzTest",
)


class TestAuditJournalFake(unittest.TestCase):
    """Deterministic unit checks for FakeAuditJournal transitions."""

    def test_append_idempotent_read_and_terminal(self) -> None:
        fake_journal = make_audit_journal_fake()
        ev1 = fake_journal.append_event("s1", EventId("e1"), JournalEventKind.SAGA_STARTED, "", "init")
        ev1_dup = fake_journal.append_event("s1", EventId("e1"), JournalEventKind.SAGA_STARTED, "", "init")
        assert ev1 == ev1_dup
        ev2 = fake_journal.mark_terminal("s1", EventId("t1"), "done")
        assert ev2.kind == JournalEventKind.SAGA_TERMINATED
        events = fake_journal.read_saga_events("s1")
        assert len(events) == 2

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

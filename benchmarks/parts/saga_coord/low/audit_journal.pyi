"""Low-level interface specification for audit_journal."""

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Protocol, Tuple

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier

EventId = NewType("EventId", str)


class JournalEventKind(Enum):
    """Kind of event recorded in the saga audit journal."""

    SAGA_STARTED = "saga_started"
    STEP_COMPLETED = "step_completed"
    STEP_FAILED = "step_failed"
    STEP_COMPENSATED = "step_compensated"
    SAGA_TERMINATED = "saga_terminated"


@data_type
@dataclass(frozen=True)
class JournalEvent:
    """Immutable append-only audit journal entry.

    Args:
        event_id: Unique idempotency identifier for this event.
        saga_id: Saga identifier this event belongs to.
        seq: 1-based monotonic per-saga sequence number.
        kind: Event kind classification.
        step_id: Step identifier associated with the event, or empty string for saga-level events.
        detail: Descriptive status or diagnostic detail.
    """

    event_id: EventId
    saga_id: str
    seq: int
    kind: JournalEventKind
    step_id: str
    detail: str


@data_type
class AuditJournalError(PretenseSpecificationError):
    """Base contract error for audit journal operations."""


@data_type
class TerminalSagaError(AuditJournalError):
    """Raised when appending a new event to an already-terminal saga."""


@data_type
class JournalIOException(Exception):
    """Operational exception raised when journal storage I/O fails."""


@poly_type
class AuditJournal(InTier[SystemTier], Protocol):
    """Append-only idempotent saga event log in the system tier."""

    @operation
    def append_event(
        self,
        saga_id: str,
        event_id: EventId,
        kind: JournalEventKind,
        step_id: str,
        detail: str,
    ) -> JournalEvent:
        """Append an event to a saga's journal idempotently.

        PRECONDITIONS:
            - [slug:audit_journal.append_event.terminal]: WHEN self.is_terminal(saga_id) and not self.event_exists(saga_id, event_id), MUST raise TerminalSagaError.

        POSTCONDITIONS:
            - [slug:audit_journal.append_event.io_error]: WHEN not self.is_writable(), MUST raise JournalIOException leaving the journal unchanged.
            - [slug:audit_journal.append_event.idempotent]: WHEN self.event_exists(saga_id, event_id), MUST return the previously recorded JournalEvent without incrementing event_count(saga_id).
            - [slug:audit_journal.append_event.appended]: MUST append a new JournalEvent with seq equal to prior event_count(saga_id) + 1 and return it.
        """
        ...

    @operation
    def read_saga_events(self, saga_id: str) -> Tuple[JournalEvent, ...]:
        """Read all recorded events for saga_id in ascending sequence order.

        POSTCONDITIONS:
            - [slug:audit_journal.read_saga_events.io_error]: WHEN not self.is_writable(), MUST raise JournalIOException.
            - [slug:audit_journal.read_saga_events.ordered]: MUST return a tuple of all JournalEvent records for saga_id ordered by ascending seq.
        """
        ...

    @operation
    def mark_terminal(
        self,
        saga_id: str,
        event_id: EventId,
        detail: str,
    ) -> JournalEvent:
        """Seal saga_id as terminal idempotently.

        PRECONDITIONS:
            - [slug:audit_journal.mark_terminal.already_terminal]: WHEN self.is_terminal(saga_id) and not self.event_exists(saga_id, event_id), MUST raise TerminalSagaError.

        POSTCONDITIONS:
            - [slug:audit_journal.mark_terminal.io_error]: WHEN not self.is_writable(), MUST raise JournalIOException leaving terminal state and event count unchanged.
            - [slug:audit_journal.mark_terminal.idempotent]: WHEN self.event_exists(saga_id, event_id), MUST return the previously recorded JournalEvent without incrementing event_count(saga_id).
            - [slug:audit_journal.mark_terminal.sealed]: MUST record a SAGA_TERMINATED JournalEvent, mark saga_id as terminal, and return the event.
        """
        ...

    @test_only
    @operation
    def event_count(self, saga_id: str) -> int:
        """Return number of events recorded for saga_id."""
        ...

    @test_only
    @operation
    def is_terminal(self, saga_id: str) -> bool:
        """Return True when saga_id has been sealed terminal."""
        ...

    @test_only
    @operation
    def event_exists(self, saga_id: str, event_id: EventId) -> bool:
        """Return True when event_id has been recorded for saga_id."""
        ...

    @test_only
    @operation
    def is_writable(self) -> bool:
        """Return True when journal storage is writable."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
# --- END AUTOFAB METADATA ---

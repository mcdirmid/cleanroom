# audit_journal interface component

## Purpose

The audit_journal interface component defines the contract for an append-only idempotent saga event log supporting crash recovery and terminal state sealing.

Distributed saga execution requires durable event ordering, idempotent event deduplication on retries, and strict enforcement of terminal saga boundaries while isolating storage I/O failures from caller contract violations.

**Out of scope:** Physical disk serialization, log compaction, and cross-node replication; these are handled by other components.

## Types and Behavior

The component defines an *EventId* string identifier for individual journal entries. A *JournalEventKind* enumeration distinguishes *saga_started*, *step_completed*, *step_failed*, *step_compensated*, and *saga_terminated* event kinds. A *JournalEvent* data type records *event_id*, *saga_id*, 1-based *seq* integer, *kind*, *step_id*, and *detail* string.

The component defines an *AuditJournalError* base contract error with *TerminalSagaError* when appending a new event or re-marking terminal on an already-terminal saga with a distinct event identifier. The component also defines a *JournalIOException* operational exception when the underlying journal storage experiences an I/O failure.

A system's *AuditJournal* singleton provides append-only saga event logging. The service supports the following capabilities:

- Appending an event via *append_event* with *saga_id*, *event_id*, *kind*, *step_id*, and *detail*, returning the existing event without duplication when event_id was already recorded for saga_id, raising terminal saga error when saga_id is already terminal and event_id is new, and otherwise assigning the next 1-based sequence number and returning the recorded event, or raising journal io exception without mutating the log when storage is not writable.

- Reading saga events via *read_saga_events* with *saga_id*, returning all recorded events for saga_id in ascending sequence order, or raising journal io exception when storage is not writable.

- Sealing a saga as terminal via *mark_terminal* with *saga_id*, *event_id*, and *detail*, returning the existing terminal event when event_id was already recorded for saga_id, raising terminal saga error when saga_id is already terminal with a different event_id, and otherwise recording a saga_terminated event, marking saga_id terminal, and returning the event, or raising journal io exception without mutating the log when storage is not writable.

- Exposing test-only observability queries *event_count*, *is_terminal*, *event_exists*, and *is_writable*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

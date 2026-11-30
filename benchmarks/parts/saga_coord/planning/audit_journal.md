# audit_journal interface component

## Intent

Distributed saga execution requires an append-only idempotent event log for deterministic crash recovery, deduplication of retried writes, and terminal boundary enforcement. The audit_journal interface component defines the abstract service protocol, journal event records, contract errors, and I/O exception semantics.

## Factored Contracts

### Typing

- An event id is a specialized string identifier for a journal event.
- A journal event kind takes the form of saga_started, step_completed, step_failed, step_compensated, or saga_terminated.
- A journal event carries event id, saga id, 1-based sequence integer, kind, step id, and detail string.
- An audit journal error carries a diagnostic error message.
- A terminal saga error carries a diagnostic error message.
- A journal io exception signals an operational storage I/O failure.
- An audit journal coordinates idempotent event appending, ordered event retrieval, terminal marking, and state observability in the system lifecycle tier.

### Contracts

- An audit journal appends an event idempotently by returning the existing event when event id is already recorded for saga id, or assigning the next 1-based sequence number and appending it, raising terminal saga error when saga id is already terminal with a new event id, and journal io exception without mutating the log when unwritable. [append_journal_event]
- An audit journal reads all events for a saga id in ascending sequence order, raising journal io exception when unwritable. [read_journal_events]
- An audit journal marks a saga id as terminal idempotently by returning the existing terminal event for a matching event id, or appending a saga terminated event and marking the saga terminal, raising terminal saga error when already terminal with a different event id, and journal io exception without mutating the log when unwritable. [mark_saga_terminal]
- An audit journal exposes test-only observability queries for event count, terminal status, event existence, and storage writability. [observe_journal_state]

### Woven Contracts

- Idempotent event appending, ascending sequence reads, and terminal sealing compose to guarantee deterministic crash-recovery logs and rollback safety under I/O faults. [append_journal_event, read_journal_events, mark_saga_terminal, observe_journal_state]

## Grounding

### Knowledge Provisions

- Append-only idempotent saga event log protocol, event records, and exception semantics. [audit_journal_service]

### Knowledge Requirements

- Per-saga ordered event sequences, event idempotency index, terminal saga set, and storage writability state.
  - Deferred: Realized by concrete implementation or test double.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

# saga_coord_impl implementation component

## Intent

Realizing the distributed saga coordinator requires DAG and pivot-boundary validation, idempotency deduplication, cross-saga dependency graph tracking with cascading aborts, work-conserving conflict-aware priority admission, aggregate per-account quotas, logical-clock lease and deadline expiration, deterministic wave scheduling with per-step resource overrides, reverse-topological compensation with bounded retries, mid-flight aborts, failed-saga requeuing across journal epochs, crash recovery from durable events, and atomic batch submission across escrow, inventory, and journal collaborators. The saga_coord_impl implementation component realizes these capabilities in memory.

## Factored Contracts

### Typing

- A saga coordinator impl realizes a saga coordinator in the system lifecycle tier.

### Contracts

- A saga coordinator impl validates plan DAG acyclicity, dependency closure, pivot role ordering, retry budgets, and action-compensation compatibility, enforces cross-saga dependencies, resource locks, admission limits, and aggregate per-account quotas, tracks logical time and lease TTLs for expiration, cascades aborts to downstream dependents, tracks idempotency keys, schedules ready forward waves deterministically, executes reverse-topological compensations or post-pivot forward retries, supports mid-flight aborts and failed-saga requeuing, replays durable journal history for recovery, and stages batches atomically. [in_memory_saga_coordination]

### Woven Contracts

- Limit enforcement, conflict-aware priority scheduling, causal dependency cascades, logical-clock expiration, pivot-validated DAG execution, mid-flight aborts, failed-saga requeuing, crash recovery, and atomic batching compose with escrow, inventory, and journal services to satisfy saga_coord contracts. [in_memory_saga_coordination, saga_coord: [configure_limits, register_saga_plan, start_saga, step_saga, run_to_completion, abort_saga, requeue_failed_saga, advance_tick, recover_saga, submit_saga_batch, observe_saga_state], ledger_vault: [hold_escrow, capture_escrow, release_escrow, refund_escrow], inventory_lock: [reserve_stock, commit_lease, release_lease, extend_lease_ttl], audit_journal: [append_journal_event, read_journal_events, mark_saga_terminal]]

## Grounding

### Knowledge Provisions

- Concrete saga coordinator realization in the system lifecycle tier. [concrete_saga_coord_realization]

### Inherited Deferred Requirements

- Plan DAG and pivot validation, idempotency tracking, cross-saga dependency and resource-lock scheduling, logical-clock TTL tracking, aggregate quota enforcement, forward and reverse-topological scheduling, post-pivot forward retry, abort and requeue transitions, crash recovery replay, and atomic batch staging.
  - Grounded: [concrete_saga_coord_realization, ledger_vault: [ledger_vault_service], inventory_lock: [inventory_lock_service], audit_journal: [audit_journal_service]]

### Knowledge Requirements

- Client-facing saga_coord interface contracts and error semantics.
  - Grounded: [saga_coord: [saga_coord_service]]
- Multi-currency escrow operations for fund holds, captures, releases, and refunds.
  - Grounded: [ledger_vault: [ledger_vault_service]]
- Sharded SKU reservation operations for stock leases, commits, releases, and extensions.
  - Grounded: [inventory_lock: [inventory_lock_service]]
- Append-only idempotent event logging, ordered reads, and terminal sealing.
  - Grounded: [audit_journal: [audit_journal_service]]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

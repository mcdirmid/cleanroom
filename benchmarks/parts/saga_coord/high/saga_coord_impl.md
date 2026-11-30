# saga_coord_impl implementation component

imports: ledger_vault, inventory_lock, audit_journal
implements: saga_coord

## Purpose

The saga_coord_impl implementation component realizes the saga_coord interface in memory by coordinating DAG and pivot plan validation, idempotency deduplication, cross-saga dependency enforcement with cascading aborts, work-conserving conflict-aware priority admission, aggregate per-account quotas, logical-clock lease and deadline expiration, wave-ordered forward execution, reverse-topological compensation with mid-flight aborts and failed-saga requeuing, crash recovery, and atomic batch submission.

Coordinating saga state transitions, resource locks, causal dependency cascades, logical time, and durable event reconciliation inside a single orchestrator ensures atomic multi-resource rollback and deterministic recovery across transient collaborator faults.

**Out of scope:** Persistent disk storage, network transport, and currency conversion; these are handled by other components.

**Delegated:** Multi-currency escrow holds, captures, releases, and refunds are delegated to ledger_vault; sharded SKU stock reservations, commits, releases, and lease extensions are delegated to inventory_lock; append-only idempotent event logging and terminal sealing are delegated to audit_journal.

## Types and Behavior

A system's *SagaCoordinatorImpl* singleton realizes SagaCoordinator in memory by validating DAG plans and pivot-step boundaries, enforcing admission, causal dependency, and resource-lock conflict rules via a work-conserving priority scheduler, tracking logical clock ticks and uncommitted lease TTLs for deadline and lease expiration, cascading aborts to downstream dependents, deduplicating submissions by idempotency key, advancing ready forward waves in lexicographical order using per-step resource overrides when supplied, executing reverse-topological compensations with bounded retry budgets or post-pivot forward retries, supporting mid-flight aborts and failed-saga requeuing across journal epochs, reconciling durable event history during recovery, and staging batch submissions atomically.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

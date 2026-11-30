# Concrete scenarios for saga_coord_impl implementation

1. **Multi-collaborator forward and compensation flow**: `SagaCoordinatorImpl` resolves `LedgerVault`, `InventoryLock`, and `AuditJournal` via `get_singleton`. On a plan with `HOLD_FUNDS` (`RELEASE_HOLD`), `RESERVE_STOCK` (`RELEASE_STOCK`), and `CAPTURE_FUNDS` (`REFUND_HOLD`), a `OutOfStockError` on `RESERVE_STOCK` triggers `LedgerVault.release` and records `STEP_FAILED`, `STEP_COMPENSATED`, and `SAGA_TERMINATED` in `AuditJournal`.
2. **Bounded compensation retry exhaustion**: When `LedgerVault.release` raises `VaultUnavailableException` more times than `max_compensation_retries`, `run_to_completion` transitions the saga to `FAILED` and seals it terminal in `AuditJournal`.
3. **Crash recovery reconciliation**: Given `SAGA_STARTED` and `STEP_COMPLETED` events in `AuditJournal`, `recover_saga` reconstructs completed steps and drives remaining steps or compensations to completion.
4. **Atomic batch rollback**: When `submit_saga_batch` encounters an invalid payload or `JournalIOException` on the second item, no sagas are left active and `AuditJournal` has no uncommitted entries for the failed batch.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
-->

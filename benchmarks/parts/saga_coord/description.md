# saga_coord

The `saga_coord` benchmark realizes a deterministic distributed saga coordinator orchestrating three interface-only collaborators (`ledger_vault`, `inventory_lock`, `audit_journal`) with DAG plan validation, idempotency-key deduplication, parallel-eligible forward leg execution, reverse-topological compensation with bounded retry budgets, deterministic crash recovery from the audit journal, and atomic multi-saga batch submission.

## Architecture

1. **`ledger_vault`** *(interface-only)*: Multi-currency escrow service (`hold`, `capture`, `release`, `refund`), contracted errors (`InsufficientFundsError`, `HoldExpiredError`, `UnknownHoldError`, `InvalidAmountError`, `DuplicateHoldError`, `InvalidHoldStateError`), and operational `VaultUnavailableException`.
2. **`inventory_lock`** *(interface-only)*: Sharded SKU reservation service (`reserve`, `commit`, `release`, `extend_lease`) with TTL leases, contracted errors (`OutOfStockError`, `LeaseExpiredError`, `InvalidQuantityError`, `DuplicateLeaseError`, `UnknownLeaseError`, `InvalidLeaseStateError`), and operational `LockTimeoutException`.
3. **`audit_journal`** *(interface-only)*: Append-only idempotent saga log (`append_event`, `read_saga_events`, `mark_terminal`), contracted `TerminalSagaError`, and operational `JournalIOException`.
4. **`saga_coord`** & **`saga_coord_impl`**: Orchestrating `SagaCoordinator` singleton (`InTier[SystemTier]`) realizing DAG validation, forward execution, reverse-topological compensation, crash recovery, and atomic batch submission.

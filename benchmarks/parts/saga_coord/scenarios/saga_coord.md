# Concrete scenarios for saga_coord interface

1. **DAG plan validation**: Registering a plan with a cycle (`a -> b -> a`), missing dependency, or `CAPTURE_FUNDS` without a `HOLD_FUNDS` ancestor raises `InvalidPlanError`. Registering a valid diamond DAG succeeds and `plan_exists` returns `True`.
2. **Forward execution and reverse-topological compensation**: A plan holds funds (`s1`), reserves stock (`s2`), and captures funds (`s3`, `target_step="s1"`). When `s2` fails with `OutOfStockError`, `run_to_completion` compensates `s1` via `release` and transitions the saga to `COMPENSATED`.
3. **Bounded compensation retry**: When a transient `VaultUnavailableException` or `LockTimeoutException` occurs during compensation within `max_compensation_retries`, compensation succeeds; when retries are exhausted, the saga transitions to `FAILED`.
4. **Idempotency and atomic batch rollback**: Re-calling `start_saga` with the same `(saga_id, plan_id, idempotency_key, payload)` returns the existing status without duplicating work; reusing `idempotency_key` with a different payload raises `IdempotencyConflictError`. Submitting a batch where item 2 has an invalid payload raises `InvalidPayloadError` and leaves item 1 unstarted.
5. **Deterministic crash recovery**: After partial forward execution is recorded in durable history, `recover_saga` reconstructs completed steps and completes or compensates the saga deterministically.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
-->

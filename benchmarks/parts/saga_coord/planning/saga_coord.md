# saga_coord interface component

## Intent

Distributed multi-resource workflows require deterministic DAG plan validation with pivot-step boundaries, cross-saga causal dependency enforcement with cascading aborts, work-conserving conflict-aware priority admission, aggregate per-account quotas, logical-clock lease and deadline expiration, wave-ordered forward execution, reverse-topological compensation with mid-flight aborts and failed-saga requeuing, crash recovery from durable history, and atomic multi-saga batch submission. The saga_coord interface component defines the abstract coordinator protocol, saga data types, contract errors, and operational exception semantics.

## Factored Contracts

### Typing

- A saga id is a specialized string identifier for a saga instance.
- A plan id is a specialized string identifier for a saga plan.
- A step id is a specialized string identifier for a saga step.
- An idempotency key is a specialized string identifier for deduplicating saga submissions.
- A saga status takes the form of queued, pending, running, compensating, completed, compensated, or failed.
- A step kind takes the form of hold_funds, capture_funds, reserve_stock, renew_lease, commit_stock, or noop.
- A compensation kind takes the form of release_hold, refund_hold, release_stock, or none.
- A step role takes the form of compensatable, pivot, or retriable.
- An isolation level takes the form of read_committed or serializable.
- A saga step def carries step id, depends on sequence, action kind, compensation kind, optional target step, and step role.
- A saga plan carries plan id, steps sequence, and max compensation retries integer.
- A step resource override carries step id, account id, currency, amount, sku, and quantity.
- A saga payload carries account id, currency, amount, sku, quantity, ttl ticks, and step overrides sequence.
- A saga batch item carries saga id, plan id, idempotency key, payload, priority integer, depends on sagas sequence, isolation level, and optional deadline tick.
- A saga coord error carries a diagnostic error message.
- A duplicate plan error carries a diagnostic error message.
- An invalid plan error carries a diagnostic error message.
- An unknown plan error carries a diagnostic error message.
- A duplicate saga error carries a diagnostic error message.
- An idempotency conflict error carries a diagnostic error message.
- An unknown saga error carries a diagnostic error message.
- An invalid payload error carries a diagnostic error message.
- An invalid batch error carries a diagnostic error message.
- A quota exceeded error carries a diagnostic error message.
- A saga queued error carries a diagnostic error message.
- An invalid saga state error carries a diagnostic error message.
- A pivot reached error carries a diagnostic error message.
- An invalid saga dependency error carries a diagnostic error message.
- An invalid tick error carries a diagnostic error message.
- A saga terminal error carries a diagnostic error message.
- A coordinator io exception signals an unrecoverable persistence or external service failure.
- A saga coordinator orchestrates limit configuration, plan registration, idempotent saga lifecycle, step execution, completion, mid-flight abort, failed-saga requeuing, logical clock advancement, recovery, atomic batching, and state observability in the system lifecycle tier.

### Contracts

- A saga coordinator configures positive active and per-account concurrency limits and admits eligible queued sagas in priority order when capacity increases, raising invalid saga state error on non-positive limits. [configure_limits]
- A saga coordinator registers a validated DAG plan, raising duplicate plan error when plan id exists and invalid plan error when steps are empty, step ids duplicate, retry budget is negative, dependencies are unknown or cyclic, step roles violate pivot ordering, or action and compensation pairings are invalid. [register_saga_plan]
- A saga coordinator starts a saga idempotently as pending when capacity, dependencies, and resource locks permit or queued otherwise, raising unknown plan error, invalid payload error, idempotency conflict error, duplicate saga error, invalid saga dependency error, invalid tick error, or quota exceeded error on invalid inputs, and coordinator io exception without partial state on persistence failure. [start_saga]
- A saga coordinator advances an admitted non-terminal saga by one deterministic ready forward wave (compensating pre-pivot failures or retrying post-pivot retriable steps) or reverse-topological compensation step, cascading aborts to downstream dependents on compensated or failed transitions, admitting eligible queued sagas on terminal transition, and raising unknown saga error, saga queued error, saga terminal error, or coordinator io exception. [step_saga]
- A saga coordinator drives an admitted non-terminal saga to completed, compensated, or failed, cascading aborts on compensated or failed transitions, admitting eligible queued sagas on terminal transition, and raising unknown saga error, saga queued error, saga terminal error, or coordinator io exception. [run_to_completion]
- A saga coordinator aborts a non-terminal pre-pivot saga into compensating or compensated, cascades aborts to downstream dependents, and admits eligible queued sagas when capacity and locks open, raising unknown saga error, saga terminal error, pivot reached error, or coordinator io exception. [abort_saga]
- A saga coordinator requeues a failed pre-pivot saga with positive extra retries back into compensating or compensated, raising invalid payload error, unknown saga error, invalid saga state error, or pivot reached error. [requeue_failed_saga]
- A saga coordinator advances the logical clock by positive ticks, decrements uncommitted lease TTLs, auto-aborts or fails sagas with expired deadlines or leases, cascades aborts to dependents, admits eligible queued sagas, and returns expired saga identifiers, raising invalid tick error when ticks is not positive. [advance_tick]
- A saga coordinator recovers a registered saga from durable history, drives or compensates it to a consistent status, and admits eligible queued sagas on terminal transition, raising unknown saga error or coordinator io exception. [recover_saga]
- A saga coordinator atomically submits a non-empty batch of distinct saga requests, leaving all coordinator and external state unchanged when any validation, dependency cycle, tick, aggregate quota, or persistence failure occurs, and otherwise returning statuses in request order. [submit_saga_batch]
- A saga coordinator exposes test-only observability queries for saga status, completed steps, compensated steps, active saga identifiers, queued saga identifiers, plan existence, current tick, and locked resources. [observe_saga_state]

### Woven Contracts

- Limit configuration, pivot-validated plan registration, cross-saga dependency and conflict-aware priority admission, logical-clock expiration, wave execution, mid-flight aborts, failed-saga requeuing, crash recovery, and atomic batching compose to preserve saga atomicity, quota conservation, and partial-failure rollback safety. [configure_limits, register_saga_plan, start_saga, step_saga, run_to_completion, abort_saga, requeue_failed_saga, advance_tick, recover_saga, submit_saga_batch, observe_saga_state]

## Grounding

### Knowledge Provisions

- Distributed saga coordinator protocol, plan and payload types, contract errors, and operational exception semantics. [saga_coord_service]

### Knowledge Requirements

- Plan DAG and pivot validation, idempotency tracking, cross-saga dependency and resource-lock scheduling, logical-clock TTL tracking, aggregate quota enforcement, forward and reverse-topological scheduling, post-pivot forward retry, abort and requeue transitions, crash recovery replay, and atomic batch staging.
  - Deferred: Realized by concrete implementation in saga_coord_impl.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

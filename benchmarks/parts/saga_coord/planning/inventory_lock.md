# inventory_lock interface component

## Intent

Distributed order workflows require sharded SKU reservation with explicit lease lifetimes, lease extension, commit or release transitions, and separation of transient lock timeouts from caller contract violations. The inventory_lock interface component defines the abstract service protocol, lease record types, contract errors, and operational exception semantics.

## Factored Contracts

### Typing

- A sku id is a specialized string identifier for a stock-keeping unit.
- A lease id is a specialized string identifier for a stock reservation lease.
- A lease status takes the form of reserved, committed, released, or expired.
- A lease record carries lease id, sku, quantity, ttl ticks, and status.
- An inventory lock error carries a diagnostic error message.
- An invalid quantity error carries a diagnostic error message.
- A duplicate lease error carries a diagnostic error message.
- An out of stock error carries a diagnostic error message.
- An unknown lease error carries a diagnostic error message.
- A lease expired error carries a diagnostic error message.
- An invalid lease state error carries a diagnostic error message.
- A lock timeout exception signals transient sharded lock acquisition timeout.
- An inventory lock coordinates reservation, commit, release, lease extension, and state observability in the system lifecycle tier.

### Contracts

- An inventory lock reserves SKU stock by deducting quantity from available stock and returning a reserved lease record, raising invalid quantity error when quantity or ttl ticks is not positive, duplicate lease error when lease id exists, out of stock error when available stock is below quantity, and lock timeout exception without mutating state when unhealthy. [reserve_stock]
- An inventory lock commits a reserved lease by transitioning it to committed and returning the updated record, raising unknown lease error when unrecognized, lease expired error when expired, invalid lease state error when not reserved, and lock timeout exception without mutating state when unhealthy. [commit_lease]
- An inventory lock releases a reserved lease by restoring quantity to available stock, transitioning it to released, and returning the updated record, raising unknown lease error when unrecognized, lease expired error when expired, invalid lease state error when not reserved, and lock timeout exception without mutating state when unhealthy. [release_lease]
- An inventory lock extends a reserved lease by adding extra ticks to ttl ticks and returning the updated record, raising invalid quantity error when extra ticks is not positive, unknown lease error when unrecognized, lease expired error when expired, invalid lease state error when not reserved, and lock timeout exception without mutating state when unhealthy. [extend_lease_ttl]
- An inventory lock exposes test-only observability queries for available stock, lease existence, lease status, lease quantity, lease ttl, and lock health. [observe_inventory_state]

### Woven Contracts

- Reservation, commit, release, and lease extension transitions compose with per-SKU stock tracking and lock health guards to preserve stock conservation and rollback safety. [reserve_stock, commit_lease, release_lease, extend_lease_ttl, observe_inventory_state]

## Grounding

### Knowledge Provisions

- Sharded SKU reservation protocol, lease record types, contract errors, and operational exception semantics. [inventory_lock_service]

### Knowledge Requirements

- Per-SKU available stock balances, lease state storage, and lock health state.
  - Deferred: Realized by concrete implementation or test double.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

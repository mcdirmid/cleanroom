# inventory_lock interface component

## Purpose

The inventory_lock interface component defines the contract for a sharded SKU reservation service managing time-bounded stock leases.

Multi-step order and fulfillment workflows require temporary inventory locks with explicit lease lifetimes, lease extension, atomic commit or release transitions, and isolation of transient lock contention timeouts from caller contract violations.

**Out of scope:** Warehouse bin routing, physical stock replenishment, and background expiration timers; these are handled by other components.

## Types and Behavior

The component defines a *SkuId* string identifier for stock-keeping units and a *LeaseId* string identifier for stock reservations. A *LeaseStatus* enumeration distinguishes *reserved*, *committed*, *released*, and *expired* lease states. A *LeaseRecord* data type records *lease_id*, *sku*, *quantity*, *ttl_ticks*, and *status*.

The component defines an *InventoryLockError* base contract error with *InvalidQuantityError* when a reservation quantity, lease duration, or extension delta is not positive, *DuplicateLeaseError* when a lease identifier already exists, *OutOfStockError* when available SKU stock is below the requested quantity, *UnknownLeaseError* when a lease identifier is unrecognized, *LeaseExpiredError* when acting on an expired lease, and *InvalidLeaseStateError* when a transition is incompatible with the current lease status. The component also defines a *LockTimeoutException* operational exception when sharded lock acquisition times out.

A system's *InventoryLock* singleton provides SKU reservation operations. The service supports the following capabilities:

- Reserving SKU stock via *reserve* with *lease_id*, *sku*, *quantity*, and *ttl_ticks*, raising invalid quantity error when quantity or ttl_ticks is not positive, duplicate lease error when lease_id already exists, or out of stock error when available stock is below quantity, and otherwise deducting quantity from available stock and returning a reserved lease record, or raising lock timeout exception without mutating stock when lock acquisition times out.

- Committing a reserved lease via *commit* with *lease_id*, raising unknown lease error when unrecognized, lease expired error when expired, or invalid lease state error when not reserved, and otherwise transitioning the lease to committed and returning the updated record, or raising lock timeout exception without changing lease status when lock acquisition times out.

- Releasing a reserved lease via *release* with *lease_id*, raising unknown lease error when unrecognized, lease expired error when expired, or invalid lease state error when not reserved, and otherwise restoring quantity to available stock, transitioning the lease to released, and returning the updated record, or raising lock timeout exception without mutating state when lock acquisition times out.

- Extending a reserved lease via *extend_lease* with *lease_id* and *extra_ticks*, raising invalid quantity error when extra_ticks is not positive, unknown lease error when unrecognized, lease expired error when expired, or invalid lease state error when not reserved, and otherwise adding extra_ticks to ttl_ticks and returning the updated record, or raising lock timeout exception without mutating state when lock acquisition times out.

- Exposing test-only observability queries *available_stock*, *lease_exists*, *lease_status*, *lease_quantity*, *lease_ttl*, and *is_healthy*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

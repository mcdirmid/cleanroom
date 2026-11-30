# Concrete scenarios for inventory_lock interface

1. **Reserve and commit lifecycle**: SKU `sku-1` has `10` units available. Calling `reserve("l1", "sku-1", 4, 30)` returns `LeaseRecord` with `RESERVED` and reduces `available_stock("sku-1")` to `6`. Calling `commit("l1")` transitions `lease_status("l1")` to `COMMITTED` while keeping `available_stock("sku-1")` at `6`.
2. **Release and extend lease**: Calling `extend_lease("l1", 15)` on a `RESERVED` lease increases `lease_ttl("l1")` by `15`. Calling `release("l1")` restores `4` units to `available_stock("sku-1")` and transitions `lease_status("l1")` to `RELEASED`.
3. **Contract error guards**: Calling `reserve` with non-positive quantity or ttl raises `InvalidQuantityError`; exceeding available stock raises `OutOfStockError`; acting on an `EXPIRED` lease raises `LeaseExpiredError`; acting on an unknown lease raises `UnknownLeaseError`.
4. **Operational lock timeout rollback**: When `is_healthy()` is `False`, calling `reserve`, `commit`, `release`, or `extend_lease` raises `LockTimeoutException` and leaves stock and lease records unchanged.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
-->

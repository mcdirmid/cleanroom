# Concrete scenarios for wal_btree interface

1. **Ordered puts, deletes, and range scans**: Insert 15 keys out of order, delete 3 keys (including a missing key returning `False` with no state change), and verify `range_scan("b", "m")` returns exact ascending committed pairs.
2. **Transactional atomicity and abort isolation**: Begin `tx1`, `put("a", "1", tx1)` and `delete("b", tx1)`, verify `get("a")` is still `None` before commit; `abort_tx(tx1)` leaves committed state unchanged; `tx2` commits updates atomically.
3. **Crash and idempotent recovery**: Commit `k1`, start `tx2` writing `k2` and `tx3` writing `k3`, commit `tx2` without committing `tx3`, call `simulate_crash()`, and call `recover()` twice: `get("k1")` and `get("k2")` are present, `get("k3")` is `None`.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T07:32:25Z
LAST_CHANGED: 2026-11-17T18:45:00Z
CHANGE: Refactor scenarios to test client-facing ordered KV, transactions, and crash recovery without B+Tree/WAL internals
-->

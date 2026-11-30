# Concrete scenarios for wal_btree_impl

1. **B+Tree split, borrow, merge, and balanced invariant**: Verify `BTreeStorageEngineImpl` maintains `is_tree_balanced() == True` and `tree_height() >= 2` across 20 puts and 18 deletes.
2. **Checkpoint-spanning transaction recovery**: Begin `tx1`, `put("k1", "v1", tx1)` before a WAL checkpoint, `commit_tx(tx1)` after the checkpoint, call `simulate_crash()`, and verify `recover()` restores `"k1" -> "v1"` idempotently while excluding uncommitted/aborted transactions.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T19:40:25Z
LAST_CHANGED: 2026-11-17T18:45:00Z
CHANGE: Align impl scenarios with B+Tree balance and checkpoint-spanning WAL recovery
-->

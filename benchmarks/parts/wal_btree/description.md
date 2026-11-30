# wal_btree

The `wal_btree` component realizes an ordered B+Tree storage engine paired with a Write-Ahead Log (WAL) supporting page splits, sibling borrowing/merging on delete, checkpoints, and idempotent crash recovery.

## Capabilities

- **Ordered B+Tree Operations**: `put`, `get`, `delete`, and inclusive `range_scan(start_key, end_key)` across split leaf pages.
- **Transactional WAL & Checkpointing**: `begin_tx`, `commit_tx`, `abort_tx`, and `checkpoint` with monotonic LSN ordering.
- **Idempotent Crash Recovery**: `recover` replays committed records after the latest checkpoint while ignoring uncommitted transactions and restoring exact committed state.

# wal_btree_impl implementation component

imports: btree_wal_ext
implements: wal_btree

## Purpose

The wal_btree_impl implementation component realizes the ordered transactional key-value storage engine in memory using a balanced B+Tree and Write-Ahead Log.

Maintaining balanced leaf and internal pages across splits, borrows, merges, and root collapses while keeping WAL redo recovery idempotent requires separating volatile B+Tree pages from durable checkpoint snapshots and committed WAL tails.

**Out of scope:** Raw OS block device I/O, buffer-pool page eviction, and network replication protocols; these are handled by other components.

## Types and Behavior

The component defines a *WalOpKind* enumeration distinguishing begin, put, delete, commit, abort, and checkpoint log records, and a *WalRecord* data type recording monotonic *lsn*, *tx_id*, *op*, optional *key*, and optional *value* for WAL observability.

The *BTreeStorageEngineImpl* singleton realizes BTreeStorageEngine using linked leaf and internal B+Tree nodes, an append-only WAL record sequence with monotonic LSNs, active transaction mutation buffers, and a periodic checkpoint snapshot image.

Auto-committed mutations emit WAL put or delete records and apply directly to the B+Tree, splitting overfull nodes upward and borrowing or merging underfull nodes on delete while maintaining uniform leaf depth. Explicit transactions log begin, buffer mutations with WAL records, and apply changes atomically on commit or discard them on abort. Simulated crash clears the volatile B+Tree and active transaction table while preserving the checkpoint snapshot and WAL log; recovery loads the latest checkpoint snapshot and replays all mutations of transactions whose commit LSN exceeds the checkpoint LSN in ascending LSN order.

Implementation-only test-only observability queries *is_tree_balanced*, *tree_height*, and *wal_records* expose internal structural balance and WAL state for implementation invariant verification.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T19:40:27Z
LAST_CHANGED: 2026-11-17T18:45:00Z
CHANGE: Move B+Tree and WAL internal mechanics and impl-only @test_only queries into wal_btree_impl
SPEC_QA_AUDIT: 2026-11-17T19:40:27Z
-->

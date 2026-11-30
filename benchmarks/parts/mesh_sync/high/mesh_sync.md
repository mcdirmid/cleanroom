# mesh_sync interface component

## Purpose

The mesh_sync interface component defines the contract for a deterministic multi-replica causal key-value store with Merkle-bucket anti-entropy synchronization and tombstone garbage collection.

Distributed replicated stores require causal ordering across out-of-order delta delivery, deterministic conflict resolution for concurrent writes, incremental Merkle-tree digests for divergent bucket detection, atomic multi-key batch mutations, and watermark-bounded tombstone compaction so late deltas never resurrect deleted keys.

**Out of scope:** Physical disk storage, network transport sockets, and wall-clock clocks; these are handled by other components.

## Types and Behavior

The component defines a *SyncStatus* enumeration distinguishing *applied*, *buffered*, *ignored*, and *rejected* delivery outcomes. A *BatchMutation* data type records a target *key* string and optional *value* string where absence denotes deletion. A *SyncDelta* data type records an *origin* replica identifier, 1-based *seq* integer, causal *deps* sequence of replica-sequence pairs, target *key* string, optional *value* string, and *tombstone* boolean. A *SyncSummary* data type records *applied* count, *buffered* count, *ignored* count, and resulting *merkle_root* digest string.

The component defines a *CrdtSyncError* base contract error with *UnknownReplicaError* for unregistered replica identifiers, *DuplicateReplicaError* when registering an already-known replica identifier, *InvalidKeyError* when a key is empty, *InvalidBatchError* when a mutation batch is empty or contains duplicate keys, and *InvalidWatermarkError* when a compaction watermark contains negative counts, regresses below the active watermark, or exceeds the replica's own causal frontier.

A system's *CrdtCluster* singleton provides:

- Registering a replica via *register_replica* initialized with an empty key-value state, empty causal frontier, empty causal buffer, empty tombstone watermark, and canonical empty Merkle root, raising duplicate replica error if already registered.

- Writing a key via *put* with *replica_id*, *key*, and *value*, raising unknown replica error if unregistered, raising invalid key error if the key is empty, advancing the replica's causal sequence, updating the key-value state and Merkle root, and returning the emitted sync delta.

- Deleting a key via *delete* with *replica_id* and *key*, raising unknown replica error if unregistered, raising invalid key error if the key is empty, advancing the replica's causal sequence, recording a tombstone, updating the key-value state and Merkle root, and returning the emitted sync delta.

- Atomically applying a mutation batch via *apply_batch* with *replica_id* and *mutations*, raising unknown replica error if unregistered, raising invalid batch error if the batch is empty or contains duplicate keys, raising invalid key error if any mutation key is empty, leaving all replica state and Merkle root completely unchanged on any failure, and otherwise applying all mutations and returning the emitted sync deltas.

- Delivering an external delta via *deliver_delta* with *replica_id* and *delta*, raising unknown replica error if unregistered, returning ignored if the delta is already dominated by the causal frontier or superseded by the tombstone watermark without resurrecting compacted deletions, returning buffered if any causal dependency is not yet dominated by the replica's causal frontier, and otherwise applying the delta, draining any newly unblocked buffered deltas in causal order, updating the Merkle root, and returning applied.

- Synchronizing two replicas via *sync_pair* from *source_id* to *target_id*, raising unknown replica error if either replica is unregistered, transferring missing causal deltas and tombstones from divergent Merkle buckets while respecting the target's tombstone watermark, and returning a sync summary with applied, buffered, ignored counts and the target's updated Merkle root.

- Compacting tombstones via *compact_tombstones* with *replica_id* and *watermark*, raising unknown replica error if unregistered, raising invalid watermark error if any watermark count is negative, regresses below the active watermark, or exceeds the replica's causal frontier, and pruning tombstones dominated by the watermark while preserving the watermark against late delta resurrection.

- Exposing test-only observability queries *replica_ids*, *get*, *merkle_root*, *pending_delta_count*, *tombstone_count*, *causal_seq*, and *watermark_seq*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T01:54:34Z
LAST_CHANGED: 2026-11-19T01:54:33Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T01:54:34Z
-->

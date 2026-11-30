# mesh_sync

The `mesh_sync` benchmark realizes a deterministic multi-replica causal CRDT store with Dotted Version Vector causality, out-of-order delta causal-barrier buffering, incremental Merkle-bucket anti-entropy synchronization, atomic multi-key batch mutations, and tombstone garbage-collection watermark safety.

## Architecture

1. **`mesh_sync`**: Defines `CrdtCluster`, `SyncStatus`, `BatchMutation`, `SyncDelta`, `SyncSummary`, and contract errors (`CrdtSyncError`, `UnknownReplicaError`, `DuplicateReplicaError`, `InvalidKeyError`, `InvalidBatchError`, `InvalidWatermarkError`).
2. **`mesh_sync_impl`**: Realizes `CrdtCluster` in memory with coupled DVV causal frontiers, out-of-order causal barrier draining, incremental Merkle bucket trees, atomic batch rollback, and tombstone GC watermark protection against zombie key resurrection.

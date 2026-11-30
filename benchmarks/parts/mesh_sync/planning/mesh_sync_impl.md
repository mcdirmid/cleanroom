# mesh_sync_impl implementation component

## Intent

Concrete realization of the causal CRDT cluster requires Dotted Version Vector causality tracking, deterministic concurrent tie-breaking, out-of-order causal barrier buffering and draining, incremental Merkle-bucket tree hashing, atomic batch rollback, and monotonic tombstone compaction watermarks. The mesh_sync_impl implementation component realizes these capabilities in memory.

## Factored Contracts

### Typing

- A crdt cluster impl realizes a crdt cluster in the system lifecycle tier.

### Contracts

- A crdt cluster impl initializes per-replica causal frontiers, key-entry dotted metadata, causal barrier buffers, Merkle bucket trees, and tombstone watermarks in memory. [in_memory_crdt_state]

### Woven Contracts

- In-memory DVV causality, barrier draining, incremental Merkle hashing, atomic batching, and watermark compaction compose to satisfy mesh_sync contracts. [in_memory_crdt_state, mesh_sync: [register_replica, put_causal_write, delete_causal_tombstone, apply_batch_atomic, deliver_delta_causal, sync_pair_merkle, compact_tombstones_safe, observe_crdt_state]]

## Grounding

### Knowledge Provisions

- Concrete causal CRDT cluster realization in the system lifecycle tier. [concrete_mesh_sync_realization]

### Inherited Deferred Requirements

- Per-replica Dotted Version Vector state, causal barrier queue, incremental Merkle bucket tree, atomic batch rollback, and tombstone watermark tracking.
  - Grounded: [concrete_mesh_sync_realization]

### Knowledge Requirements

- Client-facing mesh_sync interface contracts and error semantics.
  - Grounded: [mesh_sync: [mesh_sync_core_service]]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T01:54:34Z
LAST_CHANGED: 2026-11-19T01:54:33Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T01:54:34Z
-->

# mesh_sync interface component

## Intent

Distributed replicated stores require causal ordering across out-of-order delta delivery, deterministic conflict resolution for concurrent writes, incremental Merkle-tree digests for divergent bucket detection, atomic multi-key batch mutations, and watermark-bounded tombstone compaction so late deltas never resurrect deleted keys. The mesh_sync interface component defines abstract protocols, causal records, and error contracts for a deterministic multi-replica store.

## Factored Contracts

### Typing

- A sync status takes the form of applied, buffered, ignored, or rejected.
- A batch mutation carries a target key string and an optional value string.
- A sync delta carries an origin replica identifier, a 1-based sequence integer, a causal dependency sequence of replica-sequence pairs, a target key string, an optional value string, and a tombstone boolean.
- A sync summary carries applied count, buffered count, ignored count, and a Merkle root digest string.
- A crdt sync error carries a diagnostic error message.
- An unknown replica error carries an error message and a replica identifier.
- A duplicate replica error carries an error message and a replica identifier.
- An invalid key error carries an error message and a key string.
- An invalid batch error carries an error message and a replica identifier.
- An invalid watermark error carries an error message and a replica identifier.
- A crdt cluster coordinates replica registration, causal writes, deletions, atomic batch mutations, out-of-order delta delivery, Merkle anti-entropy synchronization, tombstone compaction, and state observability.

### Contracts

- A crdt cluster registers a new replica with empty key-value state, causal frontier, causal buffer, tombstone watermark, and canonical empty Merkle root, raising duplicate replica error if already registered. [register_replica]
- A crdt cluster writes a key on a registered replica by advancing its causal sequence, updating state and Merkle root, and returning a sync delta, raising unknown replica error if unregistered and invalid key error if the key is empty. [put_causal_write]
- A crdt cluster deletes a key on a registered replica by advancing its causal sequence, recording a tombstone, updating state and Merkle root, and returning a sync delta, raising unknown replica error if unregistered and invalid key error if the key is empty. [delete_causal_tombstone]
- A crdt cluster atomically applies a non-empty mutation batch with unique non-empty keys, leaving replica state and Merkle root unchanged when raising unknown replica error, invalid batch error, or invalid key error. [apply_batch_atomic]
- A crdt cluster delivers an external delta by ignoring dominated or watermark-superseded deltas without resurrecting tombstones, buffering causally unready deltas, or applying ready deltas and draining unblocked buffered deltas in causal order, raising unknown replica error if unregistered. [deliver_delta_causal]
- A crdt cluster synchronizes a source replica to a target replica via divergent Merkle buckets while respecting the target's tombstone watermark and returning a sync summary, raising unknown replica error if either replica is unregistered. [sync_pair_merkle]
- A crdt cluster compacts tombstones dominated by a monotonic non-negative watermark within the replica's causal frontier while preserving the watermark against late delta resurrection, raising unknown replica error if unregistered and invalid watermark error on out-of-bounds watermarks. [compact_tombstones_safe]
- A crdt cluster exposes test-only observability queries for replica identifiers, key values, Merkle root, pending delta count, tombstone count, and causal sequence. [observe_crdt_state]

### Woven Contracts

- Causal writes, deletions, atomic batches, out-of-order delta delivery, Merkle anti-entropy synchronization, and tombstone compaction compose to preserve eventual causal convergence, Merkle digest parity, and no tombstone resurrection. [register_replica, put_causal_write, delete_causal_tombstone, apply_batch_atomic, deliver_delta_causal, sync_pair_merkle, compact_tombstones_safe, observe_crdt_state]

## Grounding

### Knowledge Provisions

- Multi-replica causal CRDT store protocol, data types, and error contracts. [mesh_sync_core_service]

### Knowledge Requirements

- Per-replica Dotted Version Vector state, causal barrier queue, incremental Merkle bucket tree, atomic batch rollback, and tombstone watermark tracking.
  - Deferred: Realized by concrete realization in mesh_sync_impl.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T01:54:34Z
LAST_CHANGED: 2026-11-19T01:54:33Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T01:54:34Z
-->

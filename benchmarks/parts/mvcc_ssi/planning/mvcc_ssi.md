# mvcc_ssi interface component

## Intent

Concurrent key-value transactions require snapshot isolation combined with serializability conflict detection so overlapping reads and disjoint writes cannot produce write skew. The mvcc_ssi interface component defines abstract protocols, transaction lifecycle states, and error contracts for Multi-Version Concurrency Control and Serializable Snapshot Isolation.

By separating transaction lifecycle management, version visibility, conflict validation, and watermark-based garbage collection into a clean protocol boundary, independent implementations and adversarial property tests can verify serializability invariants without coupling to internal storage layouts.

## Factored Contracts

### Typing

- A transaction state takes the form of active, committed, or aborted.
- An MVCC error carries a diagnostic error message.
- A transaction not found error carries an error message and a transaction identifier.
- A write conflict exception carries an error message, a transaction identifier, and a conflicting key.
- A serialization exception carries an error message and a transaction identifier.
- An invalid watermark error carries an error message and a watermark timestamp.
- A transaction manager coordinates transaction lifecycle, reads, buffered writes, commits, aborts, and garbage collection.

### Contracts

- A transaction manager allocates monotonic positive active transaction identifiers pinned to the current commit timestamp. [begin_tx]
- A transaction manager validates active transactions on read, write, commit, and abort, raising transaction not found error on violation. [require_active_tx]
- A transaction manager returns buffered writes or deletion tombstones first, otherwise the latest committed version at or before the snapshot timestamp, recording read keys. [read_snapshot_or_own_write]
- A transaction manager buffers writes privately without publishing them prior to commit. [buffer_write_privately]
- A transaction manager validates first-committer-wins (raising write conflict exception) and two-edge rw-antidependency cycles (raising serialization exception) without publishing versions or mutating state on operational failure, publishing atomically at a monotonic commit timestamp on success. [commit_atomic_ssi]
- A transaction manager discards buffered writes and marks the transaction aborted on abort. [abort_discard_writes]
- A transaction manager validates non-negative watermarks (raising invalid watermark error) and prunes superseded committed versions strictly older than the latest version visible at the safe watermark bound. [gc_preserve_visible]
- A transaction manager exposes state inspection, active transaction count, and test-only observability queries. [inspect_and_observe]

### Woven Contracts

- Snapshot isolation, buffered writes, conflict validation, and safe garbage collection compose so concurrent transactions either commit serializably or fail cleanly prior to publishing. [begin_tx, require_active_tx, read_snapshot_or_own_write, buffer_write_privately, commit_atomic_ssi, abort_discard_writes, gc_preserve_visible, inspect_and_observe]

## Grounding

### Knowledge Provisions

- MVCC transaction manager protocol, version records, transaction states, and SSI conflict contracts. [mvcc_ssi_core_service]

### Knowledge Requirements

- Multi-version chains, read/write set tracking, and two-edge rw-antidependency conflict detection.
  - Deferred: Realized by concrete realization in mvcc_ssi_impl.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:25Z
LAST_CHANGED: 2026-11-17T15:30:24Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
-->

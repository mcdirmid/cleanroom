# mvcc_ssi_impl implementation component

## Intent

Concrete realization of the MVCC and Serializable Snapshot Isolation transaction manager requires ordered per-key version histories, per-transaction read sets and private write buffers, two-edge rw-antidependency conflict tracking, and active-snapshot-safe garbage collection. The mvcc_ssi_impl implementation component realizes these capabilities in memory.

## Factored Contracts

### Typing

- A version record carries a transaction identifier, a commit timestamp, a key, and an optional value.
- A concrete transaction manager maintains monotonic counters, transaction records, and per-key version chains.

### Contracts

- A concrete transaction manager allocates monotonic transaction identifiers and pins snapshot timestamps on begin. [begin_tx]
- A concrete transaction manager serves reads from private write buffers before scanning committed versions at or below snapshot timestamp. [read_snapshot_or_own_write]
- A concrete transaction manager buffers writes privately without publishing prior to commit. [buffer_write_privately]
- A concrete transaction manager enforces first-committer-wins and two-edge rw-antidependency cycle detection on commit prior to atomic publication. [commit_atomic_ssi]
- A concrete transaction manager discards write buffers on abort. [abort_discard_writes]
- A concrete transaction manager prunes obsolete versions safely during garbage collection. [gc_preserve_visible]

### Woven Contracts

- Transaction state, version histories, and conflict tracking compose to realize serializable snapshot isolation in memory. [begin_tx, read_snapshot_or_own_write, buffer_write_privately, commit_atomic_ssi, abort_discard_writes, gc_preserve_visible]

## Grounding

### Knowledge Provisions

- Concrete MVCC and SSI transaction manager realization in the system lifecycle tier. [concrete_mvcc_ssi_realization]

### Inherited Deferred Requirements

- Multi-version chains, read/write set tracking, and two-edge rw-antidependency conflict detection.
  - Grounded: [concrete_mvcc_ssi_realization]

### Knowledge Requirements

- MVCC transaction manager protocol, version records, transaction states, and SSI conflict contracts.
  - Grounded: [mvcc_ssi: [mvcc_ssi_core_service]]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:25Z
LAST_CHANGED: 2026-11-17T15:30:24Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
-->

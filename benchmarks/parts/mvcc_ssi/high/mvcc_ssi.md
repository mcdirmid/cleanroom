# mvcc_ssi interface component

## Purpose

The mvcc_ssi interface component defines the contract for a Multi-Version Concurrency Control and Serializable Snapshot Isolation key-value transaction manager.

Concurrent transactions reading overlapping keys and writing disjoint keys can violate serializability through write skew even when snapshot isolation prevents dirty reads and write-write conflicts. Defining an explicit interface contract for transaction lifecycle, versioned visibility, conflict detection, and safe garbage collection allows independent implementations and adversarial property tests to verify serializability invariants without coupling to internal storage layouts.

**Out of scope:** Physical disk persistence, network lock managers, and distributed consensus protocols; these are handled by other components.

## Types and Behavior

The component defines an *MVCCError* base contract error with *TransactionNotFoundError* for unknown or already-terminated transaction identifiers and *InvalidWatermarkError* for negative garbage collection watermarks (caller precondition violations), plus operational exceptions *WriteConflictException* for concurrent write-write conflicts and *SerializationException* for serializability violations. A *TransactionState* enumeration distinguishes active, committed, and aborted transactions.

A *TransactionManager* singleton provides:

- Beginning a transaction via *begin*, allocating a unique monotonic *tx_id* and pinning its snapshot to the latest committed state.

- Reading a key via *read*, returning the transaction's own buffered write or deletion tombstone if present, otherwise returning the latest committed value visible at the transaction's snapshot, and raising transaction not found error if the transaction is unknown or not active.

- Writing a key via *write*, buffering a value or none tombstone in the transaction's private write buffer, raising transaction not found error if the transaction is unknown or not active.

- Committing a transaction via *commit*, raising transaction not found error if the transaction is unknown or not active, raising *WriteConflictException* if any key in the write set was committed by another transaction since this transaction began, raising *SerializationException* if committing would violate serializable snapshot isolation (including write-skew cycles) without publishing writes or mutating transaction state on those operational exceptions, or otherwise atomically assigning a new monotonic commit timestamp and publishing all buffered writes.

- Aborting a transaction via *abort*, raising transaction not found error if the transaction is unknown or not active, and discarding buffered writes without publishing them.

- Pruning obsolete versions via *gc* up to a non-negative *watermark* timestamp, raising invalid watermark error if watermark is negative, removing superseded committed versions strictly older than any active transaction snapshot or watermark while preserving the latest visible value per key.

- Inspecting transaction state via *get_transaction_state*, active transaction count via *active_count*, and interface-contract test-only observability queries *snapshot_keys*, *active_tx_ids*, *known_tx_ids*, *has_write_conflict*, and *has_ssi_conflict*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:25Z
LAST_CHANGED: 2026-11-17T07:32:25Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
-->

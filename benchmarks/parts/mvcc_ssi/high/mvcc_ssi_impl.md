# mvcc_ssi_impl implementation component

implements: mvcc_ssi

## Purpose

The mvcc_ssi_impl implementation component realizes the MVCC and Serializable Snapshot Isolation transaction manager in memory.

Implementing snapshot isolation with true serializability requires tracking per-transaction read sets, write sets, incoming and outgoing read-write antidependency conflicts, and ordered committed version chains so concurrent commits detect dangerous structures and garbage collection never reclaims live snapshot data.

**Out of scope:** Physical disk persistence, network lock managers, and distributed consensus protocols; these are handled by other components.

## Types and Behavior

The component defines an internal *VersionRecord* data type recording a transaction identifier, commit timestamp, key, and optional string value where none represents a deletion tombstone.

The *TransactionManagerImpl* singleton realizes TransactionManager using a monotonic timestamp counter, per-key committed version histories ordered by commit timestamp, per-transaction buffered writes and read sets, and transaction status records.

Reads check the transaction's local write buffer first so read-your-own-writes and deletion tombstones take precedence over committed history, then scan committed versions at or below the transaction's snapshot timestamp. Commits first check first-committer-wins against committed versions with commit timestamp strictly greater than the transaction's snapshot timestamp (raising *WriteConflictException* without publishing versions or mutating transaction state), then evaluate two-edge read-write antidependency conflicts against concurrent committed and active transactions to reject write skew with *SerializationException* without publishing any versions or mutating transaction state. Garbage collection computes the safe retention bound as the minimum of watermark and all active transaction snapshot timestamps and retains at least the latest version at or before that bound for every key.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:25Z
LAST_CHANGED: 2026-11-17T07:32:25Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
-->

"""Low-level interface specification for mesh_sync."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Protocol, Sequence, Tuple

from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier


class SyncStatus(Enum):
    """Outcome of delivering a causal SyncDelta to a replica."""

    APPLIED = "applied"
    BUFFERED = "buffered"
    IGNORED = "ignored"
    REJECTED = "rejected"


@data_type
@dataclass(frozen=True)
class BatchMutation:
    """Single key mutation inside an atomic batch (value=None denotes deletion).

    Args:
        key: Non-empty target key identifier.
        value: Value to write, or None to delete the key with a tombstone.
    """

    key: str
    value: Optional[str]


@data_type
@dataclass(frozen=True)
class SyncDelta:
    """Self-contained causal delta emitted by a replica mutation.

    Args:
        origin: Replica identifier that originated this mutation.
        seq: 1-based causal sequence number at origin.
        deps: Causal frontier (replica_id, seq) pairs strictly preceding this delta.
        key: Target key identifier.
        value: Written value, or None when tombstone is True.
        tombstone: True iff this delta represents a key deletion.
    """

    origin: str
    seq: int
    deps: Tuple[Tuple[str, int], ...]
    key: str
    value: Optional[str]
    tombstone: bool


@data_type
@dataclass(frozen=True)
class SyncSummary:
    """Outcome summary of a Merkle-bucket anti-entropy synchronization.

    Args:
        applied: Number of deltas applied to target (including drained buffered deltas).
        buffered: Number of deltas newly placed into target's causal barrier.
        ignored: Number of candidate deltas already dominated or superseded.
        merkle_root: Target replica's canonical Merkle root digest after sync.
    """

    applied: int
    buffered: int
    ignored: int
    merkle_root: str


@data_type
class CrdtSyncError(Exception):
    """Base contract error for mesh_sync."""

    message: str


@data_type
class UnknownReplicaError(CrdtSyncError):
    """Raised when referencing an unregistered replica identifier."""

    replica_id: str


@data_type
class DuplicateReplicaError(CrdtSyncError):
    """Raised when registering a replica identifier that is already registered."""

    replica_id: str


@data_type
class InvalidKeyError(CrdtSyncError):
    """Raised when a key identifier is empty."""

    key: str


@data_type
class InvalidBatchError(CrdtSyncError):
    """Raised when an atomic mutation batch is empty or contains duplicate keys."""

    replica_id: str


@data_type
class InvalidWatermarkError(CrdtSyncError):
    """Raised when a tombstone compaction watermark is negative, regressive, or exceeds causal frontier."""

    replica_id: str


@poly_type
class CrdtCluster(InTier[SystemTier], Protocol):
    """Multi-replica causal CRDT store with Merkle anti-entropy and tombstone compaction.

    INVARIANTS:
    - [slug:mesh_sync.causal_convergence]: Replicas that have applied the same set of causal deltas converge to identical observable key-value state and identical Merkle roots regardless of delivery order.
    - [slug:mesh_sync.no_resurrection]: A delta causally dominated by a replica's active tombstone watermark never resurrects a deleted key.
    """

    @operation
    def register_replica(self, replica_id: str) -> None:
        """Registers a new replica with empty state, frontier, buffer, and watermark.

        Args:
            replica_id: Non-empty unique replica identifier.

        PRECONDITIONS:
        - [slug:mesh_sync.register.unique]: WHEN replica_id is already registered, MUST raise DuplicateReplicaError.

        POSTCONDITIONS:
        - [slug:mesh_sync.register.initial_state]: MUST register replica_id with zero pending deltas, zero tombstones, zero causal sequence, and canonical empty Merkle root.
        """
        ...

    @operation
    def put(self, replica_id: str, key: str, value: str) -> SyncDelta:
        """Writes a key-value pair on replica_id and emits a causal SyncDelta.

        Args:
            replica_id: Registered replica identifier.
            key: Non-empty key identifier.
            value: String value to associate with key.

        Returns:
            Emitted SyncDelta carrying origin, incremented seq, and causal deps.

        PRECONDITIONS:
        - [slug:mesh_sync.put.known_replica]: WHEN replica_id is not registered, MUST raise UnknownReplicaError.
        - [slug:mesh_sync.put.valid_key]: WHEN key is empty, MUST raise InvalidKeyError.

        POSTCONDITIONS:
        - [slug:mesh_sync.put.causal_update]: MUST advance causal_seq(replica_id, replica_id) by 1, update get(replica_id, key) to value, update merkle_root(replica_id), and return the emitted SyncDelta.
        """
        ...

    @operation
    def delete(self, replica_id: str, key: str) -> SyncDelta:
        """Deletes key on replica_id by recording a causal tombstone and emits a SyncDelta.

        Args:
            replica_id: Registered replica identifier.
            key: Non-empty key identifier.

        Returns:
            Emitted tombstone SyncDelta.

        PRECONDITIONS:
        - [slug:mesh_sync.delete.known_replica]: WHEN replica_id is not registered, MUST raise UnknownReplicaError.
        - [slug:mesh_sync.delete.valid_key]: WHEN key is empty, MUST raise InvalidKeyError.

        POSTCONDITIONS:
        - [slug:mesh_sync.delete.tombstone]: MUST advance causal_seq(replica_id, replica_id) by 1, clear get(replica_id, key) to None, record a tombstone, update merkle_root(replica_id), and return a tombstone SyncDelta.
        """
        ...

    @operation
    def apply_batch(
        self, replica_id: str, mutations: Sequence[BatchMutation]
    ) -> Sequence[SyncDelta]:
        """Atomically applies a non-empty sequence of unique-key mutations on replica_id.

        Args:
            replica_id: Registered replica identifier.
            mutations: Non-empty sequence of BatchMutation items with distinct non-empty keys.

        Returns:
            Sequence of emitted SyncDelta records in mutation order.

        PRECONDITIONS:
        - [slug:mesh_sync.batch.known_replica]: WHEN replica_id is not registered, MUST raise UnknownReplicaError.
        - [slug:mesh_sync.batch.valid_batch]: WHEN mutations is empty or contains duplicate keys, MUST raise InvalidBatchError leaving state and merkle_root unchanged.
        - [slug:mesh_sync.batch.valid_keys]: WHEN any mutation has an empty key, MUST raise InvalidKeyError leaving state and merkle_root unchanged.

        POSTCONDITIONS:
        - [slug:mesh_sync.batch.atomic_apply]: MUST apply every mutation atomically in order, advance causal_seq(replica_id, replica_id) by len(mutations), update merkle_root(replica_id), and return len(mutations) SyncDeltas.
        """
        ...

    @operation
    def deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus:
        """Delivers an external SyncDelta to replica_id, enforcing causal barrier ordering and watermark safety.

        Args:
            replica_id: Registered receiving replica identifier.
            delta: Causal SyncDelta to deliver.

        Returns:
            SyncStatus indicating APPLIED, BUFFERED, or IGNORED.

        PRECONDITIONS:
        - [slug:mesh_sync.deliver.known_replica]: WHEN replica_id is not registered, MUST raise UnknownReplicaError.

        POSTCONDITIONS:
        - [slug:mesh_sync.deliver.causal_or_buffer]: WHEN delta is already dominated by replica_id's causal frontier or tombstone watermark, MUST return IGNORED without resurrecting deleted keys; WHEN any causal dependency in delta.deps exceeds replica_id's causal frontier, MUST buffer delta in the causal barrier and return BUFFERED; OTHERWISE MUST apply delta, drain any newly unblocked buffered deltas in causal order, update merkle_root(replica_id), and return APPLIED.
        """
        ...

    @operation
    def sync_pair(self, source_id: str, target_id: str) -> SyncSummary:
        """Synchronizes missing causal state from source_id to target_id using Merkle bucket comparison.

        Args:
            source_id: Registered source replica identifier.
            target_id: Registered target replica identifier.

        Returns:
            SyncSummary with applied, buffered, ignored counts and target merkle_root.

        PRECONDITIONS:
        - [slug:mesh_sync.sync.known_replicas]: WHEN source_id or target_id is not registered, MUST raise UnknownReplicaError.

        POSTCONDITIONS:
        - [slug:mesh_sync.sync.merkle_anti_entropy]: WHEN source_id equals target_id, MUST return zero counts and target's current merkle_root; OTHERWISE MUST transfer missing causal state from divergent Merkle buckets without resurrecting keys dominated by target_id's tombstone watermark and return SyncSummary with target_id's updated merkle_root.
        """
        ...

    @operation
    def compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        """Advances tombstone GC watermark and prunes tombstones causally dominated by watermark.

        Args:
            replica_id: Registered replica identifier.
            watermark: Sequence of (actor_id, seq) pairs bounding compacted history.

        Returns:
            Count of tombstones pruned by this compaction call.

        PRECONDITIONS:
        - [slug:mesh_sync.compact.known_replica]: WHEN replica_id is not registered, MUST raise UnknownReplicaError.
        - [slug:mesh_sync.compact.valid_watermark]: WHEN any watermark entry has seq < 0, regresses below replica_id's active watermark, or exceeds causal_seq(replica_id, actor_id), MUST raise InvalidWatermarkError leaving state unchanged.

        POSTCONDITIONS:
        - [slug:mesh_sync.compact.prune]: MUST advance replica_id's active tombstone watermark, prune all tombstones whose causal dot is <= watermark, preserve active live values, and return the count of pruned tombstones.
        """
        ...

    @test_only
    @operation
    def replica_ids(self) -> Sequence[str]:
        """Returns all registered replica identifiers in sorted order."""
        ...

    @test_only
    @operation
    def get(self, replica_id: str, key: str) -> Optional[str]:
        """Returns the current live value of key on replica_id, or None if absent/tombstoned."""
        ...

    @test_only
    @operation
    def merkle_root(self, replica_id: str) -> str:
        """Returns the canonical Merkle root digest of replica_id's live and tombstoned state."""
        ...

    @test_only
    @operation
    def pending_delta_count(self, replica_id: str) -> int:
        """Returns the number of deltas currently waiting in replica_id's causal barrier."""
        ...

    @test_only
    @operation
    def tombstone_count(self, replica_id: str) -> int:
        """Returns the number of active uncompacted tombstones on replica_id."""
        ...

    @test_only
    @operation
    def causal_seq(self, replica_id: str, actor_id: str) -> int:
        """Returns the highest contiguous causal sequence of actor_id observed by replica_id."""
        ...

    @test_only
    @operation
    def watermark_seq(self, replica_id: str, actor_id: str) -> int:
        """Returns replica_id's active tombstone compaction watermark sequence for actor_id."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T01:54:34Z
# LAST_CHANGED: 2026-11-19T01:54:34Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-19T01:54:34Z
# --- END AUTOFAB METADATA ---

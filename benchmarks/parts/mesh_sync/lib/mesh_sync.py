"""Interface definitions for mesh_sync."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Sequence, Tuple

from support.lib.framework import operation, poly_type
from support.lib.lifecycle import InTier, SystemTier


class SyncStatus(Enum):
    """Outcome of delivering a causal SyncDelta to a replica."""

    APPLIED = "applied"
    BUFFERED = "buffered"
    IGNORED = "ignored"
    REJECTED = "rejected"


@dataclass(frozen=True)
class BatchMutation:
    """Single key mutation inside an atomic batch."""

    key: str
    value: Optional[str]


@dataclass(frozen=True)
class SyncDelta:
    """Self-contained causal delta emitted by a replica mutation."""

    origin: str
    seq: int
    deps: Tuple[Tuple[str, int], ...]
    key: str
    value: Optional[str]
    tombstone: bool


@dataclass(frozen=True)
class SyncSummary:
    """Outcome summary of a Merkle-bucket anti-entropy synchronization."""

    applied: int
    buffered: int
    ignored: int
    merkle_root: str


class CrdtSyncError(Exception):
    """Base contract error for mesh_sync."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class UnknownReplicaError(CrdtSyncError):
    """Raised when referencing an unregistered replica identifier."""

    def __init__(self, replica_id: str, message: Optional[str] = None) -> None:
        super().__init__(message or f"unknown replica '{replica_id}'")
        self.replica_id = replica_id


class DuplicateReplicaError(CrdtSyncError):
    """Raised when registering a replica identifier that is already registered."""

    def __init__(self, replica_id: str, message: Optional[str] = None) -> None:
        super().__init__(message or f"duplicate replica '{replica_id}'")
        self.replica_id = replica_id


class InvalidKeyError(CrdtSyncError):
    """Raised when a key identifier is empty."""

    def __init__(self, key: str, message: Optional[str] = None) -> None:
        super().__init__(message or f"invalid empty key '{key}'")
        self.key = key


class InvalidBatchError(CrdtSyncError):
    """Raised when an atomic mutation batch is empty or contains duplicate keys."""

    def __init__(self, replica_id: str, message: Optional[str] = None) -> None:
        super().__init__(message or f"invalid mutation batch for '{replica_id}'")
        self.replica_id = replica_id


class InvalidWatermarkError(CrdtSyncError):
    """Raised when a tombstone compaction watermark is out of bounds."""

    def __init__(self, replica_id: str, message: Optional[str] = None) -> None:
        super().__init__(message or f"invalid compaction watermark for '{replica_id}'")
        self.replica_id = replica_id


@poly_type
class CrdtCluster(InTier[SystemTier]):
    """Multi-replica causal CRDT store with Merkle anti-entropy and tombstone compaction."""

    @operation
    def register_replica(self, replica_id: str) -> None: ...

    @operation
    def put(self, replica_id: str, key: str, value: str) -> SyncDelta: ...

    @operation
    def delete(self, replica_id: str, key: str) -> SyncDelta: ...

    @operation
    def apply_batch(
        self, replica_id: str, mutations: Sequence[BatchMutation]
    ) -> Sequence[SyncDelta]: ...

    @operation
    def deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus: ...

    @operation
    def sync_pair(self, source_id: str, target_id: str) -> SyncSummary: ...

    @operation
    def compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int: ...

    def replica_ids(self) -> Sequence[str]: ...

    def get(self, replica_id: str, key: str) -> Optional[str]: ...

    def merkle_root(self, replica_id: str) -> str: ...

    def pending_delta_count(self, replica_id: str) -> int: ...

    def tombstone_count(self, replica_id: str) -> int: ...

    def causal_seq(self, replica_id: str, actor_id: str) -> int: ...

    def watermark_seq(self, replica_id: str, actor_id: str) -> int: ...

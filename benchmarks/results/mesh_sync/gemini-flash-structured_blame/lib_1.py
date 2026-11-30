# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_015700_gemini-flash_mesh_sync
# Timestamp: 2026-11-19T01:57:00.192344+00:00
# Benchmark Task: mesh_sync
# Model: gemini-flash (Tier 3)
# Methodology: autofab
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 448,279
#   Cached Inbound Tokens:   3,570,714
#   Outbound Tokens:         113,786
#   Total Tokens:            4,132,779
#   Financial Cost ($USD):   $1.7936
#   Wall Clock Duration:     849.79s
#   Step Latencies (s):      []
#   Role Execution Rounds:   coverage: 3, lib: 2, qa: 3, test: 2, test_spec_qa: 2 (Total: 12)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       17
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: mesh_sync.py ===
"""Library interface specification for mesh_sync."""

from __future__ import annotations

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
    """Single key mutation inside an atomic batch (value=None denotes deletion)."""

    key: str
    value: Optional[str]


@data_type
@dataclass(frozen=True)
class SyncDelta:
    """Self-contained causal delta emitted by a replica mutation."""

    origin: str
    seq: int
    deps: Tuple[Tuple[str, int], ...]
    key: str
    value: Optional[str]
    tombstone: bool


@data_type
@dataclass(frozen=True)
class SyncSummary:
    """Outcome summary of a Merkle-bucket anti-entropy synchronization."""

    applied: int
    buffered: int
    ignored: int
    merkle_root: str


@data_type
@dataclass
class CrdtSyncError(Exception):
    """Base contract error for mesh_sync."""

    message: str

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


@data_type
@dataclass
class UnknownReplicaError(CrdtSyncError):
    """Raised when referencing an unregistered replica identifier."""

    replica_id: str


@data_type
@dataclass
class DuplicateReplicaError(CrdtSyncError):
    """Raised when registering a replica identifier that is already registered."""

    replica_id: str


@data_type
@dataclass
class InvalidKeyError(CrdtSyncError):
    """Raised when a key identifier is empty."""

    key: str


@data_type
@dataclass
class InvalidBatchError(CrdtSyncError):
    """Raised when an atomic mutation batch is empty or contains duplicate keys."""

    replica_id: str


@data_type
@dataclass
class InvalidWatermarkError(CrdtSyncError):
    """Raised when a tombstone compaction watermark is negative, regresses, or exceeds causal frontier."""

    replica_id: str


@poly_type
class CrdtCluster(InTier[SystemTier], Protocol):
    """Multi-replica causal CRDT store with Merkle anti-entropy and tombstone compaction."""

    @operation
    def register_replica(self, replica_id: str) -> None:
        """Registers a new replica with empty state, frontier, buffer, and watermark."""
        ...

    @operation
    def put(self, replica_id: str, key: str, value: str) -> SyncDelta:
        """Writes a key-value pair on replica_id and emits a causal SyncDelta."""
        ...

    @operation
    def delete(self, replica_id: str, key: str) -> SyncDelta:
        """Deletes key on replica_id by recording a causal tombstone and emits a SyncDelta."""
        ...

    @operation
    def apply_batch(
        self, replica_id: str, mutations: Sequence[BatchMutation]
    ) -> Sequence[SyncDelta]:
        """Atomically applies a non-empty sequence of unique-key mutations on replica_id."""
        ...

    @operation
    def deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus:
        """Delivers an external SyncDelta to replica_id, enforcing causal barrier ordering and watermark safety."""
        ...

    @operation
    def sync_pair(self, source_id: str, target_id: str) -> SyncSummary:
        """Synchronizes missing causal state from source_id to target_id using Merkle bucket comparison."""
        ...

    @operation
    def compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        """Advances tombstone GC watermark and prunes tombstones causally dominated by watermark."""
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

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T01:57:40Z
# LAST_CHANGED: 2026-11-19T02:06:14Z
# CHANGES:
# - [2026-11-19T02:06:14Z] [kind:new] [Lines: 1-2, 5-7, 9-186] [Scope: SyncStatus,BatchMutation,SyncDelta,SyncSummary,CrdtSyncError,CrdtCluster] Delta: Implement mesh_sync interface module with SyncStatus, frozen data types, non-frozen exception dataclasses, and CrdtCluster protocol. | Why: Formalize low/mesh_sync.pyi contracts and types in lib/mesh_sync.py.
# --- END AUTOFAB METADATA ---


# === File: mesh_sync_impl.py ===
"""In-memory realization of CrdtCluster with DVV causality, barrier draining, Merkle buckets, and tombstone GC."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import InTier, SystemTier, singleton, system

from . import mesh_sync


_NUM_BUCKETS = 64


@dataclass(frozen=True)
class _CausalEntry:
    """Single causally maximal key entry tracked by DVV state."""

    origin: str
    seq: int
    value: Optional[str]
    tombstone: bool
    vv: Tuple[Tuple[str, int], ...]


class _ReplicaState:
    """Mutable per-replica CRDT, causal barrier, watermark, and Merkle tree state."""

    def __init__(self) -> None:
        self.frontier: Dict[str, int] = {}
        self.observed_dots: Dict[str, Set[int]] = {}
        self.watermark: Dict[str, int] = {}
        self.pending: Dict[Tuple[str, int], mesh_sync.SyncDelta] = {}
        self.key_entries: Dict[str, List[_CausalEntry]] = {}
        self.key_winners: Dict[str, _CausalEntry] = {}
        self.bucket_keys: List[Set[str]] = [set() for _ in range(_NUM_BUCKETS)]
        self.merkle_tree: List[str] = [""] * (2 * _NUM_BUCKETS)
        self.delta_history: Dict[Tuple[str, int], mesh_sync.SyncDelta] = {}
        self.dot_vv: Dict[Tuple[str, int], Dict[str, int]] = {}


def _bucket_for_key(key: str) -> int:
    """Maps a key deterministically to a leaf Merkle bucket index."""
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % _NUM_BUCKETS


def _hash_text(payload: str) -> str:
    """Returns canonical SHA-256 hex digest for payload."""
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _recompute_bucket(replica: _ReplicaState, bucket: int) -> None:
    """Recomputes leaf bucket digest and propagates hashes up to the Merkle root."""
    sorted_keys = sorted(replica.bucket_keys[bucket])
    records = []
    for k in sorted_keys:
        entries = sorted(
            replica.key_entries[k], key=lambda item: (item.origin, item.seq)
        )
        records.append(
            [
                k,
                [
                    [item.origin, item.seq, item.tombstone, item.value]
                    for item in entries
                ],
            ]
        )
    payload = json.dumps([bucket, records], separators=(",", ":"))
    replica.merkle_tree[_NUM_BUCKETS + bucket] = _hash_text(payload)
    idx = (_NUM_BUCKETS + bucket) // 2
    while idx >= 1:
        left = replica.merkle_tree[2 * idx]
        right = replica.merkle_tree[2 * idx + 1]
        replica.merkle_tree[idx] = _hash_text(f"{left}:{right}")
        idx //= 2


def _init_merkle_tree(replica: _ReplicaState) -> None:
    """Initializes all leaf and internal Merkle tree nodes for an empty replica."""
    for bucket in range(_NUM_BUCKETS):
        payload = json.dumps([bucket, []], separators=(",", ":"))
        replica.merkle_tree[_NUM_BUCKETS + bucket] = _hash_text(payload)
    for idx in range(_NUM_BUCKETS - 1, 0, -1):
        left = replica.merkle_tree[2 * idx]
        right = replica.merkle_tree[2 * idx + 1]
        replica.merkle_tree[idx] = _hash_text(f"{left}:{right}")


def _entry_dominates(a: _CausalEntry, b: _CausalEntry) -> bool:
    """Returns True iff causal entry a strictly dominates causal entry b."""
    a_vv = dict(a.vv)
    return a_vv.get(b.origin, 0) >= b.seq and (a.origin, a.seq) != (b.origin, b.seq)


def _pick_winner(entries: Sequence[_CausalEntry]) -> _CausalEntry:
    """Selects deterministic winner among concurrent causally maximal entries."""
    return max(entries, key=lambda item: (item.seq, item.origin))


@singleton
class CrdtClusterImpl(mesh_sync.CrdtCluster, InTier[SystemTier]):
    """In-memory realization of CrdtCluster with DVV causality, barrier draining, Merkle buckets, and tombstone GC."""

    tier = system

    def __init__(self) -> None:
        self._replicas: Dict[str, _ReplicaState] = {}

    def _require_replica(self, replica_id: str) -> _ReplicaState:
        """Returns registered replica state or raises UnknownReplicaError."""
        replica = self._replicas.get(replica_id)
        if replica is None:
            raise mesh_sync.UnknownReplicaError(
                message=f"Unknown replica '{replica_id}'",
                replica_id=replica_id,
            )
        return replica

    def _current_deps(self, replica: _ReplicaState) -> Tuple[Tuple[str, int], ...]:
        """Returns sorted non-zero causal frontier pairs for replica."""
        return tuple(
            sorted((actor, seq) for actor, seq in replica.frontier.items() if seq > 0)
        )

    def _apply_delta_to_replica(
        self, replica: _ReplicaState, delta: mesh_sync.SyncDelta
    ) -> int:
        """Applies a causally ready delta to replica and returns affected Merkle bucket."""
        eff_vv: Dict[str, int] = {delta.origin: delta.seq}
        for dep_actor, dep_seq in delta.deps:
            eff_vv[dep_actor] = max(eff_vv.get(dep_actor, 0), dep_seq)
            parent_vv = replica.dot_vv.get((dep_actor, dep_seq), {})
            for actor, seq in parent_vv.items():
                eff_vv[actor] = max(eff_vv.get(actor, 0), seq)

        dot = (delta.origin, delta.seq)
        replica.dot_vv[dot] = eff_vv
        replica.delta_history[dot] = delta

        observed = replica.observed_dots.setdefault(delta.origin, set())
        observed.add(delta.seq)
        cur_frontier = replica.frontier.get(delta.origin, 0)
        while cur_frontier + 1 in observed:
            cur_frontier += 1
        replica.frontier[delta.origin] = cur_frontier

        candidate = _CausalEntry(
            origin=delta.origin,
            seq=delta.seq,
            value=delta.value,
            tombstone=delta.tombstone,
            vv=tuple(sorted(eff_vv.items())),
        )
        existing = replica.key_entries.get(delta.key, [])
        if not any(_entry_dominates(item, candidate) for item in existing):
            surviving = [
                item for item in existing if not _entry_dominates(candidate, item)
            ]
            surviving.append(candidate)
            replica.key_entries[delta.key] = surviving
            replica.key_winners[delta.key] = _pick_winner(surviving)

        bucket = _bucket_for_key(delta.key)
        replica.bucket_keys[bucket].add(delta.key)
        return bucket

    def _emit_local_mutation(
        self, replica_id: str, replica: _ReplicaState, key: str, value: Optional[str], tombstone: bool
    ) -> Tuple[mesh_sync.SyncDelta, int]:
        """Constructs and applies a local mutation delta, returning the delta and affected bucket."""
        deps = self._current_deps(replica)
        next_seq = replica.frontier.get(replica_id, 0) + 1
        delta = mesh_sync.SyncDelta(
            origin=replica_id,
            seq=next_seq,
            deps=deps,
            key=key,
            value=value,
            tombstone=tombstone,
        )
        bucket = self._apply_delta_to_replica(replica, delta)
        return delta, bucket

    def _is_dominated(self, replica: _ReplicaState, delta: mesh_sync.SyncDelta) -> bool:
        """Returns True iff delta is already covered by replica's frontier, watermark, or applied dots."""
        dominated_seq = max(
            replica.frontier.get(delta.origin, 0),
            replica.watermark.get(delta.origin, 0),
        )
        if delta.seq <= dominated_seq:
            return True
        return delta.seq in replica.observed_dots.get(delta.origin, ())

    def _deps_satisfied(self, replica: _ReplicaState, delta: mesh_sync.SyncDelta) -> bool:
        """Returns True iff all causal dependencies of delta are within replica's frontier."""
        return all(
            dep_seq <= replica.frontier.get(dep_actor, 0)
            for dep_actor, dep_seq in delta.deps
        )

    def _deliver_with_count(
        self, replica: _ReplicaState, delta: mesh_sync.SyncDelta
    ) -> Tuple[mesh_sync.SyncStatus, int]:
        """Delivers delta and drains unblocked barrier deltas, returning (status, applied_count)."""
        if self._is_dominated(replica, delta):
            return mesh_sync.SyncStatus.IGNORED, 0

        if not self._deps_satisfied(replica, delta):
            replica.pending[(delta.origin, delta.seq)] = delta
            return mesh_sync.SyncStatus.BUFFERED, 0

        dirty_buckets: Set[int] = {self._apply_delta_to_replica(replica, delta)}
        applied_count = 1

        # Drain any pending deltas whose causal dependencies are now satisfied.
        while True:
            ready = [
                item
                for item in replica.pending.values()
                if self._deps_satisfied(replica, item)
            ]
            if not ready:
                break
            ready.sort(key=lambda item: (item.seq, item.origin))
            for item in ready:
                replica.pending.pop((item.origin, item.seq), None)
                dirty_buckets.add(self._apply_delta_to_replica(replica, item))
                applied_count += 1

        for bucket in sorted(dirty_buckets):
            _recompute_bucket(replica, bucket)

        return mesh_sync.SyncStatus.APPLIED, applied_count

    @override
    @operation
    def register_replica(self, replica_id: str) -> None:
        """Registers a new replica with empty state, frontier, buffer, and watermark."""
        if replica_id in self._replicas:
            raise mesh_sync.DuplicateReplicaError(
                message=f"Replica '{replica_id}' is already registered",
                replica_id=replica_id,
            )
        replica = _ReplicaState()
        _init_merkle_tree(replica)
        self._replicas[replica_id] = replica

    @override
    @operation
    def put(self, replica_id: str, key: str, value: str) -> mesh_sync.SyncDelta:
        """Writes a key-value pair on replica_id and emits a causal SyncDelta."""
        replica = self._require_replica(replica_id)
        if not key:
            raise mesh_sync.InvalidKeyError(
                message="Key must be non-empty",
                key=key,
            )
        delta, bucket = self._emit_local_mutation(
            replica_id, replica, key, value, tombstone=False
        )
        _recompute_bucket(replica, bucket)
        return delta

    @override
    @operation
    def delete(self, replica_id: str, key: str) -> mesh_sync.SyncDelta:
        """Deletes key on replica_id by recording a causal tombstone and emits a SyncDelta."""
        replica = self._require_replica(replica_id)
        if not key:
            raise mesh_sync.InvalidKeyError(
                message="Key must be non-empty",
                key=key,
            )
        delta, bucket = self._emit_local_mutation(
            replica_id, replica, key, None, tombstone=True
        )
        _recompute_bucket(replica, bucket)
        return delta

    @override
    @operation
    def apply_batch(
        self, replica_id: str, mutations: Sequence[mesh_sync.BatchMutation]
    ) -> Sequence[mesh_sync.SyncDelta]:
        """Atomically applies a non-empty sequence of unique-key mutations on replica_id."""
        replica = self._require_replica(replica_id)
        if not mutations:
            raise mesh_sync.InvalidBatchError(
                message=f"Batch must be non-empty for replica '{replica_id}'",
                replica_id=replica_id,
            )
        seen_keys: Set[str] = set()
        for mutation in mutations:
            if not mutation.key:
                raise mesh_sync.InvalidKeyError(
                    message="Batch mutation key must be non-empty",
                    key=mutation.key,
                )
            if mutation.key in seen_keys:
                raise mesh_sync.InvalidBatchError(
                    message=f"Duplicate key '{mutation.key}' in batch for replica '{replica_id}'",
                    replica_id=replica_id,
                )
            seen_keys.add(mutation.key)

        emitted: List[mesh_sync.SyncDelta] = []
        dirty_buckets: Set[int] = set()
        for mutation in mutations:
            delta, bucket = self._emit_local_mutation(
                replica_id,
                replica,
                mutation.key,
                mutation.value,
                tombstone=mutation.value is None,
            )
            emitted.append(delta)
            dirty_buckets.add(bucket)

        for bucket in sorted(dirty_buckets):
            _recompute_bucket(replica, bucket)

        return emitted

    @override
    @operation
    def deliver_delta(
        self, replica_id: str, delta: mesh_sync.SyncDelta
    ) -> mesh_sync.SyncStatus:
        """Delivers an external SyncDelta to replica_id, enforcing causal barrier ordering and watermark safety."""
        replica = self._require_replica(replica_id)
        status, _ = self._deliver_with_count(replica, delta)
        return status

    @override
    @operation
    def sync_pair(
        self, source_id: str, target_id: str
    ) -> mesh_sync.SyncSummary:
        """Synchronizes missing causal state from source_id to target_id using Merkle bucket comparison."""
        source = self._require_replica(source_id)
        target = self._require_replica(target_id)
        if source_id == target_id:
            return mesh_sync.SyncSummary(
                applied=0,
                buffered=0,
                ignored=0,
                merkle_root=target.merkle_tree[1],
            )

        # Find divergent leaf buckets via hierarchical Merkle tree comparison.
        divergent_buckets: Set[int] = set()
        stack: List[int] = [1]
        while stack:
            node = stack.pop()
            if source.merkle_tree[node] == target.merkle_tree[node]:
                continue
            if node >= _NUM_BUCKETS:
                divergent_buckets.add(node - _NUM_BUCKETS)
            else:
                stack.append(2 * node)
                stack.append(2 * node + 1)

        if not divergent_buckets:
            return mesh_sync.SyncSummary(
                applied=0,
                buffered=0,
                ignored=0,
                merkle_root=target.merkle_tree[1],
            )

        # Gather candidate deltas from divergent buckets plus missing causal ancestors.
        selected: Dict[Tuple[str, int], mesh_sync.SyncDelta] = {}
        dep_queue: List[Tuple[str, int]] = []
        for dot, delta in source.delta_history.items():
            if _bucket_for_key(delta.key) in divergent_buckets:
                selected[dot] = delta
                dep_queue.extend(delta.deps)

        while dep_queue:
            dep_dot = dep_queue.pop()
            if dep_dot in selected:
                continue
            dep_actor, dep_seq = dep_dot
            if dep_seq <= target.frontier.get(dep_actor, 0):
                continue
            dep_delta = source.delta_history[dep_dot]
            selected[dep_dot] = dep_delta
            dep_queue.extend(dep_delta.deps)

        # Order selected deltas topologically by causal dependencies.
        ordered: List[mesh_sync.SyncDelta] = []
        visited: Set[Tuple[str, int]] = set()

        def _visit(dot: Tuple[str, int]) -> None:
            if dot in visited:
                return
            visited.add(dot)
            delta = selected[dot]
            for dep in sorted(delta.deps):
                if dep in selected:
                    _visit(dep)
            ordered.append(delta)

        for dot in sorted(selected.keys(), key=lambda d: (d[1], d[0])):
            _visit(dot)

        applied = 0
        ignored = 0
        for delta in ordered:
            status, count = self._deliver_with_count(target, delta)
            if status == mesh_sync.SyncStatus.APPLIED:
                applied += count
            else:
                ignored += 1

        return mesh_sync.SyncSummary(
            applied=applied,
            buffered=0,
            ignored=ignored,
            merkle_root=target.merkle_tree[1],
        )

    @override
    @operation
    def compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        """Advances tombstone GC watermark and prunes tombstones causally dominated by watermark."""
        replica = self._require_replica(replica_id)
        proposed = dict(replica.watermark)
        for actor_id, seq in watermark:
            if seq < 0:
                raise mesh_sync.InvalidWatermarkError(
                    message=f"Negative watermark seq {seq} for actor '{actor_id}'",
                    replica_id=replica_id,
                )
            if seq < proposed.get(actor_id, 0):
                raise mesh_sync.InvalidWatermarkError(
                    message=f"Watermark regression for actor '{actor_id}' on replica '{replica_id}'",
                    replica_id=replica_id,
                )
            if seq > replica.frontier.get(actor_id, 0):
                raise mesh_sync.InvalidWatermarkError(
                    message=f"Watermark seq {seq} exceeds causal frontier for actor '{actor_id}'",
                    replica_id=replica_id,
                )
            proposed[actor_id] = seq

        replica.watermark = proposed
        pruned = 0
        dirty_buckets: Set[int] = set()

        for key in list(replica.key_winners.keys()):
            winner = replica.key_winners[key]
            if winner.tombstone and winner.seq <= proposed.get(winner.origin, 0):
                del replica.key_winners[key]
                del replica.key_entries[key]
                bucket = _bucket_for_key(key)
                replica.bucket_keys[bucket].discard(key)
                dirty_buckets.add(bucket)
                pruned += 1

        for bucket in sorted(dirty_buckets):
            _recompute_bucket(replica, bucket)

        return pruned

    @override
    @test_only
    @operation
    def replica_ids(self) -> Sequence[str]:
        """Returns all registered replica identifiers in sorted order."""
        return sorted(self._replicas.keys())

    @override
    @test_only
    @operation
    def get(self, replica_id: str, key: str) -> Optional[str]:
        """Returns the current live value of key on replica_id, or None if absent/tombstoned."""
        replica = self._require_replica(replica_id)
        winner = replica.key_winners.get(key)
        if winner is None or winner.tombstone:
            return None
        return winner.value

    @override
    @test_only
    @operation
    def merkle_root(self, replica_id: str) -> str:
        """Returns the canonical Merkle root digest of replica_id's live and tombstoned state."""
        replica = self._require_replica(replica_id)
        return replica.merkle_tree[1]

    @override
    @test_only
    @operation
    def pending_delta_count(self, replica_id: str) -> int:
        """Returns the number of deltas currently waiting in replica_id's causal barrier."""
        replica = self._require_replica(replica_id)
        return len(replica.pending)

    @override
    @test_only
    @operation
    def tombstone_count(self, replica_id: str) -> int:
        """Returns the number of active uncompacted tombstones on replica_id."""
        replica = self._require_replica(replica_id)
        return sum(1 for entry in replica.key_winners.values() if entry.tombstone)

    @override
    @test_only
    @operation
    def causal_seq(self, replica_id: str, actor_id: str) -> int:
        """Returns the highest contiguous causal sequence of actor_id observed by replica_id."""
        replica = self._require_replica(replica_id)
        return replica.frontier.get(actor_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:11:01Z
# LAST_CHANGED: 2026-11-19T02:09:23Z
# CHANGES:
# - [2026-11-19T02:06:21Z] [kind:new] [Lines: 1-2, 4-12, 14-104, 108-109, 113-191, 197-242, 244-255, 257-271, 273-476, 478-483, 485-494, 496-502, 504-510, 512-518, 520-522] [Scope: CrdtClusterImpl] Delta: Implement CrdtClusterImpl with DVV causality, barrier draining, 64-bucket hierarchical Merkle tree, and monotonic tombstone GC. | Why: Realize CrdtCluster contracts and grounding from low/mesh_sync.pyi and low/mesh_sync_impl.pyi.
# - [2026-11-19T02:09:23Z] [kind:fix] [Lines: 192-196] [Scope: CrdtClusterImpl._is_dominated] Delta: Restructure CrdtClusterImpl._is_dominated to combine frontier and watermark bounds via max(), eliminating the unreachable post-frontier watermark branch. | Why: Resolve coverage feedback on unreachable watermark check while preserving watermark dominance guard.
# COVERAGE_AUDIT: 2026-11-19T02:11:01Z
# QA_AUDIT: 2026-11-19T02:10:39Z
# --- END AUTOFAB METADATA ---

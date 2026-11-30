# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_022418_gemini-flash_mesh_sync_pretense
# Timestamp: 2026-11-19T02:24:18.702156+00:00
# Benchmark Task: mesh_sync
# Model: gemini-flash (Tier 3)
# Methodology: pretense
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,754,398
#   Cached Inbound Tokens:   17,383,580
#   Outbound Tokens:         321,290
#   Total Tokens:            19,459,268
#   Financial Cost ($USD):   $6.3450
#   Wall Clock Duration:     1833.14s
#   Step Latencies (s):      []
#   Role Execution Rounds:   lib: 5, pretense:implementation: 5, pretense:interface: 2, pretense_coverage: 3, pretense_qa: 9, pretense_spec_qa: 6 (Total: 30)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       3
#   Unit Tests Failed:       0
#   Line Coverage:           100.0%
#   Branch Coverage:         100.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: mesh_sync.py ===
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
    """Raised when a tombstone compaction watermark is negative, regressive, or exceeds causal frontier."""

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

    @test_only
    @operation
    def watermark_seq(self, replica_id: str, actor_id: str) -> int:
        """Returns replica_id's active tombstone compaction watermark sequence for actor_id."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:25:01Z
# LAST_CHANGED: 2026-11-19T02:29:23Z
# CHANGES:
# - [2026-11-19T02:29:23Z] [kind:new] [Lines: 3-5, 7-190] Delta: Implement mesh_sync interface types, error classes, and CrdtCluster protocol including watermark_seq. | Why: Satisfy low/mesh_sync.pyi interface specification.
# --- END AUTOFAB METADATA ---


# === File: mesh_sync_impl.py ===
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from support.lib.framework import operation, override, test_only, unreachable
from support.lib.lifecycle import InTier, SystemTier, singleton

from . import mesh_sync

_NUM_BUCKETS = 16


def _bucket_for_key(key: str) -> int:
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") & (_NUM_BUCKETS - 1)


def _winning_delta(versions: Sequence[mesh_sync.SyncDelta]) -> mesh_sync.SyncDelta:
    return max(
        versions,
        key=lambda d: (
            d.seq,
            d.origin,
            1 if d.tombstone else 0,
            d.value if d.value is not None else "",
        ),
    )


def _hash_leaf_bucket(
    bucket_idx: int,
    entries: Dict[str, List[mesh_sync.SyncDelta]],
    bucket_keys: Set[str],
) -> str:
    h = hashlib.sha256()
    h.update(f"bucket:{bucket_idx}:".encode("utf-8"))
    for key in sorted(bucket_keys):
        winner = _winning_delta(entries[key])
        key_bytes = key.encode("utf-8")
        origin_bytes = winner.origin.encode("utf-8")
        h.update(len(key_bytes).to_bytes(4, "big"))
        h.update(key_bytes)
        h.update(len(origin_bytes).to_bytes(4, "big"))
        h.update(origin_bytes)
        h.update(winner.seq.to_bytes(8, "big"))
        if winner.tombstone:
            h.update(b"\x01")
        else:
            h.update(b"\x00")
            val_bytes = (winner.value if winner.value is not None else "").encode("utf-8")
            h.update(len(val_bytes).to_bytes(4, "big"))
            h.update(val_bytes)
    return h.hexdigest()


def _hash_internal_node(left: str, right: str) -> str:
    return hashlib.sha256(f"node:{left}:{right}".encode("utf-8")).hexdigest()


def _empty_merkle_tree() -> Tuple[List[str], List[Set[str]]]:
    nodes = [""] * (2 * _NUM_BUCKETS)
    bucket_keys: List[Set[str]] = [set() for _ in range(_NUM_BUCKETS)]
    empty_entries: Dict[str, List[mesh_sync.SyncDelta]] = {}
    for b in range(_NUM_BUCKETS):
        nodes[_NUM_BUCKETS + b] = _hash_leaf_bucket(b, empty_entries, bucket_keys[b])
    for idx in range(_NUM_BUCKETS - 1, 0, -1):
        nodes[idx] = _hash_internal_node(nodes[2 * idx], nodes[2 * idx + 1])
    return nodes, bucket_keys


@dataclass
class _ReplicaState:
    entries: Dict[str, List[mesh_sync.SyncDelta]] = field(default_factory=dict)
    frontier: Dict[str, int] = field(default_factory=dict)
    observed_seqs: Dict[str, Set[int]] = field(default_factory=dict)
    watermark: Dict[str, int] = field(default_factory=dict)
    buffer: Dict[Tuple[str, int], mesh_sync.SyncDelta] = field(default_factory=dict)
    delta_history: Dict[Tuple[str, int], mesh_sync.SyncDelta] = field(default_factory=dict)
    deltas_by_key: Dict[str, List[mesh_sync.SyncDelta]] = field(default_factory=dict)
    clocks: Dict[Tuple[str, int], Dict[str, int]] = field(default_factory=dict)
    merkle_nodes: List[str] = field(default_factory=list)
    bucket_keys: List[Set[str]] = field(default_factory=list)


@singleton
class CrdtClusterImpl(mesh_sync.CrdtCluster, InTier[SystemTier]):
    """In-memory realization of CrdtCluster with DVV causality, barrier draining, Merkle buckets, and tombstone GC."""

    tier = "system"

    def __init__(self) -> None:
        self._replicas: Dict[str, _ReplicaState] = {}

    def _require_replica(self, replica_id: str) -> _ReplicaState:
        replica = self._replicas.get(replica_id)
        if replica is None:
            raise mesh_sync.UnknownReplicaError(
                message=f"Unknown replica: {replica_id}",
                replica_id=replica_id,
            )
        return replica

    def _update_merkle_bucket(self, replica: _ReplicaState, bucket_idx: int) -> None:
        node_idx = _NUM_BUCKETS + bucket_idx
        replica.merkle_nodes[node_idx] = _hash_leaf_bucket(
            bucket_idx, replica.entries, replica.bucket_keys[bucket_idx]
        )
        parent = node_idx // 2
        while parent >= 1:
            replica.merkle_nodes[parent] = _hash_internal_node(
                replica.merkle_nodes[2 * parent],
                replica.merkle_nodes[2 * parent + 1],
            )
            parent //= 2

    def _compute_clock(
        self, replica: _ReplicaState, delta: mesh_sync.SyncDelta
    ) -> Dict[str, int]:
        clock: Dict[str, int] = {delta.origin: delta.seq}
        for dep_actor, dep_seq in delta.deps:
            dep_clock = replica.clocks.get((dep_actor, dep_seq))
            if dep_clock is not None:
                for actor, seq in dep_clock.items():
                    if seq > clock.get(actor, 0):
                        clock[actor] = seq
            else:
                with unreachable:
                    if dep_seq > clock.get(dep_actor, 0):
                        clock[dep_actor] = dep_seq
        if delta.seq > 1:
            prev_clock = replica.clocks.get((delta.origin, delta.seq - 1))
            if prev_clock is not None:
                for actor, seq in prev_clock.items():
                    if seq > clock.get(actor, 0):
                        clock[actor] = seq
        return clock

    def _apply_delta(
        self,
        replica: _ReplicaState,
        delta: mesh_sync.SyncDelta,
        *,
        update_merkle: bool = True,
    ) -> None:
        dot = (delta.origin, delta.seq)
        clock = self._compute_clock(replica, delta)
        replica.clocks[dot] = clock
        replica.delta_history[dot] = delta
        replica.deltas_by_key.setdefault(delta.key, []).append(delta)

        obs = replica.observed_seqs.setdefault(delta.origin, set())
        obs.add(delta.seq)
        cur_seq = replica.frontier.get(delta.origin, 0)
        while (cur_seq + 1) in obs:
            cur_seq += 1
        replica.frontier[delta.origin] = cur_seq

        existing = replica.entries.get(delta.key, [])
        if any(
            delta.seq <= replica.clocks[(p.origin, p.seq)].get(delta.origin, 0)
            for p in existing
        ):
            return

        kept = [
            prev
            for prev in existing
            if prev.seq > clock.get(prev.origin, 0)
        ]
        kept.append(delta)
        replica.entries[delta.key] = kept

        bucket_idx = _bucket_for_key(delta.key)
        replica.bucket_keys[bucket_idx].add(delta.key)
        if update_merkle:
            self._update_merkle_bucket(replica, bucket_idx)

    def _apply_local_mutation(
        self,
        replica: _ReplicaState,
        replica_id: str,
        key: str,
        value: Optional[str],
        *,
        update_merkle: bool = True,
    ) -> mesh_sync.SyncDelta:
        deps = tuple(
            sorted((actor, seq) for actor, seq in replica.frontier.items() if seq > 0)
        )
        new_seq = replica.frontier.get(replica_id, 0) + 1
        delta = mesh_sync.SyncDelta(
            origin=replica_id,
            seq=new_seq,
            deps=deps,
            key=key,
            value=value,
            tombstone=value is None,
        )
        self._apply_delta(replica, delta, update_merkle=update_merkle)
        return delta

    def _is_dominated(self, replica: _ReplicaState, delta: mesh_sync.SyncDelta) -> bool:
        if delta.seq <= replica.frontier.get(delta.origin, 0):
            return True
        if delta.seq <= replica.watermark.get(delta.origin, 0):
            with unreachable:
                return True
        if delta.seq in replica.observed_seqs.get(delta.origin, ()):
            with unreachable:
                return True
        return False

    def _has_unmet_deps(
        self, replica: _ReplicaState, delta: mesh_sync.SyncDelta
    ) -> bool:
        return any(
            dep_seq > replica.frontier.get(dep_actor, 0)
            for dep_actor, dep_seq in delta.deps
        )

    def _drain_ready_buffer(
        self, replica: _ReplicaState
    ) -> Tuple[List[Tuple[str, int]], Set[int]]:
        drained_dots: List[Tuple[str, int]] = []
        dirty_buckets: Set[int] = set()
        while True:
            ready = [
                buf_delta
                for buf_delta in replica.buffer.values()
                if not self._has_unmet_deps(replica, buf_delta)
            ]
            if not ready:
                break
            ready.sort(key=lambda d: (d.seq, d.origin, d.key))
            next_delta = ready[0]
            dot = (next_delta.origin, next_delta.seq)
            del replica.buffer[dot]
            if self._is_dominated(replica, next_delta):
                continue
            self._apply_delta(replica, next_delta, update_merkle=False)
            drained_dots.append(dot)
            dirty_buckets.add(_bucket_for_key(next_delta.key))
        return drained_dots, dirty_buckets

    def _deliver_internal(
        self, replica: _ReplicaState, delta: mesh_sync.SyncDelta
    ) -> Tuple[mesh_sync.SyncStatus, List[Tuple[str, int]]]:
        if self._is_dominated(replica, delta):
            return mesh_sync.SyncStatus.IGNORED, []
        if self._has_unmet_deps(replica, delta):
            dot = (delta.origin, delta.seq)
            replica.buffer[dot] = delta
            return mesh_sync.SyncStatus.BUFFERED, []

        self._apply_delta(replica, delta, update_merkle=False)
        dirty_buckets: Set[int] = {_bucket_for_key(delta.key)}
        drained_dots, drained_buckets = self._drain_ready_buffer(replica)
        dirty_buckets.update(drained_buckets)
        for bucket_idx in dirty_buckets:
            self._update_merkle_bucket(replica, bucket_idx)
        return mesh_sync.SyncStatus.APPLIED, drained_dots

    def _collect_divergent_buckets(
        self, source: _ReplicaState, target: _ReplicaState
    ) -> List[int]:
        divergent: List[int] = []
        stack = [1]
        while stack:
            idx = stack.pop()
            if source.merkle_nodes[idx] == target.merkle_nodes[idx]:
                continue
            if idx >= _NUM_BUCKETS:
                divergent.append(idx - _NUM_BUCKETS)
            else:
                stack.append(2 * idx + 1)
                stack.append(2 * idx)
        return divergent

    @override
    @operation
    def register_replica(self, replica_id: str) -> None:
        """Registers a new replica with empty state, frontier, buffer, and watermark."""
        if replica_id in self._replicas:
            raise mesh_sync.DuplicateReplicaError(
                message=f"Replica already registered: {replica_id}",
                replica_id=replica_id,
            )
        nodes, bucket_keys = _empty_merkle_tree()
        self._replicas[replica_id] = _ReplicaState(
            merkle_nodes=nodes,
            bucket_keys=bucket_keys,
        )

    @override
    @operation
    def put(self, replica_id: str, key: str, value: str) -> mesh_sync.SyncDelta:
        """Writes a key-value pair on replica_id and emits a causal SyncDelta."""
        replica = self._require_replica(replica_id)
        if not key:
            raise mesh_sync.InvalidKeyError(
                message="Key must not be empty",
                key=key,
            )
        return self._apply_local_mutation(replica, replica_id, key, value)

    @override
    @operation
    def delete(self, replica_id: str, key: str) -> mesh_sync.SyncDelta:
        """Deletes key on replica_id by recording a causal tombstone and emits a SyncDelta."""
        replica = self._require_replica(replica_id)
        if not key:
            raise mesh_sync.InvalidKeyError(
                message="Key must not be empty",
                key=key,
            )
        return self._apply_local_mutation(replica, replica_id, key, None)

    @override
    @operation
    def apply_batch(
        self, replica_id: str, mutations: Sequence[mesh_sync.BatchMutation]
    ) -> Sequence[mesh_sync.SyncDelta]:
        """Atomically applies a non-empty sequence of unique-key mutations on replica_id."""
        replica = self._require_replica(replica_id)
        if not mutations:
            raise mesh_sync.InvalidBatchError(
                message=f"Batch must not be empty for replica: {replica_id}",
                replica_id=replica_id,
            )
        seen_keys: Set[str] = set()
        for mutation in mutations:
            if not mutation.key:
                raise mesh_sync.InvalidKeyError(
                    message="Key must not be empty",
                    key=mutation.key,
                )
            if mutation.key in seen_keys:
                raise mesh_sync.InvalidBatchError(
                    message=f"Duplicate key in batch for replica: {replica_id}",
                    replica_id=replica_id,
                )
            seen_keys.add(mutation.key)

        emitted: List[mesh_sync.SyncDelta] = []
        dirty_buckets: Set[int] = set()
        for mutation in mutations:
            delta = self._apply_local_mutation(
                replica,
                replica_id,
                mutation.key,
                mutation.value,
                update_merkle=False,
            )
            emitted.append(delta)
            dirty_buckets.add(_bucket_for_key(mutation.key))
        for bucket_idx in dirty_buckets:
            self._update_merkle_bucket(replica, bucket_idx)
        return tuple(emitted)

    @override
    @operation
    def deliver_delta(
        self, replica_id: str, delta: mesh_sync.SyncDelta
    ) -> mesh_sync.SyncStatus:
        """Delivers an external SyncDelta to replica_id, enforcing causal barrier ordering and watermark safety."""
        replica = self._require_replica(replica_id)
        status, _ = self._deliver_internal(replica, delta)
        return status

    @override
    @operation
    def sync_pair(self, source_id: str, target_id: str) -> mesh_sync.SyncSummary:
        """Synchronizes missing causal state from source_id to target_id using Merkle bucket comparison."""
        source = self._require_replica(source_id)
        target = self._require_replica(target_id)
        if source_id == target_id:
            return mesh_sync.SyncSummary(
                applied=0,
                buffered=0,
                ignored=0,
                merkle_root=target.merkle_nodes[1],
            )

        divergent_buckets = self._collect_divergent_buckets(source, target)
        if not divergent_buckets:
            return mesh_sync.SyncSummary(
                applied=0,
                buffered=0,
                ignored=0,
                merkle_root=target.merkle_nodes[1],
            )

        candidates: Dict[Tuple[str, int], mesh_sync.SyncDelta] = {}
        pending_ancestors: List[Tuple[str, int]] = []
        for bucket_idx in divergent_buckets:
            keys_in_bucket = set(source.bucket_keys[bucket_idx]) | set(
                target.bucket_keys[bucket_idx]
            )
            for key in keys_in_bucket:
                for d in source.deltas_by_key.get(key, ()):
                    dot = (d.origin, d.seq)
                    if d.seq > target.frontier.get(d.origin, 0):
                        candidates[dot] = d
                        pending_ancestors.append(dot)
                if key in source.entries and key not in target.entries:
                    for active_d in source.entries[key]:
                        dot = (active_d.origin, active_d.seq)
                        candidates[dot] = active_d
                        pending_ancestors.append(dot)

        visited: Set[Tuple[str, int]] = set(candidates.keys())
        while pending_ancestors:
            dot = pending_ancestors.pop()
            delta = source.delta_history.get(dot)
            if delta is None:
                with unreachable:
                    continue
            for dep_actor, dep_seq in delta.deps:
                dep_dot = (dep_actor, dep_seq)
                if dep_dot not in visited and dep_seq > target.frontier.get(
                    dep_actor, 0
                ):
                    dep_delta = source.delta_history.get(dep_dot)
                    if dep_delta is not None:
                        visited.add(dep_dot)
                        candidates[dep_dot] = dep_delta
                        pending_ancestors.append(dep_dot)

        ordered = sorted(
            candidates.values(),
            key=lambda d: (
                sum(source.clocks[(d.origin, d.seq)].values()),
                d.seq,
                d.origin,
                d.key,
            ),
        )

        applied = 0
        buffered = 0
        ignored = 0
        drained_in_sync: Set[Tuple[str, int]] = set()
        for candidate in ordered:
            dot = (candidate.origin, candidate.seq)
            if dot in drained_in_sync:
                continue
            status, drained = self._deliver_internal(target, candidate)
            if status == mesh_sync.SyncStatus.APPLIED:
                applied += 1 + len(drained)
                drained_in_sync.update(drained)
            elif status == mesh_sync.SyncStatus.BUFFERED:
                with unreachable:
                    buffered += 1
            else:
                ignored += 1

        return mesh_sync.SyncSummary(
            applied=applied,
            buffered=buffered,
            ignored=ignored,
            merkle_root=target.merkle_nodes[1],
        )

    @override
    @operation
    def compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        """Advances tombstone GC watermark and prunes tombstones causally dominated by watermark."""
        replica = self._require_replica(replica_id)
        next_watermark = dict(replica.watermark)
        for actor_id, seq in watermark:
            if seq < 0:
                raise mesh_sync.InvalidWatermarkError(
                    message=f"Negative watermark sequence for actor {actor_id} on replica {replica_id}",
                    replica_id=replica_id,
                )
            if seq < next_watermark.get(actor_id, 0):
                raise mesh_sync.InvalidWatermarkError(
                    message=f"Regressive watermark sequence for actor {actor_id} on replica {replica_id}",
                    replica_id=replica_id,
                )
            if seq > replica.frontier.get(actor_id, 0):
                raise mesh_sync.InvalidWatermarkError(
                    message=f"Watermark exceeds causal frontier for actor {actor_id} on replica {replica_id}",
                    replica_id=replica_id,
                )
            next_watermark[actor_id] = seq

        replica.watermark = next_watermark
        pruned = 0
        dirty_buckets: Set[int] = set()
        for key in list(replica.entries.keys()):
            versions = replica.entries[key]
            winner = _winning_delta(versions)
            if winner.tombstone:
                if winner.seq <= next_watermark.get(winner.origin, 0):
                    del replica.entries[key]
                    bucket_idx = _bucket_for_key(key)
                    replica.bucket_keys[bucket_idx].discard(key)
                    dirty_buckets.add(bucket_idx)
                    pruned += 1
            else:
                remaining = [
                    v
                    for v in versions
                    if not (
                        v.tombstone and v.seq <= next_watermark.get(v.origin, 0)
                    )
                ]
                if len(remaining) != len(versions):
                    replica.entries[key] = remaining

        for bucket_idx in dirty_buckets:
            self._update_merkle_bucket(replica, bucket_idx)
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
        versions = replica.entries.get(key)
        if not versions:
            return None
        winner = _winning_delta(versions)
        return None if winner.tombstone else winner.value

    @override
    @test_only
    @operation
    def merkle_root(self, replica_id: str) -> str:
        """Returns the canonical Merkle root digest of replica_id's live and tombstoned state."""
        replica = self._require_replica(replica_id)
        return replica.merkle_nodes[1]

    @override
    @test_only
    @operation
    def pending_delta_count(self, replica_id: str) -> int:
        """Returns the number of deltas currently waiting in replica_id's causal barrier."""
        replica = self._require_replica(replica_id)
        return len(replica.buffer)

    @override
    @test_only
    @operation
    def tombstone_count(self, replica_id: str) -> int:
        """Returns the number of active uncompacted tombstones on replica_id."""
        replica = self._require_replica(replica_id)
        count = 0
        for versions in replica.entries.values():
            if _winning_delta(versions).tombstone:
                count += 1
        return count

    @override
    @test_only
    @operation
    def causal_seq(self, replica_id: str, actor_id: str) -> int:
        """Returns the highest contiguous causal sequence of actor_id observed by replica_id."""
        replica = self._require_replica(replica_id)
        return replica.frontier.get(actor_id, 0)

    @override
    @test_only
    @operation
    def watermark_seq(self, replica_id: str, actor_id: str) -> int:
        """Returns replica_id's active tombstone compaction watermark sequence for actor_id."""
        replica = self._require_replica(replica_id)
        return replica.watermark.get(actor_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:54:44Z
# LAST_CHANGED: 2026-11-19T02:53:27Z
# CHANGES:
# - [2026-11-19T02:33:11Z] [kind:new] [Lines: 3-6, 8-127, 132-207, 210, 213-240, 242-417, 420-453, 456-581] Delta: Implement CrdtClusterImpl with causal DVV ordering, barrier draining, Merkle buckets, anti-entropy sync, and tombstone compaction. | Why: Satisfy low/mesh_sync_impl.pyi and low/mesh_sync.pyi contracts.
# - [2026-11-19T02:44:58Z] [kind:fix] [Lines: 7, 129, 208-209, 211-212, 418-419, 454-455] Delta: Quarantine the 6 unreachable defensive branches in CrdtClusterImpl using with unreachable:. | Why: Resolve pretense_coverage feedback without deleting safety invariants.
# - [2026-11-19T02:51:22Z] [kind:fix] [Lines: 241] Delta: Remove with unreachable: from dominated buffered delta check in _drain_ready_buffer. | Why: Allow dominated buffered deltas to be skipped when local frontier advances prior to unblocking.
# - [2026-11-19T02:53:27Z] [kind:fix] [Lines: 128, 130-131] Delta: Restructure _compute_clock else branch so with unreachable: encloses the conditional check. | Why: Eliminate uncovered elif header outside with unreachable:.
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T02:54:44Z
# PRETENSE_QA_AUDIT: 2026-11-19T02:54:21Z
# --- END AUTOFAB METADATA ---

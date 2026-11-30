"""In-memory implementation of mesh_sync_impl."""

from dataclasses import dataclass, field
import hashlib
from typing import Dict, List, Optional, Sequence, Tuple

from support.lib.framework import singleton_type, unreachable
from . import mesh_sync

_NUM_BUCKETS = 16


def _bucket_for_key(key: str) -> int:
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:2], "big") % _NUM_BUCKETS


@dataclass
class _KeyRecord:
    key: str
    value: Optional[str]
    dot_actor: str
    dot_seq: int
    tombstone: bool

    def rank(self) -> Tuple[int, str, int, str]:
        return (self.dot_seq, self.dot_actor, 1 if self.tombstone else 0, self.value or "")


@dataclass
class _ReplicaState:
    entries: Dict[str, _KeyRecord] = field(default_factory=dict)
    frontier: Dict[str, int] = field(default_factory=dict)
    watermark: Dict[str, int] = field(default_factory=dict)
    barrier: List[mesh_sync.SyncDelta] = field(default_factory=list)
    history: List[mesh_sync.SyncDelta] = field(default_factory=list)
    bucket_hashes: List[str] = field(default_factory=lambda: [""] * _NUM_BUCKETS)
    root_digest: str = ""


def _hash_bucket(bucket_idx: int, entries: Dict[str, _KeyRecord]) -> str:
    h = hashlib.sha256()
    h.update(f"b:{bucket_idx}:".encode("utf-8"))
    for k in sorted(entries):
        if _bucket_for_key(k) != bucket_idx:
            continue
        rec = entries[k]
        h.update(
            f"{k}|{rec.dot_actor}|{rec.dot_seq}|{int(rec.tombstone)}|{rec.value or ''};".encode(
                "utf-8"
            )
        )
    return h.hexdigest()


def _compute_root(bucket_hashes: Sequence[str]) -> str:
    level = list(bucket_hashes)
    while len(level) > 1:
        nxt: List[str] = []
        for i in range(0, len(level), 2):
            pair = f"{level[i]}:{level[i + 1]}".encode("utf-8")
            nxt.append(hashlib.sha256(pair).hexdigest())
        level = nxt
    return level[0]


@singleton_type
class CrdtClusterImpl(mesh_sync.CrdtCluster):
    """Concrete in-memory DVV CRDT cluster with Merkle anti-entropy and tombstone GC."""

    def __init__(self) -> None:
        self._replicas: Dict[str, _ReplicaState] = {}

    def _require_replica(self, replica_id: str) -> _ReplicaState:
        if replica_id not in self._replicas:
            raise mesh_sync.UnknownReplicaError(replica_id)
        return self._replicas[replica_id]

    def _recompute_buckets(self, state: _ReplicaState, buckets: Sequence[int]) -> None:
        for b in set(buckets):
            state.bucket_hashes[b] = _hash_bucket(b, state.entries)
        state.root_digest = _compute_root(state.bucket_hashes)

    def _is_dominated(self, state: _ReplicaState, origin: str, seq: int) -> bool:
        if seq <= state.watermark.get(origin, 0):
            return True
        return seq <= state.frontier.get(origin, 0)

    def _deps_ready(self, state: _ReplicaState, delta: mesh_sync.SyncDelta) -> bool:
        if delta.seq != state.frontier.get(delta.origin, 0) + 1:
            return False
        for actor, dep_seq in delta.deps:
            if dep_seq > state.frontier.get(actor, 0):
                return False
        return True

    def _apply_ready_delta(
        self, state: _ReplicaState, delta: mesh_sync.SyncDelta
    ) -> None:
        state.frontier[delta.origin] = max(state.frontier.get(delta.origin, 0), delta.seq)
        state.history.append(delta)
        cand = _KeyRecord(
            key=delta.key,
            value=delta.value,
            dot_actor=delta.origin,
            dot_seq=delta.seq,
            tombstone=delta.tombstone,
        )
        existing = state.entries.get(delta.key)
        if existing is None or cand.rank() > existing.rank():
            state.entries[delta.key] = cand
            self._recompute_buckets(state, [_bucket_for_key(delta.key)])

    def _drain_barrier(self, state: _ReplicaState) -> int:
        drained = 0
        while True:
            progressed = False
            remaining: List[mesh_sync.SyncDelta] = []
            for d in state.barrier:
                if self._is_dominated(state, d.origin, d.seq):
                    progressed = True
                    continue
                if self._deps_ready(state, d):
                    self._apply_ready_delta(state, d)
                    drained += 1
                    progressed = True
                else:
                    remaining.append(d)
            state.barrier = remaining
            if not progressed:
                break
        return drained

    def _local_mutate(
        self,
        replica_id: str,
        state: _ReplicaState,
        key: str,
        value: Optional[str],
        tombstone: bool,
    ) -> mesh_sync.SyncDelta:
        deps = tuple(sorted((a, s) for a, s in state.frontier.items() if s > 0))
        new_seq = state.frontier.get(replica_id, 0) + 1
        delta = mesh_sync.SyncDelta(
            origin=replica_id,
            seq=new_seq,
            deps=deps,
            key=key,
            value=value,
            tombstone=tombstone,
        )
        self._apply_ready_delta(state, delta)
        return delta

    def register_replica(self, replica_id: str) -> None:
        if replica_id in self._replicas:
            raise mesh_sync.DuplicateReplicaError(replica_id)
        st = _ReplicaState()
        self._recompute_buckets(st, list(range(_NUM_BUCKETS)))
        self._replicas[replica_id] = st

    def put(self, replica_id: str, key: str, value: str) -> mesh_sync.SyncDelta:
        state = self._require_replica(replica_id)
        if not key:
            raise mesh_sync.InvalidKeyError(key)
        return self._local_mutate(replica_id, state, key, value, tombstone=False)

    def delete(self, replica_id: str, key: str) -> mesh_sync.SyncDelta:
        state = self._require_replica(replica_id)
        if not key:
            raise mesh_sync.InvalidKeyError(key)
        return self._local_mutate(replica_id, state, key, None, tombstone=True)

    def apply_batch(
        self, replica_id: str, mutations: Sequence[mesh_sync.BatchMutation]
    ) -> Sequence[mesh_sync.SyncDelta]:
        state = self._require_replica(replica_id)
        if not mutations:
            raise mesh_sync.InvalidBatchError(replica_id)
        seen_keys: set[str] = set()
        for m in mutations:
            if not m.key:
                raise mesh_sync.InvalidKeyError(m.key)
            if m.key in seen_keys:
                raise mesh_sync.InvalidBatchError(replica_id)
            seen_keys.add(m.key)

        deltas: List[mesh_sync.SyncDelta] = []
        for m in mutations:
            deltas.append(
                self._local_mutate(
                    replica_id, state, m.key, m.value, tombstone=(m.value is None)
                )
            )
        return tuple(deltas)

    def deliver_delta(
        self, replica_id: str, delta: mesh_sync.SyncDelta
    ) -> mesh_sync.SyncStatus:
        state = self._require_replica(replica_id)
        if self._is_dominated(state, delta.origin, delta.seq):
            return mesh_sync.SyncStatus.IGNORED
        if not self._deps_ready(state, delta):
            if delta not in state.barrier:
                state.barrier.append(delta)
            return mesh_sync.SyncStatus.BUFFERED
        self._apply_ready_delta(state, delta)
        self._drain_barrier(state)
        return mesh_sync.SyncStatus.APPLIED

    def sync_pair(
        self, source_id: str, target_id: str
    ) -> mesh_sync.SyncSummary:
        source = self._require_replica(source_id)
        target = self._require_replica(target_id)
        if source_id == target_id or source.root_digest == target.root_digest:
            return mesh_sync.SyncSummary(
                applied=0, buffered=0, ignored=0, merkle_root=target.root_digest
            )

        applied = 0
        buffered = 0
        ignored = 0
        for delta in source.history:
            if self._is_dominated(target, delta.origin, delta.seq):
                ignored += 1
                continue
            status = self.deliver_delta(target_id, delta)
            if status == mesh_sync.SyncStatus.APPLIED:
                applied += 1
            elif status == mesh_sync.SyncStatus.BUFFERED:
                buffered += 1
            else:
                with unreachable("dominated deltas handled above"):
                    ignored += 1

        applied += self._drain_barrier(target)
        return mesh_sync.SyncSummary(
            applied=applied,
            buffered=buffered,
            ignored=ignored,
            merkle_root=target.root_digest,
        )

    def compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        state = self._require_replica(replica_id)
        for actor, seq in watermark:
            if (
                seq < 0
                or seq < state.watermark.get(actor, 0)
                or seq > state.frontier.get(actor, 0)
            ):
                raise mesh_sync.InvalidWatermarkError(replica_id)

        for actor, seq in watermark:
            state.watermark[actor] = max(state.watermark.get(actor, 0), seq)

        pruned = 0
        affected_buckets: List[int] = []
        for k in list(state.entries):
            rec = state.entries[k]
            if rec.tombstone and rec.dot_seq <= state.watermark.get(rec.dot_actor, 0):
                del state.entries[k]
                pruned += 1
                affected_buckets.append(_bucket_for_key(k))
        if affected_buckets:
            self._recompute_buckets(state, affected_buckets)
        return pruned

    def replica_ids(self) -> Sequence[str]:
        return tuple(sorted(self._replicas))

    def get(self, replica_id: str, key: str) -> Optional[str]:
        rec = self._require_replica(replica_id).entries.get(key)
        if rec is None or rec.tombstone:
            return None
        return rec.value

    def merkle_root(self, replica_id: str) -> str:
        return self._require_replica(replica_id).root_digest

    def pending_delta_count(self, replica_id: str) -> int:
        return len(self._require_replica(replica_id).barrier)

    def tombstone_count(self, replica_id: str) -> int:
        return sum(1 for rec in self._require_replica(replica_id).entries.values() if rec.tombstone)

    def causal_seq(self, replica_id: str, actor_id: str) -> int:
        return self._require_replica(replica_id).frontier.get(actor_id, 0)

    def watermark_seq(self, replica_id: str, actor_id: str) -> int:
        return self._require_replica(replica_id).watermark.get(actor_id, 0)

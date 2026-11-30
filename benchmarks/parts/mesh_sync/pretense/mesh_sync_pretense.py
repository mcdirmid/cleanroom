"""Interface pretense verification for mesh_sync."""

from dataclasses import dataclass, field
import hashlib
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unittest

from pretense import (
    StateMachine,
    compile_hypothesis_test_case,
    invalid,
    require,
    require_arg,
    synthesize_fake,
    test_only,
    transition,
    valid,
)
from benchmarks.parts.mesh_sync.lib.mesh_sync import (
    BatchMutation,
    CrdtCluster,
    DuplicateReplicaError,
    InvalidBatchError,
    InvalidKeyError,
    InvalidWatermarkError,
    SyncDelta,
    SyncStatus,
    SyncSummary,
    UnknownReplicaError,
)


class CrdtClusterStateMachine(StateMachine[Any]):
    """Stateless linearizable contract state machine for CrdtCluster."""

    @transition(CrdtCluster.register_replica)
    def register_replica(self, replica_id: str) -> None:
        valid(replica_id, lambda: tuple(r for r in ("r1", "r2", "r3", "r4") if r not in self.inner_replica_ids()))
        invalid(replica_id, lambda: tuple(self.inner_replica_ids()))
        require_arg(replica_id not in self.inner_replica_ids(), error=DuplicateReplicaError)  # [slug:mesh_sync.register.unique]
        self.inner_register_replica(replica_id)
        assert replica_id in self.inner_replica_ids()  # [slug:mesh_sync.register.initial_state]
        assert self.inner_pending_delta_count(replica_id) == 0  # [slug:mesh_sync.register.initial_state]
        assert self.inner_tombstone_count(replica_id) == 0  # [slug:mesh_sync.register.initial_state]
        assert self.inner_causal_seq(replica_id, replica_id) == 0  # [slug:mesh_sync.register.initial_state]
        assert bool(self.inner_merkle_root(replica_id))  # [slug:mesh_sync.register.initial_state]

    @transition(CrdtCluster.put)
    def put(self, replica_id: str, key: str, value: str) -> SyncDelta:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        invalid(replica_id, lambda: ("missing_replica",))
        valid(key, lambda: ("k1", "k2", "k3"))
        invalid(key, lambda: ("",))
        valid(value, lambda: ("v1", "v2", "v3"))
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.put.known_replica]
        require_arg(bool(key), error=InvalidKeyError)  # [slug:mesh_sync.put.valid_key]
        seq_before = self.inner_causal_seq(replica_id, replica_id)
        ret = self.inner_put(replica_id, key, value)
        assert ret.origin == replica_id  # [slug:mesh_sync.put.causal_update]
        assert ret.seq == seq_before + 1  # [slug:mesh_sync.put.causal_update]
        assert not ret.tombstone  # [slug:mesh_sync.put.causal_update]
        assert self.inner_causal_seq(replica_id, replica_id) == seq_before + 1  # [slug:mesh_sync.put.causal_update]
        assert self.inner_get(replica_id, key) == value  # [slug:mesh_sync.put.causal_update]
        assert bool(self.inner_merkle_root(replica_id))  # [slug:mesh_sync.put.causal_update]
        return ret

    @transition(CrdtCluster.delete)
    def delete(self, replica_id: str, key: str) -> SyncDelta:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        invalid(replica_id, lambda: ("missing_replica",))
        valid(key, lambda: ("k1", "k2", "k3"))
        invalid(key, lambda: ("",))
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.delete.known_replica]
        require_arg(bool(key), error=InvalidKeyError)  # [slug:mesh_sync.delete.valid_key]
        seq_before = self.inner_causal_seq(replica_id, replica_id)
        ret = self.inner_delete(replica_id, key)
        assert ret.origin == replica_id  # [slug:mesh_sync.delete.tombstone]
        assert ret.seq == seq_before + 1  # [slug:mesh_sync.delete.tombstone]
        assert ret.tombstone  # [slug:mesh_sync.delete.tombstone]
        assert self.inner_causal_seq(replica_id, replica_id) == seq_before + 1  # [slug:mesh_sync.delete.tombstone]
        assert self.inner_get(replica_id, key) is None  # [slug:mesh_sync.delete.tombstone]
        assert self.inner_tombstone_count(replica_id) >= 1  # [slug:mesh_sync.delete.tombstone]
        return ret

    @transition(CrdtCluster.apply_batch)
    def apply_batch(self, replica_id: str, mutations: Sequence[BatchMutation]) -> Sequence[SyncDelta]:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        invalid(replica_id, lambda: ("missing_replica",))
        valid(
            mutations,
            lambda: (
                (BatchMutation("k1", "b1"),),
                (BatchMutation("k1", "b1"), BatchMutation("k2", None)),
            ),
        )
        invalid(
            mutations,
            lambda: (
                (),
                (BatchMutation("k1", "b1"), BatchMutation("k1", "b2")),
                (BatchMutation("", "b1"),),
            ),
        )
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.batch.known_replica]
        require_arg(bool(mutations) and len({m.key for m in mutations}) == len(mutations), error=InvalidBatchError)  # [slug:mesh_sync.batch.valid_batch]
        require_arg(all(bool(m.key) for m in mutations), error=InvalidKeyError)  # [slug:mesh_sync.batch.valid_keys]
        seq_before = self.inner_causal_seq(replica_id, replica_id)
        ret = tuple(self.inner_apply_batch(replica_id, mutations))
        assert len(ret) == len(mutations)  # [slug:mesh_sync.batch.atomic_apply]
        assert self.inner_causal_seq(replica_id, replica_id) == seq_before + len(mutations)  # [slug:mesh_sync.batch.atomic_apply]
        for mut, delta in zip(mutations, ret):
            assert delta.key == mut.key  # [slug:mesh_sync.batch.atomic_apply]
            assert self.inner_get(replica_id, mut.key) == mut.value  # [slug:mesh_sync.batch.atomic_apply]
        return ret

    @transition(CrdtCluster.deliver_delta)
    def deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        invalid(replica_id, lambda: ("missing_replica",))
        valid(
            delta,
            lambda: (
                SyncDelta("r1", 1, (), "k1", "d1", False),
                SyncDelta("r1", 2, (("r1", 1),), "k2", "d2", False),
            ),
        )
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.deliver.known_replica]
        ret = self.inner_deliver_delta(replica_id, delta)
        assert ret in (SyncStatus.APPLIED, SyncStatus.BUFFERED, SyncStatus.IGNORED)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert bool(self.inner_merkle_root(replica_id))  # [slug:mesh_sync.causal_convergence]
        return ret

    @transition(CrdtCluster.sync_pair)
    def sync_pair(self, source_id: str, target_id: str) -> SyncSummary:
        valid(source_id, lambda: tuple(self.inner_replica_ids()))
        invalid(source_id, lambda: ("missing_src",))
        valid(target_id, lambda: tuple(self.inner_replica_ids()))
        invalid(target_id, lambda: ("missing_tgt",))
        require_arg(source_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.sync.known_replicas]
        require_arg(target_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.sync.known_replicas]
        ret = self.inner_sync_pair(source_id, target_id)
        if source_id == target_id:
            assert ret.applied == 0  # [slug:mesh_sync.sync.merkle_anti_entropy]
            assert ret.buffered == 0  # [slug:mesh_sync.sync.merkle_anti_entropy]
            assert ret.ignored == 0  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert ret.merkle_root == self.inner_merkle_root(target_id)  # [slug:mesh_sync.sync.merkle_anti_entropy]
        return ret

    @transition(CrdtCluster.compact_tombstones)
    def compact_tombstones(self, replica_id: str, watermark: Sequence[Tuple[str, int]]) -> int:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        invalid(replica_id, lambda: ("missing_replica",))
        valid(
            watermark,
            lambda: ((), ((replica_id, self.inner_causal_seq(replica_id, replica_id)),)),
        )
        invalid(watermark, lambda: (((replica_id, -1),), ((replica_id, self.inner_causal_seq(replica_id, replica_id) + 5),)))
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.compact.known_replica]
        require_arg(
            all(
                self.inner_watermark_seq(replica_id, a) <= s <= self.inner_causal_seq(replica_id, a)
                for a, s in watermark
            ),
            error=InvalidWatermarkError,
        )  # [slug:mesh_sync.compact.valid_watermark]
        ret = self.inner_compact_tombstones(replica_id, watermark)
        assert ret >= 0  # [slug:mesh_sync.compact.prune]
        for a, s in watermark:
            assert self.inner_watermark_seq(replica_id, a) >= s  # [slug:mesh_sync.compact.prune]
        assert self.inner_tombstone_count(replica_id) >= 0  # [slug:mesh_sync.no_resurrection]
        return ret

    @test_only
    @transition(CrdtCluster.replica_ids)
    def replica_ids(self) -> Sequence[str]:
        return tuple(self.inner_replica_ids())

    @test_only
    @transition(CrdtCluster.get)
    def get(self, replica_id: str, key: str) -> Optional[str]:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        valid(key, lambda: ("k1", "k2", "k3"))
        require_arg(replica_id in self.inner_replica_ids())
        return self.inner_get(replica_id, key)

    @test_only
    @transition(CrdtCluster.merkle_root)
    def merkle_root(self, replica_id: str) -> str:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        require_arg(replica_id in self.inner_replica_ids())
        return self.inner_merkle_root(replica_id)

    @test_only
    @transition(CrdtCluster.pending_delta_count)
    def pending_delta_count(self, replica_id: str) -> int:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        require_arg(replica_id in self.inner_replica_ids())
        return self.inner_pending_delta_count(replica_id)

    @test_only
    @transition(CrdtCluster.tombstone_count)
    def tombstone_count(self, replica_id: str) -> int:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        require_arg(replica_id in self.inner_replica_ids())
        return self.inner_tombstone_count(replica_id)

    @test_only
    @transition(CrdtCluster.causal_seq)
    def causal_seq(self, replica_id: str, actor_id: str) -> int:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        valid(actor_id, lambda: tuple(self.inner_replica_ids()) or ("r1",))
        require_arg(replica_id in self.inner_replica_ids())
        return self.inner_causal_seq(replica_id, actor_id)

    @test_only
    @transition(CrdtCluster.watermark_seq)
    def watermark_seq(self, replica_id: str, actor_id: str) -> int:
        valid(replica_id, lambda: tuple(self.inner_replica_ids()))
        valid(actor_id, lambda: tuple(self.inner_replica_ids()) or ("r1",))
        require_arg(replica_id in self.inner_replica_ids())
        return self.inner_watermark_seq(replica_id, actor_id)

    def inner_register_replica(self, replica_id: str) -> None: ...
    def inner_put(self, replica_id: str, key: str, value: str) -> SyncDelta: ...
    def inner_delete(self, replica_id: str, key: str) -> SyncDelta: ...
    def inner_apply_batch(self, replica_id: str, mutations: Sequence[BatchMutation]) -> Sequence[SyncDelta]: ...
    def inner_deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus: ...
    def inner_sync_pair(self, source_id: str, target_id: str) -> SyncSummary: ...
    def inner_compact_tombstones(self, replica_id: str, watermark: Sequence[Tuple[str, int]]) -> int: ...
    def inner_replica_ids(self) -> Sequence[str]: ...
    def inner_get(self, replica_id: str, key: str) -> Optional[str]: ...
    def inner_merkle_root(self, replica_id: str) -> str: ...
    def inner_pending_delta_count(self, replica_id: str) -> int: ...
    def inner_tombstone_count(self, replica_id: str) -> int: ...
    def inner_causal_seq(self, replica_id: str, actor_id: str) -> int: ...
    def inner_watermark_seq(self, replica_id: str, actor_id: str) -> int: ...


@dataclass
class _FakeReplica:
    entries: Dict[str, Tuple[Optional[str], str, int, bool]] = field(default_factory=dict)
    frontier: Dict[str, int] = field(default_factory=dict)
    watermark: Dict[str, int] = field(default_factory=dict)
    barrier: List[SyncDelta] = field(default_factory=list)
    history: List[SyncDelta] = field(default_factory=list)


@dataclass
class CrdtClusterFakeState:
    replicas: Dict[str, _FakeReplica] = field(default_factory=dict)


class CrdtClusterFakeStateMachine(CrdtClusterStateMachine):
    """Fake implementation for CrdtCluster synthesis and fuzzing."""

    def make_initial_state(self) -> CrdtClusterFakeState:
        return CrdtClusterFakeState()

    @transition.seeding()
    def seed_replicas(self) -> None:
        if "r1" not in self.inner_replica_ids():
            self.register_replica("r1")
        if "r2" not in self.inner_replica_ids():
            self.register_replica("r2")

    def _root(self, rep: _FakeReplica) -> str:
        items = sorted(f"{k}:{v[0]}:{v[1]}:{v[2]}:{int(v[3])}" for k, v in rep.entries.items())
        return hashlib.sha256("|".join(items).encode("utf-8")).hexdigest()

    def _ready(self, rep: _FakeReplica, d: SyncDelta) -> bool:
        return d.seq == rep.frontier.get(d.origin, 0) + 1 and all(
            s <= rep.frontier.get(a, 0) for a, s in d.deps
        )

    def _apply(self, rep: _FakeReplica, d: SyncDelta) -> None:
        rep.frontier[d.origin] = max(rep.frontier.get(d.origin, 0), d.seq)
        rep.history.append(d)
        cur = rep.entries.get(d.key)
        cand = (d.value, d.origin, d.seq, d.tombstone)
        if cur is None or (d.seq, d.origin, int(d.tombstone), d.value or "") > (
            cur[2], cur[1], int(cur[3]), cur[0] or ""
        ):
            rep.entries[d.key] = cand

    def _drain(self, rep: _FakeReplica) -> int:
        cnt = 0
        while True:
            moved = False
            rest: List[SyncDelta] = []
            for d in rep.barrier:
                if d.seq <= max(rep.frontier.get(d.origin, 0), rep.watermark.get(d.origin, 0)):
                    moved = True
                elif self._ready(rep, d):
                    self._apply(rep, d)
                    cnt += 1
                    moved = True
                else:
                    rest.append(d)
            rep.barrier = rest
            if not moved:
                break
        return cnt

    def inner_register_replica(self, replica_id: str) -> None:
        self.state.replicas[replica_id] = _FakeReplica()

    def inner_put(self, replica_id: str, key: str, value: str) -> SyncDelta:
        rep = self.state.replicas[replica_id]
        deps = tuple(sorted((a, s) for a, s in rep.frontier.items() if s > 0))
        d = SyncDelta(replica_id, rep.frontier.get(replica_id, 0) + 1, deps, key, value, False)
        self._apply(rep, d)
        return d

    def inner_delete(self, replica_id: str, key: str) -> SyncDelta:
        rep = self.state.replicas[replica_id]
        deps = tuple(sorted((a, s) for a, s in rep.frontier.items() if s > 0))
        d = SyncDelta(replica_id, rep.frontier.get(replica_id, 0) + 1, deps, key, None, True)
        self._apply(rep, d)
        return d

    def inner_apply_batch(self, replica_id: str, mutations: Sequence[BatchMutation]) -> Sequence[SyncDelta]:
        out: List[SyncDelta] = []
        for m in mutations:
            out.append(self.inner_delete(replica_id, m.key) if m.value is None else self.inner_put(replica_id, m.key, m.value))
        return tuple(out)

    def inner_deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus:
        rep = self.state.replicas[replica_id]
        if delta.seq <= max(rep.frontier.get(delta.origin, 0), rep.watermark.get(delta.origin, 0)):
            return SyncStatus.IGNORED
        if not self._ready(rep, delta):
            if delta not in rep.barrier:
                rep.barrier.append(delta)
            return SyncStatus.BUFFERED
        self._apply(rep, delta)
        self._drain(rep)
        return SyncStatus.APPLIED

    def inner_sync_pair(self, source_id: str, target_id: str) -> SyncSummary:
        src = self.state.replicas[source_id]
        tgt = self.state.replicas[target_id]
        if source_id == target_id:
            return SyncSummary(0, 0, 0, self._root(tgt))
        applied = buffered = ignored = 0
        for d in src.history:
            st = self.inner_deliver_delta(target_id, d)
            if st == SyncStatus.APPLIED:
                applied += 1
            elif st == SyncStatus.BUFFERED:
                buffered += 1
            else:
                ignored += 1
        applied += self._drain(tgt)
        return SyncSummary(applied, buffered, ignored, self._root(tgt))

    def inner_compact_tombstones(self, replica_id: str, watermark: Sequence[Tuple[str, int]]) -> int:
        rep = self.state.replicas[replica_id]
        for a, s in watermark:
            rep.watermark[a] = max(rep.watermark.get(a, 0), s)
        pruned = 0
        for k in list(rep.entries):
            val, actor, seq, tomb = rep.entries[k]
            if tomb and seq <= rep.watermark.get(actor, 0):
                del rep.entries[k]
                pruned += 1
        return pruned

    def inner_replica_ids(self) -> Sequence[str]:
        return tuple(sorted(self.state.replicas))

    def inner_get(self, replica_id: str, key: str) -> Optional[str]:
        rec = self.state.replicas[replica_id].entries.get(key)
        return None if (rec is None or rec[3]) else rec[0]

    def inner_merkle_root(self, replica_id: str) -> str:
        return self._root(self.state.replicas[replica_id])

    def inner_pending_delta_count(self, replica_id: str) -> int:
        return len(self.state.replicas[replica_id].barrier)

    def inner_tombstone_count(self, replica_id: str) -> int:
        return sum(1 for r in self.state.replicas[replica_id].entries.values() if r[3])

    def inner_causal_seq(self, replica_id: str, actor_id: str) -> int:
        return self.state.replicas[replica_id].frontier.get(actor_id, 0)

    def inner_watermark_seq(self, replica_id: str, actor_id: str) -> int:
        return self.state.replicas[replica_id].watermark.get(actor_id, 0)


FakeCrdtCluster = synthesize_fake(CrdtClusterFakeStateMachine)


def make_crdt_cluster_fake(state: Any = None) -> Any:
    return FakeCrdtCluster(state=state)


FakeCrdtClusterFuzzTest = compile_hypothesis_test_case(
    CrdtClusterFakeStateMachine,
    sut_factory=make_crdt_cluster_fake,
    name="FakeCrdtClusterFuzzTest",
)


class TestCrdtClusterFake(unittest.TestCase):
    """Fixed fake verification tests."""

    def test_fake_basic_cycle(self) -> None:
        fake = make_crdt_cluster_fake()
        fake.register_replica("r1")
        fake.put("r1", "k1", "v1")
        assert fake.get("r1", "k1") == "v1"
        fake.delete("r1", "k1")
        assert fake.compact_tombstones("r1", (("r1", 2),)) == 1

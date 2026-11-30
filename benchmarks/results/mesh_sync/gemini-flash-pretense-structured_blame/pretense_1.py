# === File: mesh_sync_impl_pretense.py ===
"""Pretense implementation state machine and real-SUT tests for mesh_sync_impl."""

from __future__ import annotations

from typing import Any, Optional, Sequence, Tuple

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import LifecycleRegistry, LifecycleTestCase, enter_phase, get_singleton, system

from mesh_sync_gemini_flash_2.parts.mesh_sync.lib.mesh_sync import (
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
from mesh_sync_gemini_flash_2.parts.mesh_sync.lib.mesh_sync_impl import CrdtClusterImpl
from mesh_sync_gemini_flash_2.parts.mesh_sync.pretense.mesh_sync_pretense import (
    CrdtClusterStateMachine,
)


# ==============================================================================
# 1. Stateless Implementation State Machine
# ==============================================================================


class CrdtClusterImplStateMachine(CrdtClusterStateMachine):
    """Implementation binding for CrdtClusterImpl."""

    def inner_register_replica(self, replica_id: str) -> None:
        return sut(CrdtCluster).register_replica(replica_id)

    def inner_put(self, replica_id: str, key: str, value: str) -> SyncDelta:
        return sut(CrdtCluster).put(replica_id, key, value)

    def inner_delete(self, replica_id: str, key: str) -> SyncDelta:
        return sut(CrdtCluster).delete(replica_id, key)

    def inner_apply_batch(
        self, replica_id: str, mutations: Sequence[BatchMutation]
    ) -> Sequence[SyncDelta]:
        return sut(CrdtCluster).apply_batch(replica_id, mutations)

    def inner_deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus:
        return sut(CrdtCluster).deliver_delta(replica_id, delta)

    def inner_sync_pair(self, source_id: str, target_id: str) -> SyncSummary:
        return sut(CrdtCluster).sync_pair(source_id, target_id)

    def inner_compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        return sut(CrdtCluster).compact_tombstones(replica_id, watermark)

    def inner_replica_ids(self) -> Sequence[str]:
        return sut(CrdtCluster).replica_ids()

    def inner_get(self, replica_id: str, key: str) -> Optional[str]:
        return sut(CrdtCluster).get(replica_id, key)

    def inner_merkle_root(self, replica_id: str) -> str:
        return sut(CrdtCluster).merkle_root(replica_id)

    def inner_pending_delta_count(self, replica_id: str) -> int:
        return sut(CrdtCluster).pending_delta_count(replica_id)

    def inner_tombstone_count(self, replica_id: str) -> int:
        return sut(CrdtCluster).tombstone_count(replica_id)

    def inner_causal_seq(self, replica_id: str, actor_id: str) -> int:
        return sut(CrdtCluster).causal_seq(replica_id, actor_id)

    def inner_watermark_seq(self, replica_id: str, actor_id: str) -> int:
        cluster: Any = sut(CrdtCluster)
        return cluster.watermark_seq(replica_id, actor_id)


# ==============================================================================
# 2. Hypothesis Fuzz Test & SUT Factory
# ==============================================================================


def make_sut() -> CrdtCluster:
    """Builds a fresh CrdtClusterImpl inside an isolated system lifecycle scope."""
    registry = LifecycleRegistry()
    registry.register_singleton(CrdtClusterImpl, keys=[CrdtClusterImpl, CrdtCluster], tier=system)
    scope = enter_phase(system, registry=registry)
    scope.__enter__()
    return get_singleton(CrdtCluster)


CrdtClusterImplFuzzTest = compile_hypothesis_test_case(
    CrdtClusterImplStateMachine,
    sut_factory=make_sut,
    name="CrdtClusterImplFuzzTest",
)


# ==============================================================================
# 3. Real Implementation Scenario & Contract Error Tests
# ==============================================================================


class TestCrdtClusterImplReal(LifecycleTestCase):
    """Real-SUT verification for CrdtClusterImpl contracts, error guards, and convergence."""

    target = CrdtClusterImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = CrdtClusterImplStateMachine(
            singletons={CrdtCluster: self.sut, CrdtClusterImpl: self.sut}
        )
        self.checked = self.sm.as_checked(CrdtCluster, self.sut)

    def test_causal_barrier_drain_and_convergence(self) -> None:
        self.checked.register_replica("a")
        self.checked.register_replica("b")
        self.checked.register_replica("c")
        assert tuple(self.checked.replica_ids()) == ("a", "b", "c")

        d1 = self.checked.put("a", "k1", "v1")
        d2 = self.checked.put("a", "k1", "v2")
        d3 = self.checked.delete("a", "k2")

        assert self.checked.deliver_delta("b", d3) == SyncStatus.BUFFERED
        assert self.checked.deliver_delta("b", d2) == SyncStatus.BUFFERED
        assert self.checked.pending_delta_count("b") == 2

        assert self.checked.deliver_delta("b", d1) == SyncStatus.APPLIED
        assert self.checked.pending_delta_count("b") == 0
        assert self.checked.causal_seq("b", "a") == 3
        assert self.checked.get("b", "k1") == "v2"
        assert self.checked.get("b", "k2") is None
        assert self.checked.deliver_delta("b", d1) == SyncStatus.IGNORED
        assert self.checked.merkle_root("a") == self.checked.merkle_root("b")

        d_b1 = self.checked.put("b", "k3", "vb1")
        assert self.checked.deliver_delta("c", d_b1) == SyncStatus.BUFFERED
        sum_ac = self.checked.sync_pair("a", "c")
        assert sum_ac.applied >= 3
        assert self.checked.pending_delta_count("c") == 0
        assert self.checked.get("c", "k3") == "vb1"
        assert self.checked.get("c", "k1") == "v2"

    def test_batch_concurrent_tiebreak_and_compaction(self) -> None:
        self.checked.register_replica("a")
        self.checked.register_replica("b")

        batch = self.checked.apply_batch(
            "a",
            [
                BatchMutation(key="k1", value="a1"),
                BatchMutation(key="k2", value=None),
                BatchMutation(key="k3", value="a3"),
            ],
        )
        assert len(batch) == 3
        assert self.checked.tombstone_count("a") == 1

        self.checked.put("b", "k1", "b1")
        self.checked.put("b", "k4", "b4")

        self_sync = self.checked.sync_pair("a", "a")
        assert self_sync.applied == 0
        assert self_sync.buffered == 0
        assert self_sync.ignored == 0

        sum_ab = self.checked.sync_pair("a", "b")
        sum_ba = self.checked.sync_pair("b", "a")
        assert sum_ab.merkle_root == sum_ba.merkle_root
        assert self.checked.get("a", "k1") == self.checked.get("b", "k1")
        assert self.checked.get("a", "k2") is None
        assert self.checked.get("b", "k2") is None
        assert self.checked.get("a", "k4") == "b4"

        pruned = self.checked.compact_tombstones("a", [("a", 3), ("b", 2)])
        assert pruned == 1
        assert self.checked.tombstone_count("a") == 0
        assert self.checked.watermark_seq("a", "a") == 3
        assert self.checked.watermark_seq("a", "b") == 2

        stale = SyncDelta(origin="a", seq=2, deps=(), key="k2", value="resurrected", tombstone=False)
        assert self.checked.deliver_delta("a", stale) == SyncStatus.IGNORED
        assert self.checked.get("a", "k2") is None

    def test_transitive_causal_ordering_across_omitted_origin_dep(self) -> None:
        self.checked.register_replica("a")
        self.checked.register_replica("b")
        self.checked.register_replica("c")
        self.checked.register_replica("d")

        d_b1 = self.checked.put("b", "kb", "vb")
        d_c1 = self.checked.put("c", "kc", "vc")
        assert self.checked.deliver_delta("a", d_b1) == SyncStatus.APPLIED
        assert self.checked.deliver_delta("a", d_c1) == SyncStatus.APPLIED

        d_ext1 = SyncDelta(
            origin="ext",
            seq=1,
            deps=(("b", 1), ("c", 1)),
            key="k_seq",
            value="v1",
            tombstone=False,
        )
        d_ext2 = SyncDelta(
            origin="ext",
            seq=2,
            deps=(),
            key="k_seq",
            value="v2",
            tombstone=False,
        )
        assert self.checked.deliver_delta("a", d_ext1) == SyncStatus.APPLIED
        assert self.checked.deliver_delta("a", d_ext2) == SyncStatus.APPLIED
        assert self.checked.causal_seq("a", "ext") == 2
        assert self.checked.get("a", "k_seq") == "v2"

        summary = self.checked.sync_pair("a", "d")
        assert summary.applied >= 4
        assert self.checked.get("d", "k_seq") == "v2"
        assert self.checked.merkle_root("d") == self.checked.merkle_root("a")

    def test_out_of_order_external_deltas_do_not_regress_newer_version(self) -> None:
        self.checked.register_replica("a")

        d2 = SyncDelta(
            origin="ext",
            seq=2,
            deps=(),
            key="k_ooo",
            value="v2",
            tombstone=False,
        )
        d1 = SyncDelta(
            origin="ext",
            seq=1,
            deps=(),
            key="k_ooo",
            value="v1",
            tombstone=False,
        )
        assert self.checked.deliver_delta("a", d2) == SyncStatus.APPLIED
        assert self.checked.get("a", "k_ooo") == "v2"

        assert self.checked.deliver_delta("a", d1) == SyncStatus.APPLIED
        assert self.checked.causal_seq("a", "ext") == 2
        assert self.checked.get("a", "k_ooo") == "v2"

    def test_sync_pair_across_compacted_tombstone_history(self) -> None:
        self.checked.register_replica("a")
        self.checked.register_replica("b")

        self.checked.put("a", "k_old", "v_old")
        self.checked.delete("a", "k_old")
        pruned = self.checked.compact_tombstones("a", [("a", 2)])
        assert pruned == 1
        assert self.checked.tombstone_count("a") == 0

        self.checked.put("a", "k_new", "v_new")
        summary = self.checked.sync_pair("a", "b")
        assert summary.applied >= 1
        assert self.checked.pending_delta_count("b") == 0
        assert self.checked.causal_seq("b", "a") == 3
        assert self.checked.get("b", "k_new") == "v_new"
        assert self.checked.get("b", "k_old") is None

    def test_sync_pair_drains_pre_buffered_delta(self) -> None:
        self.checked.register_replica("a")
        self.checked.register_replica("b")

        self.checked.put("a", "k1", "v1")
        d2 = self.checked.put("a", "k2", "v2")

        assert self.checked.deliver_delta("b", d2) == SyncStatus.BUFFERED
        assert self.checked.pending_delta_count("b") == 1

        summary = self.checked.sync_pair("a", "b")
        assert summary.applied >= 1
        assert self.checked.pending_delta_count("b") == 0
        assert self.checked.causal_seq("b", "a") == 2
        assert self.checked.get("b", "k1") == "v1"
        assert self.checked.get("b", "k2") == "v2"
        assert self.checked.merkle_root("a") == self.checked.merkle_root("b")

    def test_sync_pair_ignores_uncompacted_tombstone_dominated_by_target_watermark(self) -> None:
        self.checked.register_replica("a")
        self.checked.register_replica("b")

        d1 = self.checked.put("a", "k1", "v1")
        d2 = self.checked.delete("a", "k1")
        assert self.checked.tombstone_count("a") == 1

        assert self.checked.deliver_delta("b", d1) == SyncStatus.APPLIED
        assert self.checked.deliver_delta("b", d2) == SyncStatus.APPLIED
        pruned = self.checked.compact_tombstones("b", [("a", 2)])
        assert pruned == 1
        assert self.checked.tombstone_count("b") == 0
        assert self.checked.watermark_seq("b", "a") == 2

        before_root_b = self.checked.merkle_root("b")
        summary = self.checked.sync_pair("a", "b")
        assert summary.applied == 0
        assert summary.buffered == 0
        assert self.checked.get("b", "k1") is None
        assert self.checked.tombstone_count("b") == 0
        assert self.checked.watermark_seq("b", "a") == 2
        assert self.checked.merkle_root("b") == before_root_b

    def test_compact_tombstones_preserves_concurrent_live_winner(self) -> None:
        self.checked.register_replica("a")
        self.checked.register_replica("b")

        d_del = self.checked.delete("a", "k1")
        d_put = self.checked.put("b", "k1", "winner")

        assert self.checked.deliver_delta("a", d_put) == SyncStatus.APPLIED
        assert self.checked.deliver_delta("b", d_del) == SyncStatus.APPLIED
        assert self.checked.get("a", "k1") == "winner"
        assert self.checked.get("b", "k1") == "winner"

        before_tombs_a = self.checked.tombstone_count("a")
        pruned_a = self.checked.compact_tombstones("a", [("a", 1)])
        assert pruned_a == before_tombs_a
        assert self.checked.tombstone_count("a") == 0
        assert self.checked.get("a", "k1") == "winner"

        before_tombs_b = self.checked.tombstone_count("b")
        pruned_b = self.checked.compact_tombstones("b", [("a", 1)])
        assert pruned_b == before_tombs_b
        assert self.checked.tombstone_count("b") == 0
        assert self.checked.get("b", "k1") == "winner"

    def test_dominated_buffered_delta_pruned_during_barrier_drain(self) -> None:
        self.checked.register_replica("f")
        self.checked.apply_batch("f", [BatchMutation(key="kf", value="vf")])
        self.checked.register_replica("ext")

        future_self = SyncDelta(
            origin="ext",
            seq=2,
            deps=(("ext", 1),),
            key="k_dom",
            value="v_stale_buffered",
            tombstone=False,
        )
        assert self.checked.deliver_delta("ext", future_self) == SyncStatus.BUFFERED
        assert self.checked.pending_delta_count("ext") == 1

        self.checked.apply_batch("ext", [BatchMutation(key="k_dom", value="v_local1")])
        self.checked.apply_batch("ext", [BatchMutation(key="k_other", value="v_local2")])
        assert self.checked.causal_seq("ext", "ext") == 2

        summary = self.checked.sync_pair("f", "ext")
        assert summary.applied >= 1
        assert self.checked.pending_delta_count("ext") == 0
        assert self.checked.get("ext", "k_dom") == "v_local1"
        assert self.checked.get("ext", "k_other") == "v_local2"
        assert self.checked.get("ext", "kf") == "vf"

    def test_sync_pair_identical_distinct_replicas_is_noop(self) -> None:
        self.checked.register_replica("a")
        self.checked.register_replica("b")

        empty_root = self.checked.merkle_root("b")
        assert self.checked.merkle_root("a") == empty_root
        empty_sync = self.checked.sync_pair("a", "b")
        assert empty_sync == SyncSummary(
            applied=0, buffered=0, ignored=0, merkle_root=empty_root
        )

        self.checked.put("a", "k1", "v1")
        self.checked.put("b", "k2", "v2")
        self.checked.sync_pair("a", "b")
        self.checked.sync_pair("b", "a")

        converged_root = self.checked.merkle_root("b")
        assert self.checked.merkle_root("a") == converged_root
        noop_sync = self.checked.sync_pair("a", "b")
        assert noop_sync == SyncSummary(
            applied=0, buffered=0, ignored=0, merkle_root=converged_root
        )
        assert self.checked.get("b", "k1") == "v1"
        assert self.checked.get("b", "k2") == "v2"

    def test_register_duplicate_replica_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(DuplicateReplicaError).register_replica("r1")

    def test_put_unknown_replica_raises(self) -> None:
        self.checked.violating(UnknownReplicaError).put("missing", "k1", "v1")

    def test_put_empty_key_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(InvalidKeyError).put("r1", "", "v1")

    def test_delete_unknown_replica_raises(self) -> None:
        self.checked.violating(UnknownReplicaError).delete("missing", "k1")

    def test_delete_empty_key_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(InvalidKeyError).delete("r1", "")

    def test_apply_batch_unknown_replica_raises(self) -> None:
        self.checked.violating(UnknownReplicaError).apply_batch(
            "missing", [BatchMutation(key="k1", value="v1")]
        )

    def test_apply_batch_empty_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(InvalidBatchError).apply_batch("r1", [])

    def test_apply_batch_duplicate_keys_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(InvalidBatchError).apply_batch(
            "r1",
            [BatchMutation(key="k1", value="v1"), BatchMutation(key="k1", value="v2")],
        )

    def test_apply_batch_empty_key_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(InvalidKeyError).apply_batch(
            "r1", [BatchMutation(key="", value="v1")]
        )

    def test_deliver_delta_unknown_replica_raises(self) -> None:
        delta = SyncDelta(origin="r1", seq=1, deps=(), key="k1", value="v1", tombstone=False)
        self.checked.violating(UnknownReplicaError).deliver_delta("missing", delta)

    def test_sync_pair_unknown_source_raises(self) -> None:
        self.checked.register_replica("r2")
        self.checked.violating(UnknownReplicaError).sync_pair("missing", "r2")

    def test_sync_pair_unknown_target_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(UnknownReplicaError).sync_pair("r1", "missing")

    def test_compact_tombstones_unknown_replica_raises(self) -> None:
        self.checked.violating(UnknownReplicaError).compact_tombstones("missing", [])

    def test_compact_tombstones_negative_seq_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(InvalidWatermarkError).compact_tombstones("r1", [("r1", -1)])

    def test_compact_tombstones_exceeds_causal_seq_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.violating(InvalidWatermarkError).compact_tombstones("r1", [("r1", 1)])

    def test_compact_tombstones_regressive_watermark_raises(self) -> None:
        self.checked.register_replica("r1")
        self.checked.put("r1", "k1", "v1")
        self.checked.compact_tombstones("r1", [("r1", 1)])
        self.checked.violating(InvalidWatermarkError).compact_tombstones("r1", [("r1", 0)])

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:54:44Z
# LAST_CHANGED: 2026-11-19T02:53:32Z
# CHANGES:
# - [2026-11-19T02:35:35Z] [kind:new] [Lines: 1-2, 5-7, 11-193, 393-460] [Scope: CrdtClusterImplStateMachine,make_sut,CrdtClusterImplFuzzTest,TestCrdtClusterImplReal] Delta: Implement CrdtClusterImplStateMachine, make_sut, CrdtClusterImplFuzzTest, and TestCrdtClusterImplReal | Why: Bind CrdtClusterStateMachine to CrdtClusterImpl and verify contracts, error guards, and convergence
# - [2026-11-19T02:45:32Z] [kind:fix] [Lines: 194-340] [Scope: TestCrdtClusterImplReal] Delta: Add 6 deterministic real-SUT scenario tests in TestCrdtClusterImplReal covering transitive origin deps, out-of-order lower-seq deltas, compacted history sync, barrier draining via sync, watermark-dominated sync ignore, and live-winner tombstone GC | Why: Resolve pretense_coverage feedback for missing deterministic low/mesh_sync.pyi scenario coverage
# - [2026-11-19T02:48:56Z] [kind:fix] [Lines: 341-367] [Scope: TestCrdtClusterImplReal.test_dominated_buffered_delta_pruned_during_barrier_drain] Delta: Add test_dominated_buffered_delta_pruned_during_barrier_drain regression test in TestCrdtClusterImplReal | Why: Resolve pretense_qa feedback for dominated buffered delta drain path regression
# - [2026-11-19T02:53:32Z] [kind:fix] [Lines: 368-392] [Scope: TestCrdtClusterImplReal.test_sync_pair_identical_distinct_replicas_is_noop] Delta: Add test_sync_pair_identical_distinct_replicas_is_noop to TestCrdtClusterImplReal | Why: Resolve pretense_coverage feedback for sync_pair between distinct replicas with identical Merkle roots
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T02:54:44Z
# PRETENSE_QA_AUDIT: 2026-11-19T02:54:21Z
# PRE_REQ_AUDIT: 2026-11-19T02:53:43Z
# --- END AUTOFAB METADATA ---


# === File: mesh_sync_pretense.py ===
"""Pretense interface specification, synthesized fake, and property fuzzing for mesh_sync."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import unittest

from pretense import (
    StateMachine,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case

from mesh_sync_gemini_flash_2.parts.mesh_sync.lib.mesh_sync import (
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


def delta_rank(delta: SyncDelta) -> Tuple[int, str, int, int, str]:
    """Computes a deterministic causal-respecting total order rank for a SyncDelta."""
    clock: Dict[str, int] = {}
    for actor, seq in delta.deps:
        prev = clock.get(actor, 0)
        if seq > prev:
            clock[actor] = seq
    origin_prev = clock.get(delta.origin, 0)
    if delta.seq > origin_prev:
        clock[delta.origin] = delta.seq
    lamport_sum = sum(clock.values())
    tomb_flag = 1 if delta.tombstone else 0
    val_str = "" if delta.value is None else delta.value
    return (lamport_sum, delta.origin, delta.seq, tomb_flag, val_str)


# ==============================================================================
# 1. Stateless Interface State Machine Specification
# ==============================================================================


class CrdtClusterStateMachine(StateMachine[Any]):
    """Stateless Pretense specification for CrdtCluster."""

    def valid_delta_candidates(self, replica_id: str) -> List[SyncDelta]:
        """Builds deterministic external causal, dominated, and buffered SyncDelta candidates."""
        rids = list(self.inner_replica_ids())
        if not rids or replica_id not in rids:
            return [
                SyncDelta(
                    origin="ext",
                    seq=1,
                    deps=(),
                    key="ext_k1",
                    value="ext_v1",
                    tombstone=False,
                )
            ]
        cur_seq = self.inner_causal_seq(replica_id, "ext")
        candidates: List[SyncDelta] = []
        if cur_seq >= 1:
            is_tomb = cur_seq % 2 == 0
            candidates.append(
                SyncDelta(
                    origin="ext",
                    seq=cur_seq,
                    deps=(("ext", cur_seq - 1),) if cur_seq > 1 else (),
                    key=f"ext_k{cur_seq}",
                    value=None if is_tomb else f"ext_v{cur_seq}",
                    tombstone=is_tomb,
                )
            )
        next_seq = cur_seq + 1
        next_deps = (("ext", cur_seq),) if cur_seq > 0 else ()
        next_tomb = next_seq % 2 == 0
        candidates.append(
            SyncDelta(
                origin="ext",
                seq=next_seq,
                deps=next_deps,
                key=f"ext_k{next_seq}",
                value=None if next_tomb else f"ext_v{next_seq}",
                tombstone=next_tomb,
            )
        )
        future_seq = cur_seq + 2
        future_tomb = future_seq % 2 == 0
        candidates.append(
            SyncDelta(
                origin="ext",
                seq=future_seq,
                deps=(("ext", next_seq),),
                key=f"ext_k{future_seq}",
                value=None if future_tomb else f"ext_v{future_seq}",
                tombstone=future_tomb,
            )
        )
        return candidates

    def valid_watermark_candidates(self, replica_id: str) -> List[List[Tuple[str, int]]]:
        """Builds valid non-regressive watermark candidates bounded by causal_seq."""
        rids = list(self.inner_replica_ids())
        if replica_id not in rids:
            return [[]]
        actors = sorted(set(rids) | {"ext"})
        candidates: List[List[Tuple[str, int]]] = [[]]
        full: List[Tuple[str, int]] = []
        for actor in actors:
            c_seq = self.inner_causal_seq(replica_id, actor)
            w_seq = self.inner_watermark_seq(replica_id, actor)
            full.append((actor, c_seq))
            candidates.append([(actor, c_seq)])
            candidates.append([(actor, w_seq)])
            if c_seq > w_seq:
                candidates.append([(actor, c_seq - 1)])
        candidates.append(full)
        return candidates

    @transition(CrdtCluster.register_replica)
    def register_replica(self, replica_id: str) -> None:
        """Registers a new replica with empty state, frontier, buffer, and watermark."""
        require_arg(len(replica_id) > 0)
        require_arg(replica_id not in self.inner_replica_ids(), error=DuplicateReplicaError)  # [slug:mesh_sync.register.unique]
        before_ids = list(self.inner_replica_ids())
        ret = self.inner_register_replica(replica_id)
        after_ids = list(self.inner_replica_ids())
        pending = self.inner_pending_delta_count(replica_id)
        tombstones = self.inner_tombstone_count(replica_id)
        seq = self.inner_causal_seq(replica_id, replica_id)
        wm = self.inner_watermark_seq(replica_id, replica_id)
        root = self.inner_merkle_root(replica_id)
        assert ret is None
        assert replica_id in after_ids  # [slug:mesh_sync.register.initial_state]
        assert after_ids == sorted(before_ids + [replica_id])  # [slug:mesh_sync.register.initial_state]
        assert pending == 0  # [slug:mesh_sync.register.initial_state]
        assert tombstones == 0  # [slug:mesh_sync.register.initial_state]
        assert seq == 0  # [slug:mesh_sync.register.initial_state]
        assert wm == 0  # [slug:mesh_sync.register.initial_state]
        assert len(root) > 0  # [slug:mesh_sync.register.initial_state]
        return ret

    def inner_register_replica(self, replica_id: str) -> None:
        ...

    @transition(CrdtCluster.put)
    def put(self, replica_id: str, key: str, value: str) -> SyncDelta:
        """Writes a key-value pair on replica_id and emits a causal SyncDelta."""
        valid(replica_id, lambda: list(self.inner_replica_ids()))
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.put.known_replica]
        require_arg(len(key) > 0, error=InvalidKeyError)  # [slug:mesh_sync.put.valid_key]
        before_seq = self.inner_causal_seq(replica_id, replica_id)
        before_val = self.inner_get(replica_id, key)
        before_root = self.inner_merkle_root(replica_id)
        ret = self.inner_put(replica_id, key, value)
        after_seq = self.inner_causal_seq(replica_id, replica_id)
        after_val = self.inner_get(replica_id, key)
        after_root = self.inner_merkle_root(replica_id)
        dep_bounds = [self.inner_causal_seq(replica_id, actor) for actor, _ in ret.deps]
        assert after_seq == before_seq + 1  # [slug:mesh_sync.put.causal_update]
        assert after_val == value  # [slug:mesh_sync.put.causal_update]
        assert len(after_root) > 0  # [slug:mesh_sync.put.causal_update]
        assert (before_val == value) or (after_root != before_root)  # [slug:mesh_sync.put.causal_update]
        assert ret.origin == replica_id  # [slug:mesh_sync.put.causal_update]
        assert ret.seq == before_seq + 1  # [slug:mesh_sync.put.causal_update]
        assert ret.key == key  # [slug:mesh_sync.put.causal_update]
        assert ret.value == value  # [slug:mesh_sync.put.causal_update]
        assert ret.tombstone is False  # [slug:mesh_sync.put.causal_update]
        assert all(
            dep_seq >= 0 and (dep_actor != replica_id or dep_seq <= before_seq) and dep_seq <= dep_bounds[idx]
            for idx, (dep_actor, dep_seq) in enumerate(ret.deps)
        )  # [slug:mesh_sync.put.causal_update]
        return ret

    def inner_put(self, replica_id: str, key: str, value: str) -> SyncDelta:
        ...

    @transition(CrdtCluster.delete)
    def delete(self, replica_id: str, key: str) -> SyncDelta:
        """Deletes key on replica_id by recording a causal tombstone and emits a SyncDelta."""
        valid(replica_id, lambda: list(self.inner_replica_ids()))
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.delete.known_replica]
        require_arg(len(key) > 0, error=InvalidKeyError)  # [slug:mesh_sync.delete.valid_key]
        before_seq = self.inner_causal_seq(replica_id, replica_id)
        before_val = self.inner_get(replica_id, key)
        before_tombstones = self.inner_tombstone_count(replica_id)
        before_root = self.inner_merkle_root(replica_id)
        ret = self.inner_delete(replica_id, key)
        after_seq = self.inner_causal_seq(replica_id, replica_id)
        after_val = self.inner_get(replica_id, key)
        after_tombstones = self.inner_tombstone_count(replica_id)
        after_root = self.inner_merkle_root(replica_id)
        assert after_seq == before_seq + 1  # [slug:mesh_sync.delete.tombstone]
        assert after_val is None  # [slug:mesh_sync.delete.tombstone]
        assert after_tombstones >= 1  # [slug:mesh_sync.delete.tombstone]
        assert (before_val is None) or (after_tombstones >= before_tombstones + 1)  # [slug:mesh_sync.delete.tombstone]
        assert len(after_root) > 0  # [slug:mesh_sync.delete.tombstone]
        assert (before_val is None) or (after_root != before_root)  # [slug:mesh_sync.delete.tombstone]
        assert ret.origin == replica_id  # [slug:mesh_sync.delete.tombstone]
        assert ret.seq == before_seq + 1  # [slug:mesh_sync.delete.tombstone]
        assert ret.key == key  # [slug:mesh_sync.delete.tombstone]
        assert ret.value is None  # [slug:mesh_sync.delete.tombstone]
        assert ret.tombstone is True  # [slug:mesh_sync.delete.tombstone]
        return ret

    def inner_delete(self, replica_id: str, key: str) -> SyncDelta:
        ...

    @transition(CrdtCluster.apply_batch)
    def apply_batch(
        self, replica_id: str, mutations: Sequence[BatchMutation]
    ) -> Sequence[SyncDelta]:
        """Atomically applies a non-empty sequence of unique-key mutations on replica_id."""
        valid(replica_id, lambda: list(self.inner_replica_ids()))
        valid(
            mutations,
            lambda: [
                [BatchMutation(key="k1", value="v1")],
                [BatchMutation(key="k1", value="v2"), BatchMutation(key="k2", value=None)],
                [BatchMutation(key="k2", value="v3"), BatchMutation(key="k3", value="v4")],
            ],
        )
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.batch.known_replica]
        require_arg(
            len(mutations) > 0 and len({m.key for m in mutations}) == len(mutations),
            error=InvalidBatchError,
        )  # [slug:mesh_sync.batch.valid_batch]
        require_arg(
            all(len(m.key) > 0 for m in mutations),
            error=InvalidKeyError,
        )  # [slug:mesh_sync.batch.valid_keys]
        before_seq = self.inner_causal_seq(replica_id, replica_id)
        before_vals = [self.inner_get(replica_id, m.key) for m in mutations]
        before_root = self.inner_merkle_root(replica_id)
        ret = self.inner_apply_batch(replica_id, mutations)
        after_seq = self.inner_causal_seq(replica_id, replica_id)
        after_vals = [self.inner_get(replica_id, m.key) for m in mutations]
        after_root = self.inner_merkle_root(replica_id)
        expected_vals = [m.value for m in mutations]
        assert len(ret) == len(mutations)  # [slug:mesh_sync.batch.atomic_apply]
        assert after_seq == before_seq + len(mutations)  # [slug:mesh_sync.batch.atomic_apply]
        assert after_vals == expected_vals  # [slug:mesh_sync.batch.atomic_apply]
        assert len(after_root) > 0  # [slug:mesh_sync.batch.atomic_apply]
        assert (before_vals == expected_vals) or (after_root != before_root)  # [slug:mesh_sync.batch.atomic_apply]
        assert all(
            delta.origin == replica_id
            and delta.seq == before_seq + idx + 1
            and delta.key == mutations[idx].key
            and delta.value == mutations[idx].value
            and delta.tombstone == (mutations[idx].value is None)
            for idx, delta in enumerate(ret)
        )  # [slug:mesh_sync.batch.atomic_apply]
        return ret

    def inner_apply_batch(
        self, replica_id: str, mutations: Sequence[BatchMutation]
    ) -> Sequence[SyncDelta]:
        ...

    @transition(CrdtCluster.deliver_delta)
    def deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus:
        """Delivers an external SyncDelta to replica_id, enforcing causal barrier and watermark safety."""
        valid(replica_id, lambda: list(self.inner_replica_ids()))
        valid(delta, lambda: self.valid_delta_candidates(replica_id))
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.deliver.known_replica]
        require_arg(len(delta.origin) > 0)
        require_arg(delta.seq >= 1)
        require_arg(len(delta.key) > 0)
        require_arg((delta.tombstone and delta.value is None) or (not delta.tombstone and delta.value is not None))
        require_arg(
            all(
                len(actor) > 0 and seq >= 0 and (actor != delta.origin or seq < delta.seq)
                for actor, seq in delta.deps
            )
        )
        before_origin_seq = self.inner_causal_seq(replica_id, delta.origin)
        before_origin_wm = self.inner_watermark_seq(replica_id, delta.origin)
        before_pending = self.inner_pending_delta_count(replica_id)
        before_tombstones = self.inner_tombstone_count(replica_id)
        before_val = self.inner_get(replica_id, delta.key)
        before_root = self.inner_merkle_root(replica_id)
        dep_exceeds = any(
            dep_seq > self.inner_causal_seq(replica_id, dep_actor)
            for dep_actor, dep_seq in delta.deps
        )
        ret = self.inner_deliver_delta(replica_id, delta)
        after_origin_seq = self.inner_causal_seq(replica_id, delta.origin)
        after_pending = self.inner_pending_delta_count(replica_id)
        after_tombstones = self.inner_tombstone_count(replica_id)
        after_val = self.inner_get(replica_id, delta.key)
        after_root = self.inner_merkle_root(replica_id)
        dominated = (delta.seq <= before_origin_seq) or (delta.seq <= before_origin_wm)
        untouched = (before_pending == 0) and (before_val is None) and (before_tombstones == 0)
        assert (not dominated) or (ret == SyncStatus.IGNORED)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (not dominated) or (after_val == before_val)  # [slug:mesh_sync.no_resurrection]
        assert (not dominated) or (after_pending == before_pending)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (not dominated) or (after_root == before_root)  # [slug:mesh_sync.deliver.causal_or_buffer] [slug:mesh_sync.no_resurrection]
        assert (dominated or not dep_exceeds) or (ret == SyncStatus.BUFFERED)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or not dep_exceeds) or (after_pending >= before_pending)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or not dep_exceeds) or (after_val == before_val)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or not dep_exceeds) or (after_root == before_root)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or dep_exceeds) or (ret == SyncStatus.APPLIED)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or dep_exceeds) or (after_pending <= before_pending)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or dep_exceeds) or (after_origin_seq >= before_origin_seq)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or dep_exceeds or delta.seq != before_origin_seq + 1) or (after_origin_seq >= delta.seq)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or dep_exceeds or not untouched or delta.tombstone) or (after_val == delta.value)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or dep_exceeds or not untouched or not delta.tombstone) or (after_val is None and after_tombstones >= 1)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or dep_exceeds or not untouched) or (after_root != before_root)  # [slug:mesh_sync.deliver.causal_or_buffer]
        assert (dominated or dep_exceeds) or (len(after_root) > 0)  # [slug:mesh_sync.deliver.causal_or_buffer]
        return ret

    def inner_deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus:
        ...

    @transition(CrdtCluster.sync_pair)
    def sync_pair(self, source_id: str, target_id: str) -> SyncSummary:
        """Synchronizes missing causal state from source_id to target_id using Merkle bucket comparison."""
        valid(source_id, lambda: list(self.inner_replica_ids()))
        valid(target_id, lambda: list(self.inner_replica_ids()))
        require_arg(source_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.sync.known_replicas]
        require_arg(target_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.sync.known_replicas]
        rids = list(self.inner_replica_ids())
        actors = sorted(set(rids) | {"ext"})
        before_target_root = self.inner_merkle_root(target_id)
        before_source_seqs = {a: self.inner_causal_seq(source_id, a) for a in actors}
        before_source_wms = {a: self.inner_watermark_seq(source_id, a) for a in actors}
        before_target_seqs = {a: self.inner_causal_seq(target_id, a) for a in actors}
        before_target_wms = {a: self.inner_watermark_seq(target_id, a) for a in actors}
        before_source_pending = self.inner_pending_delta_count(source_id)
        before_target_pending = self.inner_pending_delta_count(target_id)
        before_target_tombstones = self.inner_tombstone_count(target_id)
        ret = self.inner_sync_pair(source_id, target_id)
        after_target_root = self.inner_merkle_root(target_id)
        after_source_root = self.inner_merkle_root(source_id)
        after_source_seqs = {a: self.inner_causal_seq(source_id, a) for a in actors}
        after_source_wms = {a: self.inner_watermark_seq(source_id, a) for a in actors}
        after_target_seqs = {a: self.inner_causal_seq(target_id, a) for a in actors}
        after_target_wms = {a: self.inner_watermark_seq(target_id, a) for a in actors}
        after_source_pending = self.inner_pending_delta_count(source_id)
        after_target_pending = self.inner_pending_delta_count(target_id)
        after_source_tombstones = self.inner_tombstone_count(source_id)
        after_target_tombstones = self.inner_tombstone_count(target_id)
        target_is_empty = (
            all(before_target_seqs[a] == 0 and before_target_wms[a] == 0 for a in actors)
            and before_target_pending == 0
            and before_target_tombstones == 0
        )
        source_is_nonempty_uncompacted = (
            any(before_source_seqs[a] > 0 for a in actors)
            and all(before_source_wms[a] == 0 for a in actors)
            and before_source_pending == 0
        )
        has_uncompacted_missing = (
            source_id != target_id
            and before_source_pending == 0
            and any(
                before_source_seqs[a] > max(before_target_seqs[a], before_target_wms[a], before_source_wms[a])
                for a in actors
            )
        )
        converged = (
            all(
                after_source_seqs[a] == after_target_seqs[a]
                and after_source_wms[a] == after_target_wms[a]
                for a in actors
            )
            and after_source_tombstones == after_target_tombstones
            and after_source_pending == 0
            and after_target_pending == 0
        )
        assert ret.merkle_root == after_target_root  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert ret.applied >= 0 and ret.buffered >= 0 and ret.ignored >= 0  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert (source_id != target_id) or (
            ret.applied == 0 and ret.buffered == 0 and ret.ignored == 0 and after_target_root == before_target_root
        )  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert all(after_target_seqs[a] >= before_target_seqs[a] for a in actors)  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert all(after_target_wms[a] == before_target_wms[a] for a in actors)  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert all(after_source_seqs[a] == before_source_seqs[a] for a in actors)  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert all(after_source_wms[a] == before_source_wms[a] for a in actors)  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert (not has_uncompacted_missing) or (ret.applied + ret.buffered >= 1)  # [slug:mesh_sync.sync.merkle_anti_entropy]
        assert (not (source_id != target_id and target_is_empty and source_is_nonempty_uncompacted)) or (
            ret.applied >= 1
            and after_target_root != before_target_root
            and after_target_root == after_source_root
            and all(after_target_seqs[a] >= before_source_seqs[a] for a in actors)
        )  # [slug:mesh_sync.sync.merkle_anti_entropy] [slug:mesh_sync.causal_convergence]
        assert (not converged) or (after_target_root == after_source_root)  # [slug:mesh_sync.causal_convergence]
        return ret

    def inner_sync_pair(self, source_id: str, target_id: str) -> SyncSummary:
        ...

    @transition(CrdtCluster.compact_tombstones)
    def compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        """Advances tombstone GC watermark and prunes tombstones causally dominated by watermark."""
        valid(replica_id, lambda: list(self.inner_replica_ids()))
        valid(watermark, lambda: self.valid_watermark_candidates(replica_id))
        require_arg(replica_id in self.inner_replica_ids(), error=UnknownReplicaError)  # [slug:mesh_sync.compact.known_replica]
        require_arg(
            all(
                seq >= 0
                and seq >= self.inner_watermark_seq(replica_id, actor_id)
                and seq <= self.inner_causal_seq(replica_id, actor_id)
                for actor_id, seq in watermark
            ),
            error=InvalidWatermarkError,
        )  # [slug:mesh_sync.compact.valid_watermark]
        rids = list(self.inner_replica_ids())
        before_tombstones = self.inner_tombstone_count(replica_id)
        before_root = self.inner_merkle_root(replica_id)
        before_wms = {
            actor_id: self.inner_watermark_seq(replica_id, actor_id)
            for actor_id, _ in watermark
        }
        expected_wms: Dict[str, int] = dict(before_wms)
        for actor_id, seq in watermark:
            if seq > expected_wms[actor_id]:
                expected_wms[actor_id] = seq
        tracked_actors = sorted(set(rids) | {actor_id for actor_id, _ in watermark})
        before_seqs = {
            actor_id: self.inner_causal_seq(replica_id, actor_id)
            for actor_id in tracked_actors
        }
        ret = self.inner_compact_tombstones(replica_id, watermark)
        after_tombstones = self.inner_tombstone_count(replica_id)
        after_root = self.inner_merkle_root(replica_id)
        after_wms = {
            actor_id: self.inner_watermark_seq(replica_id, actor_id)
            for actor_id, _ in watermark
        }
        after_seqs = {
            actor_id: self.inner_causal_seq(replica_id, actor_id)
            for actor_id in tracked_actors
        }
        assert ret >= 0  # [slug:mesh_sync.compact.prune]
        assert after_tombstones == before_tombstones - ret  # [slug:mesh_sync.compact.prune]
        assert all(
            after_wms[actor_id] == expected_wms[actor_id]
            for actor_id, _ in watermark
        )  # [slug:mesh_sync.compact.prune]
        assert (ret == 0) or (after_root != before_root)  # [slug:mesh_sync.compact.prune]
        assert after_seqs == before_seqs  # [slug:mesh_sync.compact.prune]
        return ret

    def inner_compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        ...

    def inner_replica_ids(self) -> Sequence[str]:
        ...

    def inner_get(self, replica_id: str, key: str) -> Optional[str]:
        ...

    def inner_merkle_root(self, replica_id: str) -> str:
        ...

    def inner_pending_delta_count(self, replica_id: str) -> int:
        ...

    def inner_tombstone_count(self, replica_id: str) -> int:
        ...

    def inner_causal_seq(self, replica_id: str, actor_id: str) -> int:
        ...

    def inner_watermark_seq(self, replica_id: str, actor_id: str) -> int:
        ...


# ==============================================================================
# 2. Stateful In-Memory Fake State Machine & Seeding
# ==============================================================================


@dataclass
class ReplicaState:
    """In-memory state of a single CRDT replica."""

    live: Dict[str, str] = field(default_factory=dict)
    tombstones: Dict[str, Tuple[str, int]] = field(default_factory=dict)
    key_ranks: Dict[str, Tuple[int, str, int, int, str]] = field(default_factory=dict)
    causal_seq: Dict[str, int] = field(default_factory=dict)
    watermark: Dict[str, int] = field(default_factory=dict)
    seen_dots: Set[Tuple[str, int]] = field(default_factory=set)
    applied_deltas: List[SyncDelta] = field(default_factory=list)
    buffer: List[SyncDelta] = field(default_factory=list)


@dataclass
class CrdtClusterState:
    """Canonical model state for CrdtCluster fake."""

    replicas: Dict[str, ReplicaState] = field(default_factory=dict)


class CrdtClusterFakeStateMachine(CrdtClusterStateMachine):
    """Stateful in-memory fake implementation of CrdtCluster."""

    def make_initial_state(self) -> CrdtClusterState:
        """Constructs empty baseline state for direct make_crdt_cluster_fake calls."""
        return CrdtClusterState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        """Seeds multi-replica initial state for Hypothesis fuzzing."""
        self.inner_register_replica("r1")
        self.inner_register_replica("r2")
        self.inner_register_replica("r3")
        self.inner_put("r1", "k1", "v1")
        self.inner_put("r2", "k2", "v2")

    def _causal_deps(self, rep: ReplicaState) -> Tuple[Tuple[str, int], ...]:
        pairs: List[Tuple[str, int]] = []
        for actor in sorted(rep.causal_seq.keys()):
            seq = rep.causal_seq[actor]
            if seq > 0:
                pairs.append((actor, seq))
        return tuple(pairs)

    def _apply_delta_to_replica(self, rep: ReplicaState, delta: SyncDelta) -> None:
        dot = (delta.origin, delta.seq)
        rep.seen_dots.add(dot)
        rep.applied_deltas.append(delta)
        cur = rep.causal_seq.get(delta.origin, 0)
        if delta.seq == cur + 1:
            cur = delta.seq
            while (delta.origin, cur + 1) in rep.seen_dots:
                cur += 1
            rep.causal_seq[delta.origin] = cur
        rank = delta_rank(delta)
        prev_rank = rep.key_ranks.get(delta.key)
        if prev_rank is None or rank > prev_rank:
            rep.key_ranks[delta.key] = rank
            if delta.tombstone:
                rep.live.pop(delta.key, None)
                rep.tombstones[delta.key] = dot
            else:
                rep.tombstones.pop(delta.key, None)
                if delta.value is not None:
                    rep.live[delta.key] = delta.value

    def _deps_satisfied(self, rep: ReplicaState, delta: SyncDelta) -> bool:
        for actor, seq in delta.deps:
            if seq > rep.causal_seq.get(actor, 0):
                return False
        return True

    def _deliver_single(self, rep: ReplicaState, delta: SyncDelta) -> SyncStatus:
        dot = (delta.origin, delta.seq)
        if (
            delta.seq <= rep.causal_seq.get(delta.origin, 0)
            or delta.seq <= rep.watermark.get(delta.origin, 0)
            or dot in rep.seen_dots
        ):
            return SyncStatus.IGNORED
        if not self._deps_satisfied(rep, delta):
            if not any(b.origin == delta.origin and b.seq == delta.seq for b in rep.buffer):
                rep.buffer.append(delta)
            return SyncStatus.BUFFERED
        self._apply_delta_to_replica(rep, delta)
        progressed = True
        while progressed:
            progressed = False
            rep.buffer.sort(key=delta_rank)
            next_buffer: List[SyncDelta] = []
            applied_one = False
            for buffered in rep.buffer:
                b_dot = (buffered.origin, buffered.seq)
                if (
                    buffered.seq <= rep.causal_seq.get(buffered.origin, 0)
                    or buffered.seq <= rep.watermark.get(buffered.origin, 0)
                    or b_dot in rep.seen_dots
                ):
                    progressed = True
                    continue
                if not applied_one and self._deps_satisfied(rep, buffered):
                    self._apply_delta_to_replica(rep, buffered)
                    applied_one = True
                    progressed = True
                    continue
                next_buffer.append(buffered)
            rep.buffer = next_buffer
        return SyncStatus.APPLIED

    def inner_register_replica(self, replica_id: str) -> None:
        self.state.replicas[replica_id] = ReplicaState()

    def inner_put(self, replica_id: str, key: str, value: str) -> SyncDelta:
        rep = self.state.replicas[replica_id]
        deps = self._causal_deps(rep)
        next_seq = rep.causal_seq.get(replica_id, 0) + 1
        delta = SyncDelta(
            origin=replica_id,
            seq=next_seq,
            deps=deps,
            key=key,
            value=value,
            tombstone=False,
        )
        self._apply_delta_to_replica(rep, delta)
        return delta

    def inner_delete(self, replica_id: str, key: str) -> SyncDelta:
        rep = self.state.replicas[replica_id]
        deps = self._causal_deps(rep)
        next_seq = rep.causal_seq.get(replica_id, 0) + 1
        delta = SyncDelta(
            origin=replica_id,
            seq=next_seq,
            deps=deps,
            key=key,
            value=None,
            tombstone=True,
        )
        self._apply_delta_to_replica(rep, delta)
        return delta

    def inner_apply_batch(
        self, replica_id: str, mutations: Sequence[BatchMutation]
    ) -> Sequence[SyncDelta]:
        deltas: List[SyncDelta] = []
        for mut in mutations:
            if mut.value is None:
                deltas.append(self.inner_delete(replica_id, mut.key))
            else:
                deltas.append(self.inner_put(replica_id, mut.key, mut.value))
        return deltas

    def inner_deliver_delta(self, replica_id: str, delta: SyncDelta) -> SyncStatus:
        rep = self.state.replicas[replica_id]
        return self._deliver_single(rep, delta)

    def inner_sync_pair(self, source_id: str, target_id: str) -> SyncSummary:
        if source_id == target_id:
            return SyncSummary(
                applied=0,
                buffered=0,
                ignored=0,
                merkle_root=self.inner_merkle_root(target_id),
            )
        src = self.state.replicas[source_id]
        tgt = self.state.replicas[target_id]
        applied = 0
        buffered = 0
        ignored = 0
        candidates = sorted(src.applied_deltas, key=delta_rank)
        for delta in candidates:
            if delta.seq <= tgt.causal_seq.get(delta.origin, 0) or (delta.origin, delta.seq) in tgt.seen_dots:
                continue
            status = self._deliver_single(tgt, delta)
            if status == SyncStatus.APPLIED:
                applied += 1
            elif status == SyncStatus.BUFFERED:
                buffered += 1
            elif status == SyncStatus.IGNORED:
                ignored += 1
        return SyncSummary(
            applied=applied,
            buffered=buffered,
            ignored=ignored,
            merkle_root=self.inner_merkle_root(target_id),
        )

    def inner_compact_tombstones(
        self, replica_id: str, watermark: Sequence[Tuple[str, int]]
    ) -> int:
        rep = self.state.replicas[replica_id]
        for actor_id, seq in watermark:
            cur = rep.watermark.get(actor_id, 0)
            if seq > cur:
                rep.watermark[actor_id] = seq
        pruned = 0
        for key in sorted(list(rep.tombstones.keys())):
            t_origin, t_seq = rep.tombstones[key]
            if t_seq <= rep.watermark.get(t_origin, 0):
                del rep.tombstones[key]
                pruned += 1
        return pruned

    def inner_replica_ids(self) -> Sequence[str]:
        return sorted(self.state.replicas.keys())

    def inner_get(self, replica_id: str, key: str) -> Optional[str]:
        return self.state.replicas[replica_id].live.get(key)

    def inner_merkle_root(self, replica_id: str) -> str:
        rep = self.state.replicas[replica_id]
        hasher = hashlib.sha256()
        for key in sorted(rep.live.keys()):
            hasher.update(f"L:{key}={rep.live[key]}\n".encode("utf-8"))
        for key in sorted(rep.tombstones.keys()):
            t_origin, t_seq = rep.tombstones[key]
            hasher.update(f"T:{key}@{t_origin}:{t_seq}\n".encode("utf-8"))
        return hasher.hexdigest()

    def inner_pending_delta_count(self, replica_id: str) -> int:
        return len(self.state.replicas[replica_id].buffer)

    def inner_tombstone_count(self, replica_id: str) -> int:
        return len(self.state.replicas[replica_id].tombstones)

    def inner_causal_seq(self, replica_id: str, actor_id: str) -> int:
        return self.state.replicas[replica_id].causal_seq.get(actor_id, 0)

    def inner_watermark_seq(self, replica_id: str, actor_id: str) -> int:
        return self.state.replicas[replica_id].watermark.get(actor_id, 0)


# ==============================================================================
# 3. Synthesized Fake, Factory, and Hypothesis Fuzz Test Case
# ==============================================================================

FakeCrdtCluster = synthesize_fake(CrdtClusterFakeStateMachine)


def make_crdt_cluster_fake(state: Optional[CrdtClusterState] = None) -> Any:
    """Constructs a synthesized CrdtCluster fake instance."""
    return FakeCrdtCluster(state=state)


FakeCrdtClusterFuzzTest = compile_hypothesis_test_case(
    CrdtClusterFakeStateMachine,
    name="FakeCrdtClusterFuzzTest",
)


# ==============================================================================
# 4. Fixed Fake Scenario Tests
# ==============================================================================


class TestCrdtClusterFake(unittest.TestCase):
    """Covers normal operation scenarios and multi-replica causal convergence on the fake."""

    def setUp(self) -> None:
        self.fake = make_crdt_cluster_fake()

    def test_causal_delivery_barrier_and_convergence(self) -> None:
        self.fake.register_replica("a")
        self.fake.register_replica("b")
        self.fake.register_replica("c")

        d1 = self.fake.put("a", "x", "1")
        d2 = self.fake.put("a", "x", "2")
        d3 = self.fake.delete("a", "y")

        # Deliver out of order on b: d2 buffered until d1 arrives.
        assert self.fake.deliver_delta("b", d2) == SyncStatus.BUFFERED
        assert self.fake.deliver_delta("b", d1) == SyncStatus.APPLIED
        assert self.fake.deliver_delta("b", d1) == SyncStatus.IGNORED
        assert self.fake.deliver_delta("b", d3) == SyncStatus.APPLIED

        # Deliver via batch and anti-entropy sync on c.
        batch_deltas = self.fake.apply_batch(
            "c",
            [BatchMutation(key="z1", value="9"), BatchMutation(key="z2", value=None)],
        )
        assert len(batch_deltas) == 2

        self_sync = self.fake.sync_pair("a", "a")
        assert self_sync.applied == 0 and self_sync.buffered == 0 and self_sync.ignored == 0

        sum_ab = self.fake.sync_pair("c", "a")
        assert sum_ab.applied == 2
        sum_bc = self.fake.sync_pair("a", "b")
        sum_cb = self.fake.sync_pair("b", "c")
        assert sum_bc.merkle_root == sum_cb.merkle_root

        pruned = self.fake.compact_tombstones("a", [("a", 3), ("c", 2)])
        assert pruned == 2
        stale = SyncDelta(origin="a", seq=1, deps=(), key="y", value="resurrected", tombstone=False)
        assert self.fake.deliver_delta("a", stale) == SyncStatus.IGNORED

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:38:54Z
# LAST_CHANGED: 2026-11-19T02:38:36Z
# CHANGES:
# - [2026-11-19T02:32:58Z] [kind:new] [Lines: 1-2, 6-7, 18-47, 50, 53-57, 59-65, 68-70, 72, 75-77, 83-84, 110-116, 118-119, 121-243, 246-254, 256-289, 291-299, 301-303, 305-313, 315-316, 320-332, 335, 343-344, 382-385, 397, 399-420, 422, 424-427, 437-438, 440-443, 448-450, 453, 456-482, 486, 489-787, del@12, del@13, del@14, del@16] [Scope: CrdtClusterStateMachine,CrdtClusterFakeStateMachine] Delta: Implement CrdtClusterStateMachine, CrdtClusterFakeStateMachine, FakeCrdtCluster, make_crdt_cluster_fake, FakeCrdtClusterFuzzTest, and TestCrdtClusterFake for mesh_sync | Why: Specify CrdtCluster causal CRDT preconditions, postconditions, and in-memory fake per low/mesh_sync.pyi
# - [2026-11-19T02:38:36Z] [kind:fix] [Lines: 58, 66-67, 71, 73-74, 78-82, 85-109, 117, 120, 244-245, 255, 290, 300, 304, 314, 317-319, 333-334, 336-342, 345-381, 386-396, 398, 421, 423, 428-436, 439, 444-447, 451-452, 454-455] [Scope: CrdtClusterStateMachine] Delta: Strengthen postconditions in sync_pair, deliver_delta, apply_batch, and compact_tombstones; use deterministic external actor deltas in valid_delta_candidates | Why: Resolve pretense_spec_qa feedback on anti-entropy transfer, causal convergence, APPLIED state/pending checks, batch merkle_root, and exact watermark advancement
# PRE_REQ_AUDIT: 2026-11-19T02:38:54Z
# --- END AUTOFAB METADATA ---

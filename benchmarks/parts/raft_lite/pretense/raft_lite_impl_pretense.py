"""Pretense implementation state machine and real-SUT tests for raft_lite_impl."""

from __future__ import annotations

from typing import Optional, Sequence
from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import LifecycleRegistry, LifecycleTestCase, enter_phase, get_singleton, system
from benchmarks.parts.raft_lite.lib.raft_lite import (
    AppendResult,
    DuplicateClusterNodeError,
    InvalidCompactionError,
    LogEntry,
    NodeRole,
    NotLeaderError,
    QuorumUnavailableError,
    RaftCluster,
    UnknownClusterNodeError,
    VoteResult,
)
from benchmarks.parts.raft_lite.lib.raft_lite_impl import RaftClusterImpl
from benchmarks.parts.raft_lite.pretense.raft_lite_pretense import (
    RaftClusterStateMachine,
)


class RaftClusterImplStateMachine(RaftClusterStateMachine):
    """Implementation state machine binding RaftClusterImpl."""

    def inner_node_ids(self) -> Sequence[str]:
        return sut(RaftCluster).node_ids()

    def inner_is_partitioned(self, node_a: str, node_b: str) -> bool:
        return sut(RaftCluster).is_partitioned(node_a, node_b)

    def inner_get_role(self, node_id: str) -> NodeRole:
        return sut(RaftCluster).get_role(node_id)

    def inner_get_current_term(self, node_id: str) -> int:
        return sut(RaftCluster).get_current_term(node_id)

    def inner_get_commit_index(self, node_id: str) -> int:
        return sut(RaftCluster).get_commit_index(node_id)

    def inner_get_last_included_index(self, node_id: str) -> int:
        return sut(RaftCluster).get_last_included_index(node_id)

    def inner_get_last_log_index(self, node_id: str) -> int:
        return sut(RaftCluster).get_last_log_index(node_id)

    def inner_get_last_log_term(self, node_id: str) -> int:
        return sut(RaftCluster).get_last_log_term(node_id)

    def inner_has_quorum(self, node_id: str) -> bool:
        return sut(RaftCluster).has_quorum(node_id)

    def inner_register_node(self, node_id: str) -> None:
        sut(RaftCluster).register_node(node_id)

    def inner_partition(self, node_a: str, node_b: str) -> None:
        sut(RaftCluster).partition(node_a, node_b)

    def inner_heal(self, node_a: str, node_b: str) -> None:
        sut(RaftCluster).heal(node_a, node_b)

    def inner_start_election(self, node_id: str) -> int:
        return sut(RaftCluster).start_election(node_id)

    def inner_handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult:
        return sut(RaftCluster).handle_request_vote(
            node_id, term, candidate_id, last_log_index, last_log_term
        )

    def inner_propose(self, node_id: str, command: str) -> LogEntry:
        return sut(RaftCluster).propose(node_id, command)

    def inner_append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[LogEntry],
        leader_commit: int,
    ) -> AppendResult:
        return sut(RaftCluster).append_entries(
            node_id, term, leader_id, prev_log_index, prev_log_term, entries, leader_commit
        )

    def inner_advance_commit(self, node_id: str) -> int:
        return sut(RaftCluster).advance_commit(node_id)

    def inner_compact_log(self, node_id: str, up_to_index: int) -> None:
        sut(RaftCluster).compact_log(node_id, up_to_index)


def make_raft_cluster_sut() -> RaftCluster:
    registry = LifecycleRegistry()
    registry.register_singleton(RaftClusterImpl)
    enter_phase(system, registry=registry).__enter__()
    return get_singleton(RaftCluster)


RaftClusterImplFuzzTest = compile_hypothesis_test_case(
    RaftClusterImplStateMachine,
    sut_factory=make_raft_cluster_sut,
    name="RaftClusterImplFuzzTest",
)


class TestRaftClusterImplReal(LifecycleTestCase):
    """Real-SUT scenario tests for RaftClusterImpl."""

    target = RaftClusterImpl

    def test_real_partition_and_figure8(self) -> None:
        for nid in ("n1", "n2", "n3"):
            self.sut.register_node(nid)
        self.assertEqual(self.sut.node_ids(), ("n1", "n2", "n3"))
        self.sut.start_election("n1")
        e1 = self.sut.propose("n1", "k=1")
        self.sut.append_entries("n2", 1, "n1", 0, 0, (e1,), 0)
        self.assertEqual(self.sut.advance_commit("n1"), 1)
        self.sut.compact_log("n1", 1)
        self.assertEqual(self.sut.get_last_included_index("n1"), 1)

        self.sut.partition("n1", "n2")
        self.sut.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.propose("n1", "k=2")
        self.sut.heal("n1", "n2")
        e2 = self.sut.propose("n1", "k=2")
        self.assertEqual(e2.index, 2)

    def test_contract_errors(self) -> None:
        self.sut.register_node("n1")
        with self.assertRaises(DuplicateClusterNodeError):
            self.sut.register_node("n1")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.start_election("missing")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.partition("n1", "missing")
        with self.assertRaises(NotLeaderError):
            self.sut.propose("n1", "x")
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("n1", 1)

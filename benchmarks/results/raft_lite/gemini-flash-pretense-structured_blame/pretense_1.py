# === File: raft_lite_impl_pretense.py ===
"""Pretense implementation state machine and real-SUT tests for RaftClusterImpl."""

from __future__ import annotations

from typing import Sequence

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import LifecycleRegistry, LifecycleTestCase, enter_phase, get_singleton, system

from raft_lite_gemini_flash_2.parts.raft_lite.lib.raft_lite import (
    AppendResult,
    DuplicateClusterNodeError,
    InvalidCompactionError,
    InvalidProposalError,
    LogEntry,
    NodeRole,
    NotLeaderError,
    QuorumUnavailableError,
    RaftCluster,
    UnknownClusterNodeError,
    VoteResult,
)
from raft_lite_gemini_flash_2.parts.raft_lite.lib.raft_lite_impl import RaftClusterImpl
from raft_lite_gemini_flash_2.parts.raft_lite.pretense.raft_lite_pretense import RaftClusterStateMachine


class RaftClusterImplStateMachine(RaftClusterStateMachine):
    """Concrete SUT binding for RaftClusterImpl."""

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
            node_id,
            term,
            candidate_id,
            last_log_index,
            last_log_term,
        )

    def inner_propose(self, node_id: str, command: str) -> LogEntry:
        return sut(RaftCluster).propose(node_id, command)

    def inner_propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]:
        return sut(RaftCluster).propose_batch(node_id, commands)

    def inner_replicate_to_quorum(self, leader_id: str) -> int:
        return sut(RaftCluster).replicate_to_quorum(leader_id)

    def inner_transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        return sut(RaftCluster).transfer_leadership(from_leader_id, target_node_id)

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
            node_id,
            term,
            leader_id,
            prev_log_index,
            prev_log_term,
            entries,
            leader_commit,
        )

    def inner_advance_commit(self, node_id: str) -> int:
        return sut(RaftCluster).advance_commit(node_id)

    def inner_compact_log(self, node_id: str, up_to_index: int) -> None:
        sut(RaftCluster).compact_log(node_id, up_to_index)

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


def make_sut() -> RaftCluster:
    registry = LifecycleRegistry()
    registry.register_singleton(RaftClusterImpl, keys=[RaftClusterImpl, RaftCluster], tier=system)
    scope = enter_phase(system, registry=registry)
    scope.__enter__()
    return get_singleton(RaftCluster)


RaftClusterImplFuzzTest = compile_hypothesis_test_case(
    RaftClusterImplStateMachine,
    sut_factory=make_sut,
    name="RaftClusterImplFuzzTest",
)


class TestRaftClusterImplReal(LifecycleTestCase):
    """Real-SUT scenario and error-guard tests for RaftClusterImpl."""

    target = RaftClusterImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = RaftClusterImplStateMachine(
            singletons={RaftClusterImpl: self.sut, RaftCluster: self.sut}
        )
        self.checked = self.sm.as_checked(RaftCluster, self.sut)

    def test_election_replication_commit_compaction_and_transfer(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.assertEqual(tuple(self.checked.node_ids()), ("n1", "n2", "n3"))
        self.assertTrue(self.checked.has_quorum("n1"))

        term = self.checked.start_election("n1")
        self.assertEqual(term, 1)
        self.assertEqual(self.checked.get_role("n1"), NodeRole.LEADER)

        e1 = self.checked.propose("n1", "cmd1")
        self.assertEqual(e1, LogEntry(term=1, index=1, command="cmd1"))
        batch = tuple(self.checked.propose_batch("n1", ["cmd2", "cmd3"]))
        self.assertEqual(
            batch,
            (
                LogEntry(term=1, index=2, command="cmd2"),
                LogEntry(term=1, index=3, command="cmd3"),
            ),
        )

        updated = self.checked.replicate_to_quorum("n1")
        self.assertEqual(updated, 2)
        committed = self.checked.advance_commit("n1")
        self.assertEqual(committed, 3)

        self.checked.compact_log("n1", 2)
        self.assertEqual(self.checked.get_last_included_index("n1"), 2)
        self.assertEqual(self.checked.get_last_log_index("n1"), 3)
        self.assertEqual(self.checked.get_last_log_term("n1"), 1)

        # Snapshot boundary AppendEntries on compacted node
        snap_res = self.checked.append_entries(
            "n1",
            1,
            "n1",
            2,
            1,
            [LogEntry(term=1, index=3, command="cmd3")],
            3,
        )
        self.assertTrue(snap_res.success)

        # Self-transfer keeps current term and role
        same_term = self.checked.transfer_leadership("n1", "n1")
        self.assertEqual(same_term, 1)

        # Handoff to n2 advances term
        new_term = self.checked.transfer_leadership("n1", "n2")
        self.assertEqual(new_term, 2)
        self.assertEqual(self.checked.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(self.checked.get_role("n2"), NodeRole.LEADER)

    def test_partition_conflict_backtracking_and_step_down(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")

        # Partition n3 from n1 and n2 while n1 becomes leader and proposes entry 1 in term 1
        self.checked.partition("n1", "n3")
        self.checked.partition("n2", "n3")
        self.assertTrue(self.checked.is_partitioned("n1", "n3"))
        self.assertTrue(self.checked.is_partitioned("n3", "n1"))
        self.checked.start_election("n1")
        self.checked.propose("n1", "term1_cmd")

        # Give n3 two entries in term 1 (second entry will conflict with term 2 entry at index 2)
        conflict_res = self.checked.append_entries(
            "n3",
            1,
            "n1",
            0,
            0,
            [
                LogEntry(term=1, index=1, command="term1_cmd"),
                LogEntry(term=1, index=2, command="stale_cmd"),
            ],
            0,
        )
        self.assertTrue(conflict_res.success)

        # Transfer to n2 (term 2), propose index 2 in term 2, replicate to n1, then transfer back to n1 (term 3)
        self.checked.transfer_leadership("n1", "n2")
        self.checked.propose("n2", "term2_cmd")
        self.checked.replicate_to_quorum("n2")
        self.checked.transfer_leadership("n2", "n1")

        # Heal n3; n1 has next_index["n3"] == 3 and backtracks to index 2 to truncate stale_cmd
        self.checked.heal("n1", "n3")
        self.checked.heal("n2", "n3")
        self.assertFalse(self.checked.is_partitioned("n1", "n3"))
        updated = self.checked.replicate_to_quorum("n1")
        self.assertGreaterEqual(updated, 1)

        # Peer with higher term forces leader step-down during replicate_to_quorum
        vote_higher = self.checked.handle_request_vote("n3", 5, "n3", 2, 2)
        self.assertTrue(vote_higher.vote_granted)
        self.checked.replicate_to_quorum("n1")
        self.assertEqual(self.checked.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(self.checked.get_current_term("n1"), 5)

        # Stale RequestVote is rejected without mutating term
        stale_vote = self.checked.handle_request_vote("n3", 1, "n2", 2, 2)
        self.assertFalse(stale_vote.vote_granted)
        self.assertEqual(stale_vote.term, 5)

    def test_candidate_steps_down_on_same_term_append_entries(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.partition("n1", "n2")
        self.checked.partition("n1", "n3")

        term = self.checked.start_election("n1")
        self.assertEqual(term, 1)
        self.assertEqual(self.checked.get_role("n1"), NodeRole.CANDIDATE)

        res = self.checked.append_entries("n1", 1, "n2", 0, 0, [], 0)
        self.assertTrue(res.success)
        self.assertEqual(res.term, 1)
        self.assertEqual(self.checked.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(self.checked.get_current_term("n1"), 1)

    def test_register_duplicate_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(DuplicateClusterNodeError).register_node("n1")

    def test_partition_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(UnknownClusterNodeError).partition("n1", "missing")

    def test_heal_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(UnknownClusterNodeError).heal("missing", "n1")

    def test_start_election_unknown_node_raises(self) -> None:
        self.checked.violating(UnknownClusterNodeError).start_election("missing")

    def test_handle_request_vote_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(UnknownClusterNodeError).handle_request_vote(
            "n1", 1, "missing", 0, 0
        )

    def test_propose_unknown_node_raises(self) -> None:
        self.checked.violating(UnknownClusterNodeError).propose("missing", "cmd")

    def test_propose_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(NotLeaderError).propose("n1", "cmd")

    def test_propose_without_quorum_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.partition("n1", "n2")
        self.checked.partition("n1", "n3")
        self.checked.violating(QuorumUnavailableError).propose("n1", "cmd")

    def test_propose_batch_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(NotLeaderError).propose_batch("n1", ["cmd"])

    def test_propose_batch_empty_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.start_election("n1")
        self.checked.violating(InvalidProposalError).propose_batch("n1", [])

    def test_propose_batch_empty_command_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.start_election("n1")
        self.checked.violating(InvalidProposalError).propose_batch("n1", ["ok", ""])

    def test_propose_batch_without_quorum_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.partition("n1", "n2")
        self.checked.partition("n1", "n3")
        self.checked.violating(QuorumUnavailableError).propose_batch("n1", ["cmd"])

    def test_replicate_unknown_node_raises(self) -> None:
        self.checked.violating(UnknownClusterNodeError).replicate_to_quorum("missing")

    def test_replicate_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(NotLeaderError).replicate_to_quorum("n1")

    def test_transfer_leadership_unknown_target_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.start_election("n1")
        self.checked.violating(UnknownClusterNodeError).transfer_leadership("n1", "missing")

    def test_transfer_leadership_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.violating(NotLeaderError).transfer_leadership("n1", "n2")

    def test_transfer_leadership_partitioned_target_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.partition("n1", "n2")
        self.checked.violating(QuorumUnavailableError).transfer_leadership("n1", "n2")

    def test_append_entries_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(UnknownClusterNodeError).append_entries(
            "missing", 1, "n1", 0, 0, [], 0
        )

    def test_advance_commit_unknown_node_raises(self) -> None:
        self.checked.violating(UnknownClusterNodeError).advance_commit("missing")

    def test_advance_commit_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(NotLeaderError).advance_commit("n1")

    def test_compact_log_unknown_node_raises(self) -> None:
        self.checked.violating(UnknownClusterNodeError).compact_log("missing", 1)

    def test_compact_log_invalid_bounds_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(InvalidCompactionError).compact_log("n1", 1)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T20:38:34Z
# LAST_CHANGED: 2026-11-18T20:37:22Z
# CHANGES:
# - [2026-11-18T20:26:11Z] [kind:new] [Lines: 1-2, 5-7, 11-258, 276-379] [Scope: RaftClusterImplStateMachine,make_sut,RaftClusterImplFuzzTest,TestRaftClusterImplReal] Delta: Implement RaftClusterImplStateMachine, make_sut, RaftClusterImplFuzzTest, and TestRaftClusterImplReal | Why: Bind RaftClusterImpl SUT to RaftClusterStateMachine and verify real-SUT conformance, error guards, and fuzzing
# - [2026-11-18T20:37:22Z] [kind:fix] [Lines: 259-275] [Scope: TestRaftClusterImplReal.test_candidate_steps_down_on_same_term_append_entries] Delta: Add test_candidate_steps_down_on_same_term_append_entries to TestRaftClusterImplReal | Why: Cover candidate step-down on same-term append_entries in TestRaftClusterImplReal
# PRETENSE_COVERAGE_AUDIT: 2026-11-18T20:38:34Z
# PRETENSE_QA_AUDIT: 2026-11-18T20:38:08Z
# PRE_REQ_AUDIT: 2026-11-18T20:37:37Z
# --- END AUTOFAB METADATA ---


# === File: raft_lite_pretense.py ===
"""Pretense behavioral contract and in-memory fake for Raft-Lite consensus cluster."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Sequence
import unittest

from pretense import (
    StateMachine,
    require_arg,
    synthesize_fake,
    transition,
    valid,
    whenRaised,
)
from pretense.compiler import compile_hypothesis_test_case

from raft_lite_gemini_flash_2.parts.raft_lite.lib.raft_lite import (
    AppendResult,
    DuplicateClusterNodeError,
    InvalidCompactionError,
    InvalidProposalError,
    LogEntry,
    NodeRole,
    NotLeaderError,
    QuorumUnavailableError,
    RaftCluster,
    UnknownClusterNodeError,
    VoteResult,
)


class RaftClusterStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for RaftCluster."""

    @transition(RaftCluster.register_node)
    def register_node(self, node_id: str) -> None:
        valid(
            node_id,
            lambda: [
                nid
                for nid in ("n1", "n2", "n3", "n4", "n5", "n6")
                if nid not in self.inner_node_ids()
            ],
        )
        require_arg(node_id not in self.inner_node_ids(), error=DuplicateClusterNodeError)  # [slug:raft_lite.register.unique]
        before_nodes = self.inner_node_ids()
        self.inner_register_node(node_id)
        after_nodes = self.inner_node_ids()
        role = self.inner_get_role(node_id)
        term = self.inner_get_current_term(node_id)
        commit_idx = self.inner_get_commit_index(node_id)
        last_inc_idx = self.inner_get_last_included_index(node_id)
        last_log_idx = self.inner_get_last_log_index(node_id)
        last_log_term = self.inner_get_last_log_term(node_id)
        assert node_id in after_nodes  # [slug:raft_lite.register.initial_follower]
        assert list(after_nodes) == sorted(list(before_nodes) + [node_id])  # [slug:raft_lite.register.initial_follower]
        assert role == NodeRole.FOLLOWER  # [slug:raft_lite.register.initial_follower]
        assert term == 0  # [slug:raft_lite.register.initial_follower]
        assert commit_idx == 0  # [slug:raft_lite.register.initial_follower]
        assert last_inc_idx == 0  # [slug:raft_lite.register.initial_follower]
        assert last_log_idx == 0  # [slug:raft_lite.register.initial_follower]
        assert last_log_term == 0  # [slug:raft_lite.register.initial_follower]

    @transition(RaftCluster.partition)
    def partition(self, node_a: str, node_b: str) -> None:
        valid(node_a, lambda: list(self.inner_node_ids()))
        valid(node_b, lambda: list(self.inner_node_ids()))
        require_arg(node_a in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.partition.known_nodes]
        require_arg(node_b in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.partition.known_nodes]
        self.inner_partition(node_a, node_b)
        part_ab = self.inner_is_partitioned(node_a, node_b)
        part_ba = self.inner_is_partitioned(node_b, node_a)
        assert part_ab == part_ba  # [slug:raft_lite.partition.symmetric_block]
        assert (node_a == node_b) or (part_ab and part_ba)  # [slug:raft_lite.partition.symmetric_block]

    @transition(RaftCluster.heal)
    def heal(self, node_a: str, node_b: str) -> None:
        valid(node_a, lambda: list(self.inner_node_ids()))
        valid(node_b, lambda: list(self.inner_node_ids()))
        require_arg(node_a in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.heal.known_nodes]
        require_arg(node_b in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.heal.known_nodes]
        self.inner_heal(node_a, node_b)
        part_ab = self.inner_is_partitioned(node_a, node_b)
        part_ba = self.inner_is_partitioned(node_b, node_a)
        assert not part_ab and not part_ba  # [slug:raft_lite.heal.symmetric_clear]

    @transition(RaftCluster.start_election)
    def start_election(self, node_id: str) -> int:
        valid(node_id, lambda: list(self.inner_node_ids()))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.election.known_node]
        known_nodes = self.inner_node_ids()
        before_term = self.inner_get_current_term(node_id) if node_id in known_nodes else 0
        ret = self.inner_start_election(node_id)
        after_term = self.inner_get_current_term(node_id)
        after_role = self.inner_get_role(node_id)
        assert ret == before_term + 1  # [slug:raft_lite.election.increment_and_self_vote]
        assert after_term == before_term + 1  # [slug:raft_lite.election.increment_and_self_vote]
        assert after_role in (NodeRole.CANDIDATE, NodeRole.LEADER)  # [slug:raft_lite.election.increment_and_self_vote]
        return ret

    @transition(RaftCluster.handle_request_vote)
    def handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult:
        valid(node_id, lambda: list(self.inner_node_ids()))
        valid(candidate_id, lambda: list(self.inner_node_ids()))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.vote.known_nodes]
        require_arg(candidate_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.vote.known_nodes]
        known_nodes = self.inner_node_ids()
        node_known = node_id in known_nodes
        before_term = self.inner_get_current_term(node_id) if node_known else 0
        before_role = self.inner_get_role(node_id) if node_known else NodeRole.FOLLOWER
        before_commit = self.inner_get_commit_index(node_id) if node_known else 0
        before_last_idx = self.inner_get_last_log_index(node_id) if node_known else 0
        before_last_term = self.inner_get_last_log_term(node_id) if node_known else 0
        ret = self.inner_handle_request_vote(
            node_id,
            term,
            candidate_id,
            last_log_index,
            last_log_term,
        )
        after_term = self.inner_get_current_term(node_id)
        after_role = self.inner_get_role(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        after_last_idx = self.inner_get_last_log_index(node_id)
        after_last_term = self.inner_get_last_log_term(node_id)
        cand_up_to_date = (last_log_term > before_last_term) or (
            last_log_term == before_last_term and last_log_index >= before_last_idx
        )
        assert (term >= before_term) or (
            ret.term == before_term
            and ret.vote_granted is False
            and after_term == before_term
            and after_role == before_role
            and after_commit == before_commit
            and after_last_idx == before_last_idx
            and after_last_term == before_last_term
        )  # [slug:raft_lite.vote.stale_term]
        assert (term <= before_term) or (
            after_term == term
            and ret.term == term
            and after_role == NodeRole.FOLLOWER
            and ret.vote_granted == cand_up_to_date
        )  # [slug:raft_lite.vote.higher_term_step_down]
        assert (term != before_term) or (
            after_term == before_term
            and ret.term == before_term
            and (cand_up_to_date or ret.vote_granted is False)
        )  # [slug:raft_lite.vote.up_to_date_grant]
        return ret

    @transition(RaftCluster.propose)
    def propose(self, node_id: str, command: str) -> LogEntry:
        valid(
            node_id,
            lambda: [
                nid
                for nid in self.inner_node_ids()
                if self.inner_get_role(nid) == NodeRole.LEADER and self.inner_has_quorum(nid)
            ],
        )
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.propose.known_node]
        require_arg(
            (node_id not in self.inner_node_ids()) or (self.inner_get_role(node_id) == NodeRole.LEADER),
            error=NotLeaderError,
        )  # [slug:raft_lite.propose.leader_only]
        require_arg(
            (node_id not in self.inner_node_ids())
            or (self.inner_get_role(node_id) != NodeRole.LEADER)
            or self.inner_has_quorum(node_id),
            error=QuorumUnavailableError,
        )  # [slug:raft_lite.propose.quorum_required]
        known_nodes = self.inner_node_ids()
        node_known = node_id in known_nodes
        before_term = self.inner_get_current_term(node_id) if node_known else 0
        before_last_idx = self.inner_get_last_log_index(node_id) if node_known else 0
        ret = self.inner_propose(node_id, command)
        after_last_idx = self.inner_get_last_log_index(node_id)
        after_last_term = self.inner_get_last_log_term(node_id)
        assert ret == LogEntry(term=before_term, index=before_last_idx + 1, command=command)  # [slug:raft_lite.propose.append_entry]
        assert after_last_idx == before_last_idx + 1  # [slug:raft_lite.propose.append_entry]
        assert after_last_term == before_term  # [slug:raft_lite.propose.append_entry]
        return ret

    @transition(RaftCluster.propose_batch)
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]:
        valid(
            node_id,
            lambda: [
                nid
                for nid in self.inner_node_ids()
                if self.inner_get_role(nid) == NodeRole.LEADER and self.inner_has_quorum(nid)
            ],
        )
        valid(commands, lambda: (["cmd_a"], ["cmd_a", "cmd_b"]))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.propose_batch.known_node]
        require_arg(
            (node_id not in self.inner_node_ids()) or (self.inner_get_role(node_id) == NodeRole.LEADER),
            error=NotLeaderError,
        )  # [slug:raft_lite.propose_batch.leader_only]
        require_arg(
            len(commands) > 0 and all(cmd != "" for cmd in commands),
            error=InvalidProposalError,
        )  # [slug:raft_lite.propose_batch.valid_commands]
        require_arg(
            (node_id not in self.inner_node_ids())
            or (self.inner_get_role(node_id) != NodeRole.LEADER)
            or (len(commands) == 0 or any(cmd == "" for cmd in commands))
            or self.inner_has_quorum(node_id),
            error=QuorumUnavailableError,
        )  # [slug:raft_lite.propose_batch.quorum_required]
        known_nodes = self.inner_node_ids()
        node_known = node_id in known_nodes
        before_term = self.inner_get_current_term(node_id) if node_known else 0
        before_last_idx = self.inner_get_last_log_index(node_id) if node_known else 0
        before_last_term = self.inner_get_last_log_term(node_id) if node_known else 0
        ret = self.inner_propose_batch(node_id, commands)
        after_last_idx = self.inner_get_last_log_index(node_id)
        after_last_term = self.inner_get_last_log_term(node_id)
        expected = [
            LogEntry(term=before_term, index=before_last_idx + 1 + i, command=cmd)
            for i, cmd in enumerate(commands)
        ]
        assert list(ret) == expected  # [slug:raft_lite.propose_batch.atomic_append]
        assert after_last_idx == before_last_idx + len(commands)  # [slug:raft_lite.propose_batch.atomic_append]
        assert after_last_term == before_term  # [slug:raft_lite.propose_batch.atomic_append]
        with whenRaised(InvalidProposalError):
            assert self.inner_get_last_log_index(node_id) == before_last_idx  # [slug:raft_lite.propose_batch.valid_commands]
            assert self.inner_get_last_log_term(node_id) == before_last_term  # [slug:raft_lite.propose_batch.valid_commands]
        with whenRaised(QuorumUnavailableError):
            assert self.inner_get_last_log_index(node_id) == before_last_idx  # [slug:raft_lite.propose_batch.quorum_required]
            assert self.inner_get_last_log_term(node_id) == before_last_term  # [slug:raft_lite.propose_batch.quorum_required]
        return ret

    @transition(RaftCluster.replicate_to_quorum)
    def replicate_to_quorum(self, leader_id: str) -> int:
        valid(
            leader_id,
            lambda: [
                nid
                for nid in self.inner_node_ids()
                if self.inner_get_role(nid) == NodeRole.LEADER
            ],
        )
        require_arg(leader_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.replicate.known_node]
        require_arg(
            (leader_id not in self.inner_node_ids()) or (self.inner_get_role(leader_id) == NodeRole.LEADER),
            error=NotLeaderError,
        )  # [slug:raft_lite.replicate.leader_only]
        before_nodes = self.inner_node_ids()
        leader_known = leader_id in before_nodes
        before_term = self.inner_get_current_term(leader_id) if leader_known else 0
        before_commit = self.inner_get_commit_index(leader_id) if leader_known else 0
        before_last_idx = self.inner_get_last_log_index(leader_id) if leader_known else 0
        before_last_term = self.inner_get_last_log_term(leader_id) if leader_known else 0
        other_nodes = [nid for nid in before_nodes if nid != leader_id]
        reachable_peers = [
            nid
            for nid in other_nodes
            if leader_known and not self.inner_is_partitioned(leader_id, nid)
        ]
        before_peer_terms = {nid: self.inner_get_current_term(nid) for nid in reachable_peers}
        before_peer_last_idx = {nid: self.inner_get_last_log_index(nid) for nid in reachable_peers}
        before_peer_last_term = {nid: self.inner_get_last_log_term(nid) for nid in reachable_peers}
        before_peer_inc = {nid: self.inner_get_last_included_index(nid) for nid in reachable_peers}
        any_reachable_higher_term = any(
            before_peer_terms[nid] > before_term for nid in reachable_peers
        )
        max_reachable_term = max([before_term] + [before_peer_terms[nid] for nid in reachable_peers])
        strictly_behind_peers = [
            nid
            for nid in reachable_peers
            if before_peer_last_idx[nid] < before_last_idx
        ]
        ret = self.inner_replicate_to_quorum(leader_id)
        after_role = self.inner_get_role(leader_id)
        after_term = self.inner_get_current_term(leader_id)
        after_commit = self.inner_get_commit_index(leader_id)
        after_last_idx = self.inner_get_last_log_index(leader_id)
        after_last_term = self.inner_get_last_log_term(leader_id)
        after_peer_terms = {nid: self.inner_get_current_term(nid) for nid in reachable_peers}
        after_peer_last_idx = {nid: self.inner_get_last_log_index(nid) for nid in reachable_peers}
        after_peer_last_term = {nid: self.inner_get_last_log_term(nid) for nid in reachable_peers}
        majority = len(before_nodes) // 2 + 1
        synced_count = 1 + sum(
            1
            for nid in reachable_peers
            if after_peer_last_idx[nid] == after_last_idx
            and after_peer_last_term[nid] == after_last_term
        )
        assert 0 <= ret <= len(reachable_peers)  # [slug:raft_lite.replicate.sync_and_commit]
        assert after_term >= before_term  # [slug:raft_lite.replicate.sync_and_commit]
        assert (not any_reachable_higher_term) or (
            after_role == NodeRole.FOLLOWER
            and after_term > before_term
            and after_term <= max_reachable_term
        )  # [slug:raft_lite.replicate.sync_and_commit]
        assert any_reachable_higher_term or (
            after_role == NodeRole.LEADER
            and after_term == before_term
            and ret >= len(strictly_behind_peers)
            and all(
                after_peer_terms[nid] == after_term
                and after_peer_last_idx[nid] >= after_last_idx
                and (
                    before_peer_inc[nid] > after_last_idx
                    or before_peer_last_idx[nid] > after_last_idx
                    or (
                        after_peer_last_idx[nid] == after_last_idx
                        and after_peer_last_term[nid] == after_last_term
                    )
                )
                for nid in reachable_peers
            )
        )  # [slug:raft_lite.replicate.sync_and_commit]
        assert after_commit >= before_commit  # [slug:raft_lite.replicate.sync_and_commit]
        assert after_commit <= after_last_idx  # [slug:raft_lite.replicate.sync_and_commit]
        assert (
            any_reachable_higher_term
            or (after_last_term != after_term)
            or (synced_count < majority)
            or (after_commit == after_last_idx)
        )  # [slug:raft_lite.replicate.sync_and_commit]
        assert (
            any_reachable_higher_term
            or (after_last_term == after_term)
            or (after_commit == before_commit)
        )  # [slug:raft_lite.replicate.sync_and_commit]
        return ret

    @transition(RaftCluster.transfer_leadership)
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        valid(
            from_leader_id,
            lambda: [
                nid
                for nid in self.inner_node_ids()
                if self.inner_get_role(nid) == NodeRole.LEADER
            ],
        )
        valid(
            target_node_id,
            lambda: [
                nid
                for nid in self.inner_node_ids()
                if not self.inner_is_partitioned(from_leader_id, nid)
                and self.inner_has_quorum(nid)
            ],
        )
        require_arg(from_leader_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.transfer.known_nodes]
        require_arg(target_node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.transfer.known_nodes]
        require_arg(
            (from_leader_id not in self.inner_node_ids())
            or (target_node_id not in self.inner_node_ids())
            or (self.inner_get_role(from_leader_id) == NodeRole.LEADER),
            error=NotLeaderError,
        )  # [slug:raft_lite.transfer.leader_only]
        require_arg(
            (from_leader_id not in self.inner_node_ids())
            or (target_node_id not in self.inner_node_ids())
            or (self.inner_get_role(from_leader_id) != NodeRole.LEADER)
            or (
                not self.inner_is_partitioned(from_leader_id, target_node_id)
                and self.inner_has_quorum(target_node_id)
            ),
            error=QuorumUnavailableError,
        )  # [slug:raft_lite.transfer.quorum_and_reachable]
        known_nodes = self.inner_node_ids()
        from_known = from_leader_id in known_nodes
        target_known = target_node_id in known_nodes
        before_term = self.inner_get_current_term(from_leader_id) if from_known else 0
        before_last_idx = self.inner_get_last_log_index(from_leader_id) if from_known else 0
        before_last_term = self.inner_get_last_log_term(from_leader_id) if from_known else 0
        before_target_last_idx = self.inner_get_last_log_index(target_node_id) if target_known else 0
        before_target_last_term = self.inner_get_last_log_term(target_node_id) if target_known else 0
        ret = self.inner_transfer_leadership(from_leader_id, target_node_id)
        after_from_role = self.inner_get_role(from_leader_id)
        after_from_term = self.inner_get_current_term(from_leader_id)
        after_target_role = self.inner_get_role(target_node_id)
        after_target_term = self.inner_get_current_term(target_node_id)
        after_target_last_idx = self.inner_get_last_log_index(target_node_id)
        after_target_last_term = self.inner_get_last_log_term(target_node_id)
        assert (from_leader_id != target_node_id) or (
            ret == before_term and after_from_role == NodeRole.LEADER and after_from_term == before_term
        )  # [slug:raft_lite.transfer.atomic_handoff]
        assert (from_leader_id == target_node_id) or (
            ret == before_term + 1
            and after_from_role == NodeRole.FOLLOWER
            and after_from_term >= before_term
            and after_target_role == NodeRole.LEADER
            and after_target_term == before_term + 1
            and after_target_last_idx == before_last_idx
            and after_target_last_term == before_last_term
        )  # [slug:raft_lite.transfer.atomic_handoff]
        with whenRaised(QuorumUnavailableError):
            assert self.inner_get_role(from_leader_id) == NodeRole.LEADER  # [slug:raft_lite.transfer.quorum_and_reachable]
            assert self.inner_get_current_term(from_leader_id) == before_term  # [slug:raft_lite.transfer.quorum_and_reachable]
            assert self.inner_get_last_log_index(from_leader_id) == before_last_idx  # [slug:raft_lite.transfer.quorum_and_reachable]
            assert self.inner_get_last_log_index(target_node_id) == before_target_last_idx  # [slug:raft_lite.transfer.quorum_and_reachable]
            assert self.inner_get_last_log_term(target_node_id) == before_target_last_term  # [slug:raft_lite.transfer.quorum_and_reachable]
        return ret

    @transition(RaftCluster.append_entries)
    def append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[LogEntry],
        leader_commit: int,
    ) -> AppendResult:
        valid(node_id, lambda: list(self.inner_node_ids()))
        valid(leader_id, lambda: list(self.inner_node_ids()))
        valid(prev_log_index, lambda: (0, self.inner_get_last_log_index(node_id)))
        valid(prev_log_term, lambda: (0, self.inner_get_last_log_term(node_id)))
        valid(
            entries,
            lambda: (
                [],
                [LogEntry(term=max(0, term), index=prev_log_index + 1, command="ae_cmd")],
            ),
        )
        valid(leader_commit, lambda: (0, prev_log_index, prev_log_index + len(entries)))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.append.known_nodes]
        require_arg(leader_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.append.known_nodes]
        require_arg(prev_log_index >= 0)
        require_arg(prev_log_term >= 0)
        require_arg(
            all(e.term >= 0 and e.index == prev_log_index + 1 + i for i, e in enumerate(entries))
        )
        require_arg(leader_commit >= 0)
        known_nodes = self.inner_node_ids()
        node_known = node_id in known_nodes
        before_term = self.inner_get_current_term(node_id) if node_known else 0
        before_role = self.inner_get_role(node_id) if node_known else NodeRole.FOLLOWER
        before_commit = self.inner_get_commit_index(node_id) if node_known else 0
        before_last_idx = self.inner_get_last_log_index(node_id) if node_known else 0
        before_last_term = self.inner_get_last_log_term(node_id) if node_known else 0
        before_last_inc = self.inner_get_last_included_index(node_id) if node_known else 0
        ret = self.inner_append_entries(
            node_id,
            term,
            leader_id,
            prev_log_index,
            prev_log_term,
            entries,
            leader_commit,
        )
        after_term = self.inner_get_current_term(node_id)
        after_role = self.inner_get_role(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        after_last_idx = self.inner_get_last_log_index(node_id)
        after_last_term = self.inner_get_last_log_term(node_id)
        last_new_index = entries[-1].index if entries else prev_log_index
        expected_commit = (
            max(before_commit, min(leader_commit, last_new_index))
            if leader_commit > before_commit
            else before_commit
        )
        assert (term >= before_term) or (
            ret == AppendResult(term=before_term, success=False, match_index=0)
            and after_term == before_term
            and after_role == before_role
            and after_commit == before_commit
            and after_last_idx == before_last_idx
            and after_last_term == before_last_term
        )  # [slug:raft_lite.append.stale_term]
        assert (term <= before_term) or (
            after_term == term and after_role == NodeRole.FOLLOWER
        )  # [slug:raft_lite.append.step_down]
        assert (term != before_term) or (before_role != NodeRole.CANDIDATE) or (
            after_role == NodeRole.FOLLOWER
        )  # [slug:raft_lite.append.step_down]
        assert (term < before_term) or (ret.term == term)  # [slug:raft_lite.append.step_down]
        assert ret.success or (
            ret.match_index == 0
            and after_commit == before_commit
            and after_last_idx == before_last_idx
            and after_last_term == before_last_term
        )  # [slug:raft_lite.append.log_matching]
        assert (term < before_term) or (prev_log_index <= before_last_idx) or (not ret.success)  # [slug:raft_lite.append.log_matching]
        assert (term < before_term) or (prev_log_index == 0) or (prev_log_index >= before_last_inc) or (not ret.success)  # [slug:raft_lite.append.log_matching]
        assert (
            (term < before_term)
            or (prev_log_index == 0)
            or (prev_log_index != before_last_idx)
            or (prev_log_term == before_last_term)
            or (not ret.success)
        )  # [slug:raft_lite.append.log_matching]
        assert (
            (term < before_term)
            or (prev_log_index == 0)
            or (prev_log_index != before_last_idx)
            or (prev_log_term != before_last_term)
            or ret.success
        )  # [slug:raft_lite.append.log_matching]
        assert (term < before_term) or (prev_log_index != 0) or (before_last_inc != 0) or ret.success  # [slug:raft_lite.append.log_matching]
        assert (not ret.success) or (ret.match_index == last_new_index)  # [slug:raft_lite.append.truncate_and_append]
        assert (not ret.success) or (not entries) or (after_last_idx >= last_new_index)  # [slug:raft_lite.append.truncate_and_append]
        assert (
            (not ret.success)
            or (not entries)
            or (prev_log_index != before_last_idx)
            or (after_last_idx == last_new_index and after_last_term == entries[-1].term)
        )  # [slug:raft_lite.append.truncate_and_append]
        assert (
            (not ret.success)
            or (not entries)
            or (last_new_index > before_last_inc)
            or (after_last_idx == before_last_idx and after_last_term == before_last_term)
        )  # [slug:raft_lite.append.truncate_and_append]
        assert (
            (not ret.success)
            or (not entries)
            or (last_new_index <= before_last_inc)
            or (after_last_idx != last_new_index)
            or (after_last_term == entries[-1].term)
        )  # [slug:raft_lite.append.truncate_and_append]
        assert (
            (not ret.success)
            or (not entries)
            or (last_new_index <= before_last_inc)
            or (last_new_index != before_last_idx)
            or (entries[-1].term == before_last_term)
            or (after_last_idx == last_new_index and after_last_term == entries[-1].term)
        )  # [slug:raft_lite.append.truncate_and_append]
        assert (not ret.success) or (after_commit == expected_commit)  # [slug:raft_lite.append.truncate_and_append]
        return ret

    @transition(RaftCluster.advance_commit)
    def advance_commit(self, node_id: str) -> int:
        valid(
            node_id,
            lambda: [
                nid
                for nid in self.inner_node_ids()
                if self.inner_get_role(nid) == NodeRole.LEADER
            ],
        )
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.commit.known_node]
        require_arg(
            (node_id not in self.inner_node_ids()) or (self.inner_get_role(node_id) == NodeRole.LEADER),
            error=NotLeaderError,
        )  # [slug:raft_lite.commit.leader_only]
        before_nodes = self.inner_node_ids()
        node_known = node_id in before_nodes
        before_term = self.inner_get_current_term(node_id) if node_known else 0
        before_commit = self.inner_get_commit_index(node_id) if node_known else 0
        before_last_idx = self.inner_get_last_log_index(node_id) if node_known else 0
        before_last_term = self.inner_get_last_log_term(node_id) if node_known else 0
        peer_last_indices = [self.inner_get_last_log_index(nid) for nid in before_nodes]
        majority = len(before_nodes) // 2 + 1
        ret = self.inner_advance_commit(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        nodes_at_or_above_after = sum(1 for idx in peer_last_indices if idx >= after_commit)
        assert ret == after_commit  # [slug:raft_lite.commit.figure8_majority]
        assert after_commit >= before_commit  # [slug:raft_lite.commit.figure8_majority]
        assert after_commit <= before_last_idx  # [slug:raft_lite.commit.figure8_majority]
        assert (before_last_term == before_term) or (after_commit == before_commit)  # [slug:raft_lite.commit.figure8_majority]
        assert (after_commit == before_commit) or (nodes_at_or_above_after >= majority)  # [slug:raft_lite.commit.figure8_majority]
        return ret

    @transition(RaftCluster.compact_log)
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        valid(
            node_id,
            lambda: [
                nid
                for nid in self.inner_node_ids()
                if self.inner_get_last_included_index(nid) < self.inner_get_commit_index(nid)
            ],
        )
        valid(
            up_to_index,
            lambda: list(
                range(
                    self.inner_get_last_included_index(node_id) + 1,
                    self.inner_get_commit_index(node_id) + 1,
                )
            ),
        )
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.compact.known_node]
        require_arg(
            (node_id not in self.inner_node_ids())
            or (self.inner_get_last_included_index(node_id) < up_to_index <= self.inner_get_commit_index(node_id)),
            error=InvalidCompactionError,
        )  # [slug:raft_lite.compact.valid_bounds]
        known_nodes = self.inner_node_ids()
        node_known = node_id in known_nodes
        before_last_idx = self.inner_get_last_log_index(node_id) if node_known else 0
        before_last_term = self.inner_get_last_log_term(node_id) if node_known else 0
        self.inner_compact_log(node_id, up_to_index)
        after_last_inc = self.inner_get_last_included_index(node_id)
        after_last_idx = self.inner_get_last_log_index(node_id)
        after_last_term = self.inner_get_last_log_term(node_id)
        assert after_last_inc == up_to_index  # [slug:raft_lite.compact.trim_prefix]
        assert after_last_idx == before_last_idx  # [slug:raft_lite.compact.trim_prefix]
        assert after_last_term == before_last_term  # [slug:raft_lite.compact.trim_prefix]

    def inner_register_node(self, node_id: str) -> None: ...
    def inner_partition(self, node_a: str, node_b: str) -> None: ...
    def inner_heal(self, node_a: str, node_b: str) -> None: ...
    def inner_start_election(self, node_id: str) -> int: ...
    def inner_handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult: ...
    def inner_propose(self, node_id: str, command: str) -> LogEntry: ...
    def inner_propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]: ...
    def inner_replicate_to_quorum(self, leader_id: str) -> int: ...
    def inner_transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int: ...
    def inner_append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[LogEntry],
        leader_commit: int,
    ) -> AppendResult: ...
    def inner_advance_commit(self, node_id: str) -> int: ...
    def inner_compact_log(self, node_id: str, up_to_index: int) -> None: ...
    def inner_node_ids(self) -> Sequence[str]: ...
    def inner_is_partitioned(self, node_a: str, node_b: str) -> bool: ...
    def inner_get_role(self, node_id: str) -> NodeRole: ...
    def inner_get_current_term(self, node_id: str) -> int: ...
    def inner_get_commit_index(self, node_id: str) -> int: ...
    def inner_get_last_included_index(self, node_id: str) -> int: ...
    def inner_get_last_log_index(self, node_id: str) -> int: ...
    def inner_get_last_log_term(self, node_id: str) -> int: ...
    def inner_has_quorum(self, node_id: str) -> bool: ...


@dataclass
class FakeNodeState:
    """In-memory fake state for a single Raft-Lite cluster node."""

    role: NodeRole = NodeRole.FOLLOWER
    current_term: int = 0
    voted_for: Optional[str] = None
    log: list[LogEntry] = field(default_factory=list)
    commit_index: int = 0
    last_applied: int = 0
    last_included_index: int = 0
    last_included_term: int = 0
    next_index: dict[str, int] = field(default_factory=dict)
    match_index: dict[str, int] = field(default_factory=dict)


@dataclass
class RaftClusterState:
    """Model state owned exclusively by RaftClusterFakeStateMachine."""

    nodes: dict[str, FakeNodeState] = field(default_factory=dict)
    partitions: set[tuple[str, str]] = field(default_factory=set)


class RaftClusterFakeStateMachine(RaftClusterStateMachine):
    """Stateful in-memory fake for RaftCluster."""

    def __init__(
        self,
        state: Optional[RaftClusterState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(state=state or self.make_initial_state(), singletons=singletons)

    def make_initial_state(self) -> RaftClusterState:
        return RaftClusterState()

    @transition.initial_seeding()
    def seed_cluster(self) -> None:
        e1 = LogEntry(term=1, index=1, command="seed_1")
        e2 = LogEntry(term=1, index=2, command="seed_2")
        self.state.nodes = {
            "n1": FakeNodeState(
                role=NodeRole.LEADER,
                current_term=1,
                voted_for="n1",
                log=[e1, e2],
                commit_index=2,
                last_applied=2,
                next_index={"n2": 3, "n3": 3},
                match_index={"n2": 2, "n3": 2},
            ),
            "n2": FakeNodeState(
                role=NodeRole.FOLLOWER,
                current_term=1,
                voted_for="n1",
                log=[e1, e2],
                commit_index=2,
                last_applied=2,
            ),
            "n3": FakeNodeState(
                role=NodeRole.FOLLOWER,
                current_term=1,
                voted_for="n1",
                log=[e1, e2],
                commit_index=2,
                last_applied=2,
            ),
        }
        self.state.partitions = set()

    @transition.seeding()
    def seed_uncommitted_leader(self) -> None:
        e1 = LogEntry(term=1, index=1, command="seed_1")
        e2 = LogEntry(term=1, index=2, command="seed_2")
        self.state.nodes = {
            "n1": FakeNodeState(
                role=NodeRole.LEADER,
                current_term=1,
                voted_for="n1",
                log=[e1, e2],
                commit_index=1,
                last_applied=1,
                next_index={"n2": 2, "n3": 2},
                match_index={"n2": 1, "n3": 1},
            ),
            "n2": FakeNodeState(
                role=NodeRole.FOLLOWER,
                current_term=1,
                voted_for="n1",
                log=[e1],
                commit_index=1,
                last_applied=1,
            ),
            "n3": FakeNodeState(
                role=NodeRole.FOLLOWER,
                current_term=1,
                voted_for="n1",
                log=[e1],
                commit_index=1,
                last_applied=1,
            ),
        }
        self.state.partitions = set()

    def _entry_term_at(self, node: FakeNodeState, index: int) -> Optional[int]:
        if index == 0:
            return 0
        if index == node.last_included_index:
            return node.last_included_term
        if index < node.last_included_index:
            return None
        offset = index - node.last_included_index - 1
        if 0 <= offset < len(node.log):
            return node.log[offset].term
        return None

    def inner_register_node(self, node_id: str) -> None:
        self.state.nodes[node_id] = FakeNodeState()

    def inner_partition(self, node_a: str, node_b: str) -> None:
        if node_a != node_b:
            pair = (node_a, node_b) if node_a < node_b else (node_b, node_a)
            self.state.partitions.add(pair)

    def inner_heal(self, node_a: str, node_b: str) -> None:
        pair = (node_a, node_b) if node_a < node_b else (node_b, node_a)
        self.state.partitions.discard(pair)

    def inner_start_election(self, node_id: str) -> int:
        node = self.state.nodes[node_id]
        node.current_term += 1
        node.role = NodeRole.CANDIDATE
        node.voted_for = node_id
        votes = 1
        cand_term = node.current_term
        last_idx = self.inner_get_last_log_index(node_id)
        last_term = self.inner_get_last_log_term(node_id)
        for peer_id in sorted(self.state.nodes.keys()):
            if peer_id == node_id or self.inner_is_partitioned(node_id, peer_id):
                continue
            res = self.inner_handle_request_vote(peer_id, cand_term, node_id, last_idx, last_term)
            if res.vote_granted:
                votes += 1
        if votes > len(self.state.nodes) // 2:
            node.role = NodeRole.LEADER
            next_idx = self.inner_get_last_log_index(node_id) + 1
            for peer_id in sorted(self.state.nodes.keys()):
                if peer_id != node_id:
                    node.next_index[peer_id] = next_idx
                    node.match_index[peer_id] = 0
        return node.current_term

    def inner_handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult:
        node = self.state.nodes[node_id]
        if term < node.current_term:
            return VoteResult(term=node.current_term, vote_granted=False)
        if term > node.current_term:
            node.current_term = term
            node.role = NodeRole.FOLLOWER
            node.voted_for = None
        own_last_idx = self.inner_get_last_log_index(node_id)
        own_last_term = self.inner_get_last_log_term(node_id)
        up_to_date = (last_log_term > own_last_term) or (
            last_log_term == own_last_term and last_log_index >= own_last_idx
        )
        if (node.voted_for is None or node.voted_for == candidate_id) and up_to_date:
            node.voted_for = candidate_id
            return VoteResult(term=node.current_term, vote_granted=True)
        return VoteResult(term=node.current_term, vote_granted=False)

    def inner_propose(self, node_id: str, command: str) -> LogEntry:
        node = self.state.nodes[node_id]
        next_idx = self.inner_get_last_log_index(node_id) + 1
        entry = LogEntry(term=node.current_term, index=next_idx, command=command)
        node.log.append(entry)
        return entry

    def inner_propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]:
        node = self.state.nodes[node_id]
        next_idx = self.inner_get_last_log_index(node_id) + 1
        created: list[LogEntry] = []
        for offset, cmd in enumerate(commands):
            entry = LogEntry(term=node.current_term, index=next_idx + offset, command=cmd)
            node.log.append(entry)
            created.append(entry)
        return created

    def inner_replicate_to_quorum(self, leader_id: str) -> int:
        leader = self.state.nodes[leader_id]
        updated = 0
        leader_last_idx = self.inner_get_last_log_index(leader_id)
        for peer_id in sorted(self.state.nodes.keys()):
            if peer_id == leader_id or self.inner_is_partitioned(leader_id, peer_id):
                continue
            prev_match = leader.match_index.get(peer_id, 0)
            next_idx = leader.next_index.get(peer_id, leader_last_idx + 1)
            synced = False
            while next_idx > leader.last_included_index:
                prev_idx = next_idx - 1
                prev_term = self._entry_term_at(leader, prev_idx) or 0
                start_offset = next_idx - leader.last_included_index - 1
                entries = list(leader.log[start_offset:])
                res = self.inner_append_entries(
                    peer_id,
                    leader.current_term,
                    leader_id,
                    prev_idx,
                    prev_term,
                    entries,
                    leader.commit_index,
                )
                if res.term > leader.current_term:
                    leader.current_term = res.term
                    leader.role = NodeRole.FOLLOWER
                    leader.voted_for = None
                    return updated
                if res.success:
                    leader.match_index[peer_id] = res.match_index
                    leader.next_index[peer_id] = res.match_index + 1
                    if entries or res.match_index > prev_match:
                        updated += 1
                    synced = True
                    break
                next_idx -= 1
            if not synced:
                peer = self.state.nodes[peer_id]
                peer.current_term = leader.current_term
                peer.role = NodeRole.FOLLOWER
                peer.last_included_index = leader.last_included_index
                peer.last_included_term = leader.last_included_term
                peer.log = list(leader.log)
                peer.commit_index = max(peer.commit_index, leader.commit_index)
                peer.last_applied = max(peer.last_applied, peer.commit_index)
                leader.match_index[peer_id] = leader_last_idx
                leader.next_index[peer_id] = leader_last_idx + 1
                updated += 1
        if leader.role == NodeRole.LEADER:
            self.inner_advance_commit(leader_id)
        return updated

    def inner_transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        from_node = self.state.nodes[from_leader_id]
        if from_leader_id == target_node_id:
            return from_node.current_term
        target_node = self.state.nodes[target_node_id]
        target_node.last_included_index = from_node.last_included_index
        target_node.last_included_term = from_node.last_included_term
        target_node.log = list(from_node.log)
        target_node.commit_index = max(target_node.commit_index, from_node.commit_index)
        target_node.last_applied = max(target_node.last_applied, from_node.last_applied)
        new_term = from_node.current_term + 1
        from_node.role = NodeRole.FOLLOWER
        target_node.current_term = new_term
        target_node.role = NodeRole.LEADER
        target_node.voted_for = target_node_id
        last_idx = self.inner_get_last_log_index(target_node_id)
        for peer_id in sorted(self.state.nodes.keys()):
            if peer_id != target_node_id:
                target_node.next_index[peer_id] = last_idx + 1
                target_node.match_index[peer_id] = last_idx if peer_id == from_leader_id else 0
        return new_term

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
        node = self.state.nodes[node_id]
        if term < node.current_term:
            return AppendResult(term=node.current_term, success=False, match_index=0)
        if term > node.current_term:
            node.current_term = term
            node.voted_for = None
            node.role = NodeRole.FOLLOWER
        elif node.role == NodeRole.CANDIDATE:
            node.role = NodeRole.FOLLOWER
        if prev_log_index > 0:
            matched_term = self._entry_term_at(node, prev_log_index)
            if matched_term != prev_log_term:
                return AppendResult(term=node.current_term, success=False, match_index=0)
        for entry in entries:
            if entry.index <= node.last_included_index:
                continue
            offset = entry.index - node.last_included_index - 1
            if 0 <= offset < len(node.log):
                if node.log[offset].term != entry.term:
                    node.log = node.log[:offset]
                    node.log.append(entry)
            elif offset == len(node.log):
                node.log.append(entry)
        last_new_index = entries[-1].index if entries else prev_log_index
        if leader_commit > node.commit_index:
            new_commit = min(leader_commit, last_new_index)
            if new_commit > node.commit_index:
                node.commit_index = new_commit
                node.last_applied = max(node.last_applied, node.commit_index)
        match_idx = max(prev_log_index, last_new_index)
        return AppendResult(term=node.current_term, success=True, match_index=match_idx)

    def inner_advance_commit(self, node_id: str) -> int:
        leader = self.state.nodes[node_id]
        last_idx = self.inner_get_last_log_index(node_id)
        majority = len(self.state.nodes) // 2 + 1
        for n in range(last_idx, leader.commit_index, -1):
            if self._entry_term_at(leader, n) != leader.current_term:
                continue
            count = 1
            for peer_id in sorted(self.state.nodes.keys()):
                if peer_id == node_id:
                    continue
                if leader.match_index.get(peer_id, 0) >= n:
                    count += 1
            if count >= majority:
                leader.commit_index = n
                leader.last_applied = max(leader.last_applied, n)
                break
        return leader.commit_index

    def inner_compact_log(self, node_id: str, up_to_index: int) -> None:
        node = self.state.nodes[node_id]
        compacted_term = self._entry_term_at(node, up_to_index)
        trim_count = up_to_index - node.last_included_index
        node.last_included_index = up_to_index
        if compacted_term is not None:
            node.last_included_term = compacted_term
        node.log = node.log[trim_count:]

    def inner_node_ids(self) -> Sequence[str]:
        return sorted(self.state.nodes.keys())

    def inner_is_partitioned(self, node_a: str, node_b: str) -> bool:
        if node_a == node_b:
            return False
        pair = (node_a, node_b) if node_a < node_b else (node_b, node_a)
        return pair in self.state.partitions

    def inner_get_role(self, node_id: str) -> NodeRole:
        return self.state.nodes[node_id].role

    def inner_get_current_term(self, node_id: str) -> int:
        return self.state.nodes[node_id].current_term

    def inner_get_commit_index(self, node_id: str) -> int:
        return self.state.nodes[node_id].commit_index

    def inner_get_last_included_index(self, node_id: str) -> int:
        return self.state.nodes[node_id].last_included_index

    def inner_get_last_log_index(self, node_id: str) -> int:
        node = self.state.nodes[node_id]
        return node.log[-1].index if node.log else node.last_included_index

    def inner_get_last_log_term(self, node_id: str) -> int:
        node = self.state.nodes[node_id]
        return node.log[-1].term if node.log else node.last_included_term

    def inner_has_quorum(self, node_id: str) -> bool:
        total = len(self.state.nodes)
        reachable = sum(
            1
            for nid in sorted(self.state.nodes.keys())
            if not self.inner_is_partitioned(node_id, nid)
        )
        return reachable > total // 2


FakeRaftCluster = synthesize_fake(RaftClusterFakeStateMachine)


def make_raft_cluster_fake(state: Optional[RaftClusterState] = None) -> Any:
    return FakeRaftCluster(state=state)


FakeRaftClusterFuzzTest = compile_hypothesis_test_case(
    RaftClusterFakeStateMachine,
    name="FakeRaftClusterFuzzTest",
)


class TestRaftClusterFake(unittest.TestCase):
    """Fixed fake tests covering normal transition paths and compaction/replication flows."""

    def setUp(self) -> None:
        self.fake = make_raft_cluster_fake()

    def test_election_replication_commit_and_compaction(self) -> None:
        self.fake.register_node("a")
        self.fake.register_node("b")
        self.fake.register_node("c")
        term = self.fake.start_election("a")
        self.assertEqual(term, 1)
        entry = self.fake.propose("a", "cmd1")
        self.assertEqual(entry, LogEntry(term=1, index=1, command="cmd1"))
        batch = self.fake.propose_batch("a", ["cmd2", "cmd3"])
        self.assertEqual(len(batch), 2)
        updated = self.fake.replicate_to_quorum("a")
        self.assertEqual(updated, 2)
        committed = self.fake.advance_commit("a")
        self.assertEqual(committed, 3)
        self.fake.compact_log("a", 2)
        res = self.fake.append_entries(
            "b",
            1,
            "a",
            3,
            1,
            [LogEntry(term=1, index=4, command="cmd4")],
            3,
        )
        self.assertTrue(res.success)
        new_term = self.fake.transfer_leadership("a", "b")
        self.assertEqual(new_term, 2)
        self.fake.partition("a", "b")
        self.fake.heal("a", "b")
        vote = self.fake.handle_request_vote("c", 2, "b", 4, 1)
        self.assertTrue(vote.vote_granted)

    def test_candidate_steps_down_and_compacted_boundary_rejects_stale_prev(self) -> None:
        self.fake.register_node("a")
        self.fake.register_node("b")
        self.fake.register_node("c")
        self.fake.partition("a", "b")
        self.fake.partition("a", "c")
        term = self.fake.start_election("a")
        self.assertEqual(term, 1)
        step_down = self.fake.append_entries("a", 1, "b", 0, 0, [], 0)
        self.assertTrue(step_down.success)
        self.fake.heal("a", "b")
        self.fake.heal("a", "c")
        self.fake.start_election("b")
        self.fake.propose("b", "x1")
        self.fake.propose("b", "x2")
        self.fake.replicate_to_quorum("b")
        self.fake.compact_log("b", 2)
        stale_prev = self.fake.append_entries("b", 2, "c", 1, 2, [], 0)
        self.assertFalse(stale_prev.success)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T20:33:54Z
# LAST_CHANGED: 2026-11-18T20:33:34Z
# CHANGES:
# - [2026-11-18T20:24:04Z] [kind:new] [Lines: 1-2, 18-92, 95-115, 123-180, 185-209, 214-215, 217-219, 225-234, 241-258, 283-287, 300, 324-325, 337-358, 360, 364-375, 384-402, 409-441, 450-464, 470-484, 491, 507, 509-511, 515, 538-554, 563-564, 566-568, 571-597, 602-1097, del@366, del@510, del@11, del@12, del@13, del@16] [Scope: RaftClusterStateMachine,RaftClusterFakeStateMachine,FakeRaftCluster,FakeRaftClusterFuzzTest] Delta: Implement RaftClusterStateMachine, RaftClusterFakeStateMachine, FakeRaftCluster, make_raft_cluster_fake, FakeRaftClusterFuzzTest, and TestRaftClusterFake | Why: Provide stateless behavioral contract and stateful in-memory fake for RaftCluster
# - [2026-11-18T20:31:15Z] [kind:fix] [Lines: 15, 93-94, 116-122, 181-184, 210-213, 216, 220-224, 235-240, 259-282, 288-299, 301-323, 326-336, 359, 361-363, 376-383, 403-408, 442-449, 465-469, 485-490, 492-506, 508, 512-514, 516-518, 526-531, 533-537, 555-562, 565, 569-570, 598-601, del@366, del@510] [Scope: RaftClusterStateMachine] Delta: Strengthen postconditions in replicate_to_quorum, append_entries, and advance_commit; fix guard precedence in propose_batch and transfer_leadership; add whenRaised rollback invariants | Why: Resolve all 6 pretense_spec_qa feedback items on guard order, postconditions, and rollback checks
# - [2026-11-18T20:33:34Z] [kind:fix] [Lines: 519-525, 532] [Scope: RaftClusterStateMachine.append_entries] Delta: Guard append_entries after_last_term assertions when last_new_index <= before_last_inc and assert snapshot prefix invariance | Why: Resolve pretense_spec_qa feedback on compacted prefix entries not overwriting last_included_term
# PRE_REQ_AUDIT: 2026-11-18T20:33:54Z
# --- END AUTOFAB METADATA ---

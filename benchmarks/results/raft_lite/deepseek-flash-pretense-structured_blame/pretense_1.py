# === File: raft_lite_impl_pretense.py ===
"""Pretense implementation bindings for the Raft-Lite consensus cluster."""

from __future__ import annotations

from typing import Sequence

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import (
    LifecycleRegistry,
    LifecycleTestCase,
    enter_phase,
    get_singleton,
    system,
)

from raft_lite_deepseek_flash_1.parts.raft_lite.lib.raft_lite import (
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
from raft_lite_deepseek_flash_1.parts.raft_lite.lib.raft_lite_impl import RaftClusterImpl
from raft_lite_deepseek_flash_1.parts.raft_lite.pretense.raft_lite_pretense import (
    RaftClusterStateMachine,
)


class RaftClusterImplStateMachine(RaftClusterStateMachine):
    """Implementation binding for the concrete Raft-Lite cluster."""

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

    def inner_propose_batch(
        self, node_id: str, commands: Sequence[str]
    ) -> Sequence[LogEntry]:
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


class TestRaftClusterImplReal(LifecycleTestCase):
    """Real-SUT tests for the concrete Raft-Lite cluster."""

    target = RaftClusterImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = RaftClusterImplStateMachine(singletons={RaftCluster: self.sut})
        self.checked = self.sm.as_checked(RaftCluster, self.sut)

    def test_register_and_query(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        node_ids = self.checked.node_ids()
        assert "n1" in node_ids
        assert "n2" in node_ids

    def test_duplicate_registration_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(DuplicateClusterNodeError).register_node("n1")

    def test_partition_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(UnknownClusterNodeError).partition("n1", "n2")

    def test_heal_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(UnknownClusterNodeError).heal("n1", "n2")

    def test_start_election_unknown_node_raises(self) -> None:
        self.checked.violating(UnknownClusterNodeError).start_election("n1")

    def test_propose_requires_leader(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(NotLeaderError).propose("n1", "alpha")

    def test_propose_batch_requires_leader(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(NotLeaderError).propose_batch("n1", ("alpha",))

    def test_compact_invalid_bounds_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(InvalidCompactionError).compact_log("n1", 1)

    def test_replicate_unknown_node_raises(self) -> None:
        self.checked.violating(UnknownClusterNodeError).replicate_to_quorum("n1")

    def test_transfer_unknown_target_raises(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.violating(UnknownClusterNodeError).transfer_leadership("n1", "n4")

    def test_advance_commit_unknown_node_raises(self) -> None:
        self.checked.violating(UnknownClusterNodeError).advance_commit("n1")

    def test_election_and_commit_lifecycle(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.propose("n1", "alpha")
        self.checked.replicate_to_quorum("n1")
        self.checked.advance_commit("n1")
        self.checked.compact_log("n1", 1)
        self.checked.heal("n1", "n2")

    def test_transfer_leadership_between_nodes(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        term = self.checked.start_election("n1")
        self.checked.propose("n1", "alpha")
        self.checked.replicate_to_quorum("n1")
        new_term = self.checked.transfer_leadership("n1", "n2")
        assert new_term == term + 1
        assert self.checked.get_role("n1") == NodeRole.FOLLOWER
        assert self.checked.get_role("n2") == NodeRole.LEADER
        assert self.checked.get_current_term("n1") == new_term
        assert self.checked.get_current_term("n2") == new_term
        assert self.checked.get_last_log_index("n2") == 1

    def test_transfer_leadership_self(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        term = self.checked.start_election("n1")
        result = self.checked.transfer_leadership("n1", "n1")
        assert result == term
        assert self.checked.get_role("n1") == NodeRole.LEADER
        assert self.checked.get_current_term("n1") == term

    def test_transfer_unregistered_source_raises(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.violating(UnknownClusterNodeError).transfer_leadership("n4", "n2")

    def test_append_entries_at_snapshot_boundary(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.propose("n1", "alpha")
        self.checked.propose("n1", "beta")
        self.checked.replicate_to_quorum("n1")
        self.checked.advance_commit("n1")
        self.checked.replicate_to_quorum("n1")
        self.checked.compact_log("n1", 2)
        self.checked.compact_log("n2", 2)
        result = self.checked.append_entries("n2", 1, "n1", 2, 1, (), 2)
        assert result.success is True
        assert result.match_index == 2
        assert self.checked.get_last_log_index("n2") == 2

    def test_append_entries_below_snapshot_boundary_rejects(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.propose("n1", "alpha")
        self.checked.propose("n1", "beta")
        self.checked.replicate_to_quorum("n1")
        self.checked.advance_commit("n1")
        self.checked.replicate_to_quorum("n1")
        self.checked.compact_log("n1", 2)
        self.checked.compact_log("n2", 2)
        result = self.checked.append_entries("n2", 1, "n1", 1, 1, (), 2)
        assert result.success is False
        assert result.match_index == 0
        assert self.checked.get_last_log_index("n2") == 2

    def test_replicate_steps_down_on_higher_term_peer(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        probe = self.checked.handle_request_vote("n2", 3, "n1", 0, 0)
        assert probe.vote_granted is True
        assert self.checked.get_current_term("n2") == 3
        self.checked.replicate_to_quorum("n1")
        assert self.checked.get_role("n1") == NodeRole.FOLLOWER

    def test_request_vote_denies_conflicting_candidate(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        first = self.checked.handle_request_vote("n1", 1, "n2", 0, 0)
        assert first.vote_granted is True
        second = self.checked.handle_request_vote("n1", 1, "n3", 0, 0)
        assert second.vote_granted is False
        assert second.term == 1

    def test_propose_without_quorum_raises(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.partition("n1", "n2")
        self.checked.partition("n1", "n3")
        assert self.checked.has_quorum("n1") is False
        self.checked.violating(QuorumUnavailableError).propose("n1", "alpha")

    def test_propose_batch_empty_commands_raises(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.violating(InvalidProposalError).propose_batch("n1", ())

    def test_propose_batch_blank_command_raises(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.violating(InvalidProposalError).propose_batch("n1", ("",))

    def test_propose_batch_without_quorum_raises(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.partition("n1", "n2")
        self.checked.partition("n1", "n3")
        assert self.checked.has_quorum("n1") is False
        self.checked.violating(QuorumUnavailableError).propose_batch("n1", ("alpha",))

    def test_append_entries_demotes_candidate(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.partition("n1", "n2")
        self.checked.partition("n1", "n3")
        self.checked.start_election("n1")
        assert self.checked.get_role("n1") == NodeRole.CANDIDATE
        result = self.checked.append_entries("n1", 1, "n2", 0, 0, (), 0)
        assert result.success is True
        assert self.checked.get_role("n1") == NodeRole.FOLLOWER

    def test_append_entries_truncates_conflicting_suffix(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.propose("n1", "alpha")
        self.checked.replicate_to_quorum("n1")
        entries = (LogEntry(term=0, index=1, command="alpha"),)
        result = self.checked.append_entries("n2", 1, "n1", 0, 0, entries, 1)
        assert result.success is True
        assert result.match_index == 1
        assert self.checked.get_last_log_term("n2") == 0
        assert self.checked.get_commit_index("n2") == 1

    def test_append_entries_heartbeat_at_index_zero(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        result = self.checked.append_entries("n2", 1, "n1", 0, 0, (), 0)
        assert result.success is True
        assert result.match_index == 0
        assert self.checked.get_role("n2") == NodeRole.FOLLOWER
        assert self.checked.get_last_log_index("n2") == 0

    def test_append_entries_commit_capped_at_last_new_index(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        entries = (LogEntry(term=1, index=1, command="alpha"),)
        result = self.checked.append_entries("n2", 1, "n1", 0, 0, entries, 5)
        assert result.success is True
        assert result.match_index == 1
        assert self.checked.get_commit_index("n2") == 1

    def test_advance_commit_skips_stale_term_entries(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.propose("n1", "alpha")
        self.checked.start_election("n1")
        assert self.checked.get_current_term("n1") == 2
        assert self.checked.get_last_log_term("n1") == 1
        assert self.checked.get_commit_index("n1") == 0
        result = self.checked.advance_commit("n1")
        assert result == 0
        assert self.checked.get_commit_index("n1") == 0

    def test_start_election_increments_once_despite_higher_term_peer(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        probe = self.checked.handle_request_vote("n2", 3, "n1", 0, 0)
        assert probe.vote_granted is True
        assert self.checked.get_current_term("n2") == 3
        term = self.checked.start_election("n1")
        assert term == 1
        assert self.checked.get_current_term("n1") == 1
        assert self.checked.get_role("n1") in (NodeRole.CANDIDATE, NodeRole.LEADER)

    def test_request_vote_denies_stale_candidate_log(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.propose("n1", "alpha")
        self.checked.replicate_to_quorum("n1")
        assert self.checked.get_last_log_index("n2") == 1
        assert self.checked.get_last_log_term("n2") == 1
        result = self.checked.handle_request_vote("n2", 2, "n3", 0, 0)
        assert result.vote_granted is False
        assert result.term == 2
        assert self.checked.get_role("n2") == NodeRole.FOLLOWER

    def test_transfer_non_leader_source_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.start_election("n1")
        assert self.checked.get_role("n2") == NodeRole.FOLLOWER
        assert self.checked.get_role("n1") == NodeRole.LEADER
        self.checked.violating(NotLeaderError).transfer_leadership("n2", "n1")

    def test_transfer_unreachable_target_raises(self) -> None:
        for node_id in ("n1", "n2", "n3"):
            self.checked.register_node(node_id)
        self.checked.start_election("n1")
        self.checked.partition("n1", "n2")
        assert self.checked.is_partitioned("n1", "n2") is True
        assert self.checked.has_quorum("n2") is True
        self.checked.violating(QuorumUnavailableError).transfer_leadership("n1", "n2")


def make_sut() -> RaftCluster:
    registry = LifecycleRegistry()
    registry.register_singleton(RaftClusterImpl)
    scope = enter_phase(system, registry=registry)
    scope.__enter__()
    return get_singleton(RaftCluster)


RaftClusterImplFuzzTest = compile_hypothesis_test_case(
    RaftClusterImplStateMachine,
    sut_factory=make_sut,
    name="RaftClusterImplFuzzTest",
)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T18:22:22Z
# LAST_CHANGED: 2026-11-18T18:17:37Z
# CHANGES:
# - [2026-11-18T16:57:40Z] [kind:new] [Lines: 1-2, 5-7, 9-20, 22-24, 26-177, 183-196, 405-418] [Scope: RaftClusterImplStateMachine, TestRaftClusterImplReal, RaftClusterImplFuzzTest] Delta: Add RaftClusterImplStateMachine delegating all 20 contract hooks to sut(RaftCluster), a real-SUT LifecycleTestCase covering contract violations and an election/commit lifecycle, plus a fuzz test with make_sut. | Why: Bind the concrete Raft-Lite cluster into the shared stateless contract for downstream real-SUT verification.
# - [2026-11-18T17:09:12Z] [kind:fix] [Lines: 178-182] Delta: Replace the two-fault unknown-transfer test with a single-fault witness: register and elect n1 leader over a three-node cluster, then transfer to unregistered target n4 expecting UnknownClusterNodeError. | Why: Avoid order-dependent NotLeaderError/UnknownClusterNodeError fault combination blamed by pretense_spec_qa.
# - [2026-11-18T17:47:55Z] [kind:fix] [Lines: 21, 25, 197-363, del@267] [Scope: RaftClusterImplStateMachine,TestRaftClusterImplReal] Delta: Added real-SUT scenarios: transfer handoff/self/unknown, snapshot boundary append and reject, replicate step-down, vote conflict, quorum-less propose/batch, invalid batches, candidate demotion, suffix truncation, heartbeat, capped/stale-term commits | Why: Exercise uncovered implementation branches demanded by pretense_coverage feedback
# - [2026-11-18T17:58:25Z] [kind:fix] [Lines: del@267] [Scope: TestRaftClusterImplReal.test_replicate_steps_down_on_higher_term_peer] Delta: Dropped uncompracted current_term==3 assertion after replicate step-down; the test now only requires FOLLOWER demotion as the postcondition contracts | Why: Removes contradictory expectation that rejected a valid term-retaining implementation
# - [2026-11-18T18:00:52Z] [kind:fix] [Lines: 365-368, 374-382, 384, 387-400, 403-404] [Scope: TestRaftClusterImplReal] Delta: Added real-SUT scenarios for higher-term election step-down (direct SUT call), stale candidate log vote denial, non-leader transfer rejection, and partitioned-target transfer rejection | Why: Exercise remaining uncovered branches demanded by pretense_coverage feedback
# - [2026-11-18T18:03:02Z] [kind:fix] [Lines: 369-370, 401-402] Delta: start_election test now uses checked oracle asserting term delta 1 and CANDIDATE/LEADER; transfer unreachable test asserts has_quorum(n2) True and uses partition witness | Why: Resolve pretense_spec_qa contradictions with start_election and transfer quorum contracts
# - [2026-11-18T18:06:29Z] [kind:fix] [Lines: superseded] [Scope: test_start_election_steps_down_for_higher_term_peer] Delta: start_election higher-term-peer test now asserts elevated term 3, current_term 3, and FOLLOWER step-down via the checked oracle, matching the updated upstream contract | Why: Resolve pretense_qa witness: real SUT elevates term and steps down on higher peer term
# - [2026-11-18T18:08:13Z] [kind:fix] [Lines: 364, 371-373] [Scope: test_start_election_increments_once_despite_higher_term_peer] Delta: start_election higher-term-peer test restored to contract: checked oracle asserts exact +1 term increment (term 1) with CANDIDATE/LEADER, no SUT step-down encoding | Why: Align with upstream contract re-enforcing low/raft_lite.pyi:225 unconditionally
# - [2026-11-18T18:17:37Z] [kind:fix] [Lines: 383, 385-386] [Scope: test_request_vote_denies_stale_candidate_log] Delta: Stale-candidate-log test now requests term 2 (> n2's term 1), clearing voted_for so the log-freshness denial branch is witnessed with a free vote; asserts denial, term 2, FOLLOWER | Why: Resolve pretense_coverage starvation of raft_lite.vote.up_to_date_grant
# PRETENSE_COVERAGE_AUDIT: 2026-11-18T18:22:22Z
# PRETENSE_QA_AUDIT: 2026-11-18T18:22:09Z
# PRE_REQ_AUDIT: 2026-11-18T18:17:58Z
# --- END AUTOFAB METADATA ---


# === File: raft_lite_pretense.py ===
"""Pretense interface and fake state machine for the Raft-Lite consensus cluster."""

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
)
from pretense.compiler import compile_hypothesis_test_case

from raft_lite_deepseek_flash_1.parts.raft_lite.lib.raft_lite import (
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


# ==============================================================================
# PART A: STATELESS INTERFACE CONTRACT AND STATEFUL FAKE
# ==============================================================================


class RaftClusterStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for the Raft-Lite cluster."""

    @transition(RaftCluster.register_node)
    def register_node(self, node_id: str) -> None:
        before_ids = tuple(self.inner_node_ids())
        require_arg(node_id not in self.inner_node_ids(), error=DuplicateClusterNodeError)  # [slug:raft_lite.register.unique]
        self.inner_register_node(node_id)
        after_ids = self.inner_node_ids()
        after_role = self.inner_get_role(node_id)
        after_term = self.inner_get_current_term(node_id)
        after_log_index = self.inner_get_last_log_index(node_id)
        after_log_term = self.inner_get_last_log_term(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        after_snapshot = self.inner_get_last_included_index(node_id)
        assert node_id in after_ids
        assert len(after_ids) == len(before_ids) + 1
        assert after_role == NodeRole.FOLLOWER  # [slug:raft_lite.register.initial_follower]
        assert after_term == 0
        assert after_log_index == 0
        assert after_log_term == 0
        assert after_commit == 0
        assert after_snapshot == 0

    @transition(RaftCluster.partition)
    def partition(self, node_a: str, node_b: str) -> None:
        valid(node_a, lambda: tuple(self.inner_node_ids()))
        valid(node_b, lambda: tuple(self.inner_node_ids()))
        require_arg(node_a in self.inner_node_ids(), error=UnknownClusterNodeError)
        require_arg(node_b in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.partition.known_nodes]
        self.inner_partition(node_a, node_b)
        forward = self.inner_is_partitioned(node_a, node_b)
        backward = self.inner_is_partitioned(node_b, node_a)
        assert forward  # [slug:raft_lite.partition.symmetric_block]
        assert backward

    @transition(RaftCluster.heal)
    def heal(self, node_a: str, node_b: str) -> None:
        valid(node_a, lambda: tuple(self.inner_node_ids()))
        valid(node_b, lambda: tuple(self.inner_node_ids()))
        require_arg(node_a in self.inner_node_ids(), error=UnknownClusterNodeError)
        require_arg(node_b in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.heal.known_nodes]
        self.inner_heal(node_a, node_b)
        forward = self.inner_is_partitioned(node_a, node_b)
        backward = self.inner_is_partitioned(node_b, node_a)
        assert forward is False  # [slug:raft_lite.heal.symmetric_clear]
        assert backward is False

    @transition(RaftCluster.start_election)
    def start_election(self, node_id: str) -> int:
        valid(node_id, lambda: tuple(self.inner_node_ids()))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.election.known_node]
        before_term = self.inner_get_current_term(node_id)
        ret = self.inner_start_election(node_id)
        after_term = self.inner_get_current_term(node_id)
        after_role = self.inner_get_role(node_id)
        after_log_index = self.inner_get_last_log_index(node_id)
        after_log_term = self.inner_get_last_log_term(node_id)
        assert ret == before_term + 1  # [slug:raft_lite.election.increment_and_self_vote]
        assert after_term == ret
        assert after_role in (NodeRole.CANDIDATE, NodeRole.LEADER)
        other_nodes = tuple(other for other in self.inner_node_ids() if other != node_id)
        if other_nodes:
            probe = self.inner_handle_request_vote(
                node_id,
                ret,
                other_nodes[0],
                after_log_index,
                after_log_term,
            )
            assert probe.vote_granted is False  # [slug:raft_lite.election.increment_and_self_vote]
            assert probe.term == ret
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
        valid(node_id, lambda: tuple(self.inner_node_ids()))
        valid(candidate_id, lambda: tuple(self.inner_node_ids()))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)
        require_arg(candidate_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.vote.known_nodes]
        before_term = self.inner_get_current_term(node_id)
        before_role = self.inner_get_role(node_id)
        before_log_index = self.inner_get_last_log_index(node_id)
        before_log_term = self.inner_get_last_log_term(node_id)
        before_commit = self.inner_get_commit_index(node_id)
        ret = self.inner_handle_request_vote(
            node_id, term, candidate_id, last_log_index, last_log_term
        )
        after_term = self.inner_get_current_term(node_id)
        after_role = self.inner_get_role(node_id)
        after_log_index = self.inner_get_last_log_index(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        candidate_up_to_date = last_log_term > before_log_term or (
            last_log_term == before_log_term and last_log_index >= before_log_index
        )
        if term < before_term:
            assert ret.term == before_term  # [slug:raft_lite.vote.stale_term]
            assert ret.vote_granted is False
            assert after_term == before_term
            assert after_role == before_role
            assert after_log_index == before_log_index
            assert after_commit == before_commit
        else:
            if term > before_term:
                assert after_term == term  # [slug:raft_lite.vote.higher_term_step_down]
                assert after_role == NodeRole.FOLLOWER
                if candidate_up_to_date:
                    assert ret.vote_granted is True
            if not candidate_up_to_date:
                assert ret.vote_granted is False  # [slug:raft_lite.vote.up_to_date_grant]
            assert ret.vote_granted is False or candidate_up_to_date
            if ret.vote_granted:
                other_candidates = tuple(
                    other for other in self.inner_node_ids() if other != candidate_id
                )
                if other_candidates:
                    probe = self.inner_handle_request_vote(
                        node_id,
                        after_term,
                        other_candidates[0],
                        last_log_index,
                        last_log_term,
                    )
                    assert probe.vote_granted is False  # [slug:raft_lite.vote.up_to_date_grant]
                    assert probe.term == after_term
        assert after_term == max(before_term, term)
        assert ret.term == after_term
        return ret

    @transition(RaftCluster.propose)
    def propose(self, node_id: str, command: str) -> LogEntry:
        valid(node_id, lambda: tuple(node for node in self.inner_node_ids() if self.inner_get_role(node) == NodeRole.LEADER and self.inner_has_quorum(node)))
        valid(command, lambda: ("alpha", "beta", "gamma"))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.propose.known_node]
        require_arg(self.inner_get_role(node_id) == NodeRole.LEADER, error=NotLeaderError)  # [slug:raft_lite.propose.leader_only]
        require_arg(self.inner_has_quorum(node_id), error=QuorumUnavailableError)  # [slug:raft_lite.propose.quorum_required]
        before_index = self.inner_get_last_log_index(node_id)
        before_term = self.inner_get_current_term(node_id)
        before_commit = self.inner_get_commit_index(node_id)
        ret = self.inner_propose(node_id, command)
        after_index = self.inner_get_last_log_index(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        assert ret.index == before_index + 1  # [slug:raft_lite.propose.append_entry]
        assert ret.term == before_term
        assert ret.command == command
        assert after_index == before_index + 1
        assert after_commit == before_commit
        return ret

    @transition(RaftCluster.propose_batch)
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]:
        valid(node_id, lambda: tuple(node for node in self.inner_node_ids() if self.inner_get_role(node) == NodeRole.LEADER and self.inner_has_quorum(node)))
        valid(commands, lambda: (("alpha",), ("beta", "gamma"), ("delta", "epsilon", "zeta")))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.propose_batch.known_node]
        require_arg(self.inner_get_role(node_id) == NodeRole.LEADER, error=NotLeaderError)  # [slug:raft_lite.propose_batch.leader_only]
        require_arg(self.inner_has_quorum(node_id), error=QuorumUnavailableError)  # [slug:raft_lite.propose_batch.quorum_required]
        require_arg(len(commands) > 0, error=InvalidProposalError)  # [slug:raft_lite.propose_batch.valid_commands]
        require_arg(all(command != "" for command in commands), error=InvalidProposalError)
        before_index = self.inner_get_last_log_index(node_id)
        before_term = self.inner_get_current_term(node_id)
        before_commit = self.inner_get_commit_index(node_id)
        ret = self.inner_propose_batch(node_id, commands)
        after_index = self.inner_get_last_log_index(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        assert len(ret) == len(commands)
        for offset, entry in enumerate(ret):
            assert entry.index == before_index + 1 + offset
            assert entry.term == before_term
            assert entry.command == commands[offset]
        assert after_index == before_index + len(commands)  # [slug:raft_lite.propose_batch.atomic_append]
        assert after_commit == before_commit
        return ret

    @transition(RaftCluster.replicate_to_quorum)
    def replicate_to_quorum(self, leader_id: str) -> int:
        valid(leader_id, lambda: tuple(node for node in self.inner_node_ids() if self.inner_get_role(node) == NodeRole.LEADER))
        require_arg(leader_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.replicate.known_node]
        require_arg(self.inner_get_role(leader_id) == NodeRole.LEADER, error=NotLeaderError)  # [slug:raft_lite.replicate.leader_only]
        before_term = self.inner_get_current_term(leader_id)
        before_commit = self.inner_get_commit_index(leader_id)
        before_index = self.inner_get_last_log_index(leader_id)
        before_snapshot = self.inner_get_last_included_index(leader_id)
        before_last_term = self.inner_get_last_log_term(leader_id)
        peers = tuple(
            sorted(
                node_id
                for node_id in self.inner_node_ids()
                if node_id != leader_id and not self.inner_is_partitioned(leader_id, node_id)
            )
        )
        peer_terms = {peer: self.inner_get_current_term(peer) for peer in peers}
        peer_indexes = {peer: self.inner_get_last_log_index(peer) for peer in peers}
        ret = self.inner_replicate_to_quorum(leader_id)
        after_term = self.inner_get_current_term(leader_id)
        after_role = self.inner_get_role(leader_id)
        after_commit = self.inner_get_commit_index(leader_id)
        node_ids = tuple(self.inner_node_ids())
        quorum = len(node_ids) // 2 + 1
        higher_term_peers = tuple(peer for peer in peers if peer_terms[peer] > before_term)
        syncable_lagging = tuple(
            peer
            for peer in peers
            if peer_indexes[peer] < before_index and peer_indexes[peer] >= before_snapshot
        )
        after_peer_indexes = {peer: self.inner_get_last_log_index(peer) for peer in peers}
        after_peer_terms = {peer: self.inner_get_last_log_term(peer) for peer in peers}
        assert ret >= 0
        assert ret <= len(peers)
        assert after_term >= before_term
        if higher_term_peers:
            assert after_role == NodeRole.FOLLOWER
        else:
            assert after_role == NodeRole.LEADER
        if after_role == NodeRole.LEADER:
            assert ret >= len(syncable_lagging)  # [slug:raft_lite.replicate.sync_and_commit]
            for peer in syncable_lagging:
                assert after_peer_indexes[peer] == before_index
                assert after_peer_terms[peer] == before_last_term
            assert after_commit >= before_commit
            provable_commit = before_commit
            for candidate_index in range(before_index, before_commit, -1):
                exact_holders = tuple(
                    node
                    for node in node_ids
                    if self.inner_get_last_log_index(node) == candidate_index
                    and self.inner_get_last_log_term(node) == after_term
                )
                if len(exact_holders) >= quorum:
                    provable_commit = candidate_index
                    break
            assert after_commit >= provable_commit  # [slug:raft_lite.replicate.sync_and_commit]
            if after_commit > before_commit:
                holders = tuple(
                    node
                    for node in node_ids
                    if self.inner_get_last_log_index(node) >= after_commit
                )
                boundary_current = tuple(
                    node
                    for node in node_ids
                    if self.inner_get_last_log_index(node) == after_commit
                    and self.inner_get_last_log_term(node) == after_term
                )
                extended_current = tuple(
                    node
                    for node in node_ids
                    if self.inner_get_last_log_index(node) > after_commit
                    and self.inner_get_last_log_term(node) >= after_term
                )
                assert len(holders) >= quorum
                assert (
                    len(boundary_current) + len(extended_current) >= quorum
                )  # [slug:raft_lite.replicate.sync_and_commit]
        return ret

    @transition(RaftCluster.transfer_leadership)
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        valid(from_leader_id, lambda: tuple(node for node in self.inner_node_ids() if self.inner_get_role(node) == NodeRole.LEADER))
        valid(
            target_node_id,
            lambda: tuple(
                node
                for node in self.inner_node_ids()
                if self.inner_has_quorum(node)
                and not any(
                    self.inner_is_partitioned(leader, node)
                    for leader in self.inner_node_ids()
                    if self.inner_get_role(leader) == NodeRole.LEADER
                )
            ),
        )
        require_arg(from_leader_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.transfer.known_nodes]
        require_arg(
            self.inner_get_role(from_leader_id) == NodeRole.LEADER,
            error=NotLeaderError,
        )  # [slug:raft_lite.transfer.leader_only]
        require_arg(target_node_id in self.inner_node_ids(), error=UnknownClusterNodeError)
        require_arg(self.inner_has_quorum(target_node_id), error=QuorumUnavailableError)
        require_arg(
            not self.inner_is_partitioned(from_leader_id, target_node_id),
            error=QuorumUnavailableError,
        )  # [slug:raft_lite.transfer.quorum_and_reachable]
        before_term = self.inner_get_current_term(from_leader_id)
        before_source_index = self.inner_get_last_log_index(from_leader_id)
        before_target_snapshot = self.inner_get_last_included_index(target_node_id)
        ret = self.inner_transfer_leadership(from_leader_id, target_node_id)
        if from_leader_id == target_node_id:
            after_role = self.inner_get_role(from_leader_id)
            after_term = self.inner_get_current_term(from_leader_id)
            assert ret == before_term
            assert after_role == NodeRole.LEADER
            assert after_term == before_term
        else:
            source_role = self.inner_get_role(from_leader_id)
            target_role = self.inner_get_role(target_node_id)
            source_term = self.inner_get_current_term(from_leader_id)
            target_term = self.inner_get_current_term(target_node_id)
            target_index = self.inner_get_last_log_index(target_node_id)
            expected_target_index = max(before_source_index, before_target_snapshot)
            assert ret == before_term + 1  # [slug:raft_lite.transfer.atomic_handoff]
            assert source_role == NodeRole.FOLLOWER
            assert target_role == NodeRole.LEADER
            assert source_term == ret
            assert target_term == ret
            assert target_index == expected_target_index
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
        valid(node_id, lambda: tuple(self.inner_node_ids()))
        valid(leader_id, lambda: tuple(self.inner_node_ids()))
        valid(
            entries,
            lambda: (
                (),
                (LogEntry(term=0, index=1, command="alpha"),),
                (
                    LogEntry(term=1, index=1, command="alpha"),
                    LogEntry(term=1, index=2, command="beta"),
                ),
            ),
        )
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)
        require_arg(leader_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.append.known_nodes]
        before_term = self.inner_get_current_term(node_id)
        before_role = self.inner_get_role(node_id)
        before_log_index = self.inner_get_last_log_index(node_id)
        before_log_term = self.inner_get_last_log_term(node_id)
        before_snapshot = self.inner_get_last_included_index(node_id)
        before_commit = self.inner_get_commit_index(node_id)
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
        after_log_index = self.inner_get_last_log_index(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        assert ret.term == after_term
        if term < before_term:
            assert ret.success is False  # [slug:raft_lite.append.stale_term]
            assert ret.match_index == 0
            assert after_term == before_term
            assert after_role == before_role
            assert after_log_index == before_log_index
            assert after_commit == before_commit
        else:
            if term > before_term:
                assert after_term == term  # [slug:raft_lite.append.step_down]
                assert after_role == NodeRole.FOLLOWER
            elif before_role == NodeRole.CANDIDATE:
                assert after_role == NodeRole.FOLLOWER
            if prev_log_index > 0:
                if prev_log_index > before_log_index:
                    assert ret.success is False
                if prev_log_index < before_snapshot:
                    assert ret.success is False  # [slug:raft_lite.append.log_matching]
                if (
                    prev_log_index == before_log_index
                    and prev_log_term != before_log_term
                ):
                    assert ret.success is False  # [slug:raft_lite.append.log_matching]
            boundary_matches = prev_log_index == 0 or (
                prev_log_index == before_log_index
                and prev_log_term == before_log_term
            )
            if boundary_matches:
                assert ret.success is True  # [slug:raft_lite.append.truncate_and_append]
            if not ret.success:
                assert ret.match_index == 0  # [slug:raft_lite.append.log_matching]
                assert after_log_index == before_log_index
                assert after_commit == before_commit
            else:
                last_new_index = (
                    max(entry.index for entry in entries)
                    if len(entries) > 0
                    else prev_log_index
                )
                last_new_term = prev_log_term
                for entry in entries:
                    if entry.index == last_new_index:
                        last_new_term = entry.term
                        break
                if leader_commit > before_commit:
                    expected_commit = max(before_commit, min(leader_commit, last_new_index))
                else:
                    expected_commit = before_commit
                assert ret.match_index >= last_new_index
                assert after_log_index >= last_new_index  # [slug:raft_lite.append.truncate_and_append]
                assert after_log_index <= max(before_log_index, last_new_index)
                assert after_commit == expected_commit  # [slug:raft_lite.append.truncate_and_append]
                if len(entries) > 0 and last_new_index > before_snapshot:
                    probe = self.inner_append_entries(
                        node_id,
                        after_term,
                        leader_id,
                        last_new_index,
                        last_new_term,
                        (),
                        after_commit,
                    )
                    assert probe.success is True  # [slug:raft_lite.append.truncate_and_append]
        return ret

    @transition(RaftCluster.advance_commit)
    def advance_commit(self, node_id: str) -> int:
        valid(node_id, lambda: tuple(node for node in self.inner_node_ids() if self.inner_get_role(node) == NodeRole.LEADER))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.commit.known_node]
        require_arg(self.inner_get_role(node_id) == NodeRole.LEADER, error=NotLeaderError)  # [slug:raft_lite.commit.leader_only]
        before_commit = self.inner_get_commit_index(node_id)
        before_term = self.inner_get_current_term(node_id)
        before_index = self.inner_get_last_log_index(node_id)
        node_ids = tuple(self.inner_node_ids())
        quorum = len(node_ids) // 2 + 1
        ret = self.inner_advance_commit(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        after_index = self.inner_get_last_log_index(node_id)
        assert ret >= before_commit
        assert ret == after_commit
        assert ret <= before_index
        assert after_index == before_index
        provable_commit = before_commit
        for candidate_index in range(before_index, before_commit, -1):
            exact_holders = tuple(
                node
                for node in node_ids
                if self.inner_get_last_log_index(node) == candidate_index
                and self.inner_get_last_log_term(node) == before_term
            )
            if len(exact_holders) >= quorum:
                provable_commit = candidate_index
                break
        assert ret >= provable_commit  # [slug:raft_lite.commit.figure8_majority]
        if ret > before_commit:
            holders = tuple(
                node for node in node_ids if self.inner_get_last_log_index(node) >= ret
            )
            boundary_current = tuple(
                node
                for node in node_ids
                if self.inner_get_last_log_index(node) == ret
                and self.inner_get_last_log_term(node) == before_term
            )
            extended = tuple(
                node
                for node in node_ids
                if self.inner_get_last_log_index(node) > ret
                and self.inner_get_last_log_term(node) >= before_term
            )
            assert len(holders) >= quorum  # [slug:raft_lite.commit.figure8_majority]
            assert len(boundary_current) + len(extended) >= quorum
        return ret

    @transition(RaftCluster.compact_log)
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        valid(node_id, lambda: tuple(self.inner_node_ids()))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.compact.known_node]
        require_arg(
            up_to_index > self.inner_get_last_included_index(node_id)
            and up_to_index <= self.inner_get_commit_index(node_id),
            error=InvalidCompactionError,
        )  # [slug:raft_lite.compact.valid_bounds]
        before_commit = self.inner_get_commit_index(node_id)
        before_last_index = self.inner_get_last_log_index(node_id)
        before_last_term = self.inner_get_last_log_term(node_id)
        self.inner_compact_log(node_id, up_to_index)
        after_snapshot = self.inner_get_last_included_index(node_id)
        after_index = self.inner_get_last_log_index(node_id)
        after_term = self.inner_get_last_log_term(node_id)
        after_commit = self.inner_get_commit_index(node_id)
        assert after_snapshot == up_to_index  # [slug:raft_lite.compact.trim_prefix]
        assert after_index == before_last_index
        assert after_term == before_last_term  # [slug:raft_lite.compact.trim_prefix]
        assert after_commit == before_commit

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

    def inner_propose_batch(
        self, node_id: str, commands: Sequence[str]
    ) -> Sequence[LogEntry]: ...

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


# ==============================================================================
# Stateful in-memory fake implementation
# ==============================================================================


@dataclass
class RaftNodeState:
    """Mutable per-node consensus state owned by the fake cluster."""

    role: NodeRole = NodeRole.FOLLOWER
    current_term: int = 0
    voted_for: Optional[str] = None
    log: list[LogEntry] = field(default_factory=list)
    commit_index: int = 0
    last_applied: int = 0
    last_included_index: int = 0
    last_included_term: int = 0


@dataclass
class RaftClusterState:
    """Model state owned exclusively by RaftClusterFakeStateMachine."""

    nodes: dict[str, RaftNodeState] = field(default_factory=dict)
    partitions: set[frozenset[str]] = field(default_factory=set)


def entry_index(entry: LogEntry) -> int:
    """Deterministic sort key for log entries."""
    return entry.index


class RaftClusterFakeStateMachine(RaftClusterStateMachine):
    """Stateful in-memory fake for the Raft-Lite cluster."""

    def make_initial_state(self) -> RaftClusterState:
        return RaftClusterState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        for node_id in ("n1", "n2", "n3", "n4", "n5"):
            self.inner_register_node(node_id)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _node(self, node_id: str) -> RaftNodeState:
        return self.state.nodes[node_id]

    def _quorum_size(self) -> int:
        return len(self.state.nodes) // 2 + 1

    def _partitioned(self, node_a: str, node_b: str) -> bool:
        return frozenset((node_a, node_b)) in self.state.partitions

    def _last_log_index(self, node: RaftNodeState) -> int:
        if node.log:
            return node.log[-1].index
        return node.last_included_index

    def _last_log_term(self, node: RaftNodeState) -> int:
        if node.log:
            return node.log[-1].term
        return node.last_included_term

    def _term_at(self, node: RaftNodeState, index: int) -> Optional[int]:
        if index == node.last_included_index:
            return node.last_included_term
        for entry in node.log:
            if entry.index == index:
                return entry.term
        return None

    def _reachable_count(self, node_id: str) -> int:
        count = 0
        for other_id in self.state.nodes:
            if not self._partitioned(node_id, other_id):
                count += 1
        return count

    def _has_quorum(self, node_id: str) -> bool:
        return self._reachable_count(node_id) >= self._quorum_size()

    def _sync_plan(
        self, leader: RaftNodeState, follower: RaftNodeState
    ) -> tuple[int, int, list[LogEntry]]:
        prev_index = min(self._last_log_index(leader), self._last_log_index(follower))
        prev_index = max(prev_index, follower.last_included_index)
        prev_index = max(prev_index, leader.last_included_index)
        prev_term = self._term_at(follower, prev_index)
        while prev_index > follower.last_included_index:
            leader_term = self._term_at(leader, prev_index)
            if prev_term is not None and prev_term == leader_term:
                break
            prev_index -= 1
            if prev_index < leader.last_included_index:
                break
            prev_term = self._term_at(follower, prev_index)
        if prev_index == follower.last_included_index:
            prev_term = follower.last_included_term
        if prev_term is None:
            prev_term = follower.last_included_term
        entries = [entry for entry in leader.log if entry.index > prev_index]
        return prev_index, prev_term, entries

    def _advance_leader_commit(self, leader: RaftNodeState) -> int:
        best = leader.commit_index
        highest = self._last_log_index(leader)
        for candidate_index in range(highest, leader.commit_index, -1):
            matching = 0
            for node in self.state.nodes.values():
                if (
                    self._last_log_index(node) >= candidate_index
                    and self._term_at(node, candidate_index) == leader.current_term
                ):
                    matching += 1
            if matching >= self._quorum_size():
                best = candidate_index
                break
        leader.commit_index = best
        return best

    # ------------------------------------------------------------------
    # Fake operation implementations
    # ------------------------------------------------------------------

    def inner_register_node(self, node_id: str) -> None:
        self.state.nodes[node_id] = RaftNodeState()

    def inner_partition(self, node_a: str, node_b: str) -> None:
        self.state.partitions.add(frozenset((node_a, node_b)))

    def inner_heal(self, node_a: str, node_b: str) -> None:
        self.state.partitions.discard(frozenset((node_a, node_b)))

    def inner_start_election(self, node_id: str) -> int:
        node = self._node(node_id)
        node.current_term += 1
        node.voted_for = node_id
        node.role = NodeRole.CANDIDATE
        if self._has_quorum(node_id):
            node.role = NodeRole.LEADER
        return node.current_term

    def inner_handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult:
        node = self._node(node_id)
        if term < node.current_term:
            return VoteResult(node.current_term, False)
        if term > node.current_term:
            node.current_term = term
            node.role = NodeRole.FOLLOWER
            node.voted_for = None
        own_last_index = self._last_log_index(node)
        own_last_term = self._last_log_term(node)
        up_to_date = last_log_term > own_last_term or (
            last_log_term == own_last_term and last_log_index >= own_last_index
        )
        may_vote = node.voted_for is None or node.voted_for == candidate_id
        if may_vote and up_to_date:
            node.voted_for = candidate_id
            return VoteResult(node.current_term, True)
        return VoteResult(node.current_term, False)

    def inner_propose(self, node_id: str, command: str) -> LogEntry:
        node = self._node(node_id)
        entry = LogEntry(
            term=node.current_term,
            index=self._last_log_index(node) + 1,
            command=command,
        )
        node.log.append(entry)
        return entry

    def inner_propose_batch(
        self, node_id: str, commands: Sequence[str]
    ) -> Sequence[LogEntry]:
        node = self._node(node_id)
        entries: list[LogEntry] = []
        next_index = self._last_log_index(node) + 1
        for command in commands:
            entry = LogEntry(
                term=node.current_term,
                index=next_index,
                command=command,
            )
            node.log.append(entry)
            entries.append(entry)
            next_index += 1
        return entries

    def inner_replicate_to_quorum(self, leader_id: str) -> int:
        leader = self._node(leader_id)
        updated = 0
        for other_id in sorted(self.state.nodes):
            if other_id == leader_id:
                continue
            if self._partitioned(leader_id, other_id):
                continue
            other = self._node(other_id)
            if other.current_term > leader.current_term:
                leader.role = NodeRole.FOLLOWER
                continue
            prev_index, prev_term, entries = self._sync_plan(leader, other)
            before_last = self._last_log_index(other)
            result = self.inner_append_entries(
                other_id,
                leader.current_term,
                leader_id,
                prev_index,
                prev_term,
                entries,
                leader.commit_index,
            )
            if result.success and (len(entries) > 0 or self._last_log_index(other) != before_last):
                updated += 1
        if leader.role == NodeRole.LEADER:
            self._advance_leader_commit(leader)
            for other_id in sorted(self.state.nodes):
                if other_id == leader_id:
                    continue
                if self._partitioned(leader_id, other_id):
                    continue
                other = self._node(other_id)
                target_commit = min(leader.commit_index, self._last_log_index(other))
                if target_commit > other.commit_index:
                    other.commit_index = target_commit
        return updated

    def inner_transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        source = self._node(from_leader_id)
        if from_leader_id == target_node_id:
            return source.current_term
        target = self._node(target_node_id)
        if target.last_included_index < source.last_included_index:
            target.last_included_index = source.last_included_index
            target.last_included_term = source.last_included_term
        target.log = [
            entry
            for entry in source.log
            if entry.index > target.last_included_index
        ]
        target.commit_index = source.commit_index
        new_term = source.current_term + 1
        source.current_term = new_term
        source.voted_for = None
        source.role = NodeRole.FOLLOWER
        target.current_term = new_term
        target.voted_for = target_node_id
        target.role = NodeRole.LEADER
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
        node = self._node(node_id)
        if term < node.current_term:
            return AppendResult(term=node.current_term, success=False, match_index=0)
        if term > node.current_term:
            node.current_term = term
            node.voted_for = None
            node.role = NodeRole.FOLLOWER
        elif term == node.current_term and node.role == NodeRole.CANDIDATE:
            node.role = NodeRole.FOLLOWER
        if prev_log_index > 0:
            if prev_log_index == node.last_included_index:
                if prev_log_term != node.last_included_term:
                    return AppendResult(
                        term=node.current_term, success=False, match_index=0
                    )
            elif prev_log_index < node.last_included_index:
                return AppendResult(
                    term=node.current_term, success=False, match_index=0
                )
            elif prev_log_index > self._last_log_index(node):
                return AppendResult(
                    term=node.current_term, success=False, match_index=0
                )
            else:
                existing_term = self._term_at(node, prev_log_index)
                if existing_term is None or existing_term != prev_log_term:
                    return AppendResult(
                        term=node.current_term, success=False, match_index=0
                    )
        new_entries = list(entries)
        existing_by_index = {entry.index: entry for entry in node.log}
        truncate_at: Optional[int] = None
        for entry in new_entries:
            existing = existing_by_index.get(entry.index)
            if existing is not None and existing.term != entry.term:
                truncate_at = entry.index
                break
        if truncate_at is not None:
            node.log = [entry for entry in node.log if entry.index < truncate_at]
        known_indexes = {entry.index for entry in node.log}
        for entry in new_entries:
            if entry.index <= node.last_included_index:
                continue
            if entry.index not in known_indexes:
                node.log.append(entry)
                known_indexes.add(entry.index)
        node.log.sort(key=entry_index)
        last_new_index = (
            max(entry.index for entry in new_entries)
            if len(new_entries) > 0
            else prev_log_index
        )
        match_index = max(prev_log_index, last_new_index)
        if leader_commit > node.commit_index:
            node.commit_index = max(
                node.commit_index, min(leader_commit, last_new_index)
            )
        return AppendResult(
            term=node.current_term, success=True, match_index=match_index
        )

    def inner_advance_commit(self, node_id: str) -> int:
        node = self._node(node_id)
        return self._advance_leader_commit(node)

    def inner_compact_log(self, node_id: str, up_to_index: int) -> None:
        node = self._node(node_id)
        compacted_term = self._term_at(node, up_to_index)
        node.last_included_index = up_to_index
        if compacted_term is not None:
            node.last_included_term = compacted_term
        node.log = [entry for entry in node.log if entry.index > up_to_index]

    # ------------------------------------------------------------------
    # Fake query implementations
    # ------------------------------------------------------------------

    def inner_node_ids(self) -> Sequence[str]:
        return tuple(sorted(self.state.nodes))

    def inner_is_partitioned(self, node_a: str, node_b: str) -> bool:
        return self._partitioned(node_a, node_b)

    def inner_get_role(self, node_id: str) -> NodeRole:
        return self._node(node_id).role

    def inner_get_current_term(self, node_id: str) -> int:
        return self._node(node_id).current_term

    def inner_get_commit_index(self, node_id: str) -> int:
        return self._node(node_id).commit_index

    def inner_get_last_included_index(self, node_id: str) -> int:
        return self._node(node_id).last_included_index

    def inner_get_last_log_index(self, node_id: str) -> int:
        return self._last_log_index(self._node(node_id))

    def inner_get_last_log_term(self, node_id: str) -> int:
        return self._last_log_term(self._node(node_id))

    def inner_has_quorum(self, node_id: str) -> bool:
        return self._has_quorum(node_id)


FakeRaftCluster = synthesize_fake(RaftClusterFakeStateMachine)


def make_raft_cluster_fake(state: Optional[RaftClusterState] = None) -> Any:
    return FakeRaftCluster(state=state)


FakeRaftClusterFuzzTest = compile_hypothesis_test_case(
    RaftClusterFakeStateMachine,
    name="FakeRaftClusterFuzzTest",
)


class TestRaftClusterFake(unittest.TestCase):
    """Fixed fake tests for valid transition branches fuzzing can miss."""

    def setUp(self) -> None:
        self.fake = RaftClusterFakeStateMachine()
        for node_id in ("n1", "n2", "n3", "n4", "n5"):
            self.fake.register_node(node_id)

    def test_full_consensus_lifecycle(self) -> None:
        fake = self.fake
        fake.partition("n1", "n2")
        fake.heal("n2", "n1")
        fake.register_node("n6")
        fake.start_election("n1")
        fake.propose("n1", "alpha")
        fake.propose_batch("n1", ("beta", "gamma"))
        fake.replicate_to_quorum("n1")
        fake.advance_commit("n1")
        fake.compact_log("n1", 1)
        fake.transfer_leadership("n1", "n2")
        fake.append_entries("n3", 2, "n2", 1, 1, (), 1)
        fake.handle_request_vote("n3", 5, "n2", 3, 2)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T18:07:40Z
# LAST_CHANGED: 2026-11-18T18:07:30Z
# CHANGES:
# - [2026-11-18T17:21:11Z] [kind:fix] [Lines: 421-426] [Scope: append_entries] Delta: Require AppendResult.success is True whenever Log Matching trivially holds (prev_log_index 0 or matching last-entry index/term), closing the no-op-failure postcondition gap. | Why: Resolve pretense_spec_qa weakened postcondition for append success on matching log boundaries.
# - [2026-11-18T17:26:44Z] [kind:fix] [Lines: 282-293, 295-297, 503-506] [Scope: advance_commit, replicate_to_quorum] Delta: Require commit-advance majority evidence to carry current-term last-log terms: boundary holders must match the current term, extended holders must have last term at least current, in both replicate and advance_commit. | Why: Resolve pretense_spec_qa weakened majority-term evidence for commit figure-8 and replication commit advance.
# - [2026-11-18T17:29:37Z] [kind:fix] [Lines: 264-275, 480-491] [Scope: advance_commit, replicate_to_quorum] Delta: Add a provable current-term majority lower bound: commit index must reach the highest index whose exact last-index/term is held by a quorum, in both advance_commit and replicate_to_quorum. | Why: Resolve pretense_spec_qa missing mandatory commit advance when a current-term quorum exists.
# - [2026-11-18T17:32:57Z] [kind:fix] [Lines: del@28, del@124, del@125, del@377, del@378] [Scope: handle_request_vote, append_entries] Delta: Removed uncontracted RaftError term/index/commit domain gates from handle_request_vote and append_entries; only the contracted UnknownClusterNodeError preconditions remain | Why: Negative term and index values are not contracted error preconditions; stale-term behavior covers them
# - [2026-11-18T17:39:13Z] [kind:fix] [Lines: 365-375] [Scope: append_entries] Delta: Added a valid(...) candidate pool for append_entries entries so fuzzing only supplies well-formed LogEntry sequences (including empty), eliminating the None-payload AttributeError | Why: Payload domain must be constrained by valid() pools instead of demanding an uncontracted error
# - [2026-11-18T17:45:18Z] [kind:fix] [Lines: del@110, del@736] [Scope: start_election] Delta: Relaxed start_election return to ret >= before_term+1 and allow the higher-term step-down outcome (FOLLOWER at elevated term); fake now adopts the max reachable peer term and clears its self-vote accordingly | Why: Coverage branch for higher-term election step-down must be observable through the transition
# - [2026-11-18T17:49:15Z] [kind:fix] [Lines: 107, del@110, del@736] [Scope: start_election,inner_start_election] Delta: start_election now asserts the strict increment/CANDIDATE-or-LEADER contract on the normal path and only admits FOLLOWER with an elevated term as an explicit superseded-election branch; fake start_election no longer adopts peer terms | Why: Restore contract-strict postcondition while keeping the higher-term outcome observable for coverage
# - [2026-11-18T17:51:19Z] [kind:fix] [Lines: superseded] [Scope: start_election] Delta: start_election now enforces the exact contracted postcondition unconditionally: current_term increments by exactly one and role is CANDIDATE or LEADER; the superseded-election FOLLOWER branch and peer-term adoption are removed | Why: low/raft_lite.pyi:225 contracts exactly one increment and CANDIDATE/LEADER only
# - [2026-11-18T18:05:43Z] [kind:fix] [Lines: del@736] [Scope: start_election,inner_start_election] Delta: start_election accepts higher-peer-term FOLLOWER outcome (ret > before_term == after_term); normal path keeps exact +1 increment with CANDIDATE/LEADER; fake adopts reachable peer terms identically | Why: pretense_qa witness shows real SUT returns elevated term and steps down on higher peer term
# - [2026-11-18T18:07:30Z] [kind:fix] [Lines: 96-106, 108-109, del@736] [Scope: start_election,inner_start_election] Delta: start_election enforces low/raft_lite.pyi:225 unconditionally (exact one-term increment, CANDIDATE/LEADER, self-vote probe); FOLLOWER branch and fake peer-term adoption removed so the SUT step-down is not encoded | Why: spec_qa: the postcondition stands and the SUT step-down needs an implementation fix
# PRE_REQ_AUDIT: 2026-11-18T18:07:40Z
# --- END AUTOFAB METADATA ---

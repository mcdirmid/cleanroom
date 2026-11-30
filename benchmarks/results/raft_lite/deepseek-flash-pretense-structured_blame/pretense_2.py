# === File: raft_lite_impl_pretense.py ===
"""Pretense implementation binding and real-SUT tests for the Raft-Lite cluster."""

from __future__ import annotations

from typing import Any, Sequence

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
from raft_lite_deepseek_flash_1.parts.raft_lite.lib.raft_lite_impl import (
    RaftClusterImpl,
)
from raft_lite_deepseek_flash_1.parts.raft_lite.pretense.raft_lite_pretense import (
    RaftClusterStateMachine,
)


class RaftClusterImplStateMachine(RaftClusterStateMachine):
    """Implementation binding for RaftClusterImpl."""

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
            node_id,
            term,
            candidate_id,
            last_log_index,
            last_log_term,
        )

    def inner_propose(self, node_id: str, command: str) -> LogEntry:
        return sut(RaftCluster).propose(node_id, command)

    def inner_propose_batch(
        self, node_id: str, commands: Sequence[str]
    ) -> Sequence[LogEntry]:
        return sut(RaftCluster).propose_batch(node_id, commands)

    def inner_replicate_to_quorum(self, leader_id: str) -> int:
        return sut(RaftCluster).replicate_to_quorum(leader_id)

    def inner_transfer_leadership(
        self, from_leader_id: str, target_node_id: str
    ) -> int:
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


def make_sut() -> dict[type[Any], Any]:
    registry = LifecycleRegistry()
    registry.register_singleton(
        RaftClusterImpl,
        keys=[RaftClusterImpl, RaftCluster],
        tier=system,
    )
    scope = enter_phase(system, registry=registry)
    scope.__enter__()
    impl = get_singleton(RaftCluster)
    return {RaftClusterImpl: impl, RaftCluster: impl}


RaftClusterImplFuzzTest = compile_hypothesis_test_case(
    RaftClusterImplStateMachine,
    sut_factory=make_sut,
    name="RaftClusterImplFuzzTest",
)


class TestRaftClusterImplReal(LifecycleTestCase):
    """Real-SUT conformance checks for implementation-only facets and contract errors."""

    target = RaftClusterImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = RaftClusterImplStateMachine(
            singletons={RaftClusterImpl: self.sut, RaftCluster: self.sut}
        )
        self.checked = self.sm.as_checked(RaftCluster, self.sut)

    def test_register_partition_heal_and_election(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.assertEqual(tuple(self.sut.node_ids()), ("n1", "n2", "n3"))
        self.checked.partition("n1", "n2")
        self.assertTrue(self.sut.is_partitioned("n1", "n2"))
        self.assertTrue(self.sut.is_partitioned("n2", "n1"))
        self.checked.heal("n1", "n2")
        self.assertFalse(self.sut.is_partitioned("n1", "n2"))
        term = self.checked.start_election("n1")
        self.assertEqual(term, 1)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("n1"), 1)

    def test_propose_replicate_advance_and_compact(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        entry = self.checked.propose("n1", "set")
        self.assertEqual(entry.term, 1)
        self.assertEqual(entry.index, 1)
        self.assertEqual(entry.command, "set")
        batch = self.checked.propose_batch("n1", ("delete", "noop"))
        self.assertEqual([item.index for item in batch], [2, 3])
        updated = self.checked.replicate_to_quorum("n1")
        self.assertEqual(updated, 2)
        commit = self.checked.advance_commit("n1")
        self.assertEqual(commit, 3)
        self.checked.compact_log("n1", 2)
        self.assertEqual(self.sut.get_last_included_index("n1"), 2)
        self.assertEqual(self.sut.get_last_log_index("n1"), 3)

    def test_compact_full_log_preserves_snapshot_metadata(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.propose("n1", "delete")
        self.checked.replicate_to_quorum("n1")
        self.checked.compact_log("n1", 2)
        self.assertEqual(self.sut.get_last_included_index("n1"), 2)
        self.assertEqual(self.sut.get_last_log_index("n1"), 2)
        self.assertEqual(self.sut.get_last_log_term("n1"), 1)

    def test_append_entries_log_matching_and_stale_term(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        accepted = self.checked.append_entries("n2", 1, "n1", 0, 0, (), 0)
        self.assertTrue(accepted.success)
        entry = LogEntry(term=1, index=1, command="set")
        committed = self.checked.append_entries("n2", 1, "n1", 0, 0, (entry,), 1)
        self.assertTrue(committed.success)
        self.assertEqual(self.sut.get_commit_index("n2"), 1)
        stale = self.checked.append_entries("n2", 0, "n1", 0, 0, (), 0)
        self.assertFalse(stale.success)
        self.assertEqual(stale.match_index, 0)
        rejected = self.checked.append_entries("n3", 1, "n1", 1, 1, (), 0)
        self.assertFalse(rejected.success)
        self.assertEqual(rejected.match_index, 0)

    def test_append_entries_snapshot_boundary(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.replicate_to_quorum("n1")
        self.checked.compact_log("n1", 1)
        matched = self.checked.append_entries("n1", 1, "n2", 1, 1, (), 0)
        self.assertTrue(matched.success)
        mismatched = self.checked.append_entries("n1", 1, "n2", 1, 0, (), 0)
        self.assertFalse(mismatched.success)
        self.assertEqual(mismatched.match_index, 0)

    def test_request_vote_grants_and_steps_down(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        granted = self.checked.handle_request_vote("n2", 1, "n1", 0, 0)
        self.assertTrue(granted.vote_granted)
        self.assertEqual(granted.term, 1)
        stale = self.checked.handle_request_vote("n2", 0, "n1", 0, 0)
        self.assertFalse(stale.vote_granted)
        self.assertEqual(stale.term, 1)
        stepped = self.checked.handle_request_vote("n3", 2, "n2", 0, 0)
        self.assertTrue(stepped.vote_granted)
        self.assertEqual(self.sut.get_current_term("n3"), 2)
        self.assertEqual(self.sut.get_role("n3"), NodeRole.FOLLOWER)

    def test_transfer_leadership_handoff(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        term = self.checked.transfer_leadership("n1", "n2")
        self.assertEqual(term, 2)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(self.sut.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("n2"), 2)
        same = self.checked.transfer_leadership("n2", "n2")
        self.assertEqual(same, 2)

    def test_partition_blocks_quorum(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.partition("n1", "n2")
        self.assertTrue(self.sut.has_quorum("n1"))
        self.checked.partition("n1", "n3")
        self.assertFalse(self.sut.has_quorum("n1"))

    def test_append_entries_compacted_follower_predecessor(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.propose("n1", "delete")
        self.checked.replicate_to_quorum("n1")
        committed = self.checked.append_entries("n2", 1, "n1", 0, 0, (), 2)
        self.assertTrue(committed.success)
        self.checked.compact_log("n2", 1)
        boundary = self.checked.append_entries("n2", 1, "n1", 1, 1, (), 0)
        self.assertTrue(boundary.success)
        self.checked.compact_log("n2", 2)
        below = self.checked.append_entries("n2", 1, "n1", 1, 1, (), 0)
        self.assertFalse(below.success)
        self.assertEqual(below.match_index, 0)

    def test_append_entries_truncates_conflicting_suffix(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        original = LogEntry(term=1, index=1, command="set")
        accepted = self.checked.append_entries("n2", 1, "n1", 0, 0, (original,), 0)
        self.assertTrue(accepted.success)
        conflicting = LogEntry(term=2, index=1, command="delete")
        replaced = self.checked.append_entries("n2", 2, "n1", 0, 0, (conflicting,), 0)
        self.assertTrue(replaced.success)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_last_log_term("n2"), 2)

    def test_append_entries_demotes_candidate_on_equal_term(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.partition("n2", "n1")
        self.checked.partition("n2", "n3")
        term = self.checked.start_election("n2")
        self.assertEqual(term, 1)
        self.assertEqual(self.sut.get_role("n2"), NodeRole.CANDIDATE)
        accepted = self.checked.append_entries("n2", 1, "n1", 0, 0, (), 0)
        self.assertTrue(accepted.success)
        self.assertEqual(self.sut.get_role("n2"), NodeRole.FOLLOWER)

    def test_request_vote_rejects_stale_candidate_log(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.replicate_to_quorum("n1")
        rejected = self.checked.handle_request_vote("n2", 2, "n3", 0, 0)
        self.assertFalse(rejected.vote_granted)
        self.assertEqual(rejected.term, 2)
        self.assertEqual(self.sut.get_current_term("n2"), 2)

    def test_request_vote_rejects_conflicting_prior_vote(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        first = self.checked.handle_request_vote("n2", 1, "n1", 0, 0)
        self.assertTrue(first.vote_granted)
        second = self.checked.handle_request_vote("n2", 1, "n3", 0, 0)
        self.assertFalse(second.vote_granted)
        self.assertEqual(second.term, 1)

    def test_replicate_steps_down_on_higher_peer_term(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        promoted = self.checked.handle_request_vote("n2", 5, "n1", 0, 0)
        self.assertTrue(promoted.vote_granted)
        updated = self.checked.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)

    def test_replicate_backtracks_conflicting_follower_suffix(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        stale = LogEntry(term=2, index=1, command="delete")
        self.checked.append_entries("n2", 1, "n1", 0, 0, (stale,), 0)
        updated = self.checked.replicate_to_quorum("n1")
        self.assertEqual(updated, 2)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_last_log_term("n2"), 1)

    def test_replicate_and_advance_commit_on_compacted_leader(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.propose("n1", "delete")
        self.checked.replicate_to_quorum("n1")
        self.checked.compact_log("n1", 1)
        updated = self.checked.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)
        self.checked.compact_log("n1", 2)
        commit = self.checked.advance_commit("n1")
        self.assertEqual(commit, 2)

    def test_replicate_halts_at_snapshot_predecessor_boundary(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.handle_request_vote("n1", 4, "n3", 0, 0)
        self.checked.start_election("n1")
        self.checked.propose("n1", "delete")
        self.checked.partition("n1", "n2")
        self.checked.replicate_to_quorum("n1")
        self.checked.heal("n1", "n2")
        self.checked.compact_log("n1", 1)
        conflict = LogEntry(term=5, index=1, command="delete")
        self.checked.append_entries("n2", 5, "n1", 0, 0, (conflict,), 1)
        self.checked.compact_log("n2", 1)
        updated = self.sut.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_last_log_term("n2"), 5)

    def test_advance_commit_skips_old_term_entry(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        first_term = self.checked.start_election("n1")
        self.assertEqual(first_term, 1)
        entry = self.checked.propose("n1", "set")
        self.assertEqual(entry.term, 1)
        second_term = self.checked.start_election("n1")
        self.assertEqual(second_term, 2)
        commit = self.checked.advance_commit("n1")
        self.assertEqual(commit, 0)

    def test_advance_commit_counts_snapshot_boundary_holder(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.propose("n1", "delete")
        entries = (
            LogEntry(term=1, index=1, command="set"),
            LogEntry(term=1, index=2, command="delete"),
        )
        self.checked.append_entries("n2", 1, "n1", 0, 0, entries, 2)
        self.checked.compact_log("n2", 2)
        commit = self.checked.advance_commit("n1")
        self.assertEqual(commit, 2)

    def test_advance_commit_counts_boundary_beyond_candidate(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        entries = (
            LogEntry(term=1, index=1, command="set"),
            LogEntry(term=1, index=2, command="delete"),
        )
        self.checked.append_entries("n2", 1, "n1", 0, 0, entries, 2)
        self.checked.compact_log("n2", 2)
        commit = self.checked.advance_commit("n1")
        self.assertEqual(commit, 1)

    def test_register_duplicate_raises(self) -> None:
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

    def test_request_vote_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(UnknownClusterNodeError).handle_request_vote(
            "n1", 0, "n2", 0, 0
        )

    def test_propose_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(UnknownClusterNodeError).propose("n4", "set")

    def test_propose_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(NotLeaderError).propose("n2", "set")

    def test_propose_without_quorum_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.partition("n1", "n2")
        self.checked.partition("n1", "n3")
        self.checked.violating(QuorumUnavailableError).propose("n1", "set")

    def test_propose_batch_invalid_commands_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(InvalidProposalError).propose_batch("n1", ())

    def test_propose_batch_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(NotLeaderError).propose_batch("n2", ("set",))

    def test_replicate_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(UnknownClusterNodeError).replicate_to_quorum("n4")

    def test_replicate_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(NotLeaderError).replicate_to_quorum("n2")

    def test_transfer_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(UnknownClusterNodeError).transfer_leadership("n1", "n4")

    def test_transfer_quorum_unavailable_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.partition("n1", "n2")
        self.checked.violating(QuorumUnavailableError).transfer_leadership("n1", "n2")

    def test_append_entries_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.violating(UnknownClusterNodeError).append_entries(
            "n1", 0, "n4", 0, 0, (), 0
        )

    def test_advance_commit_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(UnknownClusterNodeError).advance_commit("n4")

    def test_advance_commit_not_leader_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.violating(NotLeaderError).advance_commit("n2")

    def test_compact_log_unknown_node_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.replicate_to_quorum("n1")
        self.checked.violating(UnknownClusterNodeError).compact_log("n4", 1)

    def test_compact_log_invalid_bounds_raises(self) -> None:
        self.checked.register_node("n1")
        self.checked.register_node("n2")
        self.checked.register_node("n3")
        self.checked.start_election("n1")
        self.checked.propose("n1", "set")
        self.checked.replicate_to_quorum("n1")
        self.checked.violating(InvalidCompactionError).compact_log("n1", 2)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T20:16:41Z
# LAST_CHANGED: 2026-11-18T20:10:04Z
# CHANGES:
# - [2026-11-18T19:27:45Z] [kind:new] [Lines: 1-2, 5-7, 9-286, 457-478, 484-486, 491-509, 514-515, 521-523, 528-530, 535-544, 546, 548-550, 556-558, 563-564, 572-580] [Scope: RaftClusterImplStateMachine,make_sut,RaftClusterImplFuzzTest,TestRaftClusterImplReal] Delta: Add RaftClusterImplStateMachine bindings, make_sut registry wiring, RaftClusterImplFuzzTest, and TestRaftClusterImplReal scenarios plus error guard witnesses | Why: Bind low raft_lite_impl.pyi to the real cluster and cover contract errors and impl-only facets
# - [2026-11-18T19:39:53Z] [kind:fix] [Lines: 479-483, 487-490, 510-513, 516-520, 524-527, 531-534, 545, 547, 551-555, 559-562, 565-571] [Scope: TestRaftClusterImplReal] Delta: Isolate each violating test to a single failing guard: elect a leader and register peers before tripping role/known-node/bounds faults instead of combining faults | Why: Resolves spec-qa transfer known-node fault-isolation feedback without multi-guard expectation ambiguity
# - [2026-11-18T19:46:34Z] [kind:fix] [Lines: 287-391, 413-425] [Scope: TestRaftClusterImplReal] Delta: Add real-SUT scenarios for snapshot-boundary predecessor term, below-snapshot rejection, conflicting suffix truncation, stale/conflicting votes, higher-term step-down, replicate backtracking, candidate demotion, old-term commit skip | Why: Covers pretense_coverage unexercised postconditions and transition-starvation facets
# - [2026-11-18T19:55:43Z] [kind:fix] [Lines: 392-412] [Scope: TestRaftClusterImplReal] Delta: Add snapshot-predecessor boundary scenario: compacted leader (idx1 term1) vs compacted follower (idx1 term5), direct replicate witnesses next_index clamp at minimum and halted backtracking | Why: Covers pretense_coverage snapshot-boundary predecessor term resolution and backtrack lower-bound termination
# - [2026-11-18T20:10:04Z] [kind:fix] [Lines: 426-456] [Scope: TestRaftClusterImplReal] Delta: Add advance_commit scenarios with a follower snapshot boundary equal to and beyond the candidate index, exercising Figure-8 boundary holder tallying for compacted followers | Why: Covers pretense_coverage snapshot-boundary holder and beyond-candidate holder facets
# PRETENSE_COVERAGE_AUDIT: 2026-11-18T20:16:41Z
# PRETENSE_QA_AUDIT: 2026-11-18T20:16:19Z
# PRE_REQ_AUDIT: 2026-11-18T20:10:16Z
# --- END AUTOFAB METADATA ---


# === File: raft_lite_pretense.py ===
"""Pretense interface contract and deterministic in-memory fake for Raft-Lite."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Sequence
import unittest

from pretense import (
    StateMachine,
    invalid,
    require,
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
# PART A: INTERFACE CONTRACT AND IN-MEMORY FAKE
# ==============================================================================

# ------------------------------------------------------------------------------
# 1. Stateless interface state machine
# ------------------------------------------------------------------------------


class RaftClusterStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for RaftCluster."""

    @transition(RaftCluster.register_node)
    def register_node(self, node_id: str) -> None:
        invalid(node_id, lambda: tuple(self.inner_node_ids()))
        require_arg(node_id not in self.inner_node_ids(), error=DuplicateClusterNodeError)  # [slug:raft_lite.register.unique]
        self.inner_register_node(node_id)
        node_ids = self.inner_node_ids()
        role = self.inner_get_role(node_id)
        term = self.inner_get_current_term(node_id)
        commit = self.inner_get_commit_index(node_id)
        included = self.inner_get_last_included_index(node_id)
        last_index = self.inner_get_last_log_index(node_id)
        last_term = self.inner_get_last_log_term(node_id)
        assert node_id in node_ids  # [slug:raft_lite.register.initial_follower]
        assert role == NodeRole.FOLLOWER
        assert term == 0
        assert commit == 0
        assert included == 0
        assert last_index == 0
        assert last_term == 0

    @transition(RaftCluster.partition)
    def partition(self, node_a: str, node_b: str) -> None:
        valid(node_a, lambda: tuple(self.inner_node_ids()))
        valid(node_b, lambda: tuple(self.inner_node_ids()))
        require_arg(node_a in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.partition.known_nodes]
        require_arg(node_b in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.partition.known_nodes]
        self.inner_partition(node_a, node_b)
        forward = self.inner_is_partitioned(node_a, node_b)
        reverse = self.inner_is_partitioned(node_b, node_a)
        assert forward  # [slug:raft_lite.partition.symmetric_block]
        assert reverse  # [slug:raft_lite.partition.symmetric_block]

    @transition(RaftCluster.heal)
    def heal(self, node_a: str, node_b: str) -> None:
        valid(node_a, lambda: tuple(self.inner_node_ids()))
        valid(node_b, lambda: tuple(self.inner_node_ids()))
        require_arg(node_a in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.heal.known_nodes]
        require_arg(node_b in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.heal.known_nodes]
        self.inner_heal(node_a, node_b)
        forward = self.inner_is_partitioned(node_a, node_b)
        reverse = self.inner_is_partitioned(node_b, node_a)
        assert not forward  # [slug:raft_lite.heal.symmetric_clear]
        assert not reverse  # [slug:raft_lite.heal.symmetric_clear]

    @transition(RaftCluster.start_election)
    def start_election(self, node_id: str) -> int:
        valid(node_id, lambda: tuple(self.inner_node_ids()))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.election.known_node]
        old_term = self.inner_get_current_term(node_id)
        candidate_last_index = self.inner_get_last_log_index(node_id)
        candidate_last_term = self.inner_get_last_log_term(node_id)
        node_ids = self.inner_node_ids()
        peer_ids = [peer for peer in node_ids if peer != node_id]
        reachable = [peer for peer in peer_ids if not self.inner_is_partitioned(node_id, peer)]
        peer_terms = [self.inner_get_current_term(peer) for peer in reachable]
        peer_last_indices = [self.inner_get_last_log_index(peer) for peer in reachable]
        peer_last_terms = [self.inner_get_last_log_term(peer) for peer in reachable]
        granting_votes = 1
        for position in range(len(reachable)):
            peer_term = peer_terms[position]
            peer_last_index = peer_last_indices[position]
            peer_last_term = peer_last_terms[position]
            up_to_date = candidate_last_term > peer_last_term or (
                candidate_last_term == peer_last_term
                and candidate_last_index >= peer_last_index
            )
            if up_to_date and peer_term <= old_term + 1:
                granting_votes = granting_votes + 1
        majority = len(node_ids) // 2 + 1
        expected_role = (
            NodeRole.LEADER if granting_votes >= majority else NodeRole.CANDIDATE
        )
        ret = self.inner_start_election(node_id)
        term_after = self.inner_get_current_term(node_id)
        role_after = self.inner_get_role(node_id)
        assert ret == old_term + 1  # [slug:raft_lite.election.increment_and_self_vote]
        assert term_after == old_term + 1
        assert role_after == expected_role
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
        valid(term, lambda: (0, 1, 2, 3, 4))
        valid(last_log_index, lambda: (0, 1, 2, 3))
        valid(last_log_term, lambda: (0, 1, 2, 3))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.vote.known_nodes]
        require_arg(candidate_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.vote.known_nodes]
        old_term = self.inner_get_current_term(node_id)
        old_role = self.inner_get_role(node_id)
        own_last_index = self.inner_get_last_log_index(node_id)
        own_last_term = self.inner_get_last_log_term(node_id)
        ret = self.inner_handle_request_vote(
            node_id,
            term,
            candidate_id,
            last_log_index,
            last_log_term,
        )
        term_after = self.inner_get_current_term(node_id)
        role_after = self.inner_get_role(node_id)
        last_index_after = self.inner_get_last_log_index(node_id)
        own_up_to_date = last_log_term > own_last_term or (
            last_log_term == own_last_term and last_log_index >= own_last_index
        )
        if term < old_term:
            assert not ret.vote_granted  # [slug:raft_lite.vote.stale_term]
            assert ret.term == old_term
            assert term_after == old_term
            assert role_after == old_role
            assert last_index_after == own_last_index
            return ret
        assert ret.term == term_after
        if term > old_term:
            assert term_after == term  # [slug:raft_lite.vote.higher_term_step_down]
            assert role_after == NodeRole.FOLLOWER  # [slug:raft_lite.vote.higher_term_step_down]
            assert ret.vote_granted == own_up_to_date  # [slug:raft_lite.vote.up_to_date_grant]
        else:
            assert role_after == old_role
            assert (not ret.vote_granted) or own_up_to_date  # [slug:raft_lite.vote.up_to_date_grant]
        return ret

    @transition(RaftCluster.propose)
    def propose(self, node_id: str, command: str) -> LogEntry:
        valid(node_id, lambda: tuple(self.inner_node_ids()))
        valid(command, lambda: ("set", "delete", "noop"))
        require(
            any(
                self.inner_get_role(node) == NodeRole.LEADER
                and self.inner_has_quorum(node)
                for node in self.inner_node_ids()
            )
        )
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.propose.known_node]
        require_arg(self.inner_get_role(node_id) == NodeRole.LEADER, error=NotLeaderError)  # [slug:raft_lite.propose.leader_only]
        require_arg(self.inner_has_quorum(node_id), error=QuorumUnavailableError)  # [slug:raft_lite.propose.quorum_required]
        old_term = self.inner_get_current_term(node_id)
        old_last_index = self.inner_get_last_log_index(node_id)
        ret = self.inner_propose(node_id, command)
        last_index_after = self.inner_get_last_log_index(node_id)
        last_term_after = self.inner_get_last_log_term(node_id)
        assert ret.term == old_term  # [slug:raft_lite.propose.append_entry]
        assert ret.index == old_last_index + 1
        assert ret.command == command
        assert last_index_after == old_last_index + 1
        assert last_term_after == old_term
        return ret

    @transition(RaftCluster.propose_batch)
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]:
        valid(node_id, lambda: tuple(self.inner_node_ids()))
        valid(commands, lambda: (("set",), ("set", "delete"), ("noop", "set", "delete")))
        invalid(commands, lambda: ((), ("",), ("set", "")))
        require(
            any(
                self.inner_get_role(node) == NodeRole.LEADER
                and self.inner_has_quorum(node)
                for node in self.inner_node_ids()
            )
        )
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.propose_batch.known_node]
        require_arg(self.inner_get_role(node_id) == NodeRole.LEADER, error=NotLeaderError)  # [slug:raft_lite.propose_batch.leader_only]
        require_arg(self.inner_has_quorum(node_id), error=QuorumUnavailableError)  # [slug:raft_lite.propose_batch.quorum_required]
        require_arg(
            len(commands) > 0 and all(len(command) > 0 for command in commands),
            error=InvalidProposalError,
        )  # [slug:raft_lite.propose_batch.valid_commands]
        old_term = self.inner_get_current_term(node_id)
        old_last_index = self.inner_get_last_log_index(node_id)
        ret = self.inner_propose_batch(node_id, commands)
        last_index_after = self.inner_get_last_log_index(node_id)
        assert len(ret) == len(commands)  # [slug:raft_lite.propose_batch.atomic_append]
        assert [entry.index for entry in ret] == list(
            range(old_last_index + 1, old_last_index + 1 + len(commands))
        )
        assert [entry.term for entry in ret] == [old_term] * len(commands)
        assert [entry.command for entry in ret] == list(commands)
        assert last_index_after == old_last_index + len(commands)
        return ret

    @transition(RaftCluster.replicate_to_quorum)
    def replicate_to_quorum(self, leader_id: str) -> int:
        valid(leader_id, lambda: tuple(self.inner_node_ids()))
        require(
            any(
                self.inner_get_role(node) == NodeRole.LEADER
                for node in self.inner_node_ids()
            )
        )
        require_arg(leader_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.replicate.known_node]
        require_arg(self.inner_get_role(leader_id) == NodeRole.LEADER, error=NotLeaderError)  # [slug:raft_lite.replicate.leader_only]
        leader_term = self.inner_get_current_term(leader_id)
        leader_included = self.inner_get_last_included_index(leader_id)
        leader_last_index = self.inner_get_last_log_index(leader_id)
        leader_last_term = self.inner_get_last_log_term(leader_id)
        old_commit = self.inner_get_commit_index(leader_id)
        node_ids = self.inner_node_ids()
        peers = [peer for peer in node_ids if peer != leader_id]
        reachable = [peer for peer in peers if not self.inner_is_partitioned(leader_id, peer)]
        peer_terms = [self.inner_get_current_term(peer) for peer in reachable]
        highest_peer_term = max(peer_terms) if peer_terms else leader_term
        before = [
            (
                peer,
                self.inner_get_last_log_index(peer),
                self.inner_get_last_log_term(peer),
                self.inner_get_last_included_index(peer),
            )
            for peer in reachable
        ]
        ret = self.inner_replicate_to_quorum(leader_id)
        role_after = self.inner_get_role(leader_id)
        commit_after = self.inner_get_commit_index(leader_id)
        majority = len(node_ids) // 2 + 1
        can_sync = leader_last_index > leader_included
        synced = [
            entry for entry in before if can_sync and entry[3] <= leader_last_index
        ]
        if highest_peer_term > leader_term:
            assert role_after == NodeRole.FOLLOWER  # [slug:raft_lite.replicate.sync_and_commit]
        else:
            assert role_after == NodeRole.LEADER  # [slug:raft_lite.replicate.sync_and_commit]
            if leader_last_term == leader_term and len(reachable) + 1 >= majority:
                expected_commit = leader_last_index
            else:
                expected_commit = old_commit
            assert commit_after == expected_commit  # [slug:raft_lite.replicate.sync_and_commit]
        if can_sync:
            free = [entry for entry in synced if entry[3] == 0]
            compacted = [entry for entry in synced if entry[3] > 0]
            free_changed = [
                entry
                for entry in free
                if (entry[1], entry[2]) != (leader_last_index, leader_last_term)
            ]
            assert ret >= len(free_changed)  # [slug:raft_lite.replicate.sync_and_commit]
            if compacted:
                assert ret <= len(synced)  # [slug:raft_lite.replicate.sync_and_commit]
            else:
                assert ret == len(free_changed)  # [slug:raft_lite.replicate.sync_and_commit]
            for entry in free:
                peer_last_index = self.inner_get_last_log_index(entry[0])
                peer_last_term = self.inner_get_last_log_term(entry[0])
                assert peer_last_index == leader_last_index  # [slug:raft_lite.replicate.sync_and_commit]
                assert peer_last_term == leader_last_term  # [slug:raft_lite.replicate.sync_and_commit]
        else:
            assert ret == 0  # [slug:raft_lite.replicate.sync_and_commit]
        return ret

    @transition(RaftCluster.transfer_leadership)
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        valid(from_leader_id, lambda: tuple(self.inner_node_ids()))
        valid(target_node_id, lambda: tuple(self.inner_node_ids()))
        require(
            any(
                self.inner_get_role(node) == NodeRole.LEADER
                and any(
                    not self.inner_is_partitioned(node, target)
                    and self.inner_has_quorum(target)
                    for target in self.inner_node_ids()
                )
                for node in self.inner_node_ids()
            )
        )
        require_arg(
            from_leader_id in self.inner_node_ids(), error=UnknownClusterNodeError
        )  # [slug:raft_lite.transfer.known_nodes]
        require_arg(
            self.inner_get_role(from_leader_id) == NodeRole.LEADER,
            error=NotLeaderError,
        )  # [slug:raft_lite.transfer.leader_only]
        require_arg(
            target_node_id in self.inner_node_ids(), error=UnknownClusterNodeError
        )  # [slug:raft_lite.transfer.known_nodes]
        require_arg(
            not self.inner_is_partitioned(from_leader_id, target_node_id)
            and self.inner_has_quorum(target_node_id),
            error=QuorumUnavailableError,
        )  # [slug:raft_lite.transfer.quorum_and_reachable]
        old_term = self.inner_get_current_term(from_leader_id)
        source_included = self.inner_get_last_included_index(from_leader_id)
        source_last_index = self.inner_get_last_log_index(from_leader_id)
        source_last_term = self.inner_get_last_log_term(from_leader_id)
        target_included = self.inner_get_last_included_index(target_node_id)
        ret = self.inner_transfer_leadership(from_leader_id, target_node_id)
        source_term_after = self.inner_get_current_term(from_leader_id)
        target_term_after = self.inner_get_current_term(target_node_id)
        source_role_after = self.inner_get_role(from_leader_id)
        target_role_after = self.inner_get_role(target_node_id)
        if from_leader_id == target_node_id:
            assert ret == old_term  # [slug:raft_lite.transfer.atomic_handoff]
            assert source_role_after == NodeRole.LEADER
            assert source_term_after == old_term
        else:
            assert ret == old_term + 1  # [slug:raft_lite.transfer.atomic_handoff]
            assert source_term_after == old_term + 1
            assert target_term_after == old_term + 1
            assert source_role_after == NodeRole.FOLLOWER
            assert target_role_after == NodeRole.LEADER
            if source_last_index > source_included and target_included <= source_last_index:
                target_last_index = self.inner_get_last_log_index(target_node_id)
                target_last_term = self.inner_get_last_log_term(target_node_id)
                assert target_last_index == source_last_index
                assert target_last_term == source_last_term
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
        valid(term, lambda: (0, 1, 2, 3, 4))
        valid(prev_log_index, lambda: (0, 1, 2, 3))
        valid(prev_log_term, lambda: (0, 1, 2, 3))
        valid(
            entries,
            lambda: (
                (),
                (LogEntry(term=1, index=1, command="set"),),
                (LogEntry(term=2, index=2, command="delete"),),
            ),
        )
        valid(leader_commit, lambda: (0, 1, 2, 3))
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.append.known_nodes]
        require_arg(leader_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.append.known_nodes]
        old_term = self.inner_get_current_term(node_id)
        old_role = self.inner_get_role(node_id)
        old_commit = self.inner_get_commit_index(node_id)
        old_last_index = self.inner_get_last_log_index(node_id)
        old_last_term = self.inner_get_last_log_term(node_id)
        old_included = self.inner_get_last_included_index(node_id)
        ret = self.inner_append_entries(
            node_id,
            term,
            leader_id,
            prev_log_index,
            prev_log_term,
            entries,
            leader_commit,
        )
        term_after = self.inner_get_current_term(node_id)
        role_after = self.inner_get_role(node_id)
        commit_after = self.inner_get_commit_index(node_id)
        last_index_after = self.inner_get_last_log_index(node_id)
        last_term_after = self.inner_get_last_log_term(node_id)
        if term < old_term:
            assert ret.term == old_term  # [slug:raft_lite.append.stale_term]
            assert not ret.success
            assert ret.match_index == 0
            assert term_after == old_term
            assert role_after == old_role
            assert commit_after == old_commit
            assert last_index_after == old_last_index
            assert last_term_after == old_last_term
            return ret
        assert ret.term == max(old_term, term)  # [slug:raft_lite.append.step_down]
        if term > old_term:
            assert term_after == term  # [slug:raft_lite.append.step_down]
            assert role_after == NodeRole.FOLLOWER  # [slug:raft_lite.append.step_down]
        elif old_role == NodeRole.CANDIDATE:
            assert role_after == NodeRole.FOLLOWER  # [slug:raft_lite.append.step_down]
        if prev_log_index > old_last_index:
            assert not ret.success  # [slug:raft_lite.append.log_matching]
        if prev_log_index > 0 and prev_log_index < old_included:
            assert not ret.success  # [slug:raft_lite.append.log_matching]
        if prev_log_index == 0:
            assert ret.success  # [slug:raft_lite.append.log_matching]
        if (
            prev_log_index > 0
            and prev_log_index == old_last_index
            and prev_log_term == old_last_term
        ):
            assert ret.success  # [slug:raft_lite.append.log_matching]
        if not ret.success:
            assert ret.match_index == 0  # [slug:raft_lite.append.log_matching]
            assert last_index_after == old_last_index  # [slug:raft_lite.append.log_matching]
            assert last_term_after == old_last_term
            return ret
        assert ret.match_index == last_index_after  # [slug:raft_lite.append.truncate_and_append]
        if entries:
            max_entry_index = max(entry.index for entry in entries)
            tail_entries = [entry for entry in entries if entry.index == max_entry_index]
            assert last_index_after >= max_entry_index  # [slug:raft_lite.append.truncate_and_append]
            if max_entry_index >= old_last_index:
                assert last_index_after == max_entry_index  # [slug:raft_lite.append.truncate_and_append]
                if max_entry_index > old_last_index or old_last_index > old_included:
                    assert last_term_after == tail_entries[0].term  # [slug:raft_lite.append.truncate_and_append]
                else:
                    assert last_term_after == old_last_term  # [slug:raft_lite.append.truncate_and_append]
        else:
            assert last_index_after == old_last_index  # [slug:raft_lite.append.truncate_and_append]
        if leader_commit > old_commit:
            assert commit_after == min(leader_commit, last_index_after)  # [slug:raft_lite.append.truncate_and_append]
        else:
            assert commit_after == old_commit  # [slug:raft_lite.append.truncate_and_append]
        return ret

    @transition(RaftCluster.advance_commit)
    def advance_commit(self, node_id: str) -> int:
        valid(node_id, lambda: tuple(self.inner_node_ids()))
        require(
            any(
                self.inner_get_role(node) == NodeRole.LEADER
                for node in self.inner_node_ids()
            )
        )
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.commit.known_node]
        require_arg(self.inner_get_role(node_id) == NodeRole.LEADER, error=NotLeaderError)  # [slug:raft_lite.commit.leader_only]
        old_commit = self.inner_get_commit_index(node_id)
        current_term = self.inner_get_current_term(node_id)
        last_index = self.inner_get_last_log_index(node_id)
        last_term = self.inner_get_last_log_term(node_id)
        ret = self.inner_advance_commit(node_id)
        commit_after = self.inner_get_commit_index(node_id)
        assert ret == commit_after  # [slug:raft_lite.commit.figure8_majority]
        assert ret >= old_commit
        assert ret <= last_index
        if ret > old_commit:
            assert last_term == current_term
        return ret

    @transition(RaftCluster.compact_log)
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        valid(
            node_id,
            lambda: tuple(
                node
                for node in self.inner_node_ids()
                if self.inner_get_commit_index(node)
                > self.inner_get_last_included_index(node)
            ),
        )
        valid(
            up_to_index,
            lambda: tuple(
                range(
                    self.inner_get_last_included_index(node_id) + 1,
                    self.inner_get_commit_index(node_id) + 1,
                )
            ),
        )
        require(
            any(
                self.inner_get_commit_index(node)
                > self.inner_get_last_included_index(node)
                for node in self.inner_node_ids()
            )
        )
        require_arg(node_id in self.inner_node_ids(), error=UnknownClusterNodeError)  # [slug:raft_lite.compact.known_node]
        require_arg(
            up_to_index > self.inner_get_last_included_index(node_id)
            and up_to_index <= self.inner_get_commit_index(node_id),
            error=InvalidCompactionError,
        )  # [slug:raft_lite.compact.valid_bounds]
        old_role = self.inner_get_role(node_id)
        old_term = self.inner_get_current_term(node_id)
        old_commit = self.inner_get_commit_index(node_id)
        old_last_index = self.inner_get_last_log_index(node_id)
        self.inner_compact_log(node_id, up_to_index)
        included_after = self.inner_get_last_included_index(node_id)
        commit_after = self.inner_get_commit_index(node_id)
        term_after = self.inner_get_current_term(node_id)
        role_after = self.inner_get_role(node_id)
        last_index_after = self.inner_get_last_log_index(node_id)
        assert included_after == up_to_index  # [slug:raft_lite.compact.trim_prefix]
        assert commit_after == old_commit
        assert term_after == old_term
        assert role_after == old_role
        assert last_index_after == max(old_last_index, up_to_index)

    # Test-only observability queries used by transitions.

    def inner_node_ids(self) -> Sequence[str]: ...

    def inner_is_partitioned(self, node_a: str, node_b: str) -> bool: ...

    def inner_get_role(self, node_id: str) -> NodeRole: ...

    def inner_get_current_term(self, node_id: str) -> int: ...

    def inner_get_commit_index(self, node_id: str) -> int: ...

    def inner_get_last_included_index(self, node_id: str) -> int: ...

    def inner_get_last_log_index(self, node_id: str) -> int: ...

    def inner_get_last_log_term(self, node_id: str) -> int: ...

    def inner_has_quorum(self, node_id: str) -> bool: ...

    # Contracted mutating operations.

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

    def inner_transfer_leadership(
        self, from_leader_id: str, target_node_id: str
    ) -> int: ...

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


# ------------------------------------------------------------------------------
# 2. Stateful fake state machine and fuzzing
# ------------------------------------------------------------------------------


@dataclass
class RaftNodeState:
    """Per-node consensus state owned by the fake cluster."""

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
        state = RaftClusterState()
        for node_id in ("n1", "n2", "n3"):
            state.nodes[node_id] = RaftNodeState()
        return state

    @transition.initial_seeding()
    def seed_initial_cluster(self) -> None:
        self.state.nodes = {}
        self.state.partitions = set()
        for node_id in ("n1", "n2", "n3"):
            self.state.nodes[node_id] = RaftNodeState()
        leader = self.state.nodes["n1"]
        leader.role = NodeRole.LEADER
        leader.current_term = 2
        leader.voted_for = "n1"
        leader.log = [
            LogEntry(term=2, index=1, command="set"),
            LogEntry(term=2, index=2, command="delete"),
            LogEntry(term=2, index=3, command="noop"),
        ]
        leader.commit_index = 2
        for follower_id in ("n2", "n3"):
            follower = self.state.nodes[follower_id]
            follower.role = NodeRole.FOLLOWER
            follower.current_term = 2
            follower.log = [
                LogEntry(term=2, index=1, command="set"),
                LogEntry(term=2, index=2, command="delete"),
            ]
            follower.commit_index = 2

    # Internal helpers used by the fake implementation.

    def _pair(self, node_a: str, node_b: str) -> tuple[str, str]:
        if node_a <= node_b:
            return (node_a, node_b)
        return (node_b, node_a)

    def _partitioned(self, node_a: str, node_b: str) -> bool:
        return self._pair(node_a, node_b) in self.state.partitions

    def _last_index(self, node: Any) -> int:
        if node.log:
            return node.log[-1].index
        return node.last_included_index

    def _last_term(self, node: Any) -> int:
        if node.log:
            return node.log[-1].term
        return node.last_included_term

    def _predecessor_matches(self, leader: Any, follower: Any) -> bool:
        boundary = follower.last_included_index
        if boundary == 0:
            return True
        leader_last_index = self._last_index(leader)
        if boundary > leader_last_index:
            return False
        if boundary == leader.last_included_index:
            return follower.last_included_term == leader.last_included_term
        if boundary < leader.last_included_index:
            return False
        position = boundary - leader.last_included_index - 1
        if position < 0 or position >= len(leader.log):
            return False
        return leader.log[position].term == follower.last_included_term

    def _sync_follower(self, leader: Any, follower: Any) -> None:
        leader_last_index = self._last_index(leader)
        if leader_last_index <= leader.last_included_index:
            return
        if not self._predecessor_matches(leader, follower):
            return
        prefix = [
            entry for entry in follower.log if entry.index <= follower.last_included_index
        ]
        suffix = [
            entry for entry in leader.log if entry.index > follower.last_included_index
        ]
        follower.log = prefix + suffix

    # Test-only observability queries.

    def inner_node_ids(self) -> Sequence[str]:
        return sorted(self.state.nodes.keys())

    def inner_is_partitioned(self, node_a: str, node_b: str) -> bool:
        return self._partitioned(node_a, node_b)

    def inner_get_role(self, node_id: str) -> NodeRole:
        return self.state.nodes[node_id].role

    def inner_get_current_term(self, node_id: str) -> int:
        return self.state.nodes[node_id].current_term

    def inner_get_commit_index(self, node_id: str) -> int:
        return self.state.nodes[node_id].commit_index

    def inner_get_last_included_index(self, node_id: str) -> int:
        return self.state.nodes[node_id].last_included_index

    def inner_get_last_log_index(self, node_id: str) -> int:
        return self._last_index(self.state.nodes[node_id])

    def inner_get_last_log_term(self, node_id: str) -> int:
        return self._last_term(self.state.nodes[node_id])

    def inner_has_quorum(self, node_id: str) -> bool:
        node_ids = sorted(self.state.nodes.keys())
        if node_id not in node_ids:
            return False
        reachable = [
            node
            for node in node_ids
            if node == node_id or not self._partitioned(node_id, node)
        ]
        return len(reachable) >= len(node_ids) // 2 + 1

    # Contracted mutating operations.

    def inner_register_node(self, node_id: str) -> None:
        self.state.nodes[node_id] = RaftNodeState()

    def inner_partition(self, node_a: str, node_b: str) -> None:
        self.state.partitions.add(self._pair(node_a, node_b))

    def inner_heal(self, node_a: str, node_b: str) -> None:
        self.state.partitions.discard(self._pair(node_a, node_b))

    def inner_start_election(self, node_id: str) -> int:
        node = self.state.nodes[node_id]
        node.current_term = node.current_term + 1
        node.role = NodeRole.CANDIDATE
        node.voted_for = node_id
        node_ids = sorted(self.state.nodes.keys())
        candidate_last_index = self._last_index(node)
        candidate_last_term = self._last_term(node)
        granting_votes = 1
        for peer_id in node_ids:
            if peer_id == node_id:
                continue
            if self._partitioned(node_id, peer_id):
                continue
            peer = self.state.nodes[peer_id]
            peer_last_index = self._last_index(peer)
            peer_last_term = self._last_term(peer)
            up_to_date = candidate_last_term > peer_last_term or (
                candidate_last_term == peer_last_term
                and candidate_last_index >= peer_last_index
            )
            if up_to_date and peer.current_term <= node.current_term:
                granting_votes = granting_votes + 1
        if granting_votes >= len(node_ids) // 2 + 1:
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
        node = self.state.nodes[node_id]
        if term < node.current_term:
            return VoteResult(term=node.current_term, vote_granted=False)
        if term > node.current_term:
            node.current_term = term
            node.role = NodeRole.FOLLOWER
            node.voted_for = None
        own_last_index = self._last_index(node)
        own_last_term = self._last_term(node)
        up_to_date = last_log_term > own_last_term or (
            last_log_term == own_last_term and last_log_index >= own_last_index
        )
        can_vote = node.voted_for is None or node.voted_for == candidate_id
        if up_to_date and can_vote:
            node.voted_for = candidate_id
            return VoteResult(term=node.current_term, vote_granted=True)
        return VoteResult(term=node.current_term, vote_granted=False)

    def inner_propose(self, node_id: str, command: str) -> LogEntry:
        node = self.state.nodes[node_id]
        entry = LogEntry(
            term=node.current_term,
            index=self._last_index(node) + 1,
            command=command,
        )
        node.log = node.log + [entry]
        return entry

    def inner_propose_batch(
        self, node_id: str, commands: Sequence[str]
    ) -> Sequence[LogEntry]:
        node = self.state.nodes[node_id]
        entries: list[LogEntry] = []
        next_index = self._last_index(node) + 1
        for command in commands:
            entries.append(
                LogEntry(term=node.current_term, index=next_index, command=command)
            )
            next_index = next_index + 1
        node.log = node.log + entries
        return entries

    def inner_replicate_to_quorum(self, leader_id: str) -> int:
        leader = self.state.nodes[leader_id]
        node_ids = sorted(self.state.nodes.keys())
        peers = [peer for peer in node_ids if peer != leader_id]
        reachable = [peer for peer in peers if not self._partitioned(leader_id, peer)]
        leader_last_index = self._last_index(leader)
        highest_peer_term = leader.current_term
        for peer_id in reachable:
            peer = self.state.nodes[peer_id]
            if peer.current_term > highest_peer_term:
                highest_peer_term = peer.current_term
        updated = 0
        for peer_id in reachable:
            follower = self.state.nodes[peer_id]
            if follower.last_included_index > leader_last_index:
                continue
            before = (self._last_index(follower), self._last_term(follower))
            self._sync_follower(leader, follower)
            after = (self._last_index(follower), self._last_term(follower))
            if after != before:
                updated = updated + 1
        if highest_peer_term > leader.current_term:
            leader.current_term = highest_peer_term
            leader.role = NodeRole.FOLLOWER
            leader.voted_for = None
            return updated
        majority = len(node_ids) // 2 + 1
        if self._last_term(leader) == leader.current_term and len(reachable) + 1 >= majority:
            leader.commit_index = leader_last_index
        return updated

    def inner_transfer_leadership(
        self, from_leader_id: str, target_node_id: str
    ) -> int:
        source = self.state.nodes[from_leader_id]
        target = self.state.nodes[target_node_id]
        if from_leader_id == target_node_id:
            return source.current_term
        new_term = source.current_term + 1
        source_last_index = self._last_index(source)
        source_last_term = self._last_term(source)
        if (
            source_last_index > source.last_included_index
            and target.last_included_index <= source_last_index
        ):
            prefix = [
                entry
                for entry in target.log
                if entry.index <= target.last_included_index
            ]
            suffix = [
                entry
                for entry in source.log
                if entry.index > target.last_included_index
            ]
            target.log = prefix + suffix
            if target.last_included_index == source_last_index:
                target.last_included_term = source_last_term
        target.current_term = new_term
        target.role = NodeRole.LEADER
        target.voted_for = target_node_id
        source.current_term = new_term
        source.role = NodeRole.FOLLOWER
        source.voted_for = None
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
            if prev_log_index <= node.last_included_index:
                if not (
                    prev_log_index == node.last_included_index
                    and prev_log_term == node.last_included_term
                ):
                    return AppendResult(
                        term=node.current_term, success=False, match_index=0
                    )
            else:
                position = prev_log_index - node.last_included_index - 1
                if position >= len(node.log) or node.log[position].term != prev_log_term:
                    return AppendResult(
                        term=node.current_term, success=False, match_index=0
                    )
        truncated = False
        for entry in entries:
            if truncated:
                break
            position = entry.index - node.last_included_index - 1
            if 0 <= position < len(node.log) and node.log[position].term != entry.term:
                node.log = node.log[:position]
                truncated = True
        for entry in entries:
            if entry.index > self._last_index(node):
                node.log = node.log + [entry]
        last_new_index = self._last_index(node)
        if leader_commit > node.commit_index:
            node.commit_index = min(leader_commit, last_new_index)
        return AppendResult(
            term=node.current_term, success=True, match_index=last_new_index
        )

    def inner_advance_commit(self, node_id: str) -> int:
        node = self.state.nodes[node_id]
        node_ids = sorted(self.state.nodes.keys())
        majority = len(node_ids) // 2 + 1
        candidate_indices = sorted(
            {
                entry.index
                for entry in node.log
                if entry.term == node.current_term
                and entry.index > node.commit_index
            },
            reverse=True,
        )
        for candidate_index in candidate_indices:
            holders = 0
            for peer_id in node_ids:
                peer = self.state.nodes[peer_id]
                if peer.last_included_index >= candidate_index:
                    holders = holders + 1
                else:
                    position = candidate_index - peer.last_included_index - 1
                    if (
                        0 <= position < len(peer.log)
                        and peer.log[position].term == node.current_term
                    ):
                        holders = holders + 1
            if holders >= majority:
                node.commit_index = candidate_index
                break
        return node.commit_index

    def inner_compact_log(self, node_id: str, up_to_index: int) -> None:
        node = self.state.nodes[node_id]
        compacted_term = None
        for entry in node.log:
            if entry.index == up_to_index:
                compacted_term = entry.term
                break
        if compacted_term is not None:
            node.last_included_term = compacted_term
        node.last_included_index = up_to_index
        node.log = [entry for entry in node.log if entry.index > up_to_index]


FakeRaftCluster = synthesize_fake(RaftClusterFakeStateMachine)


def make_raft_cluster_fake(state: Optional[RaftClusterState] = None) -> Any:
    return FakeRaftCluster(state=state)


FakeRaftClusterFuzzTest = compile_hypothesis_test_case(
    RaftClusterFakeStateMachine,
    name="FakeRaftClusterFuzzTest",
)


class TestRaftClusterFake(unittest.TestCase):
    """Fixed fake tests for valid-transition branches missed by fuzzing."""

    def setUp(self) -> None:
        self.fake: Any = make_raft_cluster_fake()

    def test_register_partition_heal_and_election(self) -> None:
        self.fake.register_node("n4")
        self.fake.partition("n1", "n4")
        self.fake.heal("n1", "n4")
        term = self.fake.start_election("n1")
        self.assertEqual(term, 1)

    def test_propose_batch_replicate_advance_and_compact(self) -> None:
        self.fake.start_election("n1")
        entry = self.fake.propose("n1", "alpha")
        self.assertEqual(entry.index, 1)
        self.assertEqual(entry.term, 1)
        batch = self.fake.propose_batch("n1", ["beta", "gamma"])
        self.assertEqual([item.index for item in batch], [2, 3])
        updated = self.fake.replicate_to_quorum("n1")
        self.assertEqual(updated, 2)
        commit = self.fake.advance_commit("n1")
        self.assertEqual(commit, 3)
        self.fake.compact_log("n1", 2)
        self.fake.compact_log("n1", 3)

    def test_append_entries_success_and_stale_term(self) -> None:
        accepted = self.fake.append_entries("n2", 1, "n1", 0, 0, (), 0)
        self.assertTrue(accepted.success)
        entry = LogEntry(term=1, index=1, command="set")
        committed = self.fake.append_entries("n2", 1, "n1", 0, 0, (entry,), 1)
        self.assertTrue(committed.success)
        stale = self.fake.append_entries("n2", 0, "n1", 0, 0, (), 0)
        self.assertFalse(stale.success)
        self.assertEqual(stale.match_index, 0)

    def test_request_vote_grants_and_steps_down(self) -> None:
        granted = self.fake.handle_request_vote("n2", 2, "n1", 0, 0)
        self.assertTrue(granted.vote_granted)
        self.assertEqual(granted.term, 2)
        stale = self.fake.handle_request_vote("n2", 1, "n1", 0, 0)
        self.assertFalse(stale.vote_granted)
        higher = self.fake.handle_request_vote("n3", 3, "n2", 0, 0)
        self.assertTrue(higher.vote_granted)

    def test_transfer_leadership(self) -> None:
        self.fake.start_election("n1")
        self.fake.propose("n1", "alpha")
        term = self.fake.transfer_leadership("n1", "n2")
        self.assertEqual(term, 2)
        same_term = self.fake.transfer_leadership("n2", "n2")
        self.assertEqual(same_term, 2)

    def test_replication_without_current_term_entry(self) -> None:
        self.fake.start_election("n1")
        self.fake.replicate_to_quorum("n1")
        self.fake.advance_commit("n1")

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T20:04:47Z
# LAST_CHANGED: 2026-11-18T20:04:39Z
# CHANGES:
# - [2026-11-18T19:25:00Z] [kind:new] [Lines: 1-2, 19-32, 35, 38-94, 118-122, 124-281, 299-335, 337-352, 354, 356, 358-391, 393-422, 435-439, 441, 453-687, 704-707, 709-770, 790-882, 884-887, 901-1075, del@121, del@14, del@15, del@17] [Scope: RaftClusterStateMachine,RaftClusterFakeStateMachine,RaftClusterState,make_raft_cluster_fake] Delta: Author RaftCluster stateless contract transitions, deterministic fake cluster state with seeding, dynamic fuzz pools, and fixed fake branch tests | Why: Implements low raft_lite.pyi preconditions, postconditions, and fake fuzzing with all slugs enforced
# - [2026-11-18T19:32:18Z] [kind:fix] [Lines: 95-117, 123, 392, 423-434, 440, 442-446, 451-452, 771-789, del@121] [Scope: RaftClusterStateMachine,inner_start_election] Delta: Election leader outcome now derives from quorum vote grants honoring candidate log freshness; append asserts success matching and entry identity/truncation postconditions | Why: Resolves spec-qa contradictory election expectation and weakened append postconditions
# - [2026-11-18T19:35:07Z] [kind:fix] [Lines: 447-450] [Scope: append_entries] Delta: Append tail-entry term assertion now distinguishes snapshot-boundary index (keep last_included_term) from live log entries (use appended entry term) | Why: Resolves spec-qa contradiction where snapshot boundary entry term must not be overwritten
# - [2026-11-18T19:58:55Z] [kind:fix] [Lines: 282-298, 336, 355, 357, 688-703, 708] [Scope: replicate_to_quorum,transfer_leadership,_sync_follower] Delta: Fake replication now verifies snapshot predecessor terms and halts on boundary conflict; replicate assertions bound synced counts and exact-check only boundary-free followers | Why: Resolves spec-qa contradiction: conflicted compacted followers are not counted as synced
# - [2026-11-18T20:01:52Z] [kind:fix] [Lines: 353, 888-898] [Scope: transfer_leadership] Delta: Leadership transfer now force-synchronizes compacted target logs instead of halting on predecessor conflict, and asserts index/term sync for every target with a reachable source suffix | Why: Resolves spec-qa weakened atomic handoff: compacted targets must still be synchronized
# - [2026-11-18T20:04:39Z] [kind:fix] [Lines: 883, 899-900] [Scope: inner_transfer_leadership] Delta: Transfer now reconciles an equal-boundary compacted target by adopting the source term for its snapshot boundary, so target log index/term assertions hold for equal-index handoffs | Why: Resolves spec-qa incomplete sync when target boundary equals source last index
# PRE_REQ_AUDIT: 2026-11-18T20:04:47Z
# --- END AUTOFAB METADATA ---

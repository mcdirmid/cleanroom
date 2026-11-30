from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from raft_lite_deepseek_flash_1.parts.raft_lite.lib import raft_lite_impl
from raft_lite_deepseek_flash_1.parts.raft_lite.lib.raft_lite import (
    AppendResult,
    LogEntry,
    NodeRole,
    UnknownClusterNodeError,
    DuplicateClusterNodeError,
    NotLeaderError,
    InvalidCompactionError,
    InvalidProposalError,
    QuorumUnavailableError,
    VoteResult,
)


class RaftClusterImplTest(LifecycleTestCase):
    """Unit tests for the deterministic in-memory Raft-Lite consensus cluster."""

    target = raft_lite_impl.RaftClusterImpl

    def _register_nodes(self, *node_ids: str) -> None:
        for node_id in node_ids:
            self.sut.register_node(node_id)

    def _elect_leader(self) -> None:
        self._register_nodes("n1", "n2", "n3")
        self.sut.start_election("n1")
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)

    def test_register_node_initializes_follower_state(self) -> None:
        """Verify a newly registered node starts as a zeroed follower."""
        self._register_nodes("n1")
        self.assertEqual(list(self.sut.node_ids()), ["n1"])
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(self.sut.get_current_term("n1"), 0)
        self.assertEqual(self.sut.get_commit_index("n1"), 0)
        self.assertEqual(self.sut.get_last_included_index("n1"), 0)
        self.assertEqual(self.sut.get_last_log_index("n1"), 0)
        self.assertEqual(self.sut.get_last_log_term("n1"), 0)

    def test_register_duplicate_node_raises(self) -> None:
        """Verify registering an existing node identifier raises an error."""
        self._register_nodes("n1")
        with self.assertRaises(DuplicateClusterNodeError):
            self.sut.register_node("n1")
        self.assertEqual(list(self.sut.node_ids()), ["n1"])

    def test_node_ids_returns_sorted_identifiers(self) -> None:
        """Verify node identifiers are reported in sorted order."""
        self._register_nodes("n3", "n1", "n2")
        self.assertEqual(list(self.sut.node_ids()), ["n1", "n2", "n3"])

    def test_partition_is_symmetric_and_heal_clears_it(self) -> None:
        """Verify partitioning blocks both directions and healing clears it."""
        self._register_nodes("n1", "n2")
        self.sut.partition("n1", "n2")
        self.assertTrue(self.sut.is_partitioned("n1", "n2"))
        self.assertTrue(self.sut.is_partitioned("n2", "n1"))
        self.sut.heal("n1", "n2")
        self.assertFalse(self.sut.is_partitioned("n1", "n2"))
        self.assertFalse(self.sut.is_partitioned("n2", "n1"))

    def test_partition_unknown_node_raises(self) -> None:
        """Verify partitioning with an unregistered node raises an error."""
        self._register_nodes("n1")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.partition("n1", "n2")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.partition("n2", "n1")

    def test_heal_unknown_node_raises(self) -> None:
        """Verify healing with an unregistered node raises an error."""
        self._register_nodes("n1")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.heal("n1", "n2")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.heal("n2", "n1")

    def test_start_election_unknown_node_raises(self) -> None:
        """Verify starting an election on an unregistered node raises an error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.start_election("n1")

    def test_start_election_single_node_becomes_leader(self) -> None:
        """Verify a lone node wins its election immediately in a new term."""
        self._register_nodes("n1")
        self.assertEqual(self.sut.start_election("n1"), 1)
        self.assertEqual(self.sut.get_current_term("n1"), 1)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)

    def test_start_election_unpartitioned_majority_becomes_leader(self) -> None:
        """Verify a node reaching an unpartitioned majority becomes leader."""
        self._register_nodes("n1", "n2", "n3")
        self.assertEqual(self.sut.start_election("n1"), 1)
        self.assertEqual(self.sut.get_current_term("n1"), 1)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)

    def test_start_election_minority_stays_candidate(self) -> None:
        """Verify a node partitioned from the majority remains a candidate."""
        self._register_nodes("n1", "n2", "n3")
        self.sut.partition("n1", "n2")
        self.sut.partition("n1", "n3")
        self.assertEqual(self.sut.start_election("n1"), 1)
        self.assertEqual(self.sut.get_current_term("n1"), 1)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.CANDIDATE)

    def test_request_vote_unknown_node_raises(self) -> None:
        """Verify vote requests involving unregistered nodes raise an error."""
        self._register_nodes("n1")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.handle_request_vote("n1", 1, "n2", 0, 0)
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.handle_request_vote("n2", 1, "n1", 0, 0)

    def test_request_vote_stale_term_is_rejected(self) -> None:
        """Verify a stale candidate term is rejected without changing state."""
        self._register_nodes("n1", "n2")
        self.sut.start_election("n1")
        self.sut.handle_request_vote("n2", 2, "n1", 0, 0)
        result = self.sut.handle_request_vote("n2", 1, "n1", 0, 0)
        self.assertEqual(result, VoteResult(term=2, vote_granted=False))
        self.assertEqual(self.sut.get_current_term("n2"), 2)
        self.assertEqual(self.sut.get_role("n2"), NodeRole.FOLLOWER)

    def test_request_vote_higher_term_steps_down_and_grants(self) -> None:
        """Verify a leader adopts a higher term and grants an up-to-date vote."""
        self._register_nodes("n1", "n2")
        self.sut.start_election("n1")
        result = self.sut.handle_request_vote("n1", 5, "n2", 0, 0)
        self.assertEqual(result, VoteResult(term=5, vote_granted=True))
        self.assertEqual(self.sut.get_current_term("n1"), 5)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)

    def test_request_vote_denied_when_candidate_log_is_behind(self) -> None:
        """Verify a higher term does not force a vote for a stale log."""
        self._register_nodes("n1", "n2", "n3")
        self.sut.start_election("n1")
        self.sut.propose("n1", "a")
        result = self.sut.handle_request_vote("n1", 5, "n2", 0, 0)
        self.assertEqual(result, VoteResult(term=5, vote_granted=False))
        self.assertEqual(self.sut.get_current_term("n1"), 5)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)

    def test_request_vote_grants_when_candidate_has_higher_last_log_term(self) -> None:
        """Verify a newer candidate log term outranks a longer but older log."""
        self._elect_leader()
        entry = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [entry], 0).success
        )
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_last_log_term("n2"), 1)
        result = self.sut.handle_request_vote("n2", 2, "n3", 0, 2)
        self.assertEqual(result, VoteResult(term=2, vote_granted=True))
        self.assertEqual(self.sut.get_current_term("n2"), 2)
        self.assertEqual(self.sut.get_role("n2"), NodeRole.FOLLOWER)

    def test_request_vote_grants_first_candidate_then_denies_second(self) -> None:
        """Verify a node votes at most once per term for an up-to-date log."""
        self._register_nodes("n1", "n2", "n3")
        first = self.sut.handle_request_vote("n2", 1, "n1", 0, 0)
        self.assertEqual(first, VoteResult(term=1, vote_granted=True))
        second = self.sut.handle_request_vote("n2", 1, "n3", 0, 0)
        self.assertEqual(second, VoteResult(term=1, vote_granted=False))
        self.assertEqual(self.sut.get_current_term("n2"), 1)

    def test_propose_unknown_node_raises(self) -> None:
        """Verify proposing on an unregistered node raises an error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.propose("n1", "a")

    def test_propose_non_leader_raises(self) -> None:
        """Verify proposing on a follower raises a not-leader error."""
        self._elect_leader()
        with self.assertRaises(NotLeaderError):
            self.sut.propose("n2", "a")

    def test_propose_without_quorum_raises(self) -> None:
        """Verify a partitioned leader cannot propose without a majority."""
        self._elect_leader()
        self.sut.partition("n1", "n2")
        self.sut.partition("n1", "n3")
        self.assertFalse(self.sut.has_quorum("n1"))
        with self.assertRaises(QuorumUnavailableError):
            self.sut.propose("n1", "a")
        self.assertEqual(self.sut.get_last_log_index("n1"), 0)

    def test_propose_appends_entries_with_current_term(self) -> None:
        """Verify leader proposals append contiguous entries in the current term."""
        self._elect_leader()
        first = self.sut.propose("n1", "a")
        self.assertEqual(first, LogEntry(term=1, index=1, command="a"))
        second = self.sut.propose("n1", "b")
        self.assertEqual(second, LogEntry(term=1, index=2, command="b"))
        self.assertEqual(self.sut.get_last_log_index("n1"), 2)
        self.assertEqual(self.sut.get_last_log_term("n1"), 1)

    def test_propose_batch_unknown_node_raises(self) -> None:
        """Verify batch proposals on an unregistered node raise an error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.propose_batch("n1", ["a"])

    def test_propose_batch_non_leader_raises(self) -> None:
        """Verify batch proposals on a follower raise a not-leader error."""
        self._elect_leader()
        with self.assertRaises(NotLeaderError):
            self.sut.propose_batch("n2", ["a"])

    def test_propose_batch_empty_commands_raises_and_preserves_log(self) -> None:
        """Verify an empty batch is rejected without touching the log."""
        self._elect_leader()
        with self.assertRaises(InvalidProposalError):
            self.sut.propose_batch("n1", [])
        self.assertEqual(self.sut.get_last_log_index("n1"), 0)

    def test_propose_batch_empty_command_raises_and_preserves_log(self) -> None:
        """Verify a batch containing an empty command is rejected atomically."""
        self._elect_leader()
        with self.assertRaises(InvalidProposalError):
            self.sut.propose_batch("n1", ["a", ""])
        self.assertEqual(self.sut.get_last_log_index("n1"), 0)

    def test_propose_batch_without_quorum_raises_and_preserves_log(self) -> None:
        """Verify a quorum-less leader rejects a batch without appending."""
        self._elect_leader()
        self.sut.partition("n1", "n2")
        self.sut.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.propose_batch("n1", ["a", "b"])
        self.assertEqual(self.sut.get_last_log_index("n1"), 0)

    def test_propose_batch_appends_contiguous_entries(self) -> None:
        """Verify a valid batch appends contiguous entries in order."""
        self._elect_leader()
        entries = list(self.sut.propose_batch("n1", ["a", "b", "c"]))
        self.assertEqual(
            entries,
            [
                LogEntry(term=1, index=1, command="a"),
                LogEntry(term=1, index=2, command="b"),
                LogEntry(term=1, index=3, command="c"),
            ],
        )
        self.assertEqual(self.sut.get_last_log_index("n1"), 3)

    def test_replicate_unknown_node_raises(self) -> None:
        """Verify replicating from an unregistered leader raises an error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.replicate_to_quorum("n1")

    def test_replicate_non_leader_raises(self) -> None:
        """Verify replicating from a follower raises a not-leader error."""
        self._elect_leader()
        with self.assertRaises(NotLeaderError):
            self.sut.replicate_to_quorum("n2")

    def test_replicate_syncs_followers_and_advances_commit(self) -> None:
        """Verify replication updates both followers and commits the majority entry."""
        self._elect_leader()
        self.sut.propose("n1", "a")
        updated = self.sut.replicate_to_quorum("n1")
        self.assertEqual(updated, 2)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_last_log_term("n2"), 1)
        self.assertEqual(self.sut.get_last_log_index("n3"), 1)
        self.assertEqual(self.sut.get_commit_index("n1"), 1)

    def test_replicate_partitioned_leader_updates_nothing(self) -> None:
        """Verify a partitioned leader replicates to no follower."""
        self._elect_leader()
        self.sut.propose("n1", "a")
        self.sut.partition("n1", "n2")
        self.sut.partition("n1", "n3")
        self.assertEqual(self.sut.replicate_to_quorum("n1"), 0)
        self.assertEqual(self.sut.get_last_log_index("n2"), 0)
        self.assertEqual(self.sut.get_commit_index("n1"), 0)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)

    def test_replicate_steps_down_on_higher_peer_term(self) -> None:
        """Verify a leader steps down when a reachable peer reports a higher term."""
        self._elect_leader()
        self.sut.handle_request_vote("n2", 5, "n3", 0, 0)
        self.sut.replicate_to_quorum("n1")
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)

    def test_replicate_repeat_with_no_new_entries_updates_nothing(self) -> None:
        """Verify repeated replication reports zero updated followers."""
        self._elect_leader()
        self.sut.propose("n1", "a")
        self.assertEqual(self.sut.replicate_to_quorum("n1"), 2)
        self.assertEqual(self.sut.get_commit_index("n1"), 1)
        self.assertEqual(self.sut.replicate_to_quorum("n1"), 0)
        self.assertEqual(self.sut.get_commit_index("n1"), 1)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_last_log_index("n3"), 1)

    def test_replicate_from_compacted_leader_syncs_lagging_follower(self) -> None:
        """Verify a compacted leader resolves its prior index against the snapshot term."""
        self._elect_leader()
        first = self.sut.propose("n1", "a")
        second = self.sut.propose("n1", "b")
        third = self.sut.propose("n1", "c")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [first, second], 0).success
        )
        self.assertTrue(
            self.sut.append_entries(
                "n3", 1, "n1", 0, 0, [first, second, third], 0
            ).success
        )
        self.assertEqual(self.sut.advance_commit("n1"), 3)
        self.sut.compact_log("n1", 2)
        self.assertEqual(self.sut.get_last_included_index("n1"), 2)
        self.assertEqual(self.sut.get_last_log_index("n1"), 3)
        updated = self.sut.replicate_to_quorum("n1")
        self.assertEqual(updated, 1)
        self.assertEqual(self.sut.get_last_log_index("n2"), 3)
        self.assertEqual(self.sut.get_last_log_term("n2"), 1)
        self.assertEqual(self.sut.get_commit_index("n1"), 3)

    def test_replicate_after_compacted_leader_reelection_resolves_boundary_term(
        self,
    ) -> None:
        """Verify a re-elected compacted leader resolves its boundary term when replicating."""
        self._elect_leader()
        first = self.sut.propose("n1", "a")
        second = self.sut.propose("n1", "b")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [first, second], 2).success
        )
        self.assertTrue(
            self.sut.append_entries("n3", 1, "n1", 0, 0, [first, second], 2).success
        )
        self.sut.compact_log("n2", 2)
        self.assertEqual(self.sut.get_last_included_index("n2"), 2)
        self.assertEqual(self.sut.start_election("n2"), 2)
        self.assertEqual(self.sut.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(
            self.sut.propose("n2", "c"), LogEntry(term=2, index=3, command="c")
        )
        self.assertEqual(self.sut.replicate_to_quorum("n2"), 2)
        self.assertEqual(self.sut.get_last_log_index("n1"), 3)
        self.assertEqual(self.sut.get_last_log_index("n3"), 3)
        self.assertEqual(self.sut.get_commit_index("n2"), 3)

    def test_replicate_backtracks_below_leader_snapshot_boundary(self) -> None:
        """Verify replication handles a follower behind the leader's compacted prefix."""
        self._elect_leader()
        entry = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n3", 1, "n1", 0, 0, [entry], 1).success
        )
        self.assertEqual(self.sut.advance_commit("n1"), 1)
        self.sut.compact_log("n1", 1)
        self.assertEqual(self.sut.get_last_included_index("n1"), 1)
        updated = self.sut.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)
        self.assertEqual(self.sut.get_last_log_index("n2"), 0)
        self.assertEqual(self.sut.get_commit_index("n1"), 1)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)

    def test_replicate_lagging_peer_below_compacted_prefix(self) -> None:
        """Verify a peer lagging below the leader's compacted prefix stays untouched."""
        self._elect_leader()
        first = self.sut.propose("n1", "a")
        second = self.sut.propose("n1", "b")
        third = self.sut.propose("n1", "c")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [first], 0).success
        )
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertTrue(
            self.sut.append_entries(
                "n3", 1, "n1", 0, 0, [first, second, third], 0
            ).success
        )
        self.assertEqual(self.sut.advance_commit("n1"), 3)
        self.sut.compact_log("n1", 3)
        self.assertEqual(self.sut.get_last_included_index("n1"), 3)
        updated = self.sut.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_commit_index("n2"), 0)
        self.assertEqual(self.sut.get_commit_index("n1"), 3)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)

    def test_replicate_healed_peer_below_compacted_prefix(self) -> None:
        """Verify a peer synced below the boundary before a partition stays behind after healing."""
        self._elect_leader()
        first = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [first], 0).success
        )
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.sut.partition("n1", "n2")
        second = self.sut.propose("n1", "b")
        third = self.sut.propose("n1", "c")
        self.assertTrue(
            self.sut.append_entries(
                "n3", 1, "n1", 0, 0, [first, second, third], 0
            ).success
        )
        self.assertEqual(self.sut.advance_commit("n1"), 3)
        self.sut.compact_log("n1", 3)
        self.assertEqual(self.sut.get_last_included_index("n1"), 3)
        self.sut.heal("n1", "n2")
        self.assertFalse(self.sut.is_partitioned("n1", "n2"))
        updated = self.sut.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_commit_index("n2"), 0)
        self.assertEqual(self.sut.get_commit_index("n1"), 3)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)

    def test_replicate_healed_peer_next_index_below_snapshot_with_suffix(self) -> None:
        """Verify predecessor lookup below the snapshot boundary when a suffix remains."""
        self._elect_leader()
        first = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [first], 0).success
        )
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.sut.partition("n1", "n2")
        second = self.sut.propose("n1", "b")
        third = self.sut.propose("n1", "c")
        fourth = self.sut.propose("n1", "d")
        self.assertTrue(
            self.sut.append_entries(
                "n3", 1, "n1", 0, 0, [first, second, third, fourth], 0
            ).success
        )
        self.assertEqual(self.sut.advance_commit("n1"), 4)
        self.sut.compact_log("n1", 3)
        self.assertEqual(self.sut.get_last_included_index("n1"), 3)
        self.assertEqual(self.sut.get_last_log_index("n1"), 4)
        self.sut.heal("n1", "n2")
        updated = self.sut.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)
        self.assertEqual(self.sut.get_commit_index("n2"), 0)
        self.assertEqual(self.sut.get_commit_index("n1"), 4)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)

    def test_transfer_unknown_nodes_raise(self) -> None:
        """Verify leadership transfers involving unregistered nodes raise an error."""
        self._register_nodes("n1")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.transfer_leadership("n2", "n1")
        self.sut.start_election("n1")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.transfer_leadership("n1", "n2")

    def test_transfer_non_leader_raises(self) -> None:
        """Verify transferring away from a follower raises a not-leader error."""
        self._elect_leader()
        with self.assertRaises(NotLeaderError):
            self.sut.transfer_leadership("n2", "n1")

    def test_transfer_partitioned_target_raises_and_preserves_leader(self) -> None:
        """Verify transferring to a partitioned target preserves the current leader."""
        self._elect_leader()
        self.sut.partition("n1", "n2")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.transfer_leadership("n1", "n2")
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("n1"), 1)
        self.assertEqual(self.sut.get_last_log_index("n1"), 0)

    def test_transfer_target_without_quorum_raises(self) -> None:
        """Verify transferring to a quorum-less target is rejected."""
        self._elect_leader()
        self.sut.partition("n2", "n1")
        self.sut.partition("n2", "n3")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.transfer_leadership("n1", "n2")
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("n1"), 1)

    def test_transfer_to_self_preserves_leadership(self) -> None:
        """Verify transferring leadership to the current leader is a no-op."""
        self._elect_leader()
        self.assertEqual(self.sut.transfer_leadership("n1", "n1"), 1)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("n1"), 1)

    def test_transfer_hands_off_leadership_and_synchronizes_log(self) -> None:
        """Verify leadership handoff promotes the target in a higher term."""
        self._elect_leader()
        self.sut.propose("n1", "a")
        self.assertEqual(self.sut.transfer_leadership("n1", "n2"), 2)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(self.sut.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("n1"), 2)
        self.assertEqual(self.sut.get_current_term("n2"), 2)
        self.assertEqual(self.sut.get_last_log_index("n2"), 1)

    def test_append_unknown_node_raises(self) -> None:
        """Verify append requests involving unregistered nodes raise an error."""
        self._elect_leader()
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.append_entries("n4", 1, "n1", 0, 0, [], 0)
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.append_entries("n2", 1, "n4", 0, 0, [], 0)

    def test_append_stale_term_is_rejected(self) -> None:
        """Verify a stale leader term is rejected without mutation."""
        self._register_nodes("n1", "n2", "n3")
        self.sut.start_election("n1")
        self.sut.handle_request_vote("n2", 3, "n1", 0, 0)
        result = self.sut.append_entries("n2", 1, "n1", 0, 0, [], 0)
        self.assertEqual(result, AppendResult(term=3, success=False, match_index=0))
        self.assertEqual(self.sut.get_current_term("n2"), 3)
        self.assertEqual(self.sut.get_commit_index("n2"), 0)

    def test_append_higher_term_steps_down(self) -> None:
        """Verify a leader adopts a higher term and becomes a follower."""
        self._elect_leader()
        result = self.sut.append_entries("n1", 4, "n2", 0, 0, [], 0)
        self.assertEqual(result.term, 4)
        self.assertTrue(result.success)
        self.assertEqual(self.sut.get_current_term("n1"), 4)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)

    def test_append_same_term_candidate_steps_down(self) -> None:
        """Verify a candidate becomes a follower on an equal-term append."""
        self._register_nodes("n1", "n2", "n3")
        self.sut.partition("n1", "n2")
        self.sut.partition("n1", "n3")
        self.sut.start_election("n1")
        self.assertEqual(self.sut.get_role("n1"), NodeRole.CANDIDATE)
        result = self.sut.append_entries("n1", 1, "n2", 0, 0, [], 0)
        self.assertTrue(result.success)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(self.sut.get_current_term("n1"), 1)

    def test_append_log_matching_failure(self) -> None:
        """Verify append fails when the prior entry is missing or mismatched."""
        self._elect_leader()
        missing = self.sut.append_entries("n2", 1, "n1", 1, 1, [], 0)
        self.assertEqual(missing, AppendResult(term=1, success=False, match_index=0))
        entry = LogEntry(term=1, index=1, command="a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [entry], 0).success
        )
        mismatch = self.sut.append_entries("n2", 1, "n1", 1, 2, [], 0)
        self.assertEqual(mismatch, AppendResult(term=1, success=False, match_index=0))

    def test_append_truncates_conflicting_suffix(self) -> None:
        """Verify conflicting suffix entries are truncated before appending."""
        self._elect_leader()
        existing = [
            LogEntry(term=1, index=1, command="a"),
            LogEntry(term=1, index=2, command="b"),
            LogEntry(term=1, index=3, command="c"),
        ]
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, existing, 0).success
        )
        self.assertEqual(self.sut.get_last_log_index("n2"), 3)
        conflicting = [
            LogEntry(term=2, index=1, command="x"),
            LogEntry(term=2, index=2, command="y"),
        ]
        self.assertTrue(
            self.sut.append_entries("n2", 2, "n1", 0, 0, conflicting, 0).success
        )
        self.assertEqual(self.sut.get_last_log_index("n2"), 2)
        self.assertEqual(self.sut.get_last_log_term("n2"), 2)

    def test_append_advances_commit_to_leader_commit_bound(self) -> None:
        """Verify commit advances to the leader commit bounded by the last new index."""
        self._elect_leader()
        entry = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [entry], 0).success
        )
        result = self.sut.append_entries("n2", 1, "n1", 1, 1, [], 1)
        self.assertTrue(result.success)
        self.assertEqual(result.match_index, 1)
        self.assertEqual(self.sut.get_commit_index("n2"), 1)

    def test_append_clamps_commit_to_last_new_index(self) -> None:
        """Verify commit is clamped to the last new index when leader commit is ahead."""
        self._elect_leader()
        entry = LogEntry(term=1, index=1, command="a")
        result = self.sut.append_entries("n2", 1, "n1", 0, 0, [entry], 5)
        self.assertTrue(result.success)
        self.assertEqual(result.match_index, 1)
        self.assertEqual(self.sut.get_commit_index("n2"), 1)

    def test_append_resolves_prior_entry_against_snapshot_boundary(self) -> None:
        """Verify a compacted receiver matches prior entries against its snapshot."""
        self._elect_leader()
        entry = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [entry], 1).success
        )
        self.assertEqual(self.sut.get_commit_index("n2"), 1)
        self.sut.compact_log("n2", 1)
        self.assertEqual(self.sut.get_last_included_index("n2"), 1)
        result = self.sut.append_entries(
            "n2", 1, "n1", 1, 1, [LogEntry(term=1, index=2, command="b")], 1
        )
        self.assertTrue(result.success)
        self.assertEqual(self.sut.get_last_log_index("n2"), 2)

    def test_append_skips_entries_at_or_below_snapshot_boundary(self) -> None:
        """Verify compacted entries are skipped when a leader resends them."""
        self._elect_leader()
        entries = [
            LogEntry(term=1, index=1, command="a"),
            LogEntry(term=1, index=2, command="b"),
        ]
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, entries, 2).success
        )
        self.assertEqual(self.sut.get_commit_index("n2"), 2)
        self.sut.compact_log("n2", 2)
        self.assertEqual(self.sut.get_last_included_index("n2"), 2)
        resend = [
            LogEntry(term=1, index=1, command="a"),
            LogEntry(term=1, index=2, command="b"),
            LogEntry(term=1, index=3, command="c"),
        ]
        result = self.sut.append_entries("n2", 1, "n1", 0, 0, resend, 2)
        self.assertTrue(result.success)
        self.assertEqual(self.sut.get_last_log_index("n2"), 3)
        self.assertEqual(self.sut.get_last_log_term("n2"), 1)
        self.assertEqual(self.sut.get_last_included_index("n2"), 2)

    def test_append_prior_index_below_snapshot_boundary_fails(self) -> None:
        """Verify a prior index below the receiver snapshot boundary rejects the append."""
        self._elect_leader()
        entries = [
            LogEntry(term=1, index=1, command="a"),
            LogEntry(term=1, index=2, command="b"),
        ]
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, entries, 2).success
        )
        self.sut.compact_log("n2", 2)
        self.assertEqual(self.sut.get_last_included_index("n2"), 2)
        self.assertEqual(self.sut.get_commit_index("n2"), 2)
        result = self.sut.append_entries(
            "n2", 1, "n1", 1, 1, [LogEntry(term=1, index=3, command="c")], 2
        )
        self.assertEqual(result, AppendResult(term=1, success=False, match_index=0))
        self.assertEqual(self.sut.get_last_included_index("n2"), 2)
        self.assertEqual(self.sut.get_last_log_index("n2"), 2)
        self.assertEqual(self.sut.get_commit_index("n2"), 2)

    def test_append_identical_entries_is_idempotent(self) -> None:
        """Verify retransmitted entries leave the log suffix unchanged."""
        self._elect_leader()
        entries = [
            LogEntry(term=1, index=1, command="a"),
            LogEntry(term=1, index=2, command="b"),
        ]
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, entries, 0).success
        )
        self.assertEqual(self.sut.get_last_log_index("n2"), 2)
        repeat = self.sut.append_entries("n2", 1, "n1", 0, 0, entries, 0)
        self.assertTrue(repeat.success)
        self.assertEqual(repeat.match_index, 2)
        self.assertEqual(self.sut.get_last_log_index("n2"), 2)
        self.assertEqual(self.sut.get_last_log_term("n2"), 1)

    def test_advance_commit_unknown_node_raises(self) -> None:
        """Verify advancing commit on an unregistered node raises an error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.advance_commit("n1")

    def test_advance_commit_non_leader_raises(self) -> None:
        """Verify advancing commit on a follower raises a not-leader error."""
        self._elect_leader()
        with self.assertRaises(NotLeaderError):
            self.sut.advance_commit("n2")

    def test_advance_commit_requires_current_term_majority(self) -> None:
        """Verify commit advances only when a majority holds the entry."""
        self._elect_leader()
        entry = self.sut.propose("n1", "a")
        self.assertEqual(self.sut.advance_commit("n1"), 0)
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [entry], 0).success
        )
        self.assertEqual(self.sut.advance_commit("n1"), 1)
        self.assertEqual(self.sut.get_commit_index("n1"), 1)

    def test_advance_commit_excludes_prior_term_majority_entry(self) -> None:
        """Verify a prior-term entry held by a majority is not committed alone."""
        self._elect_leader()
        prior = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [prior], 0).success
        )
        self.assertEqual(self.sut.start_election("n2"), 2)
        self.assertEqual(self.sut.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(self.sut.advance_commit("n2"), 0)
        self.assertEqual(self.sut.get_commit_index("n2"), 0)
        self.sut.replicate_to_quorum("n2")
        self.assertEqual(self.sut.get_commit_index("n2"), 0)
        current = self.sut.propose("n2", "b")
        self.assertEqual(current, LogEntry(term=2, index=2, command="b"))
        self.sut.replicate_to_quorum("n2")
        self.assertEqual(self.sut.advance_commit("n2"), 2)
        self.assertEqual(self.sut.get_commit_index("n2"), 2)

    def test_compact_unknown_node_raises(self) -> None:
        """Verify compacting an unregistered node raises an error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.compact_log("n1", 1)

    def test_compact_invalid_bounds_raise(self) -> None:
        """Verify compaction rejects non-advancing or uncommitted boundaries."""
        self._elect_leader()
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("n1", 0)
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("n1", 1)
        entry = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [entry], 0).success
        )
        self.assertEqual(self.sut.advance_commit("n1"), 1)
        self.sut.compact_log("n1", 1)
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("n1", 1)
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("n1", 2)

    def test_compact_trims_prefix_into_snapshot(self) -> None:
        """Verify compaction records snapshot metadata and trims the log prefix."""
        self._elect_leader()
        entry = self.sut.propose("n1", "a")
        self.assertTrue(
            self.sut.append_entries("n2", 1, "n1", 0, 0, [entry], 0).success
        )
        self.assertEqual(self.sut.advance_commit("n1"), 1)
        self.sut.compact_log("n1", 1)
        self.assertEqual(self.sut.get_last_included_index("n1"), 1)
        self.assertEqual(self.sut.get_last_log_index("n1"), 1)
        self.assertEqual(self.sut.get_last_log_term("n1"), 1)
        self.assertEqual(
            self.sut.propose("n1", "b"), LogEntry(term=1, index=2, command="b")
        )

    def test_has_quorum_tracks_symmetric_partitions(self) -> None:
        """Verify quorum requires more than half of the registered nodes."""
        self._register_nodes("n1")
        self.assertTrue(self.sut.has_quorum("n1"))
        self._register_nodes("n2", "n3")
        self.assertTrue(self.sut.has_quorum("n1"))
        self.sut.partition("n1", "n2")
        self.sut.partition("n1", "n3")
        self.assertFalse(self.sut.has_quorum("n1"))
        self.sut.heal("n1", "n2")
        self.assertTrue(self.sut.has_quorum("n1"))

    def test_has_quorum_boundary_excludes_exact_half(self) -> None:
        """Verify reaching exactly half of a five-node cluster is not a quorum."""
        self._register_nodes("n1", "n2", "n3", "n4", "n5")
        self.sut.partition("n1", "n2")
        self.sut.partition("n1", "n3")
        self.assertTrue(self.sut.has_quorum("n1"))
        self.sut.partition("n1", "n4")
        self.assertFalse(self.sut.has_quorum("n1"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T21:01:40Z
# LAST_CHANGED: 2026-11-18T20:56:31Z
# CHANGES:
# - [2026-11-18T20:33:43Z] [kind:new] [Lines: 4-149, 164-291, 450-586, 596-610, 673-694, 714-774] Delta: Initial RaftClusterImpl unit suite covering registration, partitioning, elections, votes, proposals/batches, replication, leadership transfer, append entries, commit, compaction, and quorum. | Why: Verify the full deterministic Raft-Lite consensus contract end-to-end.
# - [2026-11-18T20:37:24Z] [kind:fix] [Lines: 150-163, 587-595, 695-713] Delta: Added vote grant via higher last-log-term, append commit clamping when leader_commit exceeds last_new_index, and prior-term figure-8 negative branch keeping commit behind until a current-term entry commits. | Why: Close QA coverage gaps in vote up-to-dateness, commit clamping, and current-term commit rule.
# - [2026-11-18T20:42:14Z] [kind:fix] [Lines: 292-326, 611-672] Delta: Added append coverage for compacted-prefix overlap, below-snapshot prior index failure, duplicate retransmission idempotence, compacted-leader replication to a lagging follower, and repeated replication reporting zero updates. | Why: Close QA coverage gaps around snapshot boundary handling and idempotent replication.
# - [2026-11-18T20:48:44Z] [kind:fix] [Lines: 327-367] Delta: Added re-elected compacted leader replication resolving the snapshot boundary term at peer next_index boundary+1, and below-boundary backtracking when a follower lags behind the leader's compacted prefix. | Why: Close remaining snapshot-boundary backtracking coverage gaps.
# - [2026-11-18T20:51:14Z] [kind:fix] [Lines: 368-392] Delta: Added replication case where a peer lags at index 1 while the leader commits and compacts through index 3, covering peer next_index below last_included_index; follower and commit state remain unchanged. | Why: Cover lagging peer below the leader's compacted prefix.
# - [2026-11-18T20:53:37Z] [kind:fix] [Lines: 393-420] Delta: Added partition/heal case: peer synced only to index 1, leader commits through 3 with another follower, compacts, then heals; peer next_index sits below last_included_index and replication leaves follower/commit state intact. | Why: Cover healed-peer next_index below the compacted snapshot boundary.
# - [2026-11-18T20:56:31Z] [kind:fix] [Lines: 421-449] Delta: Added partition/heal replication case with peer next_index 2 below compacted snapshot 3 while the leader retains suffix entry 4, exercising below-boundary predecessor lookup; lagging peer stays behind without corrupting leader commit. | Why: Cover predecessor lookup below the snapshot boundary when a suffix entry remains.
# COVERAGE_AUDIT: 2026-11-18T21:01:40Z
# QA_AUDIT: 2026-11-18T21:01:16Z
# TEST_REQ_AUDIT: 2026-11-18T20:56:43Z
# --- END AUTOFAB METADATA ---

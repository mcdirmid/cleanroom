from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from raft_lite_deepseek_flash_1.parts.raft_lite.lib.raft_lite import (
    DuplicateClusterNodeError,
    InvalidCompactionError,
    InvalidProposalError,
    LogEntry,
    NodeRole,
    NotLeaderError,
    QuorumUnavailableError,
    UnknownClusterNodeError,
)
from raft_lite_deepseek_flash_1.parts.raft_lite.lib import raft_lite_impl


class RaftClusterImplTest(LifecycleTestCase):
    """Unit tests for the deterministic Raft-Lite consensus cluster."""

    target = raft_lite_impl.RaftClusterImpl

    def test_register_node_initializes_follower_defaults(self) -> None:
        """Verify a registered node starts as a follower with empty log and zeroed indices."""
        self.sut.register_node("node-a")
        self.assertEqual(list(self.sut.node_ids()), ["node-a"])
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.FOLLOWER)
        self.assertEqual(self.sut.get_current_term("node-a"), 0)
        self.assertEqual(self.sut.get_commit_index("node-a"), 0)
        self.assertEqual(self.sut.get_last_included_index("node-a"), 0)
        self.assertEqual(self.sut.get_last_log_index("node-a"), 0)
        self.assertEqual(self.sut.get_last_log_term("node-a"), 0)

    def test_register_node_reports_sorted_identifiers(self) -> None:
        """Verify registered node identifiers are reported in sorted order."""
        self.sut.register_node("node-c")
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.assertEqual(list(self.sut.node_ids()), ["node-a", "node-b", "node-c"])

    def test_register_duplicate_node_raises(self) -> None:
        """Verify registering an existing node identifier raises a duplicate node error."""
        self.sut.register_node("node-a")
        with self.assertRaises(DuplicateClusterNodeError):
            self.sut.register_node("node-a")

    def test_partition_unknown_node_raises(self) -> None:
        """Verify partitioning an unregistered node raises an unknown node error."""
        self.sut.register_node("node-a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.partition("node-a", "ghost")

    def test_partition_is_symmetric(self) -> None:
        """Verify a partition blocks communication in both directions."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.partition("node-a", "node-b")
        self.assertTrue(self.sut.is_partitioned("node-a", "node-b"))
        self.assertTrue(self.sut.is_partitioned("node-b", "node-a"))

    def test_heal_clears_partition(self) -> None:
        """Verify healing removes an active symmetric partition."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.partition("node-a", "node-b")
        self.sut.heal("node-a", "node-b")
        self.assertFalse(self.sut.is_partitioned("node-a", "node-b"))
        self.assertFalse(self.sut.is_partitioned("node-b", "node-a"))

    def test_heal_unknown_node_raises(self) -> None:
        """Verify healing an unregistered node raises an unknown node error."""
        self.sut.register_node("node-a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.heal("node-a", "ghost")

    def test_start_election_unknown_node_raises(self) -> None:
        """Verify starting an election for an unregistered node raises an unknown node error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.start_election("ghost")

    def test_start_election_single_node_becomes_leader(self) -> None:
        """Verify a lone node increments its term and immediately wins the election."""
        self.sut.register_node("node-a")
        term = self.sut.start_election("node-a")
        self.assertEqual(term, 1)
        self.assertEqual(self.sut.get_current_term("node-a"), 1)
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.LEADER)

    def test_start_election_without_quorum_stays_candidate(self) -> None:
        """Verify an isolated node increments its term but cannot win a quorum."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.partition("node-a", "node-b")
        self.sut.partition("node-a", "node-c")
        term = self.sut.start_election("node-a")
        self.assertEqual(term, 1)
        self.assertEqual(self.sut.get_current_term("node-a"), 1)
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.CANDIDATE)

    def test_handle_request_vote_unknown_node_raises(self) -> None:
        """Verify a vote request involving an unregistered node raises an unknown node error."""
        self.sut.register_node("node-a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.handle_request_vote("node-a", 1, "ghost", 0, 0)

    def test_handle_request_vote_stale_term_rejected(self) -> None:
        """Verify a lower-term vote request is rejected without changing the receiver term."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        result = self.sut.handle_request_vote("node-a", 0, "node-a", 0, 0)
        self.assertEqual(result.term, 1)
        self.assertFalse(result.vote_granted)

    def test_handle_request_vote_higher_term_steps_down(self) -> None:
        """Verify a higher-term vote request updates the receiver term and grants the vote."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        result = self.sut.handle_request_vote("node-b", 5, "node-c", 0, 0)
        self.assertEqual(result.term, 5)
        self.assertTrue(result.vote_granted)
        self.assertEqual(self.sut.get_current_term("node-b"), 5)
        self.assertEqual(self.sut.get_role("node-b"), NodeRole.FOLLOWER)

    def test_handle_request_vote_grants_once_per_term(self) -> None:
        """Verify a node grants one candidate per term and rejects a different candidate."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        first = self.sut.handle_request_vote("node-b", 1, "node-a", 0, 0)
        self.assertTrue(first.vote_granted)
        repeat = self.sut.handle_request_vote("node-b", 1, "node-a", 0, 0)
        self.assertTrue(repeat.vote_granted)
        other = self.sut.handle_request_vote("node-b", 1, "node-c", 0, 0)
        self.assertFalse(other.vote_granted)

    def test_handle_request_vote_rejects_outdated_log(self) -> None:
        """Verify a candidate with a less up-to-date log is denied a vote."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="alpha")],
            0,
        )
        result = self.sut.handle_request_vote("node-b", 2, "node-c", 0, 0)
        self.assertFalse(result.vote_granted)

    def test_handle_request_vote_grants_up_to_date_log(self) -> None:
        """Verify a candidate with a newer log term is granted a vote."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="alpha")],
            0,
        )
        result = self.sut.handle_request_vote("node-b", 3, "node-c", 1, 2)
        self.assertTrue(result.vote_granted)

    def test_propose_unknown_node_raises(self) -> None:
        """Verify proposing on an unregistered node raises an unknown node error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.propose("ghost", "alpha")

    def test_propose_on_follower_raises(self) -> None:
        """Verify proposing on a follower raises a not-leader error."""
        self.sut.register_node("node-a")
        with self.assertRaises(NotLeaderError):
            self.sut.propose("node-a", "alpha")

    def test_propose_without_quorum_raises(self) -> None:
        """Verify a leader that loses a quorum rejects new proposals."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.partition("node-a", "node-b")
        self.sut.partition("node-a", "node-c")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.propose("node-a", "alpha")

    def test_propose_appends_entry_with_current_term(self) -> None:
        """Verify a leader appends and returns an entry tagged with the current term and next index."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        entry = self.sut.propose("node-a", "alpha")
        self.assertEqual(entry.term, 1)
        self.assertEqual(entry.index, 1)
        self.assertEqual(entry.command, "alpha")
        self.assertEqual(self.sut.get_last_log_index("node-a"), 1)
        self.assertEqual(self.sut.get_last_log_term("node-a"), 1)

    def test_propose_batch_unknown_node_raises(self) -> None:
        """Verify batching on an unregistered node raises an unknown node error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.propose_batch("ghost", ["alpha"])

    def test_propose_batch_on_follower_raises(self) -> None:
        """Verify batching on a follower raises a not-leader error."""
        self.sut.register_node("node-a")
        with self.assertRaises(NotLeaderError):
            self.sut.propose_batch("node-a", ["alpha"])

    def test_propose_batch_empty_commands_raises(self) -> None:
        """Verify an empty batch raises an invalid proposal error and leaves the log unchanged."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        with self.assertRaises(InvalidProposalError):
            self.sut.propose_batch("node-a", [])
        self.assertEqual(self.sut.get_last_log_index("node-a"), 0)

    def test_propose_batch_empty_command_raises(self) -> None:
        """Verify a batch containing an empty command raises an invalid proposal error."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        with self.assertRaises(InvalidProposalError):
            self.sut.propose_batch("node-a", ["alpha", ""])
        self.assertEqual(self.sut.get_last_log_index("node-a"), 0)

    def test_propose_batch_without_quorum_raises(self) -> None:
        """Verify a leader lacking a majority quorum rejects a batch."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.partition("node-a", "node-b")
        self.sut.partition("node-a", "node-c")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.propose_batch("node-a", ["alpha"])

    def test_propose_batch_appends_in_order(self) -> None:
        """Verify a valid batch appends contiguous entries in command order."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        entries = self.sut.propose_batch("node-a", ["alpha", "beta", "gamma"])
        self.assertEqual([entry.index for entry in entries], [1, 2, 3])
        self.assertEqual([entry.command for entry in entries], ["alpha", "beta", "gamma"])
        self.assertEqual([entry.term for entry in entries], [1, 1, 1])
        self.assertEqual(self.sut.get_last_log_index("node-a"), 3)

    def test_replicate_unknown_leader_raises(self) -> None:
        """Verify replication for an unregistered leader raises an unknown node error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.replicate_to_quorum("ghost")

    def test_replicate_on_follower_raises(self) -> None:
        """Verify replication initiated by a follower raises a not-leader error."""
        self.sut.register_node("node-a")
        with self.assertRaises(NotLeaderError):
            self.sut.replicate_to_quorum("node-a")

    def test_replicate_syncs_followers_and_advances_commit(self) -> None:
        """Verify replication copies entries to reachable followers and advances the commit index."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        updated = self.sut.replicate_to_quorum("node-a")
        self.assertEqual(updated, 2)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_index("node-c"), 1)
        self.assertEqual(self.sut.get_commit_index("node-a"), 1)

    def test_replicate_steps_down_on_higher_term_peer(self) -> None:
        """Verify a leader steps down when a reachable peer reports a higher term."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.handle_request_vote("node-b", 5, "node-c", 0, 0)
        self.sut.replicate_to_quorum("node-a")
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.FOLLOWER)

    def test_transfer_unknown_node_raises(self) -> None:
        """Verify transferring leadership with an unregistered node raises an unknown node error."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.transfer_leadership("node-a", "ghost")

    def test_transfer_on_follower_raises(self) -> None:
        """Verify transferring leadership away from a follower raises a not-leader error."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        with self.assertRaises(NotLeaderError):
            self.sut.transfer_leadership("node-a", "node-b")

    def test_transfer_to_self_preserves_leader(self) -> None:
        """Verify transferring to the current leader keeps it in place with the current term."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        term = self.sut.transfer_leadership("node-a", "node-a")
        self.assertEqual(term, 1)
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.LEADER)

    def test_transfer_to_peer_promotes_target(self) -> None:
        """Verify transferring to a peer steps the source down and promotes the target."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        term = self.sut.transfer_leadership("node-a", "node-b")
        self.assertEqual(term, 2)
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.FOLLOWER)
        self.assertEqual(self.sut.get_role("node-b"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("node-b"), 2)

    def test_transfer_partitioned_target_raises(self) -> None:
        """Verify transferring to an unreachable target raises a quorum error and preserves leadership."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.partition("node-a", "node-b")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.transfer_leadership("node-a", "node-b")
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("node-a"), 1)

    def test_append_entries_unknown_node_raises(self) -> None:
        """Verify appending entries to an unregistered node raises an unknown node error."""
        self.sut.register_node("node-a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.append_entries("ghost", 1, "node-a", 0, 0, [], 0)

    def test_append_entries_stale_term_rejected(self) -> None:
        """Verify an append with a stale term is rejected without changing the receiver term."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.handle_request_vote("node-b", 3, "node-c", 0, 0)
        result = self.sut.append_entries("node-b", 2, "node-a", 0, 0, [], 0)
        self.assertEqual(result.term, 3)
        self.assertFalse(result.success)
        self.assertEqual(result.match_index, 0)

    def test_append_entries_higher_term_updates_term(self) -> None:
        """Verify a higher-term append updates the receiver term and keeps it a follower."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        result = self.sut.append_entries("node-b", 2, "node-a", 0, 0, [], 0)
        self.assertEqual(result.term, 2)
        self.assertTrue(result.success)
        self.assertEqual(self.sut.get_current_term("node-b"), 2)
        self.assertEqual(self.sut.get_role("node-b"), NodeRole.FOLLOWER)

    def test_append_entries_candidate_steps_down(self) -> None:
        """Verify a candidate with a matching term becomes a follower upon appending."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.partition("node-a", "node-b")
        self.sut.partition("node-a", "node-c")
        self.sut.start_election("node-a")
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.CANDIDATE)
        result = self.sut.append_entries("node-a", 1, "node-b", 0, 0, [], 0)
        self.assertTrue(result.success)
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.FOLLOWER)

    def test_append_entries_log_mismatch_rejected(self) -> None:
        """Verify a missing preceding entry causes log matching to fail."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        result = self.sut.append_entries("node-b", 1, "node-a", 3, 1, [], 0)
        self.assertFalse(result.success)
        self.assertEqual(result.match_index, 0)

    def test_append_entries_truncates_conflicting_suffix(self) -> None:
        """Verify a conflicting suffix entry is truncated before appending replacement entries."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        first = self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="alpha")],
            0,
        )
        self.assertTrue(first.success)
        replacement = self.sut.append_entries(
            "node-b",
            2,
            "node-a",
            0,
            0,
            [LogEntry(term=2, index=1, command="beta")],
            0,
        )
        self.assertTrue(replacement.success)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 2)

    def test_append_entries_advances_commit_index(self) -> None:
        """Verify the receiver commit index advances up to the new last log index."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        result = self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [
                LogEntry(term=1, index=1, command="alpha"),
                LogEntry(term=1, index=2, command="beta"),
            ],
            2,
        )
        self.assertTrue(result.success)
        self.assertEqual(self.sut.get_commit_index("node-b"), 2)

    def test_append_entries_matches_snapshot_boundary(self) -> None:
        """Verify log matching accepts the snapshot boundary and rejects a mismatched boundary term."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [
                LogEntry(term=1, index=1, command="alpha"),
                LogEntry(term=1, index=2, command="beta"),
            ],
            1,
        )
        self.sut.compact_log("node-b", 1)
        self.assertEqual(self.sut.get_last_included_index("node-b"), 1)
        matched = self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            1,
            1,
            [LogEntry(term=1, index=2, command="gamma")],
            1,
        )
        self.assertTrue(matched.success)
        mismatched = self.sut.append_entries("node-b", 1, "node-a", 1, 9, [], 1)
        self.assertFalse(mismatched.success)

    def test_advance_commit_unknown_node_raises(self) -> None:
        """Verify advancing the commit index for an unregistered node raises an unknown node error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.advance_commit("ghost")

    def test_advance_commit_on_follower_raises(self) -> None:
        """Verify advancing the commit index on a follower raises a not-leader error."""
        self.sut.register_node("node-a")
        with self.assertRaises(NotLeaderError):
            self.sut.advance_commit("node-a")

    def test_advance_commit_advances_to_majority(self) -> None:
        """Verify the leader commits the highest current-term entry held by a majority."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.propose("node-a", "beta")
        committed = self.sut.advance_commit("node-a")
        self.assertEqual(committed, 2)
        self.assertEqual(self.sut.get_commit_index("node-a"), 2)

    def test_compact_log_unknown_node_raises(self) -> None:
        """Verify compacting an unregistered node raises an unknown node error."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.compact_log("ghost", 1)

    def test_compact_log_non_advancing_index_raises(self) -> None:
        """Verify a compaction index that does not exceed the snapshot raises an invalid compaction error."""
        self.sut.register_node("node-a")
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("node-a", 0)

    def test_compact_log_uncommitted_index_raises(self) -> None:
        """Verify a compaction index beyond the commit index raises an invalid compaction error."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("node-a", 1)

    def test_compact_log_trims_prefix_and_updates_snapshot(self) -> None:
        """Verify compaction records the snapshot boundary and trims the committed prefix."""
        self.sut.register_node("node-a")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.propose("node-a", "beta")
        self.sut.advance_commit("node-a")
        self.sut.compact_log("node-a", 1)
        self.assertEqual(self.sut.get_last_included_index("node-a"), 1)
        self.assertEqual(self.sut.get_last_log_index("node-a"), 2)

    def test_append_entries_rejects_stale_snapshot_boundary(self) -> None:
        """Verify a preceding index below the compacted snapshot boundary fails log matching."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [
                LogEntry(term=1, index=1, command="alpha"),
                LogEntry(term=1, index=2, command="beta"),
            ],
            2,
        )
        self.sut.compact_log("node-b", 2)
        self.assertEqual(self.sut.get_last_included_index("node-b"), 2)
        result = self.sut.append_entries("node-b", 1, "node-a", 1, 1, [], 2)
        self.assertFalse(result.success)
        self.assertEqual(result.match_index, 0)

    def test_append_entries_skips_compacted_prefix_entries(self) -> None:
        """Verify entries at or below the snapshot boundary are skipped while later entries apply."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [
                LogEntry(term=1, index=1, command="alpha"),
                LogEntry(term=1, index=2, command="beta"),
            ],
            1,
        )
        self.sut.compact_log("node-b", 1)
        result = self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            1,
            1,
            [
                LogEntry(term=1, index=1, command="stale"),
                LogEntry(term=1, index=2, command="gamma"),
            ],
            1,
        )
        self.assertTrue(result.success)
        self.assertEqual(self.sut.get_last_included_index("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 2)

    def test_replicate_backtracks_conflicting_follower_log(self) -> None:
        """Verify replication walks back to a matching index and overwrites a conflicting follower entry."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="conflict")],
            0,
        )
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.propose("node-a", "beta")
        updated = self.sut.replicate_to_quorum("node-a")
        self.assertEqual(updated, 2)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 2)
        self.assertEqual(self.sut.get_commit_index("node-a"), 2)

    def test_transfer_synchronizes_divergent_target_log(self) -> None:
        """Verify leadership transfer repairs a divergent target log before promoting the target."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="conflict")],
            0,
        )
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.propose("node-a", "beta")
        term = self.sut.transfer_leadership("node-a", "node-b")
        self.assertEqual(term, 3)
        self.assertEqual(self.sut.get_role("node-b"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 2)
        self.assertEqual(self.sut.get_last_log_index("node-a"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-a"), 2)

    def test_replicate_backtracks_lagging_follower(self) -> None:
        """Verify replication descends the next index to a shared prefix for a lagging follower."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.propose("node-a", "beta")
        self.assertEqual(self.sut.get_last_log_index("node-b"), 0)
        updated = self.sut.replicate_to_quorum("node-a")
        self.assertEqual(updated, 2)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 1)
        self.assertEqual(self.sut.get_commit_index("node-a"), 2)

    def test_replicate_leader_elected_with_existing_log(self) -> None:
        """Verify a newly elected leader with pre-existing entries drives the next index down to its peers."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.append_entries(
            "node-a",
            1,
            "node-b",
            0,
            0,
            [
                LogEntry(term=1, index=1, command="alpha"),
                LogEntry(term=1, index=2, command="beta"),
            ],
            0,
        )
        self.sut.start_election("node-a")
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_last_log_index("node-a"), 2)
        updated = self.sut.replicate_to_quorum("node-a")
        self.assertEqual(updated, 2)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_index("node-c"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-c"), 1)

    def test_replicate_halts_at_snapshot_boundary_conflict(self) -> None:
        """Verify backtracking halts at the leader snapshot boundary when a peer boundary entry conflicts."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.propose("node-a", "beta")
        self.sut.append_entries(
            "node-c",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="alpha")],
            0,
        )
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [
                LogEntry(term=1, index=1, command="alpha"),
                LogEntry(term=1, index=2, command="beta"),
            ],
            0,
        )
        self.sut.advance_commit("node-a")
        self.assertEqual(self.sut.get_commit_index("node-a"), 2)
        self.sut.start_election("node-a")
        self.sut.compact_log("node-a", 1)
        self.assertEqual(self.sut.get_last_included_index("node-a"), 1)
        self.sut.append_entries(
            "node-b",
            2,
            "node-a",
            0,
            0,
            [LogEntry(term=2, index=1, command="diverged")],
            0,
        )
        self.assertEqual(self.sut.get_last_log_index("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 2)
        updated = self.sut.replicate_to_quorum("node-a")
        self.assertEqual(updated, 1)
        self.assertEqual(self.sut.get_role("node-a"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 2)
        self.assertEqual(self.sut.get_last_log_index("node-c"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-c"), 1)

    def test_transfer_ignores_compacted_target_boundary(self) -> None:
        """Verify handoff to a compacted target ignores the boundary entry and appends later entries."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="alpha")],
            1,
        )
        self.sut.compact_log("node-b", 1)
        self.assertEqual(self.sut.get_last_included_index("node-b"), 1)
        self.sut.propose("node-a", "beta")
        term = self.sut.transfer_leadership("node-a", "node-b")
        self.assertEqual(term, 2)
        self.assertEqual(self.sut.get_role("node-b"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_last_included_index("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_index("node-a"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-a"), 1)

    def test_transfer_discards_target_extra_suffix(self) -> None:
        """Verify handoff discards a target suffix that extends beyond the leader log."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.propose("node-a", "beta")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [
                LogEntry(term=1, index=1, command="alpha"),
                LogEntry(term=1, index=2, command="beta"),
            ],
            0,
        )
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            2,
            1,
            [LogEntry(term=1, index=3, command="extra")],
            0,
        )
        self.assertEqual(self.sut.get_last_log_index("node-b"), 3)
        term = self.sut.transfer_leadership("node-a", "node-b")
        self.assertEqual(term, 2)
        self.assertEqual(self.sut.get_role("node-b"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_last_log_index("node-b"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-b"), 1)
        self.assertEqual(self.sut.get_last_log_index("node-a"), 2)
        self.assertEqual(self.sut.get_last_log_term("node-a"), 1)

    def test_advance_commit_excludes_prior_term_entries(self) -> None:
        """Verify entries from an earlier term are not committed by the current-term majority rule."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.sut.start_election("node-a")
        self.sut.propose("node-a", "alpha")
        self.sut.append_entries(
            "node-b",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="alpha")],
            0,
        )
        self.sut.append_entries(
            "node-c",
            1,
            "node-a",
            0,
            0,
            [LogEntry(term=1, index=1, command="alpha")],
            0,
        )
        self.sut.start_election("node-a")
        committed = self.sut.advance_commit("node-a")
        self.assertEqual(committed, 0)
        self.assertEqual(self.sut.get_commit_index("node-a"), 0)

    def test_has_quorum_reflects_partitions(self) -> None:
        """Verify quorum availability depends on the count of reachable cluster members."""
        self.sut.register_node("node-a")
        self.sut.register_node("node-b")
        self.sut.register_node("node-c")
        self.assertTrue(self.sut.has_quorum("node-a"))
        self.sut.partition("node-a", "node-b")
        self.sut.partition("node-a", "node-c")
        self.assertFalse(self.sut.has_quorum("node-a"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:45:25Z
# LAST_CHANGED: 2026-11-18T16:44:54Z
# CHANGES:
# - [2026-11-18T16:36:26Z] [kind:new] [Lines: 4-509, 806-815] Delta: Authored comprehensive RaftClusterImpl unit tests covering registration, partitions, elections, voting, proposals, batch atomicity, replication, leadership transfer, append entries, commit advancement, compaction, and quorum. | Why: Verify documented Raft-Lite consensus contracts and conditional postconditions.
# - [2026-11-18T16:40:53Z] [kind:fix] [Lines: 510-614, 776-805] Delta: Added coverage tests for stale snapshot boundary rejection, compacted prefix entry skipping, replicate conflict backtracking, transfer log synchronization, and prior-term commit exclusion. | Why: Cover the missing branches reported by the coverage feedback across append, replicate, transfer, and commit.
# - [2026-11-18T16:42:49Z] [kind:fix] [Lines: 615-629, 710-775] Delta: Added tests for replicate next-index descent with a lagging follower, transfer ignoring a compacted target boundary, and transfer discarding a target extra suffix beyond the leader log. | Why: Cover remaining transfer handoff and replication backtracking branches reported by coverage feedback.
# - [2026-11-18T16:44:54Z] [kind:fix] [Lines: 630-709] Delta: Added replication tests for a leader elected while already holding entries (next-index descent) and for backtracking halting at a leader snapshot boundary that conflicts with a peer boundary entry. | Why: Cover remaining replication branch coverage reported by the coverage feedback.
# COVERAGE_AUDIT: 2026-11-18T16:45:25Z
# QA_AUDIT: 2026-11-18T16:45:13Z
# --- END AUTOFAB METADATA ---

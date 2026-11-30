from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from raft_lite_deepseek_flash_2.parts.raft_lite.lib import raft_lite_impl
from raft_lite_deepseek_flash_2.parts.raft_lite.lib.raft_lite import (
    AppendResult,
    DuplicateClusterNodeError,
    InvalidCompactionError,
    InvalidProposalError,
    LogEntry,
    NodeRole,
    NotLeaderError,
    QuorumUnavailableError,
    UnknownClusterNodeError,
    VoteResult,
)


class RaftClusterImplTest(LifecycleTestCase):
    """Unit tests for the in-memory Raft-Lite consensus cluster."""

    target = raft_lite_impl.RaftClusterImpl

    def test_register_and_initial_state(self) -> None:
        """Verify registration initializes follower state in term zero with empty log."""
        self.sut.register_node("c")
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.assertEqual(list(self.sut.node_ids()), ["a", "b", "c"])
        self.assertIs(self.sut.get_role("a"), NodeRole.FOLLOWER)
        self.assertEqual(self.sut.get_current_term("a"), 0)
        self.assertEqual(self.sut.get_commit_index("a"), 0)
        self.assertEqual(self.sut.get_last_included_index("a"), 0)
        self.assertEqual(self.sut.get_last_log_index("a"), 0)
        self.assertEqual(self.sut.get_last_log_term("a"), 0)
        self.assertTrue(self.sut.has_quorum("a"))

    def test_register_duplicate_node_raises(self) -> None:
        """Verify duplicate registration raises a duplicate node error."""
        self.sut.register_node("a")
        with self.assertRaises(DuplicateClusterNodeError):
            self.sut.register_node("a")

    def test_partition_and_heal_are_symmetric(self) -> None:
        """Verify partitions block both directions and healing clears them."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.partition("a", "b")
        self.assertTrue(self.sut.is_partitioned("a", "b"))
        self.assertTrue(self.sut.is_partitioned("b", "a"))
        self.sut.heal("a", "b")
        self.assertFalse(self.sut.is_partitioned("a", "b"))
        self.assertFalse(self.sut.is_partitioned("b", "a"))

    def test_partition_unknown_node_raises(self) -> None:
        """Verify partitioning references only registered nodes."""
        self.sut.register_node("a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.partition("a", "missing")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.partition("missing", "a")

    def test_heal_unknown_node_raises(self) -> None:
        """Verify healing references only registered nodes."""
        self.sut.register_node("a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.heal("a", "missing")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.heal("missing", "a")

    def test_election_wins_majority(self) -> None:
        """Verify an election with a reachable majority elects a leader in a new term."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.assertEqual(self.sut.start_election("a"), 1)
        self.assertIs(self.sut.get_role("a"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("a"), 1)
        self.assertEqual(self.sut.get_current_term("b"), 1)
        self.assertIs(self.sut.get_role("b"), NodeRole.FOLLOWER)

    def test_election_without_quorum_stays_candidate(self) -> None:
        """Verify an isolated candidate that cannot reach a majority stays a candidate."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.partition("a", "b")
        self.sut.partition("a", "c")
        self.assertFalse(self.sut.has_quorum("a"))
        self.assertEqual(self.sut.start_election("a"), 1)
        self.assertIs(self.sut.get_role("a"), NodeRole.CANDIDATE)

    def test_election_ignores_stale_peer_votes(self) -> None:
        """Verify a candidate still wins when one reachable peer has a later term."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.append_entries(
            "b",
            2,
            "a",
            0,
            0,
            [LogEntry(term=2, index=1, command="stale")],
            0,
        )
        self.assertEqual(self.sut.start_election("a"), 1)
        self.assertIs(self.sut.get_role("a"), NodeRole.LEADER)

    def test_election_unknown_node_raises(self) -> None:
        """Verify elections require a registered node."""
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.start_election("missing")

    def test_request_vote_grants_and_rejects_stale_term(self) -> None:
        """Verify vote granting for a fresh candidate and rejection of stale terms."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        granted = self.sut.handle_request_vote("b", 1, "a", 0, 0)
        self.assertEqual(granted, VoteResult(term=1, vote_granted=True))
        stale = self.sut.handle_request_vote("b", 0, "a", 0, 0)
        self.assertEqual(stale, VoteResult(term=1, vote_granted=False))

    def test_request_vote_rejects_second_candidate_in_same_term(self) -> None:
        """Verify a node that already voted rejects a different candidate in the same term."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.assertTrue(self.sut.handle_request_vote("b", 1, "a", 0, 0).vote_granted)
        self.assertFalse(self.sut.handle_request_vote("b", 1, "c", 0, 0).vote_granted)

    def test_request_vote_higher_term_steps_down(self) -> None:
        """Verify a later term demotes the receiver and permits a fresh vote."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.assertIs(self.sut.get_role("b"), NodeRole.FOLLOWER)
        result = self.sut.handle_request_vote("b", 2, "c", 0, 0)
        self.assertEqual(result, VoteResult(term=2, vote_granted=True))
        self.assertEqual(self.sut.get_current_term("b"), 2)

    def test_request_vote_rejects_outdated_candidate_log(self) -> None:
        """Verify a candidate whose log is behind the receiver is not granted a vote."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.append_entries(
            "b",
            2,
            "a",
            0,
            0,
            [LogEntry(term=2, index=1, command="committed")],
            0,
        )
        behind_index = self.sut.handle_request_vote("b", 2, "c", 0, 2)
        self.assertFalse(behind_index.vote_granted)
        behind_term = self.sut.handle_request_vote("b", 2, "c", 1, 1)
        self.assertFalse(behind_term.vote_granted)
        ahead = self.sut.handle_request_vote("b", 2, "c", 1, 3)
        self.assertTrue(ahead.vote_granted)

    def test_request_vote_unknown_nodes_raise(self) -> None:
        """Verify vote requests reference registered receiver and candidate nodes."""
        self.sut.register_node("a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.handle_request_vote("missing", 1, "a", 0, 0)
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.handle_request_vote("a", 1, "missing", 0, 0)

    def test_propose_appends_entry_to_leader_log(self) -> None:
        """Verify a leader append records the current term and next index."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        entry = self.sut.propose("a", "set x 1")
        self.assertEqual(entry, LogEntry(term=1, index=1, command="set x 1"))
        self.assertEqual(self.sut.get_last_log_index("a"), 1)
        self.assertEqual(self.sut.get_last_log_term("a"), 1)
        second = self.sut.propose("a", "")
        self.assertEqual(second.index, 2)

    def test_propose_errors(self) -> None:
        """Verify proposal requires registration, leadership, and a reachable majority."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.propose("missing", "cmd")
        with self.assertRaises(NotLeaderError):
            self.sut.propose("b", "cmd")
        self.sut.start_election("a")
        self.sut.partition("a", "b")
        self.sut.partition("a", "c")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.propose("a", "cmd")

    def test_propose_batch_appends_contiguous_entries(self) -> None:
        """Verify a valid batch appends contiguous entries in order."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        entries = self.sut.propose_batch("a", ["c1", "c2"])
        self.assertEqual(
            list(entries),
            [
                LogEntry(term=1, index=1, command="c1"),
                LogEntry(term=1, index=2, command="c2"),
            ],
        )
        self.assertEqual(self.sut.get_last_log_index("a"), 2)
        follow_up = self.sut.propose_batch("a", ["c3"])
        self.assertEqual(list(follow_up), [LogEntry(term=1, index=3, command="c3")])

    def test_propose_batch_invalid_commands_raise(self) -> None:
        """Verify empty batches and empty commands are rejected as invalid proposals."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        with self.assertRaises(InvalidProposalError):
            self.sut.propose_batch("a", [])
        with self.assertRaises(InvalidProposalError):
            self.sut.propose_batch("a", ["c1", ""])

    def test_propose_batch_errors(self) -> None:
        """Verify batch proposals require registration, leadership, and quorum."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.propose_batch("missing", ["c1"])
        with self.assertRaises(NotLeaderError):
            self.sut.propose_batch("b", ["c1"])
        self.sut.start_election("a")
        self.sut.partition("a", "b")
        self.sut.partition("a", "c")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.propose_batch("a", ["c1"])

    def test_replicate_to_quorum_syncs_and_commits(self) -> None:
        """Verify replication reaches followers and commits the current-term majority."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.sut.propose("a", "c1")
        self.assertEqual(self.sut.replicate_to_quorum("a"), 2)
        self.assertEqual(self.sut.get_commit_index("a"), 1)
        self.assertEqual(self.sut.replicate_to_quorum("a"), 0)
        self.assertEqual(self.sut.get_commit_index("b"), 1)
        self.assertEqual(self.sut.get_commit_index("c"), 1)
        self.assertEqual(self.sut.get_last_log_index("b"), 1)

    def test_replicate_backtracks_on_conflicting_follower_suffix(self) -> None:
        """Verify replication backtracks one entry at a time to resolve a conflicting suffix."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.sut.propose_batch("a", ["c1", "c2"])
        self.sut.append_entries(
            "b",
            1,
            "a",
            0,
            0,
            [LogEntry(term=0, index=1, command="stale")],
            0,
        )
        self.assertEqual(self.sut.replicate_to_quorum("a"), 2)
        self.assertEqual(self.sut.get_last_log_index("b"), 2)
        self.assertEqual(self.sut.get_commit_index("a"), 2)

    def test_replicate_errors(self) -> None:
        """Verify replication requires a registered leader node."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.replicate_to_quorum("missing")
        with self.assertRaises(NotLeaderError):
            self.sut.replicate_to_quorum("b")

    def test_replicate_steps_down_on_higher_peer_term(self) -> None:
        """Verify a leader steps down when a reachable follower reports a later term."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.sut.handle_request_vote("b", 2, "c", 0, 0)
        self.assertEqual(self.sut.replicate_to_quorum("a"), 0)
        self.assertIs(self.sut.get_role("a"), NodeRole.FOLLOWER)

    def test_replicate_rejects_previous_term_majority_for_commit(self) -> None:
        """Verify an entry from an earlier term is never committed by replica count alone."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        first = self.sut.propose("a", "c1")
        self.sut.append_entries("b", 1, "a", 0, 0, [first], 0)
        self.sut.append_entries("c", 1, "a", 0, 0, [first], 0)
        self.sut.partition("a", "b")
        self.sut.partition("a", "c")
        self.assertEqual(self.sut.start_election("b"), 2)
        self.assertIs(self.sut.get_role("b"), NodeRole.LEADER)
        self.sut.heal("a", "b")
        self.sut.heal("a", "c")
        self.sut.replicate_to_quorum("b")
        self.assertEqual(self.sut.get_commit_index("b"), 0)
        second = self.sut.propose("b", "c2")
        self.assertEqual(second.index, 2)
        self.sut.replicate_to_quorum("b")
        self.assertEqual(self.sut.get_commit_index("b"), 2)
        self.sut.replicate_to_quorum("b")
        self.assertEqual(self.sut.get_commit_index("a"), 2)
        self.assertEqual(self.sut.get_commit_index("c"), 2)

    def test_replicate_gives_up_when_follower_lags_behind_snapshot(self) -> None:
        """Verify replication stops backtracking once the retained prefix is exhausted."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        batch = self.sut.propose_batch("a", ["c1", "c2"])
        self.sut.append_entries("b", 1, "a", 0, 0, list(batch), 2)
        self.assertEqual(self.sut.advance_commit("a"), 2)
        self.sut.compact_log("a", 2)
        self.assertEqual(self.sut.get_last_included_index("a"), 2)
        self.assertEqual(self.sut.replicate_to_quorum("a"), 0)
        self.assertEqual(self.sut.get_last_log_index("c"), 0)
        below_snapshot = self.sut.append_entries("a", 1, "b", 1, 1, [], 0)
        self.assertFalse(below_snapshot.success)

    def test_append_entries_rejects_stale_term(self) -> None:
        """Verify append requests from an earlier term are rejected without applying entries."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.handle_request_vote("b", 3, "a", 0, 0)
        result = self.sut.append_entries(
            "b",
            2,
            "a",
            0,
            0,
            [LogEntry(term=2, index=1, command="stale")],
            0,
        )
        self.assertEqual(result, AppendResult(term=3, success=False, match_index=0))

    def test_append_entries_log_matching_and_truncation(self) -> None:
        """Verify log matching, conflict handling, snapshot anchors, and compaction skips."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.start_election("a")
        first = self.sut.propose("a", "c1")
        missing = self.sut.append_entries("b", 1, "a", 1, 1, [], 0)
        self.assertFalse(missing.success)
        appended = self.sut.append_entries("b", 1, "a", 0, 0, [first], 0)
        self.assertEqual(appended, AppendResult(term=1, success=True, match_index=1))
        mismatched = self.sut.append_entries("b", 1, "a", 1, 2, [], 0)
        self.assertFalse(mismatched.success)
        replayed = self.sut.append_entries("b", 1, "a", 1, 1, [first], 0)
        self.assertTrue(replayed.success)
        self.sut.append_entries("b", 1, "a", 1, 1, [], 1)
        self.sut.compact_log("b", 1)
        snapshot_mismatch = self.sut.append_entries("b", 1, "a", 1, 0, [], 0)
        self.assertFalse(snapshot_mismatch.success)
        snapshot_match = self.sut.append_entries("b", 1, "a", 1, 1, [], 0)
        self.assertTrue(snapshot_match.success)
        compacted_skip = self.sut.append_entries("b", 1, "a", 1, 1, [first], 0)
        self.assertEqual(compacted_skip.match_index, 1)

    def test_append_entries_demotes_candidate(self) -> None:
        """Verify an equal-term append request demotes a candidate to follower."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.partition("a", "b")
        self.sut.start_election("b")
        self.assertIs(self.sut.get_role("b"), NodeRole.CANDIDATE)
        self.sut.heal("a", "b")
        result = self.sut.append_entries("b", 1, "a", 0, 0, [], 0)
        self.assertTrue(result.success)
        self.assertIs(self.sut.get_role("b"), NodeRole.FOLLOWER)

    def test_append_entries_unknown_nodes_raise(self) -> None:
        """Verify append requests reference registered receiver and leader nodes."""
        self.sut.register_node("a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.append_entries("missing", 1, "a", 0, 0, [], 0)
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.append_entries("a", 1, "missing", 0, 0, [], 0)

    def test_transfer_leadership_to_different_node(self) -> None:
        """Verify leadership transfer synchronizes the target and advances the term."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.sut.propose("a", "c1")
        self.sut.replicate_to_quorum("a")
        self.assertEqual(self.sut.transfer_leadership("a", "b"), 2)
        self.assertIs(self.sut.get_role("a"), NodeRole.FOLLOWER)
        self.assertIs(self.sut.get_role("b"), NodeRole.LEADER)
        self.assertEqual(self.sut.get_current_term("b"), 2)
        self.assertEqual(self.sut.get_last_log_index("b"), 1)

    def test_transfer_leadership_to_self_preserves_leader(self) -> None:
        """Verify a self-transfer preserves leadership in the current term."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.assertEqual(self.sut.transfer_leadership("a", "a"), 1)
        self.assertIs(self.sut.get_role("a"), NodeRole.LEADER)

    def test_transfer_leadership_unknown_nodes_raise(self) -> None:
        """Verify leadership transfer references registered source and target nodes."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.transfer_leadership("missing", "b")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.transfer_leadership("a", "missing")

    def test_transfer_leadership_requires_leader(self) -> None:
        """Verify only a leader can initiate a leadership transfer."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        with self.assertRaises(NotLeaderError):
            self.sut.transfer_leadership("a", "b")

    def test_transfer_leadership_partitioned_target_raises(self) -> None:
        """Verify an unreachable transfer target prevents the handoff."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.sut.partition("a", "b")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.transfer_leadership("a", "b")

    def test_transfer_leadership_target_without_quorum_raises(self) -> None:
        """Verify a target that cannot reach a majority prevents the handoff."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.sut.partition("b", "a")
        self.sut.partition("b", "c")
        with self.assertRaises(QuorumUnavailableError):
            self.sut.transfer_leadership("a", "b")

    def test_advance_commit_errors(self) -> None:
        """Verify commit advancement requires a registered leader node."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.advance_commit("missing")
        with self.assertRaises(NotLeaderError):
            self.sut.advance_commit("b")

    def test_advance_commit_without_new_majority_returns_current(self) -> None:
        """Verify commit advancement with no newly replicated entry leaves commit unchanged."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.assertEqual(self.sut.advance_commit("a"), 0)

    def test_compact_log_trims_committed_prefix(self) -> None:
        """Verify compaction records snapshot metadata and trims the retained prefix."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        self.sut.start_election("a")
        self.sut.propose_batch("a", ["c1", "c2"])
        self.sut.replicate_to_quorum("a")
        self.sut.compact_log("a", 1)
        self.assertEqual(self.sut.get_last_included_index("a"), 1)
        self.assertEqual(self.sut.get_last_log_index("a"), 2)
        self.assertEqual(self.sut.get_last_log_term("a"), 1)
        self.sut.compact_log("a", 2)
        self.assertEqual(self.sut.get_last_included_index("a"), 2)
        self.assertEqual(self.sut.get_last_log_index("a"), 2)
        self.assertEqual(self.sut.get_last_log_term("a"), 1)

    def test_compact_log_errors(self) -> None:
        """Verify compaction rejects unknown nodes and out-of-bounds boundaries."""
        self.sut.register_node("a")
        self.sut.register_node("b")
        self.sut.register_node("c")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.compact_log("missing", 1)
        self.sut.start_election("a")
        self.sut.propose("a", "c1")
        self.sut.replicate_to_quorum("a")
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("a", 0)
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("a", 5)

    def test_single_node_cluster_elects_itself(self) -> None:
        """Verify a single node reaches its own quorum and becomes leader."""
        self.sut.register_node("solo")
        self.assertTrue(self.sut.has_quorum("solo"))
        self.assertEqual(self.sut.start_election("solo"), 1)
        self.assertIs(self.sut.get_role("solo"), NodeRole.LEADER)
        self.sut.propose("solo", "c1")
        self.assertEqual(self.sut.replicate_to_quorum("solo"), 0)
        self.assertEqual(self.sut.get_commit_index("solo"), 1)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:58:04Z
# LAST_CHANGED: 2026-11-18T16:58:04Z
# CHANGES:
# - [2026-11-18T16:58:04Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-18T16:58:04Z
# QA_AUDIT: 2026-11-18T16:58:04Z
# --- END AUTOFAB METADATA ---

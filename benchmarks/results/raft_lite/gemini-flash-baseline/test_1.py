"""Unit test suite for RaftClusterImpl against RaftCluster contracts."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from raft_lite_gemini_flash_2.parts.raft_lite.lib import raft_lite_impl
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


class RaftClusterImplTest(LifecycleTestCase):
    """Comprehensive contract verification for deterministic Raft-Lite consensus."""

    target = raft_lite_impl

    def _cluster(self) -> RaftCluster:
        return self.get_singleton(RaftCluster)

    def _setup_three_node_cluster(self) -> RaftCluster:
        cluster = self._cluster()
        cluster.register_node("n3")
        cluster.register_node("n1")
        cluster.register_node("n2")
        return cluster

    def test_register_node_initializes_follower_state_and_sorted_ids(self) -> None:
        """Verify node registration initializes follower defaults and returns sorted node IDs."""
        cluster = self._setup_three_node_cluster()
        self.assertEqual(list(cluster.node_ids()), ["n1", "n2", "n3"])
        for node_id in ("n1", "n2", "n3"):
            self.assertEqual(cluster.get_role(node_id), NodeRole.FOLLOWER)
            self.assertEqual(cluster.get_current_term(node_id), 0)
            self.assertEqual(cluster.get_commit_index(node_id), 0)
            self.assertEqual(cluster.get_last_included_index(node_id), 0)
            self.assertEqual(cluster.get_last_log_index(node_id), 0)
            self.assertEqual(cluster.get_last_log_term(node_id), 0)
            self.assertTrue(cluster.has_quorum(node_id))

        # Initial voted_for is None, allowing a term-0 vote grant.
        vote = cluster.handle_request_vote("n1", 0, "n2", 0, 0)
        self.assertEqual(vote, VoteResult(term=0, vote_granted=True))

    def test_register_duplicate_node_raises_error(self) -> None:
        """Verify registering an already registered node raises DuplicateClusterNodeError."""
        cluster = self._cluster()
        cluster.register_node("n1")
        with self.assertRaises(DuplicateClusterNodeError) as ctx:
            cluster.register_node("n1")
        self.assertEqual(ctx.exception.node_id, "n1")

    def test_partition_and_heal_symmetric_quorum_tracking(self) -> None:
        """Verify partition and heal operate symmetrically and update quorum reachability."""
        cluster = self._setup_three_node_cluster()
        self.assertFalse(cluster.is_partitioned("n1", "n2"))

        cluster.partition("n2", "n1")
        self.assertTrue(cluster.is_partitioned("n1", "n2"))
        self.assertTrue(cluster.is_partitioned("n2", "n1"))
        self.assertTrue(cluster.has_quorum("n1"))
        self.assertTrue(cluster.has_quorum("n2"))

        cluster.partition("n1", "n3")
        self.assertFalse(cluster.has_quorum("n1"))
        self.assertTrue(cluster.has_quorum("n2"))
        self.assertTrue(cluster.has_quorum("n3"))

        cluster.heal("n3", "n1")
        self.assertFalse(cluster.is_partitioned("n1", "n3"))
        self.assertTrue(cluster.has_quorum("n1"))

        # Healing a non-partitioned pair is idempotent.
        cluster.heal("n1", "n3")
        self.assertFalse(cluster.is_partitioned("n1", "n3"))

    def test_partition_and_heal_unknown_nodes_raise_error(self) -> None:
        """Verify partition and heal raise UnknownClusterNodeError for unregistered nodes."""
        cluster = self._cluster()
        cluster.register_node("n1")
        with self.assertRaises(UnknownClusterNodeError) as ctx_a:
            cluster.partition("missing", "n1")
        self.assertEqual(ctx_a.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx_b:
            cluster.partition("n1", "missing")
        self.assertEqual(ctx_b.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx_c:
            cluster.heal("missing", "n1")
        self.assertEqual(ctx_c.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx_d:
            cluster.heal("n1", "missing")
        self.assertEqual(ctx_d.exception.node_id, "missing")

    def test_start_election_single_node_wins_immediately(self) -> None:
        """Verify single-node cluster promotes candidate directly to leader."""
        cluster = self._cluster()
        cluster.register_node("solo")
        term = cluster.start_election("solo")
        self.assertEqual(term, 1)
        self.assertEqual(cluster.get_role("solo"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("solo"), 1)

    def test_start_election_three_node_quorum_and_partitioned_minority(self) -> None:
        """Verify start_election wins with majority quorum and stays candidate when partitioned."""
        cluster = self._setup_three_node_cluster()
        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")

        term_n1 = cluster.start_election("n1")
        self.assertEqual(term_n1, 1)
        self.assertEqual(cluster.get_role("n1"), NodeRole.CANDIDATE)
        self.assertEqual(cluster.get_current_term("n1"), 1)
        # Candidate already voted for self in term 1, so it rejects another candidate in term 1.
        self.assertEqual(
            cluster.handle_request_vote("n1", 1, "n2", 0, 0),
            VoteResult(term=1, vote_granted=False),
        )

        term_n2 = cluster.start_election("n2")
        self.assertEqual(term_n2, 1)
        self.assertEqual(cluster.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("n3"), 1)
        self.assertEqual(cluster.get_role("n3"), NodeRole.FOLLOWER)

    def test_start_election_does_not_adopt_higher_peer_term(self) -> None:
        """Verify candidate does not adopt higher peer term during election queries."""
        cluster = self._setup_three_node_cluster()
        # Advance n2 to term 5 while keeping n1 and n3 at term 0.
        cluster.handle_request_vote("n2", 5, "n2", 0, 0)
        self.assertEqual(cluster.get_current_term("n2"), 5)

        new_term = cluster.start_election("n1")
        self.assertEqual(new_term, 1)
        self.assertEqual(cluster.get_current_term("n1"), 1)
        # n1 still wins majority from self + n3 (2 of 3) despite n2 rejecting in term 5.
        self.assertEqual(cluster.get_role("n1"), NodeRole.LEADER)

    def test_start_election_unknown_node_raises_error(self) -> None:
        """Verify start_election raises UnknownClusterNodeError for unregistered node."""
        cluster = self._cluster()
        with self.assertRaises(UnknownClusterNodeError) as ctx:
            cluster.start_election("missing")
        self.assertEqual(ctx.exception.node_id, "missing")

    def test_handle_request_vote_term_monotonicity_and_up_to_dateness(self) -> None:
        """Verify RequestVote enforces stale term rejection, higher-term step down, and log comparison."""
        cluster = self._setup_three_node_cluster()
        cluster.start_election("n1")
        cluster.propose("n1", "cmd1")
        cluster.replicate_to_quorum("n1")

        # Stale term does not mutate state and denies vote.
        stale = cluster.handle_request_vote("n1", 0, "n2", 5, 5)
        self.assertEqual(stale, VoteResult(term=1, vote_granted=False))
        self.assertEqual(cluster.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("n1"), 1)

        # Higher term steps down leader to follower before evaluating log up-to-dateness.
        # Candidate n2 has lower last_log_term (0 < 1), so step down occurs but vote is denied.
        higher_stale_log = cluster.handle_request_vote("n1", 2, "n2", 10, 0)
        self.assertEqual(higher_stale_log, VoteResult(term=2, vote_granted=False))
        self.assertEqual(cluster.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_current_term("n1"), 2)

        # Higher last_log_term grants vote even when last_log_index is equal/smaller.
        granted = cluster.handle_request_vote("n1", 2, "n3", 1, 2)
        self.assertEqual(granted, VoteResult(term=2, vote_granted=True))

        # Re-requesting vote for same candidate in same term succeeds idempotently.
        regranted = cluster.handle_request_vote("n1", 2, "n3", 1, 2)
        self.assertEqual(regranted, VoteResult(term=2, vote_granted=True))

        # Different candidate in same term is rejected because voted_for is already n3.
        second_candidate = cluster.handle_request_vote("n1", 2, "n2", 5, 5)
        self.assertEqual(second_candidate, VoteResult(term=2, vote_granted=False))

        # Equal term log check rejects shorter log index on fresh term.
        cluster.append_entries(
            "n2", 3, "n1", 0, 0, [LogEntry(term=3, index=1, command="a"), LogEntry(term=3, index=2, command="b")], 0
        )
        shorter_index = cluster.handle_request_vote("n2", 3, "n3", 1, 3)
        self.assertEqual(shorter_index, VoteResult(term=3, vote_granted=False))

        equal_or_longer = cluster.handle_request_vote("n2", 3, "n3", 2, 3)
        self.assertEqual(equal_or_longer, VoteResult(term=3, vote_granted=True))

    def test_handle_request_vote_unknown_nodes_raise_error(self) -> None:
        """Verify handle_request_vote raises UnknownClusterNodeError for unknown receiver or candidate."""
        cluster = self._cluster()
        cluster.register_node("n1")
        with self.assertRaises(UnknownClusterNodeError):
            cluster.handle_request_vote("missing", 1, "n1", 0, 0)
        with self.assertRaises(UnknownClusterNodeError):
            cluster.handle_request_vote("n1", 1, "missing", 0, 0)

    def test_propose_happy_path_and_precondition_errors(self) -> None:
        """Verify propose appends current-term entry on leader and rejects invalid callers or lost quorum."""
        cluster = self._setup_three_node_cluster()

        with self.assertRaises(UnknownClusterNodeError):
            cluster.propose("missing", "x")

        with self.assertRaises(NotLeaderError) as not_leader:
            cluster.propose("n2", "x")
        self.assertEqual(not_leader.exception.node_id, "n2")
        self.assertEqual(not_leader.exception.role, NodeRole.FOLLOWER)

        cluster.start_election("n1")
        entry1 = cluster.propose("n1", "set a=1")
        entry2 = cluster.propose("n1", "set b=2")
        self.assertEqual(entry1, LogEntry(term=1, index=1, command="set a=1"))
        self.assertEqual(entry2, LogEntry(term=1, index=2, command="set b=2"))
        self.assertEqual(cluster.get_last_log_index("n1"), 2)
        self.assertEqual(cluster.get_last_log_term("n1"), 1)

        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError) as no_quorum:
            cluster.propose("n1", "set c=3")
        self.assertEqual(no_quorum.exception.node_id, "n1")

    def test_propose_batch_atomic_append_and_precondition_errors(self) -> None:
        """Verify propose_batch appends contiguous entries atomically and enforces all preconditions."""
        cluster = self._setup_three_node_cluster()

        with self.assertRaises(UnknownClusterNodeError):
            cluster.propose_batch("missing", ["a"])

        with self.assertRaises(NotLeaderError):
            cluster.propose_batch("n2", ["a"])

        cluster.start_election("n1")
        with self.assertRaises(InvalidProposalError) as empty_batch:
            cluster.propose_batch("n1", [])
        self.assertEqual(empty_batch.exception.node_id, "n1")

        with self.assertRaises(InvalidProposalError) as empty_cmd:
            cluster.propose_batch("n1", ["valid", ""])
        self.assertEqual(empty_cmd.exception.node_id, "n1")

        entries = cluster.propose_batch("n1", ["cmd1", "cmd2", "cmd3"])
        self.assertEqual(
            list(entries),
            [
                LogEntry(term=1, index=1, command="cmd1"),
                LogEntry(term=1, index=2, command="cmd2"),
                LogEntry(term=1, index=3, command="cmd3"),
            ],
        )
        self.assertEqual(cluster.get_last_log_index("n1"), 3)

        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError):
            cluster.propose_batch("n1", ["cmd4"])

    def test_replicate_to_quorum_syncs_backtracks_and_commits(self) -> None:
        """Verify replicate_to_quorum handles partitions, conflict backtracking, idempotence, and commits."""
        cluster = self._setup_three_node_cluster()
        cluster.start_election("n1")

        # Seed divergent uncommitted history on n3 before replicating n1's entries.
        cluster.append_entries(
            "n3",
            1,
            "n1",
            0,
            0,
            [LogEntry(term=1, index=1, command="old1"), LogEntry(term=1, index=2, command="old2")],
            0,
        )
        # Re-elect n1 in term 2 and propose a current-term command; n3 has conflicting term-1 suffix at index 2.
        cluster.partition("n1", "n3")
        cluster.start_election("n1")  # term 2, wins via n1 + n2
        cluster.propose("n1", "leader-t2")
        updated = cluster.replicate_to_quorum("n1")
        self.assertEqual(updated, 1)
        self.assertEqual(cluster.get_commit_index("n1"), 1)
        self.assertEqual(cluster.get_last_log_index("n2"), 1)
        self.assertEqual(cluster.get_last_log_term("n2"), 2)

        # Heal n3; n3 has entries [1(t1), 2(t1)] which conflict with n1's [1(t2)].
        cluster.heal("n1", "n3")
        # Force n3 to also have an extra index 2 in term 1 so backtracking walks back to prev_log_index=0.
        cluster.propose("n1", "leader-t2-second")
        updated_after_heal = cluster.replicate_to_quorum("n1")
        self.assertEqual(updated_after_heal, 2)
        self.assertEqual(cluster.get_commit_index("n1"), 2)
        self.assertEqual(cluster.get_last_log_index("n3"), 2)
        self.assertEqual(cluster.get_last_log_term("n3"), 2)

        # Repeating replication with no new entries returns 0 updated followers.
        self.assertEqual(cluster.replicate_to_quorum("n1"), 0)

    def test_replicate_to_quorum_steps_down_on_higher_peer_term(self) -> None:
        """Verify leader steps down to follower without committing when reachable peer has higher term."""
        cluster = self._setup_three_node_cluster()
        cluster.start_election("n1")
        cluster.propose("n1", "cmd1")

        # Advance n2 to higher term 4.
        cluster.handle_request_vote("n2", 4, "n2", 0, 0)
        updated = cluster.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)
        self.assertEqual(cluster.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_current_term("n1"), 4)
        self.assertEqual(cluster.get_commit_index("n1"), 0)

    def test_replicate_to_quorum_precondition_errors(self) -> None:
        """Verify replicate_to_quorum rejects unknown node and non-leader node."""
        cluster = self._setup_three_node_cluster()
        with self.assertRaises(UnknownClusterNodeError):
            cluster.replicate_to_quorum("missing")
        with self.assertRaises(NotLeaderError):
            cluster.replicate_to_quorum("n1")

    def test_transfer_leadership_handoff_self_transfer_and_errors(self) -> None:
        """Verify leadership transfer handles self-handoff, atomic log sync handoff, and preconditions."""
        cluster = self._setup_three_node_cluster()
        cluster.register_node("n4")
        cluster.register_node("n5")

        with self.assertRaises(UnknownClusterNodeError):
            cluster.transfer_leadership("missing", "n1")
        with self.assertRaises(NotLeaderError):
            cluster.transfer_leadership("n1", "n2")

        cluster.start_election("n1")
        with self.assertRaises(UnknownClusterNodeError):
            cluster.transfer_leadership("n1", "missing")
        cluster.propose_batch("n1", ["c1", "c2"])
        cluster.replicate_to_quorum("n1")

        # Self-transfer preserves leader and term.
        same_term = cluster.transfer_leadership("n1", "n1")
        self.assertEqual(same_term, 1)
        self.assertEqual(cluster.get_role("n1"), NodeRole.LEADER)

        # Partition n2 from n3, n4, n5 so n2 lacks quorum even though n1 can reach n2.
        cluster.partition("n2", "n3")
        cluster.partition("n2", "n4")
        cluster.partition("n2", "n5")
        with self.assertRaises(QuorumUnavailableError):
            cluster.transfer_leadership("n1", "n2")

        # Partition n1 from n3 directly so transfer fails when target is partitioned from leader.
        cluster.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError):
            cluster.transfer_leadership("n1", "n3")

        # Heal n1<->n3 and keep n3 partitioned nowhere; transfer succeeds to n3 even if n3 lagged.
        cluster.heal("n1", "n3")
        cluster.propose("n1", "c3")
        new_term = cluster.transfer_leadership("n1", "n3")
        self.assertEqual(new_term, 2)
        self.assertEqual(cluster.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_current_term("n1"), 2)
        self.assertEqual(cluster.get_role("n3"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("n3"), 2)
        self.assertEqual(cluster.get_last_log_index("n3"), 3)
        self.assertEqual(cluster.get_commit_index("n3"), 2)

        # New leader can propose in new term.
        entry = cluster.propose("n3", "c4")
        self.assertEqual(entry, LogEntry(term=2, index=4, command="c4"))

    def test_append_entries_log_matching_truncation_step_down_and_commit(self) -> None:
        """Verify AppendEntries stale rejection, candidate step-down, truncation, idempotence, and commit."""
        cluster = self._setup_three_node_cluster()
        cluster.partition("n2", "n1")
        cluster.partition("n2", "n3")
        cluster.start_election("n1")  # term 1 leader (via n1 + n3)
        cluster.start_election("n2")  # term 1 candidate (partitioned)

        # Stale term rejected without state mutation.
        stale = cluster.append_entries("n2", 0, "n1", 0, 0, [LogEntry(0, 1, "x")], 0)
        self.assertEqual(stale, AppendResult(term=1, success=False, match_index=0))
        self.assertEqual(cluster.get_role("n2"), NodeRole.CANDIDATE)

        # Same-term AppendEntries steps down CANDIDATE to FOLLOWER.
        step_down = cluster.append_entries(
            "n2",
            1,
            "n1",
            0,
            0,
            [LogEntry(1, 1, "a"), LogEntry(1, 2, "b")],
            5,
        )
        self.assertEqual(step_down, AppendResult(term=1, success=True, match_index=2))
        self.assertEqual(cluster.get_role("n2"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_commit_index("n2"), 2)

        # Heartbeat at lower prev_log_index does not regress commit_index.
        hb = cluster.append_entries("n2", 1, "n1", 1, 1, [], 5)
        self.assertEqual(hb, AppendResult(term=1, success=True, match_index=1))
        self.assertEqual(cluster.get_commit_index("n2"), 2)

        # Missing prev_log_index beyond log length fails Log Matching.
        too_far = cluster.append_entries("n2", 1, "n1", 5, 1, [], 0)
        self.assertEqual(too_far, AppendResult(term=1, success=False, match_index=0))

        # Mismatched prev_log_term fails Log Matching.
        bad_term = cluster.append_entries("n2", 1, "n1", 2, 99, [], 0)
        self.assertEqual(bad_term, AppendResult(term=1, success=False, match_index=0))

        # Higher term updates term, clears voted_for, steps down, and idempotent prefix + suffix truncation works.
        # Add an uncommitted index 3 on n2 in term 1, then overwrite it in term 2 while keeping matching index 2.
        cluster.append_entries("n2", 1, "n1", 2, 1, [LogEntry(1, 3, "old3")], 2)
        res_t2 = cluster.append_entries(
            "n2",
            2,
            "n3",
            1,
            1,
            [LogEntry(1, 2, "b"), LogEntry(2, 3, "new3"), LogEntry(2, 4, "new4")],
            3,
        )
        self.assertEqual(res_t2, AppendResult(term=2, success=True, match_index=4))
        self.assertEqual(cluster.get_current_term("n2"), 2)
        self.assertEqual(cluster.get_last_log_index("n2"), 4)
        self.assertEqual(cluster.get_last_log_term("n2"), 2)
        self.assertEqual(cluster.get_commit_index("n2"), 3)

    def test_append_entries_unknown_nodes_raise_error(self) -> None:
        """Verify append_entries raises UnknownClusterNodeError for unregistered receiver or leader."""
        cluster = self._cluster()
        cluster.register_node("n1")
        with self.assertRaises(UnknownClusterNodeError):
            cluster.append_entries("missing", 1, "n1", 0, 0, [], 0)
        with self.assertRaises(UnknownClusterNodeError):
            cluster.append_entries("n1", 1, "missing", 0, 0, [], 0)

    def test_advance_commit_figure8_rule_and_errors(self) -> None:
        """Verify advance_commit enforces Figure 8 current-term rule and leader preconditions."""
        cluster = self._setup_three_node_cluster()
        with self.assertRaises(UnknownClusterNodeError):
            cluster.advance_commit("missing")
        with self.assertRaises(NotLeaderError):
            cluster.advance_commit("n1")

        cluster.start_election("n1")  # term 1
        entry_t1 = cluster.propose("n1", "old-term-entry")
        # Partition n1 from n2 and n3 before replicating, then start higher-term election on n1.
        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")
        cluster.heal("n1", "n2")
        cluster.heal("n1", "n3")
        cluster.start_election("n1")  # term 2 leader, log still has only [1(t1)]

        # Manually replicate term-1 entry to n2 without proposing a term-2 entry.
        res = cluster.append_entries("n2", 2, "n1", 0, 0, [entry_t1], 0)
        self.assertTrue(res.success)

        # Majority (n1, n2) holds index 1 from term 1, but current_term is 2: must NOT commit.
        self.assertEqual(cluster.advance_commit("n1"), 0)

        # Now propose a term-2 entry and replicate only to n2? First check before replication: no majority for index 2.
        entry_t2 = cluster.propose("n1", "current-term-entry")
        self.assertEqual(cluster.advance_commit("n1"), 0)

        # Replicate index 2 to n2 -> majority holds term-2 entry -> commits up to 2!
        res2 = cluster.append_entries("n2", 2, "n1", 1, 1, [entry_t2], 0)
        self.assertTrue(res2.success)
        self.assertEqual(cluster.advance_commit("n1"), 2)
        # Re-calling advance_commit with no newer uncommitted entries keeps commit_index at 2.
        self.assertEqual(cluster.advance_commit("n1"), 2)

    def test_compact_log_snapshot_boundary_and_errors(self) -> None:
        """Verify compact_log trims committed prefix, preserves snapshot matching, and validates bounds."""
        cluster = self._setup_three_node_cluster()
        with self.assertRaises(UnknownClusterNodeError):
            cluster.compact_log("missing", 1)

        cluster.start_election("n1")
        cluster.propose_batch("n1", ["k1", "k2", "k3"])
        cluster.replicate_to_quorum("n1")
        self.assertEqual(cluster.get_commit_index("n1"), 3)

        # Invalid bounds: <= 0 or > commit_index.
        with self.assertRaises(InvalidCompactionError) as neg_err:
            cluster.compact_log("n1", -1)
        self.assertEqual(neg_err.exception.up_to_index, -1)

        with self.assertRaises(InvalidCompactionError) as zero_err:
            cluster.compact_log("n1", 0)
        self.assertEqual(zero_err.exception.up_to_index, 0)

        with self.assertRaises(InvalidCompactionError) as over_err:
            cluster.compact_log("n1", 4)
        self.assertEqual(over_err.exception.up_to_index, 4)

        # Partial compaction up to 2 leaves entry 3 in log.
        cluster.compact_log("n1", 2)
        self.assertEqual(cluster.get_last_included_index("n1"), 2)
        self.assertEqual(cluster.get_last_log_index("n1"), 3)
        self.assertEqual(cluster.get_last_log_term("n1"), 1)

        # Cannot compact at or below already compacted index.
        with self.assertRaises(InvalidCompactionError):
            cluster.compact_log("n1", 2)

        # Compacting up to 3 leaves log empty, with last_log_index/term falling back to snapshot metadata.
        cluster.compact_log("n1", 3)
        self.assertEqual(cluster.get_last_included_index("n1"), 3)
        self.assertEqual(cluster.get_last_log_index("n1"), 3)
        self.assertEqual(cluster.get_last_log_term("n1"), 1)

        # Snapshot boundary Log Matching on n2 after compacting n2 up to 2.
        cluster.replicate_to_quorum("n1")  # ensures n2 commit_index advances to 3
        cluster.compact_log("n2", 2)
        self.assertEqual(cluster.get_last_included_index("n2"), 2)

        # prev_log_index < last_included_index fails Log Matching.
        below_snap = cluster.append_entries("n2", 1, "n1", 1, 1, [], 3)
        self.assertEqual(below_snap, AppendResult(term=1, success=False, match_index=0))

        # prev_log_index == last_included_index with wrong term fails Log Matching.
        bad_snap_term = cluster.append_entries("n2", 1, "n1", 2, 99, [], 3)
        self.assertEqual(bad_snap_term, AppendResult(term=1, success=False, match_index=0))

        # prev_log_index == last_included_index with matching term succeeds and appends post-snapshot entry.
        ok_snap = cluster.append_entries(
            "n2", 1, "n1", 2, 1, [LogEntry(1, 3, "k3"), LogEntry(1, 4, "k4")], 3
        )
        self.assertEqual(ok_snap, AppendResult(term=1, success=True, match_index=4))
        self.assertEqual(cluster.get_last_log_index("n2"), 4)

        # Entries <= last_included_index are skipped when prev_log_index == 0.
        skip_compacted = cluster.append_entries(
            "n2", 1, "n1", 0, 0, [LogEntry(1, 1, "k1"), LogEntry(1, 2, "k2"), LogEntry(1, 3, "k3")], 3
        )
        self.assertEqual(skip_compacted, AppendResult(term=1, success=True, match_index=3))

        # Leader with compacted prefix handles lagging newly registered follower gracefully.
        cluster.partition("n1", "n3")
        cluster.propose("n1", "k4")
        cluster.replicate_to_quorum("n1")
        cluster.register_node("n4")
        updated = cluster.replicate_to_quorum("n1")
        self.assertEqual(updated, 0)

        # Compacted node with empty log compares RequestVote against snapshot metadata.
        self.assertEqual(
            cluster.handle_request_vote("n1", 2, "n2", 3, 1),
            VoteResult(term=2, vote_granted=False),
        )
        self.assertEqual(
            cluster.handle_request_vote("n1", 2, "n2", 4, 1),
            VoteResult(term=2, vote_granted=True),
        )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T21:01:50Z
# LAST_CHANGED: 2026-11-18T21:01:50Z
# CHANGES:
# - [2026-11-18T21:01:50Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-18T21:01:50Z
# QA_AUDIT: 2026-11-18T21:01:50Z
# TEST_REQ_AUDIT: 2026-11-18T21:01:50Z
# --- END AUTOFAB METADATA ---

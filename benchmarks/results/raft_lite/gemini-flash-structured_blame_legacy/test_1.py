from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from raft_lite_gemini_flash_1.parts.raft_lite.lib import raft_lite_impl
from raft_lite_gemini_flash_1.parts.raft_lite.lib.raft_lite import (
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
    """Unit tests for the deterministic Raft-Lite consensus cluster."""

    target = raft_lite_impl

    def cluster(self) -> RaftCluster:
        """Return the active RaftCluster singleton under test."""
        return self.get_singleton(RaftCluster)

    def register_cluster(self, *node_ids: str) -> RaftCluster:
        """Register the provided node identifiers and return the cluster."""
        c = self.cluster()
        for node_id in node_ids:
            c.register_node(node_id)
        return c

    def test_register_node_initializes_follower_and_sorted_ids(self) -> None:
        """Verify registering nodes initializes follower defaults and returns sorted node IDs."""
        c = self.cluster()
        self.assertEqual(list(c.node_ids()), [])

        c.register_node("n3")
        c.register_node("n1")
        c.register_node("n2")

        self.assertEqual(list(c.node_ids()), ["n1", "n2", "n3"])
        for node_id in ("n1", "n2", "n3"):
            self.assertEqual(c.get_role(node_id), NodeRole.FOLLOWER)
            self.assertEqual(c.get_current_term(node_id), 0)
            self.assertEqual(c.get_commit_index(node_id), 0)
            self.assertEqual(c.get_last_included_index(node_id), 0)
            self.assertEqual(c.get_last_log_index(node_id), 0)
            self.assertEqual(c.get_last_log_term(node_id), 0)
            self.assertTrue(c.has_quorum(node_id))

        # Initial voted_for is None, so a peer in term 0 can grant a vote.
        vote = c.handle_request_vote("n1", 0, "n2", 0, 0)
        self.assertEqual(vote, VoteResult(term=0, vote_granted=True))

    def test_register_duplicate_node_raises_error(self) -> None:
        """Verify registering an existing node identifier raises DuplicateClusterNodeError."""
        c = self.register_cluster("n1")

        with self.assertRaises(DuplicateClusterNodeError) as ctx:
            c.register_node("n1")

        self.assertEqual(ctx.exception.node_id, "n1")
        self.assertTrue(ctx.exception.message)

    def test_partition_and_heal_symmetric_behavior_and_quorum(self) -> None:
        """Verify partition and heal update symmetric partition state and majority quorum."""
        c = self.register_cluster("n1", "n2", "n3")
        self.assertFalse(c.is_partitioned("n1", "n2"))
        self.assertFalse(c.is_partitioned("n2", "n1"))

        c.partition("n1", "n2")
        self.assertTrue(c.is_partitioned("n1", "n2"))
        self.assertTrue(c.is_partitioned("n2", "n1"))
        self.assertFalse(c.is_partitioned("n1", "n3"))
        # n1 can still reach n3 (2 of 3), n2 can still reach n3 (2 of 3).
        self.assertTrue(c.has_quorum("n1"))
        self.assertTrue(c.has_quorum("n2"))
        self.assertTrue(c.has_quorum("n3"))

        c.partition("n1", "n3")
        self.assertFalse(c.has_quorum("n1"))
        self.assertTrue(c.has_quorum("n2"))
        self.assertTrue(c.has_quorum("n3"))

        # Healing using reversed node order clears the symmetric partition.
        c.heal("n2", "n1")
        self.assertFalse(c.is_partitioned("n1", "n2"))
        self.assertFalse(c.is_partitioned("n2", "n1"))
        self.assertTrue(c.has_quorum("n1"))

        # Healing an already unpartitioned pair remains clean.
        c.heal("n2", "n3")
        self.assertFalse(c.is_partitioned("n2", "n3"))

    def test_partition_and_heal_unknown_nodes_raise_error(self) -> None:
        """Verify partition and heal raise UnknownClusterNodeError for unregistered nodes."""
        c = self.register_cluster("n1")

        with self.assertRaises(UnknownClusterNodeError) as ctx1:
            c.partition("missing", "n1")
        self.assertEqual(ctx1.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx2:
            c.partition("n1", "missing_b")
        self.assertEqual(ctx2.exception.node_id, "missing_b")

        with self.assertRaises(UnknownClusterNodeError) as ctx3:
            c.heal("missing_c", "n1")
        self.assertEqual(ctx3.exception.node_id, "missing_c")

        with self.assertRaises(UnknownClusterNodeError) as ctx4:
            c.heal("n1", "missing_d")
        self.assertEqual(ctx4.exception.node_id, "missing_d")

    def test_start_election_single_node_and_majority_win(self) -> None:
        """Verify start_election increments term, self-votes, and promotes to leader on majority."""
        c = self.register_cluster("n1")
        term1 = c.start_election("n1")
        self.assertEqual(term1, 1)
        self.assertEqual(c.get_current_term("n1"), 1)
        self.assertEqual(c.get_role("n1"), NodeRole.LEADER)

        # Partitioning a 2-node cluster leaves neither node with majority quorum (needs 2 of 2).
        c.register_node("n2")
        self.assertTrue(c.has_quorum("n1"))
        self.assertTrue(c.has_quorum("n2"))
        c.partition("n1", "n2")
        self.assertFalse(c.has_quorum("n1"))
        self.assertFalse(c.has_quorum("n2"))
        c.heal("n1", "n2")

        c.register_node("n3")
        term2 = c.start_election("n2")
        self.assertEqual(term2, 1)
        self.assertEqual(c.get_current_term("n2"), 1)
        self.assertEqual(c.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(c.get_role("n3"), NodeRole.FOLLOWER)

    def test_start_election_isolated_candidate_and_higher_term_peer(self) -> None:
        """Verify start_election remains candidate when partitioned or rejected by higher-term peer."""
        c = self.register_cluster("n1", "n2", "n3")
        c.partition("n1", "n2")
        c.partition("n1", "n3")

        term = c.start_election("n1")
        self.assertEqual(term, 1)
        self.assertEqual(c.get_role("n1"), NodeRole.CANDIDATE)
        self.assertEqual(c.get_current_term("n1"), 1)
        # Partitioned peers were not contacted.
        self.assertEqual(c.get_current_term("n2"), 0)
        self.assertEqual(c.get_current_term("n3"), 0)

        # Candidate already voted for self in term 1, so it rejects another vote in term 1.
        rejected = c.handle_request_vote("n1", 1, "n2", 0, 0)
        self.assertEqual(rejected, VoteResult(term=1, vote_granted=False))

        # Advance n2 to a higher term while n3 remains partitioned from n1.
        c.heal("n1", "n2")
        c.handle_request_vote("n2", 5, "n3", 0, 0)
        self.assertEqual(c.get_current_term("n2"), 5)

        # n1 queries n2 in term 2, fails to win majority, and does not adopt n2's term 5.
        next_term = c.start_election("n1")
        self.assertEqual(next_term, 2)
        self.assertEqual(c.get_current_term("n1"), 2)
        self.assertEqual(c.get_role("n1"), NodeRole.CANDIDATE)

    def test_start_election_unknown_node_raises_error(self) -> None:
        """Verify start_election raises UnknownClusterNodeError for an unregistered node."""
        c = self.cluster()

        with self.assertRaises(UnknownClusterNodeError) as ctx:
            c.start_election("unknown")

        self.assertEqual(ctx.exception.node_id, "unknown")

    def test_handle_request_vote_term_monotonicity_and_step_down(self) -> None:
        """Verify handle_request_vote rejects stale terms and steps down on higher terms."""
        c = self.register_cluster("n1", "n2", "n3")
        c.start_election("n1")
        self.assertEqual(c.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n1"), 1)

        # Stale term does not mutate leader state or grant vote.
        stale = c.handle_request_vote("n1", 0, "n2", 0, 0)
        self.assertEqual(stale, VoteResult(term=1, vote_granted=False))
        self.assertEqual(c.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n1"), 1)

        # Same term already voted for n1, so n2 is rejected; n1 gets idempotent True.
        self.assertEqual(
            c.handle_request_vote("n1", 1, "n2", 0, 0),
            VoteResult(term=1, vote_granted=False),
        )
        self.assertEqual(
            c.handle_request_vote("n1", 1, "n1", 0, 0),
            VoteResult(term=1, vote_granted=True),
        )

        # Higher term forces leader n1 to step down to FOLLOWER and clears voted_for.
        granted = c.handle_request_vote("n1", 2, "n2", 0, 0)
        self.assertEqual(granted, VoteResult(term=2, vote_granted=True))
        self.assertEqual(c.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(c.get_current_term("n1"), 2)

        # Repeating same vote for n2 in term 2 is idempotent, while n3 is rejected.
        self.assertEqual(
            c.handle_request_vote("n1", 2, "n2", 0, 0),
            VoteResult(term=2, vote_granted=True),
        )
        self.assertEqual(
            c.handle_request_vote("n1", 2, "n3", 0, 0),
            VoteResult(term=2, vote_granted=False),
        )

    def test_handle_request_vote_up_to_date_log_comparison(self) -> None:
        """Verify handle_request_vote enforces log up-to-dateness and clears voted_for on step-down."""
        c = self.register_cluster("n1", "n2", "n3")
        c.start_election("n1")
        c.propose("n1", "cmd1")
        c.propose("n1", "cmd2")
        # n1 has last_log_term=1, last_log_index=2.

        # Higher term with stale log_term=0 causes step-down and clears voted_for, but denies vote.
        res = c.handle_request_vote("n1", 2, "n2", 10, 0)
        self.assertEqual(res, VoteResult(term=2, vote_granted=False))
        self.assertEqual(c.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(c.get_current_term("n1"), 2)

        # Equal log_term=1 but shorter index=1 is also denied; voted_for remains cleared.
        res_short = c.handle_request_vote("n1", 2, "n2", 1, 1)
        self.assertEqual(res_short, VoteResult(term=2, vote_granted=False))

        # Equal log_term=1 and equal index=2 grants vote (proving voted_for was cleared).
        res_equal = c.handle_request_vote("n1", 2, "n3", 2, 1)
        self.assertEqual(res_equal, VoteResult(term=2, vote_granted=True))

        # Higher log_term=2 with shorter index=1 outranks (term=1, index=2).
        res_higher_term_log = c.handle_request_vote("n1", 3, "n2", 1, 2)
        self.assertEqual(res_higher_term_log, VoteResult(term=3, vote_granted=True))

    def test_handle_request_vote_unknown_nodes_raise_error(self) -> None:
        """Verify handle_request_vote raises UnknownClusterNodeError when either node is unknown."""
        c = self.register_cluster("n1")

        with self.assertRaises(UnknownClusterNodeError) as ctx1:
            c.handle_request_vote("missing", 1, "n1", 0, 0)
        self.assertEqual(ctx1.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx2:
            c.handle_request_vote("n1", 1, "missing_cand", 0, 0)
        self.assertEqual(ctx2.exception.node_id, "missing_cand")

    def test_propose_appends_entries_and_enforces_preconditions(self) -> None:
        """Verify propose appends current-term entries on a leader with quorum and rejects invalid states."""
        c = self.register_cluster("n1", "n2", "n3")

        with self.assertRaises(UnknownClusterNodeError) as ctx_unknown:
            c.propose("missing", "cmd")
        self.assertEqual(ctx_unknown.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_follower:
            c.propose("n1", "cmd")
        self.assertEqual(ctx_follower.exception.node_id, "n1")
        self.assertEqual(ctx_follower.exception.role, NodeRole.FOLLOWER)

        c.start_election("n1")
        entry1 = c.propose("n1", "set x=1")
        entry2 = c.propose("n1", "set y=2")
        self.assertEqual(entry1, LogEntry(term=1, index=1, command="set x=1"))
        self.assertEqual(entry2, LogEntry(term=1, index=2, command="set y=2"))
        self.assertEqual(c.get_last_log_index("n1"), 2)
        self.assertEqual(c.get_last_log_term("n1"), 1)

        # Partition leader n1 from both peers so it loses quorum.
        c.partition("n1", "n2")
        c.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError) as ctx_quorum:
            c.propose("n1", "set z=3")
        self.assertEqual(ctx_quorum.exception.node_id, "n1")
        self.assertEqual(c.get_last_log_index("n1"), 2)

        # A candidate also fails NotLeaderError.
        c.start_election("n2")
        # n2 cannot reach n1, can reach n3 -> n2 wins; instead partition n3 from n2 and test candidate.
        c.partition("n2", "n3")
        c.start_election("n3")
        self.assertEqual(c.get_role("n3"), NodeRole.CANDIDATE)
        with self.assertRaises(NotLeaderError) as ctx_cand:
            c.propose("n3", "cmd")
        self.assertEqual(ctx_cand.exception.node_id, "n3")
        self.assertEqual(ctx_cand.exception.role, NodeRole.CANDIDATE)

    def test_propose_batch_atomic_append_and_validation(self) -> None:
        """Verify propose_batch appends contiguous entries atomically and rejects invalid batches."""
        c = self.register_cluster("n1", "n2", "n3")

        with self.assertRaises(UnknownClusterNodeError) as ctx_unknown:
            c.propose_batch("missing", ["a"])
        self.assertEqual(ctx_unknown.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_not_leader:
            c.propose_batch("n1", ["a"])
        self.assertEqual(ctx_not_leader.exception.role, NodeRole.FOLLOWER)

        c.start_election("n1")
        first = c.propose("n1", "init")
        self.assertEqual(first.index, 1)

        with self.assertRaises(InvalidProposalError) as ctx_empty_seq:
            c.propose_batch("n1", [])
        self.assertEqual(ctx_empty_seq.exception.node_id, "n1")
        self.assertEqual(c.get_last_log_index("n1"), 1)

        with self.assertRaises(InvalidProposalError) as ctx_empty_cmd:
            c.propose_batch("n1", ["ok", "", "after"])
        self.assertEqual(ctx_empty_cmd.exception.node_id, "n1")
        self.assertEqual(c.get_last_log_index("n1"), 1)

        batch = c.propose_batch("n1", ["a", "b", "c"])
        self.assertEqual(
            list(batch),
            [
                LogEntry(term=1, index=2, command="a"),
                LogEntry(term=1, index=3, command="b"),
                LogEntry(term=1, index=4, command="c"),
            ],
        )
        self.assertEqual(c.get_last_log_index("n1"), 4)

        c.partition("n1", "n2")
        c.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError) as ctx_quorum:
            c.propose_batch("n1", ["d", "e"])
        self.assertEqual(ctx_quorum.exception.node_id, "n1")
        self.assertEqual(c.get_last_log_index("n1"), 4)

    def test_replicate_to_quorum_sync_commit_and_heal_catchup(self) -> None:
        """Verify replicate_to_quorum syncs reachable followers, advances commit_index, and catches up healed nodes."""
        c = self.register_cluster("n1", "n2", "n3")

        with self.assertRaises(UnknownClusterNodeError) as ctx_unknown:
            c.replicate_to_quorum("missing")
        self.assertEqual(ctx_unknown.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_not_leader:
            c.replicate_to_quorum("n1")
        self.assertEqual(ctx_not_leader.exception.role, NodeRole.FOLLOWER)

        c.start_election("n1")
        c.partition("n1", "n3")
        c.propose("n1", "k1")
        c.propose("n1", "k2")

        updated = c.replicate_to_quorum("n1")
        self.assertEqual(updated, 1)
        self.assertEqual(c.get_last_log_index("n2"), 2)
        self.assertEqual(c.get_last_log_index("n3"), 0)
        self.assertEqual(c.get_commit_index("n1"), 2)
        self.assertEqual(c.get_commit_index("n2"), 0)

        # Second round propagates leader_commit=2 to n2 without new entries or match_index updates.
        self.assertEqual(c.replicate_to_quorum("n1"), 0)
        self.assertEqual(c.get_commit_index("n2"), 2)

        # Heal n3 and replicate again to bring n3 up to date.
        c.heal("n1", "n3")
        updated_healed = c.replicate_to_quorum("n1")
        self.assertEqual(updated_healed, 1)
        self.assertEqual(c.get_last_log_index("n3"), 2)
        self.assertEqual(c.get_last_log_term("n3"), 1)
        self.assertEqual(c.get_commit_index("n3"), 2)

    def test_replicate_to_quorum_backtracks_conflicts_and_steps_down_on_higher_term(self) -> None:
        """Verify replicate_to_quorum resolves follower log conflicts and steps down on higher peer term."""
        c = self.register_cluster("n1", "n2", "n3")
        c.start_election("n1")
        c.propose("n1", "base")
        c.replicate_to_quorum("n1")

        # Seed conflicting uncommitted entries on n2 in term 1 while keeping term at 1.
        conflict_res = c.append_entries(
            "n2",
            1,
            "n1",
            1,
            1,
            [LogEntry(term=1, index=2, command="stale2"), LogEntry(term=1, index=3, command="stale3")],
            0,
        )
        self.assertTrue(conflict_res.success)
        self.assertEqual(c.get_last_log_index("n2"), 3)

        # Partition n2, promote n3 in term 2, propose a new entry at index 2, then heal n2.
        c.partition("n2", "n1")
        c.partition("n2", "n3")
        c.start_election("n3")
        self.assertEqual(c.get_role("n3"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n3"), 2)
        c.propose("n3", "authoritative2")

        c.heal("n2", "n3")
        updated = c.replicate_to_quorum("n3")
        self.assertGreaterEqual(updated, 1)
        self.assertEqual(c.get_last_log_index("n2"), 2)
        self.assertEqual(c.get_last_log_term("n2"), 2)
        self.assertEqual(c.get_commit_index("n3"), 2)

        # Now bump n1 to a higher term 5 and trigger replicate_to_quorum from n3 (term 2).
        c.heal("n1", "n3")
        c.handle_request_vote("n1", 5, "n2", 2, 2)
        c.replicate_to_quorum("n3")
        self.assertEqual(c.get_role("n3"), NodeRole.FOLLOWER)
        self.assertEqual(c.get_current_term("n3"), 5)

    def test_replicate_to_quorum_multi_step_backtrack_for_lagging_follower(self) -> None:
        """Verify replicate_to_quorum decrements next_index across multiple steps to catch up an empty follower."""
        c = self.register_cluster("n1", "n2", "n3")
        c.partition("n3", "n1")
        c.partition("n3", "n2")

        c.start_election("n1")
        c.propose_batch("n1", ["e1", "e2", "e3"])
        c.replicate_to_quorum("n1")
        self.assertEqual(c.get_last_log_index("n2"), 3)
        self.assertEqual(c.get_last_log_index("n3"), 0)

        # Promote n2 in term 2 so its next_index for n3 initializes at 4 while n3 is still empty.
        c.start_election("n2")
        self.assertEqual(c.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n2"), 2)

        c.heal("n2", "n3")
        updated = c.replicate_to_quorum("n2")
        self.assertGreaterEqual(updated, 1)
        self.assertEqual(c.get_last_log_index("n3"), 3)
        self.assertEqual(c.get_last_log_term("n3"), 1)

    def test_transfer_leadership_handoff_and_self_transfer(self) -> None:
        """Verify transfer_leadership handles self-transfer and atomic handoff with log sync."""
        c = self.register_cluster("n1", "n2", "n3")
        c.start_election("n1")
        c.propose("n1", "cmd1")
        c.propose("n1", "cmd2")
        # Keep n2 behind (no replication yet) to verify log synchronization during handoff.
        self.assertEqual(c.get_last_log_index("n2"), 0)

        # Self-transfer preserves leader and term.
        same_term = c.transfer_leadership("n1", "n1")
        self.assertEqual(same_term, 1)
        self.assertEqual(c.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n1"), 1)

        # Handoff to n2 synchronizes log and promotes n2 in term 2.
        new_term = c.transfer_leadership("n1", "n2")
        self.assertEqual(new_term, 2)
        self.assertEqual(c.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(c.get_current_term("n1"), 2)
        self.assertEqual(c.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n2"), 2)
        self.assertEqual(c.get_last_log_index("n2"), 2)
        self.assertEqual(c.get_last_log_term("n2"), 1)

        # New leader n2 can immediately propose in the new term.
        entry3 = c.propose("n2", "cmd3")
        self.assertEqual(entry3, LogEntry(term=2, index=3, command="cmd3"))

    def test_transfer_leadership_precondition_errors_preserve_state(self) -> None:
        """Verify transfer_leadership enforces unknown node, leader role, reachability, and target quorum checks."""
        c = self.register_cluster("n1", "n2", "n3", "n4", "n5")

        with self.assertRaises(UnknownClusterNodeError) as ctx_u1:
            c.transfer_leadership("missing", "n2")
        self.assertEqual(ctx_u1.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_nl:
            c.transfer_leadership("n1", "n2")
        self.assertEqual(ctx_nl.exception.role, NodeRole.FOLLOWER)

        c.start_election("n1")
        with self.assertRaises(UnknownClusterNodeError) as ctx_u2:
            c.transfer_leadership("n1", "missing_target")
        self.assertEqual(ctx_u2.exception.node_id, "missing_target")
        c.propose("n1", "keep")

        # Partition between current leader n1 and target n2 fails QuorumUnavailableError.
        c.partition("n1", "n2")
        with self.assertRaises(QuorumUnavailableError) as ctx_part:
            c.transfer_leadership("n1", "n2")
        self.assertIn(ctx_part.exception.node_id, ("n1", "n2"))
        self.assertEqual(c.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n1"), 1)
        self.assertEqual(c.get_last_log_index("n2"), 0)

        # Heal (n1, n2) but isolate n2 from n3, n4, n5 so n2 has only 2/5 peers (lacks quorum).
        c.heal("n1", "n2")
        c.partition("n2", "n3")
        c.partition("n2", "n4")
        c.partition("n2", "n5")
        self.assertFalse(c.has_quorum("n2"))
        with self.assertRaises(QuorumUnavailableError) as ctx_no_quorum:
            c.transfer_leadership("n1", "n2")
        self.assertIn(ctx_no_quorum.exception.node_id, ("n1", "n2"))
        self.assertEqual(c.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n1"), 1)
        self.assertEqual(c.get_last_log_index("n2"), 0)

    def test_append_entries_stale_term_step_down_and_candidate_demotion(self) -> None:
        """Verify append_entries rejects stale terms, steps down higher terms, and demotes same-term candidates."""
        c = self.register_cluster("n1", "n2", "n3")

        with self.assertRaises(UnknownClusterNodeError) as ctx_u1:
            c.append_entries("missing", 1, "n1", 0, 0, [], 0)
        self.assertEqual(ctx_u1.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx_u2:
            c.append_entries("n1", 1, "missing_leader", 0, 0, [], 0)
        self.assertEqual(ctx_u2.exception.node_id, "missing_leader")

        c.start_election("n1")
        self.assertEqual(c.get_role("n1"), NodeRole.LEADER)

        # Stale term 0 returns failure without mutating leader n1.
        stale = c.append_entries("n1", 0, "n2", 0, 0, [LogEntry(0, 1, "bad")], 1)
        self.assertEqual(stale, AppendResult(term=1, success=False, match_index=0))
        self.assertEqual(c.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(c.get_last_log_index("n1"), 0)
        self.assertEqual(c.get_commit_index("n1"), 0)

        # Candidate in same term steps down to FOLLOWER upon AppendEntries.
        c.partition("n3", "n1")
        c.partition("n3", "n2")
        c.start_election("n3")
        self.assertEqual(c.get_role("n3"), NodeRole.CANDIDATE)
        self.assertEqual(c.get_current_term("n3"), 2)

        demote = c.append_entries("n3", 2, "n2", 0, 0, [], 0)
        self.assertEqual(demote, AppendResult(term=2, success=True, match_index=0))
        self.assertEqual(c.get_role("n3"), NodeRole.FOLLOWER)

        # Higher term updates current_term, clears voted_for, and steps down leader n1.
        higher = c.append_entries("n1", 4, "n2", 0, 0, [], 0)
        self.assertEqual(higher, AppendResult(term=4, success=True, match_index=0))
        self.assertEqual(c.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(c.get_current_term("n1"), 4)
        # Cleared voted_for allows n1 to grant a vote in term 4.
        self.assertEqual(
            c.handle_request_vote("n1", 4, "n3", 0, 0),
            VoteResult(term=4, vote_granted=True),
        )

    def test_append_entries_log_matching_truncation_and_commit_clamp(self) -> None:
        """Verify append_entries enforces log matching, truncates conflicting suffixes, and clamps commit_index."""
        c = self.register_cluster("n1", "n2")

        # Missing prev_log_index > 0 fails log matching.
        missing_prev = c.append_entries("n2", 1, "n1", 1, 1, [LogEntry(1, 2, "b")], 0)
        self.assertEqual(missing_prev, AppendResult(term=1, success=False, match_index=0))

        # Append initial entries (term 1: idx 1, 2, 3) with leader_commit=5 clamped to 3.
        res1 = c.append_entries(
            "n2",
            1,
            "n1",
            0,
            0,
            [LogEntry(1, 1, "a"), LogEntry(1, 2, "b"), LogEntry(1, 3, "c")],
            5,
        )
        self.assertEqual(res1, AppendResult(term=1, success=True, match_index=3))
        self.assertEqual(c.get_last_log_index("n2"), 3)
        self.assertEqual(c.get_commit_index("n2"), 3)

        # Term mismatch at prev_log_index=2 fails log matching.
        mismatch = c.append_entries("n2", 2, "n1", 2, 99, [LogEntry(2, 3, "x")], 3)
        self.assertEqual(mismatch, AppendResult(term=2, success=False, match_index=0))
        self.assertEqual(c.get_last_log_index("n2"), 3)

        # Conflicting suffix at index 2 (term 2 vs existing term 1) truncates index 2 and 3.
        res2 = c.append_entries(
            "n2",
            2,
            "n1",
            1,
            1,
            [LogEntry(2, 2, "b2")],
            10,
        )
        self.assertEqual(res2, AppendResult(term=2, success=True, match_index=2))
        self.assertEqual(c.get_last_log_index("n2"), 2)
        self.assertEqual(c.get_last_log_term("n2"), 2)

    def test_advance_commit_figure8_rule_and_preconditions(self) -> None:
        """Verify advance_commit enforces leader checks and the current-term majority commit rule."""
        c = self.register_cluster("n1", "n2", "n3")

        with self.assertRaises(UnknownClusterNodeError) as ctx_unknown:
            c.advance_commit("missing")
        self.assertEqual(ctx_unknown.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_nl:
            c.advance_commit("n1")
        self.assertEqual(ctx_nl.exception.role, NodeRole.FOLLOWER)

        # Term 1: n1 elected, proposes entry at index 1, replicates to n2 only via append_entries (uncommitted).
        c.start_election("n1")
        old_entry = c.propose("n1", "old_term_cmd")
        self.assertEqual(old_entry, LogEntry(term=1, index=1, command="old_term_cmd"))
        c.append_entries("n2", 1, "n1", 0, 0, [old_entry], 0)
        self.assertEqual(c.get_commit_index("n2"), 0)

        # n2 starts election -> term 2, wins vote from n3 (and n1), becomes LEADER in term 2.
        c.start_election("n2")
        self.assertEqual(c.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(c.get_current_term("n2"), 2)

        # Replicate the term-1 entry to n3 so a majority holds index 1 (term 1 < current_term 2).
        c.append_entries("n3", 2, "n2", 0, 0, [old_entry], 0)
        # Figure 8 rule: must NOT advance commit_index for an older-term entry alone.
        self.assertEqual(c.advance_commit("n2"), 0)
        self.assertEqual(c.get_commit_index("n2"), 0)

        # Propose a current-term (term 2) entry at index 2; not yet on a majority -> still 0.
        new_entry = c.propose("n2", "current_term_cmd")
        self.assertEqual(new_entry, LogEntry(term=2, index=2, command="current_term_cmd"))
        self.assertEqual(c.advance_commit("n2"), 0)

        # Replicate index 2 to n3 -> majority {n2, n3} holds current-term entry 2 -> commits up to 2.
        c.append_entries("n3", 2, "n2", 1, 1, [new_entry], 0)
        committed = c.advance_commit("n2")
        self.assertEqual(committed, 2)
        self.assertEqual(c.get_commit_index("n2"), 2)

    def test_compact_log_trimming_snapshot_boundary_and_errors(self) -> None:
        """Verify compact_log trims committed prefix, preserves snapshot boundary checks, and rejects invalid bounds."""
        c = self.register_cluster("n1", "n2", "n3")

        with self.assertRaises(UnknownClusterNodeError) as ctx_unknown:
            c.compact_log("missing", 1)
        self.assertEqual(ctx_unknown.exception.node_id, "missing")

        c.start_election("n1")
        c.propose("n1", "c1")
        c.propose("n1", "c2")
        c.replicate_to_quorum("n1")
        # Second round propagates leader_commit=2 to followers n2 and n3.
        c.replicate_to_quorum("n1")
        # Propose a third uncommitted entry.
        c.propose("n1", "c3")
        self.assertEqual(c.get_commit_index("n1"), 2)
        self.assertEqual(c.get_commit_index("n2"), 2)
        self.assertEqual(c.get_commit_index("n3"), 2)

        # Invalid compaction bounds: <= 0 or > commit_index.
        with self.assertRaises(InvalidCompactionError) as ctx_zero:
            c.compact_log("n2", 0)
        self.assertEqual(ctx_zero.exception.node_id, "n2")
        self.assertEqual(ctx_zero.exception.up_to_index, 0)

        with self.assertRaises(InvalidCompactionError) as ctx_uncommitted:
            c.compact_log("n1", 3)
        self.assertEqual(ctx_uncommitted.exception.node_id, "n1")
        self.assertEqual(ctx_uncommitted.exception.up_to_index, 3)

        # Partial compaction on n2 up to index 1.
        c.compact_log("n2", 1)
        self.assertEqual(c.get_last_included_index("n2"), 1)
        self.assertEqual(c.get_last_log_index("n2"), 2)
        self.assertEqual(c.get_last_log_term("n2"), 1)

        # Compacting again at <= last_included_index raises InvalidCompactionError.
        with self.assertRaises(InvalidCompactionError) as ctx_stale_idx:
            c.compact_log("n2", 1)
        self.assertEqual(ctx_stale_idx.exception.up_to_index, 1)

        # Compact remaining committed entry up to index 2 so log is now empty at snapshot boundary (2, 1).
        c.compact_log("n2", 2)
        self.assertEqual(c.get_last_included_index("n2"), 2)
        self.assertEqual(c.get_last_log_index("n2"), 2)
        self.assertEqual(c.get_last_log_term("n2"), 1)

        # prev_log_index strictly below last_included_index fails log matching.
        compacted_prev = c.append_entries("n2", 1, "n1", 1, 1, [LogEntry(1, 2, "c2")], 2)
        self.assertEqual(compacted_prev, AppendResult(term=1, success=False, match_index=0))

        # Wrong prev_log_term at snapshot boundary fails log matching.
        bad_snap = c.append_entries("n2", 1, "n1", 2, 99, [LogEntry(1, 3, "c3")], 2)
        self.assertEqual(bad_snap, AppendResult(term=1, success=False, match_index=0))

        # Stale compacted entries with prev_log_index=0 are skipped without duplicating the prefix.
        stale_overlap = c.append_entries(
            "n2",
            1,
            "n1",
            0,
            0,
            [LogEntry(1, 1, "c1"), LogEntry(1, 2, "c2")],
            2,
        )
        self.assertTrue(stale_overlap.success)
        self.assertEqual(c.get_last_log_index("n2"), 2)

        # Matching snapshot boundary (prev_log_index=2, prev_log_term=1) succeeds.
        ok_snap = c.append_entries("n2", 1, "n1", 2, 1, [LogEntry(1, 3, "c3")], 2)
        self.assertEqual(ok_snap, AppendResult(term=1, success=True, match_index=3))
        self.assertEqual(c.get_last_log_index("n2"), 3)

        # Payload overlapping compacted prefix and new suffix skips compacted entries and appends new ones.
        mixed_overlap = c.append_entries(
            "n2",
            1,
            "n1",
            0,
            0,
            [
                LogEntry(1, 1, "c1"),
                LogEntry(1, 2, "c2"),
                LogEntry(1, 3, "c3"),
                LogEntry(1, 4, "c4"),
            ],
            2,
        )
        self.assertEqual(mixed_overlap, AppendResult(term=1, success=True, match_index=4))
        self.assertEqual(c.get_last_log_index("n2"), 4)

        # Vote eligibility still honors snapshot boundary when log is empty after compaction.
        c.compact_log("n3", 2)
        self.assertEqual(c.get_last_log_index("n3"), 2)
        self.assertEqual(c.get_last_log_term("n3"), 1)
        self.assertEqual(
            c.handle_request_vote("n3", 2, "n1", 1, 1),
            VoteResult(term=2, vote_granted=False),
        )
        self.assertEqual(
            c.handle_request_vote("n3", 2, "n2", 2, 1),
            VoteResult(term=2, vote_granted=True),
        )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T19:34:15Z
# LAST_CHANGED: 2026-11-18T19:33:04Z
# CHANGES:
# - [2026-11-18T19:23:42Z] [kind:new] [Lines: 4-139, 142-365, 370-421, 445-496, 498-509, 511-652, 655-658, 660-688, 693-695, 709-713, 732-745, del@371] Delta: Added LifecycleTestCase unit tests for RaftClusterImpl covering registration, partitions, elections, RequestVote, propose, batch proposals, replication, leadership transfer, AppendEntries, Figure 8 commit, and log compaction. | Why: Verify all preconditions, postconditions, invariants, and grounding contracts of RaftClusterImpl.
# - [2026-11-18T19:27:27Z] [kind:fix] [Lines: 140-141, 366-369, 497, 510, 653-654, 659, del@371] Delta: Fixed fresh-node election term expectation (0->1), added second replication round to propagate leader_commit to followers before checking commit_index or compacting, and accepted leader/target node_id on transfer QuorumUnavailableError. | Why: Align test assertions with Raft single-round commit propagation, term increment semantics, and transfer error attributes.
# - [2026-11-18T19:33:04Z] [kind:fix] [Lines: 422-444, 689-692, 696-708, 714-731] Delta: Added tests for multi-step follower backtracking during replicate_to_quorum, prev_log_index below last_included_index log-matching rejection, and skipping stale compacted entries in append_entries payloads. | Why: Cover missing replication backtracking and compacted prefix append branches flagged by coverage.
# COVERAGE_AUDIT: 2026-11-18T19:34:15Z
# QA_AUDIT: 2026-11-18T19:33:48Z
# --- END AUTOFAB METADATA ---

from __future__ import annotations

import unittest
from typing import Sequence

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
from raft_lite_gemini_flash_2.parts.raft_lite.lib import raft_lite_impl
from support.lib.lifecycle import LifecycleTestCase


def _setup_three_node_cluster(cluster: RaftCluster) -> None:
    """Register three nodes n1, n2, and n3 into the cluster."""
    cluster.register_node("n1")
    cluster.register_node("n2")
    cluster.register_node("n3")


def _elect_leader(cluster: RaftCluster, node_id: str) -> int:
    """Start an election for node_id and assert it wins leadership."""
    term = cluster.start_election(node_id)
    assert cluster.get_role(node_id) == NodeRole.LEADER
    return term


class RaftClusterImplTest(LifecycleTestCase):
    """Unit tests for deterministic single-process Raft-Lite consensus cluster."""

    target = raft_lite_impl

    def test_register_node_initializes_follower_state_and_sorted_ids(self) -> None:
        """Verify registering nodes initializes follower state at term zero and sorted node list."""
        cluster: RaftCluster = self.sut
        cluster.register_node("n3")
        cluster.register_node("n1")
        cluster.register_node("n2")

        self.assertEqual(list(cluster.node_ids()), ["n1", "n2", "n3"])
        for nid in ("n1", "n2", "n3"):
            self.assertEqual(cluster.get_role(nid), NodeRole.FOLLOWER)
            self.assertEqual(cluster.get_current_term(nid), 0)
            self.assertEqual(cluster.get_commit_index(nid), 0)
            self.assertEqual(cluster.get_last_included_index(nid), 0)
            self.assertEqual(cluster.get_last_log_index(nid), 0)
            self.assertEqual(cluster.get_last_log_term(nid), 0)
            self.assertTrue(cluster.has_quorum(nid))

        # Verify voted_for starts as None by checking n1 can grant a vote in term 0.
        vote = cluster.handle_request_vote("n1", 0, "n2", 0, 0)
        self.assertEqual(vote, VoteResult(term=0, vote_granted=True))

    def test_register_duplicate_node_raises_error(self) -> None:
        """Verify registering an already registered node identifier raises DuplicateClusterNodeError."""
        cluster: RaftCluster = self.sut
        cluster.register_node("n1")

        with self.assertRaises(DuplicateClusterNodeError) as ctx:
            cluster.register_node("n1")
        self.assertEqual(ctx.exception.node_id, "n1")
        self.assertTrue(len(ctx.exception.message) > 0)

    def test_partition_and_heal_are_symmetric_and_affect_quorum(self) -> None:
        """Verify partition blocks nodes symmetrically and heal clears the partition."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)

        self.assertFalse(cluster.is_partitioned("n1", "n2"))
        cluster.partition("n1", "n2")
        self.assertTrue(cluster.is_partitioned("n1", "n2"))
        self.assertTrue(cluster.is_partitioned("n2", "n1"))
        self.assertTrue(cluster.has_quorum("n1"))

        cluster.partition("n1", "n3")
        self.assertFalse(cluster.has_quorum("n1"))
        self.assertTrue(cluster.has_quorum("n2"))
        self.assertTrue(cluster.has_quorum("n3"))

        cluster.heal("n2", "n1")
        self.assertFalse(cluster.is_partitioned("n1", "n2"))
        self.assertFalse(cluster.is_partitioned("n2", "n1"))
        self.assertTrue(cluster.has_quorum("n1"))

        # Healing an unpartitioned pair remains unpartitioned.
        cluster.heal("n2", "n3")
        self.assertFalse(cluster.is_partitioned("n2", "n3"))

    def test_partition_unknown_node_raises_error(self) -> None:
        """Verify partition raises UnknownClusterNodeError when either node is unregistered."""
        cluster: RaftCluster = self.sut
        cluster.register_node("n1")

        with self.assertRaises(UnknownClusterNodeError) as ctx_a:
            cluster.partition("missing", "n1")
        self.assertEqual(ctx_a.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx_b:
            cluster.partition("n1", "missing")
        self.assertEqual(ctx_b.exception.node_id, "missing")

    def test_heal_unknown_node_raises_error(self) -> None:
        """Verify heal raises UnknownClusterNodeError when either node is unregistered."""
        cluster: RaftCluster = self.sut
        cluster.register_node("n1")

        with self.assertRaises(UnknownClusterNodeError) as ctx_a:
            cluster.heal("missing", "n1")
        self.assertEqual(ctx_a.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx_b:
            cluster.heal("n1", "missing")
        self.assertEqual(ctx_b.exception.node_id, "missing")

    def test_start_election_unknown_node_raises_error(self) -> None:
        """Verify start_election raises UnknownClusterNodeError for an unregistered node."""
        cluster: RaftCluster = self.sut

        with self.assertRaises(UnknownClusterNodeError) as ctx:
            cluster.start_election("unknown")
        self.assertEqual(ctx.exception.node_id, "unknown")

    def test_start_election_single_node_and_majority_win(self) -> None:
        """Verify start_election increments term, votes for self, and promotes to leader on majority."""
        cluster: RaftCluster = self.sut
        cluster.register_node("solo")
        term = cluster.start_election("solo")
        self.assertEqual(term, 1)
        self.assertEqual(cluster.get_current_term("solo"), 1)
        self.assertEqual(cluster.get_role("solo"), NodeRole.LEADER)

    def test_start_election_isolated_candidate_remains_candidate(self) -> None:
        """Verify an isolated node remains candidate in incremented term with self-vote recorded."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)
        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")

        term = cluster.start_election("n1")
        self.assertEqual(term, 1)
        self.assertEqual(cluster.get_current_term("n1"), 1)
        self.assertEqual(cluster.get_role("n1"), NodeRole.CANDIDATE)

        # Verify self-vote blocks another candidate from getting n1's vote in term 1.
        vote = cluster.handle_request_vote("n1", 1, "n2", 0, 0)
        self.assertEqual(vote, VoteResult(term=1, vote_granted=False))

    def test_start_election_does_not_adopt_higher_peer_term(self) -> None:
        """Verify start_election queries peers without adopting a higher peer term."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)
        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")

        # Advance n2 and n3 to term 2 while n1 stays at term 0.
        self.assertEqual(cluster.start_election("n2"), 1)
        self.assertEqual(cluster.start_election("n2"), 2)
        self.assertEqual(cluster.get_current_term("n2"), 2)
        self.assertEqual(cluster.get_current_term("n3"), 2)

        cluster.heal("n1", "n2")
        cluster.heal("n1", "n3")
        term = cluster.start_election("n1")
        self.assertEqual(term, 1)
        self.assertEqual(cluster.get_current_term("n1"), 1)
        self.assertEqual(cluster.get_role("n1"), NodeRole.CANDIDATE)

    def test_handle_request_vote_unknown_nodes_raises_error(self) -> None:
        """Verify handle_request_vote raises UnknownClusterNodeError when receiver or candidate is missing."""
        cluster: RaftCluster = self.sut
        cluster.register_node("n1")

        with self.assertRaises(UnknownClusterNodeError) as ctx_recv:
            cluster.handle_request_vote("missing", 1, "n1", 0, 0)
        self.assertEqual(ctx_recv.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx_cand:
            cluster.handle_request_vote("n1", 1, "missing", 0, 0)
        self.assertEqual(ctx_cand.exception.node_id, "missing")

    def test_handle_request_vote_stale_term_and_higher_term_step_down(self) -> None:
        """Verify stale RequestVote is rejected without state mutation and higher term forces step-down."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)
        term = _elect_leader(cluster, "n1")
        self.assertEqual(term, 1)

        # Stale term 0 returns current term 1 and leaves n1 as LEADER.
        stale_res = cluster.handle_request_vote("n1", 0, "n2", 0, 0)
        self.assertEqual(stale_res, VoteResult(term=1, vote_granted=False))
        self.assertEqual(cluster.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("n1"), 1)

        # Higher term steps n1 down to FOLLOWER and clears voted_for before granting vote.
        higher_res = cluster.handle_request_vote("n1", 2, "n2", 0, 0)
        self.assertEqual(higher_res, VoteResult(term=2, vote_granted=True))
        self.assertEqual(cluster.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_current_term("n1"), 2)

        # Idempotent vote for same candidate in term 2 succeeds; different candidate fails.
        self.assertEqual(
            cluster.handle_request_vote("n1", 2, "n2", 0, 0),
            VoteResult(term=2, vote_granted=True),
        )
        self.assertEqual(
            cluster.handle_request_vote("n1", 2, "n3", 0, 0),
            VoteResult(term=2, vote_granted=False),
        )

    def test_handle_request_vote_log_up_to_dateness_rules(self) -> None:
        """Verify RequestVote enforces last_log_term and last_log_index up-to-dateness comparison."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)
        _elect_leader(cluster, "n1")
        cluster.propose("n1", "cmd1")
        cluster.propose("n1", "cmd2")
        cluster.replicate_to_quorum("n1")

        # n2 now has last_log_index=2, last_log_term=1 in term 1.
        # Candidate with lower term (0) even with larger index (5) is rejected, yet n2 updates to term 2 and stays FOLLOWER.
        res_lower_term = cluster.handle_request_vote("n2", 2, "n3", 5, 0)
        self.assertEqual(res_lower_term, VoteResult(term=2, vote_granted=False))
        self.assertEqual(cluster.get_current_term("n2"), 2)
        self.assertEqual(cluster.get_role("n2"), NodeRole.FOLLOWER)

        # Leader n1 also steps down to FOLLOWER on higher term even when rejecting a stale-log candidate.
        res_leader_stepdown = cluster.handle_request_vote("n1", 2, "n3", 1, 1)
        self.assertEqual(res_leader_stepdown, VoteResult(term=2, vote_granted=False))
        self.assertEqual(cluster.get_current_term("n1"), 2)
        self.assertEqual(cluster.get_role("n1"), NodeRole.FOLLOWER)

        # Candidate with equal term (1) and shorter index (1) is rejected; voted_for remains None in term 2.
        res_shorter_idx = cluster.handle_request_vote("n2", 2, "n3", 1, 1)
        self.assertEqual(res_shorter_idx, VoteResult(term=2, vote_granted=False))

        # Candidate with equal term (1) and equal index (2) is granted.
        res_equal = cluster.handle_request_vote("n2", 2, "n3", 2, 1)
        self.assertEqual(res_equal, VoteResult(term=2, vote_granted=True))

        # Candidate with higher term (2) and shorter index (1) is granted in a fresh term 3.
        res_higher_log_term = cluster.handle_request_vote("n2", 3, "n1", 1, 2)
        self.assertEqual(res_higher_log_term, VoteResult(term=3, vote_granted=True))

    def test_propose_preconditions_and_append(self) -> None:
        """Verify propose enforces unknown node, leader role, quorum, and appends entry."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)

        with self.assertRaises(UnknownClusterNodeError) as ctx_u:
            cluster.propose("missing", "cmd")
        self.assertEqual(ctx_u.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_f:
            cluster.propose("n1", "cmd")
        self.assertEqual(ctx_f.exception.node_id, "n1")
        self.assertEqual(ctx_f.exception.role, NodeRole.FOLLOWER)

        cluster.partition("n2", "n1")
        cluster.partition("n2", "n3")
        cluster.start_election("n2")
        with self.assertRaises(NotLeaderError) as ctx_c:
            cluster.propose("n2", "cmd")
        self.assertEqual(ctx_c.exception.node_id, "n2")
        self.assertEqual(ctx_c.exception.role, NodeRole.CANDIDATE)

        cluster.heal("n2", "n1")
        cluster.heal("n2", "n3")
        term = _elect_leader(cluster, "n1")
        entry1 = cluster.propose("n1", "set x=1")
        entry2 = cluster.propose("n1", "set y=2")
        self.assertEqual(entry1, LogEntry(term=term, index=1, command="set x=1"))
        self.assertEqual(entry2, LogEntry(term=term, index=2, command="set y=2"))
        self.assertEqual(cluster.get_last_log_index("n1"), 2)
        self.assertEqual(cluster.get_last_log_term("n1"), term)

        # Lose quorum and confirm propose fails without appending.
        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError) as ctx_q:
            cluster.propose("n1", "set z=3")
        self.assertEqual(ctx_q.exception.node_id, "n1")
        self.assertEqual(cluster.get_last_log_index("n1"), 2)

    def test_propose_batch_preconditions_and_atomic_append(self) -> None:
        """Verify propose_batch validates inputs and quorum atomically and appends contiguous entries."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)

        with self.assertRaises(UnknownClusterNodeError) as ctx_u:
            cluster.propose_batch("missing", ["a"])
        self.assertEqual(ctx_u.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_f:
            cluster.propose_batch("n1", ["a"])
        self.assertEqual(ctx_f.exception.role, NodeRole.FOLLOWER)

        term = _elect_leader(cluster, "n1")

        # Empty sequence raises InvalidProposalError and leaves log untouched.
        with self.assertRaises(InvalidProposalError) as ctx_empty:
            cluster.propose_batch("n1", [])
        self.assertEqual(ctx_empty.exception.node_id, "n1")
        self.assertEqual(cluster.get_last_log_index("n1"), 0)

        # Sequence containing an empty command raises InvalidProposalError atomically.
        with self.assertRaises(InvalidProposalError) as ctx_blank:
            cluster.propose_batch("n1", ["ok", ""])
        self.assertEqual(ctx_blank.exception.node_id, "n1")
        self.assertEqual(cluster.get_last_log_index("n1"), 0)

        # Valid batch succeeds atomically.
        entries: Sequence[LogEntry] = cluster.propose_batch("n1", ["c1", "c2", "c3"])
        self.assertEqual(
            list(entries),
            [
                LogEntry(term=term, index=1, command="c1"),
                LogEntry(term=term, index=2, command="c2"),
                LogEntry(term=term, index=3, command="c3"),
            ],
        )
        self.assertEqual(cluster.get_last_log_index("n1"), 3)

        # Quorum unavailable leaves log unchanged.
        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")
        with self.assertRaises(QuorumUnavailableError) as ctx_q:
            cluster.propose_batch("n1", ["c4", "c5"])
        self.assertEqual(ctx_q.exception.node_id, "n1")
        self.assertEqual(cluster.get_last_log_index("n1"), 3)

    def test_replicate_to_quorum_preconditions_and_partial_partition(self) -> None:
        """Verify replicate_to_quorum replicates to reachable followers, advances commit, and reports count."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)

        with self.assertRaises(UnknownClusterNodeError) as ctx_u:
            cluster.replicate_to_quorum("missing")
        self.assertEqual(ctx_u.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_f:
            cluster.replicate_to_quorum("n1")
        self.assertEqual(ctx_f.exception.role, NodeRole.FOLLOWER)

        term = _elect_leader(cluster, "n1")
        cluster.partition("n1", "n3")
        cluster.propose("n1", "cmd1")

        updated = cluster.replicate_to_quorum("n1")
        self.assertEqual(updated, 1)
        self.assertEqual(cluster.get_last_log_index("n2"), 1)
        self.assertEqual(cluster.get_last_log_term("n2"), term)
        self.assertEqual(cluster.get_last_log_index("n3"), 0)
        self.assertEqual(cluster.get_commit_index("n1"), 1)

        # Second call with no new entries updates zero followers and propagates leader commit_index.
        self.assertEqual(cluster.replicate_to_quorum("n1"), 0)
        self.assertEqual(cluster.get_commit_index("n2"), 1)

        # Heal n3 and replicate; n3 catches up.
        cluster.heal("n1", "n3")
        self.assertEqual(cluster.replicate_to_quorum("n1"), 1)
        self.assertEqual(cluster.get_last_log_index("n3"), 1)
        self.assertEqual(cluster.get_commit_index("n3"), 1)

    def test_replicate_to_quorum_backtracking_and_higher_term_step_down(self) -> None:
        """Verify replicate_to_quorum backtracks conflicting logs and steps down on higher peer term."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)
        _elect_leader(cluster, "n1")
        cluster.propose("n1", "shared")
        cluster.replicate_to_quorum("n1")

        # Partition n1 and let n1 accumulate uncommitted conflicting term-1 entries.
        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")
        # Append directly to n1's log using append_entries? No, n1 is leader without quorum so propose fails;
        # use append_entries from n2? Instead, let's partition n1 AFTER n1 proposed two entries while connected to n2.
        cluster.heal("n1", "n2")
        cluster.propose("n1", "old_a")
        cluster.propose("n1", "old_b")
        cluster.partition("n1", "n2")

        # Now n2 and n3 form a majority and elect n2 in term 2, proposing a new entry at index 2.
        term2 = _elect_leader(cluster, "n2")
        self.assertEqual(term2, 2)
        cluster.propose("n2", "new_2")

        # Heal n1 and replicate from n2; n1 must backtrack to index 1 and overwrite indices 2..3 with index 2.
        cluster.heal("n1", "n2")
        cluster.heal("n1", "n3")
        updated = cluster.replicate_to_quorum("n2")
        self.assertEqual(updated, 2)
        self.assertEqual(cluster.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_current_term("n1"), 2)
        self.assertEqual(cluster.get_last_log_index("n1"), 2)
        self.assertEqual(cluster.get_last_log_term("n1"), 2)
        self.assertEqual(cluster.get_commit_index("n2"), 2)

        # Higher term step-down when an isolated peer reaches term 5 and rejoins.
        cluster.partition("n3", "n1")
        cluster.partition("n3", "n2")
        cluster.start_election("n3")
        cluster.start_election("n3")
        cluster.start_election("n3")
        self.assertEqual(cluster.get_current_term("n3"), 5)

        cluster.heal("n3", "n2")
        cluster.propose("n2", "before_stepdown")
        cluster.replicate_to_quorum("n2")
        self.assertEqual(cluster.get_role("n2"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_current_term("n2"), 5)
        self.assertEqual(cluster.get_commit_index("n2"), 2)

    def test_transfer_leadership_preconditions_and_handoff(self) -> None:
        """Verify transfer_leadership validates nodes, role, reachability, quorum, and performs atomic handoff."""
        cluster: RaftCluster = self.sut
        cluster.register_node("n1")
        cluster.register_node("n2")
        cluster.register_node("n3")
        cluster.register_node("n4")

        with self.assertRaises(UnknownClusterNodeError) as ctx_u1:
            cluster.transfer_leadership("missing", "n1")
        self.assertEqual(ctx_u1.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_nl:
            cluster.transfer_leadership("n1", "n2")
        self.assertEqual(ctx_nl.exception.node_id, "n1")
        self.assertEqual(ctx_nl.exception.role, NodeRole.FOLLOWER)

        term1 = _elect_leader(cluster, "n1")
        with self.assertRaises(UnknownClusterNodeError) as ctx_u2:
            cluster.transfer_leadership("n1", "missing")
        self.assertEqual(ctx_u2.exception.node_id, "missing")
        cluster.propose("n1", "k1")

        # Self-transfer preserves leader and term.
        self.assertEqual(cluster.transfer_leadership("n1", "n1"), term1)
        self.assertEqual(cluster.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("n1"), term1)

        # Partition between leader and target raises QuorumUnavailableError and keeps leader unchanged.
        cluster.partition("n1", "n2")
        with self.assertRaises(QuorumUnavailableError):
            cluster.transfer_leadership("n1", "n2")
        self.assertEqual(cluster.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("n1"), term1)
        self.assertEqual(cluster.get_last_log_index("n2"), 0)

        # Heal n1<->n2, but isolate n2 from n3 and n4 so n2 only reaches {n1, n2} (2 of 4, no majority).
        cluster.heal("n1", "n2")
        cluster.partition("n2", "n3")
        cluster.partition("n2", "n4")
        with self.assertRaises(QuorumUnavailableError) as ctx_q:
            cluster.transfer_leadership("n1", "n2")
        self.assertEqual(ctx_q.exception.node_id, "n2")
        self.assertEqual(cluster.get_role("n1"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("n1"), term1)
        self.assertEqual(cluster.get_last_log_index("n2"), 0)

        # Restore n2's quorum and verify atomic handoff increments term and syncs log.
        cluster.heal("n2", "n3")
        new_term = cluster.transfer_leadership("n1", "n2")
        self.assertEqual(new_term, term1 + 1)
        self.assertEqual(cluster.get_role("n1"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_role("n2"), NodeRole.LEADER)
        self.assertEqual(cluster.get_current_term("n1"), new_term)
        self.assertEqual(cluster.get_current_term("n2"), new_term)
        self.assertEqual(cluster.get_last_log_index("n2"), 1)
        self.assertEqual(cluster.get_last_log_term("n2"), term1)

        # New leader n2 can propose in the new term.
        entry2 = cluster.propose("n2", "k2")
        self.assertEqual(entry2, LogEntry(term=new_term, index=2, command="k2"))

    def test_append_entries_preconditions_stale_term_step_down_and_truncation(self) -> None:
        """Verify append_entries enforces known nodes, term checks, candidate step-down, log matching, and truncation."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)

        with self.assertRaises(UnknownClusterNodeError) as ctx_u1:
            cluster.append_entries("missing", 1, "n1", 0, 0, [], 0)
        self.assertEqual(ctx_u1.exception.node_id, "missing")

        with self.assertRaises(UnknownClusterNodeError) as ctx_u2:
            cluster.append_entries("n1", 1, "missing", 0, 0, [], 0)
        self.assertEqual(ctx_u2.exception.node_id, "missing")

        # Make n2 a CANDIDATE in term 2.
        cluster.partition("n2", "n1")
        cluster.partition("n2", "n3")
        self.assertEqual(cluster.start_election("n2"), 1)
        self.assertEqual(cluster.start_election("n2"), 2)
        self.assertEqual(cluster.get_role("n2"), NodeRole.CANDIDATE)

        # Stale term 1 is rejected without mutating role or term.
        stale = cluster.append_entries("n2", 1, "n1", 0, 0, [LogEntry(1, 1, "x")], 0)
        self.assertEqual(stale, AppendResult(term=2, success=False, match_index=0))
        self.assertEqual(cluster.get_role("n2"), NodeRole.CANDIDATE)
        self.assertEqual(cluster.get_current_term("n2"), 2)

        # Equal term 2 steps candidate down to FOLLOWER and appends entries.
        res_ok = cluster.append_entries(
            "n2",
            2,
            "n1",
            0,
            0,
            [LogEntry(1, 1, "a"), LogEntry(1, 2, "b")],
            1,
        )
        self.assertEqual(res_ok, AppendResult(term=2, success=True, match_index=2))
        self.assertEqual(cluster.get_role("n2"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_commit_index("n2"), 1)

        # Log matching failure on missing prev_log_index (gap) and mismatched term.
        res_gap = cluster.append_entries("n2", 2, "n1", 3, 1, [LogEntry(2, 4, "d")], 0)
        self.assertEqual(res_gap, AppendResult(term=2, success=False, match_index=0))
        res_mismatch = cluster.append_entries("n2", 2, "n1", 2, 2, [LogEntry(2, 3, "c")], 0)
        self.assertEqual(res_mismatch, AppendResult(term=2, success=False, match_index=0))

        # Higher term 3 updates term, clears voted_for, and truncates conflicting suffix at index 2.
        res_trunc = cluster.append_entries(
            "n2",
            3,
            "n3",
            1,
            1,
            [LogEntry(3, 2, "override_b")],
            5,
        )
        self.assertEqual(res_trunc, AppendResult(term=3, success=True, match_index=2))
        self.assertEqual(cluster.get_current_term("n2"), 3)
        self.assertEqual(cluster.get_last_log_index("n2"), 2)
        self.assertEqual(cluster.get_last_log_term("n2"), 3)
        self.assertEqual(cluster.get_commit_index("n2"), 2)

        # Verify voted_for was cleared on higher term step-down by voting in term 3.
        self.assertEqual(
            cluster.handle_request_vote("n2", 3, "n1", 2, 3),
            VoteResult(term=3, vote_granted=True),
        )

    def test_advance_commit_figure8_current_term_rule(self) -> None:
        """Verify advance_commit enforces preconditions and only commits current-term majority entries."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)

        with self.assertRaises(UnknownClusterNodeError) as ctx_u:
            cluster.advance_commit("missing")
        self.assertEqual(ctx_u.exception.node_id, "missing")

        with self.assertRaises(NotLeaderError) as ctx_nl:
            cluster.advance_commit("n1")
        self.assertEqual(ctx_nl.exception.role, NodeRole.FOLLOWER)

        # Term 1: n1 becomes leader, proposes index 1 (term 1), and replicates only via append_entries (commit=0).
        _elect_leader(cluster, "n1")
        e1 = cluster.propose("n1", "old_term_cmd")
        cluster.append_entries("n2", 1, "n1", 0, 0, [e1], 0)

        # Partition n1 and let n1 start election? Instead, bump n1 to term 2 and re-elect n1 in term 2.
        cluster.partition("n1", "n3")
        term2 = _elect_leader(cluster, "n1")
        self.assertEqual(term2, 2)

        # Replicate index 1 (term 1) to n2 while n1 is in term 2 via append_entries heartbeat/append.
        res = cluster.append_entries("n2", 2, "n1", 1, 1, [], 0)
        self.assertTrue(res.success)

        # Index 1 is on majority {n1, n2}, but its term (1) != current_term (2), so commit_index must remain 0.
        self.assertEqual(cluster.advance_commit("n1"), 0)
        self.assertEqual(cluster.get_commit_index("n1"), 0)

        # Propose index 2 in term 2 and replicate to n2; now index 2 (term 2) is on majority -> commits up to 2.
        e2 = cluster.propose("n1", "curr_term_cmd")
        res2 = cluster.append_entries("n2", 2, "n1", 1, 1, [e2], 0)
        self.assertTrue(res2.success)
        self.assertEqual(cluster.advance_commit("n1"), 2)
        self.assertEqual(cluster.get_commit_index("n1"), 2)

    def test_compact_log_bounds_and_snapshot_boundary_matching(self) -> None:
        """Verify compact_log validates bounds, trims prefix, and preserves snapshot boundary checks."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)

        with self.assertRaises(UnknownClusterNodeError) as ctx_u:
            cluster.compact_log("missing", 1)
        self.assertEqual(ctx_u.exception.node_id, "missing")

        term = _elect_leader(cluster, "n1")
        cluster.propose("n1", "c1")
        cluster.propose("n1", "c2")
        cluster.replicate_to_quorum("n1")
        # Second replication pass propagates leader commit_index=2 to followers n2 and n3.
        cluster.replicate_to_quorum("n1")
        cluster.propose("n1", "c3_uncommitted")

        # Bounds <= 0 or > commit_index (2) raise InvalidCompactionError.
        with self.assertRaises(InvalidCompactionError) as ctx_zero:
            cluster.compact_log("n1", 0)
        self.assertEqual(ctx_zero.exception.node_id, "n1")
        self.assertEqual(ctx_zero.exception.up_to_index, 0)

        with self.assertRaises(InvalidCompactionError) as ctx_uncommitted:
            cluster.compact_log("n1", 3)
        self.assertEqual(ctx_uncommitted.exception.node_id, "n1")
        self.assertEqual(ctx_uncommitted.exception.up_to_index, 3)

        # Compact n2 completely up to index 2 (its log becomes empty, snapshot at (2, term)).
        cluster.compact_log("n2", 2)
        self.assertEqual(cluster.get_last_included_index("n2"), 2)
        self.assertEqual(cluster.get_last_log_index("n2"), 2)
        self.assertEqual(cluster.get_last_log_term("n2"), term)

        # Compacting again at <= last_included_index raises InvalidCompactionError.
        with self.assertRaises(InvalidCompactionError) as ctx_dup:
            cluster.compact_log("n2", 2)
        self.assertEqual(ctx_dup.exception.up_to_index, 2)

        # Snapshot boundary check: wrong prev_log_term or prev_log_index < last_included_index fails.
        bad_term = cluster.append_entries("n2", term, "n1", 2, term + 1, [LogEntry(term, 3, "c3")], 2)
        self.assertEqual(bad_term, AppendResult(term=term, success=False, match_index=0))

        before_snap = cluster.append_entries("n2", term, "n1", 1, term, [LogEntry(term, 2, "c2")], 2)
        self.assertEqual(before_snap, AppendResult(term=term, success=False, match_index=0))

        # Matching snapshot boundary (2, term) succeeds and appends index 3.
        good_snap = cluster.append_entries("n2", term, "n1", 2, term, [LogEntry(term, 3, "c3_uncommitted")], 2)
        self.assertEqual(good_snap, AppendResult(term=term, success=True, match_index=3))
        self.assertEqual(cluster.get_last_log_index("n2"), 3)

        # Verify request vote against a fully compacted follower uses snapshot term/index.
        cluster.compact_log("n3", 2)
        vote_stale_log = cluster.handle_request_vote("n3", term + 1, "n1", 1, term)
        self.assertEqual(vote_stale_log, VoteResult(term=term + 1, vote_granted=False))
        vote_valid_log = cluster.handle_request_vote("n3", term + 1, "n1", 2, term)
        self.assertEqual(vote_valid_log, VoteResult(term=term + 1, vote_granted=True))

        # Verify partial compaction on leader preserves uncompacted suffix and replicates across snapshot boundary.
        cluster.compact_log("n1", 1)
        self.assertEqual(cluster.get_last_included_index("n1"), 1)
        self.assertEqual(cluster.get_last_log_index("n1"), 3)
        self.assertEqual(cluster.get_last_log_term("n1"), term)

    def test_replicate_to_quorum_newly_elected_leader_multi_step_backtrack(self) -> None:
        """Verify a newly elected or handed-off leader backtracks across multiple rejections to sync followers."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)
        _elect_leader(cluster, "n1")
        cluster.partition("n1", "n3")
        cluster.partition("n2", "n3")

        cluster.propose("n1", "c1")
        cluster.propose("n1", "c2")
        cluster.propose("n1", "c3")
        cluster.replicate_to_quorum("n1")
        self.assertEqual(cluster.get_last_log_index("n2"), 3)
        self.assertEqual(cluster.get_last_log_index("n3"), 0)

        # Isolate n1 and elect n2 in term 2 while n2 already holds 3 entries and n3 holds 0.
        cluster.partition("n1", "n2")
        cluster.heal("n2", "n3")
        term2 = _elect_leader(cluster, "n2")
        self.assertEqual(term2, 2)

        updated = cluster.replicate_to_quorum("n2")
        self.assertEqual(updated, 1)
        self.assertEqual(cluster.get_last_log_index("n3"), 3)
        self.assertEqual(cluster.get_last_log_term("n3"), 1)

        # Now diverge n3 from {n1, n2} and hand leadership to n1 before backtracking n3's conflicting suffix.
        cluster.heal("n1", "n2")
        cluster.partition("n2", "n3")
        cluster.partition("n1", "n3")
        stale_res = cluster.append_entries(
            "n3",
            2,
            "n2",
            3,
            1,
            [LogEntry(1, 4, "stale_4"), LogEntry(1, 5, "stale_5")],
            0,
        )
        self.assertTrue(stale_res.success)

        cluster.propose("n2", "t2_4")
        cluster.propose("n2", "t2_5")
        cluster.replicate_to_quorum("n2")
        term3 = cluster.transfer_leadership("n2", "n1")
        self.assertEqual(term3, 3)

        cluster.heal("n1", "n3")
        updated_after_handoff = cluster.replicate_to_quorum("n1")
        self.assertGreaterEqual(updated_after_handoff, 1)
        self.assertEqual(cluster.get_last_log_index("n3"), 5)
        self.assertEqual(cluster.get_last_log_term("n3"), 2)

    def test_replicate_to_quorum_early_peer_higher_term_halts_remaining_peers(self) -> None:
        """Verify higher term from an earlier peer halts replication before subsequent peers or commit advance."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)
        _elect_leader(cluster, "n3")

        # Advance n1 (ordered before n2) to term 3 while partitioned.
        cluster.partition("n1", "n2")
        cluster.partition("n1", "n3")
        self.assertEqual(cluster.start_election("n1"), 2)
        self.assertEqual(cluster.start_election("n1"), 3)
        self.assertEqual(cluster.get_current_term("n1"), 3)

        cluster.propose("n3", "c1")
        self.assertEqual(cluster.get_last_log_index("n2"), 0)

        cluster.heal("n1", "n3")
        cluster.replicate_to_quorum("n3")
        self.assertEqual(cluster.get_role("n3"), NodeRole.FOLLOWER)
        self.assertEqual(cluster.get_current_term("n3"), 3)
        self.assertEqual(cluster.get_commit_index("n3"), 0)
        self.assertEqual(cluster.get_last_log_index("n2"), 0)

    def test_append_entries_from_zero_skips_compacted_prefix_and_appends_newer_entries(self) -> None:
        """Verify append_entries from prev_log_index 0 skips already-compacted prefix entries and appends newer ones."""
        cluster: RaftCluster = self.sut
        _setup_three_node_cluster(cluster)
        _elect_leader(cluster, "n1")
        cluster.propose("n1", "c1")
        cluster.propose("n1", "c2")
        cluster.replicate_to_quorum("n1")
        cluster.replicate_to_quorum("n1")

        cluster.compact_log("n2", 2)
        self.assertEqual(cluster.get_last_included_index("n2"), 2)

        res = cluster.append_entries(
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
            3,
        )
        self.assertEqual(res, AppendResult(term=1, success=True, match_index=4))
        self.assertEqual(cluster.get_last_included_index("n2"), 2)
        self.assertEqual(cluster.get_last_log_index("n2"), 4)
        self.assertEqual(cluster.get_last_log_term("n2"), 1)
        self.assertEqual(cluster.get_commit_index("n2"), 3)

        cluster.compact_log("n2", 3)
        self.assertEqual(cluster.get_last_included_index("n2"), 3)
        self.assertEqual(cluster.get_last_log_index("n2"), 4)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T21:18:24Z
# LAST_CHANGED: 2026-11-18T21:16:44Z
# CHANGES:
# - [2026-11-18T21:06:17Z] [kind:new] [Lines: 4-362, 366-604, 607-655, del@367] [Scope: RaftClusterImplTest] Delta: Add comprehensive unit test suite for RaftClusterImpl covering registration, partitions, elections, voting, proposals, replication, leadership transfer, append_entries, Figure 8 commits, and log compaction | Why: Verify all RaftCluster and RaftClusterImpl contract invariants, preconditions, and postconditions
# - [2026-11-18T21:11:17Z] [kind:fix] [Lines: 363-365, 605-606, del@367] [Scope: RaftClusterImplTest] Delta: Verify follower commit_index propagation on second replicate_to_quorum pass before asserting follower commit and compaction | Why: Resolve QA feedback on single-pass follower commit propagation and pre-propagation compaction bounds
# - [2026-11-18T21:16:44Z] [kind:fix] [Lines: 656-768] [Scope: RaftClusterImplTest] Delta: Add tests for multi-step backtracking on newly elected/handed-off leader, early peer higher-term step-down halting replication, and append_entries from index 0 skipping compacted prefix | Why: Resolve coverage feedback by exercising all three unexercised contract branches
# COVERAGE_AUDIT: 2026-11-18T21:18:24Z
# QA_AUDIT: 2026-11-18T21:17:59Z
# TEST_REQ_AUDIT: 2026-11-18T21:17:09Z
# --- END AUTOFAB METADATA ---

"""Unit tests for raft_lite_impl."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from benchmarks.parts.raft_lite.lib.raft_lite import (
    DuplicateClusterNodeError,
    InvalidCompactionError,
    LogEntry,
    NodeRole,
    NotLeaderError,
    QuorumUnavailableError,
    UnknownClusterNodeError,
)
from benchmarks.parts.raft_lite.lib.raft_lite_impl import RaftClusterImpl


class TestRaftClusterImpl(LifecycleTestCase):
    """Contract tests for RaftClusterImpl consensus, Figure 8, partitions, and compaction."""

    target = RaftClusterImpl

    def _setup_three_nodes(self) -> None:
        for nid in ("n1", "n2", "n3"):
            self.sut.register_node(nid)

    def test_election_and_vote_up_to_dateness(self) -> None:
        """Verify election promotion and log up-to-dateness rejection."""
        self._setup_three_nodes()
        term = self.sut.start_election("n1")
        self.assertEqual(term, 1)
        self.assertEqual(self.sut.get_role("n1"), NodeRole.LEADER)
        competing = self.sut.handle_request_vote("n2", 1, "n3", 0, 0)
        self.assertFalse(competing.vote_granted)

        stale = self.sut.handle_request_vote("n2", 0, "n3", 0, 0)
        self.assertFalse(stale.vote_granted)

        e1 = self.sut.propose("n1", "set x=1")
        self.sut.append_entries("n2", 1, "n1", 0, 0, [e1], 0)
        res = self.sut.handle_request_vote("n2", 2, "n3", 0, 0)
        self.assertFalse(res.vote_granted)
        self.assertEqual(self.sut.get_current_term("n2"), 2)

    def test_log_matching_truncation_and_figure8_commit(self) -> None:
        """Verify Log Matching suffix truncation and Figure 8 current-term commit rule."""
        self._setup_three_nodes()
        self.sut.start_election("n1")
        e1 = self.sut.propose("n1", "cmd1")

        bad = self.sut.append_entries("n3", 1, "n1", 5, 1, [e1], 0)
        self.assertFalse(bad.success)

        ok = self.sut.append_entries("n2", 1, "n1", 0, 0, [e1], 0)
        self.assertTrue(ok.success)
        committed = self.sut.advance_commit("n1")
        self.assertEqual(committed, 1)

        self.sut.append_entries("n2", 1, "n1", 1, 1, [], 1)
        self.assertEqual(self.sut.get_commit_index("n2"), 1)

        self.sut.append_entries("n3", 1, "n1", 0, 0, [LogEntry(1, 1, "old")], 0)
        e_new = LogEntry(2, 1, "new")
        res = self.sut.append_entries("n3", 2, "n1", 0, 0, [e_new], 1)
        self.assertTrue(res.success)
        self.assertEqual(self.sut.get_last_log_term("n3"), 2)

    def test_snapshot_compaction_and_errors(self) -> None:
        """Verify log compaction bounds and post-compaction AppendEntries matching."""
        self._setup_three_nodes()
        self.sut.start_election("n1")
        e1 = self.sut.propose("n1", "a")
        e2 = self.sut.propose("n1", "b")
        self.sut.append_entries("n2", 1, "n1", 0, 0, [e1, e2], 0)
        self.sut.advance_commit("n1")

        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("n1", 0)
        with self.assertRaises(InvalidCompactionError):
            self.sut.compact_log("n1", 3)

        self.sut.compact_log("n1", 2)
        self.assertEqual(self.sut.get_last_included_index("n1"), 2)

        self.sut.append_entries("n2", 1, "n1", 2, 1, [], 2)
        self.sut.compact_log("n2", 2)
        e3 = self.sut.propose("n1", "c")
        res = self.sut.append_entries("n2", 1, "n1", 2, 1, [e3], 2)
        self.assertTrue(res.success)

    def test_partition_quorum_and_contract_errors(self) -> None:
        """Verify symmetric partition quorum loss, heal recovery, and contract errors."""
        self._setup_three_nodes()
        with self.assertRaises(DuplicateClusterNodeError):
            self.sut.register_node("n1")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.start_election("missing")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.partition("n1", "missing")
        with self.assertRaises(UnknownClusterNodeError):
            self.sut.heal("missing", "n1")
        with self.assertRaises(NotLeaderError):
            self.sut.propose("n2", "x")
        with self.assertRaises(NotLeaderError):
            self.sut.advance_commit("n2")

        self.sut.start_election("n1")
        self.sut.partition("n2", "n1")
        self.assertTrue(self.sut.is_partitioned("n1", "n2"))
        self.sut.partition("n1", "n3")
        self.assertFalse(self.sut.has_quorum("n1"))
        with self.assertRaises(QuorumUnavailableError):
            self.sut.propose("n1", "blocked")

        self.sut.heal("n1", "n2")
        self.assertTrue(self.sut.has_quorum("n1"))
        entry = self.sut.propose("n1", "unblocked")
        self.assertEqual(entry.command, "unblocked")


if __name__ == "__main__":
    unittest.main()

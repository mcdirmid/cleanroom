"""Unit tests for mesh_sync_impl."""

import unittest

from support.lib.lifecycle import LifecycleTestCase
from benchmarks.parts.mesh_sync.lib.mesh_sync import (
    BatchMutation,
    CrdtCluster,
    DuplicateReplicaError,
    InvalidBatchError,
    InvalidKeyError,
    InvalidWatermarkError,
    SyncDelta,
    SyncStatus,
    UnknownReplicaError,
)
from benchmarks.parts.mesh_sync.lib.mesh_sync_impl import CrdtClusterImpl


class CrdtClusterImplTest(LifecycleTestCase):
    """Golden-master unit tests for CrdtClusterImpl."""

    target = CrdtClusterImpl
    sut: CrdtCluster

    def test_register_and_duplicate_error(self) -> None:
        self.sut.register_replica("r1")
        self.assertEqual(tuple(self.sut.replica_ids()), ("r1",))
        self.assertEqual(self.sut.pending_delta_count("r1"), 0)
        self.assertEqual(self.sut.tombstone_count("r1"), 0)
        self.assertEqual(self.sut.causal_seq("r1", "r1"), 0)
        self.assertTrue(bool(self.sut.merkle_root("r1")))
        with self.assertRaises(DuplicateReplicaError):
            self.sut.register_replica("r1")

    def test_put_delete_and_precondition_errors(self) -> None:
        self.sut.register_replica("r1")
        with self.assertRaises(UnknownReplicaError):
            self.sut.put("missing", "k", "v")
        with self.assertRaises(InvalidKeyError):
            self.sut.put("r1", "", "v")
        with self.assertRaises(UnknownReplicaError):
            self.sut.delete("missing", "k")
        with self.assertRaises(InvalidKeyError):
            self.sut.delete("r1", "")

        d1 = self.sut.put("r1", "k1", "v1")
        self.assertEqual(d1.seq, 1)
        self.assertEqual(self.sut.get("r1", "k1"), "v1")
        self.assertEqual(self.sut.causal_seq("r1", "r1"), 1)

        d2 = self.sut.delete("r1", "k1")
        self.assertTrue(d2.tombstone)
        self.assertIsNone(self.sut.get("r1", "k1"))
        self.assertEqual(self.sut.tombstone_count("r1"), 1)

    def test_apply_batch_atomic_rollback(self) -> None:
        self.sut.register_replica("r1")
        root_before = self.sut.merkle_root("r1")
        with self.assertRaises(UnknownReplicaError):
            self.sut.apply_batch("missing", [BatchMutation("a", "1")])
        with self.assertRaises(InvalidBatchError):
            self.sut.apply_batch("r1", [])
        with self.assertRaises(InvalidBatchError):
            self.sut.apply_batch("r1", [BatchMutation("a", "1"), BatchMutation("a", "2")])
        with self.assertRaises(InvalidKeyError):
            self.sut.apply_batch("r1", [BatchMutation("a", "1"), BatchMutation("", "2")])

        self.assertIsNone(self.sut.get("r1", "a"))
        self.assertEqual(self.sut.causal_seq("r1", "r1"), 0)
        self.assertEqual(self.sut.merkle_root("r1"), root_before)

        deltas = self.sut.apply_batch("r1", [BatchMutation("a", "1"), BatchMutation("b", None)])
        self.assertEqual(len(deltas), 2)
        self.assertEqual(self.sut.get("r1", "a"), "1")
        self.assertEqual(self.sut.tombstone_count("r1"), 1)
        self.assertEqual(self.sut.causal_seq("r1", "r1"), 2)

    def test_deliver_delta_causal_barrier_and_drain(self) -> None:
        self.sut.register_replica("r1")
        self.sut.register_replica("r2")
        with self.assertRaises(UnknownReplicaError):
            self.sut.deliver_delta("missing", SyncDelta("r1", 1, (), "k", "v", False))

        d1 = self.sut.put("r1", "k1", "v1")
        d2 = self.sut.put("r1", "k2", "v2")

        self.assertEqual(self.sut.deliver_delta("r2", d2), SyncStatus.BUFFERED)
        self.assertEqual(self.sut.pending_delta_count("r2"), 1)
        self.assertIsNone(self.sut.get("r2", "k2"))

        self.assertEqual(self.sut.deliver_delta("r2", d1), SyncStatus.APPLIED)
        self.assertEqual(self.sut.pending_delta_count("r2"), 0)
        self.assertEqual(self.sut.get("r2", "k1"), "v1")
        self.assertEqual(self.sut.get("r2", "k2"), "v2")
        self.assertEqual(self.sut.merkle_root("r1"), self.sut.merkle_root("r2"))
        self.assertEqual(self.sut.deliver_delta("r2", d1), SyncStatus.IGNORED)

    def test_sync_pair_and_tombstone_gc_no_resurrection(self) -> None:
        self.sut.register_replica("r1")
        self.sut.register_replica("r2")
        with self.assertRaises(UnknownReplicaError):
            self.sut.sync_pair("missing", "r2")
        with self.assertRaises(UnknownReplicaError):
            self.sut.sync_pair("r1", "missing")
        with self.assertRaises(UnknownReplicaError):
            self.sut.compact_tombstones("missing", [])

        same = self.sut.sync_pair("r1", "r1")
        self.assertEqual(same.applied, 0)

        d_put = self.sut.put("r1", "k", "v1")
        self.sut.delete("r1", "k")
        summary = self.sut.sync_pair("r1", "r2")
        self.assertEqual(summary.applied, 2)
        self.assertEqual(self.sut.merkle_root("r1"), self.sut.merkle_root("r2"))

        with self.assertRaises(InvalidWatermarkError):
            self.sut.compact_tombstones("r1", [("r1", -1)])
        with self.assertRaises(InvalidWatermarkError):
            self.sut.compact_tombstones("r1", [("r1", 99)])

        pruned = self.sut.compact_tombstones("r1", [("r1", 2)])
        self.assertEqual(pruned, 1)
        self.assertEqual(self.sut.tombstone_count("r1"), 0)

        with self.assertRaises(InvalidWatermarkError):
            self.sut.compact_tombstones("r1", [("r1", 1)])

        # Late redelivery of put must not resurrect the compacted key
        self.assertEqual(self.sut.deliver_delta("r1", d_put), SyncStatus.IGNORED)
        self.assertIsNone(self.sut.get("r1", "k"))

        # Concurrent conflict convergence
        self.sut.compact_tombstones("r2", [("r1", 2)])
        self.sut.put("r1", "shared", "from_r1")
        self.sut.put("r2", "shared", "from_r2")
        self.sut.sync_pair("r1", "r2")
        self.sut.sync_pair("r2", "r1")
        self.assertEqual(self.sut.get("r1", "shared"), self.sut.get("r2", "shared"))
        self.assertEqual(self.sut.merkle_root("r1"), self.sut.merkle_root("r2"))


if __name__ == "__main__":
    unittest.main()

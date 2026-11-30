"""Unit tests for mesh_sync_impl verifying CrdtCluster behavioral contracts."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from mesh_sync_gemini_flash_2.parts.mesh_sync.lib import mesh_sync_impl
from mesh_sync_gemini_flash_2.parts.mesh_sync.lib.mesh_sync import (
    BatchMutation,
    CrdtCluster,
    DuplicateReplicaError,
    InvalidBatchError,
    InvalidKeyError,
    InvalidWatermarkError,
    SyncStatus,
    UnknownReplicaError,
)


class MeshSyncImplTest(LifecycleTestCase):
    """Contract unit tests for the in-memory CRDT cluster singleton."""

    target = mesh_sync_impl

    def _cluster(self) -> CrdtCluster:
        return self.get_singleton(CrdtCluster)

    def test_register_replica_initial_state_and_sorted_ids(self) -> None:
        """Verify replica registration initializes empty state and sorted replica list."""
        cluster = self._cluster()
        self.assertIsNotNone(self.sut)
        self.assertEqual(list(cluster.replica_ids()), [])

        cluster.register_replica("node-c")
        cluster.register_replica("node-a")
        cluster.register_replica("node-b")

        self.assertEqual(list(cluster.replica_ids()), ["node-a", "node-b", "node-c"])
        for rid in ("node-a", "node-b", "node-c"):
            self.assertEqual(cluster.pending_delta_count(rid), 0)
            self.assertEqual(cluster.tombstone_count(rid), 0)
            self.assertEqual(cluster.causal_seq(rid, rid), 0)
            self.assertIsNone(cluster.get(rid, "missing"))

        root_a = cluster.merkle_root("node-a")
        root_b = cluster.merkle_root("node-b")
        self.assertIsInstance(root_a, str)
        self.assertGreater(len(root_a), 0)
        self.assertEqual(root_a, root_b)

    def test_register_duplicate_replica_raises_error(self) -> None:
        """Verify registering an already registered replica raises DuplicateReplicaError."""
        cluster = self._cluster()
        cluster.register_replica("node-a")

        with self.assertRaises(DuplicateReplicaError) as ctx:
            cluster.register_replica("node-a")
        self.assertEqual(ctx.exception.replica_id, "node-a")

    def test_put_updates_value_causal_seq_merkle_root_and_delta(self) -> None:
        """Verify put advances causal sequence, sets key value, updates Merkle root, and emits SyncDelta."""
        cluster = self._cluster()
        cluster.register_replica("node-a")
        empty_root = cluster.merkle_root("node-a")

        d1 = cluster.put("node-a", "alpha", "one")
        self.assertEqual(d1.origin, "node-a")
        self.assertEqual(d1.seq, 1)
        self.assertEqual(d1.key, "alpha")
        self.assertEqual(d1.value, "one")
        self.assertFalse(d1.tombstone)
        self.assertEqual(cluster.get("node-a", "alpha"), "one")
        self.assertEqual(cluster.causal_seq("node-a", "node-a"), 1)
        root_after_put1 = cluster.merkle_root("node-a")
        self.assertNotEqual(root_after_put1, empty_root)

        d2 = cluster.put("node-a", "alpha", "two")
        self.assertEqual(d2.seq, 2)
        self.assertIn(("node-a", 1), d2.deps)
        self.assertEqual(cluster.get("node-a", "alpha"), "two")
        self.assertEqual(cluster.causal_seq("node-a", "node-a"), 2)
        self.assertNotEqual(cluster.merkle_root("node-a"), root_after_put1)

    def test_put_unknown_replica_and_empty_key_raise_errors(self) -> None:
        """Verify put rejects unregistered replicas and empty keys with contracted errors."""
        cluster = self._cluster()
        cluster.register_replica("node-a")

        with self.assertRaises(UnknownReplicaError) as unknown_ctx:
            cluster.put("ghost", "k1", "v1")
        self.assertEqual(unknown_ctx.exception.replica_id, "ghost")

        with self.assertRaises(InvalidKeyError) as key_ctx:
            cluster.put("node-a", "", "v1")
        self.assertEqual(key_ctx.exception.key, "")

    def test_delete_clears_key_records_tombstone_and_emits_delta(self) -> None:
        """Verify delete clears live value, records tombstone, advances seq, and updates Merkle root."""
        cluster = self._cluster()
        cluster.register_replica("node-a")
        cluster.put("node-a", "k1", "v1")
        root_before = cluster.merkle_root("node-a")

        delta = cluster.delete("node-a", "k1")
        self.assertEqual(delta.origin, "node-a")
        self.assertEqual(delta.seq, 2)
        self.assertEqual(delta.key, "k1")
        self.assertIsNone(delta.value)
        self.assertTrue(delta.tombstone)
        self.assertIn(("node-a", 1), delta.deps)

        self.assertIsNone(cluster.get("node-a", "k1"))
        self.assertEqual(cluster.causal_seq("node-a", "node-a"), 2)
        self.assertEqual(cluster.tombstone_count("node-a"), 1)
        self.assertNotEqual(cluster.merkle_root("node-a"), root_before)

    def test_delete_unknown_replica_and_empty_key_raise_errors(self) -> None:
        """Verify delete rejects unregistered replicas and empty keys with contracted errors."""
        cluster = self._cluster()
        cluster.register_replica("node-a")

        with self.assertRaises(UnknownReplicaError) as unknown_ctx:
            cluster.delete("missing", "k1")
        self.assertEqual(unknown_ctx.exception.replica_id, "missing")

        with self.assertRaises(InvalidKeyError) as key_ctx:
            cluster.delete("node-a", "")
        self.assertEqual(key_ctx.exception.key, "")

    def test_apply_batch_atomic_puts_and_deletes(self) -> None:
        """Verify apply_batch applies mixed puts and deletes atomically in order."""
        cluster = self._cluster()
        cluster.register_replica("node-a")
        cluster.put("node-a", "k_old", "old_val")
        root_before = cluster.merkle_root("node-a")

        mutations = [
            BatchMutation(key="k1", value="v1"),
            BatchMutation(key="k_old", value=None),
            BatchMutation(key="k2", value="v2"),
        ]
        deltas = cluster.apply_batch("node-a", mutations)

        self.assertEqual(len(deltas), 3)
        self.assertEqual([d.seq for d in deltas], [2, 3, 4])
        self.assertEqual([d.key for d in deltas], ["k1", "k_old", "k2"])
        self.assertFalse(deltas[0].tombstone)
        self.assertEqual(deltas[0].value, "v1")
        self.assertTrue(deltas[1].tombstone)
        self.assertIsNone(deltas[1].value)
        self.assertFalse(deltas[2].tombstone)
        self.assertEqual(deltas[2].value, "v2")

        self.assertEqual(cluster.causal_seq("node-a", "node-a"), 4)
        self.assertEqual(cluster.get("node-a", "k1"), "v1")
        self.assertIsNone(cluster.get("node-a", "k_old"))
        self.assertEqual(cluster.get("node-a", "k2"), "v2")
        self.assertEqual(cluster.tombstone_count("node-a"), 1)
        self.assertNotEqual(cluster.merkle_root("node-a"), root_before)

    def test_apply_batch_preconditions_leave_state_unchanged(self) -> None:
        """Verify apply_batch error branches reject invalid inputs without partial mutation."""
        cluster = self._cluster()
        cluster.register_replica("node-a")
        cluster.put("node-a", "existing", "keep")
        root_before = cluster.merkle_root("node-a")

        with self.assertRaises(UnknownReplicaError) as unknown_ctx:
            cluster.apply_batch("unknown", [BatchMutation(key="k1", value="v1")])
        self.assertEqual(unknown_ctx.exception.replica_id, "unknown")

        with self.assertRaises(InvalidBatchError) as empty_ctx:
            cluster.apply_batch("node-a", [])
        self.assertEqual(empty_ctx.exception.replica_id, "node-a")
        self.assertEqual(cluster.causal_seq("node-a", "node-a"), 1)
        self.assertEqual(cluster.merkle_root("node-a"), root_before)

        with self.assertRaises(InvalidBatchError) as dup_ctx:
            cluster.apply_batch(
                "node-a",
                [
                    BatchMutation(key="new_k", value="v1"),
                    BatchMutation(key="new_k", value="v2"),
                ],
            )
        self.assertEqual(dup_ctx.exception.replica_id, "node-a")
        self.assertIsNone(cluster.get("node-a", "new_k"))
        self.assertEqual(cluster.causal_seq("node-a", "node-a"), 1)
        self.assertEqual(cluster.merkle_root("node-a"), root_before)

        with self.assertRaises(InvalidKeyError) as key_ctx:
            cluster.apply_batch(
                "node-a",
                [
                    BatchMutation(key="new_k", value="v1"),
                    BatchMutation(key="", value="bad"),
                ],
            )
        self.assertEqual(key_ctx.exception.key, "")
        self.assertIsNone(cluster.get("node-a", "new_k"))
        self.assertEqual(cluster.get("node-a", "existing"), "keep")
        self.assertEqual(cluster.causal_seq("node-a", "node-a"), 1)
        self.assertEqual(cluster.merkle_root("node-a"), root_before)

    def test_deliver_delta_buffers_out_of_order_and_drains_in_causal_order(self) -> None:
        """Verify deliver_delta buffers deltas with unmet dependencies and drains them when unblocked."""
        cluster = self._cluster()
        cluster.register_replica("r1")
        cluster.register_replica("r2")
        cluster.register_replica("r3")

        d1 = cluster.put("r1", "k1", "v1")
        self.assertEqual(cluster.deliver_delta("r2", d1), SyncStatus.APPLIED)
        d2 = cluster.put("r2", "k2", "v2")
        d3 = cluster.put("r2", "k1", "v1_updated")

        self.assertEqual(cluster.deliver_delta("r3", d3), SyncStatus.BUFFERED)
        self.assertEqual(cluster.pending_delta_count("r3"), 1)
        self.assertIsNone(cluster.get("r3", "k1"))

        self.assertEqual(cluster.deliver_delta("r3", d2), SyncStatus.BUFFERED)
        self.assertEqual(cluster.pending_delta_count("r3"), 2)
        self.assertIsNone(cluster.get("r3", "k2"))

        self.assertEqual(cluster.deliver_delta("r3", d1), SyncStatus.APPLIED)
        self.assertEqual(cluster.pending_delta_count("r3"), 0)
        self.assertEqual(cluster.get("r3", "k1"), "v1_updated")
        self.assertEqual(cluster.get("r3", "k2"), "v2")
        self.assertEqual(cluster.causal_seq("r3", "r1"), 1)
        self.assertEqual(cluster.causal_seq("r3", "r2"), 2)
        self.assertEqual(cluster.merkle_root("r3"), cluster.merkle_root("r2"))

    def test_deliver_delta_ignores_dominated_and_rejects_unknown_replica(self) -> None:
        """Verify deliver_delta returns IGNORED for already applied deltas and raises UnknownReplicaError."""
        cluster = self._cluster()
        cluster.register_replica("r1")
        cluster.register_replica("r2")

        d1 = cluster.put("r1", "k1", "v1")
        self.assertEqual(cluster.deliver_delta("r2", d1), SyncStatus.APPLIED)
        root_after = cluster.merkle_root("r2")

        self.assertEqual(cluster.deliver_delta("r2", d1), SyncStatus.IGNORED)
        self.assertEqual(cluster.merkle_root("r2"), root_after)

        with self.assertRaises(UnknownReplicaError) as ctx:
            cluster.deliver_delta("missing", d1)
        self.assertEqual(ctx.exception.replica_id, "missing")

    def test_causal_convergence_across_concurrent_delivery_orders(self) -> None:
        """Verify replicas receiving concurrent deltas in different orders converge to identical state and Merkle root."""
        cluster = self._cluster()
        for rid in ("r1", "r2", "r3", "r4"):
            cluster.register_replica(rid)

        d_r1_1 = cluster.put("r1", "shared", "from_r1")
        d_r1_2 = cluster.put("r1", "only_r1", "a")
        d_r2_1 = cluster.put("r2", "shared", "from_r2")
        d_r2_2 = cluster.delete("r2", "only_r2")

        for delta in (d_r1_1, d_r1_2, d_r2_1, d_r2_2):
            cluster.deliver_delta("r3", delta)

        for delta in (d_r2_2, d_r2_1, d_r1_2, d_r1_1):
            cluster.deliver_delta("r4", delta)

        self.assertEqual(cluster.pending_delta_count("r3"), 0)
        self.assertEqual(cluster.pending_delta_count("r4"), 0)
        self.assertEqual(cluster.get("r3", "shared"), cluster.get("r4", "shared"))
        self.assertEqual(cluster.get("r3", "only_r1"), cluster.get("r4", "only_r1"))
        self.assertEqual(cluster.get("r3", "only_r2"), cluster.get("r4", "only_r2"))
        self.assertEqual(cluster.merkle_root("r3"), cluster.merkle_root("r4"))

    def test_sync_pair_transfers_missing_state_and_handles_self_sync(self) -> None:
        """Verify sync_pair handles self-sync as a no-op and converges divergent replicas via Merkle buckets."""
        cluster = self._cluster()
        cluster.register_replica("src")
        cluster.register_replica("dst")

        for idx in range(30):
            cluster.put("src", f"key-{idx:02d}", f"val-{idx}")
        cluster.delete("src", "key-05")
        cluster.put("dst", "dst-only", "local")

        self_summary = cluster.sync_pair("src", "src")
        self.assertEqual(self_summary.applied, 0)
        self.assertEqual(self_summary.buffered, 0)
        self.assertEqual(self_summary.ignored, 0)
        self.assertEqual(self_summary.merkle_root, cluster.merkle_root("src"))

        forward = cluster.sync_pair("src", "dst")
        self.assertGreater(forward.applied, 0)
        self.assertEqual(forward.merkle_root, cluster.merkle_root("dst"))
        self.assertIsNone(cluster.get("dst", "key-05"))
        self.assertEqual(cluster.get("dst", "key-12"), "val-12")
        self.assertEqual(cluster.get("dst", "dst-only"), "local")

        backward = cluster.sync_pair("dst", "src")
        self.assertGreater(backward.applied, 0)
        self.assertEqual(cluster.merkle_root("src"), cluster.merkle_root("dst"))
        self.assertEqual(cluster.get("src", "dst-only"), "local")

        noop = cluster.sync_pair("src", "dst")
        self.assertEqual(noop.applied, 0)
        self.assertEqual(noop.buffered, 0)
        self.assertEqual(noop.merkle_root, cluster.merkle_root("dst"))

    def test_sync_pair_incremental_with_matching_ancestor_buckets(self) -> None:
        """Verify incremental sync_pair transfers only divergent buckets when target already holds causal ancestors."""
        cluster = self._cluster()
        cluster.register_replica("src")
        cluster.register_replica("dst")

        for idx in range(16):
            cluster.put("src", f"base-{idx:02d}", f"v-{idx}")

        initial = cluster.sync_pair("src", "dst")
        self.assertEqual(initial.applied, 16)
        self.assertEqual(initial.buffered, 0)
        self.assertEqual(cluster.merkle_root("dst"), cluster.merkle_root("src"))

        cluster.put("src", "follow-a", "next-a")
        cluster.put("src", "follow-b", "next-b")

        incremental = cluster.sync_pair("src", "dst")
        self.assertEqual(incremental.applied, 2)
        self.assertEqual(incremental.buffered, 0)
        self.assertEqual(cluster.pending_delta_count("dst"), 0)
        self.assertEqual(cluster.get("dst", "follow-a"), "next-a")
        self.assertEqual(cluster.get("dst", "follow-b"), "next-b")
        self.assertEqual(cluster.get("dst", "base-00"), "v-0")
        self.assertEqual(cluster.causal_seq("dst", "src"), 18)
        self.assertEqual(cluster.merkle_root("dst"), cluster.merkle_root("src"))

    def test_sync_pair_walks_compacted_non_divergent_causal_ancestors(self) -> None:
        """Verify sync_pair resolves missing causal ancestors when earlier keys were deleted and compacted on source."""
        cluster = self._cluster()
        cluster.register_replica("src")
        cluster.register_replica("dst")

        cluster.put("src", "shared-init", "ok")
        cluster.sync_pair("src", "dst")

        cluster.put("src", "ephemeral-0", "temp-0")
        cluster.put("src", "ephemeral-1", "temp-1")
        cluster.delete("src", "ephemeral-0")
        cluster.delete("src", "ephemeral-1")
        pruned = cluster.compact_tombstones("src", [("src", 5)])
        self.assertEqual(pruned, 2)
        self.assertEqual(cluster.tombstone_count("src"), 0)

        cluster.put("src", "live-a", "val-a")
        cluster.put("src", "live-b", "val-b")

        summary = cluster.sync_pair("src", "dst")
        self.assertGreaterEqual(summary.applied, 2)
        self.assertEqual(summary.buffered, 0)
        self.assertEqual(summary.merkle_root, cluster.merkle_root("dst"))
        self.assertEqual(cluster.pending_delta_count("dst"), 0)
        self.assertEqual(cluster.causal_seq("dst", "src"), 7)
        self.assertEqual(cluster.get("dst", "shared-init"), "ok")
        self.assertEqual(cluster.get("dst", "live-a"), "val-a")
        self.assertEqual(cluster.get("dst", "live-b"), "val-b")
        self.assertIsNone(cluster.get("dst", "ephemeral-0"))
        self.assertIsNone(cluster.get("dst", "ephemeral-1"))

    def test_sync_pair_unknown_replicas_raise_error(self) -> None:
        """Verify sync_pair raises UnknownReplicaError when either source or target is unregistered."""
        cluster = self._cluster()
        cluster.register_replica("valid")

        with self.assertRaises(UnknownReplicaError) as src_ctx:
            cluster.sync_pair("missing_src", "valid")
        self.assertEqual(src_ctx.exception.replica_id, "missing_src")

        with self.assertRaises(UnknownReplicaError) as dst_ctx:
            cluster.sync_pair("valid", "missing_dst")
        self.assertEqual(dst_ctx.exception.replica_id, "missing_dst")

    def test_compact_tombstones_prunes_and_prevents_resurrection(self) -> None:
        """Verify compact_tombstones prunes dominated tombstones, preserves live keys, and blocks resurrection."""
        cluster = self._cluster()
        cluster.register_replica("r1")
        cluster.register_replica("r2")
        cluster.register_replica("stale")

        d_put = cluster.put("r1", "k_del1", "v1")
        cluster.deliver_delta("stale", d_put)
        cluster.deliver_delta("r2", d_put)

        d_del1 = cluster.delete("r1", "k_del1")
        d_live = cluster.put("r1", "k_live", "alive")
        d_put2 = cluster.put("r1", "k_del2", "v2")
        d_del2 = cluster.delete("r1", "k_del2")

        for delta in (d_del1, d_live, d_put2, d_del2):
            cluster.deliver_delta("r2", delta)

        self.assertEqual(cluster.tombstone_count("r2"), 2)
        pruned_first = cluster.compact_tombstones("r2", [("r1", 2)])
        self.assertEqual(pruned_first, 1)
        self.assertEqual(cluster.tombstone_count("r2"), 1)
        self.assertEqual(cluster.get("r2", "k_live"), "alive")
        self.assertIsNone(cluster.get("r2", "k_del1"))

        self.assertEqual(cluster.deliver_delta("r2", d_put), SyncStatus.IGNORED)
        self.assertIsNone(cluster.get("r2", "k_del1"))

        cluster.sync_pair("stale", "r2")
        self.assertIsNone(cluster.get("r2", "k_del1"))
        self.assertEqual(cluster.get("r2", "k_live"), "alive")

        pruned_second = cluster.compact_tombstones("r2", [("r1", 5)])
        self.assertEqual(pruned_second, 1)
        self.assertEqual(cluster.tombstone_count("r2"), 0)
        self.assertEqual(cluster.compact_tombstones("r2", [("r1", 5)]), 0)

    def test_compact_tombstones_invalid_watermarks_leave_state_unchanged(self) -> None:
        """Verify compact_tombstones rejects unknown replicas and negative, regressive, or future watermarks."""
        cluster = self._cluster()
        cluster.register_replica("r1")
        cluster.register_replica("r2")
        cluster.put("r1", "k1", "v1")
        cluster.delete("r1", "k1")
        cluster.put("r1", "k2", "v2")
        cluster.delete("r1", "k2")

        with self.assertRaises(UnknownReplicaError) as unknown_ctx:
            cluster.compact_tombstones("ghost", [("r1", 1)])
        self.assertEqual(unknown_ctx.exception.replica_id, "ghost")

        root_before = cluster.merkle_root("r1")
        with self.assertRaises(InvalidWatermarkError) as neg_ctx:
            cluster.compact_tombstones("r1", [("r1", -1)])
        self.assertEqual(neg_ctx.exception.replica_id, "r1")
        self.assertEqual(cluster.tombstone_count("r1"), 2)
        self.assertEqual(cluster.merkle_root("r1"), root_before)

        with self.assertRaises(InvalidWatermarkError) as future_ctx:
            cluster.compact_tombstones("r1", [("r1", 10)])
        self.assertEqual(future_ctx.exception.replica_id, "r1")
        self.assertEqual(cluster.tombstone_count("r1"), 2)
        self.assertEqual(cluster.merkle_root("r1"), root_before)

        with self.assertRaises(InvalidWatermarkError) as atomic_ctx:
            cluster.compact_tombstones("r1", [("r1", 2), ("r2", 1)])
        self.assertEqual(atomic_ctx.exception.replica_id, "r1")
        self.assertEqual(cluster.tombstone_count("r1"), 2)
        self.assertEqual(cluster.merkle_root("r1"), root_before)

        pruned = cluster.compact_tombstones("r1", [("r1", 2)])
        self.assertEqual(pruned, 1)
        root_after = cluster.merkle_root("r1")

        with self.assertRaises(InvalidWatermarkError) as regress_ctx:
            cluster.compact_tombstones("r1", [("r1", 1)])
        self.assertEqual(regress_ctx.exception.replica_id, "r1")
        self.assertEqual(cluster.tombstone_count("r1"), 1)
        self.assertEqual(cluster.merkle_root("r1"), root_after)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:11:01Z
# LAST_CHANGED: 2026-11-19T02:09:40Z
# CHANGES:
# - [2026-11-19T02:03:37Z] [kind:new] [Lines: 1-2, 6-308, 368-461] Delta: Implement CrdtCluster contract unit tests covering all operations, invariants, error preconditions, causal barrier draining, Merkle sync, and tombstone GC | Why: Verify all mesh_sync CrdtCluster behavioral contracts and error paths
# - [2026-11-19T02:09:40Z] [kind:fix] [Lines: 309-367] Delta: Add incremental sync_pair test with matching ancestor buckets and compacted non-divergent causal history test | Why: Cover sync_pair ancestor traversal across matching and compacted Merkle buckets per coverage feedback
# COVERAGE_AUDIT: 2026-11-19T02:11:01Z
# QA_AUDIT: 2026-11-19T02:10:39Z
# TEST_REQ_AUDIT: 2026-11-19T02:09:59Z
# --- END AUTOFAB METADATA ---

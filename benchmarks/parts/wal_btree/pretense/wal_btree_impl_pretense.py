"""Pretense implementation state machine and real-SUT tests for wal_btree_impl."""

from __future__ import annotations

from typing import Optional, Sequence, Tuple
import unittest

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import LifecycleRegistry, LifecycleTestCase, enter_phase, get_singleton, system
from benchmarks.parts.wal_btree.lib.wal_btree import (
    BTreeStorageEngine,
    InvalidOrderError,
    InvalidRangeError,
    TransactionError,
    WalRecord,
)
from benchmarks.parts.wal_btree.lib.wal_btree_impl import BTreeStorageEngineImpl
from benchmarks.parts.wal_btree.pretense.wal_btree_pretense import (
    BTreeStorageEngineStateMachine,
)


class BTreeStorageEngineImplStateMachine(BTreeStorageEngineStateMachine):
    """Implementation state machine binding BTreeStorageEngineImpl."""

    def inner_active_tx_ids(self) -> Sequence[int]:
        return ()

    def inner_configure_order(self, order: int) -> None:
        sut(BTreeStorageEngine).configure_order(order)

    def inner_get(self, key: str) -> Optional[str]:
        return sut(BTreeStorageEngine).get(key)

    def inner_put(self, key: str, value: str, tx_id: Optional[int] = None) -> None:
        sut(BTreeStorageEngine).put(key, value, tx_id)

    def inner_delete(self, key: str, tx_id: Optional[int] = None) -> bool:
        return sut(BTreeStorageEngine).delete(key, tx_id)

    def inner_range_scan(self, start_key: str, end_key: str) -> Sequence[Tuple[str, str]]:
        return sut(BTreeStorageEngine).range_scan(start_key, end_key)

    def inner_begin_tx(self) -> int:
        return sut(BTreeStorageEngine).begin_tx()

    def inner_commit_tx(self, tx_id: int) -> int:
        return sut(BTreeStorageEngine).commit_tx(tx_id)

    def inner_abort_tx(self, tx_id: int) -> None:
        sut(BTreeStorageEngine).abort_tx(tx_id)

    def inner_checkpoint(self) -> int:
        return sut(BTreeStorageEngine).checkpoint()

    def inner_simulate_crash(self) -> None:
        sut(BTreeStorageEngine).simulate_crash()

    def inner_recover(self) -> int:
        return sut(BTreeStorageEngine).recover()

    def inner_tree_height(self) -> int:
        return sut(BTreeStorageEngine).tree_height

    def inner_key_count(self) -> int:
        return sut(BTreeStorageEngine).key_count

    def inner_wal_records(self) -> Sequence[WalRecord]:
        return sut(BTreeStorageEngine).wal_records()

    def inner_is_tree_balanced(self) -> bool:
        return sut(BTreeStorageEngine).is_tree_balanced()


def make_sut() -> BTreeStorageEngine:
    registry = LifecycleRegistry()
    registry.register_singleton(BTreeStorageEngineImpl)
    enter_phase(system, registry=registry).__enter__()
    return get_singleton(BTreeStorageEngine)


BTreeStorageEngineImplFuzzTest = compile_hypothesis_test_case(
    BTreeStorageEngineImplStateMachine,
    sut_factory=make_sut,
    name="BTreeStorageEngineImplFuzzTest",
)


class TestBTreeStorageEngineImplReal(LifecycleTestCase):
    """Real-SUT scenario tests covering B+Tree splits/merges, range scans, and WAL recovery."""

    target = BTreeStorageEngineImpl

    def setUp(self) -> None:
        super().setUp()
        self.sut = get_singleton(BTreeStorageEngine)
        self.sm = BTreeStorageEngineImplStateMachine(
            singletons={BTreeStorageEngineImpl: self.sut, BTreeStorageEngine: self.sut}
        )
        self.checked = self.sm.as_checked(BTreeStorageEngine, self.sut)

    def test_splits_deletes_borrows_merges_and_height_collapse(self) -> None:
        self.sut.configure_order(3)
        keys = [f"k{i:02d}" for i in range(20, 0, -1)]
        for k in keys:
            self.sut.put(k, f"val_{k}")
        self.assertGreaterEqual(self.sut.tree_height, 2)
        self.assertTrue(self.sut.is_tree_balanced())
        self.assertEqual(self.sut.key_count, 20)

        # Overwrite existing key + check absent key
        self.sut.put("k10", "updated")
        self.assertEqual(self.sut.get("k10"), "updated")
        self.assertIsNone(self.sut.get("missing"))
        self.assertFalse(self.sut.delete("missing"))

        scan = self.sut.range_scan("k05", "k08")
        self.assertEqual([k for k, _ in scan], ["k05", "k06", "k07", "k08"])

        # Reorder to larger order on populated tree
        self.sut.configure_order(4)
        self.assertTrue(self.sut.is_tree_balanced())
        self.sut.configure_order(3)

        # Delete most keys in descending order to trigger left/right borrows, merges, and root collapse
        for k in keys:
            self.assertTrue(self.sut.delete(k))
            self.assertTrue(self.sut.is_tree_balanced())
        self.assertEqual(self.sut.tree_height, 0)
        self.assertEqual(self.sut.key_count, 0)

        # Also delete in ascending order on order=3 to exercise right-sibling borrow/merge
        asc_keys = [f"a{i:02d}" for i in range(15)]
        for k in asc_keys:
            self.sut.put(k, f"v_{k}")
        for k in asc_keys:
            self.assertTrue(self.sut.delete(k))
            self.assertTrue(self.sut.is_tree_balanced())

        # Transactional put followed by delete in the same transaction
        tx_combo = self.sut.begin_tx()
        self.sut.put("txk", "v", tx_combo)
        self.assertTrue(self.sut.delete("txk", tx_combo))
        self.sut.commit_tx(tx_combo)
        self.assertIsNone(self.sut.get("txk"))

    def test_wal_checkpoint_crash_and_idempotent_recovery(self) -> None:
        self.sut.put("k1", "v1")
        self.sut.checkpoint()

        tx1 = self.sut.begin_tx()
        self.sut.put("k2", "v2", tx1)
        self.sut.commit_tx(tx1)

        tx_del = self.sut.begin_tx()
        self.assertTrue(self.sut.delete("k1", tx_del))
        self.sut.commit_tx(tx_del)

        tx_abort = self.sut.begin_tx()
        self.sut.put("k_aborted", "bad", tx_abort)
        self.sut.abort_tx(tx_abort)

        tx_uncommitted = self.sut.begin_tx()
        self.sut.put("k_uncommitted", "bad", tx_uncommitted)

        self.sut.simulate_crash()
        self.assertEqual(self.sut.key_count, 0)

        replayed1 = self.sut.recover()
        self.assertGreaterEqual(replayed1, 2)
        self.assertIsNone(self.sut.get("k1"))
        self.assertEqual(self.sut.get("k2"), "v2")
        self.assertIsNone(self.sut.get("k_aborted"))
        self.assertIsNone(self.sut.get("k_uncommitted"))

        # Idempotent second recover()
        replayed2 = self.sut.recover()
        self.assertEqual(replayed2, replayed1)
        self.assertEqual(self.sut.get("k2"), "v2")
        self.assertGreater(len(self.sut.wal_records()), 0)

    def test_invalid_order_violates(self) -> None:
        self.checked.violating(InvalidOrderError).configure_order(2)

    def test_invalid_range_violates(self) -> None:
        self.checked.violating(InvalidRangeError).range_scan("z", "a")

    def test_put_invalid_tx_violates(self) -> None:
        self.checked.violating(TransactionError).put("k", "v", 99999)

    def test_delete_invalid_tx_violates(self) -> None:
        self.checked.violating(TransactionError).delete("k", 99999)

    def test_commit_invalid_tx_violates(self) -> None:
        self.checked.violating(TransactionError).commit_tx(99999)

    def test_abort_invalid_tx_violates(self) -> None:
        self.checked.violating(TransactionError).abort_tx(99999)

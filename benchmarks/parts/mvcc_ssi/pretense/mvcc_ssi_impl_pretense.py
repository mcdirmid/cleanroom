"""Pretense implementation state machine and real-SUT tests for mvcc_ssi_impl."""

from __future__ import annotations

from typing import Collection, Optional, Sequence, Tuple
import unittest

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import LifecycleRegistry, LifecycleTestCase, enter_phase, get_singleton, system
from benchmarks.parts.mvcc_ssi.lib.mvcc_ssi import (
    InvalidWatermarkError,
    SerializationError,
    TransactionManager,
    TransactionNotFoundError,
    TransactionState,
    WriteConflictError,
)
from benchmarks.parts.mvcc_ssi.lib.mvcc_ssi_impl import TransactionManagerImpl
from benchmarks.parts.mvcc_ssi.pretense.mvcc_ssi_pretense import (
    TransactionManagerStateMachine,
)


class TransactionManagerImplStateMachine(TransactionManagerStateMachine):
    """Implementation state machine binding TransactionManagerImpl."""

    def inner_active_tx_ids(self) -> Sequence[int]:
        return sut(TransactionManager).active_tx_ids()

    def inner_known_tx_ids(self) -> Sequence[int]:
        return sut(TransactionManager).known_tx_ids()

    def inner_has_write_conflict(self, tx_id: int) -> bool:
        return sut(TransactionManager).has_write_conflict(tx_id)

    def inner_has_ssi_conflict(self, tx_id: int) -> bool:
        return sut(TransactionManager).has_ssi_conflict(tx_id)

    def inner_begin(self) -> int:
        return sut(TransactionManager).begin()

    def inner_read(self, tx_id: int, key: str) -> Optional[str]:
        return sut(TransactionManager).read(tx_id, key)

    def inner_write(self, tx_id: int, key: str, value: Optional[str]) -> None:
        sut(TransactionManager).write(tx_id, key, value)

    def inner_commit(self, tx_id: int) -> int:
        return sut(TransactionManager).commit(tx_id)

    def inner_abort(self, tx_id: int) -> None:
        sut(TransactionManager).abort(tx_id)

    def inner_gc(self, watermark: int) -> int:
        return sut(TransactionManager).gc(watermark)

    def inner_get_transaction_state(self, tx_id: int) -> TransactionState:
        return sut(TransactionManager).get_transaction_state(tx_id)

    def inner_active_count(self) -> int:
        return sut(TransactionManager).active_count

    def inner_snapshot_keys(self) -> Collection[str]:
        return sut(TransactionManager).snapshot_keys()


def make_sut() -> TransactionManager:
    registry = LifecycleRegistry()
    registry.register_singleton(TransactionManagerImpl)
    enter_phase(system, registry=registry).__enter__()
    return get_singleton(TransactionManager)


TransactionManagerImplFuzzTest = compile_hypothesis_test_case(
    TransactionManagerImplStateMachine,
    sut_factory=make_sut,
    name="TransactionManagerImplFuzzTest",
)


class TestTransactionManagerImplReal(LifecycleTestCase):
    """Real-SUT scenario tests covering SSI write skew, FCW, tombstones, and GC."""

    target = TransactionManagerImpl

    def setUp(self) -> None:
        super().setUp()
        self.sut = get_singleton(TransactionManager)
        self.sm = TransactionManagerImplStateMachine(
            singletons={TransactionManagerImpl: self.sut, TransactionManager: self.sut}
        )
        self.checked = self.sm.as_checked(TransactionManager, self.sut)

    def test_snapshot_isolation_own_writes_and_tombstone(self) -> None:
        t0 = self.sut.begin()
        self.sut.write(t0, "a", "0")
        self.sut.commit(t0)

        t1 = self.sut.begin()
        t2 = self.sut.begin()
        self.sut.write(t2, "a", "2")
        self.sut.commit(t2)

        self.assertEqual(self.sut.read(t1, "a"), "0")
        self.assertIsNone(self.sut.read(t1, "absent_key"))
        t_fut = self.sut.begin()
        self.sut.write(t_fut, "only_future", "val")
        self.sut.commit(t_fut)
        self.assertIsNone(self.sut.read(t1, "only_future"))
        self.sut.write(t1, "a", "1")
        self.assertEqual(self.sut.read(t1, "a"), "1")
        self.sut.write(t1, "a", None)
        self.assertIsNone(self.sut.read(t1, "a"))
        self.sut.abort(t1)
        self.assertEqual(self.sut.get_transaction_state(t1), TransactionState.ABORTED)

        # Cover both rw-antidependency conflict propagation directions
        ta = self.sut.begin()
        tb = self.sut.begin()
        self.sut.read(ta, "k1")
        self.sut.write(tb, "k1", "v1")
        self.sut.commit(tb)
        self.sut.commit(ta)
        tc = self.sut.begin()
        td = self.sut.begin()
        self.sut.read(td, "k2")
        self.sut.write(tc, "k2", "v2")
        self.sut.commit(td)
        self.sut.commit(tc)

    def test_first_committer_wins_raises(self) -> None:
        t1 = self.sut.begin()
        t2 = self.sut.begin()
        self.sut.write(t1, "x", "1")
        self.sut.commit(t1)
        self.sut.write(t2, "x", "2")
        self.checked.violating(WriteConflictError).commit(t2)

    def test_ssi_write_skew_raises(self) -> None:
        t0 = self.sut.begin()
        self.sut.write(t0, "a", "0")
        self.sut.write(t0, "b", "0")
        self.sut.commit(t0)

        t1 = self.sut.begin()
        t2 = self.sut.begin()
        self.sut.read(t1, "a")
        self.sut.write(t1, "b", "1")
        self.sut.read(t2, "b")
        self.sut.write(t2, "a", "2")
        self.sut.commit(t1)
        self.checked.violating(SerializationError).commit(t2)

    def test_gc_preserves_active_snapshot(self) -> None:
        t0 = self.sut.begin()
        self.sut.write(t0, "k", "v0")
        c0 = self.sut.commit(t0)

        t_hold = self.sut.begin()
        self.assertEqual(self.sut.read(t_hold, "k"), "v0")

        t1 = self.sut.begin()
        self.sut.write(t1, "k", "v1")
        c1 = self.sut.commit(t1)

        t2 = self.sut.begin()
        self.sut.write(t2, "k", "v2")
        c2 = self.sut.commit(t2)

        self.assertEqual(self.sut.gc(c2), 0)
        self.assertEqual(self.sut.read(t_hold, "k"), "v0")
        self.sut.abort(t_hold)

        pruned = self.sut.gc(c2)
        self.assertEqual(pruned, 2)
        self.assertIn("k", self.sut.snapshot_keys())
        self.assertGreater(c1, c0)

    def test_gc_negative_watermark_violates(self) -> None:
        self.checked.violating(InvalidWatermarkError).gc(-1)

    def test_unknown_tx_state_violates(self) -> None:
        self.checked.violating(TransactionNotFoundError).get_transaction_state(99999)

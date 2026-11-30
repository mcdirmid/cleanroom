"""Pretense interface state machine, fake, and fuzzing for wal_btree."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple
import unittest

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.wal_btree.lib.wal_btree import (
    BTreeStorageEngine,
    InvalidOrderError,
    InvalidRangeError,
    TransactionError,
    WalOpKind,
    WalRecord,
)


class BTreeStorageEngineStateMachine(StateMachine[Any]):
    """Stateless interface state machine for BTreeStorageEngine."""

    def inner_active_tx_ids(self) -> Sequence[int]:
        ...

    def inner_durable_committed_items(self) -> Sequence[Tuple[str, str]]:
        ...

    @transition(BTreeStorageEngine.configure_order)
    def configure_order(self, order: int) -> None:
        valid(order, lambda: (3, 4, 5))
        invalid(order, lambda: (0, 1, 2, -1))
        require_arg(order >= 3, error=InvalidOrderError)  # [slug:wal_btree.order.min_three]
        self.inner_configure_order(order)
        balanced = self.inner_is_tree_balanced()
        assert balanced

    def inner_configure_order(self, order: int) -> None:
        ...

    @transition(BTreeStorageEngine.get)
    def get(self, key: str) -> Optional[str]:
        valid(key, lambda: ("a", "b", "c", "d", "e"))
        ret = self.inner_get(key)
        assert ret is None or len(ret) >= 0
        return ret

    def inner_get(self, key: str) -> Optional[str]:
        ...

    @transition(BTreeStorageEngine.put)
    def put(self, key: str, value: str, tx_id: Optional[int]) -> None:
        valid(key, lambda: ("a", "b", "c", "d", "e"))
        valid(value, lambda: ("v1", "v2", "v3"))
        invalid(tx_id, lambda: (-1, 0, 99999))
        require_arg(tx_id is None or tx_id in self.inner_active_tx_ids(), error=TransactionError)  # [slug:wal_btree.put.valid_tx]
        self.inner_put(key, value, tx_id)
        balanced = self.inner_is_tree_balanced()
        val_now = self.inner_get(key)
        assert balanced and (tx_id is not None or val_now == value)  # [slug:wal_btree.put.splits_balanced]

    def inner_put(self, key: str, value: str, tx_id: Optional[int] = None) -> None:
        ...

    @transition(BTreeStorageEngine.delete)
    def delete(self, key: str, tx_id: Optional[int]) -> bool:
        valid(key, lambda: ("a", "b", "c", "d", "e"))
        invalid(tx_id, lambda: (-1, 0, 99999))
        require_arg(tx_id is None or tx_id in self.inner_active_tx_ids(), error=TransactionError)  # [slug:wal_btree.delete.valid_tx]
        ret = self.inner_delete(key, tx_id)
        balanced = self.inner_is_tree_balanced()
        val_now = self.inner_get(key)
        assert balanced and (tx_id is not None or val_now is None)  # [slug:wal_btree.delete.rebalance_balanced]
        return ret

    def inner_delete(self, key: str, tx_id: Optional[int] = None) -> bool:
        ...

    @transition(BTreeStorageEngine.range_scan)
    def range_scan(self, start_key: str, end_key: str) -> Sequence[Tuple[str, str]]:
        valid(start_key, lambda: ("a", "b", "c", "d", "e"))
        valid(end_key, lambda: ("a", "b", "c", "d", "e", "z"))
        require_arg(start_key <= end_key, error=InvalidRangeError)  # [slug:wal_btree.scan.valid_bounds]
        ret = self.inner_range_scan(start_key, end_key)
        keys = [k for k, _ in ret]
        assert keys == sorted(keys) and all(start_key <= k <= end_key for k in keys)  # [slug:wal_btree.scan.inclusive_sorted]
        return ret

    def inner_range_scan(self, start_key: str, end_key: str) -> Sequence[Tuple[str, str]]:
        ...

    @transition(BTreeStorageEngine.begin_tx)
    def begin_tx(self) -> int:
        ret = self.inner_begin_tx()
        assert ret > 0
        return ret

    def inner_begin_tx(self) -> int:
        ...

    @transition(BTreeStorageEngine.commit_tx)
    def commit_tx(self, tx_id: int) -> int:
        invalid(tx_id, lambda: (-1, 0, 99999))
        require_arg(tx_id in self.inner_active_tx_ids(), error=TransactionError)  # [slug:wal_btree.tx.commit_valid_active]
        before_wal = len(self.inner_wal_records())
        ret = self.inner_commit_tx(tx_id)
        after_wal = len(self.inner_wal_records())
        assert ret > 0 and after_wal > before_wal  # [slug:wal_btree.tx.atomic_commit]
        return ret

    def inner_commit_tx(self, tx_id: int) -> int:
        ...

    @transition(BTreeStorageEngine.abort_tx)
    def abort_tx(self, tx_id: int) -> None:
        invalid(tx_id, lambda: (-1, 0, 99999))
        require_arg(tx_id in self.inner_active_tx_ids(), error=TransactionError)  # [slug:wal_btree.tx.abort_valid_active]
        before_cnt = self.inner_key_count()
        self.inner_abort_tx(tx_id)
        after_cnt = self.inner_key_count()
        assert after_cnt == before_cnt  # [slug:wal_btree.tx.abort_discards]

    def inner_abort_tx(self, tx_id: int) -> None:
        ...

    @transition(BTreeStorageEngine.checkpoint)
    def checkpoint(self) -> int:
        ret = self.inner_checkpoint()
        assert ret > 0
        return ret

    def inner_checkpoint(self) -> int:
        ...

    @transition(BTreeStorageEngine.simulate_crash)
    def simulate_crash(self) -> None:
        self.inner_simulate_crash()
        cnt = self.inner_key_count()
        assert cnt == 0

    def inner_simulate_crash(self) -> None:
        ...

    @transition(BTreeStorageEngine.recover)
    def recover(self) -> int:
        ret = self.inner_recover()
        balanced = self.inner_is_tree_balanced()
        assert ret >= 0 and balanced  # [slug:wal_btree.recovery.idempotent_committed]
        return ret

    def inner_recover(self) -> int:
        ...

    @transition(name="tree_height")
    def tree_height(self) -> int:
        cnt = self.inner_key_count()
        ret = self.inner_tree_height()
        assert (cnt == 0 and ret == 0) or (cnt > 0 and ret >= 1)
        return ret

    def inner_tree_height(self) -> int:
        ...

    @transition(name="key_count")
    def key_count(self) -> int:
        ret = self.inner_key_count()
        assert ret >= 0
        return ret

    def inner_key_count(self) -> int:
        ...

    def inner_wal_records(self) -> Sequence[WalRecord]:
        ...

    def inner_is_tree_balanced(self) -> bool:
        ...


@dataclass
class BTreeStorageEngineState:
    order: int = 4
    data: Dict[str, str] = field(default_factory=dict)
    next_lsn: int = 1
    next_tx_id: int = 1
    wal: List[WalRecord] = field(default_factory=list)
    active_txs: Dict[int, List[Tuple[WalOpKind, str, Optional[str]]]] = field(
        default_factory=dict
    )
    checkpoint_lsn: int = 0
    checkpoint_data: Dict[str, str] = field(default_factory=dict)


class BTreeStorageEngineFakeStateMachine(BTreeStorageEngineStateMachine):
    """Stateful in-memory fake for BTreeStorageEngine."""

    def make_initial_state(self) -> BTreeStorageEngineState:
        return BTreeStorageEngineState()

    def inner_active_tx_ids(self) -> Sequence[int]:
        return tuple(self.state.active_txs.keys())

    def _log(
        self,
        tx_id: int,
        op: WalOpKind,
        key: Optional[str] = None,
        value: Optional[str] = None,
    ) -> int:
        lsn = self.state.next_lsn
        self.state.next_lsn += 1
        self.state.wal.append(WalRecord(lsn=lsn, tx_id=tx_id, op=op, key=key, value=value))
        return lsn

    def inner_configure_order(self, order: int) -> None:
        self.state.order = order

    def inner_get(self, key: str) -> Optional[str]:
        return self.state.data.get(key)

    def inner_put(self, key: str, value: str, tx_id: Optional[int] = None) -> None:
        self._log(tx_id or 0, WalOpKind.PUT, key, value)
        if tx_id is None:
            self.state.data[key] = value
        else:
            self.state.active_txs[tx_id].append((WalOpKind.PUT, key, value))

    def inner_delete(self, key: str, tx_id: Optional[int] = None) -> bool:
        if tx_id is None:
            existed = key in self.state.data
            if existed:
                self._log(0, WalOpKind.DELETE, key, None)
                del self.state.data[key]
            return existed
        existed = key in self.state.data
        if existed:
            self._log(tx_id, WalOpKind.DELETE, key, None)
            self.state.active_txs[tx_id].append((WalOpKind.DELETE, key, None))
        return existed

    def inner_range_scan(self, start_key: str, end_key: str) -> Sequence[Tuple[str, str]]:
        return tuple(
            (k, self.state.data[k])
            for k in sorted(self.state.data.keys())
            if start_key <= k <= end_key
        )

    def inner_begin_tx(self) -> int:
        tx_id = self.state.next_tx_id
        self.state.next_tx_id += 1
        self.state.active_txs[tx_id] = []
        self._log(tx_id, WalOpKind.BEGIN)
        return tx_id

    def inner_commit_tx(self, tx_id: int) -> int:
        buf = self.state.active_txs.pop(tx_id)
        for op, k, v in buf:
            if op == WalOpKind.PUT and v is not None:
                self.state.data[k] = v
            elif op == WalOpKind.DELETE:
                self.state.data.pop(k, None)
        return self._log(tx_id, WalOpKind.COMMIT)

    def inner_abort_tx(self, tx_id: int) -> None:
        self.state.active_txs.pop(tx_id)
        self._log(tx_id, WalOpKind.ABORT)

    def inner_checkpoint(self) -> int:
        lsn = self._log(0, WalOpKind.CHECKPOINT)
        self.state.checkpoint_lsn = lsn
        self.state.checkpoint_data = dict(self.state.data)
        return lsn

    def inner_simulate_crash(self) -> None:
        self.state.data.clear()
        self.state.active_txs.clear()

    def inner_recover(self) -> int:
        self.state.data = dict(self.state.checkpoint_data)
        self.state.active_txs.clear()
        committed = {r.tx_id for r in self.state.wal if r.op == WalOpKind.COMMIT}
        replayed = 0
        for r in self.state.wal:
            if r.lsn <= self.state.checkpoint_lsn:
                continue
            if r.tx_id != 0 and r.tx_id not in committed:
                continue
            if r.op == WalOpKind.PUT and r.key is not None and r.value is not None:
                self.state.data[r.key] = r.value
                replayed += 1
            elif r.op == WalOpKind.DELETE and r.key is not None:
                self.state.data.pop(r.key, None)
                replayed += 1
        return replayed

    def inner_tree_height(self) -> int:
        return 1 if self.state.data else 0

    def inner_key_count(self) -> int:
        return len(self.state.data)

    def inner_wal_records(self) -> Sequence[WalRecord]:
        return tuple(self.state.wal)

    def inner_is_tree_balanced(self) -> bool:
        return True

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.inner_configure_order(3)
        self.inner_put("a", "v1")
        self.inner_put("b", "v2")
        self.inner_checkpoint()
        tx = self.inner_begin_tx()
        self.inner_put("c", "v3", tx)


FakeBTreeStorageEngine = synthesize_fake(BTreeStorageEngineFakeStateMachine)


def make_wal_btree_fake(
    state: Optional[BTreeStorageEngineState] = None,
) -> BTreeStorageEngine:
    return FakeBTreeStorageEngine(state=state or BTreeStorageEngineState())


FakeBTreeStorageEngineFuzzTest = compile_hypothesis_test_case(
    BTreeStorageEngineFakeStateMachine,
    name="FakeBTreeStorageEngineFuzzTest",
)


class TestBTreeStorageEngineFake(unittest.TestCase):
    """Covers all transitions and seeding on the fake."""

    def test_all_transitions_covered(self) -> None:
        sm = BTreeStorageEngineFakeStateMachine()
        sm.seed_initial()
        fake = make_wal_btree_fake(sm.state)
        fake.configure_order(3)
        self.assertEqual(fake.get("a"), "v1")
        self.assertEqual(fake.range_scan("a", "z"), (("a", "v1"), ("b", "v2")))
        tx1 = fake.begin_tx()
        fake.put("d", "v4", tx1)
        fake.commit_tx(tx1)
        tx2 = fake.begin_tx()
        fake.delete("d", tx2)
        fake.abort_tx(tx2)
        self.assertTrue(fake.delete("d", None))
        _ = fake.tree_height
        _ = fake.key_count
        fake.simulate_crash()
        fake.recover()

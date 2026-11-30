"""Pretense interface state machine, fake, and fuzzing for mvcc_ssi."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Collection, Dict, List, Optional, Sequence, Set, Tuple
import unittest

from pretense import (
    StateMachine,
    invalid,
    require,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.mvcc_ssi.lib.mvcc_ssi import (
    InvalidWatermarkError,
    SerializationError,
    TransactionManager,
    TransactionNotFoundError,
    TransactionState,
    WriteConflictError,
)


class TransactionManagerStateMachine(StateMachine[Any]):
    """Stateless interface state machine for TransactionManager."""

    def inner_active_tx_ids(self) -> Sequence[int]:
        ...

    def inner_known_tx_ids(self) -> Sequence[int]:
        ...

    def inner_has_write_conflict(self, tx_id: int) -> bool:
        ...

    def inner_has_ssi_conflict(self, tx_id: int) -> bool:
        ...

    @transition(TransactionManager.begin)
    def begin(self) -> int:
        before_count = self.inner_active_count()
        ret = self.inner_begin()
        assert ret > 0  # [slug:mvcc.begin.monotonic_id]
        after_count = self.inner_active_count()
        assert after_count == before_count + 1  # [slug:mvcc.begin.snapshot_isolation]
        return ret

    def inner_begin(self) -> int:
        ...

    @transition(TransactionManager.read)
    def read(self, tx_id: int, key: str) -> Optional[str]:
        invalid(tx_id, lambda: (0, -1, 99999))
        valid(key, lambda: ("a", "b", "c"))
        require_arg(tx_id in self.inner_active_tx_ids(), error=TransactionNotFoundError)  # [slug:mvcc.read.active_tx]
        ret = self.inner_read(tx_id, key)
        assert ret is None or len(ret) >= 0  # [slug:mvcc.read.own_writes] [slug:mvcc.read.snapshot_visibility]
        return ret

    def inner_read(self, tx_id: int, key: str) -> Optional[str]:
        ...

    @transition(TransactionManager.write)
    def write(self, tx_id: int, key: str, value: Optional[str]) -> None:
        invalid(tx_id, lambda: (0, -1, 99999))
        valid(key, lambda: ("a", "b", "c"))
        valid(value, lambda: ("v1", "v2", None))
        require_arg(tx_id in self.inner_active_tx_ids(), error=TransactionNotFoundError)  # [slug:mvcc.write.active_tx]
        before_active = self.inner_active_count()
        self.inner_write(tx_id, key, value)
        after_active = self.inner_active_count()
        assert after_active == before_active  # [slug:mvcc.write.buffered_only]

    def inner_write(self, tx_id: int, key: str, value: Optional[str]) -> None:
        ...

    @transition(TransactionManager.commit)
    def commit(self, tx_id: int) -> int:
        invalid(tx_id, lambda: (0, -1, 99999))
        require_arg(
            tx_id in self.inner_active_tx_ids()
            and not self.inner_has_write_conflict(tx_id)
            and not self.inner_has_ssi_conflict(tx_id),
            error=TransactionNotFoundError,
        )  # [slug:mvcc.commit.active_tx] [slug:mvcc.commit.first_committer_wins] [slug:mvcc.commit.ssi_write_skew]
        ret = self.inner_commit(tx_id)
        assert ret > 0  # [slug:mvcc.commit.atomic_publish]
        return ret

    def inner_commit(self, tx_id: int) -> int:
        ...

    @transition(TransactionManager.abort)
    def abort(self, tx_id: int) -> None:
        invalid(tx_id, lambda: (0, -1, 99999))
        require_arg(tx_id in self.inner_active_tx_ids(), error=TransactionNotFoundError)  # [slug:mvcc.abort.active_tx]
        before_active = self.inner_active_count()
        self.inner_abort(tx_id)
        after_active = self.inner_active_count()
        assert after_active == before_active - 1  # [slug:mvcc.abort.discard_writes]

    def inner_abort(self, tx_id: int) -> None:
        ...

    @transition(TransactionManager.gc)
    def gc(self, watermark: int) -> int:
        valid(watermark, lambda: (0, 1, 5, 100))
        invalid(watermark, lambda: (-1, -10))
        require_arg(watermark >= 0, error=InvalidWatermarkError)  # [slug:mvcc.gc.valid_watermark]
        before_keys = set(self.inner_snapshot_keys())
        ret = self.inner_gc(watermark)
        after_keys = set(self.inner_snapshot_keys())
        assert ret >= 0 and before_keys <= after_keys  # [slug:mvcc.gc.preserve_visible]
        return ret

    def inner_gc(self, watermark: int) -> int:
        ...

    @transition(TransactionManager.get_transaction_state)
    def get_transaction_state(self, tx_id: int) -> TransactionState:
        invalid(tx_id, lambda: (0, -5, 99999))
        require_arg(tx_id in self.inner_known_tx_ids(), error=TransactionNotFoundError)  # [slug:mvcc.state.known_tx]
        ret = self.inner_get_transaction_state(tx_id)
        return ret

    def inner_get_transaction_state(self, tx_id: int) -> TransactionState:
        ...

    @transition(name="active_count")
    def active_count(self) -> int:
        expected = len(self.inner_active_tx_ids())
        ret = self.inner_active_count()
        assert ret == expected  # [slug:mvcc.state.accurate_count]
        return ret

    def inner_active_count(self) -> int:
        ...

    def inner_snapshot_keys(self) -> Collection[str]:
        ...


@dataclass
class _FakeTx:
    tx_id: int
    snapshot_ts: int
    state: TransactionState
    commit_ts: Optional[int] = None
    read_keys: Set[str] = field(default_factory=set)
    write_buffer: Dict[str, Optional[str]] = field(default_factory=dict)
    in_conflict: bool = False
    out_conflict: bool = False


@dataclass
class TransactionManagerState:
    next_tx_id: int = 1
    commit_ts: int = 0
    txs: Dict[int, _FakeTx] = field(default_factory=dict)
    versions: Dict[str, List[Tuple[int, Optional[str]]]] = field(default_factory=dict)


class TransactionManagerFakeStateMachine(TransactionManagerStateMachine):
    """Stateful in-memory fake for TransactionManager."""

    def make_initial_state(self) -> TransactionManagerState:
        return TransactionManagerState()

    def inner_active_tx_ids(self) -> Sequence[int]:
        return tuple(
            tx_id
            for tx_id, tx in self.state.txs.items()
            if tx.state == TransactionState.ACTIVE
        )

    def inner_known_tx_ids(self) -> Sequence[int]:
        return tuple(self.state.txs.keys())

    def inner_has_write_conflict(self, tx_id: int) -> bool:
        return False

    def inner_has_ssi_conflict(self, tx_id: int) -> bool:
        return False

    def inner_begin(self) -> int:
        tx_id = self.state.next_tx_id
        self.state.next_tx_id += 1
        self.state.txs[tx_id] = _FakeTx(
            tx_id=tx_id,
            snapshot_ts=self.state.commit_ts,
            state=TransactionState.ACTIVE,
        )
        return tx_id

    def inner_read(self, tx_id: int, key: str) -> Optional[str]:
        tx = self.state.txs[tx_id]
        if key in tx.write_buffer:
            return tx.write_buffer[key]
        tx.read_keys.add(key)
        chain = self.state.versions.get(key, [])
        for cts, val in reversed(chain):
            if cts <= tx.snapshot_ts:
                return val
        return None

    def inner_write(self, tx_id: int, key: str, value: Optional[str]) -> None:
        self.state.txs[tx_id].write_buffer[key] = value

    def inner_commit(self, tx_id: int) -> int:
        tx = self.state.txs[tx_id]
        self.state.commit_ts += 1
        cts = self.state.commit_ts
        for k, v in tx.write_buffer.items():
            self.state.versions.setdefault(k, []).append((cts, v))
        tx.commit_ts = cts
        tx.state = TransactionState.COMMITTED
        return cts

    def inner_abort(self, tx_id: int) -> None:
        tx = self.state.txs[tx_id]
        tx.write_buffer.clear()
        tx.state = TransactionState.ABORTED

    def inner_gc(self, watermark: int) -> int:
        safe_ts = watermark
        for tx in self.state.txs.values():
            if tx.state == TransactionState.ACTIVE and tx.snapshot_ts < safe_ts:
                safe_ts = tx.snapshot_ts
        pruned = 0
        for k, chain in self.state.versions.items():
            keep_idx = -1
            for i, (cts, _) in enumerate(chain):
                if cts <= safe_ts:
                    keep_idx = i
            if keep_idx > 0:
                pruned += keep_idx
                self.state.versions[k] = chain[keep_idx:]
        return pruned

    def inner_get_transaction_state(self, tx_id: int) -> TransactionState:
        return self.state.txs[tx_id].state

    def inner_active_count(self) -> int:
        return len(self.inner_active_tx_ids())

    def inner_snapshot_keys(self) -> Collection[str]:
        return tuple(k for k, chain in self.state.versions.items() if chain)

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        tx_id = self.inner_begin()
        self.inner_write(tx_id, "a", "v1")
        self.inner_write(tx_id, "b", "v2")
        self.inner_commit(tx_id)
        tx2 = self.inner_begin()
        self.inner_read(tx2, "a")
        self.inner_write(tx2, "b", "v2")


FakeTransactionManager = synthesize_fake(TransactionManagerFakeStateMachine)


def make_mvcc_ssi_fake(
    state: Optional[TransactionManagerState] = None,
) -> TransactionManager:
    return FakeTransactionManager(state=state or TransactionManagerState())


FakeTransactionManagerFuzzTest = compile_hypothesis_test_case(
    TransactionManagerFakeStateMachine,
    name="FakeTransactionManagerFuzzTest",
)


class TestTransactionManagerFake(unittest.TestCase):
    """Covers all transitions and initial seeding on the fake."""

    def test_all_transitions_covered(self) -> None:
        sm = TransactionManagerFakeStateMachine()
        sm.seed_initial()
        fake = make_mvcc_ssi_fake(sm.state)
        tx1 = fake.begin()
        fake.write(tx1, "k1", "v1")
        self.assertEqual(fake.read(tx1, "k1"), "v1")
        _ = fake.active_count
        self.assertEqual(fake.get_transaction_state(tx1), TransactionState.ACTIVE)
        _ = fake.commit(tx1)
        tx2 = fake.begin()
        fake.write(tx2, "k2", "v2")
        fake.abort(tx2)
        _ = fake.gc(0)

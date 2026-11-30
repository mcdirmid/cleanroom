"""In-memory MVCC and Serializable Snapshot Isolation transaction manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Collection, Dict, List, Optional, Sequence, Set, Tuple
from support.lib.lifecycle import singleton
from . import mvcc_ssi


@dataclass(frozen=True)
class VersionRecord:
    """Committed multi-version record for a key."""

    tx_id: int
    commit_ts: int
    key: str
    value: Optional[str]


@dataclass
class _TxRecord:
    tx_id: int
    snapshot_ts: int
    state: mvcc_ssi.TransactionState
    commit_ts: Optional[int] = None
    read_keys: Set[str] = field(default_factory=set)
    write_buffer: Dict[str, Optional[str]] = field(default_factory=dict)
    in_conflict: bool = False
    out_conflict: bool = False


@singleton
class TransactionManagerImpl(mvcc_ssi.TransactionManager):
    """Concrete in-memory MVCC and SSI transaction manager."""

    tier = "system"

    def __init__(self) -> None:
        self._next_tx_id: int = 1
        self._commit_ts: int = 0
        self._txs: Dict[int, _TxRecord] = {}
        self._versions: Dict[str, List[VersionRecord]] = {}

    def _require_active(self, tx_id: int) -> _TxRecord:
        tx = self._txs.get(tx_id)
        if tx is None or tx.state != mvcc_ssi.TransactionState.ACTIVE:
            raise mvcc_ssi.TransactionNotFoundError(
                message=f"Transaction {tx_id} is not active.",
                tx_id=tx_id,
            )
        return tx

    def begin(self) -> int:
        tx_id = self._next_tx_id
        self._next_tx_id += 1
        self._txs[tx_id] = _TxRecord(
            tx_id=tx_id,
            snapshot_ts=self._commit_ts,
            state=mvcc_ssi.TransactionState.ACTIVE,
        )
        return tx_id

    def read(self, tx_id: int, key: str) -> Optional[str]:
        tx = self._require_active(tx_id)
        if key in tx.write_buffer:
            return tx.write_buffer[key]
        tx.read_keys.add(key)
        chain = self._versions.get(key, [])
        for rec in reversed(chain):
            if rec.commit_ts <= tx.snapshot_ts:
                return rec.value
        return None

    def write(self, tx_id: int, key: str, value: Optional[str]) -> None:
        tx = self._require_active(tx_id)
        tx.write_buffer[key] = value

    def commit(self, tx_id: int) -> int:
        tx = self._require_active(tx_id)
        write_keys = set(tx.write_buffer.keys())

        # First-Committer-Wins check (pure precondition)
        for key in write_keys:
            chain = self._versions.get(key, [])
            if chain and chain[-1].commit_ts > tx.snapshot_ts:
                raise mvcc_ssi.WriteConflictError(
                    message=f"Write conflict on key '{key}' for tx {tx_id}.",
                    tx_id=tx_id,
                    key=key,
                )

        # SSI two-edge rw-antidependency check against concurrent committed txs
        new_in = tx.in_conflict
        new_out = tx.out_conflict
        concurrent_committed = [
            other
            for other in self._txs.values()
            if other.tx_id != tx.tx_id
            and other.state == mvcc_ssi.TransactionState.COMMITTED
            and other.commit_ts is not None
            and other.commit_ts > tx.snapshot_ts
        ]
        rw_into_tx: List[_TxRecord] = []
        rw_out_of_tx: List[_TxRecord] = []
        for other in concurrent_committed:
            other_writes = set(other.write_buffer.keys())
            if tx.read_keys & other_writes:
                new_out = True
                rw_out_of_tx.append(other)
            if other.read_keys & write_keys:
                new_in = True
                rw_into_tx.append(other)

        # Reject if committing tx creates a dangerous 2-edge rw-structure (pure precondition)
        if (new_in and new_out) or any(o.in_conflict for o in rw_out_of_tx) or any(o.out_conflict for o in rw_into_tx):
            raise mvcc_ssi.SerializationError(
                message=f"Serialization failure (write skew) for tx {tx_id}.",
                tx_id=tx_id,
            )

        # Propagate conflict flags to concurrent committed peers
        for other in rw_out_of_tx:
            other.in_conflict = True
        for other in rw_into_tx:
            other.out_conflict = True
        tx.in_conflict = new_in
        tx.out_conflict = new_out

        # Atomic publish
        self._commit_ts += 1
        cts = self._commit_ts
        for key, val in tx.write_buffer.items():
            self._versions.setdefault(key, []).append(
                VersionRecord(
                    tx_id=tx.tx_id,
                    commit_ts=cts,
                    key=key,
                    value=val,
                )
            )
        tx.commit_ts = cts
        tx.state = mvcc_ssi.TransactionState.COMMITTED
        return cts

    def abort(self, tx_id: int) -> None:
        tx = self._require_active(tx_id)
        tx.write_buffer.clear()
        tx.state = mvcc_ssi.TransactionState.ABORTED

    def gc(self, watermark: int) -> int:
        if watermark < 0:
            raise mvcc_ssi.InvalidWatermarkError(
                message=f"Watermark {watermark} must be non-negative.",
                watermark=watermark,
            )
        safe_ts = watermark
        for tx in self._txs.values():
            if tx.state == mvcc_ssi.TransactionState.ACTIVE and tx.snapshot_ts < safe_ts:
                safe_ts = tx.snapshot_ts

        pruned = 0
        for key, chain in self._versions.items():
            latest_vis_idx = -1
            for i, rec in enumerate(chain):
                if rec.commit_ts <= safe_ts:
                    latest_vis_idx = i
            if latest_vis_idx > 0:
                pruned += latest_vis_idx
                self._versions[key] = chain[latest_vis_idx:]
        return pruned

    def get_transaction_state(self, tx_id: int) -> mvcc_ssi.TransactionState:
        tx = self._txs.get(tx_id)
        if tx is None:
            raise mvcc_ssi.TransactionNotFoundError(
                message=f"Unknown transaction {tx_id}.",
                tx_id=tx_id,
            )
        return tx.state

    @property
    def active_count(self) -> int:
        return sum(
            1
            for tx in self._txs.values()
            if tx.state == mvcc_ssi.TransactionState.ACTIVE
        )

    def snapshot_keys(self) -> Collection[str]:
        return [k for k, chain in self._versions.items() if chain]

    def active_tx_ids(self) -> Sequence[int]:
        return tuple(
            tx.tx_id
            for tx in self._txs.values()
            if tx.state == mvcc_ssi.TransactionState.ACTIVE
        )

    def known_tx_ids(self) -> Sequence[int]:
        return tuple(self._txs.keys())

    def has_write_conflict(self, tx_id: int) -> bool:
        tx = self._txs.get(tx_id)
        if tx is None or tx.state != mvcc_ssi.TransactionState.ACTIVE:
            return False
        for key in tx.write_buffer:
            chain = self._versions.get(key, [])
            if chain and chain[-1].commit_ts > tx.snapshot_ts:
                return True
        return False

    def has_ssi_conflict(self, tx_id: int) -> bool:
        tx = self._txs.get(tx_id)
        if tx is None or tx.state != mvcc_ssi.TransactionState.ACTIVE:
            return False
        write_keys = set(tx.write_buffer.keys())
        new_in = tx.in_conflict
        new_out = tx.out_conflict
        concurrent_committed = [
            other
            for other in self._txs.values()
            if other.tx_id != tx.tx_id
            and other.state == mvcc_ssi.TransactionState.COMMITTED
            and other.commit_ts is not None
            and other.commit_ts > tx.snapshot_ts
        ]
        rw_into_tx: List[_TxRecord] = []
        rw_out_of_tx: List[_TxRecord] = []
        for other in concurrent_committed:
            other_writes = set(other.write_buffer.keys())
            if tx.read_keys & other_writes:
                new_out = True
                rw_out_of_tx.append(other)
            if other.read_keys & write_keys:
                new_in = True
                rw_into_tx.append(other)
        return (
            (new_in and new_out)
            or any(o.in_conflict for o in rw_out_of_tx)
            or any(o.out_conflict for o in rw_into_tx)
        )

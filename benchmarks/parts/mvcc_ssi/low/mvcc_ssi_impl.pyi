"""Implementation specification for the MVCC + SSI key-value transaction manager."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Optional, Sequence, Tuple
from support.lib.framework import data_type, operation, override, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier
import mvcc_ssi


@data_type
@dataclass(frozen=True)
class VersionRecord:
    """Committed multi-version record for a key.

    Args:
        tx_id: Committing transaction identifier.
        commit_ts: Monotonic commit timestamp.
        key: Key identifier.
        value: Committed string value, or None for deletion tombstone.
    """

    tx_id: int
    commit_ts: int
    key: str
    value: Optional[str]


@singleton_type("system")
class TransactionManagerImpl(mvcc_ssi.TransactionManager, Singleton[SystemTier]):
    """Concrete in-memory MVCC and SSI transaction manager implementation.

    INVARIANTS:
    - Maintains monotonic transaction identifiers and commit timestamps, per-key ordered committed VersionRecord histories, and per-transaction read-set and write-buffer state.

    GROUNDING:
    - Initializes monotonic transaction and commit timestamp counters to 0 with empty committed version histories.
    """

    @override
    @operation
    def begin(self) -> int:
        """Allocates a new active transaction pinned to the current commit timestamp."""
        ...

    @override
    @operation
    def read(self, tx_id: int, key: str) -> Optional[str]:
        """Reads key using read-your-own-writes then snapshot visibility.

        GROUNDING:
        - Resolves visible values from tx_id's private write buffer before scanning committed VersionRecord entries at or below tx_id's snapshot timestamp.
        """
        ...

    @override
    @operation
    def write(self, tx_id: int, key: str, value: Optional[str]) -> None:
        """Buffers write or None tombstone privately for tx_id."""
        ...

    @override
    @operation
    def commit(self, tx_id: int) -> int:
        """Enforces first-committer-wins and SSI write-skew detection before publishing.

        GROUNDING:
        - Evaluates first-committer-wins before two-edge rw-antidependency cycle detection, publishing VersionRecord entries atomically only when both checks pass.
        """
        ...

    @override
    @operation
    def abort(self, tx_id: int) -> None:
        """Aborts active transaction and discards its write buffer."""
        ...

    @override
    @operation
    def gc(self, watermark: int) -> int:
        """Reclaims superseded committed versions safely below watermark and active snapshots.

        GROUNDING:
        - Retains the latest VersionRecord at or before min(watermark, min_active_snapshot_ts) and all newer VersionRecord entries per key.
        """
        ...

    @override
    @operation
    def get_transaction_state(self, tx_id: int) -> mvcc_ssi.TransactionState:
        """Returns transaction lifecycle state for a known tx_id."""
        ...

    @override
    @property
    def active_count(self) -> int:
        """Counts active transactions."""
        ...

    @override
    @test_only
    @operation
    def snapshot_keys(self) -> Collection[str]:
        """Returns keys with retained committed versions."""
        ...

    @override
    @test_only
    @operation
    def active_tx_ids(self) -> Sequence[int]:
        """Returns identifiers of all active transactions."""
        ...

    @override
    @test_only
    @operation
    def known_tx_ids(self) -> Sequence[int]:
        """Returns all allocated transaction identifiers."""
        ...

    @override
    @test_only
    @operation
    def has_write_conflict(self, tx_id: int) -> bool:
        """Checks concurrent write-write conflict status for tx_id."""
        ...

    @override
    @test_only
    @operation
    def has_ssi_conflict(self, tx_id: int) -> bool:
        """Checks two-edge rw-antidependency conflict status for tx_id."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-17T15:30:25Z
# LAST_CHANGED: 2026-11-17T07:32:26Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
# --- END AUTOFAB METADATA ---

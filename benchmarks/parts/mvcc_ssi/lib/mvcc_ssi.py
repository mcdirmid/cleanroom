"""Interface definitions for the MVCC + SSI key-value transaction manager."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Collection, Optional, Protocol, Sequence, Tuple
from support.lib.lifecycle import Singleton, SystemTier


class TransactionState(enum.Enum):
    """Lifecycle state of an MVCC transaction."""

    ACTIVE = "active"
    COMMITTED = "committed"
    ABORTED = "aborted"


@dataclass
class MVCCError(Exception):
    """Base exception for MVCC transaction manager contract errors."""

    message: str

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


@dataclass
class TransactionNotFoundError(MVCCError):
    """Raised when referencing an unknown or non-active transaction identifier."""

    tx_id: int


@dataclass
class WriteConflictError(MVCCError):
    """Raised on commit when first-committer-wins detects a concurrent write-write conflict."""

    tx_id: int
    key: str


@dataclass
class SerializationError(MVCCError):
    """Raised on commit when SSI detects a dangerous two-edge rw-antidependency structure."""

    tx_id: int


@dataclass
class InvalidWatermarkError(MVCCError):
    """Raised when a negative garbage collection watermark is supplied."""

    watermark: int


class TransactionManager(Singleton[SystemTier], Protocol):
    """Multi-Version Concurrency Control and Serializable Snapshot Isolation transaction manager."""

    def begin(self) -> int: ...

    def read(self, tx_id: int, key: str) -> Optional[str]: ...

    def write(self, tx_id: int, key: str, value: Optional[str]) -> None: ...

    def commit(self, tx_id: int) -> int: ...

    def abort(self, tx_id: int) -> None: ...

    def gc(self, watermark: int) -> int: ...

    def get_transaction_state(self, tx_id: int) -> TransactionState: ...

    @property
    def active_count(self) -> int: ...

    def snapshot_keys(self) -> Collection[str]: ...

    def active_tx_ids(self) -> Sequence[int]: ...

    def known_tx_ids(self) -> Sequence[int]: ...

    def has_write_conflict(self, tx_id: int) -> bool: ...

    def has_ssi_conflict(self, tx_id: int) -> bool: ...

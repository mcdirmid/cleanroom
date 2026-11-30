"""Interface definitions for the Write-Ahead Logged B+Tree storage engine."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Optional, Protocol, Sequence, Tuple
from support.lib.lifecycle import Singleton, SystemTier


class WalOpKind(enum.Enum):
    """Kind of record in the Write-Ahead Log."""

    BEGIN = "begin"
    PUT = "put"
    DELETE = "delete"
    COMMIT = "commit"
    ABORT = "abort"
    CHECKPOINT = "checkpoint"


@dataclass
class StorageError(Exception):
    """Base exception for WAL B+Tree storage engine contract errors."""

    message: str

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


@dataclass
class InvalidRangeError(StorageError):
    """Raised when range_scan receives start_key > end_key."""

    start_key: str
    end_key: str


@dataclass
class TransactionError(StorageError):
    """Raised when referencing an unknown or non-active transaction identifier."""

    tx_id: int


@dataclass
class InvalidOrderError(StorageError):
    """Raised when configuring a B+Tree order smaller than 3."""

    order: int


@dataclass(frozen=True)
class WalRecord:
    """Immutable Write-Ahead Log entry."""

    lsn: int
    tx_id: int
    op: WalOpKind
    key: Optional[str]
    value: Optional[str]


class BTreeStorageEngine(Singleton[SystemTier], Protocol):
    """Ordered B+Tree storage engine with Write-Ahead Log recovery."""

    def configure_order(self, order: int) -> None: ...

    def get(self, key: str) -> Optional[str]: ...

    def put(self, key: str, value: str, tx_id: Optional[int] = None) -> None: ...

    def delete(self, key: str, tx_id: Optional[int] = None) -> bool: ...

    def range_scan(self, start_key: str, end_key: str) -> Sequence[Tuple[str, str]]: ...

    def begin_tx(self) -> int: ...

    def commit_tx(self, tx_id: int) -> int: ...

    def abort_tx(self, tx_id: int) -> None: ...

    def checkpoint(self) -> int: ...

    def simulate_crash(self) -> None: ...

    def recover(self) -> int: ...

    @property
    def tree_height(self) -> int: ...

    @property
    def key_count(self) -> int: ...

    def wal_records(self) -> Sequence[WalRecord]: ...

    def is_tree_balanced(self) -> bool: ...

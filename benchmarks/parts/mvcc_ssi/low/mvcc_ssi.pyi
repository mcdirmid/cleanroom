"""Low-level specification for the MVCC + SSI key-value transaction manager."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Collection, Optional, Protocol, Sequence, Tuple
from support.lib.framework import data_type, operation, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier


class TransactionState(enum.Enum):
    """Lifecycle state of an MVCC transaction."""

    ACTIVE = "active"
    COMMITTED = "committed"
    ABORTED = "aborted"


@data_type
@dataclass(frozen=True)
class MVCCError(Exception):
    """Base exception for MVCC transaction manager contract errors.

    Args:
        message: Diagnostic description of the error.
    """

    message: str


@data_type
@dataclass(frozen=True)
class TransactionNotFoundError(MVCCError):
    """Raised when referencing an unknown or non-active transaction identifier.

    Args:
        message: Diagnostic description of the error.
        tx_id: Referenced transaction identifier.
    """

    tx_id: int


@data_type
@dataclass(frozen=True)
class WriteConflictException(Exception):
    """Operational exception raised on commit when a concurrent write-write conflict is detected.

    Args:
        message: Diagnostic description of the conflict.
        tx_id: Conflicting transaction identifier.
        key: Conflicting key identifier.
    """

    message: str
    tx_id: int
    key: str


@data_type
@dataclass(frozen=True)
class SerializationException(Exception):
    """Operational exception raised on commit when a dangerous two-edge rw-antidependency structure is detected.

    Args:
        message: Diagnostic description of the serialization conflict.
        tx_id: Transaction identifier rejected to preserve serializability.
    """

    message: str
    tx_id: int


@data_type
@dataclass(frozen=True)
class InvalidWatermarkError(MVCCError):
    """Raised when a negative garbage collection watermark is supplied.

    Args:
        message: Diagnostic description of the error.
        watermark: Invalid watermark timestamp.
    """

    watermark: int


@singleton_type("system")
class TransactionManager(Singleton[SystemTier], Protocol):
    """Multi-Version Concurrency Control and Serializable Snapshot Isolation transaction manager."""

    @operation
    def begin(self) -> int:
        """Begins a new snapshot-isolated transaction.

        Returns:
            Unique positive transaction identifier.

        POSTCONDITIONS:
        - [slug:mvcc.begin.monotonic_id]: MUST allocate a strictly increasing unique positive tx_id and record state ACTIVE.
        - [slug:mvcc.begin.snapshot_isolation]: MUST pin the transaction snapshot timestamp to the latest committed timestamp at begin time.
        """
        ...

    @operation
    def read(self, tx_id: int, key: str) -> Optional[str]:
        """Reads the value of key visible to tx_id.

        Args:
            tx_id: Active transaction identifier.
            key: Key identifier to read.

        Returns:
            Visible string value, or None if absent or deleted by tombstone.

        PRECONDITIONS:
        - [slug:mvcc.read.active_tx]: MUST ensure tx_id exists and is in TransactionState.ACTIVE (checked precondition; raises TransactionNotFoundError on violation).

        POSTCONDITIONS:
        - [slug:mvcc.read.own_writes]: MUST return tx_id's own buffered write or None tombstone when key is in tx_id's write buffer.
        - [slug:mvcc.read.snapshot_visibility]: MUST otherwise return the value of the latest committed version of key with commit_ts <= tx_id's snapshot timestamp (or None if none exists) and record key in tx_id's read set.
        """
        ...

    @operation
    def write(self, tx_id: int, key: str, value: Optional[str]) -> None:
        """Buffers a key write or deletion tombstone in tx_id's private write set.

        Args:
            tx_id: Active transaction identifier.
            key: Key identifier to write.
            value: String value to store, or None for a deletion tombstone.

        PRECONDITIONS:
        - [slug:mvcc.write.active_tx]: MUST ensure tx_id exists and is in TransactionState.ACTIVE (checked precondition; raises TransactionNotFoundError on violation).

        POSTCONDITIONS:
        - [slug:mvcc.write.buffered_only]: MUST buffer the write privately for tx_id without making it visible to other transactions prior to commit.
        """
        ...

    @operation
    def commit(self, tx_id: int) -> int:
        """Validates conflicts and atomically commits tx_id.

        Args:
            tx_id: Active transaction identifier.

        Returns:
            Assigned monotonic commit timestamp.

        PRECONDITIONS:
        - [slug:mvcc.commit.active_tx]: MUST ensure tx_id exists and is in TransactionState.ACTIVE (checked precondition; raises TransactionNotFoundError on violation).

        POSTCONDITIONS:
        - [slug:mvcc.commit.first_committer_wins]: MUST raise WriteConflictException without publishing versions or mutating transaction state if any key in tx_id's write set was committed by another transaction with commit_ts > tx_id's snapshot timestamp.
        - [slug:mvcc.commit.ssi_write_skew]: MUST raise SerializationException without publishing versions or mutating transaction state if committing tx_id creates a dangerous two-edge rw-antidependency structure across concurrent transactions (specifically, tx_id has both an incoming rw-antidependency edge from a concurrent transaction T_in that read a key written by tx_id and an outgoing rw-antidependency edge to a concurrent transaction T_out that wrote/commits a key read by tx_id, including two-transaction write-skew cycles where T_in == T_out and active/committed concurrent readers or writers).
        - [slug:mvcc.commit.atomic_publish]: MUST otherwise assign a strictly increasing commit_ts, publish all buffered writes at commit_ts, and transition tx_id to TransactionState.COMMITTED.
        """
        ...

    @operation
    def abort(self, tx_id: int) -> None:
        """Aborts an active transaction and discards its buffered writes.

        Args:
            tx_id: Active transaction identifier.

        PRECONDITIONS:
        - [slug:mvcc.abort.active_tx]: MUST ensure tx_id exists and is in TransactionState.ACTIVE (checked precondition; raises TransactionNotFoundError on violation).

        POSTCONDITIONS:
        - [slug:mvcc.abort.discard_writes]: MUST discard all buffered writes and transition tx_id to TransactionState.ABORTED.
        """
        ...

    @operation
    def gc(self, watermark: int) -> int:
        """Prunes obsolete committed versions up to watermark.

        Args:
            watermark: Non-negative timestamp watermark.

        Returns:
            Number of pruned version records.

        PRECONDITIONS:
        - [slug:mvcc.gc.valid_watermark]: MUST ensure watermark >= 0 (checked precondition; raises InvalidWatermarkError on violation).

        POSTCONDITIONS:
        - [slug:mvcc.gc.preserve_visible]: MUST retain for each key at least the latest committed version at or before min(watermark, min_active_snapshot_ts) and all versions newer than that bound, pruning only strictly older superseded versions.
        """
        ...

    @operation
    def get_transaction_state(self, tx_id: int) -> TransactionState:
        """Returns the current lifecycle state of tx_id.

        Args:
            tx_id: Transaction identifier.

        PRECONDITIONS:
        - [slug:mvcc.state.known_tx]: MUST ensure tx_id was previously allocated by begin (checked precondition; raises TransactionNotFoundError on violation).
        """
        ...

    @property
    def active_count(self) -> int:
        """Returns the number of currently active transactions.

        POSTCONDITIONS:
        - [slug:mvcc.state.accurate_count]: MUST equal the count of transactions currently in TransactionState.ACTIVE.
        """
        ...

    @test_only
    @operation
    def snapshot_keys(self) -> Collection[str]:
        """Returns all keys that currently have at least one committed version record."""
        ...

    @test_only
    @operation
    def active_tx_ids(self) -> Sequence[int]:
        """Returns identifiers of all currently active transactions."""
        ...

    @test_only
    @operation
    def known_tx_ids(self) -> Sequence[int]:
        """Returns all transaction identifiers allocated by begin."""
        ...

    @test_only
    @operation
    def has_write_conflict(self, tx_id: int) -> bool:
        """Returns True iff committing tx_id would trigger a WriteConflictException."""
        ...

    @test_only
    @operation
    def has_ssi_conflict(self, tx_id: int) -> bool:
        """Returns True iff committing tx_id would trigger a SerializationException."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-17T15:30:25Z
# LAST_CHANGED: 2026-11-17T07:32:26Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
# --- END AUTOFAB METADATA ---

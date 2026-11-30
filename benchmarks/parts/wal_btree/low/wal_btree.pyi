"""Low-level specification for the ordered, crash-recoverable transactional key-value storage engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol, Sequence, Tuple
from support.lib.framework import data_type, operation, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier


@data_type
@dataclass(frozen=True)
class StorageError(Exception):
    """Base contract error for ordered transactional storage engine precondition violations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str


@data_type
@dataclass(frozen=True)
class InvalidRangeError(StorageError):
    """Raised when range_scan receives start_key > end_key.

    Args:
        message: Diagnostic description of the error.
        start_key: Lower bound key.
        end_key: Upper bound key.
    """

    start_key: str
    end_key: str


@data_type
@dataclass(frozen=True)
class TransactionError(StorageError):
    """Raised when referencing an unknown or non-active transaction identifier.

    Args:
        message: Diagnostic description of the error.
        tx_id: Invalid transaction identifier.
    """

    tx_id: int


@singleton_type("system")
class BTreeStorageEngine(Singleton[SystemTier], Protocol):
    """Client-facing ordered, crash-recoverable transactional key-value storage engine."""

    @operation
    def get(self, key: str) -> Optional[str]:
        """Returns the committed value for key, or None if absent.

        POSTCONDITIONS:
        - [slug:wal_btree.get.committed_lookup]: MUST return the latest committed value for key, or None if absent or deleted.
        """
        ...

    @operation
    def put(self, key: str, value: str, tx_id: Optional[int] = None) -> None:
        """Inserts or updates key -> value, either auto-committed or inside tx_id.

        Args:
            key: Key to insert or update.
            value: String value to store.
            tx_id: Optional active transaction identifier; auto-commits when None.

        PRECONDITIONS:
        - [slug:wal_btree.put.valid_tx]: MUST ensure tx_id is active whenever tx_id is not None (checked precondition; raises TransactionError on violation).

        POSTCONDITIONS:
        - [slug:wal_btree.put.visible_or_buffered]: WHEN tx_id is None, MUST immediately commit key -> value to the committed store; WHEN tx_id is active, MUST buffer key -> value privately without altering committed state prior to commit_tx.
        """
        ...

    @operation
    def delete(self, key: str, tx_id: Optional[int] = None) -> bool:
        """Deletes key from the store, either auto-committed or inside tx_id.

        Args:
            key: Key to delete.
            tx_id: Optional active transaction identifier; auto-commits when None.

        Returns:
            True if key existed in the visible view prior to deletion, else False.

        PRECONDITIONS:
        - [slug:wal_btree.delete.valid_tx]: MUST ensure tx_id is active whenever tx_id is not None (checked precondition; raises TransactionError on violation).

        POSTCONDITIONS:
        - [slug:wal_btree.delete.remove_if_present]: WHEN key exists in the visible view, MUST return True and remove key (immediately if tx_id is None, or buffered for tx_id); WHEN key is absent from the visible view, MUST return False without mutating committed or buffered state.
        """
        ...

    @operation
    def range_scan(self, start_key: str, end_key: str) -> Sequence[Tuple[str, str]]:
        """Returns sorted committed (key, value) pairs with start_key <= key <= end_key.

        Args:
            start_key: Inclusive lower key bound.
            end_key: Inclusive upper key bound.

        PRECONDITIONS:
        - [slug:wal_btree.scan.valid_bounds]: MUST ensure start_key <= end_key (checked precondition; raises InvalidRangeError on violation).

        POSTCONDITIONS:
        - [slug:wal_btree.scan.inclusive_sorted]: MUST return all committed entries in [start_key, end_key] ordered strictly ascending by key.
        """
        ...

    @operation
    def begin_tx(self) -> int:
        """Starts a new active transaction and returns its unique positive tx_id.

        POSTCONDITIONS:
        - [slug:wal_btree.tx.begin_active]: MUST allocate a unique strictly increasing positive tx_id and record it as active.
        """
        ...

    @operation
    def commit_tx(self, tx_id: int) -> None:
        """Commits an active transaction atomically.

        Args:
            tx_id: Active transaction identifier.

        PRECONDITIONS:
        - [slug:wal_btree.tx.commit_valid_active]: MUST ensure tx_id exists and is currently active (checked precondition; raises TransactionError on violation).

        POSTCONDITIONS:
        - [slug:wal_btree.tx.atomic_commit]: MUST apply all buffered mutations of tx_id atomically to the committed store and mark tx_id inactive.
        """
        ...

    @operation
    def abort_tx(self, tx_id: int) -> None:
        """Aborts an active transaction and discards its buffered mutations.

        Args:
            tx_id: Active transaction identifier.

        PRECONDITIONS:
        - [slug:wal_btree.tx.abort_valid_active]: MUST ensure tx_id exists and is currently active (checked precondition; raises TransactionError on violation).

        POSTCONDITIONS:
        - [slug:wal_btree.tx.abort_discards]: MUST discard buffered mutations without altering the committed store and mark tx_id inactive.
        """
        ...

    @operation
    def simulate_crash(self) -> None:
        """Simulates volatile failure, discarding active uncommitted transaction state.

        POSTCONDITIONS:
        - [slug:wal_btree.crash.clears_active]: MUST clear all active uncommitted transaction state.
        """
        ...

    @operation
    def recover(self) -> None:
        """Restores durable committed state idempotently across repeated calls.

        POSTCONDITIONS:
        - [slug:wal_btree.recovery.idempotent_committed]: MUST reconstruct the exact committed key-value state excluding all uncommitted or aborted transactions, idempotently across repeated recover() calls.
        """
        ...

    @property
    def key_count(self) -> int:
        """Returns the number of committed keys currently stored."""
        ...

    @test_only
    @operation
    def active_tx_ids(self) -> Sequence[int]:
        """Returns identifiers of all currently active transactions."""
        ...

    @test_only
    @operation
    def durable_committed_items(self) -> Sequence[Tuple[str, str]]:
        """Returns all durably committed (key, value) pairs reconstructible by recover() in strictly ascending key order."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-17T19:40:27Z
# LAST_CHANGED: 2026-11-17T18:45:00Z
# CHANGE: Refactor wal_btree.pyi to client-only interface without leaking B+Tree or WAL internals
# SPEC_QA_AUDIT: 2026-11-17T19:40:27Z
# --- END AUTOFAB METADATA ---

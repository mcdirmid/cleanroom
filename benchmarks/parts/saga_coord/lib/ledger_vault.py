"""Interface protocol and data types for ledger_vault."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import NewType, Optional, Protocol

from pretense import PretenseSpecificationError
from support.lib.framework import data_type, operation, poly_type, test_only
from support.lib.lifecycle import InTier, SystemTier

AccountId = NewType("AccountId", str)
CurrencyCode = NewType("CurrencyCode", str)
HoldId = NewType("HoldId", str)


class HoldStatus(Enum):
    """Lifecycle status of an escrow hold."""

    HELD = "held"
    CAPTURED = "captured"
    RELEASED = "released"
    REFUNDED = "refunded"
    EXPIRED = "expired"


@data_type
@dataclass(frozen=True)
class HoldRecord:
    """Immutable record describing an escrow hold."""

    hold_id: HoldId
    account_id: AccountId
    currency: CurrencyCode
    amount: int
    status: HoldStatus


@data_type
class LedgerVaultError(PretenseSpecificationError):
    """Base contract error for ledger vault operations."""


@data_type
class InvalidAmountError(LedgerVaultError):
    """Raised when a hold amount is not positive."""


@data_type
class DuplicateHoldError(LedgerVaultError):
    """Raised when placing a hold with an already-registered hold_id."""


@data_type
class InsufficientFundsError(LedgerVaultError):
    """Raised when available balance is insufficient for the requested hold."""


@data_type
class UnknownHoldError(LedgerVaultError):
    """Raised when referencing an unregistered hold_id."""


@data_type
class HoldExpiredError(LedgerVaultError):
    """Raised when operating on an expired hold."""


@data_type
class InvalidHoldStateError(LedgerVaultError):
    """Raised when a hold transition is incompatible with its current status."""


@data_type
class VaultUnavailableException(Exception):
    """Operational exception raised when the escrow backend is unavailable."""


@poly_type
class LedgerVault(InTier[SystemTier], Protocol):
    """Multi-currency escrow service in the system tier."""

    @operation
    def hold(
        self,
        hold_id: HoldId,
        account_id: AccountId,
        currency: CurrencyCode,
        amount: int,
    ) -> HoldRecord:
        """Place an escrow hold on an account's currency balance."""
        ...

    @operation
    def capture(self, hold_id: HoldId) -> HoldRecord:
        """Capture a held escrow."""
        ...

    @operation
    def release(self, hold_id: HoldId) -> HoldRecord:
        """Release a held escrow back to available balance."""
        ...

    @operation
    def refund(self, hold_id: HoldId) -> HoldRecord:
        """Refund a captured escrow back to available balance."""
        ...

    @test_only
    @operation
    def available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int:
        """Return available balance for account_id and currency."""
        ...

    @test_only
    @operation
    def hold_exists(self, hold_id: HoldId) -> bool:
        """Return True when hold_id is registered."""
        ...

    @test_only
    @operation
    def hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
        """Return current HoldStatus for hold_id, or None when unknown."""
        ...

    @test_only
    @operation
    def held_amount(self, hold_id: HoldId) -> int:
        """Return held amount for hold_id, or 0 when unknown."""
        ...

    @test_only
    @operation
    def is_available(self) -> bool:
        """Return True when the ledger vault backend is available."""
        ...

    @test_only
    @operation
    def total_holds(self) -> int:
        """Return total number of registered holds."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

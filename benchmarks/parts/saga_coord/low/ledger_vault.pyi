"""Low-level interface specification for ledger_vault."""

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
    """Immutable record describing an escrow hold.

    Args:
        hold_id: Unique hold identifier.
        account_id: Account identifier owning the funds.
        currency: Currency code for the hold.
        amount: Positive held amount.
        status: Current hold lifecycle status.
    """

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
        """Place an escrow hold on an account's currency balance.

        PRECONDITIONS:
            - [slug:ledger_vault.hold.invalid_amount]: WHEN amount <= 0, MUST raise InvalidAmountError.
            - [slug:ledger_vault.hold.duplicate_hold]: WHEN self.hold_exists(hold_id), MUST raise DuplicateHoldError.
            - [slug:ledger_vault.hold.insufficient_funds]: WHEN self.available_balance(account_id, currency) < amount, MUST raise InsufficientFundsError.

        POSTCONDITIONS:
            - [slug:ledger_vault.hold.unavailable]: WHEN not self.is_available(), MUST raise VaultUnavailableException leaving balances and holds unchanged.
            - [slug:ledger_vault.hold.held]: MUST deduct amount from available_balance(account_id, currency) and record hold_id in HELD status.
            - [slug:ledger_vault.hold.return]: MUST return the created HoldRecord.
        """
        ...

    @operation
    def capture(self, hold_id: HoldId) -> HoldRecord:
        """Capture a held escrow.

        PRECONDITIONS:
            - [slug:ledger_vault.capture.unknown_hold]: WHEN not self.hold_exists(hold_id), MUST raise UnknownHoldError.
            - [slug:ledger_vault.capture.expired]: WHEN self.hold_status(hold_id) == HoldStatus.EXPIRED, MUST raise HoldExpiredError.
            - [slug:ledger_vault.capture.invalid_state]: WHEN self.hold_status(hold_id) != HoldStatus.HELD, MUST raise InvalidHoldStateError.

        POSTCONDITIONS:
            - [slug:ledger_vault.capture.unavailable]: WHEN not self.is_available(), MUST raise VaultUnavailableException leaving hold status unchanged.
            - [slug:ledger_vault.capture.captured]: MUST transition hold_id to CAPTURED status and return the updated HoldRecord.
        """
        ...

    @operation
    def release(self, hold_id: HoldId) -> HoldRecord:
        """Release a held escrow back to available balance.

        PRECONDITIONS:
            - [slug:ledger_vault.release.unknown_hold]: WHEN not self.hold_exists(hold_id), MUST raise UnknownHoldError.
            - [slug:ledger_vault.release.expired]: WHEN self.hold_status(hold_id) == HoldStatus.EXPIRED, MUST raise HoldExpiredError.
            - [slug:ledger_vault.release.invalid_state]: WHEN self.hold_status(hold_id) != HoldStatus.HELD, MUST raise InvalidHoldStateError.

        POSTCONDITIONS:
            - [slug:ledger_vault.release.unavailable]: WHEN not self.is_available(), MUST raise VaultUnavailableException leaving balances and hold status unchanged.
            - [slug:ledger_vault.release.released]: MUST restore held_amount(hold_id) to available_balance and transition hold_id to RELEASED status.
            - [slug:ledger_vault.release.return]: MUST return the updated HoldRecord.
        """
        ...

    @operation
    def refund(self, hold_id: HoldId) -> HoldRecord:
        """Refund a captured escrow back to available balance.

        PRECONDITIONS:
            - [slug:ledger_vault.refund.unknown_hold]: WHEN not self.hold_exists(hold_id), MUST raise UnknownHoldError.
            - [slug:ledger_vault.refund.invalid_state]: WHEN self.hold_status(hold_id) != HoldStatus.CAPTURED, MUST raise InvalidHoldStateError.

        POSTCONDITIONS:
            - [slug:ledger_vault.refund.unavailable]: WHEN not self.is_available(), MUST raise VaultUnavailableException leaving balances and hold status unchanged.
            - [slug:ledger_vault.refund.refunded]: MUST restore held_amount(hold_id) to available_balance and transition hold_id to REFUNDED status.
            - [slug:ledger_vault.refund.return]: MUST return the updated HoldRecord.
        """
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
# SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
# --- END AUTOFAB METADATA ---

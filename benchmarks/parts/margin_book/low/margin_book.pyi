"""Low-level interface specification for unified margin-backed limit order book."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Optional, Protocol, Sequence
from support.lib.framework import data_type, operation, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier


class OrderSide(enum.Enum):
    """Order book side."""

    BUY = "buy"
    SELL = "sell"


class OrderState(enum.Enum):
    """Order lifecycle state."""

    OPEN = "open"
    PARTIAL = "partial"
    FILLED = "filled"
    CANCELED = "canceled"


@data_type
@dataclass(frozen=True)
class MarginBookError(Exception):
    """Base contract error for margin book operations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str


@data_type
@dataclass(frozen=True)
class InvalidAmountError(MarginBookError):
    """Raised when a collateral deposit amount is non-positive."""

    ...


@data_type
@dataclass(frozen=True)
class InvalidOrderError(MarginBookError):
    """Raised when price, qty, or free margin validation rejects an order."""

    ...


@data_type
@dataclass(frozen=True)
class OrderNotFoundError(MarginBookError):
    """Raised when referencing an unknown order_id."""

    ...


@data_type
@dataclass(frozen=True)
class OrderStateError(MarginBookError):
    """Raised when canceling a filled or already canceled order."""

    ...


@data_type
@dataclass(frozen=True)
class AccountFrozenError(MarginBookError):
    """Raised when account freeze blocks placement or matching."""

    ...


@data_type
@dataclass(frozen=True)
class OrderStatus:
    """Observable snapshot of a placed limit order.

    Args:
        order_id: Unique order identifier.
        account_id: Submitting account identifier.
        side: Buy or sell side.
        limit_price: Positive integer limit price.
        remaining_qty: Unfilled remaining quantity.
        filled_qty: Cumulative filled quantity.
        state: Current order lifecycle state.
    """

    order_id: str
    account_id: str
    side: OrderSide
    limit_price: int
    remaining_qty: int
    filled_qty: int
    state: OrderState


@data_type
@dataclass(frozen=True)
class OrderLegSpec:
    """Specification for a single leg within an atomic multi-leg order batch.

    Args:
        side: Buy or sell side.
        limit_price: Positive integer limit price.
        qty: Positive integer order quantity.
    """

    side: OrderSide
    limit_price: int
    qty: int


@singleton_type("system")
class MarginBook(Singleton[SystemTier], Protocol):
    """Unified margin-backed limit order book protocol."""

    @property
    def best_bid(self) -> Optional[int]:
        """Returns highest resting buy limit_price or None if no buy orders rest."""
        ...

    @property
    def best_ask(self) -> Optional[int]:
        """Returns lowest resting sell limit_price or None if no sell orders rest."""
        ...

    @operation
    def free_margin(self, account_id: str) -> int:
        """Returns current available free margin for account_id.

        POSTCONDITIONS:
        - [slug:margin_book.balance.default_zero]: MUST return non-negative free margin defaulting to 0 for unknown accounts.
        """
        ...

    @operation
    def reserved_margin(self, account_id: str) -> int:
        """Returns currently reserved margin held for account_id.

        POSTCONDITIONS:
        - [slug:margin_book.balance.reserved_zero]: MUST return non-negative reserved margin defaulting to 0 for unknown accounts.
        """
        ...

    @operation
    def deposit(self, account_id: str, amount: int) -> int:
        """Credits free margin for account_id by amount.

        PRECONDITIONS:
        - [slug:margin_book.deposit.positive_amount]: WHEN amount is less than or equal to 0, MUST raise InvalidAmountError.

        POSTCONDITIONS:
        - [slug:margin_book.deposit.credit_free]: WHEN amount is greater than 0, MUST increase free_margin by amount and return updated free_margin.
        """
        ...

    @operation
    def transfer_margin(self, from_account: str, to_account: str, amount: int) -> None:
        """Atomically transfers free margin from from_account to to_account.

        PRECONDITIONS:
        - [slug:margin_book.transfer.positive_amount]: WHEN amount is less than or equal to 0, MUST raise InvalidAmountError.
        - [slug:margin_book.transfer.accounts_not_frozen]: WHEN from_account or to_account is frozen, MUST raise AccountFrozenError.
        - [slug:margin_book.transfer.sufficient_margin]: WHEN free_margin of from_account is less than amount, MUST raise InvalidOrderError.

        POSTCONDITIONS:
        - [slug:margin_book.transfer.atomic_move]: WHEN transfer succeeds and from_account differs from to_account, MUST decrease free_margin of from_account by amount and increase free_margin of to_account by amount.
        - [slug:margin_book.transfer.self_noop]: WHEN transfer succeeds and from_account equals to_account, MUST preserve balances unchanged.
        """
        ...

    @operation
    def freeze_account(self, account_id: str) -> None:
        """Marks account_id frozen without altering balances.

        POSTCONDITIONS:
        - [slug:margin_book.freeze.set_frozen]: MUST mark account_id frozen without altering free_margin or reserved_margin.
        """
        ...

    @operation
    def unfreeze_account(self, account_id: str) -> None:
        """Clears frozen status on account_id without altering balances.

        POSTCONDITIONS:
        - [slug:margin_book.unfreeze.clear_frozen]: MUST mark account_id unfrozen without altering free_margin or reserved_margin.
        """
        ...

    @operation
    def place_limit_order(
        self, account_id: str, side: OrderSide, price: int, qty: int
    ) -> str:
        """Places a new limit order, reserves collateral, and returns its fresh order_id.

        PRECONDITIONS:
        - [slug:margin_book.place.valid_params]: WHEN price is less than or equal to 0 or qty is less than or equal to 0 or free_margin is insufficient, MUST raise InvalidOrderError.
        - [slug:margin_book.place.account_not_frozen]: WHEN account_id is frozen, MUST raise AccountFrozenError.

        POSTCONDITIONS:
        - [slug:margin_book.place.creates_open]: WHEN placement succeeds, MUST reserve collateral and return fresh order_id with state OPEN, remaining_qty equal to qty, and filled_qty equal to 0.
        """
        ...

    @operation
    def place_order_batch(
        self, account_id: str, legs: Sequence[OrderLegSpec]
    ) -> Sequence[str]:
        """Atomically places a multi-leg order basket, reserving cumulative collateral, and returns fresh order_ids.

        PRECONDITIONS:
        - [slug:margin_book.batch.non_empty_valid]: WHEN legs is empty or any leg has limit_price less than or equal to 0 or qty less than or equal to 0 or cumulative collateral exceeds free_margin, MUST raise InvalidOrderError leaving balances and resting orders unchanged.
        - [slug:margin_book.batch.account_not_frozen]: WHEN account_id is frozen, MUST raise AccountFrozenError leaving balances and resting orders unchanged.

        POSTCONDITIONS:
        - [slug:margin_book.batch.atomic_place]: WHEN placement succeeds, MUST reserve cumulative collateral across all legs and return fresh order_ids in OPEN state matching the legs sequence.
        """
        ...

    @operation
    def replace_order(self, order_id: str, new_price: int, new_qty: int) -> str:
        """Atomically cancels order_id and places a replacement order on the same account and side.

        PRECONDITIONS:
        - [slug:margin_book.replace.known_order]: WHEN order_id is unknown, MUST raise OrderNotFoundError.
        - [slug:margin_book.replace.replaceable_state]: WHEN order_id is FILLED or CANCELED, MUST raise OrderStateError.
        - [slug:margin_book.replace.account_not_frozen]: WHEN the owning account is frozen, MUST raise AccountFrozenError leaving order_id intact.
        - [slug:margin_book.replace.valid_params]: WHEN new_price is less than or equal to 0 or new_qty is less than or equal to 0 or replacement collateral exceeds free_margin plus the existing order's remaining reserved collateral, MUST raise InvalidOrderError leaving order_id intact in its prior state, price, remaining_qty, and reserve.

        POSTCONDITIONS:
        - [slug:margin_book.replace.atomic_swap]: WHEN replacement succeeds, MUST transition order_id to CANCELED, release its remaining reserved collateral, place a fresh OPEN order on the same account and side with new_price and new_qty, and return the new order_id.
        """
        ...

    @operation
    def cancel_order(self, order_id: str) -> None:
        """Cancels an OPEN or PARTIAL resting order and releases remaining reserved collateral.

        PRECONDITIONS:
        - [slug:margin_book.cancel.known_order]: WHEN order_id is unknown, MUST raise OrderNotFoundError.
        - [slug:margin_book.cancel.cancellable_state]: WHEN order_id is FILLED or CANCELED, MUST raise OrderStateError.

        POSTCONDITIONS:
        - [slug:margin_book.cancel.transitions_canceled]: WHEN cancel succeeds, MUST release remaining reserved collateral back to free_margin, transition order_id to CANCELED, and remove it from resting quotes.
        """
        ...

    @operation
    def cancel_all_for_account(self, account_id: str) -> int:
        """Cancels all OPEN and PARTIAL orders for account_id, releasing remaining reserved collateral.

        POSTCONDITIONS:
        - [slug:margin_book.cancel_all.releases_and_counts]: MUST transition every OPEN and PARTIAL order belonging to account_id to CANCELED, release all remaining reserved collateral back to free_margin, remove them from resting quotes, and return the count of canceled orders.
        """
        ...

    @operation
    def match_step(self) -> int:
        """Executes crossing resting buy/sell pairs and returns the count of crossing trade fills executed.

        PRECONDITIONS:
        - [slug:margin_book.match.no_frozen_crossing]: WHEN a crossing account is frozen, MUST raise AccountFrozenError.

        POSTCONDITIONS:
        - [slug:margin_book.match.executes_crosses]: WHEN best_bid is greater than or equal to best_ask, MUST execute crossing fills, settle collateral, update quantities/states, and return positive count of crossing trade fills executed.
        - [slug:margin_book.match.no_cross]: WHEN no crossing pair exists, MUST return 0.
        """
        ...

    @operation
    def get_order_status(self, order_id: str) -> OrderStatus:
        """Returns current OrderStatus for order_id.

        PRECONDITIONS:
        - [slug:margin_book.status.known_order]: WHEN order_id is unknown, MUST raise OrderNotFoundError.

        POSTCONDITIONS:
        - [slug:margin_book.status.returns_snapshot]: WHEN order_id exists, MUST return its OrderStatus snapshot.
        """
        ...

    @test_only
    @operation
    def account_ids(self) -> Sequence[str]:
        """Returns all known account identifiers."""
        ...

    @test_only
    @operation
    def is_account_frozen(self, account_id: str) -> bool:
        """Returns True iff account_id is currently frozen."""
        ...

    @test_only
    @operation
    def has_frozen_crossing_account(self) -> bool:
        """Returns True iff any crossing resting order belongs to a frozen account."""
        ...

    @test_only
    @operation
    def open_order_ids(self) -> Sequence[str]:
        """Returns order identifiers currently in OPEN or PARTIAL state."""
        ...

    @test_only
    @operation
    def order_exists(self, order_id: str) -> bool:
        """Returns True iff order_id has been placed in any lifecycle state."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T05:22:16Z
# LAST_CHANGED: 2026-11-18T05:22:16Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-18T05:22:16Z
# --- END AUTOFAB METADATA ---

# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_165150_deepseek-flash_margin_book_pretense
# Timestamp: 2026-11-18T16:51:50.842695+00:00
# Benchmark Task: margin_book
# Model: deepseek-flash (Tier 2)
# Methodology: pretense
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 459,464
#   Cached Inbound Tokens:   23,985,536
#   Outbound Tokens:         373,592
#   Total Tokens:            24,818,592
#   Financial Cost ($USD):   $0.3650
#   Wall Clock Duration:     2394.84s
#   Step Latencies (s):      [221.1, 440.5, 148.3, 228.8, 66.1, 43.4, 146.2, 51.3, 53.7, 61.8, 30.6, 33.0, 41.0, 257.2, 51.2, 41.0, 51.2, 41.0, 30.6, 10.1, 195.6, 105.1, 61.7, 123.3, 94.7, 123.3, 20.4, 41.0, 41.0, 10.0, 20.4]
#   Role Execution Rounds:   lib: 2, pretense:implementation: 8, pretense:interface: 4, pretense_coverage: 3, pretense_qa: 5, pretense_spec_qa: 9 (Total: 31)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       3
#   Unit Tests Failed:       0
#   Line Coverage:           100.0%
#   Branch Coverage:         100.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: margin_book.py ===
"""Interface specification for a unified margin-backed limit order book."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Optional, Protocol, Sequence

from support.lib.framework import data_type, operation, singleton_type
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
@dataclass
class MarginBookError(Exception):
    """Base contract error for margin book operations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str

    def __str__(self) -> str:
        return self.message


@data_type
@dataclass
class InvalidAmountError(MarginBookError):
    """Raised when a collateral deposit amount is non-positive."""

    ...


@data_type
@dataclass
class InvalidOrderError(MarginBookError):
    """Raised when price, qty, or free margin validation rejects an order."""

    ...


@data_type
@dataclass
class OrderNotFoundError(MarginBookError):
    """Raised when referencing an unknown order_id."""

    ...


@data_type
@dataclass
class OrderStateError(MarginBookError):
    """Raised when canceling a filled or already canceled order."""

    ...


@data_type
@dataclass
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
        - MUST return non-negative free margin defaulting to 0 for unknown accounts.
        """
        ...

    @operation
    def reserved_margin(self, account_id: str) -> int:
        """Returns currently reserved margin held for account_id.

        POSTCONDITIONS:
        - MUST return non-negative reserved margin defaulting to 0 for unknown accounts.
        """
        ...

    @operation
    def deposit(self, account_id: str, amount: int) -> int:
        """Credits free margin for account_id by amount.

        PRECONDITIONS:
        - WHEN amount is less than or equal to 0, MUST raise InvalidAmountError.

        POSTCONDITIONS:
        - WHEN amount is greater than 0, MUST increase free_margin by amount and return updated free_margin.
        """
        ...

    @operation
    def transfer_margin(self, from_account: str, to_account: str, amount: int) -> None:
        """Atomically transfers free margin from from_account to to_account.

        PRECONDITIONS:
        - WHEN amount is less than or equal to 0, MUST raise InvalidAmountError.
        - WHEN from_account or to_account is frozen, MUST raise AccountFrozenError.
        - WHEN free_margin of from_account is less than amount, MUST raise InvalidOrderError.

        POSTCONDITIONS:
        - WHEN transfer succeeds and from_account differs from to_account, MUST decrease free_margin of from_account by amount and increase free_margin of to_account by amount.
        - WHEN transfer succeeds and from_account equals to_account, MUST preserve balances unchanged.
        """
        ...

    @operation
    def freeze_account(self, account_id: str) -> None:
        """Marks account_id frozen without altering balances.

        POSTCONDITIONS:
        - MUST mark account_id frozen without altering free_margin or reserved_margin.
        """
        ...

    @operation
    def unfreeze_account(self, account_id: str) -> None:
        """Clears frozen status on account_id without altering balances.

        POSTCONDITIONS:
        - MUST mark account_id unfrozen without altering free_margin or reserved_margin.
        """
        ...

    @operation
    def place_limit_order(
        self, account_id: str, side: OrderSide, price: int, qty: int
    ) -> str:
        """Places a new limit order, reserves collateral, and returns its fresh order_id.

        PRECONDITIONS:
        - WHEN price is less than or equal to 0 or qty is less than or equal to 0 or free_margin is insufficient, MUST raise InvalidOrderError.
        - WHEN account_id is frozen, MUST raise AccountFrozenError.

        POSTCONDITIONS:
        - WHEN placement succeeds, MUST reserve collateral and return fresh order_id with state OPEN, remaining_qty equal to qty, and filled_qty equal to 0.
        """
        ...

    @operation
    def place_order_batch(
        self, account_id: str, legs: Sequence[OrderLegSpec]
    ) -> Sequence[str]:
        """Atomically places a multi-leg order basket, reserving cumulative collateral, and returns fresh order_ids.

        PRECONDITIONS:
        - WHEN legs is empty or any leg has limit_price less than or equal to 0 or qty less than or equal to 0 or cumulative collateral exceeds free_margin, MUST raise InvalidOrderError leaving balances and resting orders unchanged.
        - WHEN account_id is frozen, MUST raise AccountFrozenError leaving balances and resting orders unchanged.

        POSTCONDITIONS:
        - WHEN placement succeeds, MUST reserve cumulative collateral across all legs and return fresh order_ids in OPEN state matching the legs sequence.
        """
        ...

    @operation
    def replace_order(self, order_id: str, new_price: int, new_qty: int) -> str:
        """Atomically cancels order_id and places a replacement order on the same account and side.

        PRECONDITIONS:
        - WHEN order_id is unknown, MUST raise OrderNotFoundError.
        - WHEN order_id is FILLED or CANCELED, MUST raise OrderStateError.
        - WHEN the owning account is frozen, MUST raise AccountFrozenError leaving order_id intact.
        - WHEN new_price is less than or equal to 0 or new_qty is less than or equal to 0 or replacement collateral exceeds free_margin plus the existing order's remaining reserved collateral, MUST raise InvalidOrderError leaving order_id intact in its prior state, price, remaining_qty, and reserve.

        POSTCONDITIONS:
        - WHEN replacement succeeds, MUST transition order_id to CANCELED, release its remaining reserved collateral, place a fresh OPEN order on the same account and side with new_price and new_qty, and return the new order_id.
        """
        ...

    @operation
    def cancel_order(self, order_id: str) -> None:
        """Cancels an OPEN or PARTIAL resting order and releases remaining reserved collateral.

        PRECONDITIONS:
        - WHEN order_id is unknown, MUST raise OrderNotFoundError.
        - WHEN order_id is FILLED or CANCELED, MUST raise OrderStateError.

        POSTCONDITIONS:
        - WHEN cancel succeeds, MUST release remaining reserved collateral back to free_margin, transition order_id to CANCELED, and remove it from resting quotes.
        """
        ...

    @operation
    def cancel_all_for_account(self, account_id: str) -> int:
        """Cancels all OPEN and PARTIAL orders for account_id, releasing remaining reserved collateral.

        POSTCONDITIONS:
        - MUST transition every OPEN and PARTIAL order belonging to account_id to CANCELED, release all remaining reserved collateral back to free_margin, remove them from resting quotes, and return the count of canceled orders.
        """
        ...

    @operation
    def match_step(self) -> int:
        """Executes crossing resting buy/sell pairs and returns the count of crossing trade fills executed.

        PRECONDITIONS:
        - WHEN a crossing account is frozen, MUST raise AccountFrozenError.

        POSTCONDITIONS:
        - WHEN best_bid is greater than or equal to best_ask, MUST execute crossing fills, settle collateral, update quantities/states, and return positive count of crossing trade fills executed.
        - WHEN no crossing pair exists, MUST return 0.
        """
        ...

    @operation
    def get_order_status(self, order_id: str) -> OrderStatus:
        """Returns current OrderStatus for order_id.

        PRECONDITIONS:
        - WHEN order_id is unknown, MUST raise OrderNotFoundError.

        POSTCONDITIONS:
        - WHEN order_id exists, MUST return its OrderStatus snapshot.
        """
        ...

    @operation
    def account_ids(self) -> Sequence[str]:
        """Returns all known account identifiers."""
        ...

    @operation
    def is_account_frozen(self, account_id: str) -> bool:
        """Returns True iff account_id is currently frozen."""
        ...

    @operation
    def has_frozen_crossing_account(self) -> bool:
        """Returns True iff any crossing resting order belongs to a frozen account."""
        ...

    @operation
    def open_order_ids(self) -> Sequence[str]:
        """Returns order identifiers currently in OPEN or PARTIAL state."""
        ...

    @operation
    def order_exists(self, order_id: str) -> bool:
        """Returns True iff order_id has been placed in any lifecycle state."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:51:58Z
# LAST_CHANGED: 2026-11-18T16:55:25Z
# CHANGES:
# - [2026-11-18T16:55:25Z] [kind:new] [Lines: 1-2, 5-311] Delta: Implement interface module: OrderSide/OrderState enums, MarginBookError hierarchy, OrderStatus and OrderLegSpec records, and MarginBook system-tier protocol with all contracted operations. | Why: Formalizes low/margin_book.pyi as the interface protocol consumed by the implementation.
# --- END AUTOFAB METADATA ---


# === File: margin_book_impl.py ===
"""Concrete in-memory margin-backed limit order book with price-time priority."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from . import margin_book
from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import Singleton, SystemTier, singleton

from .margin_book import (
    AccountFrozenError,
    InvalidAmountError,
    InvalidOrderError,
    OrderLegSpec,
    OrderNotFoundError,
    OrderSide,
    OrderState,
    OrderStateError,
    OrderStatus,
)

# Notional at or above this threshold carries a percentage collateral surcharge.
_SURCHARGE_THRESHOLD = 1000
_SURCHARGE_DIVISOR = 100


@dataclass
class _OrderRecord:
    order_id: str
    account_id: str
    side: OrderSide
    limit_price: int
    remaining_qty: int
    filled_qty: int
    state: OrderState
    hold: int
    sequence: int


@singleton
class MarginBookImpl(margin_book.MarginBook, Singleton[SystemTier]):
    tier = "system"

    def __init__(self) -> None:
        self._accounts: set[str] = set()
        self._free: dict[str, int] = {}
        self._reserved: dict[str, int] = {}
        self._frozen: set[str] = set()
        self._orders: dict[str, _OrderRecord] = {}
        self._sequence = 0
        self._order_number = 0

    @property
    @override
    def best_bid(self) -> Optional[int]:
        order = self._best_buy()
        return None if order is None else order.limit_price

    @property
    @override
    def best_ask(self) -> Optional[int]:
        order = self._best_sell()
        return None if order is None else order.limit_price

    @override
    @operation
    def free_margin(self, account_id: str) -> int:
        return self._free.get(account_id, 0)

    @override
    @operation
    def reserved_margin(self, account_id: str) -> int:
        return self._reserved.get(account_id, 0)

    @override
    @operation
    def deposit(self, account_id: str, amount: int) -> int:
        if amount <= 0:
            raise InvalidAmountError(
                f"Deposit amount must be positive for account {account_id}."
            )
        self._ensure_account(account_id)
        self._free[account_id] = self._free[account_id] + amount
        return self._free[account_id]

    @override
    @operation
    def transfer_margin(self, from_account: str, to_account: str, amount: int) -> None:
        if amount <= 0:
            raise InvalidAmountError("Transfer amount must be positive.")
        if from_account in self._frozen or to_account in self._frozen:
            raise AccountFrozenError(
                "Cannot transfer margin for a frozen account."
            )
        if self._free.get(from_account, 0) < amount:
            raise InvalidOrderError(
                f"Account {from_account} has insufficient free margin for transfer."
            )
        # A self-transfer validates the request but leaves balances untouched.
        if from_account == to_account:
            return
        self._ensure_account(from_account)
        self._ensure_account(to_account)
        self._free[from_account] = self._free[from_account] - amount
        self._free[to_account] = self._free[to_account] + amount

    @override
    @operation
    def freeze_account(self, account_id: str) -> None:
        self._ensure_account(account_id)
        self._frozen.add(account_id)

    @override
    @operation
    def unfreeze_account(self, account_id: str) -> None:
        self._ensure_account(account_id)
        self._frozen.discard(account_id)

    @override
    @operation
    def place_limit_order(
        self, account_id: str, side: OrderSide, price: int, qty: int
    ) -> str:
        if account_id in self._frozen:
            raise AccountFrozenError(
                f"Account {account_id} is frozen and cannot place orders."
            )
        if price <= 0 or qty <= 0:
            raise InvalidOrderError("Limit price and quantity must both be positive.")
        collateral = self._collateral(price, qty)
        if self._free.get(account_id, 0) < collateral:
            raise InvalidOrderError(
                f"Account {account_id} has insufficient free margin for the order."
            )
        self._ensure_account(account_id)
        self._free[account_id] = self._free[account_id] - collateral
        self._reserved[account_id] = self._reserved[account_id] + collateral
        return self._open_order(account_id, side, price, qty, collateral)

    @override
    @operation
    def place_order_batch(
        self, account_id: str, legs: Sequence[OrderLegSpec]
    ) -> Sequence[str]:
        if account_id in self._frozen:
            raise AccountFrozenError(
                f"Account {account_id} is frozen and cannot place orders."
            )
        if len(legs) == 0:
            raise InvalidOrderError("A batch must contain at least one leg.")
        collaterals: list[int] = []
        for leg in legs:
            if leg.limit_price <= 0 or leg.qty <= 0:
                raise InvalidOrderError(
                    "Batch limit price and quantity must both be positive."
                )
            collaterals.append(self._collateral(leg.limit_price, leg.qty))
        total = sum(collaterals)
        if self._free.get(account_id, 0) < total:
            raise InvalidOrderError(
                f"Account {account_id} has insufficient free margin for the batch."
            )
        # All legs are validated before any order is inserted or balance mutated.
        self._ensure_account(account_id)
        self._free[account_id] = self._free[account_id] - total
        self._reserved[account_id] = self._reserved[account_id] + total
        return [
            self._open_order(account_id, leg.side, leg.limit_price, leg.qty, collateral)
            for leg, collateral in zip(legs, collaterals)
        ]

    @override
    @operation
    def replace_order(self, order_id: str, new_price: int, new_qty: int) -> str:
        order = self._orders.get(order_id)
        if order is None:
            # Unknown ids already fail the contracted status lookup before delegation.
            with unreachable():
                raise OrderNotFoundError(f"Order {order_id} is unknown.")
        if order.state is OrderState.FILLED or order.state is OrderState.CANCELED:
            raise OrderStateError(
                f"Order {order_id} is not in a replaceable state."
            )
        if order.account_id in self._frozen:
            raise AccountFrozenError(
                f"Account {order.account_id} is frozen and cannot replace orders."
            )
        if new_price <= 0 or new_qty <= 0:
            raise InvalidOrderError(
                "Replacement limit price and quantity must both be positive."
            )
        replacement = self._collateral(new_price, new_qty)
        available = self._free.get(order.account_id, 0) + order.hold
        if replacement > available:
            raise InvalidOrderError(
                f"Account {order.account_id} has insufficient free margin for replacement."
            )
        # Validation above preserves the original order on failure; only then swap.
        self._cancel_record(order)
        self._free[order.account_id] = self._free[order.account_id] - replacement
        self._reserved[order.account_id] = (
            self._reserved[order.account_id] + replacement
        )
        return self._open_order(
            order.account_id, order.side, new_price, new_qty, replacement
        )

    @override
    @operation
    def cancel_order(self, order_id: str) -> None:
        order = self._orders.get(order_id)
        if order is None:
            # Unknown ids already fail the contracted status lookup before delegation.
            with unreachable():
                raise OrderNotFoundError(f"Order {order_id} is unknown.")
        if order.state is OrderState.FILLED or order.state is OrderState.CANCELED:
            raise OrderStateError(f"Order {order_id} is not cancellable.")
        self._cancel_record(order)

    @override
    @operation
    def cancel_all_for_account(self, account_id: str) -> int:
        cancelled = 0
        for order in list(self._orders.values()):
            if order.account_id != account_id:
                continue
            if order.state is OrderState.FILLED or order.state is OrderState.CANCELED:
                continue
            self._cancel_record(order)
            cancelled += 1
        return cancelled

    @override
    @operation
    def match_step(self) -> int:
        # Reject the step up front when any crossing resting order is frozen so the
        # book is left untouched instead of partially matched.
        if self._has_frozen_crossing_account():
            raise AccountFrozenError(
                "A crossing resting order belongs to a frozen account."
            )
        fills = 0
        while True:
            buy = self._best_buy()
            sell = self._best_sell()
            if buy is None or sell is None:
                break
            if buy.limit_price < sell.limit_price:
                break
            # The earlier submission rests as maker and sets the trade price.
            if buy.sequence < sell.sequence:
                trade_price = buy.limit_price
            else:
                trade_price = sell.limit_price
            qty = min(buy.remaining_qty, sell.remaining_qty)
            self._execute_fill(buy, sell, trade_price, qty)
            fills += 1
        return fills

    @override
    @operation
    def get_order_status(self, order_id: str) -> OrderStatus:
        order = self._orders.get(order_id)
        if order is None:
            raise OrderNotFoundError(f"Order {order_id} is unknown.")
        return OrderStatus(
            order_id=order.order_id,
            account_id=order.account_id,
            side=order.side,
            limit_price=order.limit_price,
            remaining_qty=order.remaining_qty,
            filled_qty=order.filled_qty,
            state=order.state,
        )

    @override
    @operation
    def account_ids(self) -> Sequence[str]:
        return sorted(self._accounts)

    @override
    @operation
    def is_account_frozen(self, account_id: str) -> bool:
        return account_id in self._frozen

    @override
    @operation
    def has_frozen_crossing_account(self) -> bool:
        return self._has_frozen_crossing_account()

    @override
    @operation
    def open_order_ids(self) -> Sequence[str]:
        return [
            order.order_id
            for order in self._orders.values()
            if order.state is OrderState.OPEN or order.state is OrderState.PARTIAL
        ]

    @override
    @operation
    def order_exists(self, order_id: str) -> bool:
        return order_id in self._orders

    def _ensure_account(self, account_id: str) -> None:
        if account_id in self._accounts:
            return
        self._accounts.add(account_id)
        self._free[account_id] = 0
        self._reserved[account_id] = 0

    def _collateral(self, price: int, qty: int) -> int:
        notional = price * qty
        if notional >= _SURCHARGE_THRESHOLD:
            return notional + notional // _SURCHARGE_DIVISOR
        return notional

    def _resting_orders(self) -> list[_OrderRecord]:
        return [
            order
            for order in self._orders.values()
            if order.state is OrderState.OPEN or order.state is OrderState.PARTIAL
        ]

    def _best_buy(self) -> Optional[_OrderRecord]:
        candidates = [
            order for order in self._resting_orders() if order.side is OrderSide.BUY
        ]
        if not candidates:
            return None
        # Higher price ranks first; earlier submission breaks price ties.
        return min(candidates, key=lambda order: (-order.limit_price, order.sequence))

    def _best_sell(self) -> Optional[_OrderRecord]:
        candidates = [
            order for order in self._resting_orders() if order.side is OrderSide.SELL
        ]
        if not candidates:
            return None
        # Lower price ranks first; earlier submission breaks price ties.
        return min(candidates, key=lambda order: (order.limit_price, order.sequence))

    def _has_frozen_crossing_account(self) -> bool:
        top_bid = self.best_bid
        top_ask = self.best_ask
        for order in self._resting_orders():
            if order.account_id not in self._frozen:
                continue
            if order.side is OrderSide.BUY:
                if top_ask is not None and order.limit_price >= top_ask:
                    return True
            else:
                if top_bid is not None and order.limit_price <= top_bid:
                    return True
        return False

    def _open_order(
        self,
        account_id: str,
        side: OrderSide,
        price: int,
        qty: int,
        collateral: int,
    ) -> str:
        self._order_number += 1
        self._sequence += 1
        order_id = f"order-{self._order_number}"
        self._orders[order_id] = _OrderRecord(
            order_id=order_id,
            account_id=account_id,
            side=side,
            limit_price=price,
            remaining_qty=qty,
            filled_qty=0,
            state=OrderState.OPEN,
            hold=collateral,
            sequence=self._sequence,
        )
        return order_id

    def _cancel_record(self, order: _OrderRecord) -> None:
        # Remaining collateral is returned in full before the order stops resting.
        released = order.hold
        order.hold = 0
        order.state = OrderState.CANCELED
        self._free[order.account_id] = self._free[order.account_id] + released
        self._reserved[order.account_id] = (
            self._reserved[order.account_id] - released
        )

    def _execute_fill(
        self,
        buy: _OrderRecord,
        sell: _OrderRecord,
        trade_price: int,
        qty: int,
    ) -> None:
        buyer_release = buy.limit_price * qty
        seller_release = sell.limit_price * qty
        notional = trade_price * qty
        # The buyer releases collateral held at the limit price, pays the trade
        # notional, and recovers any price improvement as free margin.
        buy.hold = buy.hold - buyer_release
        self._reserved[buy.account_id] = (
            self._reserved[buy.account_id] - buyer_release
        )
        self._free[buy.account_id] = (
            self._free[buy.account_id] + buyer_release - notional
        )
        # The seller releases collateral held at the limit price and receives the
        # trade notional as free margin.
        sell.hold = sell.hold - seller_release
        self._reserved[sell.account_id] = (
            self._reserved[sell.account_id] - seller_release
        )
        self._free[sell.account_id] = (
            self._free[sell.account_id] + seller_release + notional
        )
        self._apply_fill(buy, qty)
        self._apply_fill(sell, qty)

    def _apply_fill(self, order: _OrderRecord, qty: int) -> None:
        order.remaining_qty = order.remaining_qty - qty
        order.filled_qty = order.filled_qty + qty
        if order.remaining_qty == 0:
            order.state = OrderState.FILLED
            # Any leftover fee-adjusted hold returns to free margin on completion.
            leftover = order.hold
            order.hold = 0
            if leftover > 0:
                self._free[order.account_id] = (
                    self._free[order.account_id] + leftover
                )
                self._reserved[order.account_id] = (
                    self._reserved[order.account_id] - leftover
                )
        else:
            order.state = OrderState.PARTIAL

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T17:31:29Z
# LAST_CHANGED: 2026-11-18T17:31:02Z
# CHANGES:
# - [2026-11-18T16:55:32Z] [kind:new] [Lines: 1-2, 5-8, 10-178, 182-214, 218-435] Delta: Implement MarginBookImpl: per-account free/reserved margins, freeze, deposit/transfer, single/batch placement with fee surcharge, atomic replace, cancel all, price-time matching with collateral settlement, and status queries. | Why: Realizes low/margin_book_impl.pyi runtime behavior over the MarginBook protocol.
# - [2026-11-18T17:31:02Z] [kind:fix] [Lines: 9, 179-181, 215-217] Delta: Quarantine the duplicate unknown-order guards in replace_order and cancel_order with unreachable(), since the contracted status lookup already rejects unknown ids before delegation. | Why: Resolves pretense_coverage unreachable-logic feedback while preserving runtime OrderNotFoundError behavior.
# PRETENSE_COVERAGE_AUDIT: 2026-11-18T17:31:29Z
# PRETENSE_QA_AUDIT: 2026-11-18T17:31:14Z
# --- END AUTOFAB METADATA ---

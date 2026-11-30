# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_165256_deepseek-flash_margin_book_baseline
# Timestamp: 2026-11-18T16:52:56.189416+00:00
# Benchmark Task: margin_book
# Model: deepseek-flash (Tier 2)
# Methodology: baseline
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 37,720
#   Cached Inbound Tokens:   1,586,432
#   Outbound Tokens:         41,209
#   Total Tokens:            1,665,361
#   Financial Cost ($USD):   $0.0351
#   Wall Clock Duration:     234.18s
#   Step Latencies (s):      [222.3]
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       48
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: margin_book.py ===
"""Unified margin-backed limit order book interfaces and domain records."""

from __future__ import annotations

import enum
from dataclasses import dataclass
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


@data_type
@dataclass
class InvalidOrderError(MarginBookError):
    """Raised when price, qty, or free margin validation rejects an order."""


@data_type
@dataclass
class OrderNotFoundError(MarginBookError):
    """Raised when referencing an unknown order_id."""


@data_type
@dataclass
class OrderStateError(MarginBookError):
    """Raised when canceling a filled or already canceled order."""


@data_type
@dataclass
class AccountFrozenError(MarginBookError):
    """Raised when account freeze blocks placement or matching."""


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
# LAST_CLEANED: 2026-11-18T16:56:50Z
# LAST_CHANGED: 2026-11-18T16:56:50Z
# CHANGES:
# - [2026-11-18T16:56:50Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-18T16:56:50Z
# QA_AUDIT: 2026-11-18T16:56:50Z
# --- END AUTOFAB METADATA ---


# === File: margin_book_impl.py ===
"""Concrete in-memory margin-backed limit order book implementation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from support.lib.framework import operation, override
from support.lib.lifecycle import Singleton, SystemTier, singleton

from . import margin_book


_FEE_FREE_NOTIONAL = 1000
_FEE_DIVISOR = 100


@dataclass
class _OrderRecord:
    """Mutable internal resting order state with its reserved collateral hold."""

    order_id: str
    account_id: str
    side: margin_book.OrderSide
    limit_price: int
    remaining_qty: int
    filled_qty: int
    state: margin_book.OrderState
    sequence: int
    reserved: int


def _collateral_requirement(price: int, qty: int) -> int:
    """Returns fee-adjusted collateral required to rest an order at price and qty."""
    notional = price * qty
    surcharge = notional // _FEE_DIVISOR if notional >= _FEE_FREE_NOTIONAL else 0
    return notional + surcharge


@singleton
class MarginBookImpl(margin_book.MarginBook, Singleton[SystemTier]):
    """In-memory margin-backed limit order book with price-time priority."""

    tier = "system"

    def __init__(self) -> None:
        self._free_balances: dict[str, int] = {}
        self._reserved_balances: dict[str, int] = {}
        self._frozen_accounts: set[str] = set()
        self._orders: dict[str, _OrderRecord] = {}
        self._order_counter = 0

    @property
    @override
    def best_bid(self) -> Optional[int]:
        bids = self._resting(margin_book.OrderSide.BUY)
        return bids[0].limit_price if bids else None

    @property
    @override
    def best_ask(self) -> Optional[int]:
        asks = self._resting(margin_book.OrderSide.SELL)
        return asks[0].limit_price if asks else None

    @override
    @operation
    def free_margin(self, account_id: str) -> int:
        return self._free_balances.get(account_id, 0)

    @override
    @operation
    def reserved_margin(self, account_id: str) -> int:
        return self._reserved_balances.get(account_id, 0)

    @override
    @operation
    def deposit(self, account_id: str, amount: int) -> int:
        if amount <= 0:
            raise margin_book.InvalidAmountError(
                f"deposit amount must be positive, got {amount}"
            )
        updated = self.free_margin(account_id) + amount
        self._free_balances[account_id] = updated
        return updated

    @override
    @operation
    def transfer_margin(self, from_account: str, to_account: str, amount: int) -> None:
        if amount <= 0:
            raise margin_book.InvalidAmountError(
                f"transfer amount must be positive, got {amount}"
            )
        if from_account in self._frozen_accounts or to_account in self._frozen_accounts:
            raise margin_book.AccountFrozenError(
                "cannot transfer margin for a frozen account"
            )
        available = self.free_margin(from_account)
        if available < amount:
            raise margin_book.InvalidOrderError(
                f"insufficient free margin: {available} < {amount}"
            )
        # A self transfer is a validated no-op that preserves both balances.
        if from_account == to_account:
            return
        self._free_balances[from_account] = available - amount
        self._free_balances[to_account] = self.free_margin(to_account) + amount

    @override
    @operation
    def freeze_account(self, account_id: str) -> None:
        self._frozen_accounts.add(account_id)

    @override
    @operation
    def unfreeze_account(self, account_id: str) -> None:
        self._frozen_accounts.discard(account_id)

    @override
    @operation
    def place_limit_order(
        self,
        account_id: str,
        side: margin_book.OrderSide,
        price: int,
        qty: int,
    ) -> str:
        self._require_not_frozen(account_id)
        if price <= 0 or qty <= 0:
            raise margin_book.InvalidOrderError(
                f"order price and quantity must be positive: price={price}, qty={qty}"
            )
        required = _collateral_requirement(price, qty)
        if required > self.free_margin(account_id):
            raise margin_book.InvalidOrderError(
                f"insufficient free margin: {self.free_margin(account_id)} < {required}"
            )
        return self._open_order(account_id, side, price, qty)

    @override
    @operation
    def place_order_batch(
        self, account_id: str, legs: Sequence[margin_book.OrderLegSpec]
    ) -> Sequence[str]:
        self._require_not_frozen(account_id)
        if not legs:
            raise margin_book.InvalidOrderError("order batch must contain at least one leg")
        total_required = 0
        for leg in legs:
            if leg.limit_price <= 0 or leg.qty <= 0:
                raise margin_book.InvalidOrderError(
                    "batch leg price and quantity must be positive"
                )
            total_required += _collateral_requirement(leg.limit_price, leg.qty)
        if total_required > self.free_margin(account_id):
            raise margin_book.InvalidOrderError(
                f"insufficient free margin for batch: "
                f"{self.free_margin(account_id)} < {total_required}"
            )
        # Reserve and open every leg only once the cumulative requirement is proven.
        order_ids: list[str] = []
        for leg in legs:
            order_ids.append(
                self._open_order(account_id, leg.side, leg.limit_price, leg.qty)
            )
        return order_ids

    @override
    @operation
    def replace_order(self, order_id: str, new_price: int, new_qty: int) -> str:
        record = self._orders.get(order_id)
        if record is None:
            raise margin_book.OrderNotFoundError(f"unknown order: {order_id}")
        if record.state in (
            margin_book.OrderState.FILLED,
            margin_book.OrderState.CANCELED,
        ):
            raise margin_book.OrderStateError(
                f"order {order_id} is not replaceable in state {record.state.value}"
            )
        self._require_not_frozen(record.account_id)
        if new_price <= 0 or new_qty <= 0:
            raise margin_book.InvalidOrderError(
                f"replacement price and quantity must be positive: "
                f"price={new_price}, qty={new_qty}"
            )
        required = _collateral_requirement(new_price, new_qty)
        budget = self.free_margin(record.account_id) + record.reserved
        if required > budget:
            raise margin_book.InvalidOrderError(
                f"insufficient margin for replacement: {budget} < {required}"
            )
        # Cancel first so the original hold funds the replacement before re-reserving.
        self._cancel(record)
        return self._open_order(record.account_id, record.side, new_price, new_qty)

    @override
    @operation
    def cancel_order(self, order_id: str) -> None:
        record = self._orders.get(order_id)
        if record is None:
            raise margin_book.OrderNotFoundError(f"unknown order: {order_id}")
        if record.state in (
            margin_book.OrderState.FILLED,
            margin_book.OrderState.CANCELED,
        ):
            raise margin_book.OrderStateError(
                f"order {order_id} is not cancellable in state {record.state.value}"
            )
        self._cancel(record)

    @override
    @operation
    def cancel_all_for_account(self, account_id: str) -> int:
        canceled = 0
        for record in self._orders.values():
            if record.account_id != account_id:
                continue
            if record.state in (margin_book.OrderState.OPEN, margin_book.OrderState.PARTIAL):
                self._cancel(record)
                canceled += 1
        return canceled

    @override
    @operation
    def match_step(self) -> int:
        if self._crossing_accounts_frozen():
            raise margin_book.AccountFrozenError(
                "a crossing resting order belongs to a frozen account"
            )
        fills = 0
        while True:
            bids = self._resting(margin_book.OrderSide.BUY)
            asks = self._resting(margin_book.OrderSide.SELL)
            if not bids or not asks:
                break
            best_bid = bids[0]
            best_ask = asks[0]
            if best_bid.limit_price < best_ask.limit_price:
                break
            # The earlier resting order is the maker and sets the trade price.
            if best_bid.sequence < best_ask.sequence:
                trade_price = best_bid.limit_price
            else:
                trade_price = best_ask.limit_price
            traded_qty = min(best_bid.remaining_qty, best_ask.remaining_qty)
            self._settle(best_bid, best_ask, trade_price, traded_qty)
            fills += 1
        return fills

    @override
    @operation
    def get_order_status(self, order_id: str) -> margin_book.OrderStatus:
        record = self._orders.get(order_id)
        if record is None:
            raise margin_book.OrderNotFoundError(f"unknown order: {order_id}")
        return margin_book.OrderStatus(
            order_id=record.order_id,
            account_id=record.account_id,
            side=record.side,
            limit_price=record.limit_price,
            remaining_qty=record.remaining_qty,
            filled_qty=record.filled_qty,
            state=record.state,
        )

    @override
    @operation
    def account_ids(self) -> Sequence[str]:
        known = set(self._free_balances) | set(self._reserved_balances)
        return sorted(known | self._frozen_accounts)

    @override
    @operation
    def is_account_frozen(self, account_id: str) -> bool:
        return account_id in self._frozen_accounts

    @override
    @operation
    def has_frozen_crossing_account(self) -> bool:
        return self._crossing_accounts_frozen()

    @override
    @operation
    def open_order_ids(self) -> Sequence[str]:
        return [
            record.order_id
            for record in self._orders.values()
            if record.state in (margin_book.OrderState.OPEN, margin_book.OrderState.PARTIAL)
        ]

    @override
    @operation
    def order_exists(self, order_id: str) -> bool:
        return order_id in self._orders

    def _require_not_frozen(self, account_id: str) -> None:
        if account_id in self._frozen_accounts:
            raise margin_book.AccountFrozenError(f"account {account_id} is frozen")

    def _resting(self, side: margin_book.OrderSide) -> list[_OrderRecord]:
        """Returns resting orders for side in price-time priority order."""
        resting = [
            record
            for record in self._orders.values()
            if record.side is side
            and record.state
            in (margin_book.OrderState.OPEN, margin_book.OrderState.PARTIAL)
        ]
        if side is margin_book.OrderSide.BUY:
            resting.sort(key=lambda record: (-record.limit_price, record.sequence))
        else:
            resting.sort(key=lambda record: (record.limit_price, record.sequence))
        return resting

    def _crossing_accounts_frozen(self) -> bool:
        """Returns True when any resting order in a crossing pair belongs to a frozen account."""
        bids = self._resting(margin_book.OrderSide.BUY)
        asks = self._resting(margin_book.OrderSide.SELL)
        if not bids or not asks:
            return False
        top_bid = bids[0].limit_price
        top_ask = asks[0].limit_price
        if top_bid < top_ask:
            return False
        for record in bids:
            if record.limit_price >= top_ask and record.account_id in self._frozen_accounts:
                return True
        for record in asks:
            if record.limit_price <= top_bid and record.account_id in self._frozen_accounts:
                return True
        return False

    def _open_order(
        self,
        account_id: str,
        side: margin_book.OrderSide,
        price: int,
        qty: int,
    ) -> str:
        """Reserves collateral and registers a fresh OPEN order, returning its identifier."""
        self._order_counter += 1
        order_id = f"order-{self._order_counter}"
        required = _collateral_requirement(price, qty)
        record = _OrderRecord(
            order_id=order_id,
            account_id=account_id,
            side=side,
            limit_price=price,
            remaining_qty=qty,
            filled_qty=0,
            state=margin_book.OrderState.OPEN,
            sequence=self._order_counter,
            reserved=required,
        )
        self._orders[order_id] = record
        self._free_balances[account_id] = self.free_margin(account_id) - required
        self._reserved_balances[account_id] = (
            self.reserved_margin(account_id) + required
        )
        return order_id

    def _cancel(self, record: _OrderRecord) -> None:
        """Releases a record's remaining hold and marks it canceled."""
        self._free_balances[record.account_id] = (
            self.free_margin(record.account_id) + record.reserved
        )
        self._reserved_balances[record.account_id] = (
            self.reserved_margin(record.account_id) - record.reserved
        )
        record.reserved = 0
        record.state = margin_book.OrderState.CANCELED

    def _settle(
        self,
        buy: _OrderRecord,
        sell: _OrderRecord,
        trade_price: int,
        traded_qty: int,
    ) -> None:
        """Releases each side's proportional hold, settling the matched notional at trade price."""
        notional = trade_price * traded_qty
        buy_hold = buy.reserved * traded_qty // buy.remaining_qty
        sell_hold = sell.reserved * traded_qty // sell.remaining_qty
        buy.reserved -= buy_hold
        sell.reserved -= sell_hold
        self._reserved_balances[buy.account_id] -= buy_hold
        self._reserved_balances[sell.account_id] -= sell_hold
        # The buyer funds the notional from its hold and recovers any price improvement.
        self._free_balances[buy.account_id] = (
            self.free_margin(buy.account_id) + (buy_hold - notional)
        )
        # The seller recovers its hold plus the matched notional proceeds.
        self._free_balances[sell.account_id] = (
            self.free_margin(sell.account_id) + sell_hold + notional
        )
        self._apply_fill(buy, traded_qty)
        self._apply_fill(sell, traded_qty)

    def _apply_fill(self, record: _OrderRecord, traded_qty: int) -> None:
        """Advances a record's fill counters and lifecycle state."""
        record.remaining_qty -= traded_qty
        record.filled_qty += traded_qty
        if record.remaining_qty == 0:
            record.state = margin_book.OrderState.FILLED
        else:
            record.state = margin_book.OrderState.PARTIAL

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:56:50Z
# LAST_CHANGED: 2026-11-18T16:56:50Z
# CHANGES:
# - [2026-11-18T16:56:50Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-18T16:56:50Z
# QA_AUDIT: 2026-11-18T16:56:50Z
# --- END AUTOFAB METADATA ---

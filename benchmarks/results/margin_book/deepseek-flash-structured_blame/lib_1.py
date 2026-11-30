# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_163409_deepseek-flash_margin_book
# Timestamp: 2026-11-18T16:34:09.967756+00:00
# Benchmark Task: margin_book
# Model: deepseek-flash (Tier 2)
# Methodology: autofab
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 140,081
#   Cached Inbound Tokens:   3,898,624
#   Outbound Tokens:         65,513
#   Total Tokens:            4,104,218
#   Financial Cost ($USD):   $0.0720
#   Wall Clock Duration:     451.46s
#   Step Latencies (s):      [143.3, 230.1, 40.7, 40.7, 10.0, 40.7, 40.7, 10.1, 10.1]
#   Role Execution Rounds:   coverage: 2, lib: 2, qa: 3, test: 2 (Total: 9)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       45
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: margin_book.py ===
"""Interface specification for unified margin-backed limit order book."""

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
    """Base contract error for margin book operations."""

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
    """Raised when referencing an unknown order identifier."""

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
    """Observable snapshot of a placed limit order."""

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
    """Specification for a single leg within an atomic multi-leg order batch."""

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
        """Returns current available free margin for account_id."""
        ...

    @operation
    def reserved_margin(self, account_id: str) -> int:
        """Returns currently reserved margin held for account_id."""
        ...

    @operation
    def deposit(self, account_id: str, amount: int) -> int:
        """Credits free margin for account_id by amount."""
        ...

    @operation
    def transfer_margin(self, from_account: str, to_account: str, amount: int) -> None:
        """Atomically transfers free margin from from_account to to_account."""
        ...

    @operation
    def freeze_account(self, account_id: str) -> None:
        """Marks account_id frozen without altering balances."""
        ...

    @operation
    def unfreeze_account(self, account_id: str) -> None:
        """Clears frozen status on account_id without altering balances."""
        ...

    @operation
    def place_limit_order(
        self, account_id: str, side: OrderSide, price: int, qty: int
    ) -> str:
        """Places a new limit order, reserves collateral, and returns its fresh order_id."""
        ...

    @operation
    def place_order_batch(
        self, account_id: str, legs: Sequence[OrderLegSpec]
    ) -> Sequence[str]:
        """Atomically places a multi-leg order basket and returns fresh order_ids."""
        ...

    @operation
    def replace_order(self, order_id: str, new_price: int, new_qty: int) -> str:
        """Atomically cancels order_id and places a replacement order on the same account and side."""
        ...

    @operation
    def cancel_order(self, order_id: str) -> None:
        """Cancels an OPEN or PARTIAL resting order and releases remaining reserved collateral."""
        ...

    @operation
    def cancel_all_for_account(self, account_id: str) -> int:
        """Cancels all OPEN and PARTIAL orders for account_id and returns the count canceled."""
        ...

    @operation
    def match_step(self) -> int:
        """Executes crossing resting buy/sell pairs and returns the count of fills executed."""
        ...

    @operation
    def get_order_status(self, order_id: str) -> OrderStatus:
        """Returns current OrderStatus for order_id."""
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
# LAST_CLEANED: 2026-11-18T16:34:17Z
# LAST_CHANGED: 2026-11-18T16:37:50Z
# CHANGES:
# - [2026-11-18T16:37:50Z] [kind:new] [Lines: 1-2, 5-205] Delta: Implemented MarginBook interface protocol, order snapshot/leg data types, and margin book error hierarchy per the low-level specification. | Why: Establish the contracted protocol, data types, and error types consumed by the implementation module.
# --- END AUTOFAB METADATA ---


# === File: margin_book_impl.py ===
"""Concrete in-memory margin-backed limit order book with price-time priority."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from support.lib.framework import operation, override
from support.lib.lifecycle import Singleton, SystemTier, singleton

from . import margin_book


@dataclass
class _AccountState:
    """Mutable per-account collateral tracking."""

    free: int = 0
    reserved: int = 0
    frozen: bool = False


@dataclass
class _OrderRecord:
    """Mutable resting order tracking for a single limit order."""

    order_id: str
    account_id: str
    side: margin_book.OrderSide
    limit_price: int
    qty: int
    remaining_qty: int
    filled_qty: int
    state: margin_book.OrderState
    reserved: int
    sequence: int


@singleton
class MarginBookImpl(margin_book.MarginBook, Singleton[SystemTier]):
    """Concrete in-memory margin-backed limit order book with price-time priority."""

    tier = "system"

    def __init__(self) -> None:
        # Per-account collateral balances and freeze status.
        self._accounts: Dict[str, _AccountState] = {}
        # All known orders keyed by identifier.
        self._orders: Dict[str, _OrderRecord] = {}
        # Resting order identifiers kept in price-time priority order.
        self._bid_order_ids: List[str] = []
        self._ask_order_ids: List[str] = []
        self._next_order_serial: int = 1
        self._next_sequence: int = 1

    # ------------------------------------------------------------------
    # Canonical book views
    # ------------------------------------------------------------------

    @property
    @override
    def best_bid(self) -> Optional[int]:
        if not self._bid_order_ids:
            return None
        return self._orders[self._bid_order_ids[0]].limit_price

    @property
    @override
    def best_ask(self) -> Optional[int]:
        if not self._ask_order_ids:
            return None
        return self._orders[self._ask_order_ids[0]].limit_price

    # ------------------------------------------------------------------
    # Internal bookkeeping helpers
    # ------------------------------------------------------------------

    def _account(self, account_id: str) -> _AccountState:
        state = self._accounts.get(account_id)
        if state is None:
            state = _AccountState()
            self._accounts[account_id] = state
        return state

    def _is_frozen(self, account_id: str) -> bool:
        state = self._accounts.get(account_id)
        return state is not None and state.frozen

    def _collateral_required(self, price: int, qty: int) -> int:
        # Notional plus a fee surcharge once the notional reaches the fee tier.
        notional = price * qty
        surcharge = notional // 100 if notional >= 1000 else 0
        return notional + surcharge

    def _insert_resting(self, order: _OrderRecord) -> None:
        if order.side is margin_book.OrderSide.BUY:
            self._bid_order_ids.append(order.order_id)
            self._bid_order_ids.sort(
                key=lambda oid: (
                    -self._orders[oid].limit_price,
                    self._orders[oid].sequence,
                )
            )
        else:
            self._ask_order_ids.append(order.order_id)
            self._ask_order_ids.sort(
                key=lambda oid: (
                    self._orders[oid].limit_price,
                    self._orders[oid].sequence,
                )
            )

    def _remove_resting(self, order: _OrderRecord) -> None:
        resting = (
            self._bid_order_ids if order.side is margin_book.OrderSide.BUY else self._ask_order_ids
        )
        if order.order_id in resting:
            resting.remove(order.order_id)

    def _create_order(
        self,
        account_id: str,
        side: margin_book.OrderSide,
        price: int,
        qty: int,
        reserved: int,
    ) -> _OrderRecord:
        order_id = f"order-{self._next_order_serial}"
        self._next_order_serial += 1
        sequence = self._next_sequence
        self._next_sequence += 1
        order = _OrderRecord(
            order_id=order_id,
            account_id=account_id,
            side=side,
            limit_price=price,
            qty=qty,
            remaining_qty=qty,
            filled_qty=0,
            state=margin_book.OrderState.OPEN,
            reserved=reserved,
            sequence=sequence,
        )
        self._orders[order_id] = order
        self._insert_resting(order)
        return order

    def _release_order(self, order: _OrderRecord) -> None:
        # Return every unit still held for the order to its owner's free margin.
        state = self._account(order.account_id)
        released = order.reserved
        state.free += released
        state.reserved -= released
        order.reserved = 0
        order.state = margin_book.OrderState.CANCELED
        self._remove_resting(order)

    def _lookup_order(self, order_id: str) -> _OrderRecord:
        order = self._orders.get(order_id)
        if order is None:
            raise margin_book.OrderNotFoundError(f"unknown order_id {order_id}")
        return order

    def _release_filled_hold(self, order: _OrderRecord, qty: int) -> int:
        # Filled quantity gives up its notional hold; a completely filled order also
        # gives up any remaining fee surcharge held for it.
        if qty >= order.remaining_qty:
            released = order.reserved
        else:
            released = order.limit_price * qty
        order.reserved -= released
        return released

    # ------------------------------------------------------------------
    # Collateral operations
    # ------------------------------------------------------------------

    @override
    @operation
    def free_margin(self, account_id: str) -> int:
        state = self._accounts.get(account_id)
        return 0 if state is None else state.free

    @override
    @operation
    def reserved_margin(self, account_id: str) -> int:
        state = self._accounts.get(account_id)
        return 0 if state is None else state.reserved

    @override
    @operation
    def deposit(self, account_id: str, amount: int) -> int:
        if amount <= 0:
            raise margin_book.InvalidAmountError(
                f"deposit amount must be positive, got {amount}"
            )
        state = self._account(account_id)
        state.free += amount
        return state.free

    @override
    @operation
    def transfer_margin(self, from_account: str, to_account: str, amount: int) -> None:
        if amount <= 0:
            raise margin_book.InvalidAmountError(
                f"transfer amount must be positive, got {amount}"
            )
        if self._is_frozen(from_account) or self._is_frozen(to_account):
            raise margin_book.AccountFrozenError(
                "cannot transfer margin for a frozen account"
            )
        if self.free_margin(from_account) < amount:
            raise margin_book.InvalidOrderError(
                f"account {from_account} has insufficient free margin for transfer"
            )
        # Self transfers are a no-op that leaves both balances untouched.
        if from_account == to_account:
            return
        self._account(from_account).free -= amount
        self._account(to_account).free += amount

    @override
    @operation
    def freeze_account(self, account_id: str) -> None:
        self._account(account_id).frozen = True

    @override
    @operation
    def unfreeze_account(self, account_id: str) -> None:
        self._account(account_id).frozen = False

    # ------------------------------------------------------------------
    # Order placement and replacement
    # ------------------------------------------------------------------

    @override
    @operation
    def place_limit_order(
        self, account_id: str, side: margin_book.OrderSide, price: int, qty: int
    ) -> str:
        if price <= 0 or qty <= 0:
            raise margin_book.InvalidOrderError(
                f"price and qty must be positive, got price={price}, qty={qty}"
            )
        if self._is_frozen(account_id):
            raise margin_book.AccountFrozenError(f"account {account_id} is frozen")
        state = self._account(account_id)
        required = self._collateral_required(price, qty)
        if state.free < required:
            raise margin_book.InvalidOrderError(
                f"account {account_id} has insufficient free margin for order"
            )
        # Movement is applied only after every validation succeeds.
        state.free -= required
        state.reserved += required
        order = self._create_order(account_id, side, price, qty, required)
        return order.order_id

    @override
    @operation
    def place_order_batch(
        self, account_id: str, legs: Sequence[margin_book.OrderLegSpec]
    ) -> Sequence[str]:
        if self._is_frozen(account_id):
            raise margin_book.AccountFrozenError(f"account {account_id} is frozen")
        leg_specs = list(legs)
        if not leg_specs:
            raise margin_book.InvalidOrderError("order batch must contain at least one leg")
        # Validate every leg and accumulate the total requirement before mutating.
        total_required = 0
        for leg in leg_specs:
            if leg.limit_price <= 0 or leg.qty <= 0:
                raise margin_book.InvalidOrderError(
                    "batch leg price and qty must be positive, got "
                    f"price={leg.limit_price}, qty={leg.qty}"
                )
            total_required += self._collateral_required(leg.limit_price, leg.qty)
        state = self._account(account_id)
        if state.free < total_required:
            raise margin_book.InvalidOrderError(
                f"account {account_id} has insufficient free margin for batch"
            )
        state.free -= total_required
        state.reserved += total_required
        order_ids: List[str] = []
        for leg in leg_specs:
            leg_required = self._collateral_required(leg.limit_price, leg.qty)
            order = self._create_order(
                account_id, leg.side, leg.limit_price, leg.qty, leg_required
            )
            order_ids.append(order.order_id)
        return order_ids

    @override
    @operation
    def replace_order(self, order_id: str, new_price: int, new_qty: int) -> str:
        order = self._lookup_order(order_id)
        if order.state in (margin_book.OrderState.FILLED, margin_book.OrderState.CANCELED):
            raise margin_book.OrderStateError(
                f"order {order_id} is {order.state.value} and cannot be replaced"
            )
        if self._is_frozen(order.account_id):
            raise margin_book.AccountFrozenError(
                f"account {order.account_id} is frozen"
            )
        if new_price <= 0 or new_qty <= 0:
            raise margin_book.InvalidOrderError(
                "replacement price and qty must be positive, got "
                f"price={new_price}, qty={new_qty}"
            )
        state = self._account(order.account_id)
        required = self._collateral_required(new_price, new_qty)
        # The replacement may draw on the existing order's remaining reserve.
        if required > state.free + order.reserved:
            raise margin_book.InvalidOrderError(
                f"account {order.account_id} has insufficient free margin for replacement"
            )
        # Release the original hold and retire it, then place the replacement.
        self._release_order(order)
        state.free -= required
        state.reserved += required
        replacement = self._create_order(
            order.account_id, order.side, new_price, new_qty, required
        )
        return replacement.order_id

    # ------------------------------------------------------------------
    # Order cancellation
    # ------------------------------------------------------------------

    @override
    @operation
    def cancel_order(self, order_id: str) -> None:
        order = self._lookup_order(order_id)
        if order.state in (margin_book.OrderState.FILLED, margin_book.OrderState.CANCELED):
            raise margin_book.OrderStateError(
                f"order {order_id} is {order.state.value} and cannot be canceled"
            )
        self._release_order(order)

    @override
    @operation
    def cancel_all_for_account(self, account_id: str) -> int:
        canceled = 0
        for order in list(self._orders.values()):
            if order.account_id != account_id:
                continue
            if order.state not in (margin_book.OrderState.OPEN, margin_book.OrderState.PARTIAL):
                continue
            self._release_order(order)
            canceled += 1
        return canceled

    # ------------------------------------------------------------------
    # Matching
    # ------------------------------------------------------------------

    def _frozen_crossing_exists(self) -> bool:
        best_bid = self.best_bid
        best_ask = self.best_ask
        if best_bid is None or best_ask is None or best_bid < best_ask:
            return False
        # Any resting buy at or above the best ask locks the book, as does any
        # resting sell at or below the best bid.
        for order_id in self._bid_order_ids:
            order = self._orders[order_id]
            if order.limit_price >= best_ask and self._is_frozen(order.account_id):
                return True
        for order_id in self._ask_order_ids:
            order = self._orders[order_id]
            if order.limit_price <= best_bid and self._is_frozen(order.account_id):
                return True
        return False

    @override
    @operation
    def match_step(self) -> int:
        if self._frozen_crossing_exists():
            raise margin_book.AccountFrozenError("a crossing account is frozen")
        fills = 0
        while self._bid_order_ids and self._ask_order_ids:
            bid = self._orders[self._bid_order_ids[0]]
            ask = self._orders[self._ask_order_ids[0]]
            if bid.limit_price < ask.limit_price:
                break
            # The earlier resting order is the maker and sets the trade price.
            maker = bid if bid.sequence < ask.sequence else ask
            trade_price = maker.limit_price
            trade_qty = min(bid.remaining_qty, ask.remaining_qty)
            self._settle_fill(bid, ask, trade_price, trade_qty)
            fills += 1
            if bid.remaining_qty == 0:
                bid.state = margin_book.OrderState.FILLED
                self._remove_resting(bid)
            else:
                bid.state = margin_book.OrderState.PARTIAL
            if ask.remaining_qty == 0:
                ask.state = margin_book.OrderState.FILLED
                self._remove_resting(ask)
            else:
                ask.state = margin_book.OrderState.PARTIAL
        return fills

    def _settle_fill(
        self,
        bid: _OrderRecord,
        ask: _OrderRecord,
        trade_price: int,
        trade_qty: int,
    ) -> None:
        buyer = self._account(bid.account_id)
        seller = self._account(ask.account_id)
        # Both sides give up the hold for the filled quantity; price improvement
        # beyond the trade price flows back to the respective owner as free margin.
        buyer_release = self._release_filled_hold(bid, trade_qty)
        seller_release = self._release_filled_hold(ask, trade_qty)
        # Released holds leave the reserved ledger in step with settlement so
        # reserved margin never retains collateral for already filled quantity.
        buyer.reserved -= buyer_release
        seller.reserved -= seller_release
        buyer.free += buyer_release
        buyer.free -= trade_price * trade_qty
        seller.free += seller_release
        seller.free += trade_price * trade_qty
        bid.remaining_qty -= trade_qty
        bid.filled_qty += trade_qty
        ask.remaining_qty -= trade_qty
        ask.filled_qty += trade_qty

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    @override
    @operation
    def get_order_status(self, order_id: str) -> margin_book.OrderStatus:
        order = self._lookup_order(order_id)
        return margin_book.OrderStatus(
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
        return sorted(self._accounts.keys())

    @override
    @operation
    def is_account_frozen(self, account_id: str) -> bool:
        return self._is_frozen(account_id)

    @override
    @operation
    def has_frozen_crossing_account(self) -> bool:
        return self._frozen_crossing_exists()

    @override
    @operation
    def open_order_ids(self) -> Sequence[str]:
        return [
            order_id
            for order_id, order in self._orders.items()
            if order.state in (margin_book.OrderState.OPEN, margin_book.OrderState.PARTIAL)
        ]

    @override
    @operation
    def order_exists(self, order_id: str) -> bool:
        return order_id in self._orders

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:41:35Z
# LAST_CHANGED: 2026-11-18T16:39:26Z
# CHANGES:
# - [2026-11-18T16:37:56Z] [kind:new] [Lines: 1-2, 5-416, 421-470] Delta: Implemented MarginBookImpl: per-account free/reserved margin, freeze and transfer rules, atomic batch/replace, and price-time matching at maker price with fee-adjusted collateral settlement. | Why: Provide a concrete book realizing the margin book contract while conserving system collateral.
# - [2026-11-18T16:39:26Z] [kind:fix] [Lines: 417-420] [Scope: _settle_fill, _release_filled_hold] Delta: Settlement now debits the account reserved-margin ledger by the holds released on each fill for both buyer and seller, keeping reserved balances in step with order reserves. | Why: Reserved margin must not retain collateral for filled quantity; only unfilled holds stay reserved.
# COVERAGE_AUDIT: 2026-11-18T16:41:35Z
# QA_AUDIT: 2026-11-18T16:41:23Z
# --- END AUTOFAB METADATA ---

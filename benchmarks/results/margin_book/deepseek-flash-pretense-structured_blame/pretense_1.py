# === File: margin_book_impl_pretense.py ===
from __future__ import annotations

from typing import Optional, Sequence

from pretense import (
    sut,
)
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import (
    LifecycleRegistry,
    LifecycleTestCase,
    enter_phase,
    get_singleton,
    system,
)

from margin_book_deepseek_flash_1.parts.margin_book.lib.margin_book import (
    AccountFrozenError,
    InvalidAmountError,
    InvalidOrderError,
    MarginBook,
    OrderLegSpec,
    OrderNotFoundError,
    OrderSide,
    OrderState,
    OrderStateError,
    OrderStatus,
)
from margin_book_deepseek_flash_1.parts.margin_book.lib.margin_book_impl import (
    MarginBookImpl,
)
from margin_book_deepseek_flash_1.parts.margin_book.pretense.margin_book_pretense import (
    MarginBookStateMachine,
)


class MarginBookImplStateMachine(MarginBookStateMachine):
    """Implementation binding for the concrete margin-backed order book."""

    def inner_best_bid(self) -> Optional[int]:
        return sut(MarginBookImpl).best_bid

    def inner_best_ask(self) -> Optional[int]:
        return sut(MarginBookImpl).best_ask

    def inner_free_margin(self, account_id: str) -> int:
        return sut(MarginBookImpl).free_margin(account_id)

    def inner_reserved_margin(self, account_id: str) -> int:
        return sut(MarginBookImpl).reserved_margin(account_id)

    def inner_deposit(self, account_id: str, amount: int) -> int:
        return sut(MarginBookImpl).deposit(account_id, amount)

    def inner_transfer_margin(
        self, from_account: str, to_account: str, amount: int
    ) -> None:
        sut(MarginBookImpl).transfer_margin(from_account, to_account, amount)

    def inner_freeze_account(self, account_id: str) -> None:
        sut(MarginBookImpl).freeze_account(account_id)

    def inner_unfreeze_account(self, account_id: str) -> None:
        sut(MarginBookImpl).unfreeze_account(account_id)

    def inner_place_limit_order(
        self, account_id: str, side: OrderSide, price: int, qty: int
    ) -> str:
        return sut(MarginBookImpl).place_limit_order(account_id, side, price, qty)

    def inner_place_order_batch(
        self, account_id: str, legs: Sequence[OrderLegSpec]
    ) -> Sequence[str]:
        return sut(MarginBookImpl).place_order_batch(account_id, legs)

    def inner_replace_order(
        self, order_id: str, new_price: int, new_qty: int
    ) -> str:
        return sut(MarginBookImpl).replace_order(order_id, new_price, new_qty)

    def inner_cancel_order(self, order_id: str) -> None:
        sut(MarginBookImpl).cancel_order(order_id)

    def inner_cancel_all_for_account(self, account_id: str) -> int:
        return sut(MarginBookImpl).cancel_all_for_account(account_id)

    def inner_match_step(self) -> int:
        return sut(MarginBookImpl).match_step()

    def inner_get_order_status(self, order_id: str) -> Optional[OrderStatus]:
        return sut(MarginBookImpl).get_order_status(order_id)

    def inner_account_ids(self) -> Sequence[str]:
        return sut(MarginBookImpl).account_ids()

    def inner_is_account_frozen(self, account_id: str) -> bool:
        return sut(MarginBookImpl).is_account_frozen(account_id)

    def inner_has_frozen_crossing_account(self) -> bool:
        return sut(MarginBookImpl).has_frozen_crossing_account()

    def inner_open_order_ids(self) -> Sequence[str]:
        return sut(MarginBookImpl).open_order_ids()


class TestMarginBookImplReal(LifecycleTestCase):
    """Real-SUT contract and implementation-facet tests for MarginBookImpl."""

    target = MarginBookImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = MarginBookImplStateMachine(
            singletons={MarginBookImpl: self.sut, MarginBook: self.sut}
        )
        self.checked = self.sm.as_checked(MarginBook, self.sut)

    # ------------------------------------------------------------------
    # Quotes and balances
    # ------------------------------------------------------------------

    def test_empty_book_has_no_quotes(self) -> None:
        assert self.checked.best_bid is None
        assert self.checked.best_ask is None

    def test_unknown_account_defaults_to_zero(self) -> None:
        assert self.checked.free_margin("acct-unknown") == 0
        assert self.checked.reserved_margin("acct-unknown") == 0

    def test_deposit_credits_free_margin(self) -> None:
        assert self.checked.deposit("acct-a", 1000) == 1000
        assert self.checked.free_margin("acct-a") == 1000
        assert self.checked.deposit("acct-a", 250) == 1250
        assert self.checked.free_margin("acct-a") == 1250

    def test_freeze_and_unfreeze_preserve_balances(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.freeze_account("acct-a")
        assert self.sut.is_account_frozen("acct-a")
        assert self.checked.free_margin("acct-a") == 1000
        assert self.checked.reserved_margin("acct-a") == 0
        self.checked.unfreeze_account("acct-a")
        assert not self.sut.is_account_frozen("acct-a")
        assert self.checked.free_margin("acct-a") == 1000

    def test_transfer_between_accounts(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.deposit("acct-b", 500)
        self.checked.transfer_margin("acct-a", "acct-b", 300)
        assert self.checked.free_margin("acct-a") == 700
        assert self.checked.free_margin("acct-b") == 800

    def test_transfer_to_self_preserves_balances(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.transfer_margin("acct-a", "acct-a", 300)
        assert self.checked.free_margin("acct-a") == 1000

    # ------------------------------------------------------------------
    # Placement, replacement, and cancellation (small, surcharge-free)
    # ------------------------------------------------------------------

    def test_place_and_cancel_small_order(self) -> None:
        self.checked.deposit("acct-a", 1000)
        order_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 5
        )
        status = self.checked.get_order_status(order_id)
        assert status.state == OrderState.OPEN
        assert status.remaining_qty == 5
        assert self.checked.best_bid == 10
        self.checked.cancel_order(order_id)
        canceled = self.checked.get_order_status(order_id)
        assert canceled.state == OrderState.CANCELED
        assert self.checked.free_margin("acct-a") == 1000
        assert tuple(self.sut.open_order_ids()) == ()

    def test_place_order_batch_small(self) -> None:
        self.checked.deposit("acct-a", 1000)
        legs = (
            OrderLegSpec(OrderSide.BUY, 10, 5),
            OrderLegSpec(OrderSide.SELL, 20, 2),
        )
        order_ids = self.checked.place_order_batch("acct-a", legs)
        assert len(order_ids) == 2
        first = self.checked.get_order_status(order_ids[0])
        second = self.checked.get_order_status(order_ids[1])
        assert first.side == OrderSide.BUY
        assert first.limit_price == 10
        assert second.side == OrderSide.SELL
        assert second.limit_price == 20
        assert self.checked.free_margin("acct-a") == 910

    def test_replace_small_order(self) -> None:
        self.checked.deposit("acct-a", 1000)
        order_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 5
        )
        new_order_id = self.checked.replace_order(order_id, 12, 10)
        old_status = self.checked.get_order_status(order_id)
        new_status = self.checked.get_order_status(new_order_id)
        assert old_status.state == OrderState.CANCELED
        assert new_status.state == OrderState.OPEN
        assert new_status.limit_price == 12
        assert new_status.remaining_qty == 10
        assert self.checked.free_margin("acct-a") == 880

    def test_cancel_all_for_account_counts_and_releases(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.place_limit_order("acct-a", OrderSide.BUY, 11, 2)
        self.checked.place_limit_order("acct-a", OrderSide.SELL, 21, 3)
        canceled = self.checked.cancel_all_for_account("acct-a")
        assert canceled == 2
        assert self.checked.free_margin("acct-a") == 1000
        assert tuple(self.sut.open_order_ids()) == ()

    def test_cancel_all_filters_accounts_and_terminal_orders(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.deposit("acct-b", 1000)
        open_a = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 1
        )
        terminal_a = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 11, 1
        )
        self.checked.cancel_order(terminal_a)
        open_b = self.checked.place_limit_order(
            "acct-b", OrderSide.BUY, 12, 1
        )
        canceled = self.checked.cancel_all_for_account("acct-a")
        assert canceled == 1
        assert (
            self.checked.get_order_status(open_a).state
            == OrderState.CANCELED
        )
        assert (
            self.checked.get_order_status(terminal_a).state
            == OrderState.CANCELED
        )
        assert self.checked.get_order_status(open_b).state == OrderState.OPEN
        assert self.checked.free_margin("acct-a") == 1000
        assert self.checked.reserved_margin("acct-a") == 0
        assert self.checked.reserved_margin("acct-b") == 12

    def test_match_step_with_crossing_pair(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.deposit("acct-b", 1000)
        buy_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 5
        )
        sell_id = self.checked.place_limit_order(
            "acct-b", OrderSide.SELL, 10, 5
        )
        fills = self.checked.match_step()
        assert fills > 0
        assert self.checked.get_order_status(buy_id).state == OrderState.FILLED
        assert self.checked.get_order_status(sell_id).state == OrderState.FILLED
        assert self.checked.best_bid is None
        assert self.checked.best_ask is None

    def test_match_step_without_cross_returns_zero(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.deposit("acct-b", 1000)
        self.checked.place_limit_order("acct-a", OrderSide.BUY, 10, 5)
        self.checked.place_limit_order("acct-b", OrderSide.SELL, 20, 5)
        assert self.checked.match_step() == 0

    def test_best_quotes_select_top_of_book(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.deposit("acct-b", 1000)
        self.checked.deposit("acct-c", 1000)
        self.checked.place_limit_order("acct-a", OrderSide.BUY, 10, 1)
        self.checked.place_limit_order("acct-b", OrderSide.BUY, 15, 1)
        self.checked.place_limit_order("acct-c", OrderSide.BUY, 12, 1)
        self.checked.place_limit_order("acct-a", OrderSide.SELL, 30, 1)
        self.checked.place_limit_order("acct-b", OrderSide.SELL, 25, 1)
        self.checked.place_limit_order("acct-c", OrderSide.SELL, 28, 1)
        assert self.checked.best_bid == 15
        assert self.checked.best_ask == 25

    def test_match_fills_highest_bid_first(self) -> None:
        self.checked.deposit("acct-bid-low", 1000)
        self.checked.deposit("acct-bid-high", 1000)
        self.checked.deposit("acct-ask", 1000)
        low_id = self.checked.place_limit_order(
            "acct-bid-low", OrderSide.BUY, 12, 1
        )
        high_id = self.checked.place_limit_order(
            "acct-bid-high", OrderSide.BUY, 14, 1
        )
        ask_id = self.checked.place_limit_order(
            "acct-ask", OrderSide.SELL, 10, 1
        )
        assert self.checked.best_bid == 14
        assert self.checked.match_step() == 1
        assert self.checked.get_order_status(high_id).state == OrderState.FILLED
        assert self.checked.get_order_status(low_id).state == OrderState.OPEN
        assert self.checked.get_order_status(ask_id).state == OrderState.FILLED
        self.checked.place_limit_order("acct-ask", OrderSide.SELL, 11, 1)
        assert self.checked.match_step() == 1
        assert self.checked.get_order_status(low_id).state == OrderState.FILLED

    def test_match_fills_lowest_ask_first(self) -> None:
        self.checked.deposit("acct-ask-high", 1000)
        self.checked.deposit("acct-ask-low", 1000)
        self.checked.deposit("acct-bid", 1000)
        high_id = self.checked.place_limit_order(
            "acct-ask-high", OrderSide.SELL, 12, 1
        )
        low_id = self.checked.place_limit_order(
            "acct-ask-low", OrderSide.SELL, 10, 1
        )
        buy_id = self.checked.place_limit_order(
            "acct-bid", OrderSide.BUY, 20, 1
        )
        assert self.checked.best_ask == 10
        assert self.checked.match_step() == 1
        assert self.checked.get_order_status(low_id).state == OrderState.FILLED
        assert self.checked.get_order_status(high_id).state == OrderState.OPEN
        assert self.checked.get_order_status(buy_id).state == OrderState.FILLED

    def test_match_fills_earliest_buy_at_equal_price(self) -> None:
        self.checked.deposit("acct-first", 1000)
        self.checked.deposit("acct-second", 1000)
        self.checked.deposit("acct-ask", 1000)
        first_id = self.checked.place_limit_order(
            "acct-first", OrderSide.BUY, 10, 1
        )
        second_id = self.checked.place_limit_order(
            "acct-second", OrderSide.BUY, 10, 1
        )
        ask_id = self.checked.place_limit_order(
            "acct-ask", OrderSide.SELL, 10, 1
        )
        assert self.checked.match_step() == 1
        assert self.checked.get_order_status(first_id).state == OrderState.FILLED
        assert self.checked.get_order_status(second_id).state == OrderState.OPEN
        assert self.checked.get_order_status(ask_id).state == OrderState.FILLED

    def test_match_fills_earliest_sell_at_equal_price(self) -> None:
        self.checked.deposit("acct-first", 1000)
        self.checked.deposit("acct-second", 1000)
        self.checked.deposit("acct-bid", 1000)
        first_id = self.checked.place_limit_order(
            "acct-first", OrderSide.SELL, 10, 1
        )
        second_id = self.checked.place_limit_order(
            "acct-second", OrderSide.SELL, 10, 1
        )
        buy_id = self.checked.place_limit_order(
            "acct-bid", OrderSide.BUY, 10, 1
        )
        assert self.checked.match_step() == 1
        assert self.checked.get_order_status(first_id).state == OrderState.FILLED
        assert self.checked.get_order_status(second_id).state == OrderState.OPEN
        assert self.checked.get_order_status(buy_id).state == OrderState.FILLED

    def test_match_partial_fill_leaves_residual_state(self) -> None:
        self.checked.deposit("acct-buyer", 1000)
        self.checked.deposit("acct-seller", 1000)
        buy_id = self.checked.place_limit_order(
            "acct-buyer", OrderSide.BUY, 10, 10
        )
        sell_id = self.checked.place_limit_order(
            "acct-seller", OrderSide.SELL, 10, 4
        )
        assert self.checked.match_step() == 1
        buy_status = self.checked.get_order_status(buy_id)
        sell_status = self.checked.get_order_status(sell_id)
        assert buy_status.state == OrderState.PARTIAL
        assert buy_status.remaining_qty == 6
        assert buy_status.filled_qty == 4
        assert sell_status.state == OrderState.FILLED
        assert sell_status.remaining_qty == 0
        assert sell_status.filled_qty == 4
        assert self.checked.best_bid == 10
        assert self.checked.best_ask is None

    # ------------------------------------------------------------------
    # Contract errors
    # ------------------------------------------------------------------

    def test_deposit_nonpositive_amount_raises(self) -> None:
        self.checked.violating(InvalidAmountError).deposit("acct-a", 0)

    def test_transfer_nonpositive_amount_raises(self) -> None:
        self.checked.deposit("acct-a", 100)
        self.checked.violating(InvalidAmountError).transfer_margin(
            "acct-a", "acct-b", 0
        )

    def test_transfer_insufficient_margin_raises(self) -> None:
        self.checked.deposit("acct-a", 10)
        self.checked.violating(InvalidOrderError).transfer_margin(
            "acct-a", "acct-b", 100
        )

    def test_transfer_frozen_source_raises(self) -> None:
        self.checked.deposit("acct-a", 100)
        self.checked.freeze_account("acct-a")
        self.checked.violating(AccountFrozenError).transfer_margin(
            "acct-a", "acct-b", 1
        )

    def test_place_nonpositive_price_raises(self) -> None:
        self.checked.deposit("acct-a", 100)
        self.checked.violating(InvalidOrderError).place_limit_order(
            "acct-a", OrderSide.BUY, 0, 5
        )

    def test_place_nonpositive_qty_raises(self) -> None:
        self.checked.deposit("acct-a", 100)
        self.checked.violating(InvalidOrderError).place_limit_order(
            "acct-a", OrderSide.BUY, 10, 0
        )

    def test_place_insufficient_margin_raises(self) -> None:
        self.checked.deposit("acct-a", 10)
        self.checked.violating(InvalidOrderError).place_limit_order(
            "acct-a", OrderSide.BUY, 100, 5
        )

    def test_place_frozen_account_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.freeze_account("acct-a")
        self.checked.violating(AccountFrozenError).place_limit_order(
            "acct-a", OrderSide.BUY, 10, 5
        )

    def test_place_order_batch_empty_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.violating(InvalidOrderError).place_order_batch(
            "acct-a", ()
        )

    def test_place_order_batch_frozen_account_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.freeze_account("acct-a")
        self.checked.violating(AccountFrozenError).place_order_batch(
            "acct-a", (OrderLegSpec(OrderSide.BUY, 10, 5),)
        )

    def test_place_order_batch_nonpositive_leg_price_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.violating(InvalidOrderError).place_order_batch(
            "acct-a", (OrderLegSpec(OrderSide.BUY, 0, 5),)
        )

    def test_place_order_batch_nonpositive_leg_qty_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.violating(InvalidOrderError).place_order_batch(
            "acct-a", (OrderLegSpec(OrderSide.BUY, 10, 0),)
        )

    def test_place_order_batch_insufficient_margin_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        legs = (
            OrderLegSpec(OrderSide.BUY, 10, 100),
            OrderLegSpec(OrderSide.SELL, 10, 50),
        )
        self.checked.violating(InvalidOrderError).place_order_batch(
            "acct-a", legs
        )

    def test_replace_unknown_order_raises(self) -> None:
        self.checked.violating(OrderNotFoundError).replace_order(
            "order-unknown", 10, 1
        )

    def test_replace_canceled_order_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        order_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 1
        )
        self.checked.cancel_order(order_id)
        self.checked.violating(OrderStateError).replace_order(order_id, 10, 1)

    def test_replace_frozen_account_raises(self) -> None:
        self.checked.deposit("acct-a", 100)
        order_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 1
        )
        self.checked.freeze_account("acct-a")
        self.checked.violating(AccountFrozenError).replace_order(
            order_id, 5, 1
        )

    def test_replace_excess_collateral_raises(self) -> None:
        self.checked.deposit("acct-a", 100)
        order_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 1
        )
        self.checked.violating(InvalidOrderError).replace_order(
            order_id, 100, 100
        )

    def test_replace_nonpositive_price_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        order_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 1
        )
        self.checked.violating(InvalidOrderError).replace_order(
            order_id, 0, 1
        )

    def test_replace_nonpositive_qty_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        order_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 1
        )
        self.checked.violating(InvalidOrderError).replace_order(
            order_id, 10, 0
        )

    def test_cancel_unknown_order_raises(self) -> None:
        self.checked.violating(OrderNotFoundError).cancel_order(
            "order-unknown"
        )

    def test_cancel_canceled_order_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        order_id = self.checked.place_limit_order(
            "acct-a", OrderSide.BUY, 10, 1
        )
        self.checked.cancel_order(order_id)
        self.checked.violating(OrderStateError).cancel_order(order_id)

    def test_match_step_frozen_crossing_raises(self) -> None:
        self.checked.deposit("acct-a", 1000)
        self.checked.deposit("acct-b", 1000)
        self.checked.place_limit_order("acct-a", OrderSide.BUY, 10, 5)
        self.checked.place_limit_order("acct-b", OrderSide.SELL, 10, 5)
        self.checked.freeze_account("acct-a")
        self.checked.violating(AccountFrozenError).match_step()

    def test_match_step_frozen_sell_crossing_raises(self) -> None:
        self.checked.deposit("acct-buyer", 1000)
        self.checked.deposit("acct-seller", 1000)
        self.checked.place_limit_order("acct-buyer", OrderSide.BUY, 10, 5)
        self.checked.place_limit_order("acct-seller", OrderSide.SELL, 10, 5)
        self.checked.freeze_account("acct-seller")
        self.checked.violating(AccountFrozenError).match_step()

    def test_status_unknown_order_raises(self) -> None:
        self.checked.violating(OrderNotFoundError).get_order_status(
            "order-unknown"
        )

    # ------------------------------------------------------------------
    # Implementation-only facets: fee-tier collateral and settlement
    # ------------------------------------------------------------------

    def test_place_order_reserves_fee_surcharge(self) -> None:
        self.sut.deposit("acct-a", 10000)
        self.sut.place_limit_order("acct-a", OrderSide.BUY, 100, 10)
        assert self.sut.reserved_margin("acct-a") == 1010
        assert self.sut.free_margin("acct-a") == 8990

    def test_place_order_below_fee_tier_reserves_notional(self) -> None:
        self.sut.deposit("acct-a", 10000)
        self.sut.place_limit_order("acct-a", OrderSide.BUY, 99, 10)
        assert self.sut.reserved_margin("acct-a") == 990
        assert self.sut.free_margin("acct-a") == 9010

    def test_place_order_batch_reserves_cumulative_surcharge(self) -> None:
        self.sut.deposit("acct-a", 10000)
        legs = (
            OrderLegSpec(OrderSide.BUY, 100, 10),
            OrderLegSpec(OrderSide.SELL, 50, 30),
        )
        order_ids = self.sut.place_order_batch("acct-a", legs)
        assert len(order_ids) == 2
        assert self.sut.reserved_margin("acct-a") == 2525
        assert self.sut.free_margin("acct-a") == 7475
        first = self.sut.get_order_status(order_ids[0])
        second = self.sut.get_order_status(order_ids[1])
        assert first.limit_price == 100
        assert second.limit_price == 50

    def test_cancel_releases_surcharge_hold(self) -> None:
        self.sut.deposit("acct-a", 10000)
        order_id = self.sut.place_limit_order(
            "acct-a", OrderSide.BUY, 100, 10
        )
        self.sut.cancel_order(order_id)
        assert self.sut.free_margin("acct-a") == 10000
        assert self.sut.reserved_margin("acct-a") == 0

    def test_replace_swaps_surcharge_hold(self) -> None:
        self.sut.deposit("acct-a", 10000)
        order_id = self.sut.place_limit_order(
            "acct-a", OrderSide.BUY, 100, 10
        )
        new_order_id = self.sut.replace_order(order_id, 200, 10)
        assert self.sut.get_order_status(order_id).state == OrderState.CANCELED
        assert self.sut.get_order_status(new_order_id).state == OrderState.OPEN
        assert self.sut.reserved_margin("acct-a") == 2020
        assert self.sut.free_margin("acct-a") == 7980

    def test_match_settles_at_maker_price(self) -> None:
        self.sut.deposit("acct-b", 5000)
        self.sut.deposit("acct-a", 5000)
        sell_id = self.sut.place_limit_order(
            "acct-b", OrderSide.SELL, 100, 10
        )
        buy_id = self.sut.place_limit_order(
            "acct-a", OrderSide.BUY, 120, 10
        )
        fills = self.sut.match_step()
        assert fills > 0
        assert self.sut.get_order_status(buy_id).state == OrderState.FILLED
        assert self.sut.get_order_status(sell_id).state == OrderState.FILLED
        assert self.sut.free_margin("acct-a") == 4000
        assert self.sut.free_margin("acct-b") == 6000
        assert (
            self.sut.free_margin("acct-a")
            + self.sut.reserved_margin("acct-a")
            + self.sut.free_margin("acct-b")
            + self.sut.reserved_margin("acct-b")
            == 10000
        )

    def test_open_order_ids_tracks_lifecycle(self) -> None:
        self.sut.deposit("acct-a", 1000)
        first = self.sut.place_limit_order("acct-a", OrderSide.BUY, 10, 1)
        second = self.sut.place_limit_order("acct-a", OrderSide.SELL, 20, 1)
        self.sut.cancel_order(first)
        assert tuple(self.sut.open_order_ids()) == (second,)

    def test_account_ids_sorted(self) -> None:
        self.sut.deposit("zeta", 10)
        self.sut.deposit("alpha", 10)
        assert tuple(self.sut.account_ids()) == ("alpha", "zeta")


def make_sut() -> MarginBookImpl:
    registry = LifecycleRegistry()
    registry.register_singleton(MarginBookImpl)
    enter_phase(system, registry=registry).__enter__()
    return get_singleton(MarginBookImpl)


MarginBookImplFuzzTest = compile_hypothesis_test_case(
    MarginBookImplStateMachine,
    sut_factory=make_sut,
    name="MarginBookImplFuzzTest",
)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T17:31:29Z
# LAST_CHANGED: 2026-11-18T17:27:10Z
# CHANGES:
# - [2026-11-18T17:01:33Z] [kind:new] [Lines: 3, 9-90, 92-174, 176-213, 243-266, 378-441, 464-493, 512-532, 541-626, 628-639, del@6, del@7] [Scope: MarginBookImplStateMachine, TestMarginBookImplReal, make_sut] Delta: Add MarginBookImplStateMachine delegating all inner hooks to MarginBookImpl plus TestMarginBookImplReal covering balances, orders, atomic batch/replace/cancel, matching, contract errors, and fee-tier surcharge settlement. | Why: Bind the real margin book SUT to the shared interface contract and verify impl-only collateral and settlement facets.
# - [2026-11-18T17:07:46Z] [kind:behavior] [Lines: 8, 640-646] [Scope: MarginBookImplStateMachine, make_sut, MarginBookImplFuzzTest] Delta: Add MarginBookImplFuzzTest compiled over MarginBookImplStateMachine with make_sut, now that interface guards use fee-adjusted required_margin thresholds. | Why: Fuzz the real margin book against the shared contract with surcharge-consistent margin sufficiency.
# - [2026-11-18T17:14:29Z] [kind:fix] [Lines: 267-356] [Scope: TestMarginBookImplReal] Delta: Add multi-order tests: top-of-book best bid/ask selection, highest-bid and lowest-ask matching priority, and earliest-sequence tie-breaks on both sides. | Why: Exercise grounded price-time priority and best-quote selection cited by pretense_spec_qa feedback.
# - [2026-11-18T17:16:51Z] [kind:fix] [Lines: 175, 214, 627] [Scope: TestMarginBookImplReal] Delta: Normalize contracted Sequence[str] results with tuple() before comparing against literal tuples in open_order_ids assertions. | Why: Remove uncontracted container-type equality in open-order oracle assertions flagged by pretense_qa.
# - [2026-11-18T17:22:33Z] [kind:fix] [Lines: 215-242, 357-377, 442-463, 494-511, 533-540, del@3] [Scope: MarginBookImplStateMachine, TestMarginBookImplReal] Delta: Return None for unknown status lookups so contract violations reach the SUT; add batch leg/insufficient-margin, replace param, cancel-all filtering, frozen-sell, and partial-fill witnesses. | Why: Resolve pretense_coverage unexercised precondition and transition-starvation feedback.
# - [2026-11-18T17:27:10Z] [kind:fix] [Lines: 91, del@3] [Scope: MarginBookImplStateMachine.inner_get_order_status] Delta: Restore direct status-hook delegation so unknown-order lookups surface OrderNotFoundError from the SUT to the violating dispatch, as pretense_qa requires. | Why: Fix contracted error suppression: the status hook must not swallow the SUT missing-order violation.
# PRETENSE_COVERAGE_AUDIT: 2026-11-18T17:31:29Z
# PRETENSE_QA_AUDIT: 2026-11-18T17:31:14Z
# PRE_REQ_AUDIT: 2026-11-18T17:27:17Z
# --- END AUTOFAB METADATA ---


# === File: margin_book_pretense.py ===
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Optional, Sequence
import unittest

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    synthesize_fake,
    transition,
)
from pretense.compiler import compile_hypothesis_test_case

from margin_book_deepseek_flash_1.parts.margin_book.lib.margin_book import (
    AccountFrozenError,
    InvalidAmountError,
    InvalidOrderError,
    MarginBook,
    OrderLegSpec,
    OrderNotFoundError,
    OrderSide,
    OrderState,
    OrderStateError,
    OrderStatus,
)

# ==============================================================================
# PART A: INTERFACE SPECIFICATION AND FAKE
# ==============================================================================


def required_margin(notional: int) -> int:
    """Returns the collateral hold for a notional, including its tiered fee surcharge."""
    if notional < 1000:
        return notional
    return notional + notional // 100


class MarginBookStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for the unified margin-backed order book."""

    # ------------------------------------------------------------------
    # Quotes
    # ------------------------------------------------------------------

    @transition(name="best_bid")
    def best_bid(self) -> Optional[int]:
        ret = self.inner_best_bid()
        assert ret is None or ret > 0
        return ret

    @transition(name="best_ask")
    def best_ask(self) -> Optional[int]:
        ret = self.inner_best_ask()
        assert ret is None or ret > 0
        return ret

    # ------------------------------------------------------------------
    # Margin balances
    # ------------------------------------------------------------------

    @transition(MarginBook.free_margin)
    def free_margin(self, account_id: str) -> int:
        known = account_id in self.inner_account_ids()
        ret = self.inner_free_margin(account_id)
        assert ret >= 0
        assert known or ret == 0  # [slug:margin_book.balance.default_zero]
        return ret

    @transition(MarginBook.reserved_margin)
    def reserved_margin(self, account_id: str) -> int:
        known = account_id in self.inner_account_ids()
        ret = self.inner_reserved_margin(account_id)
        assert ret >= 0
        assert known or ret == 0  # [slug:margin_book.balance.reserved_zero]
        return ret

    @transition(MarginBook.deposit)
    def deposit(self, account_id: str, amount: int) -> int:
        invalid(amount, lambda: (0, -1, -1000))
        require_arg(amount > 0, error=InvalidAmountError)  # [slug:margin_book.deposit.positive_amount]
        before = self.inner_free_margin(account_id)
        ret = self.inner_deposit(account_id, amount)
        after = self.inner_free_margin(account_id)
        assert ret == after
        assert after == before + amount  # [slug:margin_book.deposit.credit_free]
        return ret

    @transition(MarginBook.transfer_margin)
    def transfer_margin(
        self, from_account: str, to_account: str, amount: int
    ) -> None:
        invalid(amount, lambda: (0, -1, -1000))
        require_arg(
            not self.inner_is_account_frozen(from_account),
            error=AccountFrozenError,
        )  # [slug:margin_book.transfer.accounts_not_frozen]
        require_arg(
            not self.inner_is_account_frozen(to_account),
            error=AccountFrozenError,
        )  # [slug:margin_book.transfer.accounts_not_frozen]
        require_arg(amount > 0, error=InvalidAmountError)  # [slug:margin_book.transfer.positive_amount]
        require_arg(
            self.inner_free_margin(from_account) >= amount,
            error=InvalidOrderError,
        )  # [slug:margin_book.transfer.sufficient_margin]
        from_before = self.inner_free_margin(from_account)
        to_before = self.inner_free_margin(to_account)
        self.inner_transfer_margin(from_account, to_account, amount)
        from_after = self.inner_free_margin(from_account)
        to_after = self.inner_free_margin(to_account)
        if from_account == to_account:
            assert from_after == from_before  # [slug:margin_book.transfer.self_noop]
            assert to_after == to_before
        else:
            assert from_after == from_before - amount  # [slug:margin_book.transfer.atomic_move]
            assert to_after == to_before + amount

    # ------------------------------------------------------------------
    # Account freeze state
    # ------------------------------------------------------------------

    @transition(MarginBook.freeze_account)
    def freeze_account(self, account_id: str) -> None:
        free_before = self.inner_free_margin(account_id)
        reserved_before = self.inner_reserved_margin(account_id)
        self.inner_freeze_account(account_id)
        frozen = self.inner_is_account_frozen(account_id)
        free_after = self.inner_free_margin(account_id)
        reserved_after = self.inner_reserved_margin(account_id)
        assert frozen  # [slug:margin_book.freeze.set_frozen]
        assert free_after == free_before
        assert reserved_after == reserved_before

    @transition(MarginBook.unfreeze_account)
    def unfreeze_account(self, account_id: str) -> None:
        free_before = self.inner_free_margin(account_id)
        reserved_before = self.inner_reserved_margin(account_id)
        self.inner_unfreeze_account(account_id)
        frozen = self.inner_is_account_frozen(account_id)
        free_after = self.inner_free_margin(account_id)
        reserved_after = self.inner_reserved_margin(account_id)
        assert not frozen  # [slug:margin_book.unfreeze.clear_frozen]
        assert free_after == free_before
        assert reserved_after == reserved_before

    # ------------------------------------------------------------------
    # Order placement
    # ------------------------------------------------------------------

    @transition(MarginBook.place_limit_order)
    def place_limit_order(
        self, account_id: str, side: OrderSide, price: int, qty: int
    ) -> str:
        invalid(price, lambda: (0, -1, -1000))
        invalid(qty, lambda: (0, -1, -1000))
        require_arg(
            not self.inner_is_account_frozen(account_id),
            error=AccountFrozenError,
        )  # [slug:margin_book.place.account_not_frozen]
        require_arg(price > 0, error=InvalidOrderError)  # [slug:margin_book.place.valid_params]
        require_arg(qty > 0, error=InvalidOrderError)  # [slug:margin_book.place.valid_params]
        require_arg(
            required_margin(price * qty) <= self.inner_free_margin(account_id),
            error=InvalidOrderError,
        )  # [slug:margin_book.place.valid_params]
        open_before = self.inner_open_order_ids()
        free_before = self.inner_free_margin(account_id)
        reserved_before = self.inner_reserved_margin(account_id)
        order_id = self.inner_place_limit_order(account_id, side, price, qty)
        status = self.inner_get_order_status(order_id)
        free_after = self.inner_free_margin(account_id)
        reserved_after = self.inner_reserved_margin(account_id)
        assert status is not None
        assert order_id not in open_before
        assert status.state == OrderState.OPEN  # [slug:margin_book.place.creates_open]
        assert status.account_id == account_id
        assert status.side == side
        assert status.limit_price == price
        assert status.remaining_qty == qty
        assert status.filled_qty == 0
        assert free_after + reserved_after == free_before + reserved_before
        assert reserved_after >= reserved_before + price * qty
        assert free_after <= free_before - price * qty
        return order_id

    @transition(MarginBook.place_order_batch)
    def place_order_batch(
        self, account_id: str, legs: Sequence[OrderLegSpec]
    ) -> Sequence[str]:
        invalid(legs, lambda: ((),))
        require_arg(
            not self.inner_is_account_frozen(account_id),
            error=AccountFrozenError,
        )  # [slug:margin_book.batch.account_not_frozen]
        require_arg(len(legs) > 0, error=InvalidOrderError)  # [slug:margin_book.batch.non_empty_valid]
        require_arg(
            all(leg.limit_price > 0 and leg.qty > 0 for leg in legs),
            error=InvalidOrderError,
        )  # [slug:margin_book.batch.non_empty_valid]
        require_arg(
            sum(
                required_margin(leg.limit_price * leg.qty) for leg in legs
            )
            <= self.inner_free_margin(account_id),
            error=InvalidOrderError,
        )  # [slug:margin_book.batch.non_empty_valid]
        collateral = sum(leg.limit_price * leg.qty for leg in legs)
        open_before = self.inner_open_order_ids()
        free_before = self.inner_free_margin(account_id)
        reserved_before = self.inner_reserved_margin(account_id)
        order_ids = self.inner_place_order_batch(account_id, legs)
        statuses = tuple(
            self.inner_get_order_status(order_id) for order_id in order_ids
        )
        free_after = self.inner_free_margin(account_id)
        reserved_after = self.inner_reserved_margin(account_id)
        assert len(order_ids) == len(legs)  # [slug:margin_book.batch.atomic_place]
        assert all(order_id not in open_before for order_id in order_ids)
        assert all(
            status is not None
            and status.state == OrderState.OPEN
            and status.account_id == account_id
            and status.side == legs[index].side
            and status.limit_price == legs[index].limit_price
            and status.remaining_qty == legs[index].qty
            and status.filled_qty == 0
            for index, status in enumerate(statuses)
        )
        assert free_after + reserved_after == free_before + reserved_before
        assert reserved_after >= reserved_before + collateral
        assert free_after <= free_before - collateral
        return order_ids

    @transition(MarginBook.replace_order)
    def replace_order(self, order_id: str, new_price: int, new_qty: int) -> str:
        invalid(new_price, lambda: (0, -1, -1000))
        invalid(new_qty, lambda: (0, -1, -1000))
        before = self.inner_get_order_status(order_id)
        require_arg(
            before is not None, error=OrderNotFoundError
        )  # [slug:margin_book.replace.known_order]
        require_arg(
            before is not None
            and (
                before.state == OrderState.OPEN
                or before.state == OrderState.PARTIAL
            ),
            error=OrderStateError,
        )  # [slug:margin_book.replace.replaceable_state]
        require_arg(
            before is not None and new_price > 0,
            error=InvalidOrderError,
        )  # [slug:margin_book.replace.valid_params]
        require_arg(
            before is not None and new_qty > 0,
            error=InvalidOrderError,
        )  # [slug:margin_book.replace.valid_params]
        require_arg(
            before is not None
            and required_margin(new_price * new_qty)
            <= self.inner_free_margin(before.account_id)
            + required_margin(before.limit_price * before.remaining_qty),
            error=InvalidOrderError,
        )  # [slug:margin_book.replace.valid_params]
        require_arg(
            before is not None
            and not self.inner_is_account_frozen(before.account_id),
            error=AccountFrozenError,
        )  # [slug:margin_book.replace.account_not_frozen]
        assert before is not None
        released = before.limit_price * before.remaining_qty
        reserved_new = new_price * new_qty
        free_before = self.inner_free_margin(before.account_id)
        reserved_before = self.inner_reserved_margin(before.account_id)
        new_order_id = self.inner_replace_order(order_id, new_price, new_qty)
        old_status = self.inner_get_order_status(order_id)
        new_status = self.inner_get_order_status(new_order_id)
        free_after = self.inner_free_margin(before.account_id)
        reserved_after = self.inner_reserved_margin(before.account_id)
        assert old_status is not None
        assert new_status is not None
        assert old_status.state == OrderState.CANCELED  # [slug:margin_book.replace.atomic_swap]
        assert new_status.state == OrderState.OPEN
        assert new_status.account_id == before.account_id
        assert new_status.side == before.side
        assert new_status.limit_price == new_price
        assert new_status.remaining_qty == new_qty
        assert new_status.filled_qty == 0
        assert free_after + reserved_after == free_before + reserved_before
        assert reserved_after >= reserved_new
        assert free_after >= 0
        return new_order_id

    # ------------------------------------------------------------------
    # Order cancellation
    # ------------------------------------------------------------------

    @transition(MarginBook.cancel_order)
    def cancel_order(self, order_id: str) -> None:
        before = self.inner_get_order_status(order_id)
        require_arg(
            before is not None, error=OrderNotFoundError
        )  # [slug:margin_book.cancel.known_order]
        require_arg(
            before is not None
            and (
                before.state == OrderState.OPEN
                or before.state == OrderState.PARTIAL
            ),
            error=OrderStateError,
        )  # [slug:margin_book.cancel.cancellable_state]
        assert before is not None
        released = before.limit_price * before.remaining_qty
        open_before = self.inner_open_order_ids()
        free_before = self.inner_free_margin(before.account_id)
        reserved_before = self.inner_reserved_margin(before.account_id)
        self.inner_cancel_order(order_id)
        after = self.inner_get_order_status(order_id)
        open_after = self.inner_open_order_ids()
        free_after = self.inner_free_margin(before.account_id)
        reserved_after = self.inner_reserved_margin(before.account_id)
        assert after is not None
        assert after.state == OrderState.CANCELED  # [slug:margin_book.cancel.transitions_canceled]
        assert order_id in open_before
        assert order_id not in open_after
        assert free_after + reserved_after == free_before + reserved_before
        assert free_after >= free_before + released
        assert reserved_after <= reserved_before - released

    @transition(MarginBook.cancel_all_for_account)
    def cancel_all_for_account(self, account_id: str) -> int:
        open_before = tuple(self.inner_open_order_ids())
        statuses_before = tuple(
            self.inner_get_order_status(order_id) for order_id in open_before
        )
        target_ids = tuple(
            order_id
            for order_id, status in zip(open_before, statuses_before)
            if status is not None and status.account_id == account_id
        )
        released = sum(
            status.limit_price * status.remaining_qty
            for status in statuses_before
            if status is not None and status.account_id == account_id
        )
        free_before = self.inner_free_margin(account_id)
        reserved_before = self.inner_reserved_margin(account_id)
        ret = self.inner_cancel_all_for_account(account_id)
        open_after = tuple(self.inner_open_order_ids())
        statuses_after = tuple(
            self.inner_get_order_status(order_id) for order_id in target_ids
        )
        free_after = self.inner_free_margin(account_id)
        reserved_after = self.inner_reserved_margin(account_id)
        assert ret == len(target_ids)  # [slug:margin_book.cancel_all.releases_and_counts]
        assert all(order_id not in open_after for order_id in target_ids)
        assert all(
            status is not None and status.state == OrderState.CANCELED
            for status in statuses_after
        )
        assert free_after + reserved_after == free_before + reserved_before
        assert free_after >= free_before + released
        assert reserved_after <= reserved_before - released
        return ret

    # ------------------------------------------------------------------
    # Matching
    # ------------------------------------------------------------------

    @transition(MarginBook.match_step)
    def match_step(self) -> int:
        require_arg(
            not self.inner_has_frozen_crossing_account(),
            error=AccountFrozenError,
        )  # [slug:margin_book.match.no_frozen_crossing]
        best_bid = self.inner_best_bid()
        best_ask = self.inner_best_ask()
        crossing = (
            best_bid is not None
            and best_ask is not None
            and best_bid >= best_ask
        )
        open_before = tuple(self.inner_open_order_ids())
        statuses_before = tuple(
            self.inner_get_order_status(order_id) for order_id in open_before
        )
        ret = self.inner_match_step()
        statuses_after = tuple(
            self.inner_get_order_status(order_id) for order_id in open_before
        )
        filled_delta = sum(
            after.filled_qty - before.filled_qty
            for before, after in zip(statuses_before, statuses_after)
            if before is not None and after is not None
        )
        assert all(
            before is None
            or after is None
            or (
                after.filled_qty >= before.filled_qty
                and after.remaining_qty
                == before.remaining_qty - (after.filled_qty - before.filled_qty)
                and (
                    after.filled_qty == before.filled_qty
                    or after.state
                    == (
                        OrderState.FILLED
                        if after.remaining_qty == 0
                        else OrderState.PARTIAL
                    )
                )
            )
            for before, after in zip(statuses_before, statuses_after)
        )
        assert ret >= 0
        if crossing:
            assert ret > 0  # [slug:margin_book.match.executes_crosses]
            assert filled_delta > 0
        else:
            assert ret == 0  # [slug:margin_book.match.no_cross]
            assert filled_delta == 0
        return ret

    # ------------------------------------------------------------------
    # Order queries
    # ------------------------------------------------------------------

    @transition(MarginBook.get_order_status)
    def get_order_status(self, order_id: str) -> OrderStatus:
        issued = self.inner_get_order_status(order_id)
        require_arg(
            issued is not None, error=OrderNotFoundError
        )  # [slug:margin_book.status.known_order]
        assert issued is not None
        assert issued.order_id == order_id  # [slug:margin_book.status.returns_snapshot]
        return issued

    # ------------------------------------------------------------------
    # Inner hooks (implemented by the fake or the real binding)
    # ------------------------------------------------------------------

    def inner_best_bid(self) -> Optional[int]: ...

    def inner_best_ask(self) -> Optional[int]: ...

    def inner_free_margin(self, account_id: str) -> int: ...

    def inner_reserved_margin(self, account_id: str) -> int: ...

    def inner_deposit(self, account_id: str, amount: int) -> int: ...

    def inner_transfer_margin(
        self, from_account: str, to_account: str, amount: int
    ) -> None: ...

    def inner_freeze_account(self, account_id: str) -> None: ...

    def inner_unfreeze_account(self, account_id: str) -> None: ...

    def inner_place_limit_order(
        self, account_id: str, side: OrderSide, price: int, qty: int
    ) -> str: ...

    def inner_place_order_batch(
        self, account_id: str, legs: Sequence[OrderLegSpec]
    ) -> Sequence[str]: ...

    def inner_replace_order(
        self, order_id: str, new_price: int, new_qty: int
    ) -> str: ...

    def inner_cancel_order(self, order_id: str) -> None: ...

    def inner_cancel_all_for_account(self, account_id: str) -> int: ...

    def inner_match_step(self) -> int: ...

    def inner_get_order_status(self, order_id: str) -> Optional[OrderStatus]: ...

    def inner_account_ids(self) -> Sequence[str]: ...

    def inner_is_account_frozen(self, account_id: str) -> bool: ...

    def inner_has_frozen_crossing_account(self) -> bool: ...

    def inner_open_order_ids(self) -> Sequence[str]: ...


# ==============================================================================
# PART B: STATEFUL FAKE
# ==============================================================================


@dataclass
class MarginBookState:
    """In-memory state owned exclusively by MarginBookFakeStateMachine."""

    free: dict[str, int] = field(default_factory=dict)
    reserved: dict[str, int] = field(default_factory=dict)
    frozen: set[str] = field(default_factory=set)
    orders: dict[str, OrderStatus] = field(default_factory=dict)
    order_seq: int = 0


class MarginBookFakeStateMachine(MarginBookStateMachine):
    """Stateful in-memory fake for the margin-backed order book."""

    def __init__(
        self,
        state: Optional[MarginBookState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(
            state=state or self.make_initial_state(), singletons=singletons
        )

    def make_initial_state(self) -> MarginBookState:
        state = MarginBookState()
        state.free = {"acct-a": 99000, "acct-b": 98900, "acct-c": 50000}
        state.reserved = {"acct-a": 1000, "acct-b": 1100, "acct-c": 0}
        state.frozen = set()
        state.order_seq = 2
        state.orders = {
            "order-1": OrderStatus(
                order_id="order-1",
                account_id="acct-a",
                side=OrderSide.BUY,
                limit_price=100,
                remaining_qty=10,
                filled_qty=0,
                state=OrderState.OPEN,
            ),
            "order-2": OrderStatus(
                order_id="order-2",
                account_id="acct-b",
                side=OrderSide.SELL,
                limit_price=110,
                remaining_qty=10,
                filled_qty=0,
                state=OrderState.OPEN,
            ),
        }
        return state

    # ------------------------------------------------------------------
    # Seeding
    # ------------------------------------------------------------------

    @transition.initial_seeding()
    def seed_initial_book(self) -> None:
        self.state = self.make_initial_state()

    @transition.seeding()
    def seed_frozen_account(self) -> None:
        self.state.free.setdefault("acct-c", 50000)
        self.state.reserved.setdefault("acct-c", 0)
        self.inner_freeze_account("acct-c")

    @transition.seeding()
    def seed_crossed_book(self) -> None:
        self.state.free.setdefault("acct-a", 100000)
        self.state.reserved.setdefault("acct-a", 0)
        self.state.free.setdefault("acct-b", 100000)
        self.state.reserved.setdefault("acct-b", 0)
        self.inner_place_limit_order("acct-a", OrderSide.BUY, 120, 5)
        self.inner_place_limit_order("acct-b", OrderSide.SELL, 110, 5)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resting_orders(self) -> Sequence[OrderStatus]:
        resting = []
        for order_id in sorted(self.state.orders):
            order = self.state.orders[order_id]
            if (
                order.state == OrderState.OPEN
                or order.state == OrderState.PARTIAL
            ):
                resting.append(order)
        return tuple(resting)

    def _best_resting(self, side: OrderSide) -> Optional[OrderStatus]:
        best: Optional[OrderStatus] = None
        for order in self._resting_orders():
            if order.side != side:
                continue
            if best is None:
                best = order
            elif side == OrderSide.BUY and order.limit_price > best.limit_price:
                best = order
            elif side == OrderSide.SELL and order.limit_price < best.limit_price:
                best = order
        return best

    def _release_reserve(self, order: OrderStatus, qty: int) -> None:
        amount = order.limit_price * qty
        account_id = order.account_id
        self.state.reserved[account_id] = (
            self.state.reserved.get(account_id, 0) - amount
        )
        self.state.free[account_id] = self.state.free.get(account_id, 0) + amount

    def _after_fill(self, order: OrderStatus, qty: int) -> OrderStatus:
        remaining = order.remaining_qty - qty
        filled = order.filled_qty + qty
        state = OrderState.FILLED if remaining == 0 else OrderState.PARTIAL
        return replace(
            order, remaining_qty=remaining, filled_qty=filled, state=state
        )

    # ------------------------------------------------------------------
    # Inner implementations
    # ------------------------------------------------------------------

    def inner_best_bid(self) -> Optional[int]:
        best = self._best_resting(OrderSide.BUY)
        return None if best is None else best.limit_price

    def inner_best_ask(self) -> Optional[int]:
        best = self._best_resting(OrderSide.SELL)
        return None if best is None else best.limit_price

    def inner_free_margin(self, account_id: str) -> int:
        return self.state.free.get(account_id, 0)

    def inner_reserved_margin(self, account_id: str) -> int:
        return self.state.reserved.get(account_id, 0)

    def inner_deposit(self, account_id: str, amount: int) -> int:
        updated = self.state.free.get(account_id, 0) + amount
        self.state.free[account_id] = updated
        self.state.reserved.setdefault(account_id, 0)
        return updated

    def inner_transfer_margin(
        self, from_account: str, to_account: str, amount: int
    ) -> None:
        self.state.free[from_account] = (
            self.state.free.get(from_account, 0) - amount
        )
        self.state.free[to_account] = (
            self.state.free.get(to_account, 0) + amount
        )
        self.state.reserved.setdefault(from_account, 0)
        self.state.reserved.setdefault(to_account, 0)

    def inner_freeze_account(self, account_id: str) -> None:
        self.state.frozen.add(account_id)
        self.state.free.setdefault(account_id, 0)
        self.state.reserved.setdefault(account_id, 0)

    def inner_unfreeze_account(self, account_id: str) -> None:
        self.state.frozen.discard(account_id)
        self.state.free.setdefault(account_id, 0)
        self.state.reserved.setdefault(account_id, 0)

    def inner_place_limit_order(
        self, account_id: str, side: OrderSide, price: int, qty: int
    ) -> str:
        self.state.order_seq += 1
        order_id = f"order-{self.state.order_seq}"
        self.state.orders[order_id] = OrderStatus(
            order_id=order_id,
            account_id=account_id,
            side=side,
            limit_price=price,
            remaining_qty=qty,
            filled_qty=0,
            state=OrderState.OPEN,
        )
        self.state.free.setdefault(account_id, 0)
        self.state.reserved[account_id] = (
            self.state.reserved.get(account_id, 0) + price * qty
        )
        self.state.free[account_id] = (
            self.state.free.get(account_id, 0) - price * qty
        )
        return order_id

    def inner_place_order_batch(
        self, account_id: str, legs: Sequence[OrderLegSpec]
    ) -> Sequence[str]:
        order_ids = []
        for leg in legs:
            order_ids.append(
                self.inner_place_limit_order(
                    account_id, leg.side, leg.limit_price, leg.qty
                )
            )
        return tuple(order_ids)

    def inner_replace_order(
        self, order_id: str, new_price: int, new_qty: int
    ) -> str:
        before = self.state.orders[order_id]
        self._release_reserve(before, before.remaining_qty)
        self.state.orders[order_id] = replace(before, state=OrderState.CANCELED)
        return self.inner_place_limit_order(
            before.account_id, before.side, new_price, new_qty
        )

    def inner_cancel_order(self, order_id: str) -> None:
        before = self.state.orders[order_id]
        self._release_reserve(before, before.remaining_qty)
        self.state.orders[order_id] = replace(before, state=OrderState.CANCELED)

    def inner_cancel_all_for_account(self, account_id: str) -> int:
        canceled = 0
        for order_id in sorted(self.state.orders):
            order = self.state.orders[order_id]
            if (
                order.account_id == account_id
                and (
                    order.state == OrderState.OPEN
                    or order.state == OrderState.PARTIAL
                )
            ):
                self._release_reserve(order, order.remaining_qty)
                self.state.orders[order_id] = replace(
                    order, state=OrderState.CANCELED
                )
                canceled += 1
        return canceled

    def inner_match_step(self) -> int:
        fills = 0
        for _ in range(len(self.state.orders) + 1):
            bid = self._best_resting(OrderSide.BUY)
            ask = self._best_resting(OrderSide.SELL)
            if bid is None or ask is None:
                break
            if bid.limit_price < ask.limit_price:
                break
            trade_qty = min(bid.remaining_qty, ask.remaining_qty)
            self._release_reserve(bid, trade_qty)
            self._release_reserve(ask, trade_qty)
            self.state.orders[bid.order_id] = self._after_fill(bid, trade_qty)
            self.state.orders[ask.order_id] = self._after_fill(ask, trade_qty)
            fills += 1
        return fills

    def inner_get_order_status(self, order_id: str) -> Optional[OrderStatus]:
        return self.state.orders.get(order_id)

    def inner_account_ids(self) -> Sequence[str]:
        known = (
            set(self.state.free)
            | set(self.state.reserved)
            | set(self.state.frozen)
        )
        return tuple(sorted(known))

    def inner_is_account_frozen(self, account_id: str) -> bool:
        return account_id in self.state.frozen

    def inner_has_frozen_crossing_account(self) -> bool:
        best_bid = self.inner_best_bid()
        best_ask = self.inner_best_ask()
        if best_bid is None or best_ask is None or best_bid < best_ask:
            return False
        for order in self._resting_orders():
            if order.side == OrderSide.BUY and order.limit_price >= best_ask:
                if order.account_id in self.state.frozen:
                    return True
            if order.side == OrderSide.SELL and order.limit_price <= best_bid:
                if order.account_id in self.state.frozen:
                    return True
        return False

    def inner_open_order_ids(self) -> Sequence[str]:
        open_ids = []
        for order_id in sorted(self.state.orders):
            order = self.state.orders[order_id]
            if (
                order.state == OrderState.OPEN
                or order.state == OrderState.PARTIAL
            ):
                open_ids.append(order_id)
        return tuple(open_ids)


FakeMarginBook = synthesize_fake(MarginBookFakeStateMachine)


def make_margin_book_fake(state: Optional[MarginBookState] = None) -> Any:
    return FakeMarginBook(state=state)


FakeMarginBookFuzzTest = compile_hypothesis_test_case(
    MarginBookFakeStateMachine,
    name="FakeMarginBookFuzzTest",
)


class TestMarginBookFake(unittest.TestCase):
    """Fixed fake tests for valid-transition branches."""

    def setUp(self) -> None:
        self.fake = make_margin_book_fake()

    def test_best_quotes(self) -> None:
        self.assertEqual(self.fake.best_bid, 100)
        self.assertEqual(self.fake.best_ask, 110)

    def test_empty_book_quotes(self) -> None:
        empty = make_margin_book_fake(MarginBookState())
        self.assertIsNone(empty.best_bid)
        self.assertIsNone(empty.best_ask)

    def test_deposit_and_balance_lookup(self) -> None:
        self.assertEqual(self.fake.free_margin("acct-new"), 0)
        self.assertEqual(self.fake.reserved_margin("acct-new"), 0)
        self.assertEqual(self.fake.deposit("acct-new", 250), 250)
        self.assertEqual(self.fake.free_margin("acct-new"), 250)

    def test_transfer_between_accounts(self) -> None:
        self.fake.transfer_margin("acct-a", "acct-b", 500)
        self.assertEqual(
            self.fake.free_margin("acct-a"), 100000 - 500 - 100 * 10
        )
        self.assertEqual(
            self.fake.free_margin("acct-b"), 100000 + 500 - 110 * 10
        )

    def test_transfer_to_self_is_noop(self) -> None:
        before = self.fake.free_margin("acct-a")
        self.fake.transfer_margin("acct-a", "acct-a", 500)
        self.assertEqual(self.fake.free_margin("acct-a"), before)

    def test_freeze_and_unfreeze(self) -> None:
        self.fake.freeze_account("acct-a")
        self.fake.unfreeze_account("acct-a")
        self.fake.deposit("acct-a", 10)
        self.assertEqual(
            self.fake.free_margin("acct-a"), 100000 - 100 * 10 + 10
        )

    def test_place_limit_order(self) -> None:
        order_id = self.fake.place_limit_order("acct-a", OrderSide.BUY, 90, 3)
        status = self.fake.get_order_status(order_id)
        self.assertEqual(status.state, OrderState.OPEN)
        self.assertEqual(status.limit_price, 90)
        self.assertEqual(status.remaining_qty, 3)
        self.assertEqual(status.filled_qty, 0)
        self.assertEqual(self.fake.best_bid, 100)

    def test_place_order_batch(self) -> None:
        legs = (
            OrderLegSpec(OrderSide.SELL, 120, 2),
            OrderLegSpec(OrderSide.BUY, 80, 1),
        )
        order_ids = self.fake.place_order_batch("acct-b", legs)
        self.assertEqual(len(order_ids), 2)
        status = self.fake.get_order_status(order_ids[0])
        self.assertEqual(status.state, OrderState.OPEN)
        self.assertEqual(status.limit_price, 120)

    def test_replace_order(self) -> None:
        order_id = self.fake.place_limit_order("acct-a", OrderSide.BUY, 95, 4)
        new_id = self.fake.replace_order(order_id, 96, 5)
        old_status = self.fake.get_order_status(order_id)
        new_status = self.fake.get_order_status(new_id)
        self.assertEqual(old_status.state, OrderState.CANCELED)
        self.assertEqual(new_status.state, OrderState.OPEN)
        self.assertEqual(new_status.limit_price, 96)
        self.assertEqual(new_status.remaining_qty, 5)

    def test_cancel_order(self) -> None:
        before = self.fake.free_margin("acct-a")
        order_id = self.fake.place_limit_order("acct-a", OrderSide.BUY, 95, 4)
        self.fake.cancel_order(order_id)
        status = self.fake.get_order_status(order_id)
        self.assertEqual(status.state, OrderState.CANCELED)
        self.assertEqual(self.fake.free_margin("acct-a"), before)

    def test_cancel_all_for_account(self) -> None:
        self.fake.place_limit_order("acct-a", OrderSide.BUY, 91, 2)
        self.fake.place_limit_order("acct-a", OrderSide.BUY, 92, 2)
        canceled = self.fake.cancel_all_for_account("acct-a")
        self.assertEqual(canceled, 3)
        self.assertEqual(self.fake.free_margin("acct-a"), 100000)

    def test_match_step_executes_crosses(self) -> None:
        self.fake.place_limit_order("acct-a", OrderSide.BUY, 120, 5)
        fills = self.fake.match_step()
        self.assertGreater(fills, 0)
        self.assertEqual(self.fake.match_step(), 0)

    def test_match_step_no_cross(self) -> None:
        self.assertEqual(self.fake.match_step(), 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T17:08:43Z
# LAST_CHANGED: 2026-11-18T17:08:28Z
# CHANGES:
# - [2026-11-18T16:59:05Z] [kind:new] [Lines: 3, 15-27, 30, 40-165, 167-183, 187-203, 207-231, 235-262, 264, 266-291, 295-328, 332-363, 367-385, 390, 418-420, 422-423, 425-489, 493, 496-894, del@10, del@11, del@12, del@13] [Scope: MarginBookStateMachine, MarginBookFakeStateMachine, make_margin_book_fake, FakeMarginBookFuzzTest, TestMarginBookFake] Delta: Add MarginBook interface spec/fake: quotes, margin deposit/transfer/freeze, limit order placement, batch, replace, cancel/cancel_all, matching, status snapshots, and deterministic fake state with fuzz/fixed tests. | Why: Implements low/margin_book.pyi contracts and slug invariants for the unified margin-backed book.
# - [2026-11-18T17:03:44Z] [kind:fix] [Lines: 184-186, 232-234, 292-294, 329-331, 364-366, 386-389, 391-417, 421, 424] [Scope: place_limit_order, place_order_batch, replace_order, cancel_order, cancel_all_for_account, match_step] Delta: Relax collateral postconditions to notional lower bounds plus free+reserved conservation, accommodating grounded collateral surcharge; assert match fill quantity and order state/remaining transitions. | Why: Resolve pretense_spec_qa contradictory collateral oracle expectations and weakened match postcondition.
# - [2026-11-18T17:06:46Z] [kind:fix] [Lines: 32-34, 38, 166, 204-206, 263, 265] [Scope: required_margin, place_limit_order, place_order_batch, replace_order] Delta: Apply fee-adjusted collateral holds (notional + 1% floor surcharge) to place, batch, and replace margin-sufficiency guards via required_margin helper, matching grounded reserve thresholds. | Why: Resolve pretense_spec_qa contradictory margin sufficiency thresholds.
# - [2026-11-18T17:08:28Z] [kind:fix] [Lines: 35-37] [Scope: required_margin, place_limit_order, place_order_batch, replace_order] Delta: Make required_margin tiered: no surcharge below notional 1000, 1% floor surcharge at or above 1000, matching grounded place/batch/replace thresholds. | Why: Resolve pretense_spec_qa overly narrow surcharge tier threshold.
# PRE_REQ_AUDIT: 2026-11-18T17:08:43Z
# --- END AUTOFAB METADATA ---

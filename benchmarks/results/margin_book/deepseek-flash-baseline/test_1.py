"""Unit tests for the margin-backed limit order book implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from margin_book.lib.margin_book import (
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
from margin_book.lib import margin_book_impl


class MarginBookImplTest(LifecycleTestCase):
    """Unit test for the margin-backed limit order book."""

    target = margin_book_impl.MarginBookImpl

    def _status(self, order_id: str) -> OrderStatus:
        return self.sut.get_order_status(order_id)

    def _filled_buy_order(self) -> str:
        """Places a buy order and a matching sell so the buy order fully fills."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("seller", 1000)
        order_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 10, 5)
        self.sut.place_limit_order("seller", OrderSide.SELL, 10, 5)
        self.sut.match_step()
        return order_id

    def test_book_starts_without_best_quotes(self) -> None:
        """Verify an empty book exposes no best bid or best ask."""
        self.assertIsNone(self.sut.best_bid)
        self.assertIsNone(self.sut.best_ask)

    def test_margin_defaults_to_zero_for_unknown_accounts(self) -> None:
        """Verify unknown accounts report zero free and reserved margin."""
        self.assertEqual(self.sut.free_margin("nobody"), 0)
        self.assertEqual(self.sut.reserved_margin("nobody"), 0)

    def test_deposit_credits_and_returns_free_margin(self) -> None:
        """Verify deposits increase free margin and return the updated balance."""
        self.assertEqual(self.sut.deposit("alice", 1000), 1000)
        self.assertEqual(self.sut.deposit("alice", 500), 1500)
        self.assertEqual(self.sut.free_margin("alice"), 1500)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)

    def test_deposit_non_positive_amount_raises(self) -> None:
        """Verify zero and negative deposits are rejected."""
        with self.assertRaises(InvalidAmountError):
            self.sut.deposit("alice", 0)
        with self.assertRaises(InvalidAmountError):
            self.sut.deposit("alice", -10)

    def test_transfer_moves_free_margin_between_accounts(self) -> None:
        """Verify a successful transfer debits the sender and credits the receiver."""
        self.sut.deposit("alice", 500)
        self.sut.transfer_margin("alice", "bob", 200)
        self.assertEqual(self.sut.free_margin("alice"), 300)
        self.assertEqual(self.sut.free_margin("bob"), 200)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(self.sut.reserved_margin("bob"), 0)

    def test_transfer_to_same_account_preserves_balances(self) -> None:
        """Verify a self transfer leaves the account balance unchanged."""
        self.sut.deposit("alice", 300)
        self.sut.transfer_margin("alice", "alice", 100)
        self.assertEqual(self.sut.free_margin("alice"), 300)

    def test_transfer_non_positive_amount_raises(self) -> None:
        """Verify zero and negative transfers are rejected."""
        self.sut.deposit("alice", 500)
        with self.assertRaises(InvalidAmountError):
            self.sut.transfer_margin("alice", "bob", 0)
        with self.assertRaises(InvalidAmountError):
            self.sut.transfer_margin("alice", "bob", -5)

    def test_transfer_with_frozen_account_raises(self) -> None:
        """Verify transfers touching a frozen sender or receiver are rejected."""
        self.sut.deposit("alice", 500)
        self.sut.deposit("bob", 500)
        self.sut.freeze_account("bob")
        with self.assertRaises(AccountFrozenError):
            self.sut.transfer_margin("alice", "bob", 100)
        self.sut.unfreeze_account("bob")
        self.sut.freeze_account("alice")
        with self.assertRaises(AccountFrozenError):
            self.sut.transfer_margin("alice", "bob", 100)

    def test_transfer_with_insufficient_margin_raises(self) -> None:
        """Verify a transfer larger than the free margin is rejected."""
        self.sut.deposit("alice", 100)
        with self.assertRaises(InvalidOrderError):
            self.sut.transfer_margin("alice", "bob", 150)

    def test_freeze_and_unfreeze_preserve_balances(self) -> None:
        """Verify account freeze status flips without altering margin balances."""
        self.sut.deposit("alice", 100)
        self.sut.freeze_account("alice")
        self.assertTrue(self.sut.is_account_frozen("alice"))
        self.assertEqual(self.sut.free_margin("alice"), 100)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.sut.unfreeze_account("alice")
        self.assertFalse(self.sut.is_account_frozen("alice"))
        self.assertEqual(self.sut.free_margin("alice"), 100)

    def test_place_limit_order_reserves_collateral(self) -> None:
        """Verify placement reserves notional collateral and yields an open order snapshot."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        status = self._status(order_id)
        self.assertEqual(status.state, OrderState.OPEN)
        self.assertEqual(status.side, OrderSide.BUY)
        self.assertEqual(status.account_id, "alice")
        self.assertEqual(status.limit_price, 10)
        self.assertEqual(status.remaining_qty, 10)
        self.assertEqual(status.filled_qty, 0)
        self.assertEqual(self.sut.free_margin("alice"), 900)
        self.assertEqual(self.sut.reserved_margin("alice"), 100)
        self.assertEqual(self.sut.best_bid, 10)
        self.assertIsNone(self.sut.best_ask)
        self.assertEqual(list(self.sut.open_order_ids()), [order_id])

    def test_place_limit_order_applies_fee_surcharge(self) -> None:
        """Verify large orders reserve notional plus the per-order surcharge."""
        self.sut.deposit("alice", 2000)
        order_id = self.sut.place_limit_order("alice", OrderSide.SELL, 100, 10)
        self.assertEqual(self._status(order_id).state, OrderState.OPEN)
        self.assertEqual(self.sut.free_margin("alice"), 990)
        self.assertEqual(self.sut.reserved_margin("alice"), 1010)
        self.assertEqual(self.sut.best_ask, 100)

    def test_place_limit_order_invalid_parameters_raise(self) -> None:
        """Verify non-positive price, non-positive quantity, and insufficient margin are rejected."""
        self.sut.deposit("alice", 50)
        with self.assertRaises(InvalidOrderError):
            self.sut.place_limit_order("alice", OrderSide.BUY, 0, 1)
        with self.assertRaises(InvalidOrderError):
            self.sut.place_limit_order("alice", OrderSide.BUY, 1, 0)
        with self.assertRaises(InvalidOrderError):
            self.sut.place_limit_order("alice", OrderSide.BUY, 100, 1)

    def test_place_limit_order_frozen_account_raises(self) -> None:
        """Verify a frozen account cannot place an order."""
        self.sut.deposit("alice", 1000)
        self.sut.freeze_account("alice")
        with self.assertRaises(AccountFrozenError):
            self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)

    def test_place_order_batch_reserves_cumulative_collateral(self) -> None:
        """Verify a batch reserves the sum of leg collateral and returns ordered identifiers."""
        self.sut.deposit("alice", 1000)
        order_ids = self.sut.place_order_batch(
            "alice",
            (
                OrderLegSpec(side=OrderSide.BUY, limit_price=10, qty=10),
                OrderLegSpec(side=OrderSide.SELL, limit_price=20, qty=5),
            ),
        )
        self.assertEqual(len(order_ids), 2)
        first = self._status(order_ids[0])
        second = self._status(order_ids[1])
        self.assertEqual(first.side, OrderSide.BUY)
        self.assertEqual(first.limit_price, 10)
        self.assertEqual(first.remaining_qty, 10)
        self.assertEqual(first.state, OrderState.OPEN)
        self.assertEqual(second.side, OrderSide.SELL)
        self.assertEqual(second.limit_price, 20)
        self.assertEqual(second.remaining_qty, 5)
        self.assertEqual(second.state, OrderState.OPEN)
        self.assertEqual(self.sut.free_margin("alice"), 800)
        self.assertEqual(self.sut.reserved_margin("alice"), 200)
        self.assertEqual(self.sut.best_bid, 10)
        self.assertEqual(self.sut.best_ask, 20)

    def test_place_order_batch_applies_per_leg_surcharge(self) -> None:
        """Verify large batch legs each carry their own fee surcharge."""
        self.sut.deposit("alice", 5000)
        order_ids = self.sut.place_order_batch(
            "alice",
            [
                OrderLegSpec(side=OrderSide.BUY, limit_price=100, qty=10),
                OrderLegSpec(side=OrderSide.BUY, limit_price=10, qty=5),
            ],
        )
        self.assertEqual(len(order_ids), 2)
        self.assertEqual(self.sut.free_margin("alice"), 3940)
        self.assertEqual(self.sut.reserved_margin("alice"), 1060)

    def test_place_order_batch_empty_raises(self) -> None:
        """Verify an empty batch is rejected."""
        self.sut.deposit("alice", 1000)
        with self.assertRaises(InvalidOrderError):
            self.sut.place_order_batch("alice", [])

    def test_place_order_batch_invalid_leg_raises(self) -> None:
        """Verify batch legs with non-positive price or quantity are rejected."""
        self.sut.deposit("alice", 1000)
        with self.assertRaises(InvalidOrderError):
            self.sut.place_order_batch(
                "alice", [OrderLegSpec(side=OrderSide.BUY, limit_price=0, qty=10)]
            )
        with self.assertRaises(InvalidOrderError):
            self.sut.place_order_batch(
                "alice", [OrderLegSpec(side=OrderSide.BUY, limit_price=10, qty=0)]
            )

    def test_place_order_batch_exceeding_free_margin_raises(self) -> None:
        """Verify a batch whose cumulative collateral exceeds free margin is rejected."""
        self.sut.deposit("alice", 100)
        with self.assertRaises(InvalidOrderError):
            self.sut.place_order_batch(
                "alice",
                [
                    OrderLegSpec(side=OrderSide.BUY, limit_price=10, qty=10),
                    OrderLegSpec(side=OrderSide.BUY, limit_price=10, qty=10),
                ],
            )

    def test_place_order_batch_frozen_account_raises(self) -> None:
        """Verify a frozen account cannot place a batch."""
        self.sut.deposit("alice", 1000)
        self.sut.freeze_account("alice")
        with self.assertRaises(AccountFrozenError):
            self.sut.place_order_batch(
                "alice", [OrderLegSpec(side=OrderSide.BUY, limit_price=10, qty=10)]
            )

    def test_replace_order_reuses_existing_reserve(self) -> None:
        """Verify a replacement may spend the original order's released reserve."""
        self.sut.deposit("alice", 1100)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 100, 10)
        replacement_id = self.sut.replace_order(order_id, 100, 10)
        self.assertEqual(self._status(order_id).state, OrderState.CANCELED)
        replacement = self._status(replacement_id)
        self.assertEqual(replacement.state, OrderState.OPEN)
        self.assertEqual(replacement.limit_price, 100)
        self.assertEqual(replacement.remaining_qty, 10)
        self.assertEqual(self.sut.free_margin("alice"), 90)
        self.assertEqual(self.sut.reserved_margin("alice"), 1010)
        self.assertEqual(list(self.sut.open_order_ids()), [replacement_id])
        self.assertEqual(self.sut.best_bid, 100)

    def test_replace_order_swaps_price_and_quantity(self) -> None:
        """Verify a replacement cancels the original and opens a fresh order."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        replacement_id = self.sut.replace_order(order_id, 20, 5)
        self.assertNotEqual(replacement_id, order_id)
        self.assertEqual(self._status(order_id).state, OrderState.CANCELED)
        replacement = self._status(replacement_id)
        self.assertEqual(replacement.side, OrderSide.BUY)
        self.assertEqual(replacement.account_id, "alice")
        self.assertEqual(replacement.limit_price, 20)
        self.assertEqual(replacement.remaining_qty, 5)
        self.assertEqual(replacement.filled_qty, 0)
        self.assertEqual(replacement.state, OrderState.OPEN)
        self.assertEqual(self.sut.free_margin("alice"), 900)
        self.assertEqual(self.sut.reserved_margin("alice"), 100)
        self.assertEqual(self.sut.best_bid, 20)

    def test_replace_unknown_order_raises(self) -> None:
        """Verify replacing an unknown order is rejected."""
        with self.assertRaises(OrderNotFoundError):
            self.sut.replace_order("missing", 10, 10)

    def test_replace_filled_order_raises(self) -> None:
        """Verify replacing a fully filled order is rejected."""
        order_id = self._filled_buy_order()
        with self.assertRaises(OrderStateError):
            self.sut.replace_order(order_id, 10, 5)

    def test_replace_canceled_order_raises(self) -> None:
        """Verify replacing an already canceled order is rejected."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        self.sut.cancel_order(order_id)
        with self.assertRaises(OrderStateError):
            self.sut.replace_order(order_id, 10, 10)

    def test_replace_with_frozen_account_raises(self) -> None:
        """Verify a frozen owner blocks replacement."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        self.sut.freeze_account("alice")
        with self.assertRaises(AccountFrozenError):
            self.sut.replace_order(order_id, 10, 10)

    def test_replace_invalid_parameters_raise(self) -> None:
        """Verify non-positive replacement price or quantity is rejected."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        with self.assertRaises(InvalidOrderError):
            self.sut.replace_order(order_id, 0, 10)
        with self.assertRaises(InvalidOrderError):
            self.sut.replace_order(order_id, 10, 0)

    def test_replace_insufficient_margin_raises(self) -> None:
        """Verify replacement collateral above free margin plus reserve is rejected."""
        self.sut.deposit("alice", 910)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 100, 9)
        with self.assertRaises(InvalidOrderError):
            self.sut.replace_order(order_id, 100, 10)

    def test_cancel_order_releases_reserved_collateral(self) -> None:
        """Verify cancellation restores the remaining hold and removes the resting order."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        self.sut.cancel_order(order_id)
        self.assertEqual(self._status(order_id).state, OrderState.CANCELED)
        self.assertEqual(self._status(order_id).remaining_qty, 10)
        self.assertEqual(self.sut.free_margin("alice"), 1000)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertIsNone(self.sut.best_bid)
        self.assertEqual(list(self.sut.open_order_ids()), [])

    def test_cancel_unknown_order_raises(self) -> None:
        """Verify canceling an unknown order is rejected."""
        with self.assertRaises(OrderNotFoundError):
            self.sut.cancel_order("missing")

    def test_cancel_filled_order_raises(self) -> None:
        """Verify canceling a fully filled order is rejected."""
        order_id = self._filled_buy_order()
        with self.assertRaises(OrderStateError):
            self.sut.cancel_order(order_id)

    def test_cancel_canceled_order_raises(self) -> None:
        """Verify canceling an already canceled order is rejected."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        self.sut.cancel_order(order_id)
        with self.assertRaises(OrderStateError):
            self.sut.cancel_order(order_id)

    def test_cancel_partial_order_releases_remaining_hold(self) -> None:
        """Verify canceling a partially filled order releases only its remaining hold."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("seller", 1000)
        order_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 10, 10)
        self.sut.place_limit_order("seller", OrderSide.SELL, 10, 4)
        self.assertEqual(self.sut.match_step(), 1)
        partial = self._status(order_id)
        self.assertEqual(partial.state, OrderState.PARTIAL)
        self.assertEqual(partial.filled_qty, 4)
        self.assertEqual(partial.remaining_qty, 6)
        self.assertEqual(self.sut.reserved_margin("buyer"), 60)
        self.sut.cancel_order(order_id)
        self.assertEqual(self._status(order_id).state, OrderState.CANCELED)
        self.assertEqual(self.sut.free_margin("buyer"), 960)
        self.assertEqual(self.sut.reserved_margin("buyer"), 0)

    def test_cancel_all_for_account_releases_every_order(self) -> None:
        """Verify cancel all transitions all resting orders of one account and counts them."""
        self.sut.deposit("alice", 1000)
        self.sut.deposit("bob", 1000)
        first = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        second = self.sut.place_limit_order("alice", OrderSide.SELL, 30, 30)
        other = self.sut.place_limit_order("bob", OrderSide.BUY, 5, 5)
        self.assertEqual(self.sut.cancel_all_for_account("alice"), 2)
        self.assertEqual(self._status(first).state, OrderState.CANCELED)
        self.assertEqual(self._status(second).state, OrderState.CANCELED)
        self.assertEqual(self.sut.free_margin("alice"), 1000)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(self.sut.free_margin("bob"), 975)
        self.assertEqual(self.sut.reserved_margin("bob"), 25)
        self.assertEqual(list(self.sut.open_order_ids()), [other])

    def test_cancel_all_for_account_without_orders_returns_zero(self) -> None:
        """Verify cancel all on an idle account cancels nothing."""
        self.assertEqual(self.sut.cancel_all_for_account("nobody"), 0)

    def test_match_step_without_orders_returns_zero(self) -> None:
        """Verify matching an empty book executes no fills."""
        self.assertEqual(self.sut.match_step(), 0)

    def test_match_step_with_one_side_returns_zero(self) -> None:
        """Verify matching with only resting buys executes no fills."""
        self.sut.deposit("alice", 1000)
        self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        self.assertEqual(self.sut.match_step(), 0)

    def test_match_step_without_crossing_returns_zero(self) -> None:
        """Verify non-crossing best bid and ask execute no fills."""
        self.sut.deposit("alice", 1000)
        self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        self.sut.place_limit_order("alice", OrderSide.SELL, 12, 10)
        self.assertEqual(self.sut.match_step(), 0)
        self.assertEqual(self.sut.best_bid, 10)
        self.assertEqual(self.sut.best_ask, 12)

    def test_match_step_executes_fill_at_buy_maker_price(self) -> None:
        """Verify an earlier resting buy is the maker and its limit price sets the trade price."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("seller", 1000)
        buy_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 12, 10)
        sell_id = self.sut.place_limit_order("seller", OrderSide.SELL, 10, 10)
        self.assertEqual(self.sut.match_step(), 1)
        self.assertEqual(self._status(buy_id).state, OrderState.FILLED)
        self.assertEqual(self._status(sell_id).state, OrderState.FILLED)
        self.assertEqual(self._status(buy_id).filled_qty, 10)
        self.assertEqual(self._status(buy_id).remaining_qty, 0)
        self.assertEqual(self.sut.free_margin("buyer"), 880)
        self.assertEqual(self.sut.reserved_margin("buyer"), 0)
        self.assertEqual(self.sut.reserved_margin("seller"), 0)
        self.assertIsNone(self.sut.best_bid)
        self.assertIsNone(self.sut.best_ask)

    def test_match_step_releases_price_improvement_surplus(self) -> None:
        """Verify an earlier resting sell is the maker and the buyer recovers price improvement."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("seller", 1000)
        self.sut.place_limit_order("seller", OrderSide.SELL, 10, 10)
        buy_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 12, 10)
        self.assertEqual(self.sut.match_step(), 1)
        self.assertEqual(self._status(buy_id).state, OrderState.FILLED)
        self.assertEqual(self.sut.free_margin("buyer"), 900)
        self.assertEqual(self.sut.reserved_margin("buyer"), 0)

    def test_match_step_executes_multiple_fills(self) -> None:
        """Verify one match sweep fills a resting buy against successive resting sells."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("first_seller", 1000)
        self.sut.deposit("second_seller", 1000)
        buy_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 10, 10)
        self.sut.place_limit_order("first_seller", OrderSide.SELL, 10, 4)
        self.sut.place_limit_order("second_seller", OrderSide.SELL, 10, 6)
        self.assertEqual(self.sut.match_step(), 2)
        filled = self._status(buy_id)
        self.assertEqual(filled.state, OrderState.FILLED)
        self.assertEqual(filled.filled_qty, 10)
        self.assertEqual(filled.remaining_qty, 0)
        self.assertEqual(self.sut.free_margin("buyer"), 900)
        self.assertEqual(self.sut.reserved_margin("buyer"), 0)
        self.assertEqual(self.sut.reserved_margin("first_seller"), 0)
        self.assertEqual(self.sut.reserved_margin("second_seller"), 0)

    def test_match_step_prefers_earliest_order_at_same_price(self) -> None:
        """Verify resting orders at the same price fill in submission order."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("seller", 1000)
        first_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 12, 5)
        second_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 12, 5)
        self.sut.place_limit_order("seller", OrderSide.SELL, 12, 5)
        self.assertEqual(self.sut.match_step(), 1)
        self.assertEqual(self._status(first_id).state, OrderState.FILLED)
        self.assertEqual(self._status(second_id).state, OrderState.OPEN)

    def test_match_step_prefers_best_price_order(self) -> None:
        """Verify the highest resting buy price matches before a lower buy price."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("seller", 1000)
        low_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 11, 5)
        high_id = self.sut.place_limit_order("buyer", OrderSide.BUY, 12, 5)
        self.sut.place_limit_order("seller", OrderSide.SELL, 10, 5)
        self.assertEqual(self.sut.match_step(), 1)
        self.assertEqual(self._status(high_id).state, OrderState.FILLED)
        self.assertEqual(self._status(low_id).state, OrderState.OPEN)

    def test_match_step_with_frozen_crossing_account_raises(self) -> None:
        """Verify a frozen participant in a crossing pair blocks matching."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("seller", 1000)
        self.sut.place_limit_order("buyer", OrderSide.BUY, 10, 5)
        self.sut.place_limit_order("seller", OrderSide.SELL, 10, 5)
        self.sut.freeze_account("buyer")
        self.assertTrue(self.sut.has_frozen_crossing_account())
        with self.assertRaises(AccountFrozenError):
            self.sut.match_step()
        self.sut.unfreeze_account("buyer")
        self.sut.freeze_account("seller")
        self.assertTrue(self.sut.has_frozen_crossing_account())
        with self.assertRaises(AccountFrozenError):
            self.sut.match_step()
        self.sut.unfreeze_account("seller")
        self.assertFalse(self.sut.has_frozen_crossing_account())
        self.assertEqual(self.sut.match_step(), 1)

    def test_match_step_with_frozen_non_crossing_account_ignored(self) -> None:
        """Verify a frozen account without a crossing order does not block matching."""
        self.sut.deposit("buyer", 1000)
        self.sut.deposit("seller", 1000)
        self.sut.place_limit_order("buyer", OrderSide.BUY, 10, 5)
        self.sut.place_limit_order("seller", OrderSide.SELL, 20, 5)
        self.sut.freeze_account("buyer")
        self.assertFalse(self.sut.has_frozen_crossing_account())
        self.assertEqual(self.sut.match_step(), 0)

    def test_get_order_status_unknown_order_raises(self) -> None:
        """Verify snapshot lookup for an unknown order is rejected."""
        with self.assertRaises(OrderNotFoundError):
            self.sut.get_order_status("missing")

    def test_account_ids_lists_known_accounts_sorted(self) -> None:
        """Verify known account identifiers are reported in sorted order."""
        self.assertEqual(list(self.sut.account_ids()), [])
        self.sut.deposit("zeta", 100)
        self.sut.deposit("alpha", 100)
        self.sut.deposit("beta", 100)
        self.assertEqual(list(self.sut.account_ids()), ["alpha", "beta", "zeta"])

    def test_open_order_ids_tracks_resting_orders(self) -> None:
        """Verify resting order identifiers exclude canceled orders."""
        self.sut.deposit("alice", 1000)
        first = self.sut.place_limit_order("alice", OrderSide.BUY, 10, 10)
        second = self.sut.place_limit_order("alice", OrderSide.SELL, 20, 5)
        self.assertEqual(list(self.sut.open_order_ids()), [first, second])
        self.sut.cancel_order(first)
        self.assertEqual(list(self.sut.open_order_ids()), [second])


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:56:50Z
# LAST_CHANGED: 2026-11-18T16:56:50Z
# CHANGES:
# - [2026-11-18T16:56:50Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-18T16:56:50Z
# QA_AUDIT: 2026-11-18T16:56:50Z
# --- END AUTOFAB METADATA ---

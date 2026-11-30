from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from margin_book.lib import margin_book
from margin_book.lib import margin_book_impl


class MarginBookImplTest(LifecycleTestCase):
    """Unit test for the unified margin-backed limit order book."""

    target = margin_book_impl

    def test_free_and_reserved_margin_default_to_zero_for_unknown_accounts(self) -> None:
        """Verify unknown accounts report non-negative zero balances."""
        self.assertEqual(self.sut.free_margin("nobody"), 0)
        self.assertEqual(self.sut.reserved_margin("nobody"), 0)
        self.assertGreaterEqual(self.sut.free_margin("another"), 0)
        self.assertGreaterEqual(self.sut.reserved_margin("another"), 0)

    def test_deposit_credits_free_margin_and_returns_updated_balance(self) -> None:
        """Verify deposits increase free margin and return the updated balance."""
        self.assertEqual(self.sut.deposit("alice", 100), 100)
        self.assertEqual(self.sut.deposit("alice", 50), 150)
        self.assertEqual(self.sut.free_margin("alice"), 150)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)

    def test_deposit_rejects_non_positive_amount_without_crediting(self) -> None:
        """Verify zero and negative deposits raise an error and leave balances alone."""
        self.sut.deposit("alice", 100)
        with self.assertRaises(margin_book.InvalidAmountError):
            self.sut.deposit("alice", 0)
        with self.assertRaises(margin_book.InvalidAmountError):
            self.sut.deposit("alice", -25)
        self.assertEqual(self.sut.free_margin("alice"), 100)

    def test_transfer_moves_margin_between_accounts(self) -> None:
        """Verify a valid transfer debits the sender and credits the recipient."""
        self.sut.deposit("alice", 300)
        self.sut.transfer_margin("alice", "bob", 120)
        self.assertEqual(self.sut.free_margin("alice"), 180)
        self.assertEqual(self.sut.free_margin("bob"), 120)
        self.assertEqual(self.sut.reserved_margin("bob"), 0)

    def test_transfer_rejects_non_positive_amount(self) -> None:
        """Verify non-positive transfer amounts are rejected before any mutation."""
        self.sut.deposit("alice", 300)
        with self.assertRaises(margin_book.InvalidAmountError):
            self.sut.transfer_margin("alice", "bob", 0)
        with self.assertRaises(margin_book.InvalidAmountError):
            self.sut.transfer_margin("alice", "bob", -10)
        self.assertEqual(self.sut.free_margin("alice"), 300)
        self.assertEqual(self.sut.free_margin("bob"), 0)

    def test_transfer_rejects_frozen_sender_or_recipient(self) -> None:
        """Verify transfers involving a frozen account are rejected."""
        self.sut.deposit("alice", 300)
        self.sut.deposit("bob", 300)
        self.sut.freeze_account("alice")
        with self.assertRaises(margin_book.AccountFrozenError):
            self.sut.transfer_margin("alice", "bob", 50)
        self.sut.unfreeze_account("alice")
        self.sut.freeze_account("bob")
        with self.assertRaises(margin_book.AccountFrozenError):
            self.sut.transfer_margin("alice", "bob", 50)
        self.assertEqual(self.sut.free_margin("alice"), 300)
        self.assertEqual(self.sut.free_margin("bob"), 300)

    def test_transfer_rejects_insufficient_margin(self) -> None:
        """Verify transfers exceeding available free margin are rejected."""
        self.sut.deposit("alice", 100)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.transfer_margin("alice", "bob", 101)
        self.assertEqual(self.sut.free_margin("alice"), 100)
        self.assertEqual(self.sut.free_margin("bob"), 0)

    def test_transfer_to_self_preserves_balances(self) -> None:
        """Verify a self transfer leaves the account balance unchanged."""
        self.sut.deposit("alice", 250)
        self.sut.transfer_margin("alice", "alice", 100)
        self.assertEqual(self.sut.free_margin("alice"), 250)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)

    def test_freeze_and_unfreeze_preserve_balances(self) -> None:
        """Verify freeze status changes never alter free or reserved margin."""
        self.sut.deposit("alice", 400)
        self.assertFalse(self.sut.is_account_frozen("alice"))
        self.sut.freeze_account("alice")
        self.assertTrue(self.sut.is_account_frozen("alice"))
        self.assertEqual(self.sut.free_margin("alice"), 400)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.sut.unfreeze_account("alice")
        self.assertFalse(self.sut.is_account_frozen("alice"))
        self.assertEqual(self.sut.free_margin("alice"), 400)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)

    def test_place_limit_order_creates_open_order_and_reserves_collateral(self) -> None:
        """Verify placement reserves notional collateral and returns an open order."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        status = self.sut.get_order_status(order_id)
        self.assertEqual(status.order_id, order_id)
        self.assertEqual(status.account_id, "alice")
        self.assertEqual(status.side, margin_book.OrderSide.BUY)
        self.assertEqual(status.limit_price, 100)
        self.assertEqual(status.remaining_qty, 5)
        self.assertEqual(status.filled_qty, 0)
        self.assertEqual(status.state, margin_book.OrderState.OPEN)
        self.assertEqual(self.sut.free_margin("alice"), 500)
        self.assertEqual(self.sut.reserved_margin("alice"), 500)
        self.assertEqual(self.sut.best_bid, 100)

    def test_place_limit_order_applies_surcharge_at_large_notional(self) -> None:
        """Verify fee-adjusted holds include a surcharge for large notional orders."""
        self.sut.deposit("alice", 2000)
        self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 10)
        self.assertEqual(self.sut.reserved_margin("alice"), 1010)
        self.assertEqual(self.sut.free_margin("alice"), 990)
        self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 99, 10)
        self.assertEqual(self.sut.reserved_margin("alice"), 2000)
        self.assertEqual(self.sut.free_margin("alice"), 0)

    def test_place_limit_order_rejects_invalid_price_or_quantity(self) -> None:
        """Verify non-positive prices and quantities are rejected."""
        self.sut.deposit("alice", 10000)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 0, 5)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, -10, 5)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 0)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, -3)
        self.assertEqual(self.sut.free_margin("alice"), 10000)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)

    def test_place_limit_order_rejects_insufficient_margin(self) -> None:
        """Verify orders whose collateral exceeds free margin are rejected."""
        self.sut.deposit("alice", 50)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 1)
        self.assertEqual(self.sut.free_margin("alice"), 50)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(self.sut.best_bid, None)

    def test_place_limit_order_rejects_frozen_account(self) -> None:
        """Verify frozen accounts cannot place resting orders."""
        self.sut.deposit("alice", 1000)
        self.sut.freeze_account("alice")
        with self.assertRaises(margin_book.AccountFrozenError):
            self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.assertEqual(self.sut.free_margin("alice"), 1000)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)

    def test_place_order_batch_reserves_cumulative_collateral(self) -> None:
        """Verify multi-leg batches reserve the summed collateral and return open legs."""
        self.sut.deposit("alice", 1400)
        legs = [
            margin_book.OrderLegSpec(margin_book.OrderSide.BUY, 100, 5),
            margin_book.OrderLegSpec(margin_book.OrderSide.SELL, 90, 10),
        ]
        order_ids = self.sut.place_order_batch("alice", legs)
        self.assertEqual(len(order_ids), 2)
        self.assertNotEqual(order_ids[0], order_ids[1])
        self.assertEqual(self.sut.free_margin("alice"), 0)
        self.assertEqual(self.sut.reserved_margin("alice"), 1400)
        first = self.sut.get_order_status(order_ids[0])
        second = self.sut.get_order_status(order_ids[1])
        self.assertEqual(first.side, margin_book.OrderSide.BUY)
        self.assertEqual(first.limit_price, 100)
        self.assertEqual(first.remaining_qty, 5)
        self.assertEqual(first.state, margin_book.OrderState.OPEN)
        self.assertEqual(second.side, margin_book.OrderSide.SELL)
        self.assertEqual(second.limit_price, 90)
        self.assertEqual(second.remaining_qty, 10)
        self.assertEqual(second.state, margin_book.OrderState.OPEN)

    def test_place_order_batch_rejects_empty_legs(self) -> None:
        """Verify an empty leg sequence is rejected."""
        self.sut.deposit("alice", 1400)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.place_order_batch("alice", [])
        self.assertEqual(self.sut.free_margin("alice"), 1400)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(self.sut.best_bid, None)

    def test_place_order_batch_rejects_invalid_leg_without_partial_placement(self) -> None:
        """Verify an invalid leg rejects the batch and leaves no resting legs."""
        self.sut.deposit("alice", 10000)
        legs = [
            margin_book.OrderLegSpec(margin_book.OrderSide.BUY, 100, 5),
            margin_book.OrderLegSpec(margin_book.OrderSide.SELL, 0, 5),
        ]
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.place_order_batch("alice", legs)
        self.assertEqual(self.sut.free_margin("alice"), 10000)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(list(self.sut.open_order_ids()), [])
        self.assertEqual(self.sut.best_bid, None)

    def test_place_order_batch_rejects_insufficient_cumulative_margin(self) -> None:
        """Verify batches exceeding free margin leave balances and books unchanged."""
        self.sut.deposit("alice", 1000)
        legs = [
            margin_book.OrderLegSpec(margin_book.OrderSide.BUY, 100, 5),
            margin_book.OrderLegSpec(margin_book.OrderSide.SELL, 90, 10),
        ]
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.place_order_batch("alice", legs)
        self.assertEqual(self.sut.free_margin("alice"), 1000)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(list(self.sut.open_order_ids()), [])

    def test_place_order_batch_rejects_frozen_account(self) -> None:
        """Verify frozen accounts cannot place multi-leg baskets."""
        self.sut.deposit("alice", 10000)
        self.sut.freeze_account("alice")
        legs = [margin_book.OrderLegSpec(margin_book.OrderSide.BUY, 100, 5)]
        with self.assertRaises(margin_book.AccountFrozenError):
            self.sut.place_order_batch("alice", legs)
        self.assertEqual(self.sut.free_margin("alice"), 10000)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(list(self.sut.open_order_ids()), [])

    def test_replace_order_swaps_order_atomically(self) -> None:
        """Verify replacement cancels the old order and opens a fresh order."""
        self.sut.deposit("alice", 2000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        new_id = self.sut.replace_order(order_id, 120, 5)
        self.assertNotEqual(new_id, order_id)
        old_status = self.sut.get_order_status(order_id)
        self.assertEqual(old_status.state, margin_book.OrderState.CANCELED)
        new_status = self.sut.get_order_status(new_id)
        self.assertEqual(new_status.state, margin_book.OrderState.OPEN)
        self.assertEqual(new_status.account_id, "alice")
        self.assertEqual(new_status.side, margin_book.OrderSide.BUY)
        self.assertEqual(new_status.limit_price, 120)
        self.assertEqual(new_status.remaining_qty, 5)
        self.assertEqual(new_status.filled_qty, 0)
        self.assertEqual(self.sut.reserved_margin("alice"), 600)
        self.assertEqual(self.sut.free_margin("alice"), 1400)
        self.assertEqual(self.sut.best_bid, 120)

    def test_replace_order_rejects_unknown_order(self) -> None:
        """Verify replacing an unknown order raises an error."""
        self.sut.deposit("alice", 1000)
        with self.assertRaises(margin_book.OrderNotFoundError):
            self.sut.replace_order("missing-order", 100, 5)

    def test_replace_order_rejects_canceled_order(self) -> None:
        """Verify replacing a canceled order raises an error."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.cancel_order(order_id)
        with self.assertRaises(margin_book.OrderStateError):
            self.sut.replace_order(order_id, 110, 5)

    def test_replace_order_rejects_filled_order(self) -> None:
        """Verify replacing a filled order raises an error."""
        self.sut.deposit("alice", 2000)
        self.sut.deposit("bob", 2000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 100, 5)
        self.assertGreaterEqual(self.sut.match_step(), 1)
        self.assertEqual(self.sut.get_order_status(order_id).state, margin_book.OrderState.FILLED)
        with self.assertRaises(margin_book.OrderStateError):
            self.sut.replace_order(order_id, 110, 5)

    def test_replace_order_rejects_frozen_account_and_preserves_order(self) -> None:
        """Verify replacement by a frozen account is rejected and leaves the order intact."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.freeze_account("alice")
        with self.assertRaises(margin_book.AccountFrozenError):
            self.sut.replace_order(order_id, 110, 5)
        status = self.sut.get_order_status(order_id)
        self.assertEqual(status.state, margin_book.OrderState.OPEN)
        self.assertEqual(status.limit_price, 100)
        self.assertEqual(status.remaining_qty, 5)
        self.assertEqual(self.sut.reserved_margin("alice"), 500)

    def test_replace_order_rejects_invalid_parameters_and_preserves_order(self) -> None:
        """Verify invalid replacement terms are rejected and the original order survives."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.replace_order(order_id, 0, 5)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.replace_order(order_id, 100, 0)
        status = self.sut.get_order_status(order_id)
        self.assertEqual(status.state, margin_book.OrderState.OPEN)
        self.assertEqual(status.limit_price, 100)
        self.assertEqual(status.remaining_qty, 5)
        self.assertEqual(self.sut.reserved_margin("alice"), 500)

    def test_replace_order_rejects_insufficient_collateral_and_preserves_order(self) -> None:
        """Verify unaffordable replacements leave price, quantity, and reserve intact."""
        self.sut.deposit("alice", 100)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 1)
        self.assertEqual(self.sut.free_margin("alice"), 0)
        with self.assertRaises(margin_book.InvalidOrderError):
            self.sut.replace_order(order_id, 200, 1)
        status = self.sut.get_order_status(order_id)
        self.assertEqual(status.state, margin_book.OrderState.OPEN)
        self.assertEqual(status.limit_price, 100)
        self.assertEqual(status.remaining_qty, 1)
        self.assertEqual(self.sut.free_margin("alice"), 0)
        self.assertEqual(self.sut.reserved_margin("alice"), 100)
        self.assertEqual(self.sut.best_bid, 100)

    def test_cancel_order_releases_reserved_margin(self) -> None:
        """Verify cancelling an open order releases its reserve and removes the quote."""
        self.sut.deposit("alice", 1010)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 10)
        self.assertEqual(self.sut.reserved_margin("alice"), 1010)
        self.sut.cancel_order(order_id)
        self.assertEqual(self.sut.get_order_status(order_id).state, margin_book.OrderState.CANCELED)
        self.assertEqual(self.sut.free_margin("alice"), 1010)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(self.sut.best_bid, None)

    def test_cancel_order_rejects_unknown_order(self) -> None:
        """Verify cancelling an unknown order raises an error."""
        with self.assertRaises(margin_book.OrderNotFoundError):
            self.sut.cancel_order("missing-order")

    def test_cancel_order_rejects_canceled_order(self) -> None:
        """Verify cancelling an already canceled order raises an error."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.cancel_order(order_id)
        with self.assertRaises(margin_book.OrderStateError):
            self.sut.cancel_order(order_id)

    def test_cancel_order_rejects_filled_order(self) -> None:
        """Verify cancelling a filled order raises an error."""
        self.sut.deposit("alice", 2000)
        self.sut.deposit("bob", 2000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 100, 5)
        self.assertGreaterEqual(self.sut.match_step(), 1)
        self.assertEqual(self.sut.get_order_status(order_id).state, margin_book.OrderState.FILLED)
        with self.assertRaises(margin_book.OrderStateError):
            self.sut.cancel_order(order_id)

    def test_cancel_all_for_account_cancels_only_that_account(self) -> None:
        """Verify bulk cancellation counts and releases only the target account's orders."""
        self.sut.deposit("alice", 2000)
        self.sut.deposit("bob", 1000)
        first = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        second = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 3)
        other = self.sut.place_limit_order("bob", margin_book.OrderSide.BUY, 99, 1)
        self.assertEqual(list(self.sut.open_order_ids()), [first, second, other])
        canceled = self.sut.cancel_all_for_account("alice")
        self.assertEqual(canceled, 2)
        self.assertEqual(self.sut.get_order_status(first).state, margin_book.OrderState.CANCELED)
        self.assertEqual(self.sut.get_order_status(second).state, margin_book.OrderState.CANCELED)
        self.assertEqual(self.sut.get_order_status(other).state, margin_book.OrderState.OPEN)
        self.assertEqual(self.sut.free_margin("alice"), 2000)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(self.sut.best_bid, 99)
        self.assertEqual(list(self.sut.open_order_ids()), [other])

    def test_cancel_all_for_account_skips_filled_and_canceled_orders(self) -> None:
        """Verify bulk cancellation ignores non-open orders when counting and releasing."""
        self.sut.deposit("alice", 3000)
        self.sut.deposit("bob", 3000)
        canceled_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 1)
        self.sut.cancel_order(canceled_id)
        filled_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 100, 5)
        self.assertGreaterEqual(self.sut.match_step(), 1)
        self.assertEqual(self.sut.get_order_status(filled_id).state, margin_book.OrderState.FILLED)
        open_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 90, 2)
        self.assertEqual(self.sut.reserved_margin("alice"), 180)
        canceled = self.sut.cancel_all_for_account("alice")
        self.assertEqual(canceled, 1)
        self.assertEqual(
            self.sut.get_order_status(canceled_id).state, margin_book.OrderState.CANCELED
        )
        self.assertEqual(self.sut.get_order_status(filled_id).state, margin_book.OrderState.FILLED)
        self.assertEqual(self.sut.get_order_status(open_id).state, margin_book.OrderState.CANCELED)
        self.assertEqual(self.sut.free_margin("alice"), 2500)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(self.sut.best_bid, None)
        self.assertEqual(list(self.sut.open_order_ids()), [])

    def test_match_step_settles_crossing_orders(self) -> None:
        """Verify crossing orders fill, settle collateral, and clear the book."""
        self.sut.deposit("alice", 2000)
        self.sut.deposit("bob", 2000)
        buy_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        sell_id = self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 100, 5)
        fills = self.sut.match_step()
        self.assertGreaterEqual(fills, 1)
        buy_status = self.sut.get_order_status(buy_id)
        sell_status = self.sut.get_order_status(sell_id)
        self.assertEqual(buy_status.state, margin_book.OrderState.FILLED)
        self.assertEqual(buy_status.filled_qty, 5)
        self.assertEqual(buy_status.remaining_qty, 0)
        self.assertEqual(sell_status.state, margin_book.OrderState.FILLED)
        self.assertEqual(sell_status.filled_qty, 5)
        self.assertEqual(sell_status.remaining_qty, 0)
        self.assertEqual(self.sut.free_margin("alice"), 1500)
        self.assertEqual(self.sut.free_margin("bob"), 2500)
        self.assertEqual(self.sut.reserved_margin("alice"), 0)
        self.assertEqual(self.sut.reserved_margin("bob"), 0)
        self.assertEqual(self.sut.best_bid, None)
        self.assertEqual(self.sut.best_ask, None)
        self.assertEqual(list(self.sut.open_order_ids()), [])

    def test_match_step_respects_price_priority(self) -> None:
        """Verify the highest bid fills before a lower bid at the same ask."""
        self.sut.deposit("alice", 10000)
        self.sut.deposit("bob", 10000)
        high_bid = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 105, 5)
        low_bid = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 100, 5)
        self.assertGreaterEqual(self.sut.match_step(), 1)
        self.assertEqual(self.sut.get_order_status(high_bid).state, margin_book.OrderState.FILLED)
        self.assertEqual(self.sut.get_order_status(low_bid).state, margin_book.OrderState.OPEN)
        self.assertEqual(self.sut.get_order_status(low_bid).remaining_qty, 5)
        self.assertEqual(self.sut.best_bid, 100)
        self.assertEqual(self.sut.best_ask, None)

    def test_match_step_respects_time_priority(self) -> None:
        """Verify the earlier order at an equal price fills before a later one."""
        self.sut.deposit("alice", 10000)
        self.sut.deposit("bob", 10000)
        earlier = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        later = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 100, 5)
        self.assertGreaterEqual(self.sut.match_step(), 1)
        self.assertEqual(self.sut.get_order_status(earlier).state, margin_book.OrderState.FILLED)
        self.assertEqual(self.sut.get_order_status(later).state, margin_book.OrderState.OPEN)
        self.assertEqual(self.sut.get_order_status(later).remaining_qty, 5)

    def test_match_step_fills_only_available_quantity(self) -> None:
        """Verify a partial fill leaves the larger order resting with reduced quantity."""
        self.sut.deposit("alice", 10000)
        self.sut.deposit("bob", 10000)
        buy_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 10)
        sell_id = self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 100, 4)
        self.assertGreaterEqual(self.sut.match_step(), 1)
        self.assertEqual(self.sut.get_order_status(sell_id).state, margin_book.OrderState.FILLED)
        buy_status = self.sut.get_order_status(buy_id)
        self.assertEqual(buy_status.state, margin_book.OrderState.PARTIAL)
        self.assertEqual(buy_status.filled_qty, 4)
        self.assertEqual(buy_status.remaining_qty, 6)
        self.assertEqual(self.sut.best_bid, 100)
        self.assertEqual(self.sut.best_ask, None)
        self.assertEqual(list(self.sut.open_order_ids()), [buy_id])

    def test_match_step_fills_resting_sell_partially(self) -> None:
        """Verify a smaller buy order leaves the resting sell partially filled."""
        self.sut.deposit("alice", 10000)
        self.sut.deposit("bob", 10000)
        sell_id = self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 100, 10)
        buy_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 4)
        self.assertGreaterEqual(self.sut.match_step(), 1)
        buy_status = self.sut.get_order_status(buy_id)
        self.assertEqual(buy_status.state, margin_book.OrderState.FILLED)
        self.assertEqual(buy_status.filled_qty, 4)
        self.assertEqual(buy_status.remaining_qty, 0)
        sell_status = self.sut.get_order_status(sell_id)
        self.assertEqual(sell_status.state, margin_book.OrderState.PARTIAL)
        self.assertEqual(sell_status.filled_qty, 4)
        self.assertEqual(sell_status.remaining_qty, 6)
        self.assertEqual(self.sut.best_bid, None)
        self.assertEqual(self.sut.best_ask, 100)
        self.assertEqual(list(self.sut.open_order_ids()), [sell_id])

    def test_match_step_returns_zero_without_crossing_orders(self) -> None:
        """Verify no crossing pair yields zero fills and leaves orders resting."""
        self.sut.deposit("alice", 10000)
        self.sut.deposit("bob", 10000)
        buy_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        sell_id = self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 101, 5)
        self.assertEqual(self.sut.match_step(), 0)
        self.assertEqual(self.sut.get_order_status(buy_id).state, margin_book.OrderState.OPEN)
        self.assertEqual(self.sut.get_order_status(sell_id).state, margin_book.OrderState.OPEN)
        self.assertEqual(self.sut.best_bid, 100)
        self.assertEqual(self.sut.best_ask, 101)

    def test_match_step_rejects_frozen_seller_crossing_account(self) -> None:
        """Verify matching raises while the crossing seller account is frozen."""
        self.sut.deposit("alice", 2000)
        self.sut.deposit("bob", 2000)
        buy_id = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 90, 5)
        self.sut.freeze_account("bob")
        self.assertTrue(self.sut.has_frozen_crossing_account())
        with self.assertRaises(margin_book.AccountFrozenError):
            self.sut.match_step()
        self.assertEqual(self.sut.get_order_status(buy_id).state, margin_book.OrderState.OPEN)
        self.sut.unfreeze_account("bob")
        self.assertFalse(self.sut.has_frozen_crossing_account())
        self.assertGreaterEqual(self.sut.match_step(), 1)
        self.assertEqual(self.sut.get_order_status(buy_id).state, margin_book.OrderState.FILLED)

    def test_match_step_rejects_frozen_buyer_crossing_account(self) -> None:
        """Verify matching raises while the crossing buyer account is frozen."""
        self.sut.deposit("alice", 2000)
        self.sut.deposit("bob", 2000)
        self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        sell_id = self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 90, 5)
        self.sut.freeze_account("alice")
        self.assertTrue(self.sut.has_frozen_crossing_account())
        with self.assertRaises(margin_book.AccountFrozenError):
            self.sut.match_step()
        self.assertEqual(self.sut.get_order_status(sell_id).state, margin_book.OrderState.OPEN)
        self.sut.unfreeze_account("alice")
        self.assertGreaterEqual(self.sut.match_step(), 1)
        self.assertEqual(self.sut.get_order_status(sell_id).state, margin_book.OrderState.FILLED)

    def test_get_order_status_returns_contracted_snapshot(self) -> None:
        """Verify order status exposes the placed order's observable fields."""
        self.sut.deposit("alice", 1000)
        order_id = self.sut.place_limit_order("alice", margin_book.OrderSide.SELL, 150, 3)
        status = self.sut.get_order_status(order_id)
        self.assertEqual(status.order_id, order_id)
        self.assertEqual(status.account_id, "alice")
        self.assertEqual(status.side, margin_book.OrderSide.SELL)
        self.assertEqual(status.limit_price, 150)
        self.assertEqual(status.remaining_qty, 3)
        self.assertEqual(status.filled_qty, 0)
        self.assertEqual(status.state, margin_book.OrderState.OPEN)

    def test_get_order_status_rejects_unknown_order(self) -> None:
        """Verify requesting the status of an unknown order raises an error."""
        with self.assertRaises(margin_book.OrderNotFoundError):
            self.sut.get_order_status("missing-order")

    def test_account_ids_returns_sorted_identifiers(self) -> None:
        """Verify known account identifiers are reported in sorted order."""
        self.sut.deposit("carol", 10)
        self.sut.deposit("alice", 10)
        self.sut.deposit("bob", 10)
        self.assertEqual(list(self.sut.account_ids()), ["alice", "bob", "carol"])

    def test_open_order_ids_omits_canceled_orders(self) -> None:
        """Verify only open and partially filled orders are listed as open."""
        self.sut.deposit("alice", 2000)
        first = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        second = self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 3)
        self.sut.cancel_order(first)
        open_ids = list(self.sut.open_order_ids())
        self.assertEqual(len(open_ids), 1)
        self.assertIn(second, open_ids)
        self.assertNotIn(first, open_ids)

    def test_has_frozen_crossing_account_ignores_non_crossing_orders(self) -> None:
        """Verify a frozen account without a crossing quote is not reported."""
        self.sut.deposit("alice", 1000)
        self.sut.deposit("bob", 1000)
        self.sut.place_limit_order("alice", margin_book.OrderSide.BUY, 100, 5)
        self.sut.place_limit_order("bob", margin_book.OrderSide.SELL, 101, 5)
        self.assertFalse(self.sut.has_frozen_crossing_account())
        self.sut.freeze_account("bob")
        self.assertFalse(self.sut.has_frozen_crossing_account())


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:41:35Z
# LAST_CHANGED: 2026-11-18T16:41:13Z
# CHANGES:
# - [2026-11-18T16:36:40Z] [kind:new] [Lines: 4-364, 389-454, 474-562] [Scope: MarginBookImplTest] Delta: Add lifecycle unit tests covering margin balances, transfers, freezing, single/batch placement, replacement, cancellation, matching priority and settlement, plus every contracted error branch. | Why: Verify the margin book honors its contracted preconditions, postconditions, and invariants.
# - [2026-11-18T16:41:13Z] [kind:fix] [Lines: 365-388, 455-473] [Scope: MarginBookImplTest] Delta: Add bulk-cancellation test mixing filled/canceled/open orders, and a matching test where a smaller buy partially fills a resting sell. | Why: Close branch coverage gaps for non-open bulk cancellation and resting-sell partial fills.
# COVERAGE_AUDIT: 2026-11-18T16:41:35Z
# QA_AUDIT: 2026-11-18T16:41:23Z
# --- END AUTOFAB METADATA ---

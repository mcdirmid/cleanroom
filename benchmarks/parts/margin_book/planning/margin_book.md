# margin_book interface component

## Intent

Trading systems require atomic coupling between client collateral, account freeze controls, limit order placement, cancellation, and crossing trade matching. The margin_book interface component defines abstract protocols, order lifecycle types, and error contracts for a unified margin-backed limit order book.

## Factored Contracts

### Typing

- An order side takes the form of buy or sell.
- An order state takes the form of open, partial, filled, or canceled.
- An order status carries an order identifier, an account identifier, an order side, a limit price, a remaining quantity, a filled quantity, and an order state.
- An order leg specification carries an order side, a limit price, and a quantity.
- A margin book error carries a diagnostic error message.
- An invalid amount error carries an error message.
- An invalid order error carries an error message.
- An order not found error carries an error message.
- An order state error carries an error message.
- An account frozen error carries an error message.
- A margin book coordinates collateral deposits, freeze toggles, limit order placement, cancellation, matching, and order status queries.

### Contracts

- A margin book reports non-negative free margin and reserved margin defaulting to zero for unknown accounts. [report_account_balances]
- A margin book credits free margin on positive deposits, raising invalid amount error on non-positive amounts. [deposit_collateral]
- A margin book atomically transfers free margin between accounts when amount is positive, neither account is frozen, and source free margin is sufficient, leaving balances unchanged on failure. [transfer_margin_atomic]
- A margin book sets and clears account freeze status without altering account balances. [toggle_account_freeze]
- A margin book places an open limit order and reserves collateral when parameters and margin are valid, raising invalid order error on invalid parameters or insufficient margin and account frozen error when frozen. [place_limit_order]
- A margin book atomically places a multi-leg order batch, reserving cumulative collateral or rolling back all legs on invalid leg parameters, frozen account, or insufficient margin. [place_order_batch_atomic]
- A margin book atomically cancels and replaces an open or partial order, preserving the original order intact on unknown order, invalid state, frozen account, or insufficient margin. [replace_order_atomic]
- A margin book cancels an open or partial order, releasing remaining reserved collateral and transitioning it to canceled, raising order not found error if unknown and order state error if filled or canceled. [cancel_order]
- A margin book cancels all open and partial orders for an account, releasing remaining reserved collateral and returning the canceled count. [cancel_all_for_account]
- A margin book executes crossing resting pairs in match step and returns the count of crossing fills, raising account frozen error when a crossing account is frozen. [match_crossing_orders]
- A margin book exposes best bid, best ask, order status queries raising order not found error when unknown, and test-only observability queries. [query_book_state]

### Woven Contracts

- Collateral deposits, atomic margin transfers, freeze controls, single and batch order placement, atomic order replacement, single and bulk cancellation, and crossing matching compose to preserve collateral conservation. [report_account_balances, deposit_collateral, transfer_margin_atomic, toggle_account_freeze, place_limit_order, place_order_batch_atomic, replace_order_atomic, cancel_order, cancel_all_for_account, match_crossing_orders, query_book_state]

## Grounding

### Knowledge Provisions

- Unified margin-backed limit order book protocol, order types, and error contracts. [margin_book_core_service]

### Knowledge Requirements

- Per-account collateral balances, price-time priority queues, fee-tier surcharges, and price-improvement release.
  - Deferred: Realized by concrete realization in margin_book_impl.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:16Z
LAST_CHANGED: 2026-11-18T05:22:16Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T05:22:16Z
-->

# margin_book interface component

## Purpose

The margin_book interface component defines the contract for a margin-backed limit order book combining client collateral management, account freeze controls, order placement, cancellation, and crossing trade matching.

Trading systems require atomic coupling between collateral reservation, order lifecycle transitions, and trade settlement so unbacked orders cannot rest on the book. Defining a unified client-facing order book interface eliminates internal hold-management plumbing while enabling property-based verification of collateral conservation and price-time matching.

**Out of scope:** Persistent order journals, external clearinghouse settlement, and market data feeds; these are handled by other components.

## Types and Behavior

The component defines an *OrderSide* enumeration distinguishing *buy* and *sell* sides, and an *OrderState* enumeration distinguishing *open*, *partial*, *filled*, and *canceled* states. An *OrderStatus* data type records *order_id*, *account_id*, *side*, *limit_price*, *remaining_qty*, *filled_qty*, and *state*. An *OrderLegSpec* data type records *side*, *limit_price*, and *qty* for multi-leg batch placement.

The component defines a *MarginBookError* base contract error with *InvalidAmountError* for non-positive deposit or transfer amounts, *InvalidOrderError* when order price or quantity is non-positive or available free margin is insufficient, *OrderNotFoundError* for unknown order identifiers, *OrderStateError* when canceling or replacing a filled or already canceled order, and *AccountFrozenError* when an account freeze blocks placement, replacement, transfer, or matching.

A system's *MarginBook* singleton provides:

- Inspecting account balances via *free_margin* and *reserved_margin*, each defaulting to zero for unknown accounts.

- Crediting free margin via *deposit*, raising invalid amount error when amount is non-positive, and returning updated free margin.

- Transferring free margin atomically between accounts via *transfer_margin*, raising invalid amount error on non-positive amount, raising account frozen error when either account is frozen, raising invalid order error when source free margin is insufficient, and leaving both accounts unchanged on any failure.

- Managing account freeze status via *freeze_account* and *unfreeze_account* without altering account balances.

- Placing a limit order via *place_limit_order* with *account_id*, *side*, *price*, and *qty*, raising invalid order error on non-positive parameters or insufficient free margin, raising account frozen error when the account is frozen, and returning a fresh order identifier in open state with reserved collateral.

- Placing a multi-leg order basket atomically via *place_order_batch* with *account_id* and *legs*, raising invalid order error if *legs* is empty, any leg has non-positive price or quantity, or cumulative collateral exceeds free margin, raising account frozen error when the account is frozen, rolling back all partial reservations and orders on any leg failure, and returning fresh order identifiers in open state matching the leg sequence.

- Atomically canceling and replacing an open or partial order via *replace_order* with *order_id*, *new_price*, and *new_qty*, raising order not found error if unknown, raising order state error if filled or already canceled, raising account frozen error if the owning account is frozen, raising invalid order error if new parameters are non-positive or replacement collateral exceeds free margin plus the existing order's remaining reserved collateral while preserving the original order intact in its prior state, quantity, priority, and reserve on any failure, and returning the fresh replacement order identifier.

- Canceling an open or partial order via *cancel_order*, raising order not found error if unknown, raising order state error if filled or already canceled, releasing remaining reserved collateral back to free margin, and transitioning the order to canceled state.

- Canceling all open and partial orders for an account via *cancel_all_for_account*, releasing all remaining reserved collateral back to free margin, and returning the count of canceled orders.

- Executing crossing resting pairs via *match_step*, raising account frozen error when a crossing account is frozen, settling matched fills, releasing unused collateral on completion, and returning the count of executed crossing fills.

- Inspecting *best_bid*, *best_ask*, and *get_order_status* (raising order not found error if unknown), alongside test-only observability queries *account_ids*, *is_account_frozen*, *has_frozen_crossing_account*, *open_order_ids*, and *order_exists*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:16Z
LAST_CHANGED: 2026-11-18T05:22:15Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T05:22:16Z
-->

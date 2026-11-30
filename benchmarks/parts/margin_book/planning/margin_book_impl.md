# margin_book_impl implementation component

## Intent

Concrete realization of the margin-backed limit order book requires per-account free and reserved margin accounting, frozen account tracking, price-time priority queues, notional fee-tier surcharges, and price-improvement release. The margin_book_impl implementation component realizes these capabilities in memory.

## Factored Contracts

### Typing

- A concrete margin book maintains per-account free and reserved margin balances, frozen account status, monotonic sequence ordering, and resting buy and sell order books.

### Contracts

- A concrete margin book tracks per-account free and reserved balances defaulting to zero. [report_account_balances]
- A concrete margin book validates positive deposits and credits free margin. [deposit_collateral]
- A concrete margin book maintains frozen account membership without altering balances on freeze or unfreeze. [toggle_account_freeze]
- A concrete margin book reserves notional plus one percent fee surcharge when notional reaches one thousand upon single or batch order placement, rolling back all legs on frozen or under-margined accounts. [place_limit_order]
- A concrete margin book atomically swaps an open or partial order for a replacement order using free margin plus the target order's remaining reserved collateral, preserving the original order and time priority on failure. [replace_order_atomic]
- A concrete margin book transfers free margin atomically between accounts without altering total system collateral. [transfer_margin_atomic]
- A concrete margin book cancels all open or partial orders indexed to an account and releases their remaining reserved margin back to free margin. [cancel_all_for_account]
- A concrete margin book releases remaining reserved margin back to free margin when canceling open or partial orders. [cancel_order]
- A concrete margin book matches crossing buy and sell orders in price-time priority at maker price, releasing price-improvement surplus and rejecting frozen crossing accounts. [match_crossing_orders]

### Woven Contracts

- Account balance accounting, fee-tier reservation, atomic batch and replacement rollback, bulk cancellation, and price-time matching compose to realize MarginBook in memory. [report_account_balances, deposit_collateral, transfer_margin_atomic, toggle_account_freeze, place_limit_order, replace_order_atomic, cancel_all_for_account, cancel_order, match_crossing_orders]

## Grounding

### Knowledge Provisions

- Concrete margin-backed limit order book realization in the system lifecycle tier. [concrete_margin_book_realization]

### Inherited Deferred Requirements

- Per-account collateral balances, price-time priority queues, fee-tier surcharges, and price-improvement release.
  - Grounded: [concrete_margin_book_realization]

### Knowledge Requirements

- Unified margin-backed limit order book protocol, order types, and error contracts.
  - Grounded: [margin_book: [margin_book_core_service]]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:16Z
LAST_CHANGED: 2026-11-18T05:22:16Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T05:22:16Z
-->

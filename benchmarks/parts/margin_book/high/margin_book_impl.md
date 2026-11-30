# margin_book_impl implementation component

implements: margin_book

## Purpose

The margin_book_impl implementation component realizes MarginBook in memory with per-account collateral accounting, price-time priority matching, notional fee-tier surcharges, and price-improvement release.

**Out of scope:** Persistent order journals, external clearinghouse settlement, and market data feeds; these are handled by other components.

## Types and Behavior

A system's *MarginBookImpl* singleton realizes MarginBook by maintaining per-account free and reserved margin balances, frozen account status, and price-time priority resting order books where buy orders match highest limit price first and earliest submission sequence first, sell orders match lowest limit price first and earliest submission sequence first, and trades execute at the resting maker order's limit price.

When placing a limit order or multi-leg order batch, MarginBookImpl reserves collateral per leg equal to notional (`price` multiplied by `qty`) plus a one percent integer fee surcharge (`notional // 100`) whenever notional is at least one thousand; if the account is frozen, placement raises AccountFrozenError, and if free margin cannot cover the cumulative collateral across all legs, it raises InvalidOrderError and leaves all balances, order identifiers, and resting books untouched.

Atomically replacing an order validates the target order, account freeze status, and replacement collateral against free margin plus the target order's remaining reserved collateral before mutating state, preserving the original order's state, remaining quantity, time priority, and collateral hold on any error; canceling all orders for an account transitions every open or partial order on that account's index to canceled and releases its remaining reserved collateral back to free margin.

During matching, for each crossing fill at maker price, MarginBookImpl settles the matched notional and releases any positive price-improvement surplus back to free margin once the order finishes, and when an order is fully filled any leftover fee-adjusted reserved margin is released; if any crossing account is frozen, matching raises AccountFrozenError.

Canceling an open or partial order releases its remaining reserved collateral back to free margin before marking the order canceled.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:16Z
LAST_CHANGED: 2026-11-18T05:22:15Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T05:22:16Z
-->

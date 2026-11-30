# Concrete scenarios for margin_book_impl implementation

1. **Fee-tier boundary**: Placing an order with `notional=999` reserves `999`, whereas `notional=1000` reserves `1000 + 10 = 1010`.
2. **Price-improvement release**: A buyer resting or crossing at `100` matched against a maker `SELL` at `80` receives the `20` per-unit surplus back into `free_margin` upon completion.
3. **Atomic surcharge-aware batch & replace**: `place_order_batch` where the first leg fits (`notional=500`) and the second leg's 1% surcharge pushes cumulative collateral over `free_margin` rolls back both legs; `replace_order` on a partially filled order computes available collateral from `free_margin + remaining_reserved_margin` and preserves the partial order and its priority if replacement fails.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:16Z
LAST_CHANGED: 2026-11-18T05:22:16Z
CHANGE: new file
-->

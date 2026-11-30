# margin_book

The `margin_book` benchmark realizes a unified margin-backed limit order book (`margin_book` and `margin_book_impl`) designed to exercise temporal lifecycle edges, spatial threshold boundaries, and multi-transition state progression.

## Architecture

1. **`margin_book`**: Client-facing `MarginBook` protocol managing account collateral deposits, freeze toggles, limit order placement, cancellation, matching, and order status queries.
2. **`margin_book_impl`**: Realizes `MarginBook` in memory with per-account free/reserved margin accounting, price-time priority matching, notional fee-tier surcharges (`notional >= 1000`), price-improvement margin release on crossing fills, and atomic rollback when matching encounters a frozen account.

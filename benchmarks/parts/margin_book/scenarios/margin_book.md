# Concrete scenarios for margin_book interface

1. **Deposit & order placement**: Deposit `500` into `buyer` and `seller`; `place_limit_order("buyer", BUY, 100, 2)` reserves collateral and opens an order; `place_limit_order` with `qty=0` or insufficient margin raises `InvalidOrderError`.
2. **Crossing match & cancel**: Seller places `SELL` at `90` qty `2`, buyer places `BUY` at `100` qty `2`; `match_step()` returns `1`, transitions both orders to `FILLED`, and releases surplus collateral. Canceling an `OPEN` order transitions it to `CANCELED` and restores `free_margin`.
3. **Freeze error**: Freezing `buyer` before `place_limit_order` or `match_step()` raises `AccountFrozenError`.
4. **Atomic batch & cancel-replace rollback**: `place_order_batch` with two valid legs and a third under-margined leg raises `InvalidOrderError` leaving `free_margin` and `open_order_ids()` unchanged; `replace_order` that exceeds available collateral raises `InvalidOrderError` while leaving the original order `OPEN` with its prior price, quantity, and reserved margin; `transfer_margin` moves `free_margin` atomically or leaves both accounts unchanged on failure.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:16Z
LAST_CHANGED: 2026-11-18T05:22:16Z
CHANGE: new file
-->

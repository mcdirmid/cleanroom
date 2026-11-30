# Concrete scenarios for ledger_vault interface

1. **Hold and capture lifecycle**: Account `acct-1` has `100` `USD`. Calling `hold("h1", "acct-1", "USD", 40)` returns `HoldRecord` with `HELD` and reduces `available_balance("acct-1", "USD")` to `60`. Calling `capture("h1")` transitions `hold_status("h1")` to `CAPTURED` while keeping `available_balance` at `60`.
2. **Release and refund balance restoration**: Releasing a `HELD` hold restores `amount` to `available_balance` and sets `HELD` to `RELEASED`. Refunding a `CAPTURED` hold restores `amount` to `available_balance` and sets `CAPTURED` to `REFUNDED`.
3. **Contract error guards**: Calling `hold` with `amount <= 0` raises `InvalidAmountError`; exceeding balance raises `InsufficientFundsError`; capturing an `EXPIRED` hold raises `HoldExpiredError`; capturing an unknown hold raises `UnknownHoldError`.
4. **Operational unavailability rollback**: When `is_available()` is `False`, calling `hold`, `capture`, `release`, or `refund` raises `VaultUnavailableException` and leaves balances and hold records unchanged.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
-->

# ledger_vault interface component

## Purpose

The ledger_vault interface component defines the contract for a multi-currency escrow service managing fund holds, captures, releases, and refunds.

Distributed transaction workflows require deterministic balance reservation, explicit hold lifecycle transitions, and clear separation between caller contract errors and transient storage availability failures.

**Out of scope:** Currency exchange rate conversion, persistent disk storage, and distributed consensus; these are handled by other components.

## Types and Behavior

The component defines an *AccountId* string identifier for customer accounts, a *CurrencyCode* string identifier for ISO currency units, and a *HoldId* string identifier for escrow holds. A *HoldStatus* enumeration distinguishes *held*, *captured*, *released*, *refunded*, and *expired* hold states. A *HoldRecord* data type records *hold_id*, *account_id*, *currency*, *amount*, and *status*.

The component defines a *LedgerVaultError* base contract error with *InvalidAmountError* when a hold amount is not positive, *DuplicateHoldError* when a hold identifier already exists, *InsufficientFundsError* when the account lacks available balance for the requested currency, *UnknownHoldError* when a hold identifier is unrecognized, *HoldExpiredError* when acting on an expired hold, and *InvalidHoldStateError* when a transition is incompatible with the current hold status. The component also defines a *VaultUnavailableException* operational exception when the underlying escrow backend is temporarily unreachable.

A system's *LedgerVault* singleton provides escrow management operations. The service supports the following capabilities:

- Placing an escrow hold via *hold* with *hold_id*, *account_id*, *currency*, and *amount*, raising invalid amount error when amount is not positive, duplicate hold error when hold_id already exists, or insufficient funds error when available balance is below amount, and otherwise deducting amount from available balance and returning a held record, or raising vault unavailable exception without mutating balances when the backend is unavailable.

- Capturing a held escrow via *capture* with *hold_id*, raising unknown hold error when unrecognized, hold expired error when expired, or invalid hold state error when not held, and otherwise transitioning the hold to captured and returning the updated record, or raising vault unavailable exception without changing hold status when unavailable.

- Releasing a held escrow via *release* with *hold_id*, raising unknown hold error when unrecognized, hold expired error when expired, or invalid hold state error when not held, and otherwise restoring amount to available balance, transitioning the hold to released, and returning the updated record, or raising vault unavailable exception without mutating state when unavailable.

- Refunding a captured escrow via *refund* with *hold_id*, raising unknown hold error when unrecognized or invalid hold state error when not captured, and otherwise restoring amount to available balance, transitioning the hold to refunded, and returning the updated record, or raising vault unavailable exception without mutating state when unavailable.

- Exposing test-only observability queries *available_balance*, *hold_exists*, *hold_status*, *held_amount*, *is_available*, and *total_holds*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

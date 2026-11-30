# ledger_vault interface component

## Intent

Multi-currency escrow workflows require deterministic balance reservation, explicit hold lifecycle transitions, and isolation of transient backend availability failures from caller contract violations. The ledger_vault interface component defines the abstract service protocol, escrow record types, contract errors, and operational exception semantics.

## Factored Contracts

### Typing

- An account id is a specialized string identifier for an account.
- A currency code is a specialized string identifier for a currency.
- A hold id is a specialized string identifier for an escrow hold.
- A hold status takes the form of held, captured, released, refunded, or expired.
- A hold record carries hold id, account id, currency, amount, and status.
- A ledger vault error carries a diagnostic error message.
- An invalid amount error carries a diagnostic error message.
- A duplicate hold error carries a diagnostic error message.
- An insufficient funds error carries a diagnostic error message.
- An unknown hold error carries a diagnostic error message.
- A hold expired error carries a diagnostic error message.
- An invalid hold state error carries a diagnostic error message.
- A vault unavailable exception signals temporary escrow backend unavailability.
- A ledger vault coordinates hold creation, capture, release, refund, and state observability in the system lifecycle tier.

### Contracts

- A ledger vault places an escrow hold by deducting amount from the account currency balance and returning a held record, raising invalid amount error when amount is not positive, duplicate hold error when hold id exists, insufficient funds error when available balance is below amount, and vault unavailable exception without mutating state when unavailable. [hold_escrow]
- A ledger vault captures an existing held escrow by transitioning it to captured and returning the updated record, raising unknown hold error when unrecognized, hold expired error when expired, invalid hold state error when not held, and vault unavailable exception without mutating state when unavailable. [capture_escrow]
- A ledger vault releases an existing held escrow by restoring amount to available balance, transitioning it to released, and returning the updated record, raising unknown hold error when unrecognized, hold expired error when expired, invalid hold state error when not held, and vault unavailable exception without mutating state when unavailable. [release_escrow]
- A ledger vault refunds an existing captured escrow by restoring amount to available balance, transitioning it to refunded, and returning the updated record, raising unknown hold error when unrecognized, invalid hold state error when not captured, and vault unavailable exception without mutating state when unavailable. [refund_escrow]
- A ledger vault exposes test-only observability queries for available balance, hold existence, hold status, held amount, backend availability, and total hold count. [observe_vault_state]

### Woven Contracts

- Escrow hold, capture, release, and refund transitions compose with balance tracking and availability guards to preserve multi-currency conservation and rollback safety. [hold_escrow, capture_escrow, release_escrow, refund_escrow, observe_vault_state]

## Grounding

### Knowledge Provisions

- Multi-currency escrow protocol, hold record types, contract errors, and operational exception semantics. [ledger_vault_service]

### Knowledge Requirements

- Per-account currency balances, hold state storage, and backend availability state.
  - Deferred: Realized by concrete implementation or test double.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T02:00:00Z
LAST_CHANGED: 2026-11-19T02:00:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T02:00:00Z
-->

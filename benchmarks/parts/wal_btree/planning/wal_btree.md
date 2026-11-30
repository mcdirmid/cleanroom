# wal_btree interface component

## Intent

Clients require ordered key-value storage with sorted range scans, atomic transactions, and durable crash recovery without coupling to internal page layouts, balancing algorithms, or log formats. The wal_btree interface component defines the client-facing storage protocol and error contracts.

## Factored Contracts

### Typing

- A storage error carries a diagnostic error message.
- An invalid range error carries an error message and start and end keys.
- A transaction error carries an error message and a transaction identifier.
- A storage engine coordinates ordered key-value operations, range scans, transactions, and crash recovery.

### Contracts

- A storage engine performs point lookups, puts, and deletes, applying auto-committed mutations immediately and returning false without side effects when deleting a missing key. [mutate_ordered_kv]
- A storage engine performs inclusive ascending range scans, raising invalid range error when start key exceeds end key. [range_scan_sorted]
- A storage engine manages transactions via begin, commit, and abort, raising transaction error on invalid or non-active transaction identifiers. [manage_tx]
- A storage engine simulates volatile state loss and performs idempotent crash recovery preserving committed transactions while excluding uncommitted or aborted ones. [crash_and_recover]
- A storage engine exposes committed key count and interface-contract test-only observability queries for active transactions, known transactions, committed items, and buffered operations. [observe_interface_state]

### Woven Contracts

- Ordered key-value mutations, inclusive range scans, transactional atomicity, and idempotent crash recovery compose into a durable ordered key-value service. [mutate_ordered_kv, range_scan_sorted, manage_tx, crash_and_recover, observe_interface_state]

## Grounding

### Knowledge Provisions

- Ordered transactional key-value storage protocol and storage error contracts. [wal_btree_core_service]

### Knowledge Requirements

- Concrete balanced tree indexing, write-ahead logging, and checkpoint-tail recovery mechanics.
  - Deferred: Realized by concrete realization in wal_btree_impl.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T19:40:27Z
LAST_CHANGED: 2026-11-17T18:45:00Z
CHANGE: Refactor planning interface to be strictly client-focused
SPEC_QA_AUDIT: 2026-11-17T19:40:27Z
-->

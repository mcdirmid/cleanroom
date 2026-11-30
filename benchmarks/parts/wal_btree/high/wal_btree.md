# wal_btree interface component

## Purpose

The wal_btree interface component defines the contract for an ordered, crash-recoverable transactional key-value storage engine.

Clients require atomic multi-operation transactions, sorted range queries, and durable crash recovery without coupling to internal page layouts, balancing algorithms, or log record formats. Defining a strictly client-facing interface enables independent storage implementations and property-based verification without exposing internal storage structures.

**Out of scope:** Physical disk I/O, page-level tree layouts, fanout tuning, and write-ahead log mechanics; these are handled by other components.

## Types and Behavior

The component defines a *StorageError* base contract error with *InvalidRangeError* when a range scan start key exceeds its end key, and *TransactionError* when referencing an unknown or non-active transaction identifier.

A *BTreeStorageEngine* singleton provides:

- Reading a committed key via *get*, returning the committed string value or none if absent.

- Writing or updating a key via *put* within an optional *tx_id* (auto-committed when omitted, or buffered privately when *tx_id* is active), raising transaction error if an explicit *tx_id* is unknown or not active.

- Deleting a key via *delete* within an optional *tx_id* (auto-committed when omitted, or buffered privately when *tx_id* is active), raising transaction error if an explicit *tx_id* is unknown or not active, returning true and removing or buffering deletion when the key exists in the visible view, and returning false with no side effects otherwise.

- Scanning committed keys via *range_scan* over inclusive bounds *start_key* to *end_key*, raising invalid range error when start_key exceeds end_key, and returning committed key-value pairs in strictly ascending key order.

- Managing transactions via *begin_tx* (allocating a unique positive active identifier), *commit_tx* (atomically applying buffered mutations to the committed view and terminating the transaction), and *abort_tx* (discarding buffered mutations and terminating the transaction), raising transaction error on invalid or non-active identifiers.

- Simulating volatile state loss via *simulate_crash* and restoring exact committed state excluding uncommitted or aborted transactions idempotently via *recover*.

- Exposing *key_count* and interface-contract test-only observability queries *active_tx_ids* and *durable_committed_items*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T19:40:27Z
LAST_CHANGED: 2026-11-17T18:45:00Z
CHANGE: Refactor wal_btree interface to be strictly client-focused without leaking B+Tree or WAL internals
SPEC_QA_AUDIT: 2026-11-17T19:40:27Z
-->

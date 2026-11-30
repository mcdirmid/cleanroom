# btree_wal_ext external component

## Purpose

The btree_wal_ext external component specifies the exact structural B+Tree capacity, splitting, borrowing, merging, and Write-Ahead Log (WAL) crash-recovery semantics required by ordered transactional storage engines.

Without explicit external rules for fanout capacities, split midpoints, sibling borrow-before-merge order, root height reduction, and checkpoint-tail WAL replay, independent implementations and state-machine verifiers can disagree on tree height, separator keys, or crash-recovery behavior. Capturing these domain mechanics once in prose avoids relying on implicit conventions while keeping the storage interface declarative.

**Out of scope:** Physical disk block serialization, page buffer-pool eviction, and distributed replication; these are handled by other components.

## Grounding Gaps Covered

The btree_wal_ext component provides structural B+Tree and WAL recovery rules for ordered key-value storage engines.

Grounding gaps covered include:

- Fanout and key capacity bounds: For configured order >= 3, every internal node holds at most order children and at most order - 1 separator keys, every leaf holds at most order - 1 key-value entries, and every non-root node maintains at least (order - 1) // 2 keys.

- Overfull splitting and height growth: Leaf splits copy the first key of the new right sibling up to the parent and link leaf next-pointers; internal splits push the middle separator key up to the parent; root splits create a new single-key root and increment tree height by one.

- Underfull borrowing, merging, and root collapse: On deletion underflow, nodes borrow from an adjacent left sibling first, then right sibling, before merging with an adjacent sibling and pulling down/removing the parent separator; an internal root with zero keys collapses to its sole remaining child, decrementing tree height by one.

- Write-Ahead Log and idempotent checkpoint recovery: Auto-committed operations log with transaction identifier zero and apply immediately, while explicit transactions buffer mutations until commit; recovery restores the latest checkpoint snapshot (or empty state) and replays committed mutation records with LSN strictly greater than the latest checkpoint LSN in ascending LSN order.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:20Z
LAST_CHANGED: 2026-11-17T15:30:20Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:20Z
-->

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T17:18:00Z
LAST_CHANGED: 2026-11-17T17:18:00Z
CHANGE: new file
-->

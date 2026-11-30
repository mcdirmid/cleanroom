"""
## External Mechanics & API Documentation

The `btree_wal_ext` external component defines the prose semantics for an order-parameterized B+Tree and Write-Ahead Log (WAL) recovery engine. External boundary specifications define no standalone library files; dependent components implement these rules directly.

**B+Tree Structural Mechanics**

- **Order & Capacity**: `order` (`order >= 3`) is the maximum number of children per internal node. Maximum keys per node (leaf or internal) is `order - 1`. Minimum keys per non-root node (leaf or internal) is `(order - 1) // 2`. The root node has `0` keys when the tree is empty (`tree_height == 0`), `>= 1` key when non-empty (`tree_height == 1` if root is a leaf), and `>= 2` children when the root is an internal node.
- **Sorted & Linked Leaves**: All key-value pairs reside in leaf nodes in strictly ascending key order. Every leaf maintains a forward link to its immediate right-hand sibling leaf so `range_scan` traverses leaf pages sequentially without re-descending from the root.
- **Splitting Overfull Nodes**: When a node reaches `order` keys after insertion, split at `mid = len(keys) // 2`:
  - **Leaf split**: Left leaf retains `keys[:mid]` and `values[:mid]`; new right leaf receives `keys[mid:]` and `values[mid:]` with `left.next = right` (preserving prior `right.next`); `right.keys[0]` is **copied up** into the parent internal node.
  - **Internal split**: Left node retains `keys[:mid]` and `children[:mid + 1]`; new right node receives `keys[mid + 1:]` and `children[mid + 1:]`; `keys[mid]` is **pushed up** into the parent internal node.
  - **Root split**: Creates a new internal root with the single promoted key and `[left, right]` children, increasing `tree_height` by `1`.
- **Deletion, Borrowing, & Merging**: When a non-root node drops below `(order - 1) // 2` keys after deletion:
  - **Borrow from left sibling** (checked first): If left sibling has more than `(order - 1) // 2` keys, move its rightmost entry (leaf: move key/value to front of underfull leaf and update parent separator to `node.keys[0]`; internal: pull parent separator down to front of underfull node, move sibling's rightmost key up to parent separator, and move sibling's rightmost child to front of underfull node).
  - **Borrow from right sibling** (checked second): If right sibling has more than `(order - 1) // 2` keys, move its leftmost entry (leaf: append sibling's first key/value to underfull leaf and update parent separator to new `right.keys[0]`; internal: pull parent separator down to end of underfull node, move sibling's leftmost key up to parent separator, and move sibling's leftmost child to end of underfull node).
  - **Merge**: If neither adjacent sibling can lend, merge with left sibling if present, otherwise merge right sibling into node: for leaves, concatenate keys/values and set `left.next = right.next`; for internals, pull the parent separator down between left and right keys and concatenate children. Remove the separator key and right child from the parent, propagating underflow checks upward.
  - **Root Collapse**: If the root is an internal node with `0` keys remaining, replace the root with its single remaining child (`tree_height -= 1`). If a leaf root becomes empty (`0` keys), `tree_height` becomes `0`.
- **Uniform Depth**: Every root-to-leaf path has identical length (`is_tree_balanced()` returns `True`).

**Write-Ahead Log (WAL) & Recovery Mechanics**

- **Monotonic LSN**: Every WAL record (`BEGIN`, `PUT`, `DELETE`, `COMMIT`, `ABORT`, `CHECKPOINT`) receives a strictly increasing `1`-based `lsn`.
- **Auto-Commit vs. Explicit Transactions**:
  - `tx_id is None`: Logs `PUT` or `DELETE` with `tx_id=0` and applies immediately to the committed B+Tree.
  - `tx_id is not None`: `begin_tx()` allocates a monotonic positive `tx_id` and logs `BEGIN`; `put`/`delete` log `PUT`/`DELETE` with `tx_id` and buffer the mutation in order; `commit_tx(tx_id)` applies buffered mutations in order to the B+Tree, logs `COMMIT`, and returns the commit LSN; `abort_tx(tx_id)` discards buffered mutations and logs `ABORT`.
- **Checkpointing & Crash Simulation**: `checkpoint()` snapshots the current committed B+Tree key-value state and logs `CHECKPOINT` (`tx_id=0`), returning its LSN. `simulate_crash()` discards the volatile B+Tree and active transaction buffers while preserving the WAL log and latest checkpoint snapshot.
- **Idempotent Recovery**: `recover()` restores the B+Tree from the latest checkpoint snapshot (or empty tree if no checkpoint exists), determines all committed transactions whose `COMMIT` record has `lsn > last_checkpoint_lsn` (plus any auto-committed `tx_id == 0` records with `lsn > last_checkpoint_lsn`), and replays all `PUT` and `DELETE` records belonging to those transactions in ascending `lsn` order (including mutations logged before `last_checkpoint_lsn` for checkpoint-spanning transactions that committed after the checkpoint). Uncommitted and aborted transactions are excluded. Re-running `recover()` is idempotent.

## Build Dependencies

(none)

## Usage Snippets

Prose-only mechanics specification; see `## External Mechanics & API Documentation` above for capacity, split, borrow, merge, root collapse, and WAL recovery rules.
"""

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-17T15:30:20Z
# LAST_CHANGED: 2026-11-17T15:30:20Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-17T15:30:20Z
# --- END AUTOFAB METADATA ---

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-17T17:18:01Z
# LAST_CHANGED: 2026-11-17T17:18:01Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---

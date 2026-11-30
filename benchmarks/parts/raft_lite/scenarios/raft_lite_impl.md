# Concrete scenarios for raft_lite_impl implementation

1. **Symmetric partition normalization**: Calling `partition("n2", "n1")` makes `is_partitioned("n1", "n2")` return `True` and excludes `"n2"` from `"n1"`'s reachable quorum; `heal("n1", "n2")` restores reachability.
2. **Snapshot boundary replication**: After compacting `n1` and `n2` to `last_included_index=2`, `append_entries` with `prev_log_index=2` and `prev_log_term == last_included_term` succeeds.
3. **Next-index backtracking & atomic leadership transfer**: Diverged follower `n2` with conflicting entries is backtracked via `replicate_to_quorum("n1")` until Log Matching succeeds; `transfer_leadership("n1", "n2")` fails atomically without changing `n1`'s role or term when `n2` lacks majority quorum.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:16Z
LAST_CHANGED: 2026-11-18T05:22:16Z
CHANGE: new file
-->

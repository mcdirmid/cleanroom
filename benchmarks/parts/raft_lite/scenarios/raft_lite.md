# Concrete scenarios for raft_lite interface

1. **Election & log up-to-dateness**: Register `n1`, `n2`, `n3`. `n1` starts election in term 1; `n2` grants vote when candidate log is at least as up-to-date, and rejects vote if `n2` has a higher `last_log_term` or equal term with higher `last_log_index`, or if `n2` already voted for another candidate in term 1.
2. **Log Matching & suffix truncation**: Leader `n1` proposes commands; `append_entries` on `n2` rejects stale term or mismatched `prev_log_term`, skips any entries at or below `last_included_index`, truncates conflicting suffix entries on index/term mismatch, appends new entries, returns `match_index = last_new_index`, and advances `commit_index = min(leader_commit, last_new_index)`.
3. **Figure 8 commit safety**: Leader `n1` only advances `commit_index` via `advance_commit` to `N > commit_index` replicated on a majority (including followers with `last_included_index >= N`) when `log[N].term == current_term`.
4. **Snapshot compaction**: After `commit_index >= 2`, `compact_log("n1", 2)` trims entries `<= 2`, updates `last_included_index=2`, and preserves `append_entries` `prev_log_index=2` checks; `compact_log` with `up_to_index > commit_index` or `up_to_index <= last_included_index` raises `InvalidCompactionError`.
5. **Symmetric partition & quorum loss**: Calling `partition("n1", "n2")` and `partition("n1", "n3")` causes `propose("n1", "cmd")` to raise `QuorumUnavailableError`; `heal("n1", "n2")` restores majority quorum.
6. **Atomic batch proposal & coordinated quorum replication**: Calling `propose_batch("n1", ["c1", ""])` raises `InvalidProposalError` with zero entries appended; `propose_batch("n1", ["c1", "c2"])` appends 2 contiguous entries, `replicate_to_quorum("n1")` synchronizes reachable followers and advances `commit_index`, and `transfer_leadership("n1", "n2")` raises `QuorumUnavailableError` while leaving `n1` as `LEADER` if `n2` is partitioned.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:16Z
LAST_CHANGED: 2026-11-18T05:22:16Z
CHANGE: new file
-->

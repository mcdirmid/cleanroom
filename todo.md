# Deferred Tasks (TODO)

## `raft_lite` Benchmark Spec & Observability Improvements
*(Deferred until in-flight cross-testing benchmarks complete.)*

- [x] Expand `@test_only` observability in `benchmarks/parts/raft_lite/low/raft_lite.pyi`:
  - `get_last_included_term(node_id)`
  - `get_voted_for(node_id)`
  - `get_log_entry(node_id, index) -> Optional[LogEntry]`
- [x] Clarify under-specified edge cases in `raft_lite.pyi` / `raft_lite_impl.pyi`:
  - **Snapshot boundary conflicts**: Explicitly state that `replicate_to_quorum` halts and does not count a follower as synced when its snapshot boundary term conflicts, and specify whether `transfer_leadership` force-adopts the source's boundary term or raises an error.
  - **`append_entries` `last_new_index` / `match_index`**: Define `last_new_index` and `match_index` when `entries=()` and `prev_log_index <= last_included_index`.
  - **`commit.figure8_majority` for compacted followers**: Explicitly state whether a follower with `last_included_index >= candidate_index` counts as a holder.
  - **Degenerate `partition(a, a)`**: Explicitly state whether self-partition is a no-op or raises an error.

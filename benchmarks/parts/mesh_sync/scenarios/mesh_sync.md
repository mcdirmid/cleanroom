# Concrete scenarios for mesh_sync interface

1. **Causal barrier buffering & out-of-order draining**: Register `r1` and `r2`. `r1` performs `put("r1", "k1", "v1")` (seq 1) then `put("r1", "k2", "v2")` (seq 2). Delivering seq 2 to `r2` first returns `BUFFERED` (`pending_delta_count("r2") == 1`, `get("r2", "k2") is None`); delivering seq 1 then returns `APPLIED` and drains seq 2 (`pending_delta_count("r2") == 0`, `get("r2", "k1") == "v1"`, `get("r2", "k2") == "v2"`), yielding matching `merkle_root`.
2. **Atomic batch mutation rollback**: Calling `apply_batch("r1", [BatchMutation("a", "1"), BatchMutation("", "2")])` raises `InvalidKeyError` and leaves `get("r1", "a") is None`, `causal_seq("r1", "r1")` unchanged, and `merkle_root("r1")` unchanged.
3. **Tombstone GC & no zombie resurrection**: `r1` puts `"k"` and deletes `"k"`, syncs to `r2`, and compacts tombstones at watermark `[("r1", seq)]` (`tombstone_count("r1") == 0`). Re-delivering the earlier `put` delta to `r1` returns `IGNORED` and keeps `get("r1", "k") is None`.
4. **Concurrent conflict convergence**: Partitioned `r1` and `r2` concurrently `put` different values for `"shared"`; after `sync_pair("r1", "r2")` and `sync_pair("r2", "r1")`, both replicas converge to the same value and identical `merkle_root`.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T01:54:33Z
LAST_CHANGED: 2026-11-19T01:54:33Z
CHANGE: new file
-->

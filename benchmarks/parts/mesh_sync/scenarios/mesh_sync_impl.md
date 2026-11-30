# Concrete scenarios for mesh_sync_impl implementation

1. **Multi-hop causal barrier & Merkle sync convergence**: Register `r1`, `r2`, `r3`. `r1` applies an atomic batch, `r2` receives only the second delta (`BUFFERED`), `sync_pair("r1", "r2")` supplies the missing causal dependency so the barrier drains and `merkle_root("r1") == merkle_root("r2")`, and `sync_pair("r2", "r3")` propagates full convergence to `r3`.
2. **Watermark bounds & non-resurrection**: `compact_tombstones` raises `InvalidWatermarkError` on negative counts, regressing counts, or counts exceeding `causal_seq`; valid compaction prunes dominated tombstones while blocking stale delta resurrection.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T01:54:33Z
LAST_CHANGED: 2026-11-19T01:54:33Z
CHANGE: new file
-->

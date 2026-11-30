# Concrete scenarios for reactive_dag_impl

1. **Early cutoff & diamond glitch-freedom**: Verify `ReactiveGraphImpl` evaluates diamond ancestors before `d`, skips `d` when upstream recomputes to equal value, and rejects cycles atomically.
2. **Batch commit and rollback**: Verify `rollback_batch` reverts inputs, definitions, and cached state while `commit_batch` applies queued updates.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T07:32:25Z
LAST_CHANGED: 2026-11-17T07:32:25Z
CHANGE: new file
-->

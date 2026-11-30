# Concrete scenarios for reactive_dag interface

1. **Early-cutoff memoization**: Input `x=2`, derived `abs_diff` (`compute` returns `0` for `x=2` and `x=-2`), downstream `d` depends on `abs_diff`. Evaluate `d` (counts: `abs_diff=1, d=1`), set `x=-2`, evaluate `d`: `abs_diff` recomputes (`count=2`, still `0`), and `d` is NOT re-executed (`count=1`).
2. **Glitch-free diamond**: `a -> b`, `a -> c`, `(b, c) -> d`. Evaluate `d`, update `a`, evaluate `d`: `d` executes once more (total `2`), never observing mismatched generations of `b` and `c`.
3. **Batch rollback**: `set_input("x", 1)`, `begin_batch()`, `set_input("x", 99)`, `rollback_batch()`, `evaluate` observes `x=1`.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T07:32:25Z
LAST_CHANGED: 2026-11-17T07:32:25Z
CHANGE: new file
-->

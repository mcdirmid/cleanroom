# Concrete scenarios for mvcc_ssi interface

1. **Snapshot isolation & read-your-own-writes**: T1 begins, T2 begins, T2 writes `k="v2"` and commits; T1 reads `k` and still observes prior value; T1 writes `k="v1"` and reads `k` returning `"v1"`, then writes `k=None` and reads `k` returning `None`.
2. **First-committer-wins**: T1 and T2 both begin; T1 writes `x="1"` and commits; T2 writes `x="2"` and calls `commit`, raising `WriteConflictException` without publishing `x="2"` (`x` remains `"1"`), after which T2 can call `abort(T2)` cleanly.
3. **SSI write skew**: T1 and T2 both begin on `(a="0", b="0")`; T1 reads `a` and writes `b="1"`; T2 reads `b` and writes `a="2"`; T1 commits successfully; T2 calls `commit` and raises `SerializationException` without publishing `a="2"` (`a` remains `"0"`), after which T2 can call `abort(T2)` cleanly.
4. **Safe GC**: While T1 holds an older `snapshot_ts`, committed updates advance; `gc(watermark)` preserves the version visible to T1 and the latest version `<= watermark`.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T07:32:25Z
LAST_CHANGED: 2026-11-17T07:32:25Z
CHANGE: new file
-->

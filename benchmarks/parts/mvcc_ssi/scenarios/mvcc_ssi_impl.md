# Concrete scenarios for mvcc_ssi_impl

1. **Write-skew serialization rejection**: Verify `TransactionManagerImpl` detects disjoint read-write antidependency cycle (`T1: read(a), write(b)` vs `T2: read(b), write(a)`), raises `SerializationException` on second commit without publishing `a`, leaves `a` unchanged, and allows subsequent `abort(T2)`.
2. **Tombstone deletion & GC**: Verify `write(tx, k, None)` hides committed prior value, commits as `None` tombstone, and `gc` retains visibility for active snapshots.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T07:32:25Z
LAST_CHANGED: 2026-11-17T07:32:25Z
CHANGE: new file
-->

# mvcc_ssi

The `mvcc_ssi` component realizes a Multi-Version Concurrency Control (MVCC) and Serializable Snapshot Isolation (SSI) key-value transaction manager.

## Capabilities

- **Multi-Version Snapshot Reads & Read-Your-Own-Writes**: Snapshot-isolated reads, buffered writes, and delete tombstones without dirty or non-repeatable reads.
- **First-Committer-Wins & SSI Write-Skew Detection**: Conflict detection on write-write conflicts (`WriteConflictError`) and two-edge `rw`-antidependency cycles (`SerializationError`).
- **Safe Garbage Collection**: Watermark-based version pruning that preserves all versions visible to active transactions or required at the watermark.

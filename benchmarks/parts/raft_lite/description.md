# raft_lite

The `raft_lite` benchmark realizes a deterministic single-process Raft-Lite consensus cluster with integrated network partition simulation for evaluating high-complexity consensus synthesis, safety invariants, and adversarial fault-injection testing.

## Architecture

The benchmark contains one interface component and one concrete implementation component:

1. **`raft_lite`**: Defines the client-facing `RaftCluster` protocol, `NodeRole` enumeration, `LogEntry` / `VoteResult` / `AppendResult` records, and consensus errors (`RaftError`, `UnknownClusterNodeError`, `DuplicateClusterNodeError`, `NotLeaderError`, `InvalidCompactionError`, `QuorumUnavailableError`), including symmetric `partition`/`heal` fault injection.
2. **`raft_lite_impl`**: Realizes `RaftCluster` in memory with internal RPC message queuing, symmetric partition tracking, term monotonicity, leader election up-to-dateness, Log Matching, Figure 8 commit advancement, and snapshot log compaction.

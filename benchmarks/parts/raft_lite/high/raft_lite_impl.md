# raft_lite_impl implementation component

implements: raft_lite

## Purpose

The raft_lite_impl implementation component realizes the deterministic Raft-Lite consensus cluster and symmetric network partition simulator in memory.

Ensuring safety across partitions and leader transitions requires maintaining per-node persistent and volatile Raft state alongside symmetric network partition tracking, quorum reachability evaluation, Log Matching suffix truncation, current-term majority commit advancement, and snapshot compaction.

**Out of scope:** Physical disk persistence, wall-clock election timers, and raw network socket I/O; these are handled by other components.

## Types and Behavior

A system's *RaftClusterImpl* singleton realizes RaftCluster by maintaining per-node Raft state (role, current term, voted-for candidate, log entry sequence, commit index, last applied index, snapshot last included index and term, and leader peer next-index and match-index tracking) together with symmetric partition pairs.

When starting an election, RaftClusterImpl evaluates reachable non-partitioned peers, promotes the candidate to leader upon receiving a majority of votes, and initializes per-peer next and match indices. When proposing commands or command batches, RaftClusterImpl checks majority reachability across non-partitioned peers and validates all commands before appending any entry, raising QuorumUnavailableError or InvalidProposalError with zero partial log mutations on failure.

When replicating to quorum, RaftClusterImpl synchronizes non-partitioned followers using per-follower next-index backtracking on log conflicts, steps down if any reachable peer reports a higher term, and advances commit index when a majority holds a current-term entry. When transferring leadership, RaftClusterImpl verifies reachability and majority quorum for the target node before synchronizing its log and atomically handing off leadership in the next term, leaving the current leader and all logs unchanged on failure.

When advancing commits, RaftClusterImpl computes the highest index N above commit index that is replicated on a majority of cluster nodes and whose entry term equals the leader's current term, advancing commit index and last applied index accordingly. When handling append entries or compacting logs, RaftClusterImpl resolves prior log term checks against either the snapshot metadata boundary (when index equals last included index) or the retained log slice, truncating conflicting suffix entries before appending and rejecting compaction bounds outside the committed non-compacted range.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:17Z
LAST_CHANGED: 2026-11-18T05:22:15Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T05:22:17Z
-->

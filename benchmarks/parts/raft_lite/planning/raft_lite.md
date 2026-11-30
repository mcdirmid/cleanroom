# raft_lite interface component

## Intent

Distributed consensus requires strict term monotonicity, log up-to-dateness checks during elections, Log Matching on append entries, safe current-term majority commit advancement, and reproducible network partition simulation so committed entries are never lost. The raft_lite interface component defines abstract protocols, consensus state records, and error contracts for a unified single-process Raft-Lite cluster.

## Factored Contracts

### Typing

- A node role takes the form of follower, candidate, or leader.
- A log entry carries a term, a 1-based index, and a command string.
- A vote result carries a responder term and a vote granted boolean.
- An append result carries a responder term, a success boolean, and a match index.
- A raft error carries a diagnostic error message.
- An unknown cluster node error carries an error message and a node identifier.
- A duplicate cluster node error carries an error message and a node identifier.
- A not leader error carries an error message, a node identifier, and a node role.
- An invalid compaction error carries an error message, a node identifier, and a compaction index.
- An invalid proposal error carries an error message and a node identifier.
- A quorum unavailable error carries an error message and a node identifier.
- A raft cluster coordinates node registration, symmetric partitions, leader elections, vote handling, command proposals, log replication, commit advancement, and snapshot compaction.

### Contracts

- A raft cluster registers a new node initialized as follower in term zero with an empty log, raising duplicate cluster node error if already registered. [register_raft_node]
- A raft cluster installs or removes a symmetric network partition between two distinct registered nodes (treating self-partition as a no-op), raising unknown cluster node error if either node is unregistered. [manage_partitions]
- A raft cluster transitions a registered node to candidate, increments current term, votes for itself, and returns the new term on start election, raising unknown cluster node error if unregistered. [start_node_election]
- A raft cluster handles vote requests by enforcing term monotonicity, rejecting stale terms, and granting votes when unvoted in the term and the candidate log is at least as up-to-date as the receiver log, raising unknown cluster node error if either node is unregistered. [handle_vote_request]
- A raft cluster proposes a command on a leader by appending a new log entry in the current term, raising unknown cluster node error if unregistered, not leader error if non-leader, and quorum unavailable error when majority quorum is unreachable. [propose_command]
- A raft cluster atomically proposes a non-empty command batch on a leader, leaving the log unchanged when raising unknown cluster node error, not leader error, invalid proposal error, or quorum unavailable error. [propose_batch_atomic]
- A raft cluster replicates leader entries to reachable followers with conflict backtracking clamped at the snapshot boundary (halting on snapshot-boundary conflicts without counting them as synced), steps down on higher terms, and advances commit index on current-term majority, raising unknown cluster node error if unregistered and not leader error if non-leader. [replicate_to_quorum]
- A raft cluster atomically transfers leadership to a reachable target node with majority quorum in the next term (preserving commit index, discarding extra target suffixes, and reconciling snapshot boundaries), leaving leadership and logs unchanged on failure. [transfer_leadership_atomic]
- A raft cluster replicates entries by rejecting stale terms, stepping down on equal-or-higher terms, enforcing Log Matching against snapshot or retained prefix, skipping already-compacted entries, truncating conflicting suffixes, appending new entries, returning match index as last new index, and advancing commit index up to the minimum of leader commit and last new entry index, raising unknown cluster node error if either node is unregistered. [append_log_entries]
- A raft cluster advances leader commit index to the highest majority-replicated index (including followers compacted at or past that index) whose entry term equals current term, raising unknown cluster node error if unregistered and not leader error if non-leader. [advance_leader_commit]
- A raft cluster compacts committed log prefixes up to an index strictly above last included index and at or below commit index, raising unknown cluster node error if unregistered and invalid compaction error on out-of-bounds indices. [compact_committed_log]
- A raft cluster exposes test-only observability queries for node identifiers, partition status, role, term, vote, commit index, applied index, snapshot metadata, log tail, log entries, and quorum reachability. [observe_raft_state]

### Woven Contracts

- Partitions, elections, vote up-to-dateness, atomic batch proposals, coordinated quorum replication, atomic leadership transfer, Log Matching, current-term majority commit advancement, and snapshot compaction compose to preserve Term Monotonicity, Log Matching, Leader Completeness, and commit index bounds. [register_raft_node, manage_partitions, start_node_election, handle_vote_request, propose_command, propose_batch_atomic, replicate_to_quorum, transfer_leadership_atomic, append_log_entries, advance_leader_commit, compact_committed_log, observe_raft_state]

## Grounding

### Knowledge Provisions

- Unified Raft-Lite consensus cluster protocol, partition controls, data types, and consensus error contracts. [raft_lite_core_service]

### Knowledge Requirements

- Per-node Raft state storage, symmetric partition pair tracking, partition-aware quorum checks, and current-term majority replication tracking.
  - Deferred: Realized by concrete realization in raft_lite_impl.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:17Z
LAST_CHANGED: 2026-11-18T05:22:16Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T05:22:17Z
-->

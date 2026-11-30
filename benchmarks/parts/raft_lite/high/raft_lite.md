# raft_lite interface component

## Purpose

The raft_lite interface component defines the contract for a deterministic single-process Raft-Lite consensus cluster with symmetric network partition simulation.

Distributed consensus requires strict term monotonicity, log up-to-dateness checks during elections, Log Matching on append entries, safe current-term majority commit advancement, and reproducible partition injection so committed entries are never overwritten across leader changes. Defining a unified client-facing consensus interface eliminates internal transport plumbing while enabling stateless property-based verification of Raft safety invariants.

**Out of scope:** Physical disk persistence, wall-clock election timers, and raw network socket I/O; these are handled by other components.

## Types and Behavior

The component defines a *NodeRole* enumeration distinguishing *follower*, *candidate*, and *leader* roles. A *LogEntry* data type records an entry *term*, 1-based *index*, and *command* string. A *VoteResult* data type records responder *term* and *vote_granted* boolean. An *AppendResult* data type records responder *term*, *success* boolean, and *match_index* integer.

The component defines a *RaftError* base contract error with *UnknownClusterNodeError* for unregistered node identifiers, *DuplicateClusterNodeError* when registering an already-known node identifier, *NotLeaderError* when leader-only operations are invoked on a non-leader node, *InvalidCompactionError* when log compaction bounds violate snapshot or commit invariants, *InvalidProposalError* when a command batch is empty or contains an empty command, and *QuorumUnavailableError* when a leader lacks reachable majority quorum or a leadership transfer target is unreachable.

A system's *RaftCluster* singleton provides:

- Registering a cluster node via *register_node* initialized as follower in term zero with an empty log, raising duplicate cluster node error if already registered.

- Installing a symmetric network partition between two registered nodes via *partition* (ignoring self-partition when both identifiers are equal) and removing a partition via *heal*, raising unknown cluster node error if either node is unregistered.

- Starting an election via *start_election*, raising unknown cluster node error if unregistered, transitioning the node to candidate, incrementing its current term, voting for itself, and returning the new term.

- Handling a vote request via *handle_request_vote* with *term*, *candidate_id*, *last_log_index*, and *last_log_term*, raising unknown cluster node error if either node is unregistered, enforcing term monotonicity by stepping down on higher terms, rejecting stale terms, and granting a vote when the node has not voted for another candidate in the current term and the candidate log is at least as up-to-date as the receiver log.

- Proposing a command via *propose*, raising unknown cluster node error if unregistered, raising not leader error if the node is not leader, raising quorum unavailable error if the node lacks majority quorum, and otherwise appending a new log entry in the current term and returning it.

- Atomically proposing a command batch via *propose_batch*, raising unknown cluster node error if unregistered, raising not leader error if the node is not leader, raising invalid proposal error if the batch is empty or contains an empty command, raising quorum unavailable error if the node lacks majority quorum, leaving the log completely unchanged on any failure, and otherwise appending contiguous log entries in the current term and returning them.

- Replicating entries to reachable followers via *replicate_to_quorum*, raising unknown cluster node error if unregistered, raising not leader error if not leader, synchronizing non-partitioned follower logs with conflict backtracking clamped at the snapshot boundary (halting without counting a follower as synced if its snapshot boundary conflicts), stepping down on any higher-term response, advancing commit index when a majority holds a current-term entry while still leader, and returning the count of followers updated prior to any step-down.

- Atomically transferring leadership via *transfer_leadership* from *from_leader_id* to *target_node_id*, raising unknown cluster node error if either node is unregistered, raising not leader error if source is not leader, raising quorum unavailable error (identifying *target_node_id*) if partitioned or target lacks majority quorum while leaving current leadership and logs unchanged, and otherwise synchronizing the target log (preserving commit index, discarding extra target suffixes, and reconciling snapshot boundaries), demoting the source, promoting the target in the next term, and returning the new term.

- Replicating entries via *append_entries* with *term*, *leader_id*, *prev_log_index*, *prev_log_term*, *entries*, and *leader_commit*, raising unknown cluster node error if either node is unregistered, rejecting stale terms, stepping down to follower on equal-or-higher terms, enforcing Log Matching against snapshot or log prefix before skipping already-compacted entries, truncating conflicting suffixes, appending new entries, returning *match_index* equal to *last_new_index* (*entries[-1].index* if non-empty else *prev_log_index*), and advancing commit index up to the minimum of leader commit and *last_new_index*.

- Advancing the leader commit index via *advance_commit*, raising unknown cluster node error if unregistered, raising not leader error if not leader, and advancing commit index to the highest index replicated on a majority (including followers compacted at or past that index) whose entry term equals the current term.

- Compacting committed log prefixes via *compact_log* up to *up_to_index*, raising unknown cluster node error if unregistered, raising invalid compaction error if *up_to_index* is at or below the snapshot index or exceeds the commit index, and trimming entries through *up_to_index* while preserving snapshot index and term metadata.

- Exposing test-only observability queries *node_ids*, *is_partitioned*, *get_role*, *get_current_term*, *get_voted_for*, *get_commit_index*, *get_last_included_index*, *get_last_included_term*, *get_last_log_index*, *get_last_log_term*, *get_log_entry*, and *has_quorum*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T05:22:17Z
LAST_CHANGED: 2026-11-18T05:22:15Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T05:22:17Z
-->

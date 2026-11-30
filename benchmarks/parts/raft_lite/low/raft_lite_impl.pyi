"""Implementation specification for unified deterministic Raft-Lite consensus cluster."""

from __future__ import annotations

from typing import Optional, Sequence
from support.lib.framework import operation, override, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier
import raft_lite


@singleton_type("system")
class RaftClusterImpl(raft_lite.RaftCluster, Singleton[SystemTier]):
    """Concrete in-memory Raft-Lite consensus cluster with symmetric partition tracking.

    INVARIANTS:
    - Maintains per-node persistent/volatile Raft state (role, current_term, voted_for, log entries, commit_index, last_applied, snapshot last_included_index/term), leader match_index tracking, and symmetric partition pairs.

    GROUNDING:
    - Evaluates majority quorum for a cluster of N registered nodes as strictly greater than N // 2 reachable non-partitioned peers (including self).
    """

    @override
    @operation
    def register_node(self, node_id: str) -> None:
        """Registers a new node in the Raft-Lite cluster."""
        ...

    @override
    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition between node_a and node_b."""
        ...

    @override
    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b."""
        ...

    @override
    @operation
    def start_election(self, node_id: str) -> int:
        """Transitions node_id to CANDIDATE, increments term, queries reachable peers, and returns new term.

        GROUNDING:
        - Queries reachable non-partitioned peers via vote eligibility without adopting higher peer terms, and initializes leader match_index to last_log_index upon winning a majority.
        """
        ...

    @override
    @operation
    def handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> raft_lite.VoteResult:
        """Processes a RequestVote RPC enforcing term monotonicity and log up-to-dateness."""
        ...

    @override
    @operation
    def propose(self, node_id: str, command: str) -> raft_lite.LogEntry:
        """Appends a new command entry to the leader's log in the current term.

        GROUNDING:
        - Updates the leader's own match_index for node_id to the appended entry's index.
        """
        ...

    @override
    @operation
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[raft_lite.LogEntry]:
        """Atomically proposes a non-empty sequence of commands on leader node_id.

        GROUNDING:
        - Validates registration, leader role, command non-emptiness, and majority quorum prior to appending any entry so failures leave the log unchanged.
        """
        ...

    @override
    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates leader_id's log to all reachable followers and advances commit_index.

        GROUNDING:
        - Maintains per-follower next_index and match_index to backtrack on Log Matching conflicts, steps down if a reachable peer reports a higher term, and advances commit_index when a majority holds a current-term entry while still leader.
        """
        ...

    @override
    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        """Atomically transfers leadership from from_leader_id to target_node_id.

        GROUNDING:
        - Verifies both nodes registered, from_leader_id is LEADER, target_node_id is reachable and has majority quorum prior to synchronizing target_node_id's log and advancing leadership into current_term + 1.
        """
        ...

    @override
    @operation
    def append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[raft_lite.LogEntry],
        leader_commit: int,
    ) -> raft_lite.AppendResult:
        """Processes an AppendEntries RPC enforcing Log Matching and suffix truncation.

        GROUNDING:
        - Resolves prev_log_index/prev_log_term against the snapshot boundary (last_included_index, last_included_term) when prev_log_index == last_included_index, updates leader match_index for node_id on success, and advances last_applied up to commit_index.
        """
        ...

    @override
    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances leader commit_index using the current-term majority replication rule."""
        ...

    @override
    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts committed log prefix up to up_to_index into snapshot metadata."""
        ...

    @override
    @test_only
    @operation
    def node_ids(self) -> Sequence[str]:
        """Returns all registered cluster node identifiers in sorted order."""
        ...

    @override
    @test_only
    @operation
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Returns True iff an active partition exists between node_a and node_b."""
        ...

    @override
    @test_only
    @operation
    def get_role(self, node_id: str) -> raft_lite.NodeRole:
        """Returns the current NodeRole of node_id."""
        ...

    @override
    @test_only
    @operation
    def get_current_term(self, node_id: str) -> int:
        """Returns the current_term of node_id."""
        ...

    @override
    @test_only
    @operation
    def get_commit_index(self, node_id: str) -> int:
        """Returns commit_index of node_id."""
        ...

    @override
    @test_only
    @operation
    def get_voted_for(self, node_id: str) -> Optional[str]:
        """Returns voted_for of node_id."""
        ...

    @override
    @test_only
    @operation
    def get_last_included_index(self, node_id: str) -> int:
        """Returns snapshot last_included_index of node_id."""
        ...

    @override
    @test_only
    @operation
    def get_last_included_term(self, node_id: str) -> int:
        """Returns snapshot last_included_term of node_id."""
        ...

    @override
    @test_only
    @operation
    def get_last_log_index(self, node_id: str) -> int:
        """Returns the highest log index of node_id."""
        ...

    @override
    @test_only
    @operation
    def get_last_log_term(self, node_id: str) -> int:
        """Returns the term of the last log entry of node_id."""
        ...

    @override
    @test_only
    @operation
    def get_log_entry(self, node_id: str, index: int) -> Optional[raft_lite.LogEntry]:
        """Returns the retained LogEntry at 1-based index of node_id, or None if compacted/absent."""
        ...

    @override
    @test_only
    @operation
    def has_quorum(self, node_id: str) -> bool:
        """Returns True iff node_id can reach a majority quorum of registered cluster nodes."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T05:22:17Z
# LAST_CHANGED: 2026-11-18T05:22:16Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-18T05:22:17Z
# --- END AUTOFAB METADATA ---

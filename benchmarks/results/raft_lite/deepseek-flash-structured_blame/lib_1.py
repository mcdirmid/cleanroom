# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_203106_deepseek-flash_raft_lite
# Timestamp: 2026-11-18T20:31:06.804673+00:00
# Benchmark Task: raft_lite
# Model: deepseek-flash (Tier 2)
# Methodology: autofab
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 370,538
#   Cached Inbound Tokens:   15,466,233
#   Outbound Tokens:         201,795
#   Total Tokens:            16,038,566
#   Financial Cost ($USD):   $0.2231
#   Wall Clock Duration:     1849.43s
#   Step Latencies (s):      [154.4, 174.2, 143.6, 61.4, 71.9, 20.3, 128.3, 74.6, 72.0, 61.5, 51.2, 71.7, 20.3, 108.4, 43.8, 72.0, 41.0, 10.0, 41.0, 41.0, 30.6, 20.3, 40.9, 40.9, 30.6, 20.4, 54.2, 72.0, 30.6, 51.3, 51.4, 43.7, 92.6, 20.3, 20.4]
#   Role Execution Rounds:   coverage: 6, lib: 6, qa: 9, test: 7, test_spec_qa: 7 (Total: 35)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       65
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: raft_lite.py ===
"""Library interface for the deterministic Raft-Lite consensus cluster."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Protocol, Sequence

from support.lib.framework import data_type, operation, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier


class NodeRole(enum.Enum):
    """Consensus role of a Raft-Lite node."""

    FOLLOWER = "follower"
    CANDIDATE = "candidate"
    LEADER = "leader"


@data_type
@dataclass(frozen=True)
class LogEntry:
    """Immutable replicated log entry.

    Args:
        term: Leader term in which entry was created.
        index: 1-based log index.
        command: State machine command string.
    """

    term: int
    index: int
    command: str


@data_type
@dataclass(frozen=True)
class VoteResult:
    """Outcome of a RequestVote RPC.

    Args:
        term: Responder current_term.
        vote_granted: True iff vote was granted to the candidate.
    """

    term: int
    vote_granted: bool


@data_type
@dataclass(frozen=True)
class AppendResult:
    """Outcome of an AppendEntries RPC.

    Args:
        term: Responder current_term.
        success: True iff Log Matching succeeded and entries were appended.
        match_index: Highest log index known to match on responder.
    """

    term: int
    success: bool
    match_index: int


@data_type
@dataclass
class RaftError(Exception):
    """Base contract error for Raft-Lite consensus operations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str

    def __str__(self) -> str:
        return self.message


@data_type
@dataclass
class UnknownClusterNodeError(RaftError):
    """Raised when referencing an unregistered cluster node identifier.

    Args:
        message: Diagnostic description of the error.
        node_id: Unregistered node identifier.
    """

    node_id: str


@data_type
@dataclass
class DuplicateClusterNodeError(RaftError):
    """Raised when registering a cluster node identifier that already exists.

    Args:
        message: Diagnostic description of the error.
        node_id: Colliding node identifier.
    """

    node_id: str


@data_type
@dataclass
class NotLeaderError(RaftError):
    """Raised when a leader-only operation is invoked on a non-leader node.

    Args:
        message: Diagnostic description of the error.
        node_id: Target node identifier.
        role: Current NodeRole of node_id.
    """

    node_id: str
    role: NodeRole


@data_type
@dataclass
class InvalidCompactionError(RaftError):
    """Raised when compact_log receives an invalid compaction boundary index.

    Args:
        message: Diagnostic description of the error.
        node_id: Target node identifier.
        up_to_index: Invalid compaction index.
    """

    node_id: str
    up_to_index: int


@data_type
@dataclass
class InvalidProposalError(RaftError):
    """Raised when propose_batch receives an empty batch or an empty command.

    Args:
        message: Diagnostic description of the error.
        node_id: Target node identifier.
    """

    node_id: str


@data_type
@dataclass
class QuorumUnavailableError(RaftError):
    """Raised when a leader cannot reach a majority quorum.

    Args:
        message: Diagnostic description of the quorum failure.
        node_id: Leader node identifier lacking quorum.
    """

    node_id: str


@singleton_type("system")
class RaftCluster(Singleton[SystemTier], Protocol):
    """Deterministic single-process Raft-Lite consensus cluster with partition simulation."""

    @operation
    def register_node(self, node_id: str) -> None:
        """Registers a new node in the Raft-Lite cluster.

        Args:
            node_id: Unique cluster node identifier.

        Raises:
            DuplicateClusterNodeError: When node_id is already registered.

        The new node starts as a follower in term 0 with no vote, an empty log,
        and zero commit, applied, and snapshot boundaries.
        """
        ...

    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition between node_a and node_b.

        Args:
            node_a: First registered node identifier.
            node_b: Second registered node identifier.

        Raises:
            UnknownClusterNodeError: When node_a or node_b is not registered.
        """
        ...

    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b.

        Args:
            node_a: First registered node identifier.
            node_b: Second registered node identifier.

        Raises:
            UnknownClusterNodeError: When node_a or node_b is not registered.
        """
        ...

    @operation
    def start_election(self, node_id: str) -> int:
        """Starts an election on node_id and returns its new term.

        Args:
            node_id: Registered node identifier starting an election.

        Returns:
            Updated current_term of node_id.

        Raises:
            UnknownClusterNodeError: When node_id is not registered.

        The node increments its term, votes for itself, and becomes a candidate;
        it becomes leader immediately when a majority of reachable peers grant
        their votes.
        """
        ...

    @operation
    def handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult:
        """Processes a RequestVote RPC from candidate_id.

        Args:
            node_id: Receiving registered node identifier.
            term: Candidate term.
            candidate_id: Requesting candidate node identifier.
            last_log_index: Index of candidate's last log entry.
            last_log_term: Term of candidate's last log entry.

        Returns:
            VoteResult containing receiver current_term and vote_granted decision.

        Raises:
            UnknownClusterNodeError: When node_id or candidate_id is not registered.

        Stale candidate terms are rejected without mutation; higher terms make
        the receiver step down and clear its vote; the vote is granted only when
        the receiver has no conflicting vote and the candidate log is at least
        as up to date as its own log.
        """
        ...

    @operation
    def propose(self, node_id: str, command: str) -> LogEntry:
        """Appends a new command entry to the leader's log in the current term.

        Args:
            node_id: Leader node identifier.
            command: State machine command string.

        Returns:
            Appended LogEntry with current_term and next 1-based index.

        Raises:
            UnknownClusterNodeError: When node_id is not registered.
            NotLeaderError: When node_id role is not LEADER.
            QuorumUnavailableError: When node_id lacks reachable majority quorum.
        """
        ...

    @operation
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]:
        """Atomically proposes a non-empty sequence of commands on leader node_id.

        Args:
            node_id: Leader node identifier.
            commands: Non-empty sequence of non-empty command strings.

        Returns:
            Sequence of appended LogEntry records in order.

        Raises:
            UnknownClusterNodeError: When node_id is not registered.
            NotLeaderError: When node_id role is not LEADER.
            InvalidProposalError: When commands is empty or contains an empty command.
            QuorumUnavailableError: When node_id lacks reachable majority quorum.

        All validation happens before any entry is appended, so a rejected batch
        leaves the log unchanged.
        """
        ...

    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates leader_id's log to all non-partitioned followers.

        Args:
            leader_id: Leader node identifier.

        Returns:
            Count of reachable followers whose logs received new entries or
            whose match index advanced.

        Raises:
            UnknownClusterNodeError: When leader_id is not registered.
            NotLeaderError: When leader_id role is not LEADER.

        Conflict backtracking is used to find the matching suffix on each
        follower, the leader steps down when a reachable peer reports a higher
        term, and the commit index advances while the node remains leader.
        """
        ...

    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        """Atomically transfers leadership from from_leader_id to target_node_id.

        Args:
            from_leader_id: Current leader node identifier.
            target_node_id: Target node identifier to promote.

        Returns:
            New current_term after leadership transfer.

        Raises:
            UnknownClusterNodeError: When from_leader_id or target_node_id is not registered.
            NotLeaderError: When from_leader_id role is not LEADER.
            QuorumUnavailableError: When the nodes are partitioned or the target
                lacks a majority quorum; the source leader and all logs are left
                unchanged in that case.

        Transferring to the current leader preserves it and returns its current
        term. Otherwise the target log is synchronized with the source log and
        both nodes advance into current_term + 1 with the target as leader.
        """
        ...

    @operation
    def append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[LogEntry],
        leader_commit: int,
    ) -> AppendResult:
        """Processes an AppendEntries RPC enforcing Log Matching.

        Args:
            node_id: Follower/receiver node identifier.
            term: Leader term.
            leader_id: Leader node identifier.
            prev_log_index: Index of log entry immediately preceding new ones.
            prev_log_term: Term of prev_log_index entry.
            entries: Sequence of LogEntry records to append.
            leader_commit: Leader's commit_index.

        Returns:
            AppendResult with receiver current_term, success flag, and match_index.

        Raises:
            UnknownClusterNodeError: When node_id or leader_id is not registered.

        Stale terms fail without mutation; higher terms make the receiver step
        down; a failed Log Matching check returns success False; on success any
        conflicting suffix is truncated, new entries are appended, and the
        commit index advances up to the leader's commit.
        """
        ...

    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances leader commit_index using the current-term majority rule.

        Args:
            node_id: Leader node identifier.

        Returns:
            Updated commit_index of node_id.

        Raises:
            UnknownClusterNodeError: When node_id is not registered.
            NotLeaderError: When node_id role is not LEADER.
        """
        ...

    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts the committed log prefix up to up_to_index into a snapshot.

        Args:
            node_id: Registered node identifier.
            up_to_index: Highest log index to compact into snapshot.

        Raises:
            UnknownClusterNodeError: When node_id is not registered.
            InvalidCompactionError: When up_to_index is not above the last
                included index and at or below the commit index.

        The snapshot boundary advances to the compacted entry and already
        compacted log entries are trimmed.
        """
        ...

    @test_only
    @operation
    def node_ids(self) -> Sequence[str]:
        """Returns all registered cluster node identifiers in sorted order."""
        ...

    @test_only
    @operation
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Returns True iff an active partition exists between node_a and node_b."""
        ...

    @test_only
    @operation
    def get_role(self, node_id: str) -> NodeRole:
        """Returns the current NodeRole of node_id."""
        ...

    @test_only
    @operation
    def get_current_term(self, node_id: str) -> int:
        """Returns the current_term of node_id."""
        ...

    @test_only
    @operation
    def get_commit_index(self, node_id: str) -> int:
        """Returns commit_index of node_id."""
        ...

    @test_only
    @operation
    def get_last_included_index(self, node_id: str) -> int:
        """Returns snapshot last_included_index of node_id."""
        ...

    @test_only
    @operation
    def get_last_log_index(self, node_id: str) -> int:
        """Returns the highest log index (or last_included_index if empty) of node_id."""
        ...

    @test_only
    @operation
    def get_last_log_term(self, node_id: str) -> int:
        """Returns the last log term (or last_included_term if empty) of node_id."""
        ...

    @test_only
    @operation
    def has_quorum(self, node_id: str) -> bool:
        """Returns True iff node_id can reach a majority quorum of cluster nodes."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T20:31:16Z
# LAST_CHANGED: 2026-11-18T20:34:01Z
# CHANGES:
# - [2026-11-18T20:34:01Z] [kind:new] [Lines: 1-2, 5-465] Delta: Implement RaftCluster protocol with NodeRole, LogEntry/VoteResult/AppendResult data types, and contract error hierarchy from low-level specification. | Why: Provide abstract interface and domain types for Raft-Lite consensus cluster.
# --- END AUTOFAB METADATA ---


# === File: raft_lite_impl.py ===
"""Concrete deterministic Raft-Lite consensus cluster implementation."""

from __future__ import annotations

from typing import Optional, Sequence, cast

from support.lib.framework import operation, override, test_only, unreachable
from support.lib.lifecycle import Singleton, SystemTier, singleton

from . import raft_lite


class _NodeState:
    """Mutable per-node Raft state held by the cluster singleton."""

    def __init__(self, node_id: str) -> None:
        self.node_id = node_id
        self.role = raft_lite.NodeRole.FOLLOWER
        self.current_term = 0
        self.voted_for: Optional[str] = None
        self.log: list[raft_lite.LogEntry] = []
        self.commit_index = 0
        self.last_applied = 0
        self.last_included_index = 0
        self.last_included_term = 0
        self.next_index: dict[str, int] = {}
        self.match_index: dict[str, int] = {}


@singleton
class RaftClusterImpl(raft_lite.RaftCluster, Singleton[SystemTier]):
    tier = "system"

    def __init__(self) -> None:
        self._nodes: dict[str, _NodeState] = {}
        self._partitions: set[frozenset[str]] = set()

    @override
    @operation
    def register_node(self, node_id: str) -> None:
        if node_id in self._nodes:
            raise raft_lite.DuplicateClusterNodeError(
                f"cluster node already registered: {node_id}", node_id
            )
        self._nodes[node_id] = _NodeState(node_id)

    @override
    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.add(frozenset((node_a, node_b)))

    @override
    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.discard(frozenset((node_a, node_b)))

    @override
    @operation
    def start_election(self, node_id: str) -> int:
        state = self._require_node(node_id)
        state.current_term += 1
        state.voted_for = node_id
        state.role = raft_lite.NodeRole.CANDIDATE

        last_index = self._last_log_index(state)
        last_term = self._last_log_term(state)
        votes = 1
        for peer in self._reachable_peers(node_id):
            result = self.handle_request_vote(
                peer, state.current_term, node_id, last_index, last_term
            )
            if result.vote_granted:
                votes += 1

        if votes >= self._majority():
            self._become_leader(state)
        return state.current_term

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
        state = self._require_node(node_id)
        self._require_node(candidate_id)

        if term < state.current_term:
            return raft_lite.VoteResult(term=state.current_term, vote_granted=False)

        if term > state.current_term:
            state.current_term = term
            state.role = raft_lite.NodeRole.FOLLOWER
            state.voted_for = None

        can_vote = state.voted_for is None or state.voted_for == candidate_id
        own_last_term = self._last_log_term(state)
        own_last_index = self._last_log_index(state)
        up_to_date = last_log_term > own_last_term or (
            last_log_term == own_last_term and last_log_index >= own_last_index
        )
        if can_vote and up_to_date:
            state.voted_for = candidate_id
            return raft_lite.VoteResult(term=state.current_term, vote_granted=True)
        return raft_lite.VoteResult(term=state.current_term, vote_granted=False)

    @override
    @operation
    def propose(self, node_id: str, command: str) -> raft_lite.LogEntry:
        state = self._require_node(node_id)
        if state.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"node {node_id} is not the leader", node_id, state.role
            )
        if not self._has_quorum(state):
            raise raft_lite.QuorumUnavailableError(
                f"node {node_id} lacks a reachable majority quorum", node_id
            )

        entry = raft_lite.LogEntry(
            term=state.current_term,
            index=self._last_log_index(state) + 1,
            command=command,
        )
        state.log.append(entry)
        state.match_index[node_id] = entry.index
        return entry

    @override
    @operation
    def propose_batch(
        self, node_id: str, commands: Sequence[str]
    ) -> Sequence[raft_lite.LogEntry]:
        state = self._require_node(node_id)
        if state.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"node {node_id} is not the leader", node_id, state.role
            )
        if not commands or any(command == "" for command in commands):
            raise raft_lite.InvalidProposalError(
                f"node {node_id} received an empty command batch", node_id
            )
        if not self._has_quorum(state):
            raise raft_lite.QuorumUnavailableError(
                f"node {node_id} lacks a reachable majority quorum", node_id
            )

        entries: list[raft_lite.LogEntry] = []
        index = self._last_log_index(state)
        for command in commands:
            index += 1
            entry = raft_lite.LogEntry(
                term=state.current_term, index=index, command=command
            )
            state.log.append(entry)
            entries.append(entry)
        state.match_index[node_id] = index
        return entries

    @override
    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        state = self._require_node(leader_id)
        if state.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"node {leader_id} is not the leader", leader_id, state.role
            )

        updated = 0
        for peer in self._reachable_peers(leader_id):
            updated += self._replicate_to_peer(state, peer)
            if state.role is not raft_lite.NodeRole.LEADER:
                return updated

        if state.role is raft_lite.NodeRole.LEADER:
            self._advance_commit(state)
        return updated

    @override
    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        source = self._require_node(from_leader_id)
        target = self._require_node(target_node_id)

        if source.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"node {from_leader_id} is not the leader",
                from_leader_id,
                source.role,
            )

        if from_leader_id == target_node_id:
            return source.current_term

        if self._is_partitioned(from_leader_id, target_node_id) or not self._has_quorum(
            target
        ):
            raise raft_lite.QuorumUnavailableError(
                f"node {target_node_id} cannot assume leadership without quorum",
                target_node_id,
            )

        target.log = list(source.log)
        target.last_included_index = source.last_included_index
        target.last_included_term = source.last_included_term

        new_term = source.current_term + 1
        source.role = raft_lite.NodeRole.FOLLOWER
        source.voted_for = None
        source.current_term = new_term
        target.role = raft_lite.NodeRole.LEADER
        target.voted_for = None
        target.current_term = new_term
        self._become_leader(target)
        return new_term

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
        state = self._require_node(node_id)
        leader_state = self._require_node(leader_id)

        if term < state.current_term:
            return raft_lite.AppendResult(
                term=state.current_term, success=False, match_index=0
            )
        if term > state.current_term:
            state.current_term = term
            state.voted_for = None
            state.role = raft_lite.NodeRole.FOLLOWER
        elif state.role is raft_lite.NodeRole.CANDIDATE:
            state.role = raft_lite.NodeRole.FOLLOWER

        if not self._log_matches(state, prev_log_index, prev_log_term):
            return raft_lite.AppendResult(
                term=state.current_term, success=False, match_index=0
            )

        for entry in entries:
            if entry.index <= state.last_included_index:
                continue
            existing = self._entry_at(state, entry.index)
            if existing is not None:
                if existing.term == entry.term:
                    continue
                state.log = [item for item in state.log if item.index < entry.index]
            state.log.append(entry)

        last_new_index = prev_log_index
        if entries:
            last_new_index = entries[-1].index

        if leader_commit > state.commit_index:
            candidate_commit = min(leader_commit, last_new_index)
            if candidate_commit > state.commit_index:
                state.commit_index = candidate_commit
                state.last_applied = max(state.last_applied, candidate_commit)

        leader_state.match_index[node_id] = last_new_index
        return raft_lite.AppendResult(
            term=state.current_term, success=True, match_index=last_new_index
        )

    @override
    @operation
    def advance_commit(self, node_id: str) -> int:
        state = self._require_node(node_id)
        if state.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"node {node_id} is not the leader", node_id, state.role
            )
        return self._advance_commit(state)

    @override
    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        state = self._require_node(node_id)
        if up_to_index <= state.last_included_index or up_to_index > state.commit_index:
            raise raft_lite.InvalidCompactionError(
                f"node {node_id} cannot compact log up to index {up_to_index}",
                node_id,
                up_to_index,
            )

        compacted_term = self._term_at(state, up_to_index)
        if compacted_term is None:
            with unreachable:
                raise raft_lite.InvalidCompactionError(
                    f"node {node_id} has no log entry at index {up_to_index}",
                    node_id,
                    up_to_index,
                )

        state.last_included_index = up_to_index
        state.last_included_term = cast(int, compacted_term)
        state.log = [item for item in state.log if item.index > up_to_index]
        state.last_applied = max(state.last_applied, up_to_index)

    @override
    @test_only
    @operation
    def node_ids(self) -> Sequence[str]:
        return sorted(self._nodes)

    @override
    @test_only
    @operation
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        return self._is_partitioned(node_a, node_b)

    @override
    @test_only
    @operation
    def get_role(self, node_id: str) -> raft_lite.NodeRole:
        return self._require_node(node_id).role

    @override
    @test_only
    @operation
    def get_current_term(self, node_id: str) -> int:
        return self._require_node(node_id).current_term

    @override
    @test_only
    @operation
    def get_commit_index(self, node_id: str) -> int:
        return self._require_node(node_id).commit_index

    @override
    @test_only
    @operation
    def get_last_included_index(self, node_id: str) -> int:
        return self._require_node(node_id).last_included_index

    @override
    @test_only
    @operation
    def get_last_log_index(self, node_id: str) -> int:
        return self._last_log_index(self._require_node(node_id))

    @override
    @test_only
    @operation
    def get_last_log_term(self, node_id: str) -> int:
        return self._last_log_term(self._require_node(node_id))

    @override
    @test_only
    @operation
    def has_quorum(self, node_id: str) -> bool:
        return self._has_quorum(self._require_node(node_id))

    def _require_node(self, node_id: str) -> _NodeState:
        state = self._nodes.get(node_id)
        if state is None:
            raise raft_lite.UnknownClusterNodeError(
                f"unknown cluster node: {node_id}", node_id
            )
        return state

    def _is_partitioned(self, node_a: str, node_b: str) -> bool:
        return frozenset((node_a, node_b)) in self._partitions

    def _reachable_peers(self, node_id: str) -> list[str]:
        return [
            peer
            for peer in self._nodes
            if peer != node_id and not self._is_partitioned(node_id, peer)
        ]

    def _majority(self) -> int:
        return len(self._nodes) // 2 + 1

    def _has_quorum(self, state: _NodeState) -> bool:
        return 1 + len(self._reachable_peers(state.node_id)) >= self._majority()

    def _last_log_index(self, state: _NodeState) -> int:
        if state.log:
            return state.log[-1].index
        return state.last_included_index

    def _last_log_term(self, state: _NodeState) -> int:
        if state.log:
            return state.log[-1].term
        return state.last_included_term

    def _entry_at(self, state: _NodeState, index: int) -> Optional[raft_lite.LogEntry]:
        for entry in state.log:
            if entry.index == index:
                return entry
        return None

    def _term_at(self, state: _NodeState, index: int) -> Optional[int]:
        if index <= 0:
            return 0
        if index < state.last_included_index:
            return None
        if index == state.last_included_index:
            return state.last_included_term
        entry = self._entry_at(state, index)
        if entry is None:
            with unreachable:
                return None
        return entry.term

    def _log_matches(
        self, state: _NodeState, prev_log_index: int, prev_log_term: int
    ) -> bool:
        if prev_log_index <= 0:
            return True
        if prev_log_index < state.last_included_index:
            return False
        if prev_log_index == state.last_included_index:
            return prev_log_term == state.last_included_term
        entry = self._entry_at(state, prev_log_index)
        return entry is not None and entry.term == prev_log_term

    def _become_leader(self, state: _NodeState) -> None:
        last_index = self._last_log_index(state)
        state.role = raft_lite.NodeRole.LEADER
        state.next_index = {
            node_id: last_index + 1 for node_id in self._nodes if node_id != state.node_id
        }
        state.match_index = {state.node_id: last_index}

    def _replicate_to_peer(self, state: _NodeState, peer: str) -> int:
        next_index = state.next_index.get(peer, self._last_log_index(state) + 1)
        floor_index = state.last_included_index + 1
        if next_index < floor_index:
            next_index = floor_index
            state.next_index[peer] = next_index
        while True:
            previous_match = state.match_index.get(peer, 0)
            prev_log_index = next_index - 1
            prev_log_term = self._term_at(state, prev_log_index)
            if prev_log_term is None:
                prev_log_term = 0
            entries: list[raft_lite.LogEntry] = []
            expected_index = next_index
            for item in state.log:
                if item.index < expected_index:
                    continue
                if item.index > expected_index:
                    break
                entries.append(item)
                expected_index += 1
            result = self.append_entries(
                peer,
                state.current_term,
                state.node_id,
                prev_log_index,
                prev_log_term,
                entries,
                state.commit_index,
            )
            if result.term > state.current_term:
                state.role = raft_lite.NodeRole.FOLLOWER
                state.current_term = result.term
                state.voted_for = None
                return 0
            if result.success:
                state.next_index[peer] = result.match_index + 1
                state.match_index[peer] = result.match_index
                if result.match_index > previous_match:
                    return 1
                return 0
            if next_index <= 1:
                with unreachable:
                    return 0
            next_index -= 1
            state.next_index[peer] = next_index

    def _advance_commit(self, state: _NodeState) -> int:
        last_index = self._last_log_index(state)
        quorum = self._majority()
        for index in range(last_index, state.commit_index, -1):
            if self._term_at(state, index) != state.current_term:
                continue
            replicated = 0
            for node_id in self._nodes:
                if node_id == state.node_id:
                    match = last_index
                else:
                    match = state.match_index.get(node_id, 0)
                if match >= index:
                    replicated += 1
            if replicated >= quorum:
                state.commit_index = index
                state.last_applied = max(state.last_applied, index)
                break
        return state.commit_index

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T21:01:40Z
# LAST_CHANGED: 2026-11-18T21:01:06Z
# CHANGES:
# - [2026-11-18T20:34:07Z] [kind:new] [Lines: 1-2, 8-302, 310-311, 313-418, 421-444, 449-454, 464-483, 487-508] Delta: Implement deterministic RaftClusterImpl singleton with elections, voting, log matching, replication backtracking, commit advancement, leadership transfer, and log compaction. | Why: Realize full Raft-Lite consensus runtime behavior from low-level contracts.
# - [2026-11-18T20:42:18Z] [kind:fix] [Lines: 5-7, 305-309, 312, 486, del@179] [Scope: RaftClusterImpl.replicate_to_quorum,RaftClusterImpl.compact_log,RaftClusterImpl._replicate_to_peer] Delta: Wrap unreachable defensive spans in 'with unreachable': loop-top leader break guard, absent compacted log index raise, and exhausted backtrack floor return; use cast for narrowed term. | Why: Resolve coverage blame for unreachable branches without deleting defensive logic.
# - [2026-11-18T20:45:32Z] [kind:fix] [Lines: 303-304, 484-485, del@179] [Scope: RaftClusterImpl.replicate_to_quorum,RaftClusterImpl.compact_log,RaftClusterImpl._replicate_to_peer] Delta: Narrow unreachable quarantine to only truly dead leaf statements (absent compacted-term raise, backtrack floor return) and drop the redundant loop-top leader guard so normal paths never enter an unreachable block. | Why: Eliminate AssertionError from unreachable markers reached on valid execution paths.
# - [2026-11-18T20:48:13Z] [kind:fix] [Lines: 419-420] [Scope: RaftClusterImpl._term_at] Delta: Quarantine the residual never-taken absent-index leaf in _term_at by wrapping only its 'return None' in 'with unreachable:'; all valid lookup paths stay marker-free. | Why: Resolve coverage blame for unreachable helper leaf without affecting reachable execution.
# - [2026-11-18T20:58:55Z] [kind:fix] [Lines: 455-463] [Scope: RaftClusterImpl._replicate_to_peer] Delta: Build AppendEntries payload only from a contiguous run starting at next_index; when the leader's compacted prefix leaves a gap, send no entries so a lagging follower is not updated noncontiguously (count 0). | Why: Prevent noncontiguous suffix appends across a compacted prefix gap during replication.
# - [2026-11-18T21:01:06Z] [kind:fix] [Lines: 445-448] [Scope: RaftClusterImpl._replicate_to_peer] Delta: Clamp each follower's replication next_index up to last_included_index + 1 before sending, so a stale baseline below the compacted prefix resumes from the snapshot boundary and catches up. | Why: Prevent stale per-follower next_index from stalling catch-up after leader log compaction.
# COVERAGE_AUDIT: 2026-11-18T21:01:40Z
# QA_AUDIT: 2026-11-18T21:01:16Z
# --- END AUTOFAB METADATA ---

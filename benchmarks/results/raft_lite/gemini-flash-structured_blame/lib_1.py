# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_210243_gemini-flash_raft_lite
# Timestamp: 2026-11-18T21:02:43.429687+00:00
# Benchmark Task: raft_lite
# Model: gemini-flash (Tier 3)
# Methodology: autofab
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 763,995
#   Cached Inbound Tokens:   6,471,260
#   Outbound Tokens:         143,413
#   Total Tokens:            7,378,668
#   Financial Cost ($USD):   $2.7069
#   Wall Clock Duration:     944.18s
#   Step Latencies (s):      []
#   Role Execution Rounds:   coverage: 3, lib: 2, qa: 4, test: 3, test_spec_qa: 3 (Total: 15)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       23
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: raft_lite.py ===
"""Low-level interface definitions for unified deterministic Raft-Lite consensus cluster."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Optional, Protocol, Sequence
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

    def __post_init__(self) -> None:
        super().__init__(self.message)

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

        Initializes node_id as FOLLOWER in term 0 with voted_for None, empty log,
        commit_index 0, last_applied 0, last_included_index 0, and last_included_term 0.
        Raises DuplicateClusterNodeError if node_id is already registered.
        """
        ...

    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition blocking communication between node_a and node_b.

        Raises UnknownClusterNodeError if node_a or node_b is not registered.
        """
        ...

    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b.

        Raises UnknownClusterNodeError if node_a or node_b is not registered.
        """
        ...

    @operation
    def start_election(self, node_id: str) -> int:
        """Transitions node_id to CANDIDATE, increments term, votes for self, and returns new term.

        Transitions role to LEADER if majority quorum immediately grants votes.
        Raises UnknownClusterNodeError if node_id is not registered.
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
        """Processes a RequestVote RPC enforcing term monotonicity and log up-to-dateness.

        Raises UnknownClusterNodeError if node_id or candidate_id is not registered.
        """
        ...

    @operation
    def propose(self, node_id: str, command: str) -> LogEntry:
        """Appends a new command entry to the leader's log in the current term.

        Raises UnknownClusterNodeError if node_id is not registered, NotLeaderError if not LEADER,
        and QuorumUnavailableError if node_id lacks reachable majority quorum.
        """
        ...

    @operation
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]:
        """Atomically proposes a non-empty sequence of commands on leader node_id.

        Raises UnknownClusterNodeError, NotLeaderError, InvalidProposalError, or QuorumUnavailableError
        leaving the log unchanged on failure.
        """
        ...

    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates leader_id's log to all non-partitioned followers and advances commit_index.

        Raises UnknownClusterNodeError if leader_id is not registered, or NotLeaderError if not LEADER.
        """
        ...

    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        """Atomically transfers leadership from from_leader_id to target_node_id.

        Raises UnknownClusterNodeError, NotLeaderError, or QuorumUnavailableError leaving
        leadership and logs unchanged on failure.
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
        """Processes an AppendEntries RPC enforcing Log Matching and suffix truncation.

        Raises UnknownClusterNodeError if node_id or leader_id is not registered.
        """
        ...

    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances leader commit_index using the current-term majority replication rule.

        Raises UnknownClusterNodeError if node_id is not registered, or NotLeaderError if not LEADER.
        """
        ...

    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts committed log prefix up to up_to_index into snapshot metadata.

        Raises UnknownClusterNodeError if node_id is not registered, or InvalidCompactionError
        when up_to_index is out of valid bounds.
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
        """Returns the highest log index (or last_included_index if log is empty) of node_id."""
        ...

    @test_only
    @operation
    def get_last_log_term(self, node_id: str) -> int:
        """Returns the term of the last log entry (or last_included_term if log is empty) of node_id."""
        ...

    @test_only
    @operation
    def has_quorum(self, node_id: str) -> bool:
        """Returns True iff node_id can reach a majority quorum of registered cluster nodes."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T21:03:24Z
# LAST_CHANGED: 2026-11-18T21:06:58Z
# CHANGES:
# - [2026-11-18T21:06:58Z] [kind:new] [Lines: 1-2, 5-341] Delta: Implement Raft-Lite interface protocols, data types, and exceptions | Why: Formalize low/raft_lite.pyi with non-frozen RaftError hierarchy
# --- END AUTOFAB METADATA ---


# === File: raft_lite_impl.py ===
"""Concrete in-memory Raft-Lite consensus cluster implementation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple
from support.lib.framework import operation, override, test_only, unreachable
from support.lib.lifecycle import Singleton, SystemTier, singleton
from . import raft_lite


@dataclass
class _NodeState:
    """Mutable per-node Raft consensus state."""

    role: raft_lite.NodeRole = raft_lite.NodeRole.FOLLOWER
    current_term: int = 0
    voted_for: Optional[str] = None
    log: List[raft_lite.LogEntry] = field(default_factory=list)
    commit_index: int = 0
    last_applied: int = 0
    last_included_index: int = 0
    last_included_term: int = 0
    next_index: Dict[str, int] = field(default_factory=dict)
    match_index: Dict[str, int] = field(default_factory=dict)


@singleton
class RaftClusterImpl(raft_lite.RaftCluster, Singleton[SystemTier]):
    """Concrete in-memory Raft-Lite consensus cluster with symmetric partition tracking."""

    tier = "system"

    def __init__(self) -> None:
        self._nodes: Dict[str, _NodeState] = {}
        self._partitions: Set[Tuple[str, str]] = set()

    def _require_node(self, node_id: str) -> _NodeState:
        """Returns state for registered node_id or raises UnknownClusterNodeError."""
        node = self._nodes.get(node_id)
        if node is None:
            raise raft_lite.UnknownClusterNodeError(
                message=f"Unknown cluster node: {node_id}",
                node_id=node_id,
            )
        return node

    def _partition_key(self, node_a: str, node_b: str) -> Tuple[str, str]:
        """Returns canonical sorted pair key for symmetric partition lookup."""
        return (node_a, node_b) if node_a <= node_b else (node_b, node_a)

    def _is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Returns True when distinct nodes node_a and node_b are partitioned."""
        if node_a == node_b:
            return False
        return self._partition_key(node_a, node_b) in self._partitions

    def _last_log_index(self, node: _NodeState) -> int:
        """Returns highest log index or snapshot last_included_index when log is empty."""
        if node.log:
            return node.log[-1].index
        return node.last_included_index

    def _last_log_term(self, node: _NodeState) -> int:
        """Returns term of last log entry or snapshot last_included_term when log is empty."""
        if node.log:
            return node.log[-1].term
        return node.last_included_term

    def _term_at(self, node: _NodeState, index: int) -> Optional[int]:
        """Returns term at index if present in snapshot boundary or active log, else None."""
        if index == 0:
            with unreachable:
                return 0
        if index == node.last_included_index:
            return node.last_included_term
        if index < node.last_included_index or index > self._last_log_index(node):
            return None
        offset = index - node.last_included_index - 1
        return node.log[offset].term

    def _init_leader_tracking(self, leader_id: str, leader: _NodeState) -> None:
        """Initializes leader next_index and match_index upon election or handoff."""
        last_idx = self._last_log_index(leader)
        leader.next_index = {peer_id: last_idx + 1 for peer_id in self._nodes}
        leader.match_index = {
            peer_id: (last_idx if peer_id == leader_id else 0)
            for peer_id in self._nodes
        }

    @override
    @operation
    def register_node(self, node_id: str) -> None:
        """Registers a new node in the Raft-Lite cluster."""
        if node_id in self._nodes:
            raise raft_lite.DuplicateClusterNodeError(
                message=f"Cluster node already registered: {node_id}",
                node_id=node_id,
            )
        self._nodes[node_id] = _NodeState()

    @override
    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition between node_a and node_b."""
        self._require_node(node_a)
        self._require_node(node_b)
        if node_a != node_b:
            self._partitions.add(self._partition_key(node_a, node_b))

    @override
    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b."""
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.discard(self._partition_key(node_a, node_b))

    @override
    @operation
    def start_election(self, node_id: str) -> int:
        """Transitions node_id to CANDIDATE, increments term, queries reachable peers, and returns new term."""
        node = self._require_node(node_id)
        node.current_term += 1
        node.role = raft_lite.NodeRole.CANDIDATE
        node.voted_for = node_id

        election_term = node.current_term
        own_last_index = self._last_log_index(node)
        own_last_term = self._last_log_term(node)
        votes = 1

        # Query reachable peers without adopting higher peer terms
        for peer_id in sorted(self._nodes):
            if peer_id == node_id or self._is_partitioned(node_id, peer_id):
                continue
            vote_result = self.handle_request_vote(
                peer_id,
                election_term,
                node_id,
                own_last_index,
                own_last_term,
            )
            if vote_result.vote_granted:
                votes += 1

        if votes > len(self._nodes) // 2:
            node.role = raft_lite.NodeRole.LEADER
            self._init_leader_tracking(node_id, node)

        return node.current_term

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
        node = self._require_node(node_id)
        self._require_node(candidate_id)

        if term < node.current_term:
            return raft_lite.VoteResult(term=node.current_term, vote_granted=False)

        if term > node.current_term:
            node.current_term = term
            node.role = raft_lite.NodeRole.FOLLOWER
            node.voted_for = None

        own_last_term = self._last_log_term(node)
        own_last_index = self._last_log_index(node)
        up_to_date = (last_log_term > own_last_term) or (
            last_log_term == own_last_term and last_log_index >= own_last_index
        )

        if (node.voted_for is None or node.voted_for == candidate_id) and up_to_date:
            node.voted_for = candidate_id
            return raft_lite.VoteResult(term=node.current_term, vote_granted=True)

        return raft_lite.VoteResult(term=node.current_term, vote_granted=False)

    @override
    @operation
    def propose(self, node_id: str, command: str) -> raft_lite.LogEntry:
        """Appends a new command entry to the leader's log in the current term."""
        node = self._require_node(node_id)
        if node.role != raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"Node {node_id} is not leader (role={node.role.value})",
                node_id=node_id,
                role=node.role,
            )
        if not self.has_quorum(node_id):
            raise raft_lite.QuorumUnavailableError(
                message=f"Leader {node_id} lacks reachable majority quorum",
                node_id=node_id,
            )

        entry = raft_lite.LogEntry(
            term=node.current_term,
            index=self._last_log_index(node) + 1,
            command=command,
        )
        node.log.append(entry)
        node.match_index[node_id] = entry.index
        node.next_index[node_id] = entry.index + 1
        return entry

    @override
    @operation
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[raft_lite.LogEntry]:
        """Atomically proposes a non-empty sequence of commands on leader node_id."""
        node = self._require_node(node_id)
        if node.role != raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"Node {node_id} is not leader (role={node.role.value})",
                node_id=node_id,
                role=node.role,
            )
        if not commands or any(cmd == "" for cmd in commands):
            raise raft_lite.InvalidProposalError(
                message=f"Proposal batch for node {node_id} must contain non-empty commands",
                node_id=node_id,
            )
        if not self.has_quorum(node_id):
            raise raft_lite.QuorumUnavailableError(
                message=f"Leader {node_id} lacks reachable majority quorum",
                node_id=node_id,
            )

        next_idx = self._last_log_index(node) + 1
        appended: List[raft_lite.LogEntry] = []
        for cmd in commands:
            entry = raft_lite.LogEntry(
                term=node.current_term,
                index=next_idx,
                command=cmd,
            )
            appended.append(entry)
            next_idx += 1

        node.log.extend(appended)
        last_idx = appended[-1].index
        node.match_index[node_id] = last_idx
        node.next_index[node_id] = last_idx + 1
        return appended

    @override
    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates leader_id's log to all reachable followers and advances commit_index."""
        leader = self._require_node(leader_id)
        if leader.role != raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"Node {leader_id} is not leader (role={leader.role.value})",
                node_id=leader_id,
                role=leader.role,
            )

        updated_followers = 0
        leader_last_index = self._last_log_index(leader)

        for peer_id in sorted(self._nodes):
            if peer_id == leader_id or self._is_partitioned(leader_id, peer_id):
                continue
            if leader.role != raft_lite.NodeRole.LEADER:
                break

            prev_match = leader.match_index.get(peer_id, 0)
            next_idx = leader.next_index.get(peer_id, leader_last_index + 1)

            while next_idx > leader.last_included_index:
                prev_log_index = next_idx - 1
                if prev_log_index == leader.last_included_index:
                    prev_log_term = leader.last_included_term
                else:
                    prev_log_term = leader.log[
                        prev_log_index - leader.last_included_index - 1
                    ].term

                start_offset = next_idx - leader.last_included_index - 1
                entries = leader.log[start_offset:]
                result = self.append_entries(
                    peer_id,
                    leader.current_term,
                    leader_id,
                    prev_log_index,
                    prev_log_term,
                    entries,
                    leader.commit_index,
                )

                if result.term > leader.current_term:
                    leader.current_term = result.term
                    leader.role = raft_lite.NodeRole.FOLLOWER
                    leader.voted_for = None
                    break

                if result.success:
                    leader.next_index[peer_id] = result.match_index + 1
                    leader.match_index[peer_id] = max(prev_match, result.match_index)
                    if entries or result.match_index > prev_match:
                        updated_followers += 1
                    break

                # Backtrack on Log Matching failure
                next_idx -= 1

        if leader.role == raft_lite.NodeRole.LEADER:
            self.advance_commit(leader_id)

        return updated_followers

    @override
    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        """Atomically transfers leadership from from_leader_id to target_node_id."""
        from_leader = self._require_node(from_leader_id)
        target = self._require_node(target_node_id)

        if from_leader.role != raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"Node {from_leader_id} is not leader (role={from_leader.role.value})",
                node_id=from_leader_id,
                role=from_leader.role,
            )

        if self._is_partitioned(from_leader_id, target_node_id) or not self.has_quorum(
            target_node_id
        ):
            raise raft_lite.QuorumUnavailableError(
                message=f"Leadership transfer to {target_node_id} lacks reachability or majority quorum",
                node_id=target_node_id,
            )

        if from_leader_id == target_node_id:
            return from_leader.current_term

        # Synchronize target log and snapshot state with current leader before handoff
        target.last_included_index = from_leader.last_included_index
        target.last_included_term = from_leader.last_included_term
        target.log = list(from_leader.log)
        if from_leader.commit_index > target.commit_index:
            target.commit_index = from_leader.commit_index
        if target.last_applied < target.commit_index:
            target.last_applied = target.commit_index

        new_term = from_leader.current_term + 1
        from_leader.current_term = new_term
        from_leader.role = raft_lite.NodeRole.FOLLOWER
        from_leader.voted_for = None

        target.current_term = new_term
        target.role = raft_lite.NodeRole.LEADER
        target.voted_for = target_node_id
        self._init_leader_tracking(target_node_id, target)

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
        """Processes an AppendEntries RPC enforcing Log Matching and suffix truncation."""
        node = self._require_node(node_id)
        leader = self._require_node(leader_id)

        if term < node.current_term:
            return raft_lite.AppendResult(
                term=node.current_term,
                success=False,
                match_index=0,
            )

        if term > node.current_term:
            node.current_term = term
            node.voted_for = None
            node.role = raft_lite.NodeRole.FOLLOWER
        elif node.role == raft_lite.NodeRole.CANDIDATE:
            node.role = raft_lite.NodeRole.FOLLOWER

        if prev_log_index > 0:
            expected_term = self._term_at(node, prev_log_index)
            if expected_term is None or expected_term != prev_log_term:
                return raft_lite.AppendResult(
                    term=node.current_term,
                    success=False,
                    match_index=0,
                )

        # Truncate conflicting suffix entries and append new entries
        for entry in entries:
            if entry.index <= node.last_included_index:
                continue
            offset = entry.index - node.last_included_index - 1
            if offset < len(node.log):
                if node.log[offset].term != entry.term:
                    del node.log[offset:]
                    node.log.append(entry)
            else:
                node.log.append(entry)

        last_new_index = entries[-1].index if entries else prev_log_index
        if leader_commit > node.commit_index:
            new_commit = min(leader_commit, last_new_index)
            if new_commit > node.commit_index:
                node.commit_index = new_commit

        if node.last_applied < node.commit_index:
            node.last_applied = node.commit_index

        if leader.role == raft_lite.NodeRole.LEADER and leader.current_term == term:
            leader.match_index[node_id] = max(
                leader.match_index.get(node_id, 0),
                last_new_index,
            )
            leader.next_index[node_id] = max(
                leader.next_index.get(node_id, 1),
                last_new_index + 1,
            )

        return raft_lite.AppendResult(
            term=node.current_term,
            success=True,
            match_index=last_new_index,
        )

    @override
    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances leader commit_index using the current-term majority replication rule."""
        leader = self._require_node(node_id)
        if leader.role != raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"Node {node_id} is not leader (role={leader.role.value})",
                node_id=node_id,
                role=leader.role,
            )

        total_nodes = len(self._nodes)
        max_idx = self._last_log_index(leader)
        leader.match_index[node_id] = max_idx

        for candidate_n in range(max_idx, leader.commit_index, -1):
            if self._term_at(leader, candidate_n) != leader.current_term:
                continue
            replicated = sum(
                1
                for peer_id in self._nodes
                if leader.match_index.get(peer_id, 0) >= candidate_n
            )
            if replicated > total_nodes // 2:
                leader.commit_index = candidate_n
                if leader.last_applied < leader.commit_index:
                    leader.last_applied = leader.commit_index
                break

        return leader.commit_index

    @override
    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts committed log prefix up to up_to_index into snapshot metadata."""
        node = self._require_node(node_id)
        if up_to_index <= node.last_included_index or up_to_index > node.commit_index:
            raise raft_lite.InvalidCompactionError(
                message=f"Invalid compaction index {up_to_index} for node {node_id}",
                node_id=node_id,
                up_to_index=up_to_index,
            )

        offset = up_to_index - node.last_included_index - 1
        compacted_term = node.log[offset].term
        node.last_included_index = up_to_index
        node.last_included_term = compacted_term
        node.log = [entry for entry in node.log if entry.index > up_to_index]

    @override
    @test_only
    @operation
    def node_ids(self) -> Sequence[str]:
        """Returns all registered cluster node identifiers in sorted order."""
        return sorted(self._nodes.keys())

    @override
    @test_only
    @operation
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Returns True iff an active partition exists between node_a and node_b."""
        self._require_node(node_a)
        self._require_node(node_b)
        return self._is_partitioned(node_a, node_b)

    @override
    @test_only
    @operation
    def get_role(self, node_id: str) -> raft_lite.NodeRole:
        """Returns the current NodeRole of node_id."""
        return self._require_node(node_id).role

    @override
    @test_only
    @operation
    def get_current_term(self, node_id: str) -> int:
        """Returns the current_term of node_id."""
        return self._require_node(node_id).current_term

    @override
    @test_only
    @operation
    def get_commit_index(self, node_id: str) -> int:
        """Returns commit_index of node_id."""
        return self._require_node(node_id).commit_index

    @override
    @test_only
    @operation
    def get_last_included_index(self, node_id: str) -> int:
        """Returns snapshot last_included_index of node_id."""
        return self._require_node(node_id).last_included_index

    @override
    @test_only
    @operation
    def get_last_log_index(self, node_id: str) -> int:
        """Returns the highest log index of node_id."""
        return self._last_log_index(self._require_node(node_id))

    @override
    @test_only
    @operation
    def get_last_log_term(self, node_id: str) -> int:
        """Returns the term of the last log entry of node_id."""
        return self._last_log_term(self._require_node(node_id))

    @override
    @test_only
    @operation
    def has_quorum(self, node_id: str) -> bool:
        """Returns True iff node_id can reach a majority quorum of registered cluster nodes."""
        self._require_node(node_id)
        total = len(self._nodes)
        reachable = 1 + sum(
            1
            for peer_id in self._nodes
            if peer_id != node_id and not self._is_partitioned(node_id, peer_id)
        )
        return reachable > total // 2

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T21:18:24Z
# LAST_CHANGED: 2026-11-18T21:15:49Z
# CHANGES:
# - [2026-11-18T21:07:11Z] [kind:new] [Lines: 1-2, 5-6, 8-72, 75-561] Delta: Implement RaftClusterImpl deterministic Raft-Lite consensus cluster | Why: Realize election, replication, compaction, partitions, and transfer contracts
# - [2026-11-18T21:15:49Z] [kind:fix] [Lines: 7, 73-74] [Scope: RaftClusterImpl._term_at] Delta: Wrap unreachable index == 0 return in _term_at with with unreachable: | Why: Quarantine provably unreachable branch flagged by coverage
# COVERAGE_AUDIT: 2026-11-18T21:18:24Z
# QA_AUDIT: 2026-11-18T21:17:59Z
# --- END AUTOFAB METADATA ---

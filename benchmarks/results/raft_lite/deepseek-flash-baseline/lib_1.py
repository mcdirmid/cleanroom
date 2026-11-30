# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_165249_deepseek-flash_raft_lite_baseline
# Timestamp: 2026-11-18T16:52:49.415335+00:00
# Benchmark Task: raft_lite
# Model: deepseek-flash (Tier 2)
# Methodology: baseline
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 44,436
#   Cached Inbound Tokens:   2,075,776
#   Outbound Tokens:         55,921
#   Total Tokens:            2,176,133
#   Financial Cost ($USD):   $0.0464
#   Wall Clock Duration:     314.78s
#   Step Latencies (s):      [303.1]
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       41
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: raft_lite.py ===
"""Unified deterministic Raft-Lite consensus cluster interface."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Protocol, Sequence

from support.lib.framework import data_type, operation, singleton_type
from support.lib.lifecycle import Singleton, SystemTier


class NodeRole(enum.Enum):
    """Consensus role of a Raft-Lite node."""

    FOLLOWER = "follower"
    CANDIDATE = "candidate"
    LEADER = "leader"


@data_type
@dataclass(frozen=True)
class LogEntry:
    """Immutable replicated log entry."""

    term: int
    index: int
    command: str


@data_type
@dataclass(frozen=True)
class VoteResult:
    """Outcome of a RequestVote RPC."""

    term: int
    vote_granted: bool


@data_type
@dataclass(frozen=True)
class AppendResult:
    """Outcome of an AppendEntries RPC."""

    term: int
    success: bool
    match_index: int


@data_type
@dataclass
class RaftError(Exception):
    """Base contract error for Raft-Lite consensus operations."""

    message: str

    def __str__(self) -> str:
        return self.message


@data_type
@dataclass
class UnknownClusterNodeError(RaftError):
    """Raised when referencing an unregistered cluster node identifier."""

    node_id: str


@data_type
@dataclass
class DuplicateClusterNodeError(RaftError):
    """Raised when registering a cluster node identifier that already exists."""

    node_id: str


@data_type
@dataclass
class NotLeaderError(RaftError):
    """Raised when a leader-only operation is invoked on a non-leader node."""

    node_id: str
    role: NodeRole


@data_type
@dataclass
class InvalidCompactionError(RaftError):
    """Raised when compact_log receives an invalid compaction boundary index."""

    node_id: str
    up_to_index: int


@data_type
@dataclass
class InvalidProposalError(RaftError):
    """Raised when propose_batch receives an empty batch or an empty command."""

    node_id: str


@data_type
@dataclass
class QuorumUnavailableError(RaftError):
    """Raised when a leader cannot reach a majority quorum."""

    node_id: str


@singleton_type("system")
class RaftCluster(Singleton[SystemTier], Protocol):
    """Deterministic single-process Raft-Lite consensus cluster with partition simulation."""

    @operation
    def register_node(self, node_id: str) -> None:
        """Registers a new node in the Raft-Lite cluster."""
        ...

    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition between node_a and node_b."""
        ...

    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b."""
        ...

    @operation
    def start_election(self, node_id: str) -> int:
        """Transitions node_id to CANDIDATE, increments term, and returns new term."""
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
        """Processes a RequestVote RPC enforcing term monotonicity and log up-to-dateness."""
        ...

    @operation
    def propose(self, node_id: str, command: str) -> LogEntry:
        """Appends a new command entry to the leader's log in the current term."""
        ...

    @operation
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[LogEntry]:
        """Atomically proposes a non-empty sequence of commands on leader node_id."""
        ...

    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates leader_id's log to reachable followers and advances commit_index."""
        ...

    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        """Atomically transfers leadership from from_leader_id to target_node_id."""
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
        """Processes an AppendEntries RPC enforcing Log Matching and suffix truncation."""
        ...

    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances leader commit_index using the current-term majority replication rule."""
        ...

    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts committed log prefix up to up_to_index into snapshot metadata."""
        ...

    def node_ids(self) -> Sequence[str]:
        """Returns all registered cluster node identifiers in sorted order."""
        ...

    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Returns True iff an active partition exists between node_a and node_b."""
        ...

    def get_role(self, node_id: str) -> NodeRole:
        """Returns the current NodeRole of node_id."""
        ...

    def get_current_term(self, node_id: str) -> int:
        """Returns the current_term of node_id."""
        ...

    def get_commit_index(self, node_id: str) -> int:
        """Returns commit_index of node_id."""
        ...

    def get_last_included_index(self, node_id: str) -> int:
        """Returns snapshot last_included_index of node_id."""
        ...

    def get_last_log_index(self, node_id: str) -> int:
        """Returns the highest log index (or last_included_index if the log is empty)."""
        ...

    def get_last_log_term(self, node_id: str) -> int:
        """Returns the term of the last log entry (or last_included_term if the log is empty)."""
        ...

    def has_quorum(self, node_id: str) -> bool:
        """Returns True iff node_id can reach a majority quorum of registered cluster nodes."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:58:04Z
# LAST_CHANGED: 2026-11-18T16:58:04Z
# CHANGES:
# - [2026-11-18T16:58:04Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-18T16:58:04Z
# QA_AUDIT: 2026-11-18T16:58:04Z
# --- END AUTOFAB METADATA ---


# === File: raft_lite_impl.py ===
"""Concrete in-memory Raft-Lite consensus cluster implementation."""

from __future__ import annotations

from typing import Optional, Sequence

from support.lib.framework import operation, override
from support.lib.lifecycle import Singleton, SystemTier, singleton

from . import raft_lite


class _NodeState:
    """Mutable per-node Raft state and leader-side replication cursors."""

    def __init__(self) -> None:
        self.role: raft_lite.NodeRole = raft_lite.NodeRole.FOLLOWER
        self.current_term: int = 0
        self.voted_for: Optional[str] = None
        self.log: list[raft_lite.LogEntry] = []
        self.commit_index: int = 0
        self.last_applied: int = 0
        self.last_included_index: int = 0
        self.last_included_term: int = 0
        self.next_index: dict[str, int] = {}
        self.match_index: dict[str, int] = {}


@singleton
class RaftClusterImpl(raft_lite.RaftCluster, Singleton[SystemTier]):
    """Concrete in-memory Raft-Lite consensus cluster with symmetric partition tracking."""

    tier = "system"

    def __init__(self) -> None:
        self._nodes: dict[str, _NodeState] = {}
        self._partitions: set[frozenset[str]] = set()

    # -- internal helpers -------------------------------------------------

    def _require_node(self, node_id: str) -> _NodeState:
        """Resolves a registered node state or reports the unknown identifier."""
        state = self._nodes.get(node_id)
        if state is None:
            raise raft_lite.UnknownClusterNodeError(
                message=f"unknown cluster node: {node_id}",
                node_id=node_id,
            )
        return state

    def _are_partitioned(self, node_a: str, node_b: str) -> bool:
        """Reports whether a symmetric network partition separates two nodes."""
        return frozenset((node_a, node_b)) in self._partitions

    def _majority(self) -> int:
        """Computes the strict majority threshold for the registered cluster."""
        return len(self._nodes) // 2 + 1

    def _last_log_index(self, state: _NodeState) -> int:
        """Returns the highest log index, falling back to the snapshot boundary."""
        if state.log:
            return state.log[-1].index
        return state.last_included_index

    def _last_log_term(self, state: _NodeState) -> int:
        """Returns the highest log term, falling back to the snapshot boundary."""
        if state.log:
            return state.log[-1].term
        return state.last_included_term

    def _entry_at(self, state: _NodeState, index: int) -> Optional[raft_lite.LogEntry]:
        """Looks up a retained log entry, returning None outside the retained range."""
        offset = index - state.last_included_index - 1
        if 0 <= offset < len(state.log):
            return state.log[offset]
        return None

    def _initialize_leader_tracking(self, leader_id: str) -> None:
        """Seeds leader-side match and next cursors after winning an election."""
        leader = self._nodes[leader_id]
        last_index = self._last_log_index(leader)
        leader.match_index = {leader_id: last_index}
        leader.next_index = {
            node_id: last_index + 1 for node_id in self._nodes if node_id != leader_id
        }

    def _replicate_follower(self, leader_id: str, peer_id: str) -> bool:
        """Replicates the leader log to one follower with conflict backtracking."""
        leader = self._nodes[leader_id]
        peer = self._nodes[peer_id]
        # A reachable peer already in a later term forces this leader to step down.
        if peer.current_term > leader.current_term:
            leader.role = raft_lite.NodeRole.FOLLOWER
            leader.voted_for = None
            return False
        next_index = leader.next_index.get(peer_id, self._last_log_index(leader) + 1)
        # A stale cursor below the snapshot boundary resumes at the snapshot anchor.
        if next_index <= leader.last_included_index:
            next_index = leader.last_included_index + 1
        previous_match = leader.match_index.get(peer_id, 0)
        while True:
            previous_index = next_index - 1
            if previous_index == leader.last_included_index:
                previous_term = leader.last_included_term
            else:
                previous_term = leader.log[previous_index - leader.last_included_index - 1].term
            pending = [entry for entry in leader.log if entry.index >= next_index]
            result = self.append_entries(
                peer_id,
                leader.current_term,
                leader_id,
                previous_index,
                previous_term,
                pending,
                leader.commit_index,
            )
            if result.success:
                leader.next_index[peer_id] = result.match_index + 1
                leader.match_index[peer_id] = result.match_index
                return result.match_index > previous_match
            # The retained prefix cannot satisfy a follower that lags behind it.
            if next_index <= leader.last_included_index + 1:
                return False
            next_index -= 1

    def _advance_commit_index(self, leader: _NodeState) -> int:
        """Advances the commit index using the current-term majority replication rule."""
        matched = sorted(
            (leader.match_index.get(node_id, 0) for node_id in self._nodes),
            reverse=True,
        )
        majority_index = matched[len(matched) // 2]
        if majority_index <= leader.commit_index:
            return leader.commit_index
        if leader.log[majority_index - leader.last_included_index - 1].term != leader.current_term:
            return leader.commit_index
        leader.commit_index = majority_index
        leader.last_applied = majority_index
        return leader.commit_index

    # -- cluster membership and partitions --------------------------------

    @override
    @operation
    def register_node(self, node_id: str) -> None:
        """Registers a new follower node in the cluster."""
        if node_id in self._nodes:
            raise raft_lite.DuplicateClusterNodeError(
                message=f"duplicate cluster node: {node_id}",
                node_id=node_id,
            )
        self._nodes[node_id] = _NodeState()

    @override
    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition between two registered nodes."""
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.add(frozenset((node_a, node_b)))

    @override
    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Clears any active partition between two registered nodes."""
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.discard(frozenset((node_a, node_b)))

    # -- elections --------------------------------------------------------

    @override
    @operation
    def start_election(self, node_id: str) -> int:
        """Starts an election on node_id and promotes it when a majority votes."""
        node = self._require_node(node_id)
        node.current_term += 1
        node.voted_for = node_id
        node.role = raft_lite.NodeRole.CANDIDATE
        votes = 1
        last_index = self._last_log_index(node)
        last_term = self._last_log_term(node)
        for peer_id in self._nodes:
            if peer_id == node_id or self._are_partitioned(node_id, peer_id):
                continue
            result = self.handle_request_vote(
                peer_id,
                node.current_term,
                node_id,
                last_index,
                last_term,
            )
            if result.vote_granted:
                votes += 1
        if votes >= self._majority():
            node.role = raft_lite.NodeRole.LEADER
            self._initialize_leader_tracking(node_id)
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
        """Evaluates a RequestVote RPC for term monotonicity and log freshness."""
        node = self._require_node(node_id)
        self._require_node(candidate_id)
        # Reject candidates from an earlier term without mutating state.
        if term < node.current_term:
            return raft_lite.VoteResult(term=node.current_term, vote_granted=False)
        # Adopting a later term forces a follower role and clears the prior vote.
        if term > node.current_term:
            node.current_term = term
            node.role = raft_lite.NodeRole.FOLLOWER
            node.voted_for = None
        own_index = self._last_log_index(node)
        own_term = self._last_log_term(node)
        up_to_date = last_log_term > own_term or (
            last_log_term == own_term and last_log_index >= own_index
        )
        if (node.voted_for is None or node.voted_for == candidate_id) and up_to_date:
            node.voted_for = candidate_id
            return raft_lite.VoteResult(term=node.current_term, vote_granted=True)
        return raft_lite.VoteResult(term=node.current_term, vote_granted=False)

    # -- proposals --------------------------------------------------------

    @override
    @operation
    def propose(self, node_id: str, command: str) -> raft_lite.LogEntry:
        """Appends a single command to a leader's log in its current term."""
        node = self._require_node(node_id)
        if node.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"node is not the leader: {node_id}",
                node_id=node_id,
                role=node.role,
            )
        if not self.has_quorum(node_id):
            raise raft_lite.QuorumUnavailableError(
                message=f"leader lacks reachable majority quorum: {node_id}",
                node_id=node_id,
            )
        entry = raft_lite.LogEntry(
            term=node.current_term,
            index=self._last_log_index(node) + 1,
            command=command,
        )
        node.log.append(entry)
        node.match_index[node_id] = entry.index
        return entry

    @override
    @operation
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[raft_lite.LogEntry]:
        """Atomically appends a non-empty command batch to a leader's log."""
        node = self._require_node(node_id)
        if node.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"node is not the leader: {node_id}",
                node_id=node_id,
                role=node.role,
            )
        if not commands or any(not command for command in commands):
            raise raft_lite.InvalidProposalError(
                message=f"invalid proposal batch: {node_id}",
                node_id=node_id,
            )
        if not self.has_quorum(node_id):
            raise raft_lite.QuorumUnavailableError(
                message=f"leader lacks reachable majority quorum: {node_id}",
                node_id=node_id,
            )
        next_index = self._last_log_index(node) + 1
        entries: list[raft_lite.LogEntry] = []
        for command in commands:
            entry = raft_lite.LogEntry(
                term=node.current_term,
                index=next_index,
                command=command,
            )
            node.log.append(entry)
            entries.append(entry)
            next_index += 1
        node.match_index[node_id] = entries[-1].index
        return entries

    # -- replication ------------------------------------------------------

    @override
    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates a leader's log to reachable followers and advances commit."""
        leader = self._require_node(leader_id)
        if leader.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"node is not the leader: {leader_id}",
                node_id=leader_id,
                role=leader.role,
            )
        updated = 0
        for peer_id in sorted(self._nodes):
            if peer_id == leader_id or self._are_partitioned(leader_id, peer_id):
                continue
            if self._replicate_follower(leader_id, peer_id):
                updated += 1
            if leader.role is not raft_lite.NodeRole.LEADER:
                break
        if leader.role is raft_lite.NodeRole.LEADER:
            self._advance_commit_index(leader)
        return updated

    @override
    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        """Synchronizes the target's log then hands leadership to it in a new term."""
        leader = self._require_node(from_leader_id)
        target = self._require_node(target_node_id)
        if leader.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"node is not the leader: {from_leader_id}",
                node_id=from_leader_id,
                role=leader.role,
            )
        if self._are_partitioned(from_leader_id, target_node_id) or not self.has_quorum(
            target_node_id
        ):
            raise raft_lite.QuorumUnavailableError(
                message=f"target cannot reach majority quorum: {target_node_id}",
                node_id=from_leader_id,
            )
        if from_leader_id == target_node_id:
            return leader.current_term
        self._replicate_follower(from_leader_id, target_node_id)
        new_term = leader.current_term + 1
        leader.role = raft_lite.NodeRole.FOLLOWER
        leader.voted_for = None
        leader.current_term = new_term
        target.role = raft_lite.NodeRole.LEADER
        target.voted_for = None
        target.current_term = new_term
        self._initialize_leader_tracking(target_node_id)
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
        """Applies an AppendEntries RPC enforcing Log Matching and suffix truncation."""
        node = self._require_node(node_id)
        self._require_node(leader_id)
        # Reject stale leaders without mutating state.
        if term < node.current_term:
            return raft_lite.AppendResult(
                term=node.current_term,
                success=False,
                match_index=0,
            )
        # Adopting a later term or an equal-term leader demotes the receiver.
        if term > node.current_term:
            node.current_term = term
            node.voted_for = None
            node.role = raft_lite.NodeRole.FOLLOWER
        elif node.role is raft_lite.NodeRole.CANDIDATE:
            node.role = raft_lite.NodeRole.FOLLOWER
        # Verify the log anchor against a retained entry or the snapshot boundary.
        if prev_log_index > 0:
            if prev_log_index == node.last_included_index:
                matches = prev_log_term == node.last_included_term
            else:
                previous = self._entry_at(node, prev_log_index)
                matches = previous is not None and previous.term == prev_log_term
            if not matches:
                return raft_lite.AppendResult(
                    term=node.current_term,
                    success=False,
                    match_index=0,
                )
        # Truncate any conflicting suffix, then append the missing entries.
        for entry in entries:
            if entry.index <= node.last_included_index:
                continue
            existing = self._entry_at(node, entry.index)
            if existing is not None and existing.term != entry.term:
                node.log = [kept for kept in node.log if kept.index < entry.index]
                existing = None
            if existing is None:
                node.log.append(entry)
        last_new_index = self._last_log_index(node)
        leader_state = self._nodes[leader_id]
        leader_state.next_index[node_id] = last_new_index + 1
        leader_state.match_index[node_id] = last_new_index
        # Advance commit index only up to the last newly matched entry.
        if leader_commit > node.commit_index:
            node.commit_index = min(leader_commit, last_new_index)
            node.last_applied = node.commit_index
        return raft_lite.AppendResult(
            term=node.current_term,
            success=True,
            match_index=last_new_index,
        )

    @override
    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances a leader's commit index by the current-term majority rule."""
        node = self._require_node(node_id)
        if node.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                message=f"node is not the leader: {node_id}",
                node_id=node_id,
                role=node.role,
            )
        return self._advance_commit_index(node)

    # -- compaction -------------------------------------------------------

    @override
    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts a committed log prefix into snapshot metadata."""
        node = self._require_node(node_id)
        if up_to_index <= node.last_included_index or up_to_index > node.commit_index:
            raise raft_lite.InvalidCompactionError(
                message=f"invalid compaction boundary {up_to_index} for {node_id}",
                node_id=node_id,
                up_to_index=up_to_index,
            )
        compacted = node.log[up_to_index - node.last_included_index - 1]
        node.last_included_index = up_to_index
        node.last_included_term = compacted.term
        node.log = [entry for entry in node.log if entry.index > up_to_index]

    # -- introspection ----------------------------------------------------

    @override
    def node_ids(self) -> Sequence[str]:
        """Returns all registered cluster node identifiers in sorted order."""
        return sorted(self._nodes)

    @override
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Reports whether an active partition exists between the given nodes."""
        return self._are_partitioned(node_a, node_b)

    @override
    def get_role(self, node_id: str) -> raft_lite.NodeRole:
        """Returns the current consensus role of a node."""
        return self._require_node(node_id).role

    @override
    def get_current_term(self, node_id: str) -> int:
        """Returns the current term of a node."""
        return self._require_node(node_id).current_term

    @override
    def get_commit_index(self, node_id: str) -> int:
        """Returns the commit index of a node."""
        return self._require_node(node_id).commit_index

    @override
    def get_last_included_index(self, node_id: str) -> int:
        """Returns the snapshot last included index of a node."""
        return self._require_node(node_id).last_included_index

    @override
    def get_last_log_index(self, node_id: str) -> int:
        """Returns the highest retained log index, or the snapshot boundary."""
        return self._last_log_index(self._require_node(node_id))

    @override
    def get_last_log_term(self, node_id: str) -> int:
        """Returns the highest retained log term, or the snapshot boundary term."""
        return self._last_log_term(self._require_node(node_id))

    @override
    def has_quorum(self, node_id: str) -> bool:
        """Reports whether a node reaches a strict majority of the cluster."""
        self._require_node(node_id)
        reachable = 1
        for peer_id in self._nodes:
            if peer_id != node_id and not self._are_partitioned(node_id, peer_id):
                reachable += 1
        return reachable >= self._majority()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:58:04Z
# LAST_CHANGED: 2026-11-18T16:58:04Z
# CHANGES:
# - [2026-11-18T16:58:04Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-18T16:58:04Z
# QA_AUDIT: 2026-11-18T16:58:04Z
# --- END AUTOFAB METADATA ---

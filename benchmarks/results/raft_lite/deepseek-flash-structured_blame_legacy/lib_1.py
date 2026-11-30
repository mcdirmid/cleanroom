# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_163403_deepseek-flash_raft_lite
# Timestamp: 2026-11-18T16:34:03.671173+00:00
# Benchmark Task: raft_lite
# Model: deepseek-flash (Tier 2)
# Methodology: autofab
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 174,043
#   Cached Inbound Tokens:   5,366,272
#   Outbound Tokens:         103,265
#   Total Tokens:            5,643,580
#   Financial Cost ($USD):   $0.1042
#   Wall Clock Duration:     687.93s
#   Step Latencies (s):      [133.1, 240.3, 10.1, 71.5, 43.1, 71.6, 10.0, 51.0, 51.0, 10.1, 40.8, 71.5, 10.1, 10.1]
#   Role Execution Rounds:   coverage: 4, lib: 2, qa: 4, test: 4 (Total: 14)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       61
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: raft_lite.py ===
"""Low-level interface specification for unified deterministic Raft-Lite consensus cluster."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Optional, Protocol, Sequence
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
        """
        ...

    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition blocking communication between node_a and node_b.

        Args:
            node_a: First registered node identifier.
            node_b: Second registered node identifier.
        """
        ...

    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b.

        Args:
            node_a: First registered node identifier.
            node_b: Second registered node identifier.
        """
        ...

    @operation
    def start_election(self, node_id: str) -> int:
        """Transitions node_id to CANDIDATE, increments term, votes for self, and returns new term.

        Args:
            node_id: Registered node identifier starting an election.

        Returns:
            Updated current_term of node_id.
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

        Args:
            node_id: Receiving registered node identifier.
            term: Candidate term.
            candidate_id: Requesting candidate node identifier.
            last_log_index: Index of candidate's last log entry.
            last_log_term: Term of candidate's last log entry.

        Returns:
            VoteResult containing receiver current_term and vote_granted decision.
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
        """
        ...

    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates leader_id's log to all non-partitioned followers and advances commit_index.

        Args:
            leader_id: Leader node identifier.

        Returns:
            Count of reachable followers whose logs received new entries or updated match_index.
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
        """
        ...

    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances leader commit_index using the current-term majority replication rule.

        Args:
            node_id: Leader node identifier.

        Returns:
            Updated commit_index of node_id.
        """
        ...

    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts committed log prefix up to up_to_index into snapshot metadata.

        Args:
            node_id: Registered node identifier.
            up_to_index: Highest log index to compact into snapshot.
        """
        ...

    @operation
    def node_ids(self) -> Sequence[str]:
        """Returns all registered cluster node identifiers in sorted order."""
        ...

    @operation
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Returns True iff an active partition exists between node_a and node_b."""
        ...

    @operation
    def get_role(self, node_id: str) -> NodeRole:
        """Returns the current NodeRole of node_id."""
        ...

    @operation
    def get_current_term(self, node_id: str) -> int:
        """Returns the current_term of node_id."""
        ...

    @operation
    def get_commit_index(self, node_id: str) -> int:
        """Returns commit_index of node_id."""
        ...

    @operation
    def get_last_included_index(self, node_id: str) -> int:
        """Returns snapshot last_included_index of node_id."""
        ...

    @operation
    def get_last_log_index(self, node_id: str) -> int:
        """Returns the highest log index (or last_included_index if log is empty) of node_id."""
        ...

    @operation
    def get_last_log_term(self, node_id: str) -> int:
        """Returns the term of the last log entry (or last_included_term if log is empty) of node_id."""
        ...

    @operation
    def has_quorum(self, node_id: str) -> bool:
        """Returns True iff node_id can reach a majority quorum of registered cluster nodes."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:34:11Z
# LAST_CHANGED: 2026-11-18T16:37:56Z
# CHANGES:
# - [2026-11-18T16:37:56Z] [kind:new] [Lines: 1-2, 5-374] Delta: Implement interface module: NodeRole, LogEntry, VoteResult, AppendResult, RaftError hierarchy, and RaftCluster protocol with operation stubs. | Why: Formalize low-level interface specification as protocol and passive data types.
# --- END AUTOFAB METADATA ---


# === File: raft_lite_impl.py ===
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set

from . import raft_lite

from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import Singleton, SystemTier, singleton


@dataclass
class _NodeState:
    """Mutable per-node Raft state held privately by the cluster singleton."""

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


def _partition_key(node_a: str, node_b: str) -> frozenset[str]:
    return frozenset((node_a, node_b))


@singleton
class RaftClusterImpl(raft_lite.RaftCluster, Singleton[SystemTier]):
    """Concrete in-memory Raft-Lite consensus cluster with symmetric partition tracking."""

    tier = "system"

    def __init__(self) -> None:
        self._nodes: Dict[str, _NodeState] = {}
        self._partitions: Set[frozenset[str]] = set()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _node(self, node_id: str) -> _NodeState:
        node = self._nodes.get(node_id)
        if node is None:
            raise raft_lite.UnknownClusterNodeError(
                f"Unknown cluster node: {node_id}", node_id
            )
        return node

    def _require_known(self, *node_ids: str) -> None:
        for node_id in node_ids:
            self._node(node_id)

    def _reachable(self, node_a: str, node_b: str) -> bool:
        if node_a == node_b:
            # Callers always exclude the node itself from reachability queries.
            with unreachable:
                return True
        return _partition_key(node_a, node_b) not in self._partitions

    def _majority(self) -> int:
        return len(self._nodes) // 2 + 1

    def _reachable_count(self, node_id: str) -> int:
        count = 1
        for peer in self._nodes:
            if peer == node_id:
                continue
            if self._reachable(node_id, peer):
                count += 1
        return count

    def _last_log_index(self, node: _NodeState) -> int:
        if node.log:
            return node.log[-1].index
        return node.last_included_index

    def _last_log_term(self, node: _NodeState) -> int:
        if node.log:
            return node.log[-1].term
        return node.last_included_term

    def _term_at(self, node: _NodeState, index: int) -> Optional[int]:
        if index == 0:
            return 0
        if index == node.last_included_index:
            return node.last_included_term
        if index < node.last_included_index:
            return None
        for entry in node.log:
            if entry.index == index:
                return entry.term
        return None

    def _truncate_from(self, node: _NodeState, index: int) -> None:
        node.log = [entry for entry in node.log if entry.index < index]

    def _step_down(self, node: _NodeState, term: int) -> None:
        node.current_term = term
        node.role = raft_lite.NodeRole.FOLLOWER
        node.voted_for = None

    def _reset_leader_tracking(self, node_id: str) -> None:
        node = self._nodes[node_id]
        last_index = self._last_log_index(node)
        node.next_index = {}
        node.match_index = {}
        for peer in self._nodes:
            node.next_index[peer] = last_index + 1
            node.match_index[peer] = 0
        node.match_index[node_id] = last_index

    def _sync_follower(self, leader: _NodeState, follower: _NodeState) -> None:
        for entry in leader.log:
            if entry.index <= follower.last_included_index:
                continue
            existing = self._term_at(follower, entry.index)
            if existing is not None and existing != entry.term:
                self._truncate_from(follower, entry.index)
            if entry.index > self._last_log_index(follower):
                follower.log.append(entry)
        leader_last_index = self._last_log_index(leader)
        if self._last_log_index(follower) > leader_last_index:
            self._truncate_from(follower, leader_last_index + 1)
        follower.commit_index = leader.commit_index
        follower.last_applied = leader.commit_index

    def _advance_last_applied(self, node: _NodeState) -> None:
        node.last_applied = node.commit_index

    def _replicate_follower(self, leader_id: str, peer_id: str) -> bool:
        """Replicates the leader's log to a single follower; returns True when it advanced."""
        leader = self._nodes[leader_id]
        oldest = leader.last_included_index + 1
        next_index = leader.next_index.get(peer_id, self._last_log_index(leader) + 1)
        if next_index < oldest:
            next_index = oldest
        previous_match = leader.match_index.get(peer_id, 0)
        updated = False

        while True:
            prev_index = next_index - 1
            prev_term = self._term_at(leader, prev_index)
            if prev_term is None:
                prev_term = (
                    leader.last_included_term if prev_index == leader.last_included_index else 0
                )
            entries = [entry for entry in leader.log if entry.index >= next_index]
            result = self.append_entries(
                peer_id,
                leader.current_term,
                leader_id,
                prev_index,
                prev_term,
                entries,
                leader.commit_index,
            )
            if result.term > leader.current_term:
                self._step_down(leader, result.term)
                return updated
            if result.success:
                leader.next_index[peer_id] = result.match_index + 1
                leader.match_index[peer_id] = result.match_index
                if result.match_index > previous_match:
                    updated = True
                return updated
            if next_index <= oldest:
                return updated
            next_index -= 1

    # ------------------------------------------------------------------
    # Membership and partitions
    # ------------------------------------------------------------------

    @override
    @operation
    def register_node(self, node_id: str) -> None:
        """Registers a new node, initialized as a follower in term zero."""
        if node_id in self._nodes:
            raise raft_lite.DuplicateClusterNodeError(
                f"Duplicate cluster node: {node_id}", node_id
            )
        self._nodes[node_id] = _NodeState()

    @override
    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric partition between two registered nodes."""
        self._require_known(node_a, node_b)
        self._partitions.add(_partition_key(node_a, node_b))

    @override
    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Clears any partition between two registered nodes."""
        self._require_known(node_a, node_b)
        self._partitions.discard(_partition_key(node_a, node_b))

    # ------------------------------------------------------------------
    # Elections and voting
    # ------------------------------------------------------------------

    @override
    @operation
    def start_election(self, node_id: str) -> int:
        """Starts an election, solicits reachable peers, and may become leader."""
        node = self._node(node_id)
        node.current_term += 1
        node.voted_for = node_id
        node.role = raft_lite.NodeRole.CANDIDATE

        last_index = self._last_log_index(node)
        last_term = self._last_log_term(node)
        granted = 1
        for peer in self._nodes:
            if peer == node_id or not self._reachable(node_id, peer):
                continue
            result = self.handle_request_vote(
                peer, node.current_term, node_id, last_index, last_term
            )
            if result.vote_granted:
                granted += 1

        if granted >= self._majority():
            node.role = raft_lite.NodeRole.LEADER
            self._reset_leader_tracking(node_id)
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
        """Processes a RequestVote RPC enforcing term monotonicity and log freshness."""
        self._require_known(node_id, candidate_id)
        node = self._nodes[node_id]

        if term < node.current_term:
            return raft_lite.VoteResult(node.current_term, False)
        if term > node.current_term:
            self._step_down(node, term)

        if node.voted_for is not None and node.voted_for != candidate_id:
            return raft_lite.VoteResult(node.current_term, False)

        own_index = self._last_log_index(node)
        own_term = self._last_log_term(node)
        up_to_date = last_log_term > own_term or (
            last_log_term == own_term and last_log_index >= own_index
        )
        if not up_to_date:
            return raft_lite.VoteResult(node.current_term, False)

        node.voted_for = candidate_id
        return raft_lite.VoteResult(node.current_term, True)

    # ------------------------------------------------------------------
    # Proposals
    # ------------------------------------------------------------------

    @override
    @operation
    def propose(self, node_id: str, command: str) -> raft_lite.LogEntry:
        """Appends a command to the leader's log in its current term."""
        node = self._node(node_id)
        if node.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"Node {node_id} is not the leader", node_id, node.role
            )
        if self._reachable_count(node_id) < self._majority():
            raise raft_lite.QuorumUnavailableError(
                f"Node {node_id} lacks a majority quorum", node_id
            )

        entry = raft_lite.LogEntry(node.current_term, self._last_log_index(node) + 1, command)
        node.log.append(entry)
        node.match_index[node_id] = entry.index
        return entry

    @override
    @operation
    def propose_batch(
        self, node_id: str, commands: Sequence[str]
    ) -> Sequence[raft_lite.LogEntry]:
        """Atomically appends a non-empty batch of commands on the leader."""
        node = self._node(node_id)
        if node.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"Node {node_id} is not the leader", node_id, node.role
            )
        if len(commands) == 0 or any(command == "" for command in commands):
            raise raft_lite.InvalidProposalError(
                f"Node {node_id} received an invalid proposal batch", node_id
            )
        if self._reachable_count(node_id) < self._majority():
            raise raft_lite.QuorumUnavailableError(
                f"Node {node_id} lacks a majority quorum", node_id
            )

        appended: List[raft_lite.LogEntry] = []
        next_index = self._last_log_index(node) + 1
        for command in commands:
            entry = raft_lite.LogEntry(node.current_term, next_index, command)
            node.log.append(entry)
            appended.append(entry)
            next_index += 1
        node.match_index[node_id] = appended[-1].index
        return appended

    # ------------------------------------------------------------------
    # Replication and commitment
    # ------------------------------------------------------------------

    @override
    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates the leader's log to reachable followers and advances commit."""
        leader = self._node(leader_id)
        if leader.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"Node {leader_id} is not the leader", leader_id, leader.role
            )

        updated = 0
        for peer in self._nodes:
            if peer == leader_id or not self._reachable(leader_id, peer):
                continue
            if leader.role is not raft_lite.NodeRole.LEADER:
                break
            if self._replicate_follower(leader_id, peer):
                updated += 1

        if self._nodes[leader_id].role is raft_lite.NodeRole.LEADER:
            self.advance_commit(leader_id)
        return updated

    @override
    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        """Transfers leadership to a reachable target with a synchronized log."""
        source = self._node(from_leader_id)
        target = self._node(target_node_id)
        if source.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"Node {from_leader_id} is not the leader", from_leader_id, source.role
            )
        if from_leader_id == target_node_id:
            return source.current_term
        if not self._reachable(from_leader_id, target_node_id):
            raise raft_lite.QuorumUnavailableError(
                f"Node {from_leader_id} cannot reach transfer target", from_leader_id
            )
        if self._reachable_count(target_node_id) < self._majority():
            raise raft_lite.QuorumUnavailableError(
                f"Node {target_node_id} lacks a majority quorum", from_leader_id
            )

        self._sync_follower(source, target)
        new_term = source.current_term + 1
        source.current_term = new_term
        source.role = raft_lite.NodeRole.FOLLOWER
        source.voted_for = None
        target.current_term = new_term
        target.role = raft_lite.NodeRole.LEADER
        target.voted_for = target_node_id
        self._reset_leader_tracking(target_node_id)
        target.match_index[from_leader_id] = self._last_log_index(source)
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
        """Processes an AppendEntries RPC applying Log Matching and suffix truncation."""
        self._require_known(node_id, leader_id)
        node = self._nodes[node_id]

        if term < node.current_term:
            return raft_lite.AppendResult(node.current_term, False, 0)
        if term > node.current_term:
            self._step_down(node, term)
        elif node.role is raft_lite.NodeRole.CANDIDATE:
            node.role = raft_lite.NodeRole.FOLLOWER

        if prev_log_index > 0:
            receiver_term = self._term_at(node, prev_log_index)
            if receiver_term is None or receiver_term != prev_log_term:
                return raft_lite.AppendResult(node.current_term, False, 0)

        for entry in entries:
            if entry.index <= node.last_included_index:
                continue
            existing_term = self._term_at(node, entry.index)
            if existing_term is not None and existing_term != entry.term:
                self._truncate_from(node, entry.index)
            if entry.index > self._last_log_index(node):
                node.log.append(entry)

        last_new_index = entries[-1].index if entries else prev_log_index
        if leader_commit > node.commit_index:
            node.commit_index = min(leader_commit, last_new_index)
        self._advance_last_applied(node)

        leader = self._nodes[leader_id]
        if last_new_index > leader.match_index.get(node_id, 0):
            leader.match_index[node_id] = last_new_index
        return raft_lite.AppendResult(node.current_term, True, last_new_index)

    @override
    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances commit to the highest current-term index held by a majority."""
        node = self._node(node_id)
        if node.role is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"Node {node_id} is not the leader", node_id, node.role
            )

        majority = self._majority()
        for candidate_index in range(self._last_log_index(node), node.commit_index, -1):
            if self._term_at(node, candidate_index) != node.current_term:
                continue
            replicas = 1
            for peer in self._nodes:
                if peer == node_id or not self._reachable(node_id, peer):
                    continue
                if node.match_index.get(peer, 0) >= candidate_index:
                    replicas += 1
            if replicas >= majority:
                node.commit_index = candidate_index
                break
        self._advance_last_applied(node)
        return node.commit_index

    @override
    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts the committed log prefix into snapshot metadata."""
        node = self._node(node_id)
        if up_to_index <= node.last_included_index or up_to_index > node.commit_index:
            raise raft_lite.InvalidCompactionError(
                f"Node {node_id} received an invalid compaction index", node_id, up_to_index
            )
        compacted_term = self._term_at(node, up_to_index)
        if compacted_term is None:
            raise raft_lite.InvalidCompactionError(
                f"Node {node_id} received an invalid compaction index", node_id, up_to_index
            )
        node.last_included_index = up_to_index
        node.last_included_term = compacted_term
        node.log = [entry for entry in node.log if entry.index > up_to_index]

    # ------------------------------------------------------------------
    # Test-only inspection
    # ------------------------------------------------------------------

    @override
    @operation
    def node_ids(self) -> Sequence[str]:
        """Returns registered node identifiers in sorted order."""
        return sorted(self._nodes)

    @override
    @operation
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Returns whether an active partition exists between two nodes."""
        return _partition_key(node_a, node_b) in self._partitions

    @override
    @operation
    def get_role(self, node_id: str) -> raft_lite.NodeRole:
        """Returns the current role of a node."""
        return self._node(node_id).role

    @override
    @operation
    def get_current_term(self, node_id: str) -> int:
        """Returns the current term of a node."""
        return self._node(node_id).current_term

    @override
    @operation
    def get_commit_index(self, node_id: str) -> int:
        """Returns the commit index of a node."""
        return self._node(node_id).commit_index

    @override
    @operation
    def get_last_included_index(self, node_id: str) -> int:
        """Returns the snapshot boundary of a node."""
        return self._node(node_id).last_included_index

    @override
    @operation
    def get_last_log_index(self, node_id: str) -> int:
        """Returns the last log index, or the snapshot boundary when the log is empty."""
        return self._last_log_index(self._node(node_id))

    @override
    @operation
    def get_last_log_term(self, node_id: str) -> int:
        """Returns the last log term, or the snapshot term when the log is empty."""
        return self._last_log_term(self._node(node_id))

    @override
    @operation
    def has_quorum(self, node_id: str) -> bool:
        """Returns whether a node can reach a majority of registered nodes."""
        self._node(node_id)
        return self._reachable_count(node_id) >= self._majority()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T16:45:25Z
# LAST_CHANGED: 2026-11-18T16:40:17Z
# CHANGES:
# - [2026-11-18T16:38:02Z] [kind:new] [Lines: 3-7, 9-59, 63-527] Delta: Implement RaftClusterImpl singleton: node registration, symmetric partitions, elections/voting, proposals, log replication with backtracking, commit advancement, leadership transfer, append-entries log matching/truncation, and compaction. | Why: Realize contracted Raft-Lite consensus semantics with per-node state and quorum accounting.
# - [2026-11-18T16:40:17Z] [kind:fix] [Lines: 8, 60-62] Delta: Quarantine the never-queried self-reachability comparison in _reachable behind 'with unreachable:' per coverage feedback, preserving the defensive self-equal branch. | Why: Addresses coverage blame for unreachable self reachability logic without deleting the guard.
# COVERAGE_AUDIT: 2026-11-18T16:45:25Z
# QA_AUDIT: 2026-11-18T16:45:13Z
# --- END AUTOFAB METADATA ---

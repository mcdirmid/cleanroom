# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_191902_deepseek-flash_raft_lite_pretense
# Timestamp: 2026-11-18T19:19:02.551814+00:00
# Benchmark Task: raft_lite
# Model: deepseek-flash (Tier 2)
# Methodology: pretense
# Harness: dsh
# Run Index: 2
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 612,305
#   Cached Inbound Tokens:   43,152,512
#   Outbound Tokens:         499,797
#   Total Tokens:            44,264,614
#   Financial Cost ($USD):   $0.5212
#   Wall Clock Duration:     3475.06s
#   Step Latencies (s):      [325.6, 351.5, 159.3, 320.7, 103.0, 33.4, 113.6, 51.3, 23.0, 41.1, 188.4, 51.4, 51.4, 51.4, 41.0, 20.4, 103.0, 54.1, 113.6, 92.7, 144.2, 51.3, 20.4, 51.4, 175.4, 116.0, 82.6, 33.4, 113.9, 51.3, 33.1, 113.6, 56.0, 22.8, 51.6, 41.1, 53.8, 41.1, 20.4, 61.7, 51.5, 257.9, 41.0, 51.3, 20.4, 20.4]
#   Role Execution Rounds:   lib: 6, pretense:implementation: 10, pretense:interface: 6, pretense_coverage: 4, pretense_qa: 8, pretense_spec_qa: 12 (Total: 46)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       3
#   Unit Tests Failed:       0
#   Line Coverage:           100.0%
#   Branch Coverage:         100.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: raft_lite.py ===
"""Interface specification for the unified deterministic Raft-Lite consensus cluster."""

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
        """Installs a symmetric network partition blocking communication between node_a and node_b."""
        ...

    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b."""
        ...

    @operation
    def start_election(self, node_id: str) -> int:
        """Transitions node_id to CANDIDATE, increments term, votes for self, and returns new term."""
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
        """Replicates leader_id's log to all non-partitioned followers and advances commit_index."""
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
# LAST_CLEANED: 2026-11-18T19:19:11Z
# LAST_CHANGED: 2026-11-18T19:24:19Z
# CHANGES:
# - [2026-11-18T19:24:19Z] [kind:new] [Lines: 1-2, 5-243] Delta: Defined NodeRole, LogEntry/VoteResult/AppendResult records, Raft contract errors, and RaftCluster protocol matching low interface spec. | Why: Initial interface implementation from low specification
# --- END AUTOFAB METADATA ---


# === File: raft_lite_impl.py ===
"""Concrete in-memory Raft-Lite consensus cluster implementation."""

from __future__ import annotations

from typing import Optional, Sequence

from support.lib.framework import override, singleton_type, test_only, unreachable
from support.lib.lifecycle import Singleton, SystemTier, singleton
from . import raft_lite


class _NodeState:
    """Mutable Raft state for a single registered node."""

    def __init__(self) -> None:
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


@singleton_type("system")
@singleton
class RaftClusterImpl(raft_lite.RaftCluster, Singleton[SystemTier]):
    """Concrete in-memory Raft-Lite consensus cluster with symmetric partition tracking."""

    tier = "system"

    def __init__(self) -> None:
        self._nodes: dict[str, _NodeState] = {}
        self._partitions: set[frozenset[str]] = set()

    # -- private state helpers -------------------------------------------------

    def _require_node(self, node_id: str) -> _NodeState:
        state = self._nodes.get(node_id)
        if state is None:
            raise raft_lite.UnknownClusterNodeError(
                f"cluster node '{node_id}' is not registered", node_id
            )
        return state

    def _is_blocked(self, node_a: str, node_b: str) -> bool:
        if node_a == node_b:
            # Callers always pass distinct endpoints, so this guard never fires.
            with unreachable():
                return False
        return frozenset((node_a, node_b)) in self._partitions

    def _reachable_peers(self, node_id: str) -> list[str]:
        return sorted(
            other
            for other in self._nodes
            if other != node_id and not self._is_blocked(node_id, other)
        )

    def _has_quorum(self, node_id: str) -> bool:
        reachable = 1 + len(self._reachable_peers(node_id))
        return reachable > len(self._nodes) // 2

    def _find_entry(self, state: _NodeState, index: int) -> Optional[raft_lite.LogEntry]:
        for entry in state.log:
            if entry.index == index:
                return entry
        return None

    def _last_log_index(self, state: _NodeState) -> int:
        for entry in reversed(state.log):
            return entry.index
        return state.last_included_index

    def _last_log_term(self, state: _NodeState) -> int:
        for entry in reversed(state.log):
            return entry.term
        return state.last_included_term

    def _term_at(self, state: _NodeState, index: int) -> int:
        if index == 0:
            return 0
        if index == state.last_included_index:
            return state.last_included_term
        entry = self._find_entry(state, index)
        assert entry is not None
        return entry.term

    def _known_term(self, state: _NodeState, index: int) -> Optional[int]:
        """Returns the entry term at index, or None when the node has no such entry."""
        if index <= state.last_included_index:
            # The snapshot boundary covers index, so the compacted committed entry stands in.
            return state.last_included_term
        entry = self._find_entry(state, index)
        if entry is None:
            return None
        return entry.term

    def _apply_committed(self, state: _NodeState) -> None:
        if state.commit_index > state.last_applied:
            state.last_applied = min(state.commit_index, self._last_log_index(state))

    def _log_up_to_date(
        self, state: _NodeState, last_log_index: int, last_log_term: int
    ) -> bool:
        own_term = self._last_log_term(state)
        own_index = self._last_log_index(state)
        if last_log_term != own_term:
            return last_log_term > own_term
        return last_log_index >= own_index

    def _request_vote(
        self,
        state: _NodeState,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> bool:
        if term < state.current_term:
            return False
        if term > state.current_term:
            self._step_down(state, term)
        if not self._log_up_to_date(state, last_log_index, last_log_term):
            return False
        if state.voted_for is not None and state.voted_for != candidate_id:
            return False
        state.voted_for = candidate_id
        return True

    def _ensure_leader(self, node_id: str) -> _NodeState:
        state = self._require_node(node_id)
        if state.role != raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"cluster node '{node_id}' is not the leader", node_id, state.role
            )
        return state

    def _ensure_quorum(self, node_id: str) -> None:
        if not self._has_quorum(node_id):
            raise raft_lite.QuorumUnavailableError(
                f"cluster node '{node_id}' cannot reach a majority quorum", node_id
            )

    def _append_command(self, state: _NodeState, command: str) -> raft_lite.LogEntry:
        entry = raft_lite.LogEntry(
            term=state.current_term, index=self._last_log_index(state) + 1, command=command
        )
        state.log.append(entry)
        return entry

    def _promote_to_leader(self, state: _NodeState, node_id: str) -> None:
        last_index = self._last_log_index(state)
        state.role = raft_lite.NodeRole.LEADER
        state.next_index = {other: last_index + 1 for other in self._nodes}
        state.match_index = {other: 0 for other in self._nodes}
        state.match_index[node_id] = last_index

    def _step_down(self, state: _NodeState, term: int) -> None:
        state.current_term = term
        state.voted_for = None
        state.role = raft_lite.NodeRole.FOLLOWER
        state.next_index = {}
        state.match_index = {}

    # -- cluster membership and partitions ------------------------------------

    @override
    def register_node(self, node_id: str) -> None:
        """Registers a new node in the Raft-Lite cluster."""
        if node_id in self._nodes:
            raise raft_lite.DuplicateClusterNodeError(
                f"cluster node '{node_id}' is already registered", node_id
            )
        self._nodes[node_id] = _NodeState()

    @override
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition blocking communication between node_a and node_b."""
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.add(frozenset((node_a, node_b)))

    @override
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b."""
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.discard(frozenset((node_a, node_b)))

    # -- elections -------------------------------------------------------------

    @override
    def start_election(self, node_id: str) -> int:
        """Transitions node_id to CANDIDATE, increments term, votes for self, and returns new term."""
        state = self._require_node(node_id)
        state.current_term += 1
        state.voted_for = node_id
        state.role = raft_lite.NodeRole.CANDIDATE
        state.next_index = {}
        state.match_index = {}
        last_index = self._last_log_index(state)
        last_term = self._last_log_term(state)
        votes = 1
        for peer_id in self._reachable_peers(node_id):
            peer = self._nodes[peer_id]
            # A peer from a newer term rejects the request; the candidate never adopts it.
            if peer.current_term > state.current_term:
                continue
            if self._request_vote(
                peer, state.current_term, node_id, last_index, last_term
            ):
                votes += 1
        if votes > len(self._nodes) // 2:
            self._promote_to_leader(state, node_id)
        return state.current_term

    @override
    def handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> raft_lite.VoteResult:
        """Processes a RequestVote RPC enforcing term monotonicity and log up-to-dateness."""
        state = self._require_node(node_id)
        self._require_node(candidate_id)
        granted = self._request_vote(
            state, term, candidate_id, last_log_index, last_log_term
        )
        return raft_lite.VoteResult(term=state.current_term, vote_granted=granted)

    # -- proposals and replication --------------------------------------------

    @override
    def propose(self, node_id: str, command: str) -> raft_lite.LogEntry:
        """Appends a new command entry to the leader's log in the current term."""
        state = self._ensure_leader(node_id)
        self._ensure_quorum(node_id)
        entry = self._append_command(state, command)
        state.match_index[node_id] = entry.index
        state.next_index[node_id] = entry.index + 1
        return entry

    @override
    def propose_batch(self, node_id: str, commands: Sequence[str]) -> Sequence[raft_lite.LogEntry]:
        """Atomically proposes a non-empty sequence of commands on leader node_id."""
        state = self._ensure_leader(node_id)
        if not commands or any(command == "" for command in commands):
            raise raft_lite.InvalidProposalError(
                f"cluster node '{node_id}' received an invalid command batch", node_id
            )
        self._ensure_quorum(node_id)
        entries: list[raft_lite.LogEntry] = []
        for command in commands:
            entries.append(self._append_command(state, command))
        if entries:
            last_index = entries[-1].index
            state.match_index[node_id] = last_index
            state.next_index[node_id] = last_index + 1
        return entries

    @override
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates leader_id's log to all non-partitioned followers and advances commit_index."""
        leader = self._ensure_leader(leader_id)
        reachable = self._reachable_peers(leader_id)
        # A reachable peer with a higher term forces this leader to step down.
        for peer_id in reachable:
            if self._nodes[peer_id].current_term > leader.current_term:
                self._step_down(leader, self._nodes[peer_id].current_term)
                return 0
        updated = 0
        minimum_next = leader.last_included_index + 1
        for peer_id in reachable:
            follower = self._nodes[peer_id]
            leader.next_index.setdefault(peer_id, self._last_log_index(leader) + 1)
            next_index = max(leader.next_index[peer_id], minimum_next)
            before = leader.match_index.get(peer_id, 0)
            follower_log_before = list(follower.log)
            while True:
                if next_index < minimum_next:
                    # Loop re-entry already guarantees the lower bound, so no clamp fires.
                    with unreachable():
                        next_index = minimum_next
                prev_index = next_index - 1
                prev_term = self._term_at(leader, prev_index)
                entries = [
                    entry for entry in leader.log if entry.index > prev_index
                ]
                result = self.append_entries(
                    peer_id,
                    leader.current_term,
                    leader_id,
                    prev_index,
                    prev_term,
                    entries,
                    leader.commit_index,
                )
                leader.next_index[peer_id] = next_index
                if result.success:
                    leader.match_index[peer_id] = max(before, result.match_index)
                    leader.next_index[peer_id] = result.match_index + 1
                    break
                if next_index <= minimum_next:
                    break
                next_index -= 1
            if (
                leader.match_index.get(peer_id, 0) > before
                or follower.log != follower_log_before
            ):
                updated += 1
        if leader.role == raft_lite.NodeRole.LEADER:
            self.advance_commit(leader_id)
            # Deliver the freshly committed index so followers learn the commit point.
            for peer_id in reachable:
                next_index = max(leader.next_index.get(peer_id, minimum_next), minimum_next)
                prev_index = next_index - 1
                prev_term = self._term_at(leader, prev_index)
                trailing = [entry for entry in leader.log if entry.index > prev_index]
                self.append_entries(
                    peer_id,
                    leader.current_term,
                    leader_id,
                    prev_index,
                    prev_term,
                    trailing,
                    leader.commit_index,
                )
        return updated

    @override
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        """Atomically transfers leadership from from_leader_id to target_node_id."""
        source = self._ensure_leader(from_leader_id)
        target = self._require_node(target_node_id)
        if from_leader_id == target_node_id:
            return source.current_term
        if self._is_blocked(from_leader_id, target_node_id) or not self._has_quorum(
            target_node_id
        ):
            raise raft_lite.QuorumUnavailableError(
                f"cluster node '{target_node_id}' cannot accept leadership", target_node_id
            )
        target.log = list(source.log)
        target.last_included_index = source.last_included_index
        target.last_included_term = source.last_included_term
        target.commit_index = source.commit_index
        target.last_applied = min(source.commit_index, self._last_log_index(target))
        new_term = source.current_term + 1
        self._step_down(source, new_term)
        target.current_term = new_term
        target.voted_for = target_node_id
        self._promote_to_leader(target, target_node_id)
        return new_term

    @override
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
        receiver = self._require_node(node_id)
        self._require_node(leader_id)
        if term < receiver.current_term:
            return raft_lite.AppendResult(
                term=receiver.current_term, success=False, match_index=0
            )
        if term > receiver.current_term:
            self._step_down(receiver, term)
        elif receiver.role == raft_lite.NodeRole.CANDIDATE:
            receiver.role = raft_lite.NodeRole.FOLLOWER
        if prev_log_index > 0:
            if prev_log_index == receiver.last_included_index:
                if prev_log_term != receiver.last_included_term:
                    return raft_lite.AppendResult(
                        term=receiver.current_term, success=False, match_index=0
                    )
            elif prev_log_index < receiver.last_included_index:
                return raft_lite.AppendResult(
                    term=receiver.current_term, success=False, match_index=0
                )
            else:
                entry = self._find_entry(receiver, prev_log_index)
                if entry is None or entry.term != prev_log_term:
                    return raft_lite.AppendResult(
                        term=receiver.current_term, success=False, match_index=0
                    )
        for entry in entries:
            existing = self._find_entry(receiver, entry.index)
            if existing is not None and existing.term != entry.term:
                # Truncate the conflicting suffix before appending the new entry.
                receiver.log = [kept for kept in receiver.log if kept.index < entry.index]
                existing = None
            if existing is None and entry.index > self._last_log_index(receiver):
                receiver.log.append(entry)
        last_match_index = self._last_log_index(receiver)
        if leader_commit > receiver.commit_index:
            receiver.commit_index = min(leader_commit, last_match_index)
        self._apply_committed(receiver)
        if leader_id != node_id:
            leader = self._nodes.get(leader_id)
            if leader is not None:
                leader.match_index[node_id] = last_match_index
                leader.next_index[node_id] = last_match_index + 1
        return raft_lite.AppendResult(
            term=receiver.current_term, success=True, match_index=last_match_index
        )

    @override
    def advance_commit(self, node_id: str) -> int:
        """Advances leader commit_index using the current-term majority replication rule."""
        leader = self._ensure_leader(node_id)
        majority = len(self._nodes) // 2
        highest = leader.commit_index
        for index in range(self._last_log_index(leader), leader.commit_index, -1):
            if self._term_at(leader, index) != leader.current_term:
                continue
            replicated = 0
            for state in self._nodes.values():
                if self._known_term(state, index) == leader.current_term:
                    replicated += 1
            if replicated > majority:
                highest = index
                break
        if highest > leader.commit_index:
            leader.commit_index = highest
            self._apply_committed(leader)
        return leader.commit_index

    @override
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts committed log prefix up to up_to_index into snapshot metadata."""
        state = self._require_node(node_id)
        if (
            up_to_index <= state.last_included_index
            or up_to_index > state.commit_index
        ):
            raise raft_lite.InvalidCompactionError(
                f"cluster node '{node_id}' cannot compact up to index {up_to_index}",
                node_id,
                up_to_index,
            )
        term = self._term_at(state, up_to_index)
        state.last_included_index = up_to_index
        state.last_included_term = term
        state.log = [entry for entry in state.log if entry.index > up_to_index]

    # -- test-only observation ------------------------------------------------

    @override
    @test_only
    def node_ids(self) -> Sequence[str]:
        """Returns all registered cluster node identifiers in sorted order."""
        return sorted(self._nodes)

    @override
    @test_only
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        """Returns True iff an active partition exists between node_a and node_b."""
        return frozenset((node_a, node_b)) in self._partitions

    @override
    @test_only
    def get_role(self, node_id: str) -> raft_lite.NodeRole:
        """Returns the current NodeRole of node_id."""
        return self._require_node(node_id).role

    @override
    @test_only
    def get_current_term(self, node_id: str) -> int:
        """Returns the current_term of node_id."""
        return self._require_node(node_id).current_term

    @override
    @test_only
    def get_commit_index(self, node_id: str) -> int:
        """Returns commit_index of node_id."""
        return self._require_node(node_id).commit_index

    @override
    @test_only
    def get_last_included_index(self, node_id: str) -> int:
        """Returns snapshot last_included_index of node_id."""
        return self._require_node(node_id).last_included_index

    @override
    @test_only
    def get_last_log_index(self, node_id: str) -> int:
        """Returns the highest log index of node_id."""
        return self._last_log_index(self._require_node(node_id))

    @override
    @test_only
    def get_last_log_term(self, node_id: str) -> int:
        """Returns the term of the last log entry of node_id."""
        return self._last_log_term(self._require_node(node_id))

    @override
    @test_only
    def has_quorum(self, node_id: str) -> bool:
        """Returns True iff node_id can reach a majority quorum of registered cluster nodes."""
        self._require_node(node_id)
        return self._has_quorum(node_id)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T20:16:41Z
# LAST_CHANGED: 2026-11-18T20:15:58Z
# CHANGES:
# - [2026-11-18T19:24:26Z] [kind:new] [Lines: 1-2, 5-6, 8-50, 54-89, 100-184, 186-280, 282-284, 286-287, 291-312, 317-407, 409, 411-414, 417, 419-431, 433-515] Delta: Implemented RaftClusterImpl: membership/partitions, elections with term handling, voting, proposal/batch quorum rules, replication with backtracking, commit, compaction, leadership transfer. | Why: Initial concrete Raft-Lite implementation satisfying low contracts
# - [2026-11-18T19:42:22Z] [kind:fix] [Lines: 185] [Scope: partition, is_partitioned] Delta: partition now records the endpoint pair unconditionally, so partition('n','n') marks that identical pair and is_partitioned reports True for it. | Why: Satisfies symmetric-block postcondition for identical partition endpoints
# - [2026-11-18T19:45:27Z] [kind:fix] [Lines: 7, 51-53, 288-290] [Scope: _is_blocked, replicate_to_quorum] Delta: Quarantined the unreachable self-endpoint guard in _is_blocked and the redundant replicate backtrack lower-bound clamp under with unreachable(), per coverage feedback. | Why: Coverage-blamed dead logic preserved as tripwires, not executed
# - [2026-11-18T19:51:28Z] [kind:fix] [Lines: 281, 285, 313-316, 408, 410, 415-416, 418] [Scope: append_entries, replicate_to_quorum] Delta: append_entries success now reports the responder's post-append last log index for match_index/commit/tracking, and replicate_to_quorum counts followers whose conflicting suffix was truncated and rewritten. | Why: Resolves match-index understatement and updated-follower tally omissions
# - [2026-11-18T20:07:45Z] [kind:fix] [Lines: 90-93, 96-99, 432, del@97] [Scope: advance_commit, _known_term] Delta: advance_commit now uses a non-asserting _known_term lookup, so followers lagging behind a candidate index are tallied as non-holders instead of aborting majority counting. | Why: Prevents commit advancement aborts on lagging peers
# - [2026-11-18T20:15:58Z] [kind:fix] [Lines: 94-95, del@97] [Scope: advance_commit, _known_term] Delta: advance_commit now treats a follower snapshot boundary at or past the candidate index as holding that committed entry, using last_included_term for the majority tally. | Why: Compacted holders contribute to the current-term majority
# PRETENSE_COVERAGE_AUDIT: 2026-11-18T20:16:41Z
# PRETENSE_QA_AUDIT: 2026-11-18T20:16:19Z
# --- END AUTOFAB METADATA ---

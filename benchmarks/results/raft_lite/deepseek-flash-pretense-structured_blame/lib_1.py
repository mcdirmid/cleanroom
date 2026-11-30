# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_165144_deepseek-flash_raft_lite_pretense
# Timestamp: 2026-11-18T16:51:44.674806+00:00
# Benchmark Task: raft_lite
# Model: deepseek-flash (Tier 2)
# Methodology: pretense
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,138,073
#   Cached Inbound Tokens:   57,546,112
#   Outbound Tokens:         737,914
#   Total Tokens:            59,422,099
#   Financial Cost ($USD):   $0.7861
#   Wall Clock Duration:     5454.26s
#   Step Latencies (s):      [200.4, 277.7, 65.5, 102.7, 226.1, 22.6, 125.6, 92.5, 22.6, 61.6, 115.2, 43.1, 20.4, 189.5, 43.3, 55.9, 22.7, 51.5, 30.7, 53.5, 51.3, 22.6, 246.9, 45.6, 22.7, 247.2, 82.2, 22.7, 113.0, 51.3, 43.3, 41.1, 41.0, 43.4, 86.5, 22.7, 205.9, 30.6, 51.3, 43.3, 86.7, 22.7, 41.1, 20.4, 10.1, 226.6, 43.4, 51.5, 144.5, 159.4, 96.9, 22.7, 41.1, 30.6, 51.2, 22.6, 41.1, 352.3, 30.7, 20.4, 20.4, 53.7, 64.0, 72.1, 61.5, 41.0, 51.4, 61.6, 43.4, 51.5, 56.0, 43.6, 257.7, 154.5, 30.7, 41.0, 20.4, 41.1, 41.0, 257.6, 10.1, 20.4]
#   Role Execution Rounds:   lib: 5, pretense:implementation: 20, pretense:interface: 16, pretense_coverage: 4, pretense_qa: 10, pretense_spec_qa: 27 (Total: 82)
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
"""Interface specification for the deterministic single-process Raft-Lite cluster."""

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
    """Raised when a compaction boundary index is invalid."""

    node_id: str
    up_to_index: int


@data_type
@dataclass
class InvalidProposalError(RaftError):
    """Raised when a proposal batch is empty or contains an empty command."""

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
# LAST_CLEANED: 2026-11-18T16:51:52Z
# LAST_CHANGED: 2026-11-18T16:55:00Z
# CHANGES:
# - [2026-11-18T16:55:00Z] [kind:new] [Lines: 1-2, 5-234] Delta: Add Raft-Lite interface module: NodeRole, LogEntry/VoteResult/AppendResult records, error hierarchy, and RaftCluster protocol. | Why: Realize low-level interface contract with concrete data types and abstract protocol.
# --- END AUTOFAB METADATA ---


# === File: raft_lite_impl.py ===
"""Concrete implementation of the deterministic single-process Raft-Lite cluster."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Set, Tuple

from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import Singleton, SystemTier, singleton
from . import raft_lite


def _pair(node_a: str, node_b: str) -> Tuple[str, str]:
    """Returns a canonical ordering for a symmetric node pair."""
    return (node_a, node_b) if node_a <= node_b else (node_b, node_a)


@singleton
class RaftClusterImpl(raft_lite.RaftCluster, Singleton[SystemTier]):
    """In-memory Raft-Lite consensus cluster with symmetric partition tracking."""

    tier = "system"

    def __init__(self) -> None:
        self._roles: Dict[str, raft_lite.NodeRole] = {}
        self._terms: Dict[str, int] = {}
        self._voted_for: Dict[str, Optional[str]] = {}
        self._logs: Dict[str, List[raft_lite.LogEntry]] = {}
        self._commit_index: Dict[str, int] = {}
        self._last_applied: Dict[str, int] = {}
        self._last_included_index: Dict[str, int] = {}
        self._last_included_term: Dict[str, int] = {}
        self._partitions: Set[Tuple[str, str]] = set()
        self._match_index: Dict[str, Dict[str, int]] = {}
        self._next_index: Dict[str, Dict[str, int]] = {}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _require_node(self, node_id: str) -> None:
        if node_id not in self._roles:
            raise raft_lite.UnknownClusterNodeError(
                f"unknown cluster node: {node_id}", node_id
            )

    def _require_leader(self, node_id: str) -> None:
        self._require_node(node_id)
        if self._roles[node_id] is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"node {node_id} is not the leader",
                node_id,
                self._roles[node_id],
            )

    def _connected(self, node_a: str, node_b: str) -> bool:
        return _pair(node_a, node_b) not in self._partitions

    def _last_log_index(self, node_id: str) -> int:
        log = self._logs[node_id]
        if log:
            return log[-1].index
        return self._last_included_index[node_id]

    def _last_log_term(self, node_id: str) -> int:
        log = self._logs[node_id]
        if log:
            return log[-1].term
        return self._last_included_term[node_id]

    def _term_at(self, node_id: str, index: int) -> Optional[int]:
        """Resolves the term of a log index, including the snapshot boundary."""
        if index == 0:
            return 0
        if index == self._last_included_index[node_id]:
            return self._last_included_term[node_id]
        if index < self._last_included_index[node_id]:
            return None
        for entry in self._logs[node_id]:
            if entry.index == index:
                return entry.term
        return None

    def _reachable_nodes(self, node_id: str) -> List[str]:
        return [
            peer
            for peer in self._roles
            if peer == node_id or self._connected(node_id, peer)
        ]

    def _init_leader_tracking(self, node_id: str) -> None:
        last_index = self._last_log_index(node_id)
        matches: Dict[str, int] = {}
        nexts: Dict[str, int] = {}
        for peer in self._roles:
            if peer == node_id:
                matches[peer] = last_index
            else:
                matches[peer] = 0
            nexts[peer] = last_index + 1
        self._match_index[node_id] = matches
        self._next_index[node_id] = nexts

    def _sync_follower(self, leader_id: str, follower_id: str) -> bool:
        """Replicates leader entries to one follower using conflict backtracking.

        Returns True when the follower log was brought into agreement with the
        leader and False when the leader stepped down or the follower could not
        be synchronized.
        """
        leader_term = self._terms[leader_id]
        matches = self._match_index.setdefault(leader_id, {})
        nexts = self._next_index.setdefault(leader_id, {})
        next_index = nexts.get(follower_id, self._last_log_index(leader_id) + 1)
        floor = self._last_included_index[leader_id] + 1
        synced = False

        while next_index >= floor:
            prev_index = next_index - 1
            prev_term = self._term_at(leader_id, prev_index)
            if prev_term is None:
                # The floor bounds the predecessor to the contiguous log range,
                # so an unresolved term cannot occur at runtime.
                with unreachable:
                    break
            entries = [
                entry
                for entry in self._logs[leader_id]
                if entry.index >= next_index
            ]
            result = self.append_entries(
                follower_id,
                leader_term,
                leader_id,
                prev_index,
                prev_term,
                entries,
                self._commit_index[leader_id],
            )
            if result.success:
                matches[follower_id] = result.match_index
                nexts[follower_id] = result.match_index + 1
                synced = True
                break
            if result.term > self._terms[leader_id]:
                # A reachable peer reported a higher term; step down.
                self._terms[leader_id] = result.term
                self._voted_for[leader_id] = None
                self._roles[leader_id] = raft_lite.NodeRole.FOLLOWER
                break
            next_index -= 1

        return synced

    # ------------------------------------------------------------------
    # Cluster membership and partitions
    # ------------------------------------------------------------------

    @override
    @operation
    def register_node(self, node_id: str) -> None:
        if node_id in self._roles:
            raise raft_lite.DuplicateClusterNodeError(
                f"cluster node already registered: {node_id}", node_id
            )
        self._roles[node_id] = raft_lite.NodeRole.FOLLOWER
        self._terms[node_id] = 0
        self._voted_for[node_id] = None
        self._logs[node_id] = []
        self._commit_index[node_id] = 0
        self._last_applied[node_id] = 0
        self._last_included_index[node_id] = 0
        self._last_included_term[node_id] = 0

    @override
    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.add(_pair(node_a, node_b))

    @override
    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        self._require_node(node_a)
        self._require_node(node_b)
        self._partitions.discard(_pair(node_a, node_b))

    # ------------------------------------------------------------------
    # Elections and voting
    # ------------------------------------------------------------------

    @override
    @operation
    def start_election(self, node_id: str) -> int:
        self._require_node(node_id)
        self._terms[node_id] += 1
        self._voted_for[node_id] = node_id
        self._roles[node_id] = raft_lite.NodeRole.CANDIDATE
        term = self._terms[node_id]

        last_index = self._last_log_index(node_id)
        last_term = self._last_log_term(node_id)
        votes = 1
        for peer in sorted(self._roles):
            if peer == node_id or not self._connected(node_id, peer):
                continue
            result = self.handle_request_vote(
                peer, term, node_id, last_index, last_term
            )
            if result.vote_granted:
                votes += 1

        # The election keeps its own incremented term and candidate role;
        # only an immediate majority of granted votes promotes the candidate.
        if votes > len(self._roles) // 2:
            self._roles[node_id] = raft_lite.NodeRole.LEADER
            self._init_leader_tracking(node_id)
        return self._terms[node_id]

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
        self._require_node(node_id)
        self._require_node(candidate_id)

        # Stale candidates are rejected without touching local state.
        if term < self._terms[node_id]:
            return raft_lite.VoteResult(self._terms[node_id], False)

        # A newer term forces a follower role and clears any prior vote.
        if term > self._terms[node_id]:
            self._terms[node_id] = term
            self._roles[node_id] = raft_lite.NodeRole.FOLLOWER
            self._voted_for[node_id] = None

        voted_for = self._voted_for[node_id]
        if voted_for is not None and voted_for != candidate_id:
            return raft_lite.VoteResult(self._terms[node_id], False)

        own_term = self._last_log_term(node_id)
        own_index = self._last_log_index(node_id)
        up_to_date = last_log_term > own_term or (
            last_log_term == own_term and last_log_index >= own_index
        )
        if not up_to_date:
            return raft_lite.VoteResult(self._terms[node_id], False)

        self._voted_for[node_id] = candidate_id
        return raft_lite.VoteResult(self._terms[node_id], True)

    # ------------------------------------------------------------------
    # Proposal and replication
    # ------------------------------------------------------------------

    @override
    @operation
    def propose(self, node_id: str, command: str) -> raft_lite.LogEntry:
        self._require_leader(node_id)
        if not self.has_quorum(node_id):
            raise raft_lite.QuorumUnavailableError(
                f"leader {node_id} cannot reach a majority quorum", node_id
            )
        entry = raft_lite.LogEntry(
            term=self._terms[node_id],
            index=self._last_log_index(node_id) + 1,
            command=command,
        )
        self._logs[node_id].append(entry)
        matches = self._match_index.setdefault(node_id, {})
        matches[node_id] = entry.index
        return entry

    @override
    @operation
    def propose_batch(
        self, node_id: str, commands: Sequence[str]
    ) -> Sequence[raft_lite.LogEntry]:
        self._require_node(node_id)
        if self._roles[node_id] is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"node {node_id} is not the leader",
                node_id,
                self._roles[node_id],
            )
        # Validate the whole batch before mutating the log.
        if not commands or any(not command for command in commands):
            raise raft_lite.InvalidProposalError(
                f"leader {node_id} received an invalid proposal batch", node_id
            )
        if not self.has_quorum(node_id):
            raise raft_lite.QuorumUnavailableError(
                f"leader {node_id} cannot reach a majority quorum", node_id
            )

        entries: List[raft_lite.LogEntry] = []
        index = self._last_log_index(node_id)
        for command in commands:
            index += 1
            entries.append(
                raft_lite.LogEntry(
                    term=self._terms[node_id], index=index, command=command
                )
            )
        self._logs[node_id].extend(entries)
        matches = self._match_index.setdefault(node_id, {})
        matches[node_id] = index
        return entries

    @override
    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        self._require_leader(leader_id)

        updated = 0
        for peer in sorted(self._roles):
            if peer == leader_id or not self._connected(leader_id, peer):
                continue
            if self._roles[leader_id] is not raft_lite.NodeRole.LEADER:
                # A prior peer reported a higher term and forced a step down.
                break
            previous_match = self._match_index.get(leader_id, {}).get(peer, 0)
            synced = self._sync_follower(leader_id, peer)
            if synced:
                current_match = self._match_index.get(leader_id, {}).get(peer, 0)
                if current_match > previous_match:
                    updated += 1

        if self._roles[leader_id] is raft_lite.NodeRole.LEADER:
            self.advance_commit(leader_id)
        return updated

    @override
    @operation
    def transfer_leadership(self, from_leader_id: str, target_node_id: str) -> int:
        self._require_node(from_leader_id)
        self._require_node(target_node_id)
        if self._roles[from_leader_id] is not raft_lite.NodeRole.LEADER:
            raise raft_lite.NotLeaderError(
                f"node {from_leader_id} is not the leader",
                from_leader_id,
                self._roles[from_leader_id],
            )

        # The handoff is refused while the target is unreachable or quorum-less.
        if (
            not self._connected(from_leader_id, target_node_id)
            or not self.has_quorum(target_node_id)
        ):
            raise raft_lite.QuorumUnavailableError(
                f"leadership transfer to {target_node_id} cannot reach quorum",
                from_leader_id,
            )

        if from_leader_id == target_node_id:
            return self._terms[from_leader_id]

        # Bring the target log up to date before promoting it.
        self._sync_follower(from_leader_id, target_node_id)

        new_term = self._terms[from_leader_id] + 1
        self._terms[from_leader_id] = new_term
        self._terms[target_node_id] = new_term
        self._voted_for[from_leader_id] = None
        self._voted_for[target_node_id] = None
        self._roles[from_leader_id] = raft_lite.NodeRole.FOLLOWER
        self._roles[target_node_id] = raft_lite.NodeRole.LEADER
        self._init_leader_tracking(target_node_id)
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
        self._require_node(node_id)
        self._require_node(leader_id)

        # Stale leaders cannot mutate receiver state.
        if term < self._terms[node_id]:
            return raft_lite.AppendResult(self._terms[node_id], False, 0)

        if term > self._terms[node_id]:
            self._terms[node_id] = term
            self._voted_for[node_id] = None
            self._roles[node_id] = raft_lite.NodeRole.FOLLOWER
        elif self._roles[node_id] is raft_lite.NodeRole.CANDIDATE:
            self._roles[node_id] = raft_lite.NodeRole.FOLLOWER

        # Log Matching: the preceding entry must exist with the same term.
        if prev_log_index > 0:
            resolved_term = self._term_at(node_id, prev_log_index)
            if resolved_term is None or resolved_term != prev_log_term:
                return raft_lite.AppendResult(self._terms[node_id], False, 0)

        # Truncate a conflicting suffix, then append the new entries.
        for entry in entries:
            existing_term = self._term_at(node_id, entry.index)
            if existing_term is not None and existing_term != entry.term:
                self._logs[node_id] = [
                    logged
                    for logged in self._logs[node_id]
                    if logged.index < entry.index
                ]
            existing_term = self._term_at(node_id, entry.index)
            if existing_term is None and entry.index > self._last_log_index(node_id):
                self._logs[node_id].append(entry)

        # The highest index proven to match is the last entry carried by this
        # RPC, or the agreed preceding index for a heartbeat. Index 0 acts as
        # the "nothing matched yet" sentinel and is never reported below zero.
        if entries:
            match_index = max(0, entries[-1].index)
        else:
            match_index = max(0, prev_log_index)

        # Advance the receiver commit index up to the leader's commitment,
        # never allowing the committed prefix to move backwards.
        if leader_commit > self._commit_index[node_id]:
            next_commit = min(leader_commit, match_index)
            if next_commit > self._commit_index[node_id]:
                self._commit_index[node_id] = next_commit
                self._last_applied[node_id] = next_commit

        matches = self._match_index.setdefault(leader_id, {})
        if match_index > matches.get(node_id, 0):
            matches[node_id] = match_index
        nexts = self._next_index.setdefault(leader_id, {})
        nexts[node_id] = match_index + 1

        return raft_lite.AppendResult(self._terms[node_id], True, match_index)

    @override
    @operation
    def advance_commit(self, node_id: str) -> int:
        self._require_leader(node_id)
        total = len(self._roles)
        own_last = self._last_log_index(node_id)
        matches = self._match_index.setdefault(node_id, {})
        matches[node_id] = own_last

        best = self._commit_index[node_id]
        for index in range(own_last, self._commit_index[node_id], -1):
            # Only entries from the current term may be committed directly.
            if self._term_at(node_id, index) != self._terms[node_id]:
                continue
            replicated = 0
            for peer in self._roles:
                if peer == node_id:
                    replicated += 1
                elif matches.get(peer, 0) >= index:
                    replicated += 1
            if replicated > total // 2:
                best = index
                break

        self._commit_index[node_id] = best
        if self._last_applied[node_id] < best:
            self._last_applied[node_id] = best
        return best

    @override
    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        self._require_node(node_id)
        if (
            up_to_index <= self._last_included_index[node_id]
            or up_to_index > self._commit_index[node_id]
        ):
            raise raft_lite.InvalidCompactionError(
                f"invalid compaction index {up_to_index} for node {node_id}",
                node_id,
                up_to_index,
            )
        compacted_term = self._term_at(node_id, up_to_index)
        self._last_included_index[node_id] = up_to_index
        self._last_included_term[node_id] = (
            compacted_term if compacted_term is not None else 0
        )
        self._logs[node_id] = [
            entry for entry in self._logs[node_id] if entry.index > up_to_index
        ]

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    @override
    @operation
    def node_ids(self) -> Sequence[str]:
        return sorted(self._roles)

    @override
    @operation
    def is_partitioned(self, node_a: str, node_b: str) -> bool:
        return _pair(node_a, node_b) in self._partitions

    @override
    @operation
    def get_role(self, node_id: str) -> raft_lite.NodeRole:
        self._require_node(node_id)
        return self._roles[node_id]

    @override
    @operation
    def get_current_term(self, node_id: str) -> int:
        self._require_node(node_id)
        return self._terms[node_id]

    @override
    @operation
    def get_commit_index(self, node_id: str) -> int:
        self._require_node(node_id)
        return self._commit_index[node_id]

    @override
    @operation
    def get_last_included_index(self, node_id: str) -> int:
        self._require_node(node_id)
        return self._last_included_index[node_id]

    @override
    @operation
    def get_last_log_index(self, node_id: str) -> int:
        self._require_node(node_id)
        return self._last_log_index(node_id)

    @override
    @operation
    def get_last_log_term(self, node_id: str) -> int:
        self._require_node(node_id)
        return self._last_log_term(node_id)

    @override
    @operation
    def has_quorum(self, node_id: str) -> bool:
        self._require_node(node_id)
        return len(self._reachable_nodes(node_id)) > len(self._roles) // 2

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T18:22:22Z
# LAST_CHANGED: 2026-11-18T18:15:42Z
# CHANGES:
# - [2026-11-18T16:55:06Z] [kind:new] [Lines: 1-2, 5-6, 8-120, 125-211, 215-422, 432, 437-513, 515-519, 521-525, 527-531, 533-537, 539-543, 545-549, 551] Delta: Implement Raft-Lite cluster: elections, voting, proposals, replication with backtracking, leadership transfer, log matching/compaction, and quorum tracking. | Why: Realize low-level implementation contract for deterministic Raft consensus.
# - [2026-11-18T17:13:07Z] [kind:fix] [Lines: 514, 520, 526, 532, 538, 544, 550] [Scope: get_role,get_current_term,get_commit_index,get_last_included_index,get_last_log_index,get_last_log_term,has_quorum] Delta: Guard every single-node introspection accessor (role, term, commit, snapshot, log index/term, quorum) with node registration validation. | Why: Unregistered access raises UnknownClusterNodeError instead of KeyError per feedback.
# - [2026-11-18T17:38:31Z] [kind:fix] [Lines: 423-431, 433-436] [Scope: append_entries] Delta: Clamp append_entries match index to >=0 and advance commit_index only when min(leader_commit, match) strictly exceeds current commit. | Why: Prevents commit and last_applied regression on degenerate prev index or stale RPCs.
# - [2026-11-18T17:45:00Z] [kind:fix] [Lines: 7, 121-124] [Scope: _sync_follower] Delta: Quarantine the provably unreachable unresolved-predecessor guard in the follower sync loop with a with-unreachable block instead of bare break. | Why: Resolves coverage blame while preserving defensive tripwire logic.
# - [2026-11-18T18:15:42Z] [kind:fix] [Lines: 212-214] [Scope: start_election] Delta: Remove higher-term peer step-down from start_election: election always returns its own incremented term and retains CANDIDATE unless an immediate majority grants votes. | Why: Aligns start_election with contracted increment/self-vote postcondition.
# PRETENSE_COVERAGE_AUDIT: 2026-11-18T18:22:22Z
# PRETENSE_QA_AUDIT: 2026-11-18T18:22:09Z
# --- END AUTOFAB METADATA ---

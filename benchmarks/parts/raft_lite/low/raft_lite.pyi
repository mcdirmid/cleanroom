"""Low-level interface specification for unified deterministic Raft-Lite consensus cluster."""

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
@dataclass(frozen=True)
class RaftError(Exception):
    """Base contract error for Raft-Lite consensus operations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str


@data_type
@dataclass(frozen=True)
class UnknownClusterNodeError(RaftError):
    """Raised when referencing an unregistered cluster node identifier.

    Args:
        message: Diagnostic description of the error.
        node_id: Unregistered node identifier.
    """

    node_id: str


@data_type
@dataclass(frozen=True)
class DuplicateClusterNodeError(RaftError):
    """Raised when registering a cluster node identifier that already exists.

    Args:
        message: Diagnostic description of the error.
        node_id: Colliding node identifier.
    """

    node_id: str


@data_type
@dataclass(frozen=True)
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
@dataclass(frozen=True)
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
@dataclass(frozen=True)
class InvalidProposalError(RaftError):
    """Raised when propose_batch receives an empty batch or an empty command.

    Args:
        message: Diagnostic description of the error.
        node_id: Target node identifier.
    """

    node_id: str


@data_type
@dataclass(frozen=True)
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

        PRECONDITIONS:
        - [slug:raft_lite.register.unique]: WHEN node_id is already registered, MUST raise DuplicateClusterNodeError.

        POSTCONDITIONS:
        - [slug:raft_lite.register.initial_follower]: MUST initialize node_id as FOLLOWER in term 0 with voted_for None, empty log, commit_index 0, last_applied 0, last_included_index 0, and last_included_term 0.
        """
        ...

    @operation
    def partition(self, node_a: str, node_b: str) -> None:
        """Installs a symmetric network partition blocking communication between node_a and node_b.

        Args:
            node_a: First registered node identifier.
            node_b: Second registered node identifier.

        PRECONDITIONS:
        - [slug:raft_lite.partition.known_nodes]: WHEN node_a or node_b is not registered, MUST raise UnknownClusterNodeError.

        POSTCONDITIONS:
        - [slug:raft_lite.partition.symmetric_block]: WHEN node_a == node_b, MUST be a no-op; OTHERWISE MUST mark node_a and node_b as symmetrically partitioned.
        """
        ...

    @operation
    def heal(self, node_a: str, node_b: str) -> None:
        """Removes any active network partition between node_a and node_b.

        Args:
            node_a: First registered node identifier.
            node_b: Second registered node identifier.

        PRECONDITIONS:
        - [slug:raft_lite.heal.known_nodes]: WHEN node_a or node_b is not registered, MUST raise UnknownClusterNodeError.

        POSTCONDITIONS:
        - [slug:raft_lite.heal.symmetric_clear]: MUST clear any partition between node_a and node_b.
        """
        ...

    @operation
    def start_election(self, node_id: str) -> int:
        """Transitions node_id to CANDIDATE, increments term, votes for self, and returns new term.

        Args:
            node_id: Registered node identifier starting an election.

        Returns:
            Updated current_term of node_id.

        PRECONDITIONS:
        - [slug:raft_lite.election.known_node]: WHEN node_id is not registered, MUST raise UnknownClusterNodeError.

        POSTCONDITIONS:
        - [slug:raft_lite.election.increment_and_self_vote]: MUST increment current_term by 1, set voted_for to node_id, and transition role to CANDIDATE (or LEADER if majority quorum immediately grants votes).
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

        PRECONDITIONS:
        - [slug:raft_lite.vote.known_nodes]: WHEN node_id or candidate_id is not registered, MUST raise UnknownClusterNodeError.

        POSTCONDITIONS:
        - [slug:raft_lite.vote.stale_term]: WHEN term < current_term, MUST return VoteResult with current_term and vote_granted False without mutating state.
        - [slug:raft_lite.vote.higher_term_step_down]: WHEN term > current_term, MUST update current_term to term, transition to FOLLOWER, and clear voted_for prior to evaluating the vote.
        - [slug:raft_lite.vote.up_to_date_grant]: WHEN term >= current_term, voted_for is None or candidate_id, and candidate log is at least as up-to-date as receiver log (last_log_term > own_last_term or equal term with last_log_index >= own_last_index), MUST record voted_for = candidate_id and return vote_granted True, else False.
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

        PRECONDITIONS:
        - [slug:raft_lite.propose.known_node]: WHEN node_id is not registered, MUST raise UnknownClusterNodeError.
        - [slug:raft_lite.propose.leader_only]: WHEN node_id role is not LEADER, MUST raise NotLeaderError.
        - [slug:raft_lite.propose.quorum_required]: WHEN node_id lacks reachable majority quorum, MUST raise QuorumUnavailableError.

        POSTCONDITIONS:
        - [slug:raft_lite.propose.append_entry]: WHEN node_id is LEADER with majority quorum, MUST append LogEntry(term=current_term, index=last_log_index + 1, command=command) and return it.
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

        PRECONDITIONS:
        - [slug:raft_lite.propose_batch.known_node]: WHEN node_id is not registered, MUST raise UnknownClusterNodeError.
        - [slug:raft_lite.propose_batch.leader_only]: WHEN node_id role is not LEADER, MUST raise NotLeaderError.
        - [slug:raft_lite.propose_batch.valid_commands]: WHEN commands is empty or any command is empty, MUST raise InvalidProposalError leaving the log unchanged.
        - [slug:raft_lite.propose_batch.quorum_required]: WHEN node_id lacks reachable majority quorum, MUST raise QuorumUnavailableError leaving the log unchanged.

        POSTCONDITIONS:
        - [slug:raft_lite.propose_batch.atomic_append]: WHEN valid, MUST atomically append contiguous LogEntry records in current_term for every command in commands and return them in order.
        """
        ...

    @operation
    def replicate_to_quorum(self, leader_id: str) -> int:
        """Replicates leader_id's log to all non-partitioned followers and advances commit_index.

        Args:
            leader_id: Leader node identifier.

        Returns:
            Count of reachable followers whose logs received new entries or updated match_index.

        PRECONDITIONS:
        - [slug:raft_lite.replicate.known_node]: WHEN leader_id is not registered, MUST raise UnknownClusterNodeError.
        - [slug:raft_lite.replicate.leader_only]: WHEN leader_id role is not LEADER, MUST raise NotLeaderError.

        POSTCONDITIONS:
        - [slug:raft_lite.replicate.sync_and_commit]: MUST replicate leader entries with conflict backtracking clamped at last_included_index + 1 to all non-partitioned followers (halting without counting a follower as synced if its snapshot boundary term conflicts), step down to FOLLOWER if any reachable peer has a higher term, advance commit_index when a majority holds a current-term entry while still leader, and return the count of followers updated prior to any step-down.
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

        PRECONDITIONS:
        - [slug:raft_lite.transfer.known_nodes]: WHEN from_leader_id or target_node_id is not registered, MUST raise UnknownClusterNodeError.
        - [slug:raft_lite.transfer.leader_only]: WHEN from_leader_id role is not LEADER, MUST raise NotLeaderError.
        - [slug:raft_lite.transfer.quorum_and_reachable]: WHEN from_leader_id and target_node_id are partitioned or target_node_id lacks majority quorum, MUST raise QuorumUnavailableError(node_id=target_node_id) leaving from_leader_id as LEADER in its current term and all logs unchanged.

        POSTCONDITIONS:
        - [slug:raft_lite.transfer.atomic_handoff]: WHEN from_leader_id equals target_node_id, MUST preserve from_leader_id as LEADER and return current_term; WHEN from_leader_id differs from target_node_id, MUST synchronize target_node_id's log with from_leader_id (preserving commit_index, discarding extra target suffixes, and reconciling snapshot boundaries), transition from_leader_id to FOLLOWER and target_node_id to LEADER in current_term + 1, and return current_term + 1.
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

        PRECONDITIONS:
        - [slug:raft_lite.append.known_nodes]: WHEN node_id or leader_id is not registered, MUST raise UnknownClusterNodeError.

        POSTCONDITIONS:
        - [slug:raft_lite.append.stale_term]: WHEN term < current_term, MUST return AppendResult(term=current_term, success=False, match_index=0) without mutating state.
        - [slug:raft_lite.append.step_down]: WHEN term > current_term, MUST update current_term to term, clear voted_for, and set role to FOLLOWER; WHEN term == current_term and role is CANDIDATE, MUST set role to FOLLOWER.
        - [slug:raft_lite.append.log_matching]: WHEN prev_log_index > 0 and receiver lacks an entry or snapshot boundary matching (prev_log_index, prev_log_term), MUST return AppendResult(term=current_term, success=False, match_index=0).
        - [slug:raft_lite.append.truncate_and_append]: WHEN Log Matching succeeds, MUST skip entries with index <= last_included_index without error, truncate any conflicting suffix entries before appending new entries, return match_index equal to last_new_index (entries[-1].index if entries is non-empty else prev_log_index), and advance commit_index to min(leader_commit, last_new_index) when leader_commit > commit_index.
        """
        ...

    @operation
    def advance_commit(self, node_id: str) -> int:
        """Advances leader commit_index using the current-term majority replication rule.

        Args:
            node_id: Leader node identifier.

        Returns:
            Updated commit_index of node_id.

        PRECONDITIONS:
        - [slug:raft_lite.commit.known_node]: WHEN node_id is not registered, MUST raise UnknownClusterNodeError.
        - [slug:raft_lite.commit.leader_only]: WHEN node_id role is not LEADER, MUST raise NotLeaderError.

        POSTCONDITIONS:
        - [slug:raft_lite.commit.figure8_majority]: MUST advance commit_index to the highest N > commit_index replicated on a majority of cluster nodes (counting followers with last_included_index >= N) whose entry term equals current_term.
        """
        ...

    @operation
    def compact_log(self, node_id: str, up_to_index: int) -> None:
        """Compacts committed log prefix up to up_to_index into snapshot metadata.

        Args:
            node_id: Registered node identifier.
            up_to_index: Highest log index to compact into snapshot.

        PRECONDITIONS:
        - [slug:raft_lite.compact.known_node]: WHEN node_id is not registered, MUST raise UnknownClusterNodeError.
        - [slug:raft_lite.compact.valid_bounds]: WHEN up_to_index <= last_included_index or up_to_index > commit_index, MUST raise InvalidCompactionError.

        POSTCONDITIONS:
        - [slug:raft_lite.compact.trim_prefix]: MUST update last_included_index to up_to_index and last_included_term to the compacted entry's term, and trim log entries with index <= up_to_index while preserving prev_log_index/prev_log_term checks against (last_included_index, last_included_term).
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
    def get_voted_for(self, node_id: str) -> Optional[str]:
        """Returns voted_for of node_id."""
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
    def get_last_included_term(self, node_id: str) -> int:
        """Returns snapshot last_included_term of node_id."""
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
    def get_log_entry(self, node_id: str, index: int) -> Optional[LogEntry]:
        """Returns the retained LogEntry at 1-based index of node_id, or None if compacted/absent."""
        ...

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

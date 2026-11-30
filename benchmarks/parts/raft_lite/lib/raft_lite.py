"""Interface definitions for unified deterministic Raft-Lite consensus cluster."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Optional, Protocol, Sequence
from support.lib.lifecycle import Singleton, SystemTier


class NodeRole(enum.Enum):
    """Consensus role of a Raft-Lite node."""

    FOLLOWER = "follower"
    CANDIDATE = "candidate"
    LEADER = "leader"


@dataclass(frozen=True)
class LogEntry:
    """Immutable replicated log entry."""

    term: int
    index: int
    command: str


@dataclass(frozen=True)
class VoteResult:
    """Outcome of a RequestVote RPC."""

    term: int
    vote_granted: bool


@dataclass(frozen=True)
class AppendResult:
    """Outcome of an AppendEntries RPC."""

    term: int
    success: bool
    match_index: int


@dataclass
class RaftError(Exception):
    """Base contract error for Raft-Lite consensus operations."""

    message: str

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


@dataclass
class UnknownClusterNodeError(RaftError):
    """Raised when referencing an unregistered cluster node identifier."""

    node_id: str


@dataclass
class DuplicateClusterNodeError(RaftError):
    """Raised when registering a cluster node identifier that already exists."""

    node_id: str


@dataclass
class NotLeaderError(RaftError):
    """Raised when a leader-only operation is invoked on a non-leader node."""

    node_id: str
    role: NodeRole


@dataclass
class InvalidCompactionError(RaftError):
    """Raised when compact_log receives an invalid compaction boundary index."""

    node_id: str
    up_to_index: int


@dataclass
class QuorumUnavailableError(RaftError):
    """Raised when a leader cannot reach a majority quorum."""

    node_id: str


class RaftCluster(Singleton[SystemTier], Protocol):
    """Deterministic single-process Raft-Lite consensus cluster with partition simulation."""

    def register_node(self, node_id: str) -> None: ...

    def partition(self, node_a: str, node_b: str) -> None: ...

    def heal(self, node_a: str, node_b: str) -> None: ...

    def start_election(self, node_id: str) -> int: ...

    def handle_request_vote(
        self,
        node_id: str,
        term: int,
        candidate_id: str,
        last_log_index: int,
        last_log_term: int,
    ) -> VoteResult: ...

    def propose(self, node_id: str, command: str) -> LogEntry: ...

    def append_entries(
        self,
        node_id: str,
        term: int,
        leader_id: str,
        prev_log_index: int,
        prev_log_term: int,
        entries: Sequence[LogEntry],
        leader_commit: int,
    ) -> AppendResult: ...

    def advance_commit(self, node_id: str) -> int: ...

    def compact_log(self, node_id: str, up_to_index: int) -> None: ...

    def node_ids(self) -> Sequence[str]: ...

    def is_partitioned(self, node_a: str, node_b: str) -> bool: ...

    def get_role(self, node_id: str) -> NodeRole: ...

    def get_current_term(self, node_id: str) -> int: ...

    def get_voted_for(self, node_id: str) -> Optional[str]: ...

    def get_commit_index(self, node_id: str) -> int: ...

    def get_last_included_index(self, node_id: str) -> int: ...

    def get_last_included_term(self, node_id: str) -> int: ...

    def get_last_log_index(self, node_id: str) -> int: ...

    def get_last_log_term(self, node_id: str) -> int: ...

    def get_log_entry(self, node_id: str, index: int) -> Optional[LogEntry]: ...

    def has_quorum(self, node_id: str) -> bool: ...

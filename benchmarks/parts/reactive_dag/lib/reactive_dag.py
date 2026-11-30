"""Interface definitions for the incremental reactive DAG and memoization engine."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Callable, Collection, Protocol, Sequence
from support.lib.lifecycle import Singleton, SystemTier


class BatchMode(enum.Enum):
    """Batch transaction state for a reactive graph."""

    IDLE = "idle"
    ACTIVE = "active"


@dataclass
class ReactiveError(Exception):
    """Base exception for reactive DAG contract errors."""

    message: str

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


@dataclass
class UnknownNodeError(ReactiveError):
    """Raised when referencing an unregistered node or missing dependency."""

    node_id: str


@dataclass
class DuplicateNodeError(ReactiveError):
    """Raised when defining a node identifier that already exists."""

    node_id: str


@dataclass
class CyclicDependencyError(ReactiveError):
    """Raised when a node definition introduces a directed dependency cycle."""

    node_id: str


@dataclass
class BatchStateError(ReactiveError):
    """Raised when committing or rolling back a batch while no batch is active."""


class ReactiveGraph(Singleton[SystemTier], Protocol):
    """Incremental reactive DAG engine with early cutoff, diamond glitch-freedom, and batching."""

    def set_input(self, node_id: str, value: int) -> None: ...

    def define_node(
        self,
        node_id: str,
        deps: Sequence[str],
        compute: Callable[[Sequence[int]], int],
    ) -> None: ...

    def evaluate(self, node_id: str) -> int: ...

    def invalidate(self, node_id: str) -> None: ...

    def begin_batch(self) -> None: ...

    def commit_batch(self) -> None: ...

    def rollback_batch(self) -> None: ...

    @property
    def batch_mode(self) -> BatchMode: ...

    def registered_nodes(self) -> Collection[str]: ...

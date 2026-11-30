"""Low-level specification for the incremental reactive DAG and memoization engine."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Callable, Collection, Protocol, Sequence
from support.lib.framework import data_type, operation, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier


class BatchMode(enum.Enum):
    """Batch transaction state for a reactive graph."""

    IDLE = "idle"
    ACTIVE = "active"


@data_type
@dataclass(frozen=True)
class ReactiveError(Exception):
    """Base exception for reactive DAG contract errors.

    Args:
        message: Diagnostic description of the error.
    """

    message: str


@data_type
@dataclass(frozen=True)
class UnknownNodeError(ReactiveError):
    """Raised when referencing an unregistered node or missing dependency.

    Args:
        message: Diagnostic description of the error.
        node_id: Missing node identifier.
    """

    node_id: str


@data_type
@dataclass(frozen=True)
class DuplicateNodeError(ReactiveError):
    """Raised when defining a node identifier that already exists.

    Args:
        message: Diagnostic description of the error.
        node_id: Colliding node identifier.
    """

    node_id: str


@data_type
@dataclass(frozen=True)
class CyclicDependencyError(ReactiveError):
    """Raised when a node definition introduces a directed dependency cycle.

    Args:
        message: Diagnostic description of the error.
        node_id: Node identifier involved in the cycle.
    """

    node_id: str


@data_type
@dataclass(frozen=True)
class BatchStateError(ReactiveError):
    """Raised when committing or rolling back a batch while no batch is active.

    Args:
        message: Diagnostic description of the error.
    """

    ...


@singleton_type("system")
class ReactiveGraph(Singleton[SystemTier], Protocol):
    """Incremental reactive DAG engine with early cutoff, diamond glitch-freedom, and batching."""

    @operation
    def set_input(self, node_id: str, value: int) -> None:
        """Sets or updates an input cell value and marks downstream dependents dirty.

        Args:
            node_id: Input cell identifier.
            value: New integer value.

        POSTCONDITIONS:
        - [slug:reactive.input.update_marks_dirty]: MUST store value for input node_id so node_id and its transitive dependents reflect the update on evaluation whenever the value changed or node_id is newly created.
        """
        ...

    @operation
    def define_node(
        self,
        node_id: str,
        deps: Sequence[str],
        compute: Callable[[Sequence[int]], int],
    ) -> None:
        """Defines a derived computation node over ordered dependency identifiers.

        Args:
            node_id: Unique identifier for the derived node.
            deps: Ordered sequence of upstream dependency node identifiers.
            compute: Pure callback receiving resolved dependency integer values in deps order.

        PRECONDITIONS:
        - [slug:reactive.define.unique_id]: MUST ensure node_id is not already registered as an input or derived node (checked precondition; raises DuplicateNodeError on violation).
        - [slug:reactive.define.acyclic]: MUST ensure adding node_id -> deps introduces no self-loop or directed cycle (checked precondition; raises CyclicDependencyError on violation without mutating graph state).

        POSTCONDITIONS:
        - [slug:reactive.define.initial_dirty]: MUST register the derived node awaiting initial evaluation.
        """
        ...

    @operation
    def evaluate(self, node_id: str) -> int:
        """Evaluates node_id and returns its up-to-date integer value.

        Args:
            node_id: Target node identifier to evaluate.

        Returns:
            Current integer value of node_id.

        PRECONDITIONS:
        - [slug:reactive.eval.known_node]: MUST ensure node_id and all of its transitive dependencies exist in the graph (checked precondition; raises UnknownNodeError on violation).

        POSTCONDITIONS:
        - [slug:reactive.eval.diamond_glitch_free]: MUST evaluate dirty ancestors in topological order before dependents so each dirty ancestor executes at most once per evaluation and never observes torn diamond inputs.
        - [slug:reactive.eval.early_cutoff]: MUST skip re-executing a derived node when all of its recomputed direct dependencies produced values equal to their previously cached values (unless the derived node itself was explicitly invalidated or never evaluated).
        """
        ...

    @operation
    def invalidate(self, node_id: str) -> None:
        """Marks node_id and its transitive dependents dirty.

        Args:
            node_id: Registered node identifier.

        PRECONDITIONS:
        - [slug:reactive.invalidate.known_node]: MUST ensure node_id exists in the graph (checked precondition; raises UnknownNodeError on violation).

        POSTCONDITIONS:
        - [slug:reactive.invalidate.transitive_dirty]: MUST mark node_id and all transitive downstream dependents dirty.
        """
        ...

    @operation
    def begin_batch(self) -> None:
        """Begins a transactional batch snapshot."""
        ...

    @operation
    def commit_batch(self) -> None:
        """Commits the active batch transaction.

        PRECONDITIONS:
        - [slug:reactive.batch.commit_active_required]: MUST ensure a batch is currently active (checked precondition; raises BatchStateError on violation).
        """
        ...

    @operation
    def rollback_batch(self) -> None:
        """Rolls back the active batch transaction and restores pre-batch graph state.

        PRECONDITIONS:
        - [slug:reactive.batch.rollback_active_required]: MUST ensure a batch is currently active (checked precondition; raises BatchStateError on violation).

        POSTCONDITIONS:
        - [slug:reactive.batch.rollback_restores]: MUST restore input values and node definitions to their exact pre-batch snapshot.
        """
        ...

    @property
    def batch_mode(self) -> BatchMode:
        """Returns BatchMode.ACTIVE if a batch is active, else BatchMode.IDLE."""
        ...

    @test_only
    @operation
    def registered_nodes(self) -> Collection[str]:
        """Returns all registered input and derived node identifiers."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-17T15:30:25Z
# LAST_CHANGED: 2026-11-17T07:32:26Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
# --- END AUTOFAB METADATA ---

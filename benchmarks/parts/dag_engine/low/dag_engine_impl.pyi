"""Low-level implementation specification for the DAG execution and wave scheduling engine."""

from __future__ import annotations

from typing import Any, Callable, Collection, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple
from support.lib.framework import operation, override, singleton_type
from support.lib.lifecycle import Singleton, SystemTier
from pretense import test_only
import dag_engine


@singleton_type("system")
class DAG(dag_engine.DAG):
    """Concrete realization of the Directed Acyclic Graph.

    GROUNDING:
    - Maintains a thread-safe directed graph relation mapping registered node identifiers to immutable dag_engine.NodeDefinition records and directed dependency edges.
    - Synchronizes concurrent mutations and queries via a re-entrant mutual-exclusion lock, returning snapshot-isolated collections from query operations.
    """

    @operation
    @override
    def add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
        timeout_seconds: Optional[float],
        retries: int,
    ) -> None:
        """Adds a task node to the graph."""
        ...

    @operation
    @override
    def add_edge(self, upstream_id: str, downstream_id: str) -> None:
        """Adds a directed dependency edge where downstream depends on upstream."""
        ...

    @operation
    @override
    def remove_node(self, node_id: str) -> None:
        """Removes a node and all incident dependency edges from the graph."""
        ...

    @operation
    @override
    def has_node(self, node_id: str) -> bool:
        """Checks whether a node exists within the graph."""
        ...

    @operation
    @override
    def get_node(self, node_id: str) -> dag_engine.NodeDefinition[Any]:
        """Retrieves the immutable definition of a registered node."""
        ...

    @operation
    @override
    def get_dependencies(self, node_id: str) -> Set[str]:
        """Returns direct upstream dependency identifiers for a node."""
        ...

    @operation
    @override
    def get_dependents(self, node_id: str) -> Set[str]:
        """Returns direct downstream dependent identifiers for a node."""
        ...

    @operation
    @override
    def all_nodes(self) -> Set[str]:
        """Returns all node identifiers present in the graph."""
        ...

    @operation
    @override
    def validate(self) -> None:
        """Validates graph consistency, completeness, and acyclicity."""
        ...

    @operation
    @override
    def topological_sort(self) -> List[str]:
        """Computes a deterministic topological ordering of all nodes.

        GROUNDING:
        - Computes a linear extension of the dependency partial order minimizing (-priority, node_id) among eligible nodes at each position.
        """
        ...

    @operation
    @override
    def find_roots(self) -> Set[str]:
        """Returns all root nodes with in-degree zero (no dependencies)."""
        ...

    @operation
    @override
    def find_leaves(self) -> Set[str]:
        """Returns all leaf nodes with out-degree zero (no dependents)."""
        ...

    @operation
    @override
    def compute_critical_path(
        self,
        estimated_durations: Optional[Mapping[str, float]],
    ) -> Tuple[List[str], float]:
        """Computes the longest weighted dependency path through the graph.

        GROUNDING:
        - Defines node weight as estimated_durations.get(node_id, 1.0) when estimated_durations is provided, or 1.0 otherwise, and earliest completion E(v) = weight(v) + max({E(u) | u in upstream(v)}, default=0.0) over the topological order.
        - Returns (path, total_weight) maximizing total completion weight (with empty ([], 0.0) for an empty graph), breaking completion-time ties deterministically by node_id.
        """
        ...


@singleton_type("system")
class DAGRunner(dag_engine.DAGRunner):
    """Concrete realization of concurrent DAG execution runner.

    GROUNDING:
    - Resolves the active DAG service via get_singleton(dag_engine.DAG).
    - Coordinates thread-safe concurrent wave execution with internal per-node state tracking, cancellation signaling, and timeout enforcement.
    """

    @operation
    @override
    def run(
        self,
        timeout_seconds: Optional[float],
        failure_policy: dag_engine.FailurePolicy,
        max_concurrency: int,
    ) -> dag_engine.DAGRunReport:
        """Executes the entire DAG to completion or failure.

        GROUNDING:
        - Validates graph integrity via dag_engine.DAG.validate() before dispatching work.
        - Dispatches unblocked ready waves in deterministic (-priority, node_id) order bounded by max_concurrency, promoting pending dependents as upstream prerequisites succeed.
        - Computes the critical path via dag_engine.DAG.compute_critical_path() for the returned dag_engine.DAGRunReport.
        """
        ...

    @operation
    @override
    def cancel(self) -> None:
        """Signals active execution to abort, cancelling all non-terminal nodes."""
        ...

    @operation
    @override
    @test_only
    def is_cancelled(self) -> bool:
        """Query accessor verifying whether cancellation has been signaled."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-10T07:51:09Z
# LAST_CHANGED: 2026-11-02T19:55:00Z
# CHANGE: Implement is_cancelled @test_only query in DAGRunner
# CODE_HASH: a69132303b16
# SPEC_QA_AUDIT: 2026-11-10T07:51:09Z
# --- END AUTOFAB METADATA ---

"""Low-level implementation specification for the synchronous DAG execution and wave scheduling engine."""

from __future__ import annotations

from typing import Any, Callable, Collection, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple
from support.lib.framework import operation, override, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier, get_singleton
import dag_engine_lite
import kahn_topology_ext


@singleton_type("system")
class DAG(dag_engine_lite.DAG):
    """Concrete realization of the Directed Acyclic Graph.

    GROUNDING:
    - Maintains a directed graph relation mapping registered node identifiers to immutable dag_engine_lite.NodeDefinition records and directed dependency edges, returning snapshot-isolated collections from query operations.
    - Realizes deterministic topological sorting, cycle attribution, and critical-path optimality laws per kahn_topology_ext.
    """

    @operation
    @override
    def add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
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
    def get_node(self, node_id: str) -> dag_engine_lite.NodeDefinition[Any]:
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

    @test_only
    @operation
    @override
    def all_dependencies_exist(self) -> bool:
        """Test-only observability query returning whether all referenced dependencies across registered nodes exist in the graph."""
        ...

    @test_only
    @operation
    @override
    def is_acyclic(self) -> bool:
        """Test-only observability query returning whether the graph contains no directed cycles."""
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
        - Computes a linear extension of the dependency partial order satisfying the kahn_topology_ext deterministic priority law, minimizing (-priority, node_id) among eligible nodes at each position.
        """
        ...

    @operation
    @override
    def find_roots(self) -> Set[str]:
        """Returns all root nodes with in-degree zero."""
        ...

    @operation
    @override
    def find_leaves(self) -> Set[str]:
        """Returns all leaf nodes with out-degree zero."""
        ...

    @operation
    @override
    def compute_critical_path(
        self,
        estimated_durations: Optional[Mapping[str, float]],
    ) -> Tuple[List[str], float]:
        """Computes the longest weighted dependency path through the graph.

        GROUNDING:
        - Realizes the kahn_topology_ext critical-path optimality law: node weight is estimated_durations.get(node_id, 1.0) when provided (else 1.0), earliest completion E(v) = weight(v) + max({E(u) | u in upstream(v)}, default=0.0), and returns (path, total_weight) maximizing total completion weight (or ([], 0.0) when empty), breaking ties deterministically by node_id.
        """
        ...


@singleton_type("system")
class DAGRunner(dag_engine_lite.DAGRunner):
    """Concrete realization of sequential DAG execution runner.

    GROUNDING:
    - Resolves the active DAG service via get_singleton(dag_engine_lite.DAG).
    - Coordinates sequential wave execution with internal per-node state tracking, retry handling, failure-policy termination, and consolidated reporting.
    """

    @operation
    @override
    def run(
        self,
        failure_policy: dag_engine_lite.FailurePolicy,
    ) -> dag_engine_lite.DAGRunReport:
        """Executes the entire DAG sequentially to completion or failure.

        GROUNDING:
        - Validates graph integrity via dag_engine_lite.DAG.validate() before dispatching waves.
        - Dispatches ready waves in deterministic (-priority, node_id) order, promoting pending dependents as upstream prerequisites succeed, and ensures terminal SKIPPED and CANCELLED nodes without execution attempts receive default unexecuted dag_engine_lite.NodeResult records.
        - Computes the critical path via dag_engine_lite.DAG.compute_critical_path() for the returned dag_engine_lite.DAGRunReport.
        """
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-12T04:48:06Z
# LAST_CHANGED: 2026-11-02T19:35:00Z
# CHANGE: Specify DuplicateNodeError on add_node for already registered node identifiers
# CODE_HASH: fe469b59671c
# SPEC_QA_AUDIT: 2026-11-12T04:48:06Z
# --- END AUTOFAB METADATA ---

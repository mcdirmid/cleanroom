# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261118_191909_qwen3_8-flash-next-q2_0_dag_engine_lite
# Timestamp: 2026-11-18T19:19:09.409917+00:00
# Benchmark Task: dag_engine_lite
# Model: qwen3.8-flash-next-q2_0 (Tier 1)
# Methodology: autofab
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 488,408
#   Cached Inbound Tokens:   3,507,776
#   Outbound Tokens:         84,183
#   Total Tokens:            4,080,367
#   Financial Cost ($USD):   $0.0000
#   Wall Clock Duration:     2473.25s
#   Step Latencies (s):      [318.2, 698.6, 359.3, 123.1, 143.5, 71.7, 164.4, 411.3, 71.8, 71.9]
#   Role Execution Rounds:   coverage: 2, lib: 4, qa: 3, test: 1 (Total: 10)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       33
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: dag_engine_lite.py ===
"""Synchronous DAG execution and wave scheduling engine interface.

Declares the domain data types, lifecycle states, failure policies, and the
singleton service protocols for graph construction, validation, topological
ordering, critical-path analysis, and sequential wave execution.
"""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import (
    Any,
    Callable,
    Collection,
    FrozenSet,
    Generic,
    List,
    Mapping,
    Optional,
    Protocol,
    Sequence,
    Set,
    Tuple,
    TypeVar,
)

from support.lib.framework import data_type, operation, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier

T = TypeVar("T")


@data_type
@dataclass
class DAGError(Exception):
    """Base exception for all DAG engine errors.

    Args:
        message: Diagnostic description of the error.
    """

    message: str

    def __str__(self) -> str:
        return self.message


@data_type
@dataclass
class CycleError(DAGError):
    """Checked precondition violation raised when a dependency cycle is detected.

    Raised when a caller constructs or validates a cyclic graph.

    Args:
        message: Diagnostic description of the error.
        cycle: Sequence of node identifiers forming the cycle.
    """

    cycle: Tuple[str, ...]


@data_type
@dataclass
class NodeNotFoundError(DAGError):
    """Checked precondition violation raised for an unregistered node identifier.

    Args:
        message: Diagnostic description of the error.
        node_id: Identifier of the missing node.
    """

    node_id: str


@data_type
@dataclass
class DuplicateNodeError(DAGError):
    """Checked precondition violation raised when a node identifier is already registered.

    Args:
        message: Diagnostic description of the error.
        node_id: Identifier of the duplicate node.
    """

    node_id: str


@data_type
@dataclass
class NodeExecutionError(DAGError):
    """Raised when an unhandled exception occurs during node action execution.

    Args:
        message: Diagnostic description of the error.
        node_id: Identifier of the failed node.
        cause: Underlying caught exception.
    """

    node_id: str
    cause: Exception


class NodeState(enum.Enum):
    """Execution lifecycle state of a graph node."""

    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class FailurePolicy(enum.Enum):
    """Policy governing graph execution when a node action fails."""

    FAIL_FAST = "fail_fast"
    CONTINUE_ON_ERROR = "continue_on_error"
    SKIP_DOWNSTREAM = "skip_downstream"


@data_type
@dataclass(frozen=True)
class NodeDefinition(Generic[T]):
    """Immutable definition of a task node in the directed acyclic graph.

    Args:
        node_id: Unique identifier for the node.
        action: Callable action to execute for this node.
        dependencies: Set of node identifiers that must complete before this node can run.
        priority: Priority value used for wave ordering and tie-breaking (higher runs first).
        retries: Number of additional retry attempts after initial failure.
    """

    node_id: str
    action: Callable[[], T]
    dependencies: FrozenSet[str]
    priority: int = 0
    retries: int = 0


@data_type
@dataclass(frozen=True)
class NodeResult(Generic[T]):
    """Outcome record of a node execution.

    Args:
        node_id: Unique identifier of the node.
        state: Final lifecycle state of the node.
        value: Return value of the action when execution succeeds.
        error: Caught exception when execution fails.
        duration_seconds: Wall-clock elapsed execution time in seconds.
        retries_attempted: Number of retries executed before final state.
    """

    node_id: str
    state: NodeState
    value: Optional[T] = None
    error: Optional[Exception] = None
    duration_seconds: float = 0.0
    retries_attempted: int = 0


@data_type
@dataclass(frozen=True)
class DAGRunReport:
    """Consolidated summary report of an entire DAG execution run.

    Args:
        total_nodes: Total count of nodes in the graph.
        succeeded_nodes: Identifiers of all nodes that completed successfully.
        failed_nodes: Identifiers of all nodes that failed.
        skipped_nodes: Identifiers of all nodes skipped due to upstream failure.
        cancelled_nodes: Identifiers of all nodes cancelled prior to execution.
        wall_clock_seconds: Total wall-clock time elapsed for the run.
        critical_path: Sequence of node identifiers forming the critical path.
        results: Mapping of terminal node identifiers (executed, skipped, and
            cancelled nodes; pre-terminal nodes are omitted) to individual
            NodeResult outcomes.
    """

    total_nodes: int
    succeeded_nodes: Tuple[str, ...]
    failed_nodes: Tuple[str, ...]
    skipped_nodes: Tuple[str, ...]
    cancelled_nodes: Tuple[str, ...]
    wall_clock_seconds: float
    critical_path: Tuple[str, ...]
    results: Mapping[str, NodeResult[Any]]


@singleton_type("system")
class DAG(Singleton[SystemTier], Protocol):
    """Directed Acyclic Graph holding task nodes and directed dependency edges."""

    @operation
    def add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
        retries: int,
    ) -> None:
        """Adds a task node to the graph.

        Args:
            node_id: Unique string identifier for the node.
            action: Zero-argument callable representing node computation.
            dependencies: Optional collection of upstream node identifiers.
            priority: Scheduling priority (higher executes earlier).
            retries: Number of permitted retry attempts upon exception.

        PRECONDITIONS:
        - node_id must not already be registered in the graph; a caller that
          reuses an existing identifier raises DuplicateNodeError.

        POSTCONDITIONS:
        - The node definition is registered in the graph.
        - WHEN dependencies are provided, a directed dependency edge is added
          from each dependency to node_id.
        - Missing dependency existence checks are deferred to validate() and
          topological_sort() rather than raised eagerly here.
        """
        ...

    @operation
    def add_edge(self, upstream_id: str, downstream_id: str) -> None:
        """Adds a directed dependency edge where downstream depends on upstream.

        Args:
            upstream_id: Identifier of the prerequisite node.
            downstream_id: Identifier of the dependent node.

        PRECONDITIONS:
        - upstream_id and downstream_id must both exist in the graph; a caller
          referencing an unregistered identifier raises NodeNotFoundError.

        POSTCONDITIONS:
        - A directed dependency edge from upstream_id to downstream_id is established.
        """
        ...

    @operation
    def remove_node(self, node_id: str) -> None:
        """Removes a node and all incident dependency edges from the graph.

        Args:
            node_id: Identifier of the node to remove.

        PRECONDITIONS:
        - node_id must exist in the graph; a caller referencing an unregistered
          identifier raises NodeNotFoundError.

        POSTCONDITIONS:
        - The node and its incident edges are removed, leaving surviving
          dependents' immutable definitions unchanged.
        - Any surviving pending dependent whose remaining graph dependency edges
          are empty or succeeded becomes eligible for execution.
        """
        ...

    @operation
    def has_node(self, node_id: str) -> bool:
        """Checks whether a node exists within the graph.

        Args:
            node_id: Identifier to check.

        Returns:
            True if the node exists, False otherwise.
        """
        ...

    @operation
    def get_node(self, node_id: str) -> NodeDefinition[Any]:
        """Retrieves the immutable definition of a registered node.

        Args:
            node_id: Identifier of the node to retrieve.

        Returns:
            The registered NodeDefinition.

        PRECONDITIONS:
        - node_id must exist in the graph; a caller referencing an unregistered
          identifier raises NodeNotFoundError.

        POSTCONDITIONS:
        - The NodeDefinition matching node_id is returned.
        """
        ...

    @operation
    def get_dependencies(self, node_id: str) -> Set[str]:
        """Returns direct upstream dependency identifiers for a node.

        Args:
            node_id: Identifier of the node.

        Returns:
            Set of upstream node identifiers.

        PRECONDITIONS:
        - node_id must exist in the graph; a caller referencing an unregistered
          identifier raises NodeNotFoundError.

        POSTCONDITIONS:
        - All direct upstream dependencies are returned.
        """
        ...

    @operation
    def get_dependents(self, node_id: str) -> Set[str]:
        """Returns direct downstream dependent identifiers for a node.

        Args:
            node_id: Identifier of the node.

        Returns:
            Set of downstream node identifiers.

        PRECONDITIONS:
        - node_id must exist in the graph; a caller referencing an unregistered
          identifier raises NodeNotFoundError.

        POSTCONDITIONS:
        - All direct downstream dependents are returned.
        """
        ...

    @operation
    def all_nodes(self) -> Set[str]:
        """Returns all node identifiers present in the graph.

        Returns:
            Set of all registered node identifiers.
        """
        ...

    @test_only
    @operation
    def all_dependencies_exist(self) -> bool:
        """Test-only observability query on dependency completeness.

        Returns whether every dependency identifier referenced by any registered
        node is itself registered in the graph.

        Returns:
            True if and only if all referenced dependencies exist.
        """
        ...

    @test_only
    @operation
    def is_acyclic(self) -> bool:
        """Test-only observability query on cycle presence.

        Returns whether the graph contains no directed cycles.

        Returns:
            True if and only if the graph is acyclic.
        """
        ...

    @operation
    def validate(self) -> None:
        """Validates graph consistency, completeness, and acyclicity.

        PRECONDITIONS:
        - Every dependency referenced by a registered node must exist in the
          graph; otherwise NodeNotFoundError is raised.
        - The graph must contain no directed cycles; otherwise CycleError is
          raised with the witnessed cyclic node sequence.

        POSTCONDITIONS:
        - WHEN all referenced nodes exist and no cycle exists, validation
          completes without error.
        """
        ...

    @operation
    def topological_sort(self) -> List[str]:
        """Computes a deterministic topological ordering of all nodes.

        Returns:
            List of node identifiers in topological order.

        PRECONDITIONS:
        - The graph must contain no directed cycles; otherwise CycleError is
          raised with the witnessed cyclic node sequence.

        POSTCONDITIONS:
        - A valid topological ordering is returned in which every prerequisite
          precedes its dependents.
        - Ties between concurrently ready nodes are broken by priority
          descending, then by node_id ascending.
        """
        ...

    @operation
    def find_roots(self) -> Set[str]:
        """Returns all root nodes with in-degree zero (no dependencies).

        Returns:
            Set of root node identifiers.
        """
        ...

    @operation
    def find_leaves(self) -> Set[str]:
        """Returns all leaf nodes with out-degree zero (no dependents).

        Returns:
            Set of leaf node identifiers.
        """
        ...

    @operation
    def compute_critical_path(
        self,
        estimated_durations: Optional[Mapping[str, float]],
    ) -> Tuple[List[str], float]:
        """Computes the longest weighted dependency path through the graph.

        Args:
            estimated_durations: Optional mapping of node identifiers to duration
                weights. Defaults to 1.0 per node when omitted.

        Returns:
            Tuple of (critical path node identifiers, total path weight).

        POSTCONDITIONS:
        - A sequence of nodes forming a longest weighted path through the DAG is
          returned; ties between equal-weight paths are unspecified.
        - The cumulative weight of that path is returned alongside it.
        """
        ...


@singleton_type("system")
class DAGRunner(Singleton[SystemTier], Protocol):
    """Executes a DAG sequentially to completion under failure policies."""

    @operation
    def run(
        self,
        failure_policy: FailurePolicy,
    ) -> DAGRunReport:
        """Executes the entire DAG sequentially to completion or failure.

        Args:
            failure_policy: Failure policy applied upon node action failure.

        Returns:
            Consolidated DAGRunReport recording all node outcomes and metrics.

        PRECONDITIONS:
        - Every dependency referenced by a registered node must exist in the
          graph; otherwise NodeNotFoundError is raised.
        - The graph must contain no directed cycles; otherwise CycleError is
          raised with the witnessed cyclic node sequence.

        POSTCONDITIONS:
        - Graph invariants are validated before execution commences.
        - Unblocked nodes are executed in topological priority order.
        - Up to the configured retries additional attempts run after an initial
          failure, for at most 1 + retries total attempts, with retries_attempted
          in the range 0 to retries.
        - The specified failure_policy is applied when a node fails.
        - A DAGRunReport is returned capturing terminal node states (executed,
          skipped, and cancelled nodes in results, pre-terminal nodes omitted),
          execution durations, and the critical path.
        """
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T19:19:17Z
# LAST_CHANGED: 2026-11-18T19:24:19Z
# CHANGES:
# - [2026-11-18T19:24:19Z] [kind:new] [Lines: 1-7, 10-478] [Scope: DAGError,CycleError,NodeNotFoundError,DuplicateNodeError,NodeExecutionError,NodeState,FailurePolicy,DAG,DAGRunner] Delta: Interface module initialized: DAGError family as non-frozen dataclass exceptions; NodeState/FailurePolicy enums; frozen NodeDefinition/NodeResult/DAGRunReport; DAG/DAGRunner Protocol stubs; add_node declares DuplicateNodeError on duplicate node_id. | Why: Mirror low spec so add_node's duplicate-identifier precondition is a checked DuplicateNodeError contract for the impl realization.
# --- END AUTOFAB METADATA ---


# === File: dag_engine_lite_impl.py ===
"""Concrete realization of the synchronous DAG execution and wave scheduling engine."""

from __future__ import annotations

import heapq
import time
from typing import Any, Callable, Collection, Dict, List, Mapping, Optional, Set, Tuple

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import get_singleton, singleton

from . import dag_engine_lite


@singleton
class DAG(dag_engine_lite.DAG):
    """Directed Acyclic Graph holding node definitions and directed dependency edges."""

    tier = "system"

    def __init__(self) -> None:
        self._nodes: Dict[str, dag_engine_lite.NodeDefinition[Any]] = {}
        self._upstream: Dict[str, Set[str]] = {}
        self._downstream: Dict[str, Set[str]] = {}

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
        """Adds a task node, rejecting an identifier that is already registered."""
        if node_id in self._nodes:
            raise dag_engine_lite.DuplicateNodeError(
                f"Node '{node_id}' is already registered in the graph.",
                node_id,
            )

        upstream: Set[str] = set(dependencies) if dependencies is not None else set()
        self._nodes[node_id] = dag_engine_lite.NodeDefinition(
            node_id=node_id,
            action=action,
            dependencies=frozenset(upstream),
            priority=priority,
            retries=retries,
        )
        self._upstream[node_id] = upstream
        self._downstream.setdefault(node_id, set())
        for dependency in upstream:
            self._downstream.setdefault(dependency, set()).add(node_id)

    @operation
    @override
    def add_edge(self, upstream_id: str, downstream_id: str) -> None:
        """Adds a directed dependency edge where downstream depends on upstream."""
        if upstream_id not in self._nodes:
            raise dag_engine_lite.NodeNotFoundError(
                f"Upstream node '{upstream_id}' is not registered in the graph.",
                upstream_id,
            )
        if downstream_id not in self._nodes:
            raise dag_engine_lite.NodeNotFoundError(
                f"Downstream node '{downstream_id}' is not registered in the graph.",
                downstream_id,
            )

        self._upstream[downstream_id].add(upstream_id)
        self._downstream[upstream_id].add(downstream_id)
        definition = self._nodes[downstream_id]
        self._nodes[downstream_id] = dag_engine_lite.NodeDefinition(
            node_id=downstream_id,
            action=definition.action,
            dependencies=frozenset(self._upstream[downstream_id]),
            priority=definition.priority,
            retries=definition.retries,
        )

    @operation
    @override
    def remove_node(self, node_id: str) -> None:
        """Removes a node and all incident dependency edges from the graph."""
        if node_id not in self._nodes:
            raise dag_engine_lite.NodeNotFoundError(
                f"Node '{node_id}' is not registered in the graph.",
                node_id,
            )

        for upstream_id in self._upstream.get(node_id, set()):
            self._downstream[upstream_id].discard(node_id)
        for downstream_id in sorted(self._downstream.get(node_id, set())):
            self._upstream[downstream_id].discard(node_id)
            definition = self._nodes[downstream_id]
            self._nodes[downstream_id] = dag_engine_lite.NodeDefinition(
                node_id=downstream_id,
                action=definition.action,
                dependencies=frozenset(self._upstream[downstream_id]),
                priority=definition.priority,
                retries=definition.retries,
            )

        del self._nodes[node_id]
        del self._upstream[node_id]
        del self._downstream[node_id]

    @operation
    @override
    def has_node(self, node_id: str) -> bool:
        """Checks whether a node exists within the graph."""
        return node_id in self._nodes

    @operation
    @override
    def get_node(self, node_id: str) -> dag_engine_lite.NodeDefinition[Any]:
        """Retrieves the immutable definition of a registered node."""
        if node_id not in self._nodes:
            raise dag_engine_lite.NodeNotFoundError(
                f"Node '{node_id}' is not registered in the graph.",
                node_id,
            )
        return self._nodes[node_id]

    @operation
    @override
    def get_dependencies(self, node_id: str) -> Set[str]:
        """Returns direct upstream dependency identifiers for a node."""
        if node_id not in self._nodes:
            raise dag_engine_lite.NodeNotFoundError(
                f"Node '{node_id}' is not registered in the graph.",
                node_id,
            )
        return set(self._upstream[node_id])

    @operation
    @override
    def get_dependents(self, node_id: str) -> Set[str]:
        """Returns direct downstream dependent identifiers for a node."""
        if node_id not in self._nodes:
            raise dag_engine_lite.NodeNotFoundError(
                f"Node '{node_id}' is not registered in the graph.",
                node_id,
            )
        return set(self._downstream[node_id])

    @operation
    @override
    def all_nodes(self) -> Set[str]:
        """Returns all node identifiers present in the graph."""
        return set(self._nodes)

    @test_only
    @operation
    @override
    def all_dependencies_exist(self) -> bool:
        """Reports whether every referenced dependency identifier is registered."""
        for node_id in self._nodes:
            for dependency in self._nodes[node_id].dependencies:
                if dependency not in self._nodes:
                    return False
        return True

    @test_only
    @operation
    @override
    def is_acyclic(self) -> bool:
        """Reports whether the graph contains no directed cycles."""
        return not self._find_cycle()

    @operation
    @override
    def validate(self) -> None:
        """Validates graph consistency, completeness, and acyclicity."""
        for node_id in sorted(self._nodes):
            for dependency in sorted(self._nodes[node_id].dependencies):
                if dependency not in self._nodes:
                    raise dag_engine_lite.NodeNotFoundError(
                        f"Node '{node_id}' depends on unregistered node '{dependency}'.",
                        dependency,
                    )

        cycle = self._find_cycle()
        if cycle:
            raise dag_engine_lite.CycleError(
                "Graph contains a dependency cycle: " + " -> ".join(cycle),
                cycle,
            )

    @operation
    @override
    def topological_sort(self) -> List[str]:
        """Computes a deterministic topological ordering of all nodes."""
        cycle = self._find_cycle()
        if cycle:
            raise dag_engine_lite.CycleError(
                "Graph contains a dependency cycle: " + " -> ".join(cycle),
                cycle,
            )

        remaining = {node_id: len(self._live_upstream(node_id)) for node_id in self._nodes}
        frontier: List[Tuple[int, str]] = [
            (-self._nodes[node_id].priority, node_id)
            for node_id, in_degree in remaining.items()
            if in_degree == 0
        ]
        heapq.heapify(frontier)

        order: List[str] = []
        while frontier:
            _, node_id = heapq.heappop(frontier)
            order.append(node_id)
            for downstream_id in sorted(self._live_downstream(node_id)):
                remaining[downstream_id] -= 1
                if remaining[downstream_id] == 0:
                    heapq.heappush(
                        frontier,
                        (-self._nodes[downstream_id].priority, downstream_id),
                    )

        return order

    @operation
    @override
    def find_roots(self) -> Set[str]:
        """Returns all root nodes with in-degree zero (no dependencies)."""
        return {
            node_id
            for node_id in self._nodes
            if not self._live_upstream(node_id)
        }

    @operation
    @override
    def find_leaves(self) -> Set[str]:
        """Returns all leaf nodes with out-degree zero (no dependents)."""
        return {
            node_id
            for node_id in self._nodes
            if not self._live_downstream(node_id)
        }

    @operation
    @override
    def compute_critical_path(
        self,
        estimated_durations: Optional[Mapping[str, float]],
    ) -> Tuple[List[str], float]:
        """Computes the longest weighted dependency path through the graph."""
        order = self.topological_sort()
        if not order:
            return [], 0.0

        durations = estimated_durations if estimated_durations is not None else {}
        earliest: Dict[str, float] = {}
        predecessor: Dict[str, Optional[str]] = {}
        for node_id in order:
            best_upstream: Optional[str] = None
            best_completion = 0.0
            for upstream_id in sorted(self._live_upstream(node_id)):
                completion = earliest[upstream_id]
                if best_upstream is None or completion > best_completion:
                    best_upstream, best_completion = upstream_id, completion
                elif completion == best_completion and upstream_id < best_upstream:
                    best_upstream = upstream_id
            earliest[node_id] = durations.get(node_id, 1.0) + best_completion
            predecessor[node_id] = best_upstream

        end = sorted(order, key=lambda node_id: (-earliest[node_id], node_id))[0]
        path: List[str] = []
        current: Optional[str] = end
        while current is not None:
            path.append(current)
            current = predecessor[current]
        path.reverse()
        return path, earliest[end]

    def _live_upstream(self, node_id: str) -> Set[str]:
        """Upstream identifiers of a registered node that are themselves registered."""
        return {
            upstream_id
            for upstream_id in self._upstream[node_id]
            if upstream_id in self._nodes
        }

    def _live_downstream(self, node_id: str) -> Set[str]:
        """Registered downstream identifiers that depend on a registered node."""
        return {
            downstream_id
            for downstream_id in self._downstream[node_id]
            if downstream_id in self._nodes
        }

    def _find_cycle(self) -> Tuple[str, ...]:
        """Witnesses a directed cycle via depth-first search, or returns an empty tuple."""
        visited: Set[str] = set()
        on_path: Set[str] = set()
        path: List[str] = []

        for start in sorted(self._nodes):
            if start in visited:
                continue
            visited.add(start)
            on_path.add(start)
            path.append(start)
            stack: List[Tuple[str, Any]] = [(start, iter(sorted(self._downstream[start])))]
            while stack:
                node_id, children = stack[-1]
                advanced = False
                for child in children:
                    if child in on_path:
                        return tuple(path[path.index(child):] + [child])
                    if child not in visited:
                        visited.add(child)
                        on_path.add(child)
                        path.append(child)
                        stack.append((child, iter(sorted(self._downstream[child]))))
                        advanced = True
                        break
                if not advanced:
                    stack.pop()
                    path.pop()
                    on_path.discard(node_id)

        return ()


@singleton
class DAGRunner(dag_engine_lite.DAGRunner):
    """Synchronous wave runner that dispatches ready nodes in deterministic priority order."""

    tier = "system"

    def __init__(self) -> None:
        self._states: Dict[str, dag_engine_lite.NodeState] = {}
        self._results: Dict[str, dag_engine_lite.NodeResult[Any]] = {}

    @operation
    @override
    def run(self, failure_policy: dag_engine_lite.FailurePolicy) -> dag_engine_lite.DAGRunReport:
        """Runs every registered node and reports per-node outcomes for the wave dispatch."""
        graph = get_singleton(dag_engine_lite.DAG)
        graph.validate()

        pending: Set[str] = graph.all_nodes()
        self._states = {
            node_id: dag_engine_lite.NodeState.PENDING for node_id in pending
        }
        self._results = {}
        started = time.perf_counter()

        while pending:
            wave = sorted(
                (
                    node_id
                    for node_id in pending
                    if self._states[node_id] is dag_engine_lite.NodeState.PENDING
                    and self._is_ready(graph, node_id, failure_policy)
                ),
                key=lambda node_id: self._dispatch_key(graph, node_id),
            )
            if not wave:
                # FAIL_FAST never reaches this stall branch: its first FAILED node
                # cancels every remaining pending node and clears the pending set.
                self._terminate_remaining(
                    graph,
                    dag_engine_lite.NodeState.SKIPPED,
                )
                pending.clear()
                break

            for node_id in wave:
                pending.discard(node_id)
                self._execute_node(graph, node_id)
                if (
                    failure_policy is dag_engine_lite.FailurePolicy.FAIL_FAST
                    and self._states[node_id] is dag_engine_lite.NodeState.FAILED
                ):
                    self._terminate_remaining(
                        graph,
                        dag_engine_lite.NodeState.CANCELLED,
                    )
                    pending.clear()
                    break

        critical_path, _ = graph.compute_critical_path(None)
        return dag_engine_lite.DAGRunReport(
            total_nodes=len(self._states),
            succeeded_nodes=self._nodes_with_state(dag_engine_lite.NodeState.SUCCEEDED),
            failed_nodes=self._nodes_with_state(dag_engine_lite.NodeState.FAILED),
            skipped_nodes=self._nodes_with_state(dag_engine_lite.NodeState.SKIPPED),
            cancelled_nodes=self._nodes_with_state(dag_engine_lite.NodeState.CANCELLED),
            wall_clock_seconds=time.perf_counter() - started,
            critical_path=tuple(critical_path),
            results=dict(self._results),
        )

    def _is_ready(
        self,
        graph: dag_engine_lite.DAG,
        node_id: str,
        failure_policy: dag_engine_lite.FailurePolicy,
    ) -> bool:
        """Reports whether a node's upstream prerequisites permit dispatch.

        ``run`` validates the graph before dispatching, so every prerequisite
        of a dispatched node is registered and has a seeded state. Under
        CONTINUE_ON_ERROR a FAILED prerequisite is terminal and does not block
        dispatch; otherwise every prerequisite must have SUCCEEDED.
        """
        for upstream_id in graph.get_dependencies(node_id):
            upstream_state = self._states[upstream_id]
            if upstream_state is dag_engine_lite.NodeState.SUCCEEDED:
                continue
            if (
                failure_policy is dag_engine_lite.FailurePolicy.CONTINUE_ON_ERROR
                and upstream_state is dag_engine_lite.NodeState.FAILED
            ):
                continue
            return False
        return True

    def _dispatch_key(self, graph: dag_engine_lite.DAG, node_id: str) -> Tuple[int, str]:
        """Deterministic wave ordering key: higher priority first, then node identifier."""
        return (-graph.get_node(node_id).priority, node_id)

    def _execute_node(self, graph: dag_engine_lite.DAG, node_id: str) -> None:
        """Executes one ready node, retrying up to its declared retry budget."""
        definition = graph.get_node(node_id)
        self._states[node_id] = dag_engine_lite.NodeState.READY
        self._states[node_id] = dag_engine_lite.NodeState.RUNNING
        started = time.perf_counter()
        attempt = 0
        while True:
            try:
                value = definition.action()
            except Exception as cause:
                if attempt < definition.retries:
                    attempt += 1
                    continue
                self._states[node_id] = dag_engine_lite.NodeState.FAILED
                self._results[node_id] = dag_engine_lite.NodeResult(
                    node_id=node_id,
                    state=dag_engine_lite.NodeState.FAILED,
                    error=cause,
                    duration_seconds=time.perf_counter() - started,
                    retries_attempted=attempt,
                )
                return

            self._states[node_id] = dag_engine_lite.NodeState.SUCCEEDED
            self._results[node_id] = dag_engine_lite.NodeResult(
                node_id=node_id,
                state=dag_engine_lite.NodeState.SUCCEEDED,
                value=value,
                duration_seconds=time.perf_counter() - started,
                retries_attempted=attempt,
            )
            return

    def _terminate_remaining(
        self,
        graph: dag_engine_lite.DAG,
        state: dag_engine_lite.NodeState,
    ) -> None:
        """Assigns a terminal state and default result to every still-pending node."""
        for node_id in sorted(
            (
                pending_id
                for pending_id, pending_state in self._states.items()
                if pending_state is dag_engine_lite.NodeState.PENDING
            ),
            key=lambda pending_id: self._dispatch_key(graph, pending_id),
        ):
            self._states[node_id] = state
            self._results[node_id] = dag_engine_lite.NodeResult(node_id=node_id, state=state)

    def _nodes_with_state(self, state: dag_engine_lite.NodeState) -> Tuple[str, ...]:
        """Sorted node identifiers whose final state matches the given state."""
        return tuple(
            sorted(
                node_id
                for node_id, node_state in self._states.items()
                if node_state is state
            )
        )

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T20:00:03Z
# LAST_CHANGED: 2026-11-18T19:57:42Z
# CHANGES:
# - [2026-11-18T19:35:57Z] [kind:new] [Lines: 1-2, 5-9, 12-358, 360-363, 366-367, 369-398, 423-487, del@312] [Scope: DAG,DAGRunner] Delta: Implements DAG (node/edge registry, validate, Kahn topological sort with (-priority,node_id) ties, roots/leaves, critical path) plus DAGRunner wave dispatch with FAIL_FAST/CONTINUE_ON_ERROR/SKIP_DOWNSTREAM outcomes and per-node NodeResult records. | Why: Realizes the low/dag_engine_lite_impl.pyi contracts so graph scheduling and execution behavior is available to importers.
# - [2026-11-18T19:46:39Z] [kind:fix] [Lines: 359, 399-406, 411-422, del@413] [Scope: DAGRunner] Delta: _is_ready now takes the failure policy: under CONTINUE_ON_ERROR a FAILED prerequisite is terminal and no longer blocks dispatch, so dependents of failed nodes are executed rather than SKIPPED; SKIP_DOWNSTREAM still skips them. | Why: QA witness: CONTINUE_ON_ERROR must dispatch dependents of FAILED upstreams, not mark them SKIPPED.
# - [2026-11-18T19:57:42Z] [kind:fix] [Lines: 364-365, 368, 407-410, del@312, del@413] [Scope: DAG._find_cycle,DAGRunner.run,DAGRunner._is_ready] Delta: Removed unreachable branches: _find_cycle drops the non-registered-child guard, the wave-stall branch always terminates SKIPPED since FAIL_FAST cancels pending on first FAILED, and _is_ready drops its state-absence guard after validation. | Why: Coverage flagged dead spans 313, 368, 414; edge invariants make those guards unreachable.
# COVERAGE_AUDIT: 2026-11-18T20:00:03Z
# QA_AUDIT: 2026-11-18T19:58:51Z
# --- END AUTOFAB METADATA ---

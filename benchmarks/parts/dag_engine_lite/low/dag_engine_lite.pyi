"""Low-level specification for the synchronous DAG execution and wave scheduling engine."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Any, Callable, Collection, FrozenSet, Generic, List, Mapping, Optional, Protocol, Sequence, Set, Tuple, TypeVar
from support.lib.framework import data_type, operation, singleton_type, test_only
from support.lib.lifecycle import Singleton, SystemTier

T = TypeVar("T")


@data_type
@dataclass(frozen=True)
class DAGError(Exception):
    """Base exception for all DAG engine errors.

    Args:
        message: Diagnostic description of the error.
    """
    message: str


@data_type
@dataclass(frozen=True)
class CycleError(DAGError):
    """Precondition contract violation error raised when a dependency cycle is detected within the DAG.

    Designates an untestable checked precondition violation when caller constructs or validates a cyclic graph.

    Args:
        message: Diagnostic description of the error.
        cycle: Sequence of node identifiers forming the cycle.
    """
    cycle: Tuple[str, ...]


@data_type
@dataclass(frozen=True)
class NodeNotFoundError(DAGError):
    """Precondition contract violation error raised when a referenced node identifier does not exist in the DAG.

    Designates an untestable checked precondition violation when caller references an unregistered node.

    Args:
        message: Diagnostic description of the error.
        node_id: Identifier of the missing node.
    """
    node_id: str


@data_type
@dataclass(frozen=True)
class DuplicateNodeError(DAGError):
    """Precondition contract violation error raised when attempting to add a node identifier that already exists in the DAG.

    Designates an untestable checked precondition violation when caller attempts to add a duplicate node.

    Args:
        message: Diagnostic description of the error.
        node_id: Identifier of the duplicate node.
    """
    node_id: str


@data_type
@dataclass(frozen=True)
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
        retries: Number of additional retry attempts after initial failure (up to 1 + retries total attempts).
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
        results: Mapping of terminal node identifiers (executed, skipped, and cancelled nodes; pre-terminal nodes are omitted) to individual NodeResult outcomes.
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
        - [slug:dag_lite.dag.add_node.duplicate_node]: MUST ensure node_id is not already registered in the graph (checked precondition; raises DuplicateNodeError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.add_node.register_definition]: MUST register the node definition into the graph.
        - [slug:dag_lite.dag.add_node.directed_dependencies]: WHEN dependencies are provided, MUST add directed dependency edges from each dependency to node_id.
        - [slug:dag_lite.dag.add_node.defer_dependency_checks]: MUST defer missing dependency existence checks to validate() and topological_sort() without eagerly raising NodeNotFoundError.
        """
        ...

    @operation
    def add_edge(self, upstream_id: str, downstream_id: str) -> None:
        """Adds a directed dependency edge where downstream depends on upstream.

        Args:
            upstream_id: Identifier of the prerequisite node.
            downstream_id: Identifier of the dependent node.

        PRECONDITIONS:
        - [slug:dag_lite.dag.add_edge.nodes_must_exist]: MUST ensure upstream_id and downstream_id exist in the graph (checked precondition; raises NodeNotFoundError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.add_edge.directed_edge]: MUST establish a directed dependency edge from upstream_id to downstream_id.
        """
        ...

    @operation
    def remove_node(self, node_id: str) -> None:
        """Removes a node and all incident dependency edges from the graph.

        Args:
            node_id: Identifier of the node to remove.

        PRECONDITIONS:
        - [slug:dag_lite.dag.remove_node.node_must_exist]: MUST ensure node_id exists in the graph (checked precondition; raises NodeNotFoundError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.remove_node.purge_incident_edges]: MUST remove the node and its incident edges (leaving surviving dependents' immutable definitions unchanged).
        - [slug:dag_lite.dag.remove_node.purge_scheduler_state]: MUST leave any surviving pending dependent whose remaining graph dependency edges are empty or succeeded eligible for execution.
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
        - [slug:dag_lite.dag.get_node.node_must_exist]: MUST ensure node_id exists in the graph (checked precondition; raises NodeNotFoundError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.get_node.return_definition]: MUST return the NodeDefinition matching node_id.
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
        - [slug:dag_lite.dag.get_dependencies.node_must_exist]: MUST ensure node_id exists in the graph (checked precondition; raises NodeNotFoundError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.get_dependencies.return_upstream]: MUST return all direct upstream dependencies.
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
        - [slug:dag_lite.dag.get_dependents.node_must_exist]: MUST ensure node_id exists in the graph (checked precondition; raises NodeNotFoundError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.get_dependents.return_downstream]: MUST return all direct downstream dependents.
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
        """Test-only observability query returning whether all referenced dependencies across registered nodes exist in the graph.

        POSTCONDITIONS:
        - [slug:dag_lite.dag.observe_dependencies_exist]: MUST return True if and only if every dependency identifier referenced by any registered node is registered in the graph.
        """
        ...

    @test_only
    @operation
    def is_acyclic(self) -> bool:
        """Test-only observability query returning whether the graph contains no directed cycles.

        POSTCONDITIONS:
        - [slug:dag_lite.dag.observe_acyclic]: MUST return True if and only if the graph contains no directed cycles.
        """
        ...

    @operation
    def validate(self) -> None:
        """Validates graph consistency, completeness, and acyclicity.

        PRECONDITIONS:
        - [slug:dag_lite.dag.validate.dependencies_exist]: MUST ensure all referenced dependencies across registered nodes exist in the graph (checked precondition; raises NodeNotFoundError on caller violation).
        - [slug:dag_lite.dag.validate.acyclic_graph]: MUST ensure the graph contains no directed cycles (checked precondition; raises CycleError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.validate.complete_valid]: WHEN all referenced nodes exist and no cycle exists, MUST complete without error.
        """
        ...

    @operation
    def topological_sort(self) -> List[str]:
        """Computes a deterministic topological ordering of all nodes.

        Tie-breaking between independent nodes is resolved first by priority (descending),
        then alphabetically by node_id (ascending).

        Returns:
            List of node identifiers in topological order.

        PRECONDITIONS:
        - [slug:dag_lite.dag.topological_sort.acyclic_graph]: MUST ensure the graph contains no directed cycles (checked precondition; raises CycleError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.topological_sort.dependency_order]: MUST return a valid topological ordering where every prerequisite precedes its dependents.
        - [slug:dag_lite.dag.topological_sort.tie_breaking]: MUST break ties between concurrent ready nodes using priority descending and lexicographical node_id ascending.
        """
        ...

    @operation
    def find_roots(self) -> Set[str]:
        """Returns all root nodes with in-degree zero (no declared dependencies).

        Returns:
            Set of root node identifiers.

        POSTCONDITIONS:
        - [slug:dag_lite.dag.find_roots.zero_deps]: MUST return all registered nodes whose declared dependency set is empty (nodes with unregistered deferred dependencies are not roots).
        """
        ...

    @operation
    def find_leaves(self) -> Set[str]:
        """Returns all leaf nodes with out-degree zero (no registered dependents).

        Returns:
            Set of leaf node identifiers.

        POSTCONDITIONS:
        - [slug:dag_lite.dag.find_leaves.zero_dependents]: MUST return all registered nodes not referenced as a dependency by any registered node.
        """
        ...

    @operation
    def compute_critical_path(
        self,
        estimated_durations: Optional[Mapping[str, float]],
    ) -> Tuple[List[str], float]:
        """Computes the longest weighted dependency path through registered nodes in the graph.

        Args:
            estimated_durations: Optional mapping of node identifiers to duration weights.
                Defaults to 1.0 per node if omitted.

        Returns:
            Tuple of (critical path node identifiers, total path weight).

        POSTCONDITIONS:
        - [slug:dag_lite.dag.critical_path.longest_path]: MUST return a sequence of registered nodes that forms a longest weighted path through the DAG, ignoring unregistered deferred dependency identifiers (tie-breaking between equal-weight paths is unspecified).
        - [slug:dag_lite.dag.critical_path.cumulative_weight]: MUST return the cumulative weight of that path.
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
        - [slug:dag_lite.runner.run.dependencies_exist]: MUST ensure all referenced dependencies across registered nodes exist in the graph (checked precondition; raises NodeNotFoundError on caller violation).
        - [slug:dag_lite.runner.run.acyclic_graph]: MUST ensure the graph contains no directed cycles (checked precondition; raises CycleError on caller violation).

        POSTCONDITIONS:
        - [slug:dag_lite.runner.run.validate_before_waves]: MUST validate graph invariants before commencing execution.
        - [slug:dag_lite.runner.run.sequential_waves]: MUST execute unblocked nodes in topological priority order.
        - [slug:dag_lite.runner.run.retry_failures]: MUST execute up to the configured retries additional attempts after an initial failure (up to 1 + retries total attempts; retries_attempted in 0..retries).
        - [slug:dag_lite.runner.run.apply_failure_policy]: MUST apply the specified failure_policy upon node failure.
        - [slug:dag_lite.runner.run.consolidated_report]: MUST return a DAGRunReport capturing terminal node states (executed, skipped, and cancelled nodes in results; pre-terminal nodes omitted), execution durations, and critical path.
        """
        ...

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-26T20:55:00Z
# LAST_CHANGED: 2026-10-26T20:55:00Z
# CHANGE: Specify duplicate node error on add_node for already registered node identifiers
# SPEC_QA_AUDIT: 2026-10-26T20:55:00Z
# --- END CLEANROOM METADATA ---

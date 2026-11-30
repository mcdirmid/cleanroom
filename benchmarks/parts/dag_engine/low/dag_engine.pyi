"""Low-level specification for the DAG execution and wave scheduling engine."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Any, Callable, Collection, FrozenSet, Generic, List, Mapping, Optional, Protocol, Sequence, Set, Tuple, TypeVar
from support.lib.framework import data_type, operation, singleton_type
from support.lib.lifecycle import Singleton, SystemTier
from pretense import test_only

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
    """Raised when a dependency cycle is detected within the DAG.

    Args:
        message: Diagnostic description of the error.
        cycle: Sequence of node identifiers forming the cycle.
    """
    cycle: Tuple[str, ...]


@data_type
@dataclass(frozen=True)
class NodeNotFoundError(DAGError):
    """Raised when a referenced node identifier does not exist in the DAG.

    Args:
        message: Diagnostic description of the error.
        node_id: Identifier of the missing node.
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


@data_type
@dataclass(frozen=True)
class DAGTimeoutException(Exception):
    """Operational exception raised when overall DAG execution exceeds the allocated timeout."""
    message: str


@data_type
@dataclass(frozen=True)
class DAGCancelledException(Exception):
    """Operational exception raised when DAG execution is explicitly cancelled."""
    message: str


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
    """Policy governing graph execution when a node action fails.

    - FAIL_FAST: Aborts further scheduling and transitions remaining pending/unstarted nodes to CANCELLED.
    - CONTINUE_ON_ERROR: Continues executing independent ready nodes while skipping transitive dependents of failed nodes.
    - SKIP_DOWNSTREAM: Transitions transitive dependents of failed nodes to SKIPPED while executing independent nodes.
    """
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
        timeout_seconds: Optional timeout in seconds for this node action.
        retries: Number of retry attempts on failure.
    """
    node_id: str
    action: Callable[[], T]
    dependencies: FrozenSet[str]
    priority: int = 0
    timeout_seconds: Optional[float] = None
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
        cancelled_nodes: Identifiers of all nodes cancelled prior to execution or aborted by FAIL_FAST/cancel().
        wall_clock_seconds: Total wall-clock time elapsed for the run.
        critical_path: Sequence of node identifiers forming the critical path.
        results: Mapping of node identifier to individual NodeResult outcomes.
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
        timeout_seconds: Optional[float],
        retries: int,
    ) -> None:
        """Adds a task node to the graph.

        Args:
            node_id: Unique string identifier for the node.
            action: Zero-argument callable representing node computation.
            dependencies: Optional collection of upstream node identifiers.
            priority: Scheduling priority (higher executes earlier).
            timeout_seconds: Optional per-node execution timeout.
            retries: Number of permitted retry attempts upon exception.

        POSTCONDITIONS:
        - [slug:dag.dag.add_node.register_definition]: MUST register the node definition into the graph.
        - [slug:dag.dag.add_node.directed_dependencies]: WHEN dependencies are provided, MUST add directed dependency edges from each dependency to node_id.
        """
        ...

    @operation
    def add_edge(self, upstream_id: str, downstream_id: str) -> None:
        """Adds a directed dependency edge where downstream depends on upstream.

        Args:
            upstream_id: Identifier of the prerequisite node.
            downstream_id: Identifier of the dependent node.

        Raises:
            NodeNotFoundError: If either node identifier is missing from the graph.

        PRECONDITIONS:
        - [slug:dag.dag.add_edge.nodes_must_exist]: WHEN upstream_id or downstream_id does not exist, MUST raise NodeNotFoundError.

        POSTCONDITIONS:
        - [slug:dag.dag.add_edge.directed_edge]: MUST establish a directed dependency edge from upstream_id to downstream_id.
        """
        ...

    @operation
    def remove_node(self, node_id: str) -> None:
        """Removes a node and all incident dependency edges from the graph.

        Args:
            node_id: Identifier of the node to remove.

        Raises:
            NodeNotFoundError: If node_id does not exist in the graph.

        PRECONDITIONS:
        - [slug:dag.dag.remove_node.node_must_exist]: WHEN node_id is absent, MUST raise NodeNotFoundError.

        POSTCONDITIONS:
        - [slug:dag.dag.remove_node.purge_incident_edges]: MUST remove the node and its incident edges.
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

        Raises:
            NodeNotFoundError: If node_id is not in the graph.

        PRECONDITIONS:
        - [slug:dag.dag.get_node.node_must_exist]: WHEN node_id is absent, MUST raise NodeNotFoundError.

        POSTCONDITIONS:
        - [slug:dag.dag.get_node.return_definition]: MUST return the NodeDefinition matching node_id.
        """
        ...

    @operation
    def get_dependencies(self, node_id: str) -> Set[str]:
        """Returns direct upstream dependency identifiers for a node.

        Args:
            node_id: Identifier of the node.

        Returns:
            Set of upstream node identifiers.

        Raises:
            NodeNotFoundError: If node_id is not in the graph.

        PRECONDITIONS:
        - [slug:dag.dag.get_dependencies.node_must_exist]: WHEN node_id is absent, MUST raise NodeNotFoundError.

        POSTCONDITIONS:
        - [slug:dag.dag.get_dependencies.return_upstream]: MUST return all direct upstream dependencies.
        """
        ...

    @operation
    def get_dependents(self, node_id: str) -> Set[str]:
        """Returns direct downstream dependent identifiers for a node.

        Args:
            node_id: Identifier of the node.

        Returns:
            Set of downstream node identifiers.

        Raises:
            NodeNotFoundError: If node_id is not in the graph.

        PRECONDITIONS:
        - [slug:dag.dag.get_dependents.node_must_exist]: WHEN node_id is absent, MUST raise NodeNotFoundError.

        POSTCONDITIONS:
        - [slug:dag.dag.get_dependents.return_downstream]: MUST return all direct downstream dependents.
        """
        ...

    @operation
    def all_nodes(self) -> Set[str]:
        """Returns all node identifiers present in the graph.

        Returns:
            Set of all registered node identifiers.
        """
        ...

    @operation
    def validate(self) -> None:
        """Validates graph consistency, completeness, and acyclicity.

        Raises:
            NodeNotFoundError: If any node references a dependency not in the graph.
            CycleError: If any directed cycle exists in the graph.

        PRECONDITIONS:
        - [slug:dag.dag.validate.dependencies_exist]: WHEN a dependency node is missing, MUST raise NodeNotFoundError.
        - [slug:dag.dag.validate.acyclic_graph]: WHEN a cycle exists, MUST raise CycleError containing the cycle sequence.

        POSTCONDITIONS:
        - [slug:dag.dag.validate.complete_valid]: WHEN all referenced nodes exist and no cycle exists, MUST complete without error.
        """
        ...

    @operation
    def topological_sort(self) -> List[str]:
        """Computes a deterministic topological ordering of all nodes.

        Tie-breaking between independent nodes is resolved first by priority (descending),
        then alphabetically by node_id (ascending).

        Returns:
            List of node identifiers in topological order.

        Raises:
            CycleError: If the graph contains a directed cycle.

        PRECONDITIONS:
        - [slug:dag.dag.topological_sort.acyclic_graph]: WHEN a cycle exists, MUST raise CycleError.

        POSTCONDITIONS:
        - [slug:dag.dag.topological_sort.dependency_order]: MUST return a valid topological ordering where every prerequisite precedes its dependents.
        - [slug:dag.dag.topological_sort.tie_breaking]: MUST break ties between concurrent ready nodes using priority descending and name ascending.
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
            estimated_durations: Optional mapping of node identifiers to duration weights.
                Defaults to 1.0 per node if omitted.

        Returns:
            Tuple of (critical path node identifiers, total path weight).

        POSTCONDITIONS:
        - [slug:dag.dag.critical_path.longest_path]: MUST return the sequence of nodes that forms the longest path through the DAG.
        - [slug:dag.dag.critical_path.cumulative_weight]: MUST return the cumulative weight of that path.
        """
        ...


@singleton_type("system")
class DAGRunner(Singleton[SystemTier], Protocol):
    """Executes a DAG under concurrency limits, failure policies, and timeouts."""

    @operation
    def run(
        self,
        timeout_seconds: Optional[float],
        failure_policy: FailurePolicy,
        max_concurrency: int,
    ) -> DAGRunReport:
        """Executes the entire DAG to completion or failure.

        Args:
            timeout_seconds: Optional overall execution timeout in seconds.
            failure_policy: Failure policy applied upon node action failure.
            max_concurrency: Maximum number of worker threads for concurrent execution.

        Returns:
            Consolidated DAGRunReport recording all node outcomes and metrics.

        Raises:
            DAGTimeoutException: If execution exceeds timeout_seconds.
            DAGCancelledException: If cancel() is invoked during execution.

        POSTCONDITIONS:
        - [slug:dag.runner.run.timeout_limit]: WHEN execution exceeds timeout_seconds, MUST raise DAGTimeoutException.
        - [slug:dag.runner.run.abort_on_cancel]: WHEN cancelled during execution, MUST mark running nodes as CANCELLED and raise DAGCancelledException.
        - [slug:dag.runner.run.concurrent_execution]: MUST execute unblocked nodes concurrently up to the configured concurrency limit.
        - [slug:dag.runner.run.retry_failures]: MUST execute retries up to the configured retry count for failed node actions.
        - [slug:dag.runner.run.apply_failure_policy]: MUST apply the specified failure_policy upon node failure.
        - [slug:dag.runner.run.consolidated_report]: MUST return a DAGRunReport capturing all node states, execution durations, and critical path.
        """
        ...

    @operation
    def cancel(self) -> None:
        """Signals active execution to abort, cancelling all non-terminal nodes.

        POSTCONDITIONS:
        - [slug:dag.runner.cancel.abort_execution]: MUST set cancellation status and abort subsequent wave execution.
        """
        ...

    @operation
    @test_only
    def is_cancelled(self) -> bool:
        """Query accessor verifying whether cancellation has been signaled.

        Returns:
            True if cancellation status has been set, False otherwise.

        POSTCONDITIONS:
        - [slug:dag.runner.is_cancelled.cancelled_status]: WHEN cancel() has been called, MUST return True.
        - [slug:dag.runner.is_cancelled.active_status]: WHEN cancel() has not been called, MUST return False.
        """
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-10T07:51:09Z
# LAST_CHANGED: 2026-11-02T19:55:00Z
# CHANGE: Add is_cancelled @test_only observability query to DAGRunner
# SPEC_QA_AUDIT: 2026-11-10T07:51:09Z
# --- END AUTOFAB METADATA ---

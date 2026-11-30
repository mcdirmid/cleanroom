from __future__ import annotations

import unittest
from typing import Any, List, Optional

from support.lib.lifecycle import LifecycleTestCase

from dag_engine_lite.lib.dag_engine_lite import (
    CycleError,
    DuplicateNodeError,
    FailurePolicy,
    NodeNotFoundError,
    NodeState,
)
from dag_engine_lite.lib.dag_engine_lite_impl import DAG as DAGTarget
from dag_engine_lite.lib.dag_engine_lite_impl import DAGRunner as DAGRunnerTarget


class RecordingAction:
    """Zero-argument node action recording invocations and optionally failing a fixed number of times."""

    def __init__(
        self,
        value: Any,
        failures: int = 0,
        order: Optional[List[str]] = None,
        node_id: str = "",
    ) -> None:
        self.value = value
        self.remaining_failures = failures
        self.order = order
        self.node_id = node_id
        self.invocations = 0

    def __call__(self) -> Any:
        self.invocations += 1
        if self.order is not None:
            self.order.append(self.node_id)
        if self.remaining_failures > 0:
            self.remaining_failures -= 1
            raise RuntimeError("simulated node action failure")
        return self.value


class DAGTest(LifecycleTestCase):
    """Unit tests for the directed acyclic graph singleton."""

    target = DAGTarget

    def test_add_node_registers_definition(self) -> None:
        """Verify adding a node registers its immutable definition with the supplied attributes."""
        dag = self.sut
        action = RecordingAction("alpha-value")
        dag.add_node("alpha", action, None, 3, 2)

        self.assertTrue(dag.has_node("alpha"))
        definition = dag.get_node("alpha")
        self.assertEqual(definition.node_id, "alpha")
        self.assertEqual(definition.priority, 3)
        self.assertEqual(definition.retries, 2)
        self.assertEqual(definition.dependencies, frozenset())
        self.assertIs(definition.action, action)

    def test_add_node_with_dependencies_creates_directed_edges(self) -> None:
        """Verify supplied dependencies become directed edges visible to both dependency queries."""
        dag = self.sut
        dag.add_node("upstream", RecordingAction("up"), None, 1, 0)
        dag.add_node("downstream", RecordingAction("down"), ["upstream"], 1, 0)

        self.assertEqual(dag.get_dependencies("downstream"), {"upstream"})
        self.assertEqual(dag.get_dependents("upstream"), {"downstream"})
        self.assertEqual(dag.get_dependencies("upstream"), set())
        self.assertTrue(dag.all_dependencies_exist())

    def test_add_node_defers_missing_dependency_validation(self) -> None:
        """Verify unknown dependency identifiers do not eagerly raise and are observable only via queries."""
        dag = self.sut
        dag.add_node("orphan", RecordingAction("value"), ["not-registered"], 0, 0)

        self.assertTrue(dag.has_node("orphan"))
        self.assertFalse(dag.all_dependencies_exist())

    def test_add_duplicate_node_identifier_raises_duplicate_node_error(self) -> None:
        """Verify re-registering an already registered identifier raises the contracted duplicate error."""
        dag = self.sut
        dag.add_node("alpha", RecordingAction("first"), None, 0, 0)

        with self.assertRaises(DuplicateNodeError) as raised:
            dag.add_node("alpha", RecordingAction("second"), None, 0, 0)
        self.assertEqual(raised.exception.node_id, "alpha")

    def test_add_edge_establishes_directed_dependency(self) -> None:
        """Verify an explicit edge makes the upstream node a dependency of the downstream node."""
        dag = self.sut
        dag.add_node("upstream", RecordingAction("up"), None, 0, 0)
        dag.add_node("downstream", RecordingAction("down"), None, 0, 0)
        dag.add_edge("upstream", "downstream")

        self.assertEqual(dag.get_dependencies("downstream"), {"upstream"})
        self.assertEqual(dag.get_dependents("upstream"), {"downstream"})

    def test_add_edge_with_unregistered_nodes_raises_node_not_found_error(self) -> None:
        """Verify edges referencing unregistered endpoints raise the contracted missing node error."""
        dag = self.sut
        dag.add_node("known", RecordingAction("value"), None, 0, 0)

        with self.assertRaises(NodeNotFoundError) as raised:
            dag.add_edge("known", "missing")
        self.assertEqual(raised.exception.node_id, "missing")

        with self.assertRaises(NodeNotFoundError):
            dag.add_edge("missing", "known")

    def test_remove_node_purges_node_and_incident_edges(self) -> None:
        """Verify removing a node deletes it and every incident dependency edge."""
        dag = self.sut
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("middle", RecordingAction("b"), ["first"], 0, 0)
        dag.add_node("last", RecordingAction("c"), ["middle"], 0, 0)

        dag.remove_node("middle")

        self.assertFalse(dag.has_node("middle"))
        self.assertEqual(dag.all_nodes(), {"first", "last"})
        self.assertEqual(dag.get_dependents("first"), set())
        self.assertEqual(dag.get_dependencies("last"), set())

    def test_remove_unregistered_node_raises_node_not_found_error(self) -> None:
        """Verify removing an identifier absent from the graph raises the contracted missing node error."""
        dag = self.sut
        dag.add_node("known", RecordingAction("value"), None, 0, 0)

        with self.assertRaises(NodeNotFoundError) as raised:
            dag.remove_node("ghost")
        self.assertEqual(raised.exception.node_id, "ghost")

    def test_has_node_reports_absent_identifier(self) -> None:
        """Verify existence checks return False for identifiers never registered."""
        dag = self.sut
        dag.add_node("known", RecordingAction("value"), None, 0, 0)

        self.assertTrue(dag.has_node("known"))
        self.assertFalse(dag.has_node("never-added"))

    def test_queries_for_unregistered_node_raise_node_not_found_error(self) -> None:
        """Verify definition and dependency lookups on missing identifiers raise the contracted error."""
        dag = self.sut
        dag.add_node("known", RecordingAction("value"), None, 0, 0)

        with self.assertRaises(NodeNotFoundError) as raised:
            dag.get_node("ghost")
        self.assertEqual(raised.exception.node_id, "ghost")

        with self.assertRaises(NodeNotFoundError):
            dag.get_dependencies("ghost")

        with self.assertRaises(NodeNotFoundError):
            dag.get_dependents("ghost")

    def test_all_nodes_returns_snapshot_of_registered_identifiers(self) -> None:
        """Verify the node listing exposes exactly the identifiers currently registered."""
        dag = self.sut
        dag.add_node("alpha", RecordingAction("a"), None, 0, 0)
        dag.add_node("beta", RecordingAction("b"), ["alpha"], 0, 0)

        self.assertEqual(dag.all_nodes(), {"alpha", "beta"})
        dag.add_node("gamma", RecordingAction("c"), None, 0, 0)
        self.assertEqual(dag.all_nodes(), {"alpha", "beta", "gamma"})
        snapshot = dag.all_nodes()
        snapshot.add("phantom")
        self.assertNotIn("phantom", dag.all_nodes())

    def test_is_acyclic_reports_cycle_free_graphs(self) -> None:
        """Verify the acyclicity query returns True while no directed cycle exists."""
        dag = self.sut
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 0, 0)

        self.assertTrue(dag.is_acyclic())

    def test_is_acyclic_reports_graphs_with_directed_cycles(self) -> None:
        """Verify the acyclicity query returns False once an edge closes a directed cycle."""
        dag = self.sut
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 0, 0)
        dag.add_edge("second", "first")

        self.assertFalse(dag.is_acyclic())

    def test_validate_accepts_well_formed_graph(self) -> None:
        """Verify validation completes without error for a graph whose dependencies exist and are acyclic."""
        dag = self.sut
        dag.add_node("first", RecordingAction("a"), None, 1, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 2, 0)
        dag.add_node("third", RecordingAction("c"), ["first", "second"], 3, 0)

        dag.validate()
        self.assertTrue(dag.all_dependencies_exist())
        self.assertTrue(dag.is_acyclic())

    def test_validate_missing_dependency_raises_node_not_found_error(self) -> None:
        """Verify deferred dependency checks surface as the contracted missing node error during validation."""
        dag = self.sut
        dag.add_node("orphan", RecordingAction("value"), ["not-registered"], 0, 0)

        with self.assertRaises(NodeNotFoundError) as raised:
            dag.validate()
        self.assertEqual(raised.exception.node_id, "not-registered")

    def test_validate_cycle_raises_cycle_error(self) -> None:
        """Verify validation of a cyclic graph raises the contracted cycle error with the witnessed cycle."""
        dag = self.sut
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 0, 0)
        dag.add_edge("second", "first")

        with self.assertRaises(CycleError) as raised:
            dag.validate()
        self.assertTrue(raised.exception.cycle)

    def test_topological_sort_orders_prerequisites_before_dependents(self) -> None:
        """Verify the deterministic ordering places every prerequisite before its dependents."""
        dag = self.sut
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 0, 0)
        dag.add_node("third", RecordingAction("c"), ["second"], 0, 0)

        order = dag.topological_sort()
        self.assertEqual(order, ["first", "second", "third"])

    def test_topological_sort_breaks_ties_by_priority_then_identifier(self) -> None:
        """Verify concurrently ready nodes are ordered by descending priority then ascending identifier."""
        dag = self.sut
        dag.add_node("beta", RecordingAction("b"), None, 2, 0)
        dag.add_node("alpha", RecordingAction("a"), None, 2, 0)
        dag.add_node("gamma", RecordingAction("g"), None, 5, 0)

        order = dag.topological_sort()
        self.assertEqual(order, ["gamma", "alpha", "beta"])

    def test_topological_sort_cycle_raises_cycle_error(self) -> None:
        """Verify ordering a cyclic graph raises the contracted cycle error."""
        dag = self.sut
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 0, 0)
        dag.add_edge("second", "first")

        with self.assertRaises(CycleError):
            dag.topological_sort()

    def test_find_roots_and_leaves_report_degrees(self) -> None:
        """Verify root and leaf queries return nodes with zero in-degree and zero out-degree."""
        dag = self.sut
        dag.add_node("root", RecordingAction("r"), None, 0, 0)
        dag.add_node("middle", RecordingAction("m"), ["root"], 0, 0)
        dag.add_node("leaf", RecordingAction("l"), ["middle"], 0, 0)
        dag.add_node("standalone", RecordingAction("s"), None, 0, 0)

        self.assertEqual(dag.find_roots(), {"root", "standalone"})
        self.assertEqual(dag.find_leaves(), {"leaf", "standalone"})

    def test_compute_critical_path_defaults_to_unit_weights(self) -> None:
        """Verify the longest dependency chain is returned with unit weights when no durations are supplied."""
        dag = self.sut
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 0, 0)
        dag.add_node("third", RecordingAction("c"), ["second"], 0, 0)

        path, weight = dag.compute_critical_path(None)
        self.assertEqual(list(path), ["first", "second", "third"])
        self.assertEqual(weight, 3.0)

    def test_compute_critical_path_uses_estimated_durations(self) -> None:
        """Verify the weighted longest path through branching dependencies is returned with its total weight."""
        dag = self.sut
        dag.add_node("start", RecordingAction("s"), None, 0, 0)
        dag.add_node("short", RecordingAction("t"), ["start"], 0, 0)
        dag.add_node("long", RecordingAction("u"), ["start"], 0, 0)
        dag.add_node("end", RecordingAction("e"), ["short", "long"], 0, 0)

        path, weight = dag.compute_critical_path(
            {"start": 2.0, "short": 1.0, "long": 5.0, "end": 1.0}
        )
        self.assertEqual(list(path), ["start", "long", "end"])
        self.assertEqual(weight, 8.0)

    def test_compute_critical_path_of_empty_graph_is_empty_and_zero(self) -> None:
        """Verify an empty graph yields an empty path with zero cumulative weight."""
        dag = self.sut
        path, weight = dag.compute_critical_path(None)

        self.assertEqual(list(path), [])
        self.assertEqual(weight, 0.0)


class DAGRunnerTest(LifecycleTestCase):
    """Unit tests for the sequential DAG execution runner singleton."""

    target = DAGRunnerTarget

    def _graph(self) -> Any:
        """Resolve the active graph singleton used by the runner to stage nodes."""
        return self.get_singleton(DAGTarget)

    def test_run_executes_every_node_and_reports_terminal_states(self) -> None:
        """Verify a dependency chain completes with succeeded states, recorded values, and the critical path."""
        dag = self._graph()
        dag.add_node("first", RecordingAction("a"), None, 1, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 1, 0)
        dag.add_node("third", RecordingAction("c"), ["second"], 1, 0)

        report = self.sut.run(FailurePolicy.FAIL_FAST)

        self.assertEqual(report.total_nodes, 3)
        self.assertEqual(sorted(report.succeeded_nodes), ["first", "second", "third"])
        self.assertEqual(tuple(report.failed_nodes), ())
        self.assertEqual(tuple(report.skipped_nodes), ())
        self.assertEqual(tuple(report.cancelled_nodes), ())
        self.assertGreaterEqual(report.wall_clock_seconds, 0.0)
        self.assertEqual(list(report.critical_path), ["first", "second", "third"])
        self.assertEqual(report.results["first"].state, NodeState.SUCCEEDED)
        self.assertEqual(report.results["first"].value, "a")
        self.assertEqual(report.results["first"].retries_attempted, 0)
        self.assertGreaterEqual(report.results["third"].duration_seconds, 0.0)

    def test_run_dispatches_ready_nodes_in_priority_then_identifier_order(self) -> None:
        """Verify unblocked nodes are dispatched in descending priority and ascending identifier order."""
        dag = self._graph()
        order: List[str] = []
        dag.add_node("beta", RecordingAction("b", 0, order, "beta"), None, 2, 0)
        dag.add_node("alpha", RecordingAction("a", 0, order, "alpha"), None, 2, 0)
        dag.add_node("gamma", RecordingAction("g", 0, order, "gamma"), None, 5, 0)

        report = self.sut.run(FailurePolicy.FAIL_FAST)

        self.assertEqual(order, ["gamma", "alpha", "beta"])
        self.assertEqual(report.total_nodes, 3)
        self.assertEqual(sorted(report.succeeded_nodes), ["alpha", "beta", "gamma"])

    def test_run_retries_a_failing_action_until_it_succeeds(self) -> None:
        """Verify a failing action is retried up to the configured retries and the eventual value is recorded."""
        dag = self._graph()
        action = RecordingAction("recovered", failures=2)
        dag.add_node("flaky", action, None, 0, 2)

        report = self.sut.run(FailurePolicy.CONTINUE_ON_ERROR)

        self.assertEqual(action.invocations, 3)
        self.assertEqual(report.results["flaky"].state, NodeState.SUCCEEDED)
        self.assertEqual(report.results["flaky"].value, "recovered")
        self.assertEqual(report.results["flaky"].retries_attempted, 2)
        self.assertEqual(tuple(report.succeeded_nodes), ("flaky",))

    def test_run_records_exhausted_retries_as_a_failed_node(self) -> None:
        """Verify an always-failing action attempts one run plus its retries and reports a failed terminal state."""
        dag = self._graph()
        action = RecordingAction("never", failures=3)
        dag.add_node("doomed", action, None, 0, 2)

        report = self.sut.run(FailurePolicy.CONTINUE_ON_ERROR)

        self.assertEqual(action.invocations, 3)
        self.assertEqual(tuple(report.failed_nodes), ("doomed",))
        result = report.results["doomed"]
        self.assertEqual(result.state, NodeState.FAILED)
        self.assertEqual(result.retries_attempted, 2)
        self.assertIsNotNone(result.error)
        self.assertIsNone(result.value)

    def test_run_fail_fast_halts_before_downstream_dependents(self) -> None:
        """Verify the fail-fast policy stops execution so downstream dependents are never dispatched."""
        dag = self._graph()
        failing = RecordingAction("boom", failures=1)
        downstream = RecordingAction("down", 0, None, "downstream")
        dag.add_node("boom", failing, None, 0, 0)
        dag.add_node("downstream", downstream, ["boom"], 0, 0)

        report = self.sut.run(FailurePolicy.FAIL_FAST)

        self.assertEqual(tuple(report.failed_nodes), ("boom",))
        self.assertEqual(downstream.invocations, 0)
        self.assertEqual(tuple(report.succeeded_nodes), ())

    def test_run_continue_on_error_still_executes_dependents(self) -> None:
        """Verify the continue-on-error policy keeps dispatching dependents after an upstream failure."""
        dag = self._graph()
        failing = RecordingAction("boom", failures=1)
        downstream = RecordingAction("down", 0, None, "downstream")
        dag.add_node("boom", failing, None, 0, 0)
        dag.add_node("downstream", downstream, ["boom"], 0, 0)

        report = self.sut.run(FailurePolicy.CONTINUE_ON_ERROR)

        self.assertEqual(tuple(report.failed_nodes), ("boom",))
        self.assertEqual(downstream.invocations, 1)
        self.assertEqual(report.results["downstream"].state, NodeState.SUCCEEDED)
        self.assertEqual(report.results["downstream"].value, "down")
        self.assertEqual(sorted(report.succeeded_nodes), ["downstream"])

    def test_run_skip_downstream_marks_dependents_as_skipped(self) -> None:
        """Verify the skip-downstream policy marks dependents of a failed node as skipped without execution."""
        dag = self._graph()
        failing = RecordingAction("boom", failures=1)
        downstream = RecordingAction("down", 0, None, "downstream")
        dag.add_node("boom", failing, None, 0, 0)
        dag.add_node("downstream", downstream, ["boom"], 0, 0)

        report = self.sut.run(FailurePolicy.SKIP_DOWNSTREAM)

        self.assertEqual(tuple(report.failed_nodes), ("boom",))
        self.assertEqual(tuple(report.skipped_nodes), ("downstream",))
        result = report.results["downstream"]
        self.assertEqual(result.state, NodeState.SKIPPED)
        self.assertIsNone(result.value)
        self.assertEqual(result.retries_attempted, 0)
        self.assertEqual(downstream.invocations, 0)

    def test_run_missing_dependency_raises_node_not_found_error(self) -> None:
        """Verify execution validates dependency existence before dispatching any wave."""
        dag = self._graph()
        dag.add_node("orphan", RecordingAction("value"), ["not-registered"], 0, 0)

        with self.assertRaises(NodeNotFoundError) as raised:
            self.sut.run(FailurePolicy.FAIL_FAST)
        self.assertEqual(raised.exception.node_id, "not-registered")

    def test_run_cyclic_graph_raises_cycle_error(self) -> None:
        """Verify execution validates acyclicity before dispatching any wave."""
        dag = self._graph()
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 0, 0)
        dag.add_edge("second", "first")

        with self.assertRaises(CycleError):
            self.sut.run(FailurePolicy.FAIL_FAST)

    def test_run_executes_dependent_left_without_prerequisites_after_removal(self) -> None:
        """Verify removing a prerequisite leaves the surviving dependent eligible for execution."""
        dag = self._graph()
        dag.add_node("first", RecordingAction("a"), None, 0, 0)
        dag.add_node("second", RecordingAction("b"), ["first"], 0, 0)
        dag.remove_node("first")

        report = self.sut.run(FailurePolicy.FAIL_FAST)

        self.assertEqual(report.total_nodes, 1)
        self.assertEqual(tuple(report.succeeded_nodes), ("second",))
        self.assertEqual(report.results["second"].value, "b")


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T20:00:03Z
# LAST_CHANGED: 2026-11-18T19:42:02Z
# CHANGES:
# - [2026-11-18T19:42:02Z] [kind:new] [Lines: 4-449] [Scope: DAGTest, DAGRunnerTest, RecordingAction] Delta: Added DAGTest/DAGRunnerTest suites: duplicate node error, deferred dependency checks, edge/remove precondition errors, validate and sort cycle plus priority tie-breaks, roots/leaves, critical path, retries, and failure policies. | Why: Cover every contracted precondition error and conditional postcondition of DAG and DAGRunner, including the new DuplicateNodeError branch.
# COVERAGE_AUDIT: 2026-11-18T20:00:03Z
# QA_AUDIT: 2026-11-18T19:58:51Z
# --- END AUTOFAB METADATA ---

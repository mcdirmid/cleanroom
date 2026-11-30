"""Pretense implementation state machine and real-SUT tests for reactive_dag_impl."""

from __future__ import annotations

from typing import Callable, Collection, Sequence
import unittest

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import LifecycleRegistry, LifecycleTestCase, enter_phase, get_singleton, system
from benchmarks.parts.reactive_dag.lib.reactive_dag import (
    BatchMode,
    BatchStateError,
    CyclicDependencyError,
    DuplicateNodeError,
    ReactiveGraph,
    UnknownNodeError,
)
from benchmarks.parts.reactive_dag.lib.reactive_dag_impl import ReactiveGraphImpl
from benchmarks.parts.reactive_dag.pretense.reactive_dag_pretense import (
    ReactiveGraphStateMachine,
)


class ReactiveGraphImplStateMachine(ReactiveGraphStateMachine):
    """Implementation state machine binding ReactiveGraphImpl."""

    def inner_has_cycle_candidate(self) -> bool:
        return False

    def inner_batch_active(self) -> bool:
        return sut(ReactiveGraph).batch_mode == BatchMode.ACTIVE

    def inner_registered_nodes(self) -> Collection[str]:
        return sut(ReactiveGraph).registered_nodes()

    def inner_set_input(self, node_id: str, value: int) -> None:
        sut(ReactiveGraph).set_input(node_id, value)

    def inner_define_node(
        self,
        node_id: str,
        deps: Sequence[str],
        compute: Callable[[Sequence[int]], int],
    ) -> None:
        sut(ReactiveGraph).define_node(node_id, deps, compute)

    def inner_evaluate(self, node_id: str) -> int:
        return sut(ReactiveGraph).evaluate(node_id)

    def inner_invalidate(self, node_id: str) -> None:
        sut(ReactiveGraph).invalidate(node_id)

    def inner_begin_batch(self) -> None:
        sut(ReactiveGraph).begin_batch()

    def inner_commit_batch(self) -> None:
        sut(ReactiveGraph).commit_batch()

    def inner_rollback_batch(self) -> None:
        sut(ReactiveGraph).rollback_batch()

    def inner_batch_mode(self) -> BatchMode:
        return sut(ReactiveGraph).batch_mode


def make_sut() -> ReactiveGraph:
    registry = LifecycleRegistry()
    registry.register_singleton(ReactiveGraphImpl)
    enter_phase(system, registry=registry).__enter__()
    return get_singleton(ReactiveGraph)


ReactiveGraphImplFuzzTest = compile_hypothesis_test_case(
    ReactiveGraphImplStateMachine,
    sut_factory=make_sut,
    name="ReactiveGraphImplFuzzTest",
)


class TestReactiveGraphImplReal(LifecycleTestCase):
    """Real-SUT scenario tests covering early cutoff, diamond glitch-freedom, cycles, and batches."""

    target = ReactiveGraphImpl

    def setUp(self) -> None:
        super().setUp()
        self.sut = get_singleton(ReactiveGraph)
        self.sm = ReactiveGraphImplStateMachine(
            singletons={ReactiveGraphImpl: self.sut, ReactiveGraph: self.sut}
        )
        self.checked = self.sm.as_checked(ReactiveGraph, self.sut)

    def test_early_cutoff_and_diamond_glitch_free(self) -> None:
        self.sut.set_input("a", 2)
        self.sut.define_node("sq", ("a",), lambda v: v[0] * v[0])
        self.sut.define_node("plus1", ("sq",), lambda v: v[0] + 1)
        self.sut.define_node("times2", ("sq",), lambda v: v[0] * 2)
        seen_pairs: list[tuple[int, int]] = []

        def join(vals: Sequence[int]) -> int:
            seen_pairs.append((vals[0], vals[1]))
            return vals[0] + vals[1]

        self.sut.define_node("join", ("plus1", "times2"), join)
        self.assertEqual(self.sut.evaluate("join"), 13)
        self.assertEqual(self.sut.execution_count("join"), 1)

        # Early cutoff: a = -2 keeps sq == 4 unchanged -> downstream stays un-recomputed
        self.sut.set_input("a", -2)
        self.assertEqual(self.sut.evaluate("join"), 13)
        self.assertEqual(self.sut.execution_count("sq"), 2)
        self.assertEqual(self.sut.execution_count("join"), 1)

        # Diamond glitch-freedom: a = 3 changes sq -> 9; join runs once with (10, 18)
        self.sut.set_input("a", 3)
        self.assertEqual(self.sut.evaluate("join"), 28)
        self.assertEqual(self.sut.execution_count("join"), 2)
        self.assertEqual(seen_pairs[-1], (10, 18))

        # Explicit invalidate forces recomputation
        self.sut.invalidate("join")
        self.assertTrue(self.sut.is_dirty("join"))
        self.assertEqual(self.sut.evaluate("join"), 28)
        self.assertEqual(self.sut.execution_count("join"), 3)

        # Transitive diamond node registration exercises diamond reachability check
        self.sut.define_node("summary", ("join",), lambda v: v[0] + 10)
        self.assertEqual(self.sut.evaluate("summary"), 38)

    def test_batch_commit_and_rollback(self) -> None:
        self.sut.set_input("x", 1)
        self.sut.begin_batch()
        self.assertEqual(self.sut.batch_mode, BatchMode.ACTIVE)
        self.sut.set_input("x", 99)
        self.sut.rollback_batch()
        self.assertEqual(self.sut.batch_mode, BatchMode.IDLE)
        self.assertEqual(self.sut.evaluate("x"), 1)

        self.sut.begin_batch()
        self.sut.set_input("x", 5)
        self.sut.commit_batch()
        self.assertEqual(self.sut.evaluate("x"), 5)

    def test_duplicate_node_violates(self) -> None:
        self.sut.set_input("x", 1)
        self.checked.violating(DuplicateNodeError).define_node("x", (), lambda v: 0)

    def test_cycle_violates(self) -> None:
        self.sut.define_node("a", ("b",), lambda v: v[0])
        self.checked.violating(CyclicDependencyError).define_node("b", ("a",), lambda v: v[0])

    def test_unknown_eval_violates(self) -> None:
        self.checked.violating(UnknownNodeError).evaluate("missing")

    def test_unknown_dep_eval_violates(self) -> None:
        self.sut.define_node("d", ("missing_dep",), lambda v: v[0])
        self.checked.violating(UnknownNodeError).evaluate("d")

    def test_unknown_invalidate_violates(self) -> None:
        self.checked.violating(UnknownNodeError).invalidate("missing")

    def test_unknown_exec_count_violates(self) -> None:
        self.checked.violating(UnknownNodeError).execution_count("missing")

    def test_unknown_is_dirty_violates(self) -> None:
        self.checked.violating(UnknownNodeError).is_dirty("missing")

    def test_commit_batch_idle_violates(self) -> None:
        self.checked.violating(BatchStateError).commit_batch()

    def test_rollback_batch_idle_violates(self) -> None:
        self.checked.violating(BatchStateError).rollback_batch()

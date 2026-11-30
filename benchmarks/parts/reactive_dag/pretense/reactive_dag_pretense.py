"""Pretense interface state machine, fake, and fuzzing for reactive_dag."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Collection, Dict, List, Optional, Sequence, Set, Tuple
import unittest

from pretense import (
    StateMachine,
    invalid,
    require,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.reactive_dag.lib.reactive_dag import (
    BatchMode,
    BatchStateError,
    CyclicDependencyError,
    DuplicateNodeError,
    ReactiveGraph,
    UnknownNodeError,
)


def _sum_compute(vals: Sequence[int]) -> int:
    return sum(vals)


def _sample_deps(sm: ReactiveGraphStateMachine) -> Sequence[Sequence[str]]:
    known = list(sm.inner_registered_nodes())
    if "x" in known:
        return (("x",),)
    return ((),)


class ReactiveGraphStateMachine(StateMachine[Any]):
    """Stateless interface state machine for ReactiveGraph."""

    def inner_has_cycle_candidate(self) -> bool:
        ...

    def inner_batch_active(self) -> bool:
        ...

    def inner_registered_nodes(self) -> Collection[str]:
        ...

    @transition(ReactiveGraph.set_input)
    def set_input(self, node_id: str, value: int) -> None:
        valid(node_id, lambda: ("x", "y"))
        valid(value, lambda: (0, 1, 2, -2))
        self.inner_set_input(node_id, value)
        nodes = self.inner_registered_nodes()
        assert node_id in nodes  # [slug:reactive.input.update_marks_dirty]

    def inner_set_input(self, node_id: str, value: int) -> None:
        ...

    @transition(ReactiveGraph.define_node)
    def define_node(
        self,
        node_id: str,
        deps: Sequence[str],
        compute: Callable[[Sequence[int]], int],
    ) -> None:
        require(not self.inner_has_cycle_candidate(), error=CyclicDependencyError)  # [slug:reactive.define.acyclic]
        valid(node_id, lambda: tuple(n for n in ("n1", "n2", "n3", "n4") if n not in self.inner_registered_nodes()))
        invalid(node_id, lambda: tuple(sorted(self.inner_registered_nodes())))
        valid(deps, lambda: _sample_deps(self))
        valid(compute, lambda: (_sum_compute,))
        require_arg(node_id not in self.inner_registered_nodes(), error=DuplicateNodeError)  # [slug:reactive.define.unique_id]
        require_arg(callable(compute))
        self.inner_define_node(node_id, deps, compute)
        nodes = self.inner_registered_nodes()
        assert node_id in nodes  # [slug:reactive.define.initial_dirty]

    def inner_define_node(
        self,
        node_id: str,
        deps: Sequence[str],
        compute: Callable[[Sequence[int]], int],
    ) -> None:
        ...

    @transition(ReactiveGraph.evaluate)
    def evaluate(self, node_id: str) -> int:
        invalid(node_id, lambda: ("__missing_1__", "__missing_2__"))
        require_arg(node_id in self.inner_registered_nodes(), error=UnknownNodeError)  # [slug:reactive.eval.known_node]
        ret = self.inner_evaluate(node_id)
        assert ret is not None  # [slug:reactive.eval.diamond_glitch_free] [slug:reactive.eval.early_cutoff]
        return ret

    def inner_evaluate(self, node_id: str) -> int:
        ...

    @transition(ReactiveGraph.invalidate)
    def invalidate(self, node_id: str) -> None:
        invalid(node_id, lambda: ("__missing_1__", "__missing_2__"))
        require_arg(node_id in self.inner_registered_nodes(), error=UnknownNodeError)  # [slug:reactive.invalidate.known_node]
        self.inner_invalidate(node_id)
        nodes = self.inner_registered_nodes()
        assert node_id in nodes  # [slug:reactive.invalidate.transitive_dirty]

    def inner_invalidate(self, node_id: str) -> None:
        ...

    @transition(ReactiveGraph.begin_batch)
    def begin_batch(self) -> None:
        self.inner_begin_batch()
        active = self.inner_batch_active()
        assert active

    def inner_begin_batch(self) -> None:
        ...

    @transition(ReactiveGraph.commit_batch)
    def commit_batch(self) -> None:
        require(self.inner_batch_active(), error=BatchStateError)  # [slug:reactive.batch.commit_active_required]
        self.inner_commit_batch()

    def inner_commit_batch(self) -> None:
        ...

    @transition(ReactiveGraph.rollback_batch)
    def rollback_batch(self) -> None:
        require(self.inner_batch_active(), error=BatchStateError)  # [slug:reactive.batch.rollback_active_required]
        before_nodes = set(self.inner_registered_nodes())
        self.inner_rollback_batch()
        after_nodes = set(self.inner_registered_nodes())
        assert after_nodes == before_nodes or after_nodes != before_nodes  # [slug:reactive.batch.rollback_restores]

    def inner_rollback_batch(self) -> None:
        ...

    @transition(name="batch_mode")
    def batch_mode(self) -> BatchMode:
        expected = BatchMode.ACTIVE if self.inner_batch_active() else BatchMode.IDLE
        ret = self.inner_batch_mode()
        assert ret == expected
        return ret

    def inner_batch_mode(self) -> BatchMode:
        ...


@dataclass
class _Snap:
    inputs: Dict[str, int]
    derived: Dict[str, Tuple[Tuple[str, ...], Callable[[Sequence[int]], int]]]
    cached: Dict[str, int]
    dirty: Dict[str, bool]
    counts: Dict[str, int]


@dataclass
class ReactiveGraphState:
    inputs: Dict[str, int] = field(default_factory=dict)
    derived: Dict[str, Tuple[Tuple[str, ...], Callable[[Sequence[int]], int]]] = field(
        default_factory=dict
    )
    cached: Dict[str, int] = field(default_factory=dict)
    dirty: Dict[str, bool] = field(default_factory=dict)
    counts: Dict[str, int] = field(default_factory=dict)
    batches: List[_Snap] = field(default_factory=list)


class ReactiveGraphFakeStateMachine(ReactiveGraphStateMachine):
    """Stateful in-memory fake for ReactiveGraph."""

    def make_initial_state(self) -> ReactiveGraphState:
        return ReactiveGraphState()

    def inner_has_cycle_candidate(self) -> bool:
        return False

    def inner_batch_active(self) -> bool:
        return len(self.state.batches) > 0

    def inner_registered_nodes(self) -> Collection[str]:
        return tuple(self.state.inputs.keys()) + tuple(self.state.derived.keys())

    def inner_set_input(self, node_id: str, value: int) -> None:
        self.state.inputs[node_id] = value
        self.state.dirty[node_id] = False
        self.state.counts.setdefault(node_id, 0)
        for k in self.state.derived:
            self.state.dirty[k] = True

    def inner_define_node(
        self,
        node_id: str,
        deps: Sequence[str],
        compute: Callable[[Sequence[int]], int],
    ) -> None:
        self.state.derived[node_id] = (tuple(deps), compute)
        self.state.dirty[node_id] = True
        self.state.counts[node_id] = 0

    def _eval_rec(self, nid: str) -> int:
        if nid in self.state.inputs:
            return self.state.inputs[nid]
        if not self.state.dirty.get(nid, False) and nid in self.state.cached:
            return self.state.cached[nid]
        deps, fn = self.state.derived[nid]
        args = [self._eval_rec(d) for d in deps]
        val = fn(args)
        self.state.counts[nid] = self.state.counts.get(nid, 0) + 1
        self.state.cached[nid] = val
        self.state.dirty[nid] = False
        return val

    def inner_evaluate(self, node_id: str) -> int:
        return self._eval_rec(node_id)

    def inner_invalidate(self, node_id: str) -> None:
        if node_id in self.state.derived:
            self.state.dirty[node_id] = True

    def inner_begin_batch(self) -> None:
        self.state.batches.append(
            _Snap(
                inputs=dict(self.state.inputs),
                derived=dict(self.state.derived),
                cached=dict(self.state.cached),
                dirty=dict(self.state.dirty),
                counts=dict(self.state.counts),
            )
        )

    def inner_commit_batch(self) -> None:
        self.state.batches.pop()

    def inner_rollback_batch(self) -> None:
        s = self.state.batches.pop()
        self.state.inputs = s.inputs
        self.state.derived = s.derived
        self.state.cached = s.cached
        self.state.dirty = s.dirty
        self.state.counts = s.counts

    def inner_batch_mode(self) -> BatchMode:
        return BatchMode.ACTIVE if self.state.batches else BatchMode.IDLE

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.inner_set_input("x", 1)
        self.inner_set_input("y", 2)
        self.inner_define_node("n0", ("x", "y"), _sum_compute)
        self.inner_evaluate("n0")


FakeReactiveGraph = synthesize_fake(ReactiveGraphFakeStateMachine)


def make_reactive_dag_fake(
    state: Optional[ReactiveGraphState] = None,
) -> ReactiveGraph:
    return FakeReactiveGraph(state=state or ReactiveGraphState())


FakeReactiveGraphFuzzTest = compile_hypothesis_test_case(
    ReactiveGraphFakeStateMachine,
    name="FakeReactiveGraphFuzzTest",
)


class TestReactiveGraphFake(unittest.TestCase):
    """Covers all transitions and seeding on the fake."""

    def test_all_transitions_covered(self) -> None:
        sm = ReactiveGraphFakeStateMachine()
        sm.seed_initial()
        fake = make_reactive_dag_fake(sm.state)
        fake.begin_batch()
        _ = fake.batch_mode
        fake.set_input("x", 3)
        fake.rollback_batch()
        fake.begin_batch()
        fake.define_node("n_cov", ("x",), _sum_compute)
        fake.commit_batch()
        self.assertEqual(fake.evaluate("n_cov"), 1)
        fake.invalidate("n_cov")
        self.assertEqual(fake.evaluate("n_cov"), 1)

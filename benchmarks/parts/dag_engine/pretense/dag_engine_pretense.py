"""Pretense interface state machine, fake, and fuzzing for dag_engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Collection, Dict, List, Mapping, Optional, Set, Tuple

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
from benchmarks.parts.dag_engine.lib.dag_engine import (
    DAG,
    NodeDefinition,
    NodeNotFoundError,
)


def _ok_action() -> str:
    return "ok"


class DAGStateMachine(StateMachine[Any]):
    """Stateless interface state machine for DAG."""

    def inner_all_nodes(self) -> Set[str]:
        ...

    @transition(DAG.add_node)
    def add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
        timeout_seconds: Optional[float],
        retries: int,
    ) -> None:
        valid(node_id, lambda: ("n1", "n2", "n3", "n4"))
        valid(action, lambda: (_ok_action,))
        valid(dependencies, lambda: (None, ()))
        valid(priority, lambda: (0, 1, 5))
        valid(timeout_seconds, lambda: (None, 1.0, 5.0))
        valid(retries, lambda: (0, 1))
        require_arg(callable(action))
        require_arg(timeout_seconds is None or timeout_seconds > 0.0)
        require_arg(retries >= 0)
        self.inner_add_node(node_id, action, dependencies, priority, timeout_seconds, retries)
        assert node_id in self.inner_all_nodes()

    def inner_add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
        timeout_seconds: Optional[float],
        retries: int,
    ) -> None:
        ...

    @transition(DAG.has_node)
    def has_node(self, node_id: str) -> bool:
        valid(node_id, lambda: ("n1", "n2", "missing"))
        nodes = self.inner_all_nodes()
        ret = self.inner_has_node(node_id)
        assert ret == (node_id in nodes)
        return ret

    def inner_has_node(self, node_id: str) -> bool:
        ...

    @transition(DAG.remove_node)
    def remove_node(self, node_id: str) -> None:
        invalid(node_id, lambda: ("__missing__",))
        require_arg(node_id in self.inner_all_nodes(), error=NodeNotFoundError)
        self.inner_remove_node(node_id)
        assert node_id not in self.inner_all_nodes()

    def inner_remove_node(self, node_id: str) -> None:
        ...

    @transition(DAG.topological_sort)
    def topological_sort(self) -> List[str]:
        nodes = self.inner_all_nodes()
        ret = self.inner_topological_sort()
        assert set(ret) == nodes and len(ret) == len(nodes)
        return ret

    def inner_topological_sort(self) -> List[str]:
        ...


@dataclass
class DAGState:
    nodes: Dict[str, NodeDefinition[Any]] = field(default_factory=dict)


class DAGFakeStateMachine(DAGStateMachine):
    """Stateful in-memory fake for DAG."""

    def make_initial_state(self) -> DAGState:
        return DAGState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.nodes["n1"] = NodeDefinition("n1", _ok_action, frozenset(), 0, None, 0)

    def inner_all_nodes(self) -> Set[str]:
        return set(self.state.nodes.keys())

    def inner_add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
        timeout_seconds: Optional[float],
        retries: int,
    ) -> None:
        deps = frozenset(dependencies or ())
        self.state.nodes[node_id] = NodeDefinition(node_id, action, deps, priority, timeout_seconds, retries)

    def inner_has_node(self, node_id: str) -> bool:
        return node_id in self.state.nodes

    def inner_remove_node(self, node_id: str) -> None:
        self.state.nodes.pop(node_id, None)

    def inner_topological_sort(self) -> List[str]:
        return sorted(self.state.nodes.keys())


FakeDAG = synthesize_fake(DAGFakeStateMachine)


def make_dag_fake(state: Optional[DAGState] = None) -> Any:
    return FakeDAG(state=state)


FakeDAGFuzzTest = compile_hypothesis_test_case(
    DAGFakeStateMachine,
    name="FakeDAGFuzzTest",
)

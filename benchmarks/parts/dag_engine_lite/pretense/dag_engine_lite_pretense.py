"""Pretense interface state machine, fake, and fuzzing for dag_engine_lite."""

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
from benchmarks.parts.dag_engine_lite.lib.dag_engine_lite import (
    DAG,
    DAGRunReport,
    DAGRunner,
    DuplicateNodeError,
    FailurePolicy,
    NodeDefinition,
    NodeNotFoundError,
    NodeState,
)


def _ok_action() -> str:
    return "ok"


class DAGStateMachine(StateMachine[Any]):
    """Stateless interface state machine for DAG."""

    def inner_all_nodes(self) -> Set[str]:
        ...

    def inner_all_dependencies_exist(self) -> bool:
        ...

    def inner_is_acyclic(self) -> bool:
        ...

    @transition(DAG.add_node)
    def add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
        retries: int,
    ) -> None:
        valid(node_id, lambda: tuple(n for n in ("n1", "n2", "n3", "n4") if n not in self.inner_all_nodes()))
        invalid(node_id, lambda: tuple(sorted(self.inner_all_nodes())))
        valid(action, lambda: (_ok_action,))
        valid(dependencies, lambda: (None, ()))
        valid(priority, lambda: (0, 1, 5))
        valid(retries, lambda: (0, 1))
        require_arg(node_id not in self.inner_all_nodes(), error=DuplicateNodeError)
        require_arg(callable(action))
        require_arg(retries >= 0)
        self.inner_add_node(node_id, action, dependencies, priority, retries)
        nodes = self.inner_all_nodes()
        assert node_id in nodes

    def inner_add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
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
        require(self.inner_all_dependencies_exist(), error=NodeNotFoundError)
        require(self.inner_is_acyclic())
        nodes = self.inner_all_nodes()
        ret = self.inner_topological_sort()
        assert set(ret) == nodes and len(ret) == len(nodes)
        return ret

    def inner_topological_sort(self) -> List[str]:
        ...


@dataclass
class DAGState:
    nodes: Dict[str, NodeDefinition[Any]] = field(default_factory=dict)
    edges: Dict[str, Set[str]] = field(default_factory=dict)


class DAGFakeStateMachine(DAGStateMachine):
    """Stateful in-memory fake for DAG."""

    def make_initial_state(self) -> DAGState:
        return DAGState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.nodes["n1"] = NodeDefinition("n1", _ok_action, (), 0, 0)
        self.state.edges["n1"] = set()

    def inner_all_nodes(self) -> Set[str]:
        return set(self.state.nodes.keys())

    def inner_all_dependencies_exist(self) -> bool:
        return all(d in self.state.nodes for deps in self.state.edges.values() for d in deps)

    def inner_is_acyclic(self) -> bool:
        return True

    def inner_add_node(
        self,
        node_id: str,
        action: Callable[[], Any],
        dependencies: Optional[Collection[str]],
        priority: int,
        retries: int,
    ) -> None:
        deps = tuple(dependencies or ())
        self.state.nodes[node_id] = NodeDefinition(node_id, action, deps, priority, retries)
        self.state.edges[node_id] = set(deps)

    def inner_has_node(self, node_id: str) -> bool:
        return node_id in self.state.nodes

    def inner_remove_node(self, node_id: str) -> None:
        self.state.nodes.pop(node_id, None)
        self.state.edges.pop(node_id, None)
        for deps in self.state.edges.values():
            deps.discard(node_id)

    def inner_topological_sort(self) -> List[str]:
        return sorted(self.state.nodes.keys())


FakeDAG = synthesize_fake(DAGFakeStateMachine)


def make_dag_fake(state: Optional[DAGState] = None) -> Any:
    return FakeDAG(state=state)


FakeDAGFuzzTest = compile_hypothesis_test_case(
    DAGFakeStateMachine,
    name="FakeDAGFuzzTest",
)

"""In-memory incremental reactive DAG and memoization engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Collection, Dict, List, Optional, Sequence, Set, Tuple
from support.lib.lifecycle import singleton
from . import reactive_dag


@dataclass(frozen=True)
class _DerivedSpec:
    node_id: str
    deps: Tuple[str, ...]
    compute: Callable[[Sequence[int]], int]


@dataclass
class _BatchSnapshot:
    inputs: Dict[str, int]
    derived: Dict[str, _DerivedSpec]
    dependents: Dict[str, Set[str]]
    cached: Dict[str, int]
    dirty: Dict[str, bool]
    force_dirty: Set[str]
    exec_counts: Dict[str, int]


@singleton
class ReactiveGraphImpl(reactive_dag.ReactiveGraph):
    """Concrete incremental reactive DAG engine implementation."""

    tier = "system"

    def __init__(self) -> None:
        self._inputs: Dict[str, int] = {}
        self._derived: Dict[str, _DerivedSpec] = {}
        self._dependents: Dict[str, Set[str]] = {}
        self._cached: Dict[str, int] = {}
        self._dirty: Dict[str, bool] = {}
        self._force_dirty: Set[str] = set()
        self._exec_counts: Dict[str, int] = {}
        self._batches: List[_BatchSnapshot] = []

    def _exists(self, node_id: str) -> bool:
        return node_id in self._inputs or node_id in self._derived

    def _mark_transitive_dirty(self, root: str) -> None:
        stack = [root]
        visited: Set[str] = set()
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            if cur in self._derived:
                self._dirty[cur] = True
            for dep in self._dependents.get(cur, ()):
                stack.append(dep)

    def set_input(self, node_id: str, value: int) -> None:
        changed = node_id not in self._inputs or self._inputs[node_id] != value
        self._inputs[node_id] = value
        if node_id not in self._exec_counts:
            self._exec_counts[node_id] = 0
        self._dirty[node_id] = False
        if changed:
            for dep in self._dependents.get(node_id, ()):
                self._mark_transitive_dirty(dep)

    def _can_reach(self, start: str, target: str) -> bool:
        stack = [start]
        visited: Set[str] = set()
        while stack:
            cur = stack.pop()
            if cur == target:
                return True
            if cur in visited:
                continue
            visited.add(cur)
            spec = self._derived.get(cur)
            if spec is not None:
                stack.extend(spec.deps)
        return False

    def define_node(
        self,
        node_id: str,
        deps: Sequence[str],
        compute: Callable[[Sequence[int]], int],
    ) -> None:
        if self._exists(node_id):
            raise reactive_dag.DuplicateNodeError(
                message=f"Node '{node_id}' already exists.",
                node_id=node_id,
            )
        dep_tuple = tuple(deps)
        for d in dep_tuple:
            if d == node_id or self._can_reach(d, node_id):
                raise reactive_dag.CyclicDependencyError(
                    message=f"Adding '{node_id}' introduces a dependency cycle.",
                    node_id=node_id,
                )
        self._derived[node_id] = _DerivedSpec(
            node_id=node_id,
            deps=dep_tuple,
            compute=compute,
        )
        for d in dep_tuple:
            self._dependents.setdefault(d, set()).add(node_id)
        self._dirty[node_id] = True
        self._force_dirty.add(node_id)
        self._exec_counts[node_id] = 0

    def _collect_topo(self, target: str) -> List[str]:
        order: List[str] = []
        state: Dict[str, int] = {}

        def dfs(nid: str) -> None:
            if not self._exists(nid):
                raise reactive_dag.UnknownNodeError(
                    message=f"Unknown node or dependency '{nid}'.",
                    node_id=nid,
                )
            st = state.get(nid, 0)
            if st == 2:
                return
            state[nid] = 1
            spec = self._derived.get(nid)
            if spec is not None:
                for d in spec.deps:
                    dfs(d)
            state[nid] = 2
            order.append(nid)

        dfs(target)
        return order

    def evaluate(self, node_id: str) -> int:
        if not self._exists(node_id):
            raise reactive_dag.UnknownNodeError(
                message=f"Unknown node '{node_id}'.",
                node_id=node_id,
            )
        if node_id in self._inputs:
            return self._inputs[node_id]

        topo = self._collect_topo(node_id)
        changed_nodes: Set[str] = set()
        for nid in topo:
            if nid in self._inputs:
                val = self._inputs[nid]
                if nid not in self._cached or self._cached[nid] != val:
                    self._cached[nid] = val
                    changed_nodes.add(nid)
                continue
            if not self._dirty.get(nid, False):
                continue
            spec = self._derived[nid]
            needs_run = (
                nid in self._force_dirty
                or nid not in self._cached
                or any(d in changed_nodes for d in spec.deps)
            )
            if needs_run:
                arg_vals = [
                    self._inputs[d] if d in self._inputs else self._cached[d]
                    for d in spec.deps
                ]
                new_val = spec.compute(arg_vals)
                self._exec_counts[nid] = self._exec_counts.get(nid, 0) + 1
                if nid not in self._cached or self._cached[nid] != new_val:
                    self._cached[nid] = new_val
                    changed_nodes.add(nid)
            self._dirty[nid] = False
            self._force_dirty.discard(nid)
        return self._cached[node_id]

    def invalidate(self, node_id: str) -> None:
        if not self._exists(node_id):
            raise reactive_dag.UnknownNodeError(
                message=f"Unknown node '{node_id}'.",
                node_id=node_id,
            )
        self._force_dirty.add(node_id)
        self._mark_transitive_dirty(node_id)

    def begin_batch(self) -> None:
        self._batches.append(
            _BatchSnapshot(
                inputs=dict(self._inputs),
                derived=dict(self._derived),
                dependents={k: set(v) for k, v in self._dependents.items()},
                cached=dict(self._cached),
                dirty=dict(self._dirty),
                force_dirty=set(self._force_dirty),
                exec_counts=dict(self._exec_counts),
            )
        )

    def commit_batch(self) -> None:
        if not self._batches:
            raise reactive_dag.BatchStateError(message="No active batch to commit.")
        self._batches.pop()

    def rollback_batch(self) -> None:
        if not self._batches:
            raise reactive_dag.BatchStateError(message="No active batch to roll back.")
        snap = self._batches.pop()
        self._inputs = snap.inputs
        self._derived = snap.derived
        self._dependents = snap.dependents
        self._cached = snap.cached
        self._dirty = snap.dirty
        self._force_dirty = snap.force_dirty
        self._exec_counts = snap.exec_counts

    def execution_count(self, node_id: str) -> int:
        if not self._exists(node_id):
            raise reactive_dag.UnknownNodeError(
                message=f"Unknown node '{node_id}'.",
                node_id=node_id,
            )
        return self._exec_counts.get(node_id, 0)

    def is_dirty(self, node_id: str) -> bool:
        if not self._exists(node_id):
            raise reactive_dag.UnknownNodeError(
                message=f"Unknown node '{node_id}'.",
                node_id=node_id,
            )
        return self._dirty.get(node_id, False)

    @property
    def batch_mode(self) -> reactive_dag.BatchMode:
        return (
            reactive_dag.BatchMode.ACTIVE
            if self._batches
            else reactive_dag.BatchMode.IDLE
        )

    def registered_nodes(self) -> Collection[str]:
        return tuple(self._inputs.keys()) + tuple(self._derived.keys())

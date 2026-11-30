"""
## External Mechanics & API Documentation

The `kahn_topology_ext` external component defines the declarative topological ordering, cycle attribution, and critical-path optimality laws for directed acyclic graphs. External boundary specifications define no standalone library files; dependent components realize these laws using their own chosen internal representations and algorithms.

**Topological Ordering & Cycle Laws**

- **Partial Order & Linear Extension**: Given registered nodes `V` and directed edges `E` (upstream `u -> v` downstream), a valid topological order `L` is a permutation of `V` such that every edge `(u, v) in E` has `u` appearing strictly before `v` in `L`.
- **Deterministic Priority Tie-Breaking Law**: At each position `i` in `L`, among all unplaced nodes whose upstream prerequisites all appear before `i`, the selected node minimizes `(-priority(v), v)` (highest priority first, breaking ties by ascending lexical `node_id`).
- **Cycle Attribution Invariant**: When no linear extension exists (`G` contains a directed cycle), failure raises `CycleError` carrying a cyclic node sequence `(v_1, v_2, ..., v_1)` witnessed by `E`.

**Critical Path Optimality Laws**

- **Weighted Longest-Path Relation**: Given node duration weights `w(v)` (defaulting to `1.0` when unspecified), the earliest completion time `E(v)` satisfies `E(v) = w(v) + max({E(u) | (u, v) in E}, default=0.0)`.
- **Critical Path Law**: For a non-empty DAG, `compute_critical_path` returns `(path, total_weight)` where `total_weight = max(E(v) for v in V)` and `path` is a dependency path `(v_1, ..., v_k)` from a root to a maximal-completion node realizing `sum(w(v_i)) == total_weight`, breaking completion-time ties deterministically by `(E(v), v)`. For an empty DAG, it returns `([], 0.0)`.

## Build Dependencies

(none)

## Usage Snippets

### `Declarative Topology & Critical-Path Boundary Contracts`

```python
from typing import Collection, List, Mapping, Optional, Sequence, Set, Tuple

# Abstract signatures only; implementations choose their own data structures and traversal mechanics.
def kahn_topological_sort(
    nodes: Collection[str],
    upstream: Mapping[str, Set[str]],
    downstream: Mapping[str, Set[str]],
    priorities: Mapping[str, float],
    cycle_error_cls: type[Exception],
) -> List[str]:
    ...

def compute_critical_path_dp(
    topological_order: Sequence[str],
    upstream: Mapping[str, Set[str]],
    durations: Optional[Mapping[str, float]] = None,
) -> Tuple[List[str], float]:
    ...
```
"""

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-11-11T20:41:00Z
# LAST_CHANGED: 2026-11-11T20:41:00Z
# CHANGE: Grounding specification alignment for Kahn's topological sorting and critical path
# CODE_HASH: 000000000000
# SPEC_QA_AUDIT: 2026-11-11T20:41:00Z
# --- END CLEANROOM METADATA ---

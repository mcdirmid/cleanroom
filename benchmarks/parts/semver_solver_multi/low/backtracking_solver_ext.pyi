"""
## External Mechanics & API Documentation

The `backtracking_solver_ext` external component defines the declarative search-space, optimality, and conflict-attribution laws for dependency resolution with Minimum Remaining Values (MRV) variable ordering and descending precedence tie-breaking. External boundary specifications define no standalone library files; dependent components realize these laws using their own chosen internal representations and search strategies.

**Domain & Assignment Relations**

- **Constraint Closure**: Given root dependencies `R` and a partial assignment `A: PackageName -> PackageRelease`, the active constraint set `C(A)` maps each package name `p` to the multiset of `(requester, range_constraint)` pairs contributed by `R` (with requester `"root"`) and by `rel.dependencies` for every `(q, rel)` in `A`.
- **Viability Relation**: For an unassigned package `p in dom(C(A)) - dom(A)`, the viable release set `viable(p, C(A))` consists of all registered releases of `p` whose version satisfies every range constraint in `C(A)[p]` (empty if `p` is unregistered or missing).
- **Valid Complete Assignment**: `A` is a valid complete solution iff `dom(C(A)) == dom(A)` and for every `(q, rel)` in `A` and every dependency `dep` in `rel.dependencies`, `A[dep.name].version` satisfies `dep.range_constraint`.

**Deterministic Optimality & Search-Order Laws**

- **MRV Variable Selection Law**: At any partial assignment `A` with `dom(C(A)) - dom(A)` non-empty, the next variable `p` selected for branching minimizes `(|viable(p, C(A))|, p)` (fewest viable candidate releases, breaking ties by ascending lexical order on package name).
- **Descending Value Ordering Law**: Candidate releases in `viable(p, C(A))` are ordered by descending semantic version precedence (`VersionEngine.compare_precedence`), prioritizing higher versions over lower versions.
- **Deterministic Solution Law**: When multiple valid complete assignments exist, the solver selects the first valid complete assignment in the lexicographic search tree induced by the MRV variable selection law and descending value ordering law.

**Failure & Conflict Attribution Invariants**

- **Exhaustion & Unsatisfiability**: A branch fails whenever some `p in dom(C(A)) - dom(A)` has `viable(p, C(A)) == empty`, or when assigning a release introduces a dependency `dep` on an already-assigned `q in dom(A)` whose assigned version violates `dep.range_constraint`.
- **Conflict Attribution Invariant**: When no valid complete assignment exists, conflict attribution records the packages whose viable set became empty or whose assigned version was violated, together with their requesting packages, so failure diagnostics identify the involved conflicting packages and a non-empty explanation of the unsatisfiable constraints.

## Build Dependencies

(none)

## Usage Snippets

### `Declarative Solver Boundary Contract`

```python
from typing import Any, Callable, Mapping, Optional, Sequence, Tuple

# Abstract signature only; implementations choose their own search mechanics
# (e.g., recursive search, explicit stack, or constraint propagation) satisfying the laws above.
def solve_search(
    root_dependencies: Sequence[Any],
    get_releases: Callable[[str], Sequence[Any]],
    satisfies: Callable[[Any, Any], bool],
) -> Tuple[Optional[Mapping[str, Any]], Sequence[str], Sequence[str], Tuple[str, ...]]:
    ...
```
"""

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-30T18:15:00Z
# LAST_CHANGED: 2026-10-30T18:15:00Z
# CHANGE: Refactor backtracking_solver_ext to algorithmic reference mechanics without application requirements or exception raising
# SPEC_QA_AUDIT: 2026-10-30T18:15:00Z
# --- END CLEANROOM METADATA ---

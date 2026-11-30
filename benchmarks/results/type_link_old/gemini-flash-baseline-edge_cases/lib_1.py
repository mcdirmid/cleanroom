# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_164010_gemini-flash_type_link_old_baseline
# Timestamp: 2026-11-22T16:40:10.561371+00:00
# Benchmark Task: type_link_old
# Model: gemini-flash (Tier 3)
# Methodology: baseline
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 238,063
#   Cached Inbound Tokens:   4,037,120
#   Outbound Tokens:         105,453
#   Total Tokens:            4,380,636
#   Financial Cost ($USD):   $1.4508
#   Wall Clock Duration:     606.18s
#   Step Latencies (s):      []
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       11
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Interface contracts and domain types for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Protocol, Sequence
from support.lib.framework import data_type, operation, singleton_type, test_only, variant
from support.lib.lifecycle import Singleton, SystemTier


@data_type
@dataclass
class TypeLinkError(Exception):
    """Base contract error for incremental type linking operations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str

    def __str__(self) -> str:
        return self.message


@data_type
@dataclass
class UnknownModuleError(TypeLinkError):
    """Raised when referencing an unregistered module identifier.

    Args:
        message: Diagnostic description of the error.
        module_id: Missing module identifier.
    """

    module_id: str


@data_type
@dataclass
class DuplicateModuleError(TypeLinkError):
    """Raised when registering a module identifier that already exists.

    Args:
        message: Diagnostic description of the error.
        module_id: Colliding module identifier.
    """

    module_id: str


@data_type
@dataclass
class ModuleDependencyCycleError(TypeLinkError):
    """Raised when module imports form a directed dependency cycle.

    Args:
        message: Diagnostic description of the error.
        cycle: Ordered tuple of module identifiers forming the cycle.
    """

    cycle: tuple[str, ...]


@data_type
@dataclass
class MissingImportError(TypeLinkError):
    """Raised when a module declares an unregistered import or a required module is still imported.

    Args:
        message: Diagnostic description of the error.
        module_id: Module identifier referencing or blocking the import.
        missing_import: Missing or referenced imported module identifier.
    """

    module_id: str
    missing_import: str


@data_type
@dataclass
class TypeCheckError(TypeLinkError):
    """Raised when Hindley-Milner type inference, unification, or binding lookup fails.

    Args:
        message: Diagnostic description of the error.
        module_id: Module identifier where the type error occurred.
        binding_name: Binding name associated with the error.
    """

    module_id: str
    binding_name: str


@data_type
@dataclass
class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, orphan rules, supertrait entailment, or overlap checks fail.

    Args:
        message: Diagnostic description of the error.
        module_id: Module identifier where the coherence error occurred.
        trait_name: Trait name associated with the error.
    """

    module_id: str
    trait_name: str


@data_type
@dataclass(frozen=True)
class TypeTerm:
    """Base algebraic type term in the Hindley-Milner type language."""

    ...


@variant
@dataclass(frozen=True)
class TVar(TypeTerm):
    """Type variable term.

    Args:
        name: Variable identifier.
    """

    name: str


@variant
@dataclass(frozen=True)
class TCon(TypeTerm):
    """Type constructor application term.

    Args:
        name: Constructor name.
        args: Ordered tuple of type arguments.
    """

    name: str
    args: tuple[TypeTerm, ...] = ()


@variant
@dataclass(frozen=True)
class TFun(TypeTerm):
    """Function arrow type term.

    Args:
        param: Parameter type term.
        ret: Return type term.
    """

    param: TypeTerm
    ret: TypeTerm


@variant
@dataclass(frozen=True)
class TRecord(TypeTerm):
    """Closed structural record type term.

    Args:
        fields: Sequence of (field_name, field_type) pairs.
    """

    fields: tuple[tuple[str, TypeTerm], ...]


@variant
@dataclass(frozen=True)
class TProj(TypeTerm):
    """Associated type projection term.

    Args:
        target: Receiver type term being projected.
        trait_name: Trait declaring the associated type.
        assoc_name: Associated type name declared on the trait.
    """

    target: TypeTerm
    trait_name: str
    assoc_name: str


@data_type
@dataclass(frozen=True)
class TraitConstraint:
    """Qualified trait bound over a type term.

    Args:
        trait_name: Required trait identifier.
        target: Constrained type term.
    """

    trait_name: str
    target: TypeTerm


@data_type
@dataclass(frozen=True)
class Scheme:
    """Qualified polymorphic type scheme with universally quantified variables.

    Args:
        quantified: Ordered tuple of bound variable names.
        body: Underlying type term.
        constraints: Ordered tuple of reduced trait constraints.
    """

    quantified: tuple[str, ...]
    body: TypeTerm
    constraints: tuple[TraitConstraint, ...] = ()


@data_type
@dataclass(frozen=True)
class Expr:
    """Base expression node in the module AST."""

    ...


@variant
@dataclass(frozen=True)
class Var(Expr):
    """Variable reference expression.

    Args:
        name: Local, module-local, or imported binding reference.
    """

    name: str


@variant
@dataclass(frozen=True)
class Lit(Expr):
    """Built-in scalar literal expression.

    Args:
        kind: Built-in scalar type constructor name ("Int", "Bool", or "Str").
    """

    kind: str


@variant
@dataclass(frozen=True)
class Lam(Expr):
    """Lambda abstraction expression.

    Args:
        param: Bound parameter name.
        body: Lambda body expression.
    """

    param: str
    body: Expr


@variant
@dataclass(frozen=True)
class App(Expr):
    """Function application expression.

    Args:
        func: Callee expression.
        arg: Argument expression.
    """

    func: Expr
    arg: Expr


@variant
@dataclass(frozen=True)
class Let(Expr):
    """Let-polymorphic local binding expression.

    Args:
        name: Bound variable name.
        value: Bound value expression.
        body: Body expression evaluated in the extended environment.
    """

    name: str
    value: Expr
    body: Expr


@variant
@dataclass(frozen=True)
class Record(Expr):
    """Record literal expression.

    Args:
        fields: Ordered tuple of (field_name, field_expr) pairs.
    """

    fields: tuple[tuple[str, Expr], ...]


@variant
@dataclass(frozen=True)
class FieldAccess(Expr):
    """Record field projection expression.

    Args:
        target: Target record expression.
        field_name: Projected field name.
    """

    target: Expr
    field_name: str


@variant
@dataclass(frozen=True)
class TraitMethodCall(Expr):
    """Trait method dispatch expression.

    Args:
        trait_name: Target trait name.
        method_name: Method name declared on the trait.
        receiver: Receiver expression whose inferred type selects the implementation.
        args: Ordered tuple of method argument expressions.
    """

    trait_name: str
    method_name: str
    receiver: Expr
    args: tuple[Expr, ...] = ()


@data_type
@dataclass(frozen=True)
class BindingDef:
    """Top-level binding definition inside a module.

    Args:
        name: Binding identifier.
        expr: Binding expression.
    """

    name: str
    expr: Expr


@data_type
@dataclass(frozen=True)
class MethodSig:
    """Method signature declared within a trait definition.

    Args:
        name: Method identifier.
        params: Ordered tuple of parameter type terms.
        ret: Return type term.
    """

    name: str
    params: tuple[TypeTerm, ...]
    ret: TypeTerm


@data_type
@dataclass(frozen=True)
class TraitDef:
    """Trait declaration with optional supertraits, associated types, and method signatures.

    Args:
        name: Trait identifier.
        type_param: Name of the trait's type parameter variable.
        supertraits: Ordered tuple of required supertrait names.
        methods: Ordered tuple of declared method signatures.
        assoc_types: Ordered tuple of declared associated type names.
    """

    name: str
    type_param: str
    supertraits: tuple[str, ...] = ()
    methods: tuple[MethodSig, ...] = ()
    assoc_types: tuple[str, ...] = ()


@data_type
@dataclass(frozen=True)
class TraitImpl:
    """Trait implementation associating a trait with a head type term, bounds, and associated types.

    Args:
        trait_name: Implemented trait identifier.
        head: Head type term for the implementation.
        bounds: Required trait constraints over head type variables.
        assoc_bindings: Associated type bindings pairing assoc_name with TypeTerm.
    """

    trait_name: str
    head: TypeTerm
    bounds: tuple[TraitConstraint, ...] = ()
    assoc_bindings: tuple[tuple[str, TypeTerm], ...] = ()


@data_type
@dataclass(frozen=True)
class ModuleDef:
    """Complete module unit submitted to the type linker.

    Args:
        module_id: Unique module identifier.
        imports: Ordered tuple of direct dependency module identifiers.
        type_decls: Nominal type constructor names declared locally in this module.
        traits: Trait definitions declared in this module.
        impls: Trait implementations declared in this module.
        bindings: Sequential top-level binding definitions in this module.
    """

    module_id: str
    imports: tuple[str, ...] = ()
    type_decls: tuple[str, ...] = ()
    traits: tuple[TraitDef, ...] = ()
    impls: tuple[TraitImpl, ...] = ()
    bindings: tuple[BindingDef, ...] = ()


@data_type
@dataclass(frozen=True)
class WorkspaceReport:
    """Summary of an incremental workspace check or atomic batch.

    Args:
        checked_modules: Ordered tuple of module identifiers re-checked during this pass.
        skipped_modules: Ordered tuple of module identifiers skipped via early cutoff or clean state.
        total_bindings: Total number of exported bindings across all post-commit certified modules.
    """

    checked_modules: tuple[str, ...]
    skipped_modules: tuple[str, ...]
    total_bindings: int


@singleton_type
class TypeLinker(Singleton[SystemTier], Protocol):
    """Incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    @operation
    def register_module(self, module: ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        ...

    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        ...

    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        ...

    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        ...

    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        ...

    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        ...

    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        ...

    @test_only
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        ...

    @test_only
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
        """Return the registered ModuleDef for module_id."""
        ...

    @test_only
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        ...

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T16:50:12Z
# LAST_CHANGED: 2026-11-22T16:50:12Z
# CHANGES:
# - [2026-11-22T16:50:12Z] [kind:behavior] [Lines: NEW] Delta: Updated +12 (TypeLinkError.__str__, TypeLinker.register_module, TypeLinker.update_module, TypeLinker.remove_module)
# COVERAGE_AUDIT: 2026-11-22T16:50:12Z
# QA_AUDIT: 2026-11-22T16:50:12Z
# TEST_REQ_AUDIT: 2026-11-22T16:50:12Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
from typing import Any, Callable, Collection, Mapping, Optional, Sequence
from support.lib.lifecycle import InTier, SystemTier, singleton
from . import type_link_old
from .type_link_old import (
    App,
    BindingDef,
    DuplicateModuleError,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    MethodSig,
    MissingImportError,
    ModuleDef,
    ModuleDependencyCycleError,
    Record,
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitCoherenceError,
    TraitConstraint,
    TraitDef,
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)


_MAX_DISCHARGE_DEPTH = 32


@dataclass(frozen=True)
class _ModuleSnapshot:
    module: ModuleDef
    bindings: dict[str, Scheme]
    digest: tuple[Any, ...]
    traits_or_impls_changed: bool


@dataclass
class _InferContext:
    module_id: str
    binding_name: str
    imports: tuple[str, ...]
    imported_bindings: dict[str, dict[str, Scheme]]
    visible_traits: dict[str, TraitDef]
    visible_impls: tuple[type_link_old.TraitImpl, ...]
    supertraits_map: dict[str, set[str]]
    subst: dict[str, TypeTerm]
    constraints: list[TraitConstraint]
    counter: int = 0

    def fresh_var(self) -> TVar:
        name = f"_v{self.counter}"
        self.counter += 1
        return TVar(name)


def _find_cycle(modules: dict[str, ModuleDef]) -> Optional[tuple[str, ...]]:
    """Return an ordered cycle tuple if the module import graph contains a directed cycle."""
    state: dict[str, int] = {}
    path: list[str] = []

    def dfs(node: str) -> Optional[tuple[str, ...]]:
        state[node] = 1
        path.append(node)
        for imp in modules[node].imports:
            st = state.get(imp, 0)
            if st == 1:
                idx = path.index(imp)
                return tuple(path[idx:] + [imp])
            if st == 0:
                found = dfs(imp)
                if found is not None:
                    return found
        path.pop()
        state[node] = 2
        return None

    for mid in sorted(modules.keys()):
        if state.get(mid, 0) == 0:
            found = dfs(mid)
            if found is not None:
                return found
    return None


def _topological_order(modules: dict[str, ModuleDef]) -> list[str]:
    """Return module identifiers in deterministic dependency-first topological order."""
    in_degree: dict[str, int] = {}
    dependents: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        unique_imps = tuple(dict.fromkeys(mod.imports))
        in_degree[mid] = len(unique_imps)
        for imp in unique_imps:
            dependents[imp].append(mid)

    heap: list[str] = [mid for mid, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)
    order: list[str] = []
    while heap:
        curr = heapq.heappop(heap)
        order.append(curr)
        for dep in dependents[curr]:
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                heapq.heappush(heap, dep)
    return order


def _reverse_dependents(modules: dict[str, ModuleDef], root_id: str) -> set[str]:
    """Return all modules that transitively import root_id."""
    rev: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        for imp in mod.imports:
            rev[imp].append(mid)
    visited: set[str] = set()
    stack = list(rev[root_id])
    while stack:
        curr = stack.pop()
        if curr not in visited:
            visited.add(curr)
            stack.extend(rev[curr])
    return visited


def _transitive_imports(modules: dict[str, ModuleDef], root_id: str) -> list[str]:
    """Return all modules in root_id's transitive import closure in deterministic BFS order."""
    seen: set[str] = {root_id}
    queue: list[str] = [root_id]
    order: list[str] = []
    idx = 0
    while idx < len(queue):
        curr = queue[idx]
        idx += 1
        order.append(curr)
        for imp in modules[curr].imports:
            if imp not in seen:
                seen.add(imp)
                queue.append(imp)
    return order


def _check_record_duplicates(
    term: TypeTerm,
    error_factory: Callable[[str], Exception],
) -> None:
    """Validate that no TRecord nested in term contains duplicate field names."""
    if isinstance(term, TCon):
        for arg in term.args:
            _check_record_duplicates(arg, error_factory)
    elif isinstance(term, TFun):
        _check_record_duplicates(term.param, error_factory)
        _check_record_duplicates(term.ret, error_factory)
    elif isinstance(term, TRecord):
        seen_fields: set[str] = set()
        for fname, ftype in term.fields:
            if fname in seen_fields:
                raise error_factory(f"Duplicate record field '{fname}'")
            seen_fields.add(fname)
            _check_record_duplicates(ftype, error_factory)
    elif isinstance(term, TProj):
        _check_record_duplicates(term.target, error_factory)


def _ftv(term: TypeTerm) -> set[str]:
    """Return free type variable names in term."""
    if isinstance(term, TVar):
        return {term.name}
    if isinstance(term, TCon):
        vars_out: set[str] = set()
        for arg in term.args:
            vars_out.update(_ftv(arg))
        return vars_out
    if isinstance(term, TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, TRecord):
        vars_out = set()
        for _, ftype in term.fields:
            vars_out.update(_ftv(ftype))
        return vars_out
    assert isinstance(term, TProj)
    return _ftv(term.target)


def _ftv_env(env: dict[str, Scheme]) -> set[str]:
    """Return free type variable names across all schemes in env."""
    out: set[str] = set()
    for scheme in env.values():
        out.update(_ftv(scheme.body) - set(scheme.quantified))
    return out


def _apply_subst(subst: Mapping[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    """Apply variable-to-term substitution homomorphically while guarding against self-bindings."""
    if isinstance(term, TVar):
        if term.name in subst and subst[term.name] != term:
            return _apply_subst(subst, subst[term.name])
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_apply_subst(subst, a) for a in term.args))
    if isinstance(term, TFun):
        return TFun(_apply_subst(subst, term.param), _apply_subst(subst, term.ret))
    if isinstance(term, TRecord):
        return TRecord(tuple((k, _apply_subst(subst, v)) for k, v in term.fields))
    assert isinstance(term, TProj)
    return TProj(_apply_subst(subst, term.target), term.trait_name, term.assoc_name)


def _freshen_term(term: TypeTerm, mapping: dict[str, str], prefix: str) -> TypeTerm:
    """Rename all type variables in term consistently using a deterministic prefix."""
    if isinstance(term, TVar):
        if term.name not in mapping:
            mapping[term.name] = f"{prefix}{len(mapping)}"
        return TVar(mapping[term.name])
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_freshen_term(a, mapping, prefix) for a in term.args))
    if isinstance(term, TFun):
        return TFun(_freshen_term(term.param, mapping, prefix), _freshen_term(term.ret, mapping, prefix))
    if isinstance(term, TRecord):
        sorted_fields = sorted(term.fields, key=lambda kv: kv[0])
        return TRecord(tuple((k, _freshen_term(v, mapping, prefix)) for k, v in sorted_fields))
    assert isinstance(term, TProj)
    return TProj(_freshen_term(term.target, mapping, prefix), term.trait_name, term.assoc_name)


def _pattern_match(
    pattern: TypeTerm,
    target: TypeTerm,
    subst: dict[str, TypeTerm],
) -> Optional[dict[str, TypeTerm]]:
    """One-way match pattern against target without instantiating variables inside target."""
    if isinstance(pattern, TVar):
        if pattern.name in subst:
            return subst if subst[pattern.name] == target else None
        return {**subst, pattern.name: target}
    if isinstance(pattern, TCon) and isinstance(target, TCon):
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return None
        curr: Optional[dict[str, TypeTerm]] = subst
        for pa, ta in zip(pattern.args, target.args):
            assert curr is not None
            curr = _pattern_match(pa, ta, curr)
            if curr is None:
                return None
        return curr
    if isinstance(pattern, TFun) and isinstance(target, TFun):
        curr = _pattern_match(pattern.param, target.param, subst)
        if curr is None:
            return None
        return _pattern_match(pattern.ret, target.ret, curr)
    if isinstance(pattern, TRecord) and isinstance(target, TRecord):
        p_fields = sorted(pattern.fields, key=lambda kv: kv[0])
        t_fields = sorted(target.fields, key=lambda kv: kv[0])
        if [k for k, _ in p_fields] != [k for k, _ in t_fields]:
            return None
        curr = subst
        for (_, pf), (_, tf) in zip(p_fields, t_fields):
            assert curr is not None
            curr = _pattern_match(pf, tf, curr)
            if curr is None:
                return None
        return curr
    if isinstance(pattern, TProj) and isinstance(target, TProj):
        if pattern.trait_name != target.trait_name or pattern.assoc_name != target.assoc_name:
            return None
        return _pattern_match(pattern.target, target.target, subst)
    return None


def _normalize_type(
    term: TypeTerm,
    visible_impls: Sequence[type_link_old.TraitImpl],
    seen: frozenset[TProj] = frozenset(),
) -> TypeTerm:
    """Normalize TRecord field order and reduce TProj nodes against visible type_link_old.TraitImpls."""
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_normalize_type(a, visible_impls, seen) for a in term.args))
    if isinstance(term, TFun):
        return TFun(
            _normalize_type(term.param, visible_impls, seen),
            _normalize_type(term.ret, visible_impls, seen),
        )
    if isinstance(term, TRecord):
        sorted_fields = sorted(term.fields, key=lambda kv: kv[0])
        return TRecord(tuple((k, _normalize_type(v, visible_impls, seen)) for k, v in sorted_fields))
    assert isinstance(term, TProj)
    norm_target = _normalize_type(term.target, visible_impls, seen)
    proj = TProj(norm_target, term.trait_name, term.assoc_name)
    if proj in seen:
        return proj
    for impl in visible_impls:
        if impl.trait_name == term.trait_name:
            matched = _pattern_match(impl.head, norm_target, {})
            if matched is not None:
                assoc_map = dict(impl.assoc_bindings)
                if term.assoc_name in assoc_map:
                    expanded = _apply_subst(matched, assoc_map[term.assoc_name])
                    return _normalize_type(expanded, visible_impls, seen | {proj})
    return proj


def _unify(
    t1: TypeTerm,
    t2: TypeTerm,
    subst: dict[str, TypeTerm],
    visible_impls: Sequence[type_link_old.TraitImpl],
    module_id: str,
    binding_name: str,
) -> dict[str, TypeTerm]:
    """Structurally unify t1 and t2 under subst with occurs check and projection normalization."""
    def make_err(msg: str) -> TypeCheckError:
        return TypeCheckError(message=msg, module_id=module_id, binding_name=binding_name)

    _check_record_duplicates(t1, make_err)
    _check_record_duplicates(t2, make_err)
    u1 = _normalize_type(_apply_subst(subst, t1), visible_impls)
    u2 = _normalize_type(_apply_subst(subst, t2), visible_impls)

    if u1 == u2:
        return subst
    if isinstance(u1, TVar):
        if u1.name in _ftv(u2):
            raise make_err(f"Occurs check failed for '{u1.name}' in '{u2}'")
        return {**subst, u1.name: u2}
    if isinstance(u2, TVar):
        if u2.name in _ftv(u1):
            raise make_err(f"Occurs check failed for '{u2.name}' in '{u1}'")
        return {**subst, u2.name: u1}
    if isinstance(u1, TCon) and isinstance(u2, TCon):
        if u1.name != u2.name or len(u1.args) != len(u2.args):
            raise make_err(f"Cannot unify '{u1}' with '{u2}'")
        for a1, a2 in zip(u1.args, u2.args):
            subst = _unify(a1, a2, subst, visible_impls, module_id, binding_name)
        return subst
    if isinstance(u1, TFun) and isinstance(u2, TFun):
        subst = _unify(u1.param, u2.param, subst, visible_impls, module_id, binding_name)
        return _unify(u1.ret, u2.ret, subst, visible_impls, module_id, binding_name)
    if isinstance(u1, TRecord) and isinstance(u2, TRecord):
        f1 = sorted(u1.fields, key=lambda kv: kv[0])
        f2 = sorted(u2.fields, key=lambda kv: kv[0])
        if [k for k, _ in f1] != [k for k, _ in f2]:
            raise make_err(f"Record field mismatch between '{u1}' and '{u2}'")
        for (_, ft1), (_, ft2) in zip(f1, f2):
            subst = _unify(ft1, ft2, subst, visible_impls, module_id, binding_name)
        return subst
    if isinstance(u1, TProj) and isinstance(u2, TProj):
        if u1.trait_name != u2.trait_name or u1.assoc_name != u2.assoc_name:
            raise make_err(f"Cannot unify projection '{u1}' with '{u2}'")
        return _unify(u1.target, u2.target, subst, visible_impls, module_id, binding_name)
    raise make_err(f"Cannot unify '{u1}' with '{u2}'")


def _is_syntactic_value(expr: Expr) -> bool:
    """Return whether expr is a syntactic value exempt from the ML value restriction."""
    if isinstance(expr, (Var, Lit, Lam)):
        return True
    if isinstance(expr, Record):
        return all(_is_syntactic_value(fexpr) for _, fexpr in expr.fields)
    if isinstance(expr, Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_unqualified_vars(expr: Expr, bound: frozenset[str]) -> set[str]:
    """Extract free unqualified Var identifiers referenced by expr."""
    if isinstance(expr, Var):
        if "." not in expr.name and expr.name not in bound:
            return {expr.name}
        return set()
    if isinstance(expr, Lam):
        return _free_unqualified_vars(expr.body, bound | {expr.param})
    if isinstance(expr, App):
        return _free_unqualified_vars(expr.func, bound) | _free_unqualified_vars(expr.arg, bound)
    if isinstance(expr, Let):
        return _free_unqualified_vars(expr.value, bound) | _free_unqualified_vars(expr.body, bound | {expr.name})
    if isinstance(expr, Record):
        out: set[str] = set()
        for _, fexpr in expr.fields:
            out.update(_free_unqualified_vars(fexpr, bound))
        return out
    if isinstance(expr, FieldAccess):
        return _free_unqualified_vars(expr.target, bound)
    if isinstance(expr, TraitMethodCall):
        out = _free_unqualified_vars(expr.receiver, bound)
        for arg in expr.args:
            out.update(_free_unqualified_vars(arg, bound))
        return out
    return set()


def _tarjan_sccs(bindings: tuple[BindingDef, ...]) -> list[list[BindingDef]]:
    """Partition module bindings into dependency-first strongly connected components."""
    by_name = {b.name: b for b in bindings}
    deps: dict[str, list[str]] = {}
    for b in bindings:
        free = _free_unqualified_vars(b.expr, frozenset())
        deps[b.name] = [other.name for other in bindings if other.name in free]

    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[BindingDef]] = []

    def strongconnect(v: str) -> None:
        nonlocal index_counter
        indices[v] = index_counter
        lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)

        for w in deps[v]:
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])

        if lowlink[v] == indices[v]:
            comp: list[BindingDef] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(by_name[w])
                if w == v:
                    break
            sccs.append(comp)

    for b in bindings:
        if b.name not in indices:
            strongconnect(b.name)
    return sccs


def _collect_visible_traits(
    modules: dict[str, ModuleDef],
    module: ModuleDef,
) -> dict[str, TraitDef]:
    """Collect visible TraitDef declarations from module and its direct imports."""
    visible: dict[str, TraitDef] = {}
    for imp_id in dict.fromkeys(module.imports):
        for t in modules[imp_id].traits:
            if t.name in visible:
                raise TraitCoherenceError(
                    message=f"Duplicate trait '{t.name}' across imports",
                    module_id=module.module_id,
                    trait_name=t.name,
                )
            visible[t.name] = t
    for t in module.traits:
        if t.name in visible:
            raise TraitCoherenceError(
                message=f"Duplicate trait '{t.name}'",
                module_id=module.module_id,
                trait_name=t.name,
            )
        visible[t.name] = t
    return visible


def _collect_visible_impls(
    modules: dict[str, ModuleDef],
    module_id: str,
) -> tuple[type_link_old.TraitImpl, ...]:
    """Collect deduplicated type_link_old.TraitImpl entries across module_id's transitive import closure."""
    closure = _transitive_imports(modules, module_id)
    seen_keys: set[tuple[str, int]] = set()
    impls: list[type_link_old.TraitImpl] = []
    for mid in closure:
        for idx, impl in enumerate(modules[mid].impls):
            key = (mid, idx)
            if key not in seen_keys:
                seen_keys.add(key)
                impls.append(impl)
    return tuple(impls)


def _compute_supertraits_map(
    visible_traits: dict[str, TraitDef],
    local_traits: tuple[TraitDef, ...],
    module_id: str,
) -> dict[str, set[str]]:
    """Validate supertrait existence and acyclicity and return transitive supertraits per trait."""
    for t in local_traits:
        for st in t.supertraits:
            if st not in visible_traits:
                raise TraitCoherenceError(
                    message=f"Unknown supertrait '{st}' on trait '{t.name}'",
                    module_id=module_id,
                    trait_name=t.name,
                )

    state: dict[str, int] = {}

    def dfs_cycle(tname: str) -> None:
        state[tname] = 1
        for st in visible_traits[tname].supertraits:
            if st not in visible_traits:
                continue
            st_state = state.get(st, 0)
            if st_state == 1:
                raise TraitCoherenceError(
                    message=f"Supertrait cycle involving '{st}'",
                    module_id=module_id,
                    trait_name=tname,
                )
            if st_state == 0:
                dfs_cycle(st)
        state[tname] = 2

    for tname in sorted(visible_traits.keys()):
        if state.get(tname, 0) == 0:
            dfs_cycle(tname)

    closure: dict[str, set[str]] = {}
    for tname in visible_traits:
        supers: set[str] = set()
        stack = list(visible_traits[tname].supertraits)
        while stack:
            curr = stack.pop()
            if curr not in supers and curr in visible_traits:
                supers.add(curr)
                stack.extend(visible_traits[curr].supertraits)
        closure[tname] = supers
    return closure


def _entails_bound(
    assumptions: tuple[TraitConstraint, ...],
    req: TraitConstraint,
    supertraits_map: dict[str, set[str]],
    visible_impls: Sequence[type_link_old.TraitImpl],
    depth: int = 0,
    active: frozenset[TraitConstraint] = frozenset(),
) -> bool:
    """Return whether req is entailed by assumptions, supertraits, and visible type_link_old.TraitImpls."""
    if depth > _MAX_DISCHARGE_DEPTH:
        return False
    norm_target = _normalize_type(req.target, visible_impls)
    norm_req = TraitConstraint(req.trait_name, norm_target)
    if norm_req in active:
        return False

    for assumption in assumptions:
        a_target = _normalize_type(assumption.target, visible_impls)
        if a_target == norm_target and (
            assumption.trait_name == norm_req.trait_name
            or norm_req.trait_name in supertraits_map[assumption.trait_name]
        ):
            return True

    for impl in visible_impls:
        if impl.trait_name == norm_req.trait_name:
            matched = _pattern_match(impl.head, norm_target, {})
            if matched is not None:
                next_active = active | {norm_req}
                return all(
                    _entails_bound(
                        assumptions,
                        TraitConstraint(b.trait_name, _apply_subst(matched, b.target)),
                        supertraits_map,
                        visible_impls,
                        depth + 1,
                        next_active,
                    )
                    for b in impl.bounds
                )
    return False


def _validate_module_coherence(
    modules: dict[str, ModuleDef],
    module: ModuleDef,
) -> tuple[dict[str, TraitDef], tuple[type_link_old.TraitImpl, ...], dict[str, set[str]]]:
    """Verify trait declarations, orphan rules, overlap freedom, and supertrait entailment."""
    mid = module.module_id
    visible_traits = _collect_visible_traits(modules, module)
    visible_impls = _collect_visible_impls(modules, mid)

    for t in module.traits:
        def trait_err(msg: str, tname: str = t.name) -> TraitCoherenceError:
            return TraitCoherenceError(message=msg, module_id=mid, trait_name=tname)

        seen_methods: set[str] = set()
        for m in t.methods:
            if m.name in seen_methods:
                raise trait_err(f"Duplicate method '{m.name}' in trait '{t.name}'")
            seen_methods.add(m.name)
            for p in m.params:
                _check_record_duplicates(p, trait_err)
            _check_record_duplicates(m.ret, trait_err)

        seen_assocs: set[str] = set()
        for assoc in t.assoc_types:
            if assoc in seen_assocs:
                raise trait_err(f"Duplicate associated type '{assoc}' in trait '{t.name}'")
            seen_assocs.add(assoc)

    supertraits_map = _compute_supertraits_map(visible_traits, module.traits, mid)
    local_trait_names = {t.name for t in module.traits}
    local_type_decls = set(module.type_decls)

    for impl in module.impls:
        def impl_err(msg: str, tname: str = impl.trait_name) -> TraitCoherenceError:
            return TraitCoherenceError(message=msg, module_id=mid, trait_name=tname)

        if impl.trait_name not in visible_traits:
            raise impl_err(f"Unknown trait '{impl.trait_name}' in impl")
        if impl.trait_name not in local_trait_names and not (
            isinstance(impl.head, TCon) and impl.head.name in local_type_decls
        ):
            raise impl_err(f"Orphan impl for trait '{impl.trait_name}' and head '{impl.head}'")

        _check_record_duplicates(impl.head, impl_err)
        for b in impl.bounds:
            _check_record_duplicates(b.target, impl_err)

        for _, aterm in impl.assoc_bindings:
            _check_record_duplicates(aterm, impl_err)

    # Check non-overlapping heads across the entire visible transitive closure.
    for i, impl_a in enumerate(visible_impls):
        for impl_b in visible_impls[i + 1:]:
            if impl_a.trait_name != impl_b.trait_name:
                continue
            head_a = _freshen_term(impl_a.head, {}, "_oa")
            head_b = _freshen_term(impl_b.head, {}, "_ob")
            try:
                _unify(head_a, head_b, {}, visible_impls, mid, impl_a.trait_name)
            except TypeCheckError:
                continue
            raise TraitCoherenceError(
                message=f"Overlapping implementations for trait '{impl_a.trait_name}'",
                module_id=mid,
                trait_name=impl_a.trait_name,
            )

    # Check bounded supertrait entailment for local trait implementations.
    for impl in module.impls:
        tdef = visible_traits[impl.trait_name]
        for super_name in tdef.supertraits:
            matched_super = False
            for s_impl in visible_impls:
                if s_impl.trait_name != super_name:
                    continue
                matched = _pattern_match(s_impl.head, impl.head, {})
                if matched is not None:
                    matched_super = True
                    for req_b in s_impl.bounds:
                        req_target = _apply_subst(matched, req_b.target)
                        req_c = TraitConstraint(req_b.trait_name, req_target)
                        if not _entails_bound(impl.bounds, req_c, supertraits_map, visible_impls):
                            raise TraitCoherenceError(
                                message=f"Supertrait bound '{req_c}' not entailed by impl bounds",
                                module_id=mid,
                                trait_name=impl.trait_name,
                            )
                    break
            if not matched_super:
                raise TraitCoherenceError(
                    message=f"Missing supertrait '{super_name}' impl for '{impl.trait_name}'",
                    module_id=mid,
                    trait_name=impl.trait_name,
                )

    return visible_traits, visible_impls, supertraits_map


def _reduce_one_constraint(
    c: TraitConstraint,
    visible_impls: Sequence[type_link_old.TraitImpl],
    module_id: str,
    binding_name: str,
    depth: int = 0,
    active: frozenset[TraitConstraint] = frozenset(),
) -> list[TraitConstraint]:
    """Recursively discharge concrete constraints against visible type_link_old.TraitImpls up to depth 32."""
    if depth > _MAX_DISCHARGE_DEPTH:
        raise TraitCoherenceError(
            message=f"Cyclic or overly deep bound discharge for '{c.trait_name}'",
            module_id=module_id,
            trait_name=c.trait_name,
        )
    norm_target = _normalize_type(c.target, visible_impls)
    norm_c = TraitConstraint(c.trait_name, norm_target)
    if norm_c in active:
        raise TraitCoherenceError(
            message=f"Cyclic bound discharge for '{norm_c.trait_name}'",
            module_id=module_id,
            trait_name=norm_c.trait_name,
        )
    for impl in visible_impls:
        if impl.trait_name == norm_c.trait_name:
            matched = _pattern_match(impl.head, norm_target, {})
            if matched is not None:
                out: list[TraitConstraint] = []
                next_active = active | {norm_c}
                for b in impl.bounds:
                    b_target = _apply_subst(matched, b.target)
                    out.extend(
                        _reduce_one_constraint(
                            TraitConstraint(b.trait_name, b_target),
                            visible_impls,
                            module_id,
                            binding_name,
                            depth + 1,
                            next_active,
                        )
                    )
                return out
    if isinstance(norm_target, TVar):
        return [norm_c]
    raise TraitCoherenceError(
        message=f"No matching implementation for '{norm_c.trait_name}' on '{norm_target}'",
        module_id=module_id,
        trait_name=norm_c.trait_name,
    )


def _subsume_constraints(
    constraints: Sequence[TraitConstraint],
    supertraits_map: dict[str, set[str]],
) -> list[TraitConstraint]:
    """Drop constraints subsumed by a subtrait constraint on the same target."""
    unique = list(dict.fromkeys(constraints))
    kept: list[TraitConstraint] = []
    for c in unique:
        subsumed = any(
            other != c
            and other.target == c.target
            and c.trait_name in supertraits_map[other.trait_name]
            for other in unique
        )
        if not subsumed:
            kept.append(c)
    return kept


def _canonical_term_key(term: TypeTerm) -> tuple[Any, ...]:
    """Return a total-order sorting key for canonical TypeTerm comparison."""
    if isinstance(term, TVar):
        return (0, term.name)
    if isinstance(term, TCon):
        return (1, term.name, tuple(_canonical_term_key(a) for a in term.args))
    if isinstance(term, TFun):
        return (2, _canonical_term_key(term.param), _canonical_term_key(term.ret))
    if isinstance(term, TRecord):
        return (3, tuple((k, _canonical_term_key(v)) for k, v in term.fields))
    assert isinstance(term, TProj)
    return (4, _canonical_term_key(term.target), term.trait_name, term.assoc_name)


def _alpha_normalize_scheme(
    quantified_vars: set[str],
    body: TypeTerm,
    constraints: Sequence[TraitConstraint],
    visible_impls: Sequence[type_link_old.TraitImpl],
    supertraits_map: dict[str, set[str]],
) -> Scheme:
    """Sort TRecord fields, subsume constraints, and rename quantified vars to t0, t1, ..."""
    norm_body = _normalize_type(body, visible_impls)
    norm_constraints = [
        TraitConstraint(c.trait_name, _normalize_type(c.target, visible_impls))
        for c in constraints
    ]
    subsumed = _subsume_constraints(norm_constraints, supertraits_map)

    rename_map: dict[str, str] = {}

    def visit(term: TypeTerm) -> None:
        if isinstance(term, TVar):
            if term.name in quantified_vars and term.name not in rename_map:
                rename_map[term.name] = f"t{len(rename_map)}"
        elif isinstance(term, TCon):
            for arg in term.args:
                visit(arg)
        elif isinstance(term, TFun):
            visit(term.param)
            visit(term.ret)
        elif isinstance(term, TRecord):
            for _, ft in term.fields:
                visit(ft)
        elif isinstance(term, TProj):
            visit(term.target)

    visit(norm_body)
    sub_map = {k: TVar(v) for k, v in rename_map.items()}
    final_body = _apply_subst(sub_map, norm_body)
    final_constraints = [
        TraitConstraint(c.trait_name, _apply_subst(sub_map, c.target))
        for c in subsumed
    ]
    final_constraints.sort(key=lambda c: (c.trait_name, _canonical_term_key(c.target)))
    quantified = tuple(f"t{i}" for i in range(len(rename_map)))
    return Scheme(
        quantified=quantified,
        body=final_body,
        constraints=tuple(final_constraints),
    )


def _canonicalize_trait_def(tdef: TraitDef, visible_impls: Sequence[type_link_old.TraitImpl]) -> tuple[Any, ...]:
    """Return a canonical hashable digest entry for TraitDef."""
    methods = tuple(
        (
            m.name,
            tuple(_normalize_type(p, visible_impls) for p in m.params),
            _normalize_type(m.ret, visible_impls),
        )
        for m in tdef.methods
    )
    return (tdef.name, tdef.type_param, tdef.supertraits, methods, tdef.assoc_types)


def _build_digest(
    module: ModuleDef,
    bindings: dict[str, Scheme],
    visible_impls: Sequence[type_link_old.TraitImpl],
) -> tuple[Any, ...]:
    """Construct the canonical exported signature digest for a checked module."""
    sorted_bindings = tuple(sorted(bindings.items(), key=lambda kv: kv[0]))
    sorted_types = tuple(sorted(module.type_decls))
    sorted_traits = tuple(
        sorted((_canonicalize_trait_def(t, visible_impls) for t in module.traits), key=lambda x: x[0])
    )
    sorted_impls = tuple(
        sorted(
            (
                (impl.trait_name, _freshen_term(_normalize_type(impl.head, visible_impls), {}, "t"))
                for impl in module.impls
            ),
            key=lambda x: (x[0], _canonical_term_key(x[1])),
        )
    )
    return (sorted_bindings, sorted_types, sorted_traits, sorted_impls)


def _instantiate_scheme(ctx: _InferContext, scheme: Scheme) -> TypeTerm:
    """Instantiate a polymorphic Scheme with fresh unification variables."""
    if not scheme.quantified:
        return scheme.body
    fmap = {q: ctx.fresh_var() for q in scheme.quantified}
    for c in scheme.constraints:
        ctx.constraints.append(TraitConstraint(c.trait_name, _apply_subst(fmap, c.target)))
    return _apply_subst(fmap, scheme.body)


def _lookup_var(ctx: _InferContext, env: dict[str, Scheme], name: str) -> Scheme:
    """Resolve a local, module-local, or imported binding scheme."""
    if "." in name:
        mod_id, bind_name = name.split(".", 1)
        if mod_id in ctx.imported_bindings and bind_name in ctx.imported_bindings[mod_id]:
            return ctx.imported_bindings[mod_id][bind_name]
        raise TypeCheckError(
            message=f"Unknown qualified binding '{name}'",
            module_id=ctx.module_id,
            binding_name=ctx.binding_name,
        )
    if name in env:
        return env[name]
    for imp_id in ctx.imports:
        imp_binds = ctx.imported_bindings[imp_id]
        if name in imp_binds:
            return imp_binds[name]
    raise TypeCheckError(
        message=f"Unbound variable '{name}'",
        module_id=ctx.module_id,
        binding_name=ctx.binding_name,
    )


def _infer_expr(ctx: _InferContext, env: dict[str, Scheme], expr: Expr) -> TypeTerm:
    """Infer the Hindley-Milner type of expr while collecting substitutions and trait constraints."""
    if isinstance(expr, Var):
        scheme = _lookup_var(ctx, env, expr.name)
        return _instantiate_scheme(ctx, scheme)
    if isinstance(expr, Lit):
        return TCon(expr.kind)
    if isinstance(expr, Lam):
        param_ty = ctx.fresh_var()
        new_env = {**env, expr.param: Scheme((), param_ty, ())}
        body_ty = _infer_expr(ctx, new_env, expr.body)
        return TFun(_apply_subst(ctx.subst, param_ty), body_ty)
    if isinstance(expr, App):
        func_ty = _infer_expr(ctx, env, expr.func)
        arg_ty = _infer_expr(ctx, env, expr.arg)
        ret_ty = ctx.fresh_var()
        ctx.subst = _unify(
            func_ty,
            TFun(arg_ty, ret_ty),
            ctx.subst,
            ctx.visible_impls,
            ctx.module_id,
            ctx.binding_name,
        )
        return _apply_subst(ctx.subst, ret_ty)
    if isinstance(expr, Let):
        saved_constraints = ctx.constraints
        ctx.constraints = []
        val_ty = _infer_expr(ctx, env, expr.value)
        val_constraints = ctx.constraints
        ctx.constraints = saved_constraints

        resolved_val = _normalize_type(_apply_subst(ctx.subst, val_ty), ctx.visible_impls)
        reduced_val_cs: list[TraitConstraint] = []
        for c in val_constraints:
            c_target = _apply_subst(ctx.subst, c.target)
            reduced_val_cs.extend(
                _reduce_one_constraint(
                    TraitConstraint(c.trait_name, c_target),
                    ctx.visible_impls,
                    ctx.module_id,
                    ctx.binding_name,
                )
            )
        reduced_val_cs = _subsume_constraints(reduced_val_cs, ctx.supertraits_map)

        if _is_syntactic_value(expr.value):
            env_applied = {
                k: Scheme(
                    s.quantified,
                    _apply_subst(ctx.subst, s.body),
                    tuple(TraitConstraint(sc.trait_name, _apply_subst(ctx.subst, sc.target)) for sc in s.constraints),
                )
                for k, s in env.items()
            }
            env_ftv = _ftv_env(env_applied)
            val_ftv = _ftv(resolved_val)
            quant_vars = val_ftv - env_ftv

            local_cs: list[TraitConstraint] = []
            for c in reduced_val_cs:
                c_ftv = _ftv(c.target)
                ambig = (c_ftv - env_ftv) - val_ftv
                if ambig:
                    raise TraitCoherenceError(
                        message=f"Ambiguous constraint '{c.trait_name}' in let binding '{expr.name}'",
                        module_id=ctx.module_id,
                        trait_name=c.trait_name,
                    )
                if c_ftv & quant_vars:
                    local_cs.append(c)
                else:
                    ctx.constraints.append(c)

            scheme = _alpha_normalize_scheme(
                quant_vars,
                resolved_val,
                local_cs,
                ctx.visible_impls,
                ctx.supertraits_map,
            )
        else:
            ctx.constraints.extend(reduced_val_cs)
            scheme = Scheme((), resolved_val, ())

        return _infer_expr(ctx, {**env, expr.name: scheme}, expr.body)
    if isinstance(expr, Record):
        seen_names: set[str] = set()
        inferred_fields: list[tuple[str, TypeTerm]] = []
        for fname, fexpr in expr.fields:
            if fname in seen_names:
                raise TypeCheckError(
                    message=f"Duplicate record field '{fname}'",
                    module_id=ctx.module_id,
                    binding_name=ctx.binding_name,
                )
            seen_names.add(fname)
            inferred_fields.append((fname, _infer_expr(ctx, env, fexpr)))
        return TRecord(tuple(inferred_fields))
    if isinstance(expr, FieldAccess):
        target_ty = _normalize_type(_apply_subst(ctx.subst, _infer_expr(ctx, env, expr.target)), ctx.visible_impls)
        if not isinstance(target_ty, TRecord):
            raise TypeCheckError(
                message=f"Field access '{expr.field_name}' on non-record type '{target_ty}'",
                module_id=ctx.module_id,
                binding_name=ctx.binding_name,
            )
        field_map = dict(target_ty.fields)
        if expr.field_name not in field_map:
            raise TypeCheckError(
                message=f"Missing record field '{expr.field_name}'",
                module_id=ctx.module_id,
                binding_name=ctx.binding_name,
            )
        return field_map[expr.field_name]
    assert isinstance(expr, TraitMethodCall)
    if expr.trait_name not in ctx.visible_traits:
        raise TraitCoherenceError(
            message=f"Unknown or non-visible trait '{expr.trait_name}'",
            module_id=ctx.module_id,
            trait_name=expr.trait_name,
        )
    tdef = ctx.visible_traits[expr.trait_name]
    method_map = {m.name: m for m in tdef.methods}
    if expr.method_name not in method_map:
        raise TraitCoherenceError(
            message=f"Unknown method '{expr.method_name}' on trait '{expr.trait_name}'",
            module_id=ctx.module_id,
            trait_name=expr.trait_name,
        )
    msig: MethodSig = method_map[expr.method_name]
    if len(expr.args) != len(msig.params):
        raise TypeCheckError(
            message=f"Arity mismatch for method '{expr.method_name}' on trait '{expr.trait_name}'",
            module_id=ctx.module_id,
            binding_name=ctx.binding_name,
        )
    recv_ty = _infer_expr(ctx, env, expr.receiver)
    recv_resolved = _apply_subst(ctx.subst, recv_ty)
    ctx.constraints.append(TraitConstraint(expr.trait_name, recv_resolved))

    sig_vars: set[str] = set()
    for p in msig.params:
        sig_vars.update(_ftv(p))
    sig_vars.update(_ftv(msig.ret))
    sig_subst: dict[str, TypeTerm] = {tdef.type_param: recv_resolved}
    for v in sorted(sig_vars):
        if v not in sig_subst:
            sig_subst[v] = ctx.fresh_var()

    for arg_expr, param_ty in zip(expr.args, msig.params):
        arg_ty = _infer_expr(ctx, env, arg_expr)
        expected_ty = _apply_subst(sig_subst, param_ty)
        ctx.subst = _unify(
            arg_ty,
            expected_ty,
            ctx.subst,
            ctx.visible_impls,
            ctx.module_id,
            ctx.binding_name,
        )
    return _normalize_type(_apply_subst(ctx.subst, _apply_subst(sig_subst, msig.ret)), ctx.visible_impls)


def _typecheck_module(
    modules: dict[str, ModuleDef],
    module: ModuleDef,
    snapshots: dict[str, _ModuleSnapshot],
) -> tuple[dict[str, Scheme], tuple[type_link_old.TraitImpl, ...]]:
    """Verify trait coherence and infer normalized principal schemes for all bindings in module."""
    visible_traits, visible_impls, supertraits_map = _validate_module_coherence(modules, module)
    imported_bindings = {imp: snapshots[imp].bindings for imp in module.imports}

    env: dict[str, Scheme] = {}
    exported_bindings: dict[str, Scheme] = {}

    for scc in _tarjan_sccs(module.bindings):
        ctx = _InferContext(
            module_id=module.module_id,
            binding_name=scc[0].name,
            imports=module.imports,
            imported_bindings=imported_bindings,
            visible_traits=visible_traits,
            visible_impls=visible_impls,
            supertraits_map=supertraits_map,
            subst={},
            constraints=[],
        )
        scc_vars = {b.name: ctx.fresh_var() for b in scc}
        scc_env = {**env, **{name: Scheme((), tvar, ()) for name, tvar in scc_vars.items()}}

        for b in scc:
            ctx.binding_name = b.name
            inferred = _infer_expr(ctx, scc_env, b.expr)
            ctx.subst = _unify(
                scc_vars[b.name],
                inferred,
                ctx.subst,
                visible_impls,
                module.module_id,
                b.name,
            )

        resolved_bodies = {
            b.name: _normalize_type(_apply_subst(ctx.subst, scc_vars[b.name]), visible_impls)
            for b in scc
        }

        for b in scc:
            if not _is_syntactic_value(b.expr) and _ftv(resolved_bodies[b.name]):
                raise TypeCheckError(
                    message=f"Value restriction violated for expansive binding '{b.name}'",
                    module_id=module.module_id,
                    binding_name=b.name,
                )

        reduced_cs: list[TraitConstraint] = []
        for c in ctx.constraints:
            c_target = _apply_subst(ctx.subst, c.target)
            reduced_cs.extend(
                _reduce_one_constraint(
                    TraitConstraint(c.trait_name, c_target),
                    visible_impls,
                    module.module_id,
                    scc[0].name,
                )
            )
        reduced_cs = _subsume_constraints(reduced_cs, supertraits_map)

        scc_ftv: set[str] = set()
        for b_ty in resolved_bodies.values():
            scc_ftv.update(_ftv(b_ty))

        for c in reduced_cs:
            if not (_ftv(c.target) <= scc_ftv):
                raise TraitCoherenceError(
                    message=f"Ambiguous trait constraint '{c.trait_name}' in SCC",
                    module_id=module.module_id,
                    trait_name=c.trait_name,
                )

        for b in scc:
            b_ty = resolved_bodies[b.name]
            b_ftv = _ftv(b_ty)
            b_cs = [c for c in reduced_cs if _ftv(c.target) <= b_ftv]
            scheme = _alpha_normalize_scheme(
                b_ftv,
                b_ty,
                b_cs,
                visible_impls,
                supertraits_map,
            )
            env[b.name] = scheme
            exported_bindings[b.name] = scheme

    return exported_bindings, visible_impls


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker, InTier[SystemTier]):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _ModuleSnapshot] = {}
        self._needs_recheck_self: dict[str, bool] = {}

    def register_module(self, module: ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        mid = module.module_id
        if mid in self._modules:
            raise DuplicateModuleError(
                message=f"Module '{mid}' is already registered",
                module_id=mid,
            )
        if mid in module.imports:
            raise ModuleDependencyCycleError(
                message=f"Module '{mid}' cannot import itself",
                cycle=(mid, mid),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise MissingImportError(
                    message=f"Module '{mid}' references unregistered import '{imp}'",
                    module_id=mid,
                    missing_import=imp,
                )
        self._modules[mid] = module
        self._checked[mid] = False
        self._recheck_counts[mid] = 0
        self._needs_recheck_self[mid] = True

    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        mid = module.module_id
        if mid not in self._modules:
            raise UnknownModuleError(
                message=f"Unknown module '{mid}'",
                module_id=mid,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise MissingImportError(
                    message=f"Module '{mid}' references unregistered import '{imp}'",
                    module_id=mid,
                    missing_import=imp,
                )
        staged = dict(self._modules)
        staged[mid] = module
        cycle = _find_cycle(staged)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                message=f"Updating '{mid}' introduces dependency cycle: {cycle}",
                cycle=cycle,
            )
        self._modules[mid] = module
        self._checked[mid] = False
        self._needs_recheck_self[mid] = True
        for dep in _reverse_dependents(self._modules, mid):
            self._checked[dep] = False

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        for other_id in sorted(self._modules.keys()):
            if other_id != module_id and module_id in self._modules[other_id].imports:
                raise MissingImportError(
                    message=f"Module '{other_id}' still imports '{module_id}'",
                    module_id=other_id,
                    missing_import=module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._recheck_counts[module_id]
        del self._needs_recheck_self[module_id]
        self._snapshots.pop(module_id, None)

    def _run_staged_check(
        self,
        modules: dict[str, ModuleDef],
        checked: dict[str, bool],
        recheck_counts: dict[str, int],
        snapshots: dict[str, _ModuleSnapshot],
        needs_recheck_self: dict[str, bool],
    ) -> WorkspaceReport:
        """Execute incremental type checking and early cutoff over staged state."""
        order = _topological_order(modules)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        digest_changed: dict[str, bool] = {}
        traits_changed: dict[str, bool] = {}

        for mid in order:
            mod = modules[mid]
            if checked[mid]:
                skipped_modules.append(mid)
                digest_changed[mid] = False
                traits_changed[mid] = False
                continue

            prior = snapshots.get(mid)
            dep_changed = any(
                digest_changed[imp] or traits_changed[imp]
                for imp in mod.imports
            )
            must_check = prior is None or needs_recheck_self[mid] or dep_changed

            if not must_check:
                checked[mid] = True
                skipped_modules.append(mid)
                digest_changed[mid] = False
                traits_changed[mid] = False
                continue

            bindings, visible_impls = _typecheck_module(modules, mod, snapshots)
            digest = _build_digest(mod, bindings, visible_impls)
            recheck_counts[mid] += 1
            checked[mid] = True
            needs_recheck_self[mid] = False
            checked_modules.append(mid)

            own_traits_changed = (
                prior is None
                or mod.traits != prior.module.traits
                or mod.impls != prior.module.impls
            )
            any_dep_traits_changed = any(traits_changed[imp] for imp in mod.imports)
            traits_changed[mid] = own_traits_changed or any_dep_traits_changed
            digest_changed[mid] = prior is None or digest != prior.digest
            snapshots[mid] = _ModuleSnapshot(
                module=mod,
                bindings=bindings,
                digest=digest,
                traits_or_impls_changed=traits_changed[mid],
            )

        total_bindings = sum(len(snapshots[mid].bindings) for mid in order)
        return WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_needs_self = dict(self._needs_recheck_self)

        for rid in removals:
            if rid not in self._modules:
                raise UnknownModuleError(
                    message=f"Unknown module '{rid}' in batch removals",
                    module_id=rid,
                )
            staged_modules.pop(rid, None)
            staged_checked.pop(rid, None)
            staged_counts.pop(rid, None)
            staged_snapshots.pop(rid, None)
            staged_needs_self.pop(rid, None)

        upserted_ids: list[str] = []
        for mod in upserts:
            mid = mod.module_id
            staged_modules[mid] = mod
            if mid not in staged_counts:
                staged_counts[mid] = 0
            staged_checked[mid] = False
            staged_needs_self[mid] = True
            upserted_ids.append(mid)

        for mid, mod in sorted(staged_modules.items(), key=lambda kv: kv[0]):
            for imp in mod.imports:
                if imp not in staged_modules:
                    raise MissingImportError(
                        message=f"Module '{mid}' references unregistered import '{imp}'",
                        module_id=mid,
                        missing_import=imp,
                    )

        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                message=f"Batch introduces dependency cycle: {cycle}",
                cycle=cycle,
            )

        for mid in upserted_ids:
            for dep in _reverse_dependents(staged_modules, mid):
                staged_checked[dep] = False

        report = self._run_staged_check(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_needs_self,
        )
        self._modules = staged_modules
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._needs_recheck_self = staged_needs_self
        return report

    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_needs_self = dict(self._needs_recheck_self)

        report = self._run_staged_check(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_needs_self,
        )
        self._modules = staged_modules
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._needs_recheck_self = staged_needs_self
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        if not self._checked[module_id]:
            raise TypeCheckError(
                message=f"Module '{module_id}' is unchecked",
                module_id=module_id,
                binding_name=binding_name,
            )
        bindings = self._snapshots[module_id].bindings
        if binding_name not in bindings:
            raise TypeCheckError(
                message=f"Unknown binding '{binding_name}' in module '{module_id}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        return bindings[binding_name]

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        mod = self._modules[module_id]
        visible_traits = _collect_visible_traits(self._modules, mod)
        if trait_name not in visible_traits:
            raise TraitCoherenceError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id=module_id,
                trait_name=trait_name,
            )
        _check_record_duplicates(
            target_type,
            lambda msg: TraitCoherenceError(message=msg, module_id=module_id, trait_name=trait_name),
        )
        visible_impls = _collect_visible_impls(self._modules, module_id)
        matches: list[type_link_old.TraitImpl] = []
        for impl in visible_impls:
            if impl.trait_name != trait_name:
                continue
            f_head = _freshen_term(impl.head, {}, "_rh")
            try:
                _unify(f_head, target_type, {}, visible_impls, module_id, trait_name)
            except TypeCheckError:
                continue
            matches.append(impl)
        if len(matches) != 1:
            raise TraitCoherenceError(
                message=f"Expected unique impl for '{trait_name}' matching '{target_type}', found {len(matches)}",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules.keys()))

    def get_module(self, module_id: str) -> ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked.get(module_id, False)

    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T16:50:12Z
# LAST_CHANGED: 2026-11-22T16:50:12Z
# CHANGES:
# - [2026-11-22T16:50:12Z] [kind:behavior] [Lines: NEW] Delta: Updated +44 (_InferContext.fresh_var, _find_cycle, _topological_order, _reverse_dependents)
# COVERAGE_AUDIT: 2026-11-22T16:50:12Z
# QA_AUDIT: 2026-11-22T16:50:12Z
# TEST_REQ_AUDIT: 2026-11-22T16:50:12Z
# --- END AUTOFAB METADATA ---

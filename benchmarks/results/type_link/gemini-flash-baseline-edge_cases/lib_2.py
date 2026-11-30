# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_184646_gemini-flash_type_link_baseline
# Timestamp: 2026-11-22T18:46:46.803621+00:00
# Benchmark Task: type_link
# Model: gemini-flash (Tier 3)
# Methodology: baseline
# Harness: antigravity
# Run Index: 2
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 259,211
#   Cached Inbound Tokens:   4,220,394
#   Outbound Tokens:         111,701
#   Total Tokens:            4,591,306
#   Financial Cost ($USD):   $1.5431
#   Wall Clock Duration:     712.81s
#   Step Latencies (s):      []
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       23
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link.py ===
"""Interface specification for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Protocol, Sequence
from support.lib.framework import data_type, operation, singleton_type, test_only, variant
from support.lib.lifecycle import Singleton, SystemTier


@data_type
@dataclass
class TypeLinkError(Exception):
    """Base contract error for incremental type linking operations."""

    message: str

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


@data_type
@dataclass
class UnknownModuleError(TypeLinkError):
    """Raised when referencing an unregistered module identifier."""

    module_id: str


@data_type
@dataclass
class DuplicateModuleError(TypeLinkError):
    """Raised when registering a module identifier that already exists."""

    module_id: str


@data_type
@dataclass
class ModuleDependencyCycleError(TypeLinkError):
    """Raised when module imports form a directed dependency cycle."""

    cycle: tuple[str, ...]


@data_type
@dataclass
class MissingImportError(TypeLinkError):
    """Raised when a module declares an unregistered import or a required module is still imported."""

    module_id: str
    missing_import: str


@data_type
@dataclass
class TypeCheckError(TypeLinkError):
    """Raised when polymorphic type inference, unification, trait coherence, or binding lookup fails."""

    module_id: str
    binding_name: str = ""
    trait_name: str = ""


@data_type
@dataclass(frozen=True)
class TypeTerm:
    """Base algebraic type term in the polymorphic type language."""


@variant
@dataclass(frozen=True)
class TVar(TypeTerm):
    """Type variable term."""

    name: str


@variant
@dataclass(frozen=True)
class TCon(TypeTerm):
    """Type constructor application term."""

    name: str
    args: tuple[TypeTerm, ...] = ()


@variant
@dataclass(frozen=True)
class TFun(TypeTerm):
    """Function arrow type term."""

    param: TypeTerm
    ret: TypeTerm


@variant
@dataclass(frozen=True)
class TRecord(TypeTerm):
    """Closed structural record type term."""

    fields: tuple[tuple[str, TypeTerm], ...]


@variant
@dataclass(frozen=True)
class TProj(TypeTerm):
    """Associated type projection term."""

    target: TypeTerm
    trait_name: str
    assoc_name: str


@data_type
@dataclass(frozen=True)
class TraitConstraint:
    """Qualified trait bound over a type term."""

    trait_name: str
    target: TypeTerm


@data_type
@dataclass(frozen=True)
class Scheme:
    """Qualified polymorphic type scheme with universally quantified variables."""

    quantified: tuple[str, ...]
    body: TypeTerm
    constraints: tuple[TraitConstraint, ...] = ()


@data_type
@dataclass(frozen=True)
class Expr:
    """Base expression node in the module AST."""


@variant
@dataclass(frozen=True)
class Var(Expr):
    """Variable reference expression."""

    name: str


@variant
@dataclass(frozen=True)
class Lit(Expr):
    """Built-in scalar literal expression."""

    kind: str


@variant
@dataclass(frozen=True)
class Lam(Expr):
    """Lambda abstraction expression."""

    param: str
    body: Expr


@variant
@dataclass(frozen=True)
class App(Expr):
    """Function application expression."""

    func: Expr
    arg: Expr


@variant
@dataclass(frozen=True)
class Let(Expr):
    """Let-polymorphic local binding expression."""

    name: str
    value: Expr
    body: Expr


@variant
@dataclass(frozen=True)
class Record(Expr):
    """Record literal expression."""

    fields: tuple[tuple[str, Expr], ...]


@variant
@dataclass(frozen=True)
class FieldAccess(Expr):
    """Record field projection expression."""

    target: Expr
    field_name: str


@variant
@dataclass(frozen=True)
class TraitMethodCall(Expr):
    """Trait method dispatch expression."""

    trait_name: str
    method_name: str
    receiver: Expr
    args: tuple[Expr, ...] = ()


@data_type
@dataclass(frozen=True)
class BindingDef:
    """Top-level binding definition inside a module."""

    name: str
    expr: Expr


@data_type
@dataclass(frozen=True)
class MethodSig:
    """Method signature declared within a trait definition."""

    name: str
    params: tuple[TypeTerm, ...]
    ret: TypeTerm


@data_type
@dataclass(frozen=True)
class TraitDef:
    """Trait declaration with optional supertraits, associated types, and method signatures."""

    name: str
    type_param: str
    supertraits: tuple[str, ...] = ()
    methods: tuple[MethodSig, ...] = ()
    assoc_types: tuple[str, ...] = ()


@data_type
@dataclass(frozen=True)
class TraitImpl:
    """Trait implementation associating a trait with a head type term, bounds, and associated types."""

    trait_name: str
    head: TypeTerm
    bounds: tuple[TraitConstraint, ...] = ()
    assoc_bindings: tuple[tuple[str, TypeTerm], ...] = ()


@data_type
@dataclass(frozen=True)
class ModuleDef:
    """Complete module unit submitted to the type linker."""

    module_id: str
    imports: tuple[str, ...] = ()
    type_decls: tuple[str, ...] = ()
    traits: tuple[TraitDef, ...] = ()
    impls: tuple[TraitImpl, ...] = ()
    bindings: tuple[BindingDef, ...] = ()


@data_type
@dataclass(frozen=True)
class WorkspaceReport:
    """Summary of an incremental workspace check or atomic batch."""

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
        """Return whether module_id currently holds a certified checked state (False if unregistered)."""
        ...

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked (0 if unregistered)."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:58:35Z
# LAST_CHANGED: 2026-11-22T18:58:35Z
# CHANGES:
# - [2026-11-22T18:58:35Z] [kind:behavior] [Lines: NEW] Delta: Updated +13 (TypeLinkError.__post_init__, TypeLinkError.__str__, TypeLinker.register_module, TypeLinker.update_module)
# COVERAGE_AUDIT: 2026-11-22T18:58:35Z
# QA_AUDIT: 2026-11-22T18:58:35Z
# TEST_REQ_AUDIT: 2026-11-22T18:58:35Z
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""Implementation of incremental Hindley-Milner type checking, trait coherence, and module linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Collection, Mapping, Sequence
from support.lib.lifecycle import InTier, SystemTier, singleton, system
from . import type_link


_MAX_PROJECTION_DEPTH = 32
_MAX_DISCHARGE_DEPTH = 32


@dataclass(frozen=True)
class _ModuleSnapshot:
    """Certified compilation snapshot for an analyzed module."""

    module_def: type_link.ModuleDef
    exported_bindings: dict[str, type_link.Scheme]
    sig_digest: tuple[Any, ...]
    trait_sig_digest: tuple[Any, ...]


@dataclass(frozen=True)
class _FieldCheck:
    """Pending record field access verification."""

    target_type: type_link.TypeTerm
    field_name: str
    result_type: type_link.TypeTerm


class _InferContext:
    """Mutable type inference state scoped to checking one module."""

    def __init__(
        self,
        module_id: str,
        visible_traits: dict[str, type_link.TraitDef],
        visible_impls: list[tuple[str, int, type_link.TraitImpl]],
        supertrait_closure: dict[str, frozenset[str]],
    ) -> None:
        self.module_id = module_id
        self.visible_traits = visible_traits
        self.visible_impls = visible_impls
        self.supertrait_closure = supertrait_closure
        self.subst: dict[str, type_link.TypeTerm] = {}
        self.counter = 0
        self.constraints: list[type_link.TraitConstraint] = []
        self.field_checks: list[_FieldCheck] = []

    def fresh_tvar(self) -> type_link.TVar:
        """Allocate a fresh internal type variable."""
        name = f"_v{self.counter}"
        self.counter += 1
        return type_link.TVar(name)


def _dedup_ordered(items: Sequence[str]) -> tuple[str, ...]:
    """Deduplicate identifiers while preserving declaration order."""
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return tuple(result)


def _find_cycle(modules: dict[str, type_link.ModuleDef]) -> tuple[str, ...] | None:
    """Detect any directed cycle in module imports using 3-color DFS."""
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(node: str) -> tuple[str, ...] | None:
        state[node] = 1
        stack.append(node)
        for dep in modules[node].imports:
            dep_state = state.get(dep, 0)
            if dep_state == 1:
                idx = stack.index(dep)
                return tuple(stack[idx:] + [dep])
            if dep_state == 0:
                found = dfs(dep)
                if found is not None:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for mid in sorted(modules.keys()):
        if state.get(mid, 0) == 0:
            cycle = dfs(mid)
            if cycle is not None:
                return cycle
    return None


def _topo_order(modules: dict[str, type_link.ModuleDef]) -> tuple[str, ...]:
    """Compute a deterministic dependency-first topological ordering of modules."""
    visited: set[str] = set()
    order: list[str] = []

    def dfs(node: str) -> None:
        if node in visited:
            return
        visited.add(node)
        for dep in modules[node].imports:
            dfs(dep)
        order.append(node)

    for mid in sorted(modules.keys()):
        dfs(mid)
    return tuple(order)


def _reverse_dependents(
    root_ids: Collection[str],
    modules: dict[str, type_link.ModuleDef],
) -> set[str]:
    """Collect all modules that transitively import any module in root_ids."""
    rev: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        for dep in mod.imports:
            rev[dep].append(mid)
    result: set[str] = set()
    work = list(root_ids)
    while work:
        cur = work.pop()
        for parent in rev[cur]:
            if parent not in result:
                result.add(parent)
                work.append(parent)
    return result


def _validate_record_fields(
    term: type_link.TypeTerm,
    module_id: str,
) -> None:
    """Ensure every TRecord within term has unique field names."""
    if isinstance(term, type_link.TVar):
        return
    if isinstance(term, type_link.TCon):
        for arg in term.args:
            _validate_record_fields(arg, module_id)
        return
    if isinstance(term, type_link.TFun):
        _validate_record_fields(term.param, module_id)
        _validate_record_fields(term.ret, module_id)
        return
    if isinstance(term, type_link.TRecord):
        seen: set[str] = set()
        for fname, ftype in term.fields:
            if fname in seen:
                raise type_link.TypeCheckError(
                    message=f"Duplicate record field '{fname}' in module '{module_id}'",
                    module_id=module_id,
                )
            seen.add(fname)
            _validate_record_fields(ftype, module_id)
        return
    assert isinstance(term, type_link.TProj)
    _validate_record_fields(term.target, module_id)


def _ftv_type(term: type_link.TypeTerm) -> set[str]:
    """Collect free type variable names in a TypeTerm."""
    if isinstance(term, type_link.TVar):
        return {term.name}
    if isinstance(term, type_link.TCon):
        out: set[str] = set()
        for arg in term.args:
            out |= _ftv_type(arg)
        return out
    if isinstance(term, type_link.TFun):
        return _ftv_type(term.param) | _ftv_type(term.ret)
    if isinstance(term, type_link.TRecord):
        out = set()
        for _, ftype in term.fields:
            out |= _ftv_type(ftype)
        return out
    assert isinstance(term, type_link.TProj)
    return _ftv_type(term.target)


def _ftv_env(env: dict[str, type_link.Scheme], subst: dict[str, type_link.TypeTerm]) -> set[str]:
    """Collect free type variable names across an environment after substitution."""
    out: set[str] = set()
    for scheme in env.values():
        bound = set(scheme.quantified)
        sub_body = _subst_vars(_apply_subst(scheme.body, subst), {})
        body_vars = _ftv_type(sub_body) - bound
        for v in body_vars:
            out |= _ftv_type(_apply_subst(type_link.TVar(v), subst))
    return out


def _subst_vars(
    term: type_link.TypeTerm,
    mapping: Mapping[str, type_link.TypeTerm],
) -> type_link.TypeTerm:
    """Apply a variable substitution mapping and sort record fields."""
    if isinstance(term, type_link.TVar):
        return mapping.get(term.name, term)
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_subst_vars(a, mapping) for a in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(_subst_vars(term.param, mapping), _subst_vars(term.ret, mapping))
    if isinstance(term, type_link.TRecord):
        sorted_fields = sorted(
            ((k, _subst_vars(v, mapping)) for k, v in term.fields),
            key=lambda kv: kv[0],
        )
        return type_link.TRecord(tuple(sorted_fields))
    assert isinstance(term, type_link.TProj)
    return type_link.TProj(_subst_vars(term.target, mapping), term.trait_name, term.assoc_name)


def _apply_subst(
    term: type_link.TypeTerm,
    subst: dict[str, type_link.TypeTerm],
) -> type_link.TypeTerm:
    """Chase unification bindings in subst throughout term."""
    if isinstance(term, type_link.TVar):
        if term.name in subst:
            return _apply_subst(subst[term.name], subst)
        return term
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_apply_subst(a, subst) for a in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(_apply_subst(term.param, subst), _apply_subst(term.ret, subst))
    if isinstance(term, type_link.TRecord):
        sorted_fields = sorted(
            ((k, _apply_subst(v, subst)) for k, v in term.fields),
            key=lambda kv: kv[0],
        )
        return type_link.TRecord(tuple(sorted_fields))
    assert isinstance(term, type_link.TProj)
    return type_link.TProj(_apply_subst(term.target, subst), term.trait_name, term.assoc_name)


def _canonical_term(term: type_link.TypeTerm) -> type_link.TypeTerm:
    """Sort TRecord fields recursively without modifying variables."""
    return _subst_vars(term, {})


def _pattern_match(
    pattern: type_link.TypeTerm,
    subject: type_link.TypeTerm,
    bindings: dict[str, type_link.TypeTerm],
) -> bool:
    """One-way pattern match pattern against subject, mutating bindings on success."""
    if isinstance(pattern, type_link.TVar):
        canon_subject = _canonical_term(subject)
        if pattern.name in bindings:
            return _canonical_term(bindings[pattern.name]) == canon_subject
        bindings[pattern.name] = canon_subject
        return True
    if isinstance(pattern, type_link.TCon):
        if not isinstance(subject, type_link.TCon):
            return False
        if pattern.name != subject.name or len(pattern.args) != len(subject.args):
            return False
        return all(_pattern_match(pa, sa, bindings) for pa, sa in zip(pattern.args, subject.args))
    if isinstance(pattern, type_link.TFun):
        if not isinstance(subject, type_link.TFun):
            return False
        return _pattern_match(pattern.param, subject.param, bindings) and _pattern_match(
            pattern.ret, subject.ret, bindings
        )
    if isinstance(pattern, type_link.TRecord):
        if not isinstance(subject, type_link.TRecord):
            return False
        pf = sorted(pattern.fields, key=lambda kv: kv[0])
        sf = sorted(subject.fields, key=lambda kv: kv[0])
        if [k for k, _ in pf] != [k for k, _ in sf]:
            return False
        return all(_pattern_match(pt, st, bindings) for (_, pt), (_, st) in zip(pf, sf))
    assert isinstance(pattern, type_link.TProj)
    if not isinstance(subject, type_link.TProj):
        return False
    if pattern.trait_name != subject.trait_name or pattern.assoc_name != subject.assoc_name:
        return False
    return _pattern_match(pattern.target, subject.target, bindings)


def _normalize_type(
    term: type_link.TypeTerm,
    subst: dict[str, type_link.TypeTerm],
    visible_impls: Sequence[tuple[str, int, type_link.TraitImpl]],
    seen: frozenset[tuple[type_link.TypeTerm, str, str]] = frozenset(),
    depth: int = 0,
) -> type_link.TypeTerm:
    """Substitute unification variables and reduce associated type projections safely."""
    applied = _apply_subst(term, subst)
    if isinstance(applied, type_link.TVar):
        return applied
    if isinstance(applied, type_link.TCon):
        return type_link.TCon(
            applied.name,
            tuple(_normalize_type(a, subst, visible_impls, seen, depth) for a in applied.args),
        )
    if isinstance(applied, type_link.TFun):
        return type_link.TFun(
            _normalize_type(applied.param, subst, visible_impls, seen, depth),
            _normalize_type(applied.ret, subst, visible_impls, seen, depth),
        )
    if isinstance(applied, type_link.TRecord):
        sorted_fields = sorted(
            ((k, _normalize_type(v, subst, visible_impls, seen, depth)) for k, v in applied.fields),
            key=lambda kv: kv[0],
        )
        return type_link.TRecord(tuple(sorted_fields))
    assert isinstance(applied, type_link.TProj)
    norm_target = _normalize_type(applied.target, subst, visible_impls, seen, depth)
    key = (norm_target, applied.trait_name, applied.assoc_name)
    if key in seen or depth >= _MAX_PROJECTION_DEPTH:
        return type_link.TProj(norm_target, applied.trait_name, applied.assoc_name)
    for _, _, impl in visible_impls:
        if impl.trait_name != applied.trait_name:
            continue
        theta: dict[str, type_link.TypeTerm] = {}
        if _pattern_match(impl.head, norm_target, theta):
            assoc_map = dict(impl.assoc_bindings)
            if applied.assoc_name in assoc_map:
                reduced = _subst_vars(assoc_map[applied.assoc_name], theta)
                return _normalize_type(
                    reduced,
                    subst,
                    visible_impls,
                    seen | {key},
                    depth + 1,
                )
    return type_link.TProj(norm_target, applied.trait_name, applied.assoc_name)


def _unify(
    t1: type_link.TypeTerm,
    t2: type_link.TypeTerm,
    subst: dict[str, type_link.TypeTerm],
    visible_impls: Sequence[tuple[str, int, type_link.TraitImpl]],
    module_id: str,
) -> None:
    """Unify two type terms with occurs check, record sorting, and projection normalization."""
    _validate_record_fields(t1, module_id)
    _validate_record_fields(t2, module_id)
    n1 = _normalize_type(t1, subst, visible_impls)
    n2 = _normalize_type(t2, subst, visible_impls)
    if n1 == n2:
        return
    if isinstance(n1, type_link.TVar):
        if n1.name in _ftv_type(n2):
            raise type_link.TypeCheckError(
                message=f"Occurs check failed for '{n1.name}' in module '{module_id}'",
                module_id=module_id,
            )
        subst[n1.name] = n2
        return
    if isinstance(n2, type_link.TVar):
        if n2.name in _ftv_type(n1):
            raise type_link.TypeCheckError(
                message=f"Occurs check failed for '{n2.name}' in module '{module_id}'",
                module_id=module_id,
            )
        subst[n2.name] = n1
        return
    if isinstance(n1, type_link.TCon) and isinstance(n2, type_link.TCon):
        if n1.name != n2.name or len(n1.args) != len(n2.args):
            raise type_link.TypeCheckError(
                message=f"Type constructor mismatch '{n1.name}' vs '{n2.name}' in module '{module_id}'",
                module_id=module_id,
            )
        for a1, a2 in zip(n1.args, n2.args):
            _unify(a1, a2, subst, visible_impls, module_id)
        return
    if isinstance(n1, type_link.TFun) and isinstance(n2, type_link.TFun):
        _unify(n1.param, n2.param, subst, visible_impls, module_id)
        _unify(n1.ret, n2.ret, subst, visible_impls, module_id)
        return
    if isinstance(n1, type_link.TRecord) and isinstance(n2, type_link.TRecord):
        f1 = sorted(n1.fields, key=lambda kv: kv[0])
        f2 = sorted(n2.fields, key=lambda kv: kv[0])
        if [k for k, _ in f1] != [k for k, _ in f2]:
            raise type_link.TypeCheckError(
                message=f"Record field mismatch in module '{module_id}'",
                module_id=module_id,
            )
        for (_, v1), (_, v2) in zip(f1, f2):
            _unify(v1, v2, subst, visible_impls, module_id)
        return
    if isinstance(n1, type_link.TProj) and isinstance(n2, type_link.TProj):
        if n1.trait_name != n2.trait_name or n1.assoc_name != n2.assoc_name:
            raise type_link.TypeCheckError(
                message=f"Projection mismatch in module '{module_id}'",
                module_id=module_id,
            )
        _unify(n1.target, n2.target, subst, visible_impls, module_id)
        return
    raise type_link.TypeCheckError(
        message=f"Cannot unify incompatible types in module '{module_id}'",
        module_id=module_id,
    )


def _freshen_term(term: type_link.TypeTerm, prefix: str) -> type_link.TypeTerm:
    """Rename all type variables in term with a deterministic prefix."""
    vars_map = {v: type_link.TVar(f"{prefix}{v}") for v in sorted(_ftv_type(term))}
    return _subst_vars(term, vars_map)


def _heads_unify(
    h1: type_link.TypeTerm,
    h2: type_link.TypeTerm,
    visible_impls: Sequence[tuple[str, int, type_link.TraitImpl]],
    module_id: str,
) -> bool:
    """Check whether two freshened type terms unify."""
    f1 = _freshen_term(h1, "_l_")
    f2 = _freshen_term(h2, "_r_")
    temp_subst: dict[str, type_link.TypeTerm] = {}
    try:
        _unify(f1, f2, temp_subst, visible_impls, module_id)
        return True
    except type_link.TypeCheckError:
        return False


def _alpha_normalize(
    body: type_link.TypeTerm,
    constraints: Sequence[type_link.TraitConstraint],
    quantified_vars: set[str],
) -> tuple[tuple[str, ...], type_link.TypeTerm, tuple[type_link.TraitConstraint, ...]]:
    """Canonically rename quantified variables in traversal order over body and constraints."""
    canon_body = _canonical_term(body)
    rename: dict[str, str] = {}

    def visit(term: type_link.TypeTerm) -> None:
        if isinstance(term, type_link.TVar):
            if term.name in quantified_vars and term.name not in rename:
                rename[term.name] = f"t{len(rename)}"
            return
        if isinstance(term, type_link.TCon):
            for arg in term.args:
                visit(arg)
            return
        if isinstance(term, type_link.TFun):
            visit(term.param)
            visit(term.ret)
            return
        if isinstance(term, type_link.TRecord):
            for _, ftype in sorted(term.fields, key=lambda kv: kv[0]):
                visit(ftype)
            return
        assert isinstance(term, type_link.TProj)
        visit(term.target)

    visit(canon_body)
    for c in constraints:
        visit(_canonical_term(c.target))

    var_map = {orig: type_link.TVar(new_name) for orig, new_name in rename.items()}
    norm_body = _subst_vars(canon_body, var_map)
    norm_constraints = sorted(
        {
            type_link.TraitConstraint(c.trait_name, _subst_vars(c.target, var_map))
            for c in constraints
        },
        key=lambda c: (c.trait_name, repr(c.target)),
    )
    return tuple(rename.values()), norm_body, tuple(norm_constraints)


def _compute_supertrait_closure(
    visible_traits: dict[str, type_link.TraitDef],
    module_id: str,
) -> dict[str, frozenset[str]]:
    """Validate supertrait visibility and acyclicity, returning transitive supertraits."""
    state: dict[str, int] = {}
    closure: dict[str, frozenset[str]] = {}

    def visit(tname: str) -> frozenset[str]:
        cur_state = state.get(tname, 0)
        if cur_state == 1:
            raise type_link.TypeCheckError(
                message=f"Supertrait cycle involving '{tname}' in module '{module_id}'",
                module_id=module_id,
                trait_name=tname,
            )
        if cur_state == 2:
            return closure[tname]
        state[tname] = 1
        tdef = visible_traits[tname]
        supers: set[str] = set()
        for sup in tdef.supertraits:
            if sup not in visible_traits:
                raise type_link.TypeCheckError(
                    message=f"Unknown supertrait '{sup}' on '{tname}' in module '{module_id}'",
                    module_id=module_id,
                    trait_name=tname,
                )
            supers.add(sup)
            supers |= visit(sup)
        state[tname] = 2
        closure[tname] = frozenset(supers)
        return closure[tname]

    for tname in sorted(visible_traits.keys()):
        visit(tname)
    return closure


def _subsume_constraints(
    constraints: Sequence[type_link.TraitConstraint],
    supertrait_closure: dict[str, frozenset[str]],
) -> tuple[type_link.TraitConstraint, ...]:
    """Deduplicate constraints and drop supertrait-subsumed bounds on identical targets."""
    unique: list[type_link.TraitConstraint] = []
    seen: set[type_link.TraitConstraint] = set()
    for c in constraints:
        canon = type_link.TraitConstraint(c.trait_name, _canonical_term(c.target))
        if canon not in seen:
            seen.add(canon)
            unique.append(canon)
    by_target: dict[type_link.TypeTerm, set[str]] = {}
    for c in unique:
        by_target.setdefault(c.target, set()).add(c.trait_name)
    kept: list[type_link.TraitConstraint] = []
    for c in unique:
        traits_on_target = by_target[c.target]
        if any(
            other != c.trait_name and c.trait_name in supertrait_closure.get(other, frozenset())
            for other in traits_on_target
        ):
            continue
        kept.append(c)
    return tuple(kept)


def _discharge_constraint(
    constraint: type_link.TraitConstraint,
    visible_impls: Sequence[tuple[str, int, type_link.TraitImpl]],
    supertrait_closure: dict[str, frozenset[str]],
    module_id: str,
    hypotheses: Sequence[type_link.TraitConstraint] = (),
    depth: int = 0,
    stack: frozenset[tuple[str, type_link.TypeTerm]] = frozenset(),
) -> list[type_link.TraitConstraint]:
    """Recursively reduce a constraint against hypotheses and visible TraitImpls."""
    if depth > _MAX_DISCHARGE_DEPTH:
        raise type_link.TypeCheckError(
            message=f"Recursive trait constraint discharge exceeded depth 32 in module '{module_id}'",
            module_id=module_id,
            trait_name=constraint.trait_name,
        )
    target = _canonical_term(constraint.target)
    key = (constraint.trait_name, target)
    if key in stack:
        raise type_link.TypeCheckError(
            message=f"Cyclic trait constraint discharge for '{constraint.trait_name}' in module '{module_id}'",
            module_id=module_id,
            trait_name=constraint.trait_name,
        )
    for hyp in hypotheses:
        hyp_target = _canonical_term(hyp.target)
        if hyp_target == target and (
            hyp.trait_name == constraint.trait_name
            or constraint.trait_name in supertrait_closure.get(hyp.trait_name, frozenset())
        ):
            return []
    next_stack = stack | {key}
    for _, _, impl in visible_impls:
        if impl.trait_name != constraint.trait_name:
            continue
        theta: dict[str, type_link.TypeTerm] = {}
        if _pattern_match(impl.head, target, theta):
            residual: list[type_link.TraitConstraint] = []
            for bound in impl.bounds:
                sub_target = _normalize_type(_subst_vars(bound.target, theta), {}, visible_impls)
                sub_constraint = type_link.TraitConstraint(bound.trait_name, sub_target)
                residual.extend(
                    _discharge_constraint(
                        sub_constraint,
                        visible_impls,
                        supertrait_closure,
                        module_id,
                        hypotheses,
                        depth + 1,
                        next_stack,
                    )
                )
            return residual
    if isinstance(target, type_link.TVar):
        return [type_link.TraitConstraint(constraint.trait_name, target)]
    raise type_link.TypeCheckError(
        message=f"No matching implementation for '{constraint.trait_name}' in module '{module_id}'",
        module_id=module_id,
        trait_name=constraint.trait_name,
    )


def _reduce_constraints(
    constraints: Sequence[type_link.TraitConstraint],
    ctx: _InferContext,
) -> tuple[type_link.TraitConstraint, ...]:
    """Normalize, discharge, and subsume accumulated constraints."""
    residual: list[type_link.TraitConstraint] = []
    for c in constraints:
        norm_target = _normalize_type(c.target, ctx.subst, ctx.visible_impls)
        residual.extend(
            _discharge_constraint(
                type_link.TraitConstraint(c.trait_name, norm_target),
                ctx.visible_impls,
                ctx.supertrait_closure,
                ctx.module_id,
            )
        )
    return _subsume_constraints(residual, ctx.supertrait_closure)


def _is_syntactic_value(expr: type_link.Expr) -> bool:
    """Return whether expr is a syntactic value eligible for let-polymorphic generalization."""
    if isinstance(expr, (type_link.Var, type_link.Lit, type_link.Lam)):
        return True
    if isinstance(expr, type_link.Record):
        return all(_is_syntactic_value(f_expr) for _, f_expr in expr.fields)
    if isinstance(expr, type_link.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _extract_binding_deps(
    expr: type_link.Expr,
    bound: frozenset[str],
    top_names: set[str],
    deps: set[str],
) -> None:
    """Extract free unqualified Var references targeting top-level module bindings."""
    if isinstance(expr, type_link.Var):
        if "." not in expr.name and expr.name not in bound and expr.name in top_names:
            deps.add(expr.name)
        return
    if isinstance(expr, type_link.Lit):
        return
    if isinstance(expr, type_link.Lam):
        _extract_binding_deps(expr.body, bound | {expr.param}, top_names, deps)
        return
    if isinstance(expr, type_link.App):
        _extract_binding_deps(expr.func, bound, top_names, deps)
        _extract_binding_deps(expr.arg, bound, top_names, deps)
        return
    if isinstance(expr, type_link.Let):
        _extract_binding_deps(expr.value, bound, top_names, deps)
        _extract_binding_deps(expr.body, bound | {expr.name}, top_names, deps)
        return
    if isinstance(expr, type_link.Record):
        for _, f_expr in expr.fields:
            _extract_binding_deps(f_expr, bound, top_names, deps)
        return
    if isinstance(expr, type_link.FieldAccess):
        _extract_binding_deps(expr.target, bound, top_names, deps)
        return
    assert isinstance(expr, type_link.TraitMethodCall)
    _extract_binding_deps(expr.receiver, bound, top_names, deps)
    for arg in expr.args:
        _extract_binding_deps(arg, bound, top_names, deps)


def _compute_binding_sccs(bindings: Sequence[type_link.BindingDef]) -> list[list[type_link.BindingDef]]:
    """Compute dependency-first strongly connected components of module bindings."""
    by_name = {b.name: b for b in bindings}
    top_names = set(by_name.keys())
    adj: dict[str, list[str]] = {}
    for b in bindings:
        deps: set[str] = set()
        _extract_binding_deps(b.expr, frozenset(), top_names, deps)
        adj[b.name] = [d for d in (x.name for x in bindings) if d in deps]

    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    sccs: list[list[type_link.BindingDef]] = []

    def strongconnect(v: str) -> None:
        nonlocal index
        indices[v] = index
        lowlink[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj[v]:
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp_names: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp_names.append(w)
                if w == v:
                    break
            comp_set = set(comp_names)
            sccs.append([b for b in bindings if b.name in comp_set])

    for b in bindings:
        if b.name not in indices:
            strongconnect(b.name)
    return sccs


def _resolve_field_checks(
    ctx: _InferContext,
    outer_env_vars: set[str] | None,
) -> None:
    """Resolve deferred record field accesses whose target types are settled."""
    remaining: list[_FieldCheck] = []
    for chk in ctx.field_checks:
        resolved = _normalize_type(chk.target_type, ctx.subst, ctx.visible_impls)
        if isinstance(resolved, type_link.TVar) and outer_env_vars is not None and resolved.name in outer_env_vars:
            remaining.append(chk)
            continue
        if isinstance(resolved, type_link.TRecord):
            field_map = dict(resolved.fields)
            if chk.field_name not in field_map:
                raise type_link.TypeCheckError(
                    message=f"Missing record field '{chk.field_name}' in module '{ctx.module_id}'",
                    module_id=ctx.module_id,
                )
            _unify(chk.result_type, field_map[chk.field_name], ctx.subst, ctx.visible_impls, ctx.module_id)
            continue
        raise type_link.TypeCheckError(
            message=f"Field access '{chk.field_name}' requires record type in module '{ctx.module_id}'",
            module_id=ctx.module_id,
        )
    ctx.field_checks = remaining


def _instantiate_scheme(
    scheme: type_link.Scheme,
    ctx: _InferContext,
) -> type_link.TypeTerm:
    """Instantiate a polymorphic Scheme with fresh type variables and emit its constraints."""
    inst_map = {q: ctx.fresh_tvar() for q in scheme.quantified}
    for c in scheme.constraints:
        ctx.constraints.append(type_link.TraitConstraint(c.trait_name, _subst_vars(c.target, inst_map)))
    return _subst_vars(scheme.body, inst_map)


def _infer_expr(
    expr: type_link.Expr,
    env: dict[str, type_link.Scheme],
    module: type_link.ModuleDef,
    import_snapshots: dict[str, _ModuleSnapshot],
    ctx: _InferContext,
) -> type_link.TypeTerm:
    """Infer the type of expr in env, recording unification and trait constraints in ctx."""
    if isinstance(expr, type_link.Var):
        if "." in expr.name:
            mod_id, bind_name = expr.name.split(".", 1)
            if mod_id in module.imports and bind_name in import_snapshots[mod_id].exported_bindings:
                return _instantiate_scheme(import_snapshots[mod_id].exported_bindings[bind_name], ctx)
            raise type_link.TypeCheckError(
                message=f"Unknown qualified binding '{expr.name}' in module '{module.module_id}'",
                module_id=module.module_id,
                binding_name=expr.name,
            )
        if expr.name in env:
            return _instantiate_scheme(env[expr.name], ctx)
        for imp_id in module.imports:
            exported = import_snapshots[imp_id].exported_bindings
            if expr.name in exported:
                return _instantiate_scheme(exported[expr.name], ctx)
        raise type_link.TypeCheckError(
            message=f"Unbound variable '{expr.name}' in module '{module.module_id}'",
            module_id=module.module_id,
            binding_name=expr.name,
        )

    if isinstance(expr, type_link.Lit):
        return type_link.TCon(expr.kind, ())

    if isinstance(expr, type_link.Lam):
        param_tv = ctx.fresh_tvar()
        body_env = dict(env)
        body_env[expr.param] = type_link.Scheme((), param_tv, ())
        ret_ty = _infer_expr(expr.body, body_env, module, import_snapshots, ctx)
        return type_link.TFun(param_tv, ret_ty)

    if isinstance(expr, type_link.App):
        func_ty = _infer_expr(expr.func, env, module, import_snapshots, ctx)
        arg_ty = _infer_expr(expr.arg, env, module, import_snapshots, ctx)
        ret_ty = ctx.fresh_tvar()
        _unify(func_ty, type_link.TFun(arg_ty, ret_ty), ctx.subst, ctx.visible_impls, ctx.module_id)
        return ret_ty

    if isinstance(expr, type_link.Let):
        saved_constraints = ctx.constraints
        ctx.constraints = []
        val_ty = _infer_expr(expr.value, env, module, import_snapshots, ctx)
        val_constraints = ctx.constraints
        ctx.constraints = saved_constraints

        if _is_syntactic_value(expr.value):
            env_ftv = _ftv_env(env, ctx.subst)
            _resolve_field_checks(ctx, env_ftv)
            deferred_vars: set[str] = set()
            for chk in ctx.field_checks:
                deferred_vars |= _ftv_type(_apply_subst(chk.result_type, ctx.subst))
            resolved_val = _normalize_type(val_ty, ctx.subst, ctx.visible_impls)
            reduced = _reduce_constraints(val_constraints, ctx)
            val_ftv = _ftv_type(resolved_val)
            quant_vars = val_ftv - env_ftv - deferred_vars

            local_constraints: list[type_link.TraitConstraint] = []
            for c in reduced:
                c_vars = _ftv_type(c.target)
                if c_vars <= env_ftv:
                    ctx.constraints.append(c)
                else:
                    if not ((c_vars - env_ftv) <= quant_vars):
                        raise type_link.TypeCheckError(
                            message=f"Ambiguous constraint on let-binding '{expr.name}' in module '{module.module_id}'",
                            module_id=module.module_id,
                            trait_name=c.trait_name,
                        )
                    local_constraints.append(c)
            q_tuple, norm_body, norm_c = _alpha_normalize(resolved_val, local_constraints, quant_vars)
            scheme = type_link.Scheme(q_tuple, norm_body, norm_c)
        else:
            ctx.constraints.extend(val_constraints)
            scheme = type_link.Scheme((), val_ty, ())

        body_env = dict(env)
        body_env[expr.name] = scheme
        return _infer_expr(expr.body, body_env, module, import_snapshots, ctx)

    if isinstance(expr, type_link.Record):
        seen_fields: set[str] = set()
        typed_fields: list[tuple[str, type_link.TypeTerm]] = []
        for fname, fexpr in expr.fields:
            if fname in seen_fields:
                raise type_link.TypeCheckError(
                    message=f"Duplicate record field '{fname}' in module '{module.module_id}'",
                    module_id=module.module_id,
                )
            seen_fields.add(fname)
            typed_fields.append((fname, _infer_expr(fexpr, env, module, import_snapshots, ctx)))
        typed_fields.sort(key=lambda kv: kv[0])
        return type_link.TRecord(tuple(typed_fields))

    if isinstance(expr, type_link.FieldAccess):
        target_ty = _infer_expr(expr.target, env, module, import_snapshots, ctx)
        res_tv = ctx.fresh_tvar()
        ctx.field_checks.append(_FieldCheck(target_ty, expr.field_name, res_tv))
        return res_tv

    assert isinstance(expr, type_link.TraitMethodCall)
    if expr.trait_name not in ctx.visible_traits:
        raise type_link.TypeCheckError(
            message=f"Unknown or non-visible trait '{expr.trait_name}' in module '{module.module_id}'",
            module_id=module.module_id,
            trait_name=expr.trait_name,
        )
    trait_def = ctx.visible_traits[expr.trait_name]
    method_map = {m.name: m for m in trait_def.methods}
    if expr.method_name not in method_map:
        raise type_link.TypeCheckError(
            message=f"Unknown method '{expr.method_name}' on trait '{expr.trait_name}' in module '{module.module_id}'",
            module_id=module.module_id,
            trait_name=expr.trait_name,
        )
    sig = method_map[expr.method_name]
    if len(expr.args) != len(sig.params):
        raise type_link.TypeCheckError(
            message=f"Arity mismatch calling '{expr.trait_name}.{expr.method_name}' in module '{module.module_id}'",
            module_id=module.module_id,
            trait_name=expr.trait_name,
        )
    recv_ty = _infer_expr(expr.receiver, env, module, import_snapshots, ctx)
    sig_vars = set()
    for p in sig.params:
        sig_vars |= _ftv_type(p)
    sig_vars |= _ftv_type(sig.ret)
    sig_map: dict[str, type_link.TypeTerm] = {trait_def.type_param: recv_ty}
    for sv in sorted(sig_vars):
        if sv != trait_def.type_param:
            sig_map[sv] = ctx.fresh_tvar()
    ctx.constraints.append(type_link.TraitConstraint(expr.trait_name, recv_ty))
    for arg_expr, param_ty in zip(expr.args, sig.params):
        arg_ty = _infer_expr(arg_expr, env, module, import_snapshots, ctx)
        _unify(arg_ty, _subst_vars(param_ty, sig_map), ctx.subst, ctx.visible_impls, ctx.module_id)
    return _subst_vars(sig.ret, sig_map)


def _collect_visible_traits(
    module: type_link.ModuleDef,
    modules: dict[str, type_link.ModuleDef],
) -> dict[str, type_link.TraitDef]:
    """Collect visible TraitDefs from module and direct imports, validating declarations."""
    visible_traits: dict[str, type_link.TraitDef] = {}
    for td in module.traits:
        if td.name in visible_traits:
            raise type_link.TypeCheckError(
                message=f"Duplicate trait '{td.name}' in module '{module.module_id}'",
                module_id=module.module_id,
                trait_name=td.name,
            )
        visible_traits[td.name] = td
    for imp_id in _dedup_ordered(module.imports):
        for td in modules[imp_id].traits:
            if td.name in visible_traits:
                raise type_link.TypeCheckError(
                    message=f"Conflicting trait declaration '{td.name}' in module '{module.module_id}'",
                    module_id=module.module_id,
                    trait_name=td.name,
                )
            visible_traits[td.name] = td
    for td in module.traits:
        method_names: set[str] = set()
        for m in td.methods:
            if m.name in method_names:
                raise type_link.TypeCheckError(
                    message=f"Duplicate method '{m.name}' in trait '{td.name}'",
                    module_id=module.module_id,
                    trait_name=td.name,
                )
            method_names.add(m.name)
            for p in m.params:
                _validate_record_fields(p, module.module_id)
            _validate_record_fields(m.ret, module.module_id)
        assoc_names: set[str] = set()
        for aname in td.assoc_types:
            if aname in assoc_names:
                raise type_link.TypeCheckError(
                    message=f"Duplicate associated type '{aname}' in trait '{td.name}'",
                    module_id=module.module_id,
                    trait_name=td.name,
                )
            assoc_names.add(aname)
    return visible_traits


def _collect_visible_impls(
    module_id: str,
    modules: dict[str, type_link.ModuleDef],
) -> list[tuple[str, int, type_link.TraitImpl]]:
    """Collect visible TraitImpls across module_id's transitive import closure."""
    visited: set[str] = set()
    collected: list[tuple[str, int, type_link.TraitImpl]] = []

    def visit(mid: str) -> None:
        if mid in visited:
            return
        visited.add(mid)
        mod = modules[mid]
        for idx, impl in enumerate(mod.impls):
            collected.append((mid, idx, impl))
        for dep in mod.imports:
            visit(dep)

    visit(module_id)
    return collected


def _check_trait_coherence(
    module: type_link.ModuleDef,
    visible_traits: dict[str, type_link.TraitDef],
    visible_impls: Sequence[tuple[str, int, type_link.TraitImpl]],
    supertrait_closure: dict[str, frozenset[str]],
) -> None:
    """Verify orphan rules, non-overlap, record uniqueness, and bounded supertrait entailment."""
    local_traits = {td.name for td in module.traits}
    local_types = set(module.type_decls)

    for impl in module.impls:
        if impl.trait_name not in visible_traits:
            raise type_link.TypeCheckError(
                message=f"Impl for unknown trait '{impl.trait_name}' in module '{module.module_id}'",
                module_id=module.module_id,
                trait_name=impl.trait_name,
            )
        _validate_record_fields(impl.head, module.module_id)
        for b in impl.bounds:
            if b.trait_name not in visible_traits:
                raise type_link.TypeCheckError(
                    message=f"Unknown bound trait '{b.trait_name}' in module '{module.module_id}'",
                    module_id=module.module_id,
                    trait_name=b.trait_name,
                )
            _validate_record_fields(b.target, module.module_id)
        seen_assoc: set[str] = set()
        for aname, aterm in impl.assoc_bindings:
            if aname in seen_assoc:
                raise type_link.TypeCheckError(
                    message=f"Duplicate associated type binding '{aname}' in module '{module.module_id}'",
                    module_id=module.module_id,
                    trait_name=impl.trait_name,
                )
            seen_assoc.add(aname)
            _validate_record_fields(aterm, module.module_id)

        has_local_tcon = isinstance(impl.head, type_link.TCon) and impl.head.name in local_types
        if impl.trait_name not in local_traits and not has_local_tcon:
            raise type_link.TypeCheckError(
                message=f"Orphan impl for '{impl.trait_name}' in module '{module.module_id}'",
                module_id=module.module_id,
                trait_name=impl.trait_name,
            )

    by_trait: dict[str, list[type_link.TraitImpl]] = {}
    for _, _, impl in visible_impls:
        by_trait.setdefault(impl.trait_name, []).append(impl)
    for tname, impls in by_trait.items():
        for i in range(len(impls)):
            for j in range(i + 1, len(impls)):
                if _heads_unify(impls[i].head, impls[j].head, visible_impls, module.module_id):
                    raise type_link.TypeCheckError(
                        message=f"Overlapping implementations for trait '{tname}' in module '{module.module_id}'",
                        module_id=module.module_id,
                        trait_name=tname,
                    )

    for impl in module.impls:
        tdef = visible_traits[impl.trait_name]
        for sup_name in tdef.supertraits:
            matched_super: type_link.TraitImpl | None = None
            sup_theta: dict[str, type_link.TypeTerm] = {}
            for _, _, cand in visible_impls:
                if cand.trait_name != sup_name:
                    continue
                theta: dict[str, type_link.TypeTerm] = {}
                if _pattern_match(cand.head, impl.head, theta):
                    matched_super = cand
                    sup_theta = theta
                    break
            if matched_super is None:
                raise type_link.TypeCheckError(
                    message=f"Missing supertrait '{sup_name}' impl for '{impl.trait_name}' in module '{module.module_id}'",
                    module_id=module.module_id,
                    trait_name=impl.trait_name,
                )
            for req_bound in matched_super.bounds:
                inst_target = _normalize_type(_subst_vars(req_bound.target, sup_theta), {}, visible_impls)
                goal = type_link.TraitConstraint(req_bound.trait_name, inst_target)
                residual = _discharge_constraint(
                    goal,
                    visible_impls,
                    supertrait_closure,
                    module.module_id,
                    impl.bounds,
                )
                if residual:
                    raise type_link.TypeCheckError(
                        message=f"Supertrait bound '{goal.trait_name}' not entailed in module '{module.module_id}'",
                        module_id=module.module_id,
                        trait_name=impl.trait_name,
                    )


def _canonicalize_trait_def(td: type_link.TraitDef) -> tuple[Any, ...]:
    """Produce a canonical digest representation of a TraitDef."""
    methods = tuple(
        (
            m.name,
            tuple(_canonical_term(p) for p in m.params),
            _canonical_term(m.ret),
        )
        for m in td.methods
    )
    return (td.name, td.type_param, td.supertraits, methods, td.assoc_types)


def _canonicalize_trait_impl(impl: type_link.TraitImpl) -> tuple[Any, ...]:
    """Produce an alpha-normalized digest representation of a TraitImpl."""
    canon_head = _canonical_term(impl.head)
    rename: dict[str, str] = {}

    def visit(term: type_link.TypeTerm) -> None:
        if isinstance(term, type_link.TVar):
            if term.name not in rename:
                rename[term.name] = f"t{len(rename)}"
            return
        if isinstance(term, type_link.TCon):
            for arg in term.args:
                visit(arg)
            return
        if isinstance(term, type_link.TFun):
            visit(term.param)
            visit(term.ret)
            return
        if isinstance(term, type_link.TRecord):
            for _, ft in sorted(term.fields, key=lambda kv: kv[0]):
                visit(ft)
            return
        assert isinstance(term, type_link.TProj)
        visit(term.target)

    visit(canon_head)
    for b in impl.bounds:
        visit(_canonical_term(b.target))
    for _, t in impl.assoc_bindings:
        visit(_canonical_term(t))
    vmap = {orig: type_link.TVar(new_n) for orig, new_n in rename.items()}
    norm_head = _subst_vars(canon_head, vmap)
    norm_bounds = tuple(
        sorted(
            (
                type_link.TraitConstraint(b.trait_name, _subst_vars(b.target, vmap))
                for b in impl.bounds
            ),
            key=lambda c: (c.trait_name, repr(c.target)),
        )
    )
    norm_assoc = tuple(
        sorted((aname, _subst_vars(aterm, vmap)) for aname, aterm in impl.assoc_bindings)
    )
    return (impl.trait_name, norm_head, norm_bounds, norm_assoc)


def _check_single_module(
    module: type_link.ModuleDef,
    modules: dict[str, type_link.ModuleDef],
    snapshots: dict[str, _ModuleSnapshot],
) -> _ModuleSnapshot:
    """Verify trait coherence and infer exported binding types for one module."""
    visible_traits = _collect_visible_traits(module, modules)
    supertrait_closure = _compute_supertrait_closure(visible_traits, module.module_id)
    visible_impls = _collect_visible_impls(module.module_id, modules)
    _check_trait_coherence(module, visible_traits, visible_impls, supertrait_closure)

    exported: dict[str, type_link.Scheme] = {}
    env: dict[str, type_link.Scheme] = {}
    sccs = _compute_binding_sccs(module.bindings)

    for scc in sccs:
        ctx = _InferContext(module.module_id, visible_traits, visible_impls, supertrait_closure)
        scc_env = dict(env)
        scc_tvars: dict[str, type_link.TypeTerm] = {}
        for b in scc:
            tv = ctx.fresh_tvar()
            scc_tvars[b.name] = tv
            scc_env[b.name] = type_link.Scheme((), tv, ())
        for b in scc:
            inferred = _infer_expr(b.expr, scc_env, module, snapshots, ctx)
            _unify(scc_tvars[b.name], inferred, ctx.subst, ctx.visible_impls, module.module_id)
        _resolve_field_checks(ctx, None)
        reduced = _reduce_constraints(ctx.constraints, ctx)

        resolved_types: dict[str, type_link.TypeTerm] = {}
        all_val = all(_is_syntactic_value(b.expr) for b in scc)
        all_ftv: set[str] = set()
        for b in scc:
            rt = _normalize_type(scc_tvars[b.name], ctx.subst, ctx.visible_impls)
            resolved_types[b.name] = rt
            if _is_syntactic_value(b.expr):
                all_ftv |= _ftv_type(rt)
            elif _ftv_type(rt):
                raise type_link.TypeCheckError(
                    message=f"Value restriction violated for expansive binding '{b.name}' in module '{module.module_id}'",
                    module_id=module.module_id,
                    binding_name=b.name,
                )

        if all_val:
            for c in reduced:
                if not (_ftv_type(c.target) <= all_ftv):
                    raise type_link.TypeCheckError(
                        message=f"Ambiguous trait constraint '{c.trait_name}' in module '{module.module_id}'",
                        module_id=module.module_id,
                        trait_name=c.trait_name,
                    )
        else:
            for c in reduced:
                if not (_ftv_type(c.target) <= all_ftv):
                    raise type_link.TypeCheckError(
                        message=f"Ungeneralized constraint '{c.trait_name}' on expansive binding in module '{module.module_id}'",
                        module_id=module.module_id,
                        trait_name=c.trait_name,
                    )

        for b in scc:
            rt = resolved_types[b.name]
            b_ftv = _ftv_type(rt)
            b_constraints = tuple(c for c in reduced if _ftv_type(c.target) <= b_ftv)
            q_vars, norm_body, norm_c = _alpha_normalize(rt, b_constraints, b_ftv)
            scheme = type_link.Scheme(q_vars, norm_body, norm_c)
            exported[b.name] = scheme
            env[b.name] = scheme

    trait_digest = (
        tuple(sorted((_canonicalize_trait_def(td) for td in module.traits), key=repr)),
        tuple(sorted((_canonicalize_trait_impl(impl) for impl in module.impls), key=repr)),
    )
    sig_digest = (
        tuple(sorted(exported.items(), key=lambda kv: kv[0])),
        tuple(sorted(set(module.type_decls))),
        trait_digest,
    )
    return _ModuleSnapshot(
        module_def=module,
        exported_bindings=exported,
        sig_digest=sig_digest,
        trait_sig_digest=trait_digest,
    )


def _run_check_staged(
    staged_modules: dict[str, type_link.ModuleDef],
    staged_checked: dict[str, bool],
    staged_recheck_counts: dict[str, int],
    staged_snapshots: dict[str, _ModuleSnapshot],
    staged_dirty_self: set[str],
) -> type_link.WorkspaceReport:
    """Incrementally verify staged modules in dependency-first order with early cutoff."""
    topo = _topo_order(staged_modules)
    effective_sig_changed: set[str] = set()
    effective_trait_changed: set[str] = set()
    checked_modules: list[str] = []
    skipped_modules: list[str] = []

    for mid in topo:
        mod = staged_modules[mid]
        anc_trait_changed = any(dep in effective_trait_changed for dep in mod.imports)
        anc_sig_changed = any(dep in effective_sig_changed for dep in mod.imports)

        if staged_checked.get(mid, False):
            skipped_modules.append(mid)
            continue

        prev_snap = staged_snapshots.get(mid)
        if (
            mid not in staged_dirty_self
            and prev_snap is not None
            and mod == prev_snap.module_def
            and not anc_sig_changed
            and not anc_trait_changed
        ):
            staged_checked[mid] = True
            skipped_modules.append(mid)
            continue

        new_snap = _check_single_module(mod, staged_modules, staged_snapshots)
        staged_checked[mid] = True
        staged_dirty_self.discard(mid)
        staged_recheck_counts[mid] = staged_recheck_counts.get(mid, 0) + 1
        checked_modules.append(mid)

        if prev_snap is None or new_snap.sig_digest != prev_snap.sig_digest:
            effective_sig_changed.add(mid)
        if anc_trait_changed or prev_snap is None or new_snap.trait_sig_digest != prev_snap.trait_sig_digest:
            effective_trait_changed.add(mid)
        staged_snapshots[mid] = new_snap

    total_bindings = sum(len(staged_snapshots[mid].exported_bindings) for mid in staged_modules)
    return type_link.WorkspaceReport(
        checked_modules=tuple(checked_modules),
        skipped_modules=tuple(skipped_modules),
        total_bindings=total_bindings,
    )


@singleton
class TypeLinkerImpl(type_link.TypeLinker, InTier[SystemTier]):
    """In-memory incremental polymorphic type checker, trait coherence verifier, and module linker."""

    tier = system

    def __init__(self) -> None:
        self._modules: dict[str, type_link.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _ModuleSnapshot] = {}
        self._dirty_self: set[str] = set()

    def register_module(self, module: type_link.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link.DuplicateModuleError(
                message=f"Module '{module.module_id}' is already registered",
                module_id=module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link.ModuleDependencyCycleError(
                message=f"Module '{module.module_id}' imports itself",
                cycle=(module.module_id, module.module_id),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    message=f"Module '{module.module_id}' imports unregistered module '{imp}'",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._recheck_counts[module.module_id] = 0
        self._dirty_self.add(module.module_id)

    def update_module(self, module: type_link.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module.module_id}' is not registered",
                module_id=module.module_id,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    message=f"Module '{module.module_id}' imports unregistered module '{imp}'",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        staged_modules = dict(self._modules)
        staged_modules[module.module_id] = module
        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                message=f"Updating module '{module.module_id}' introduces a dependency cycle",
                cycle=cycle,
            )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._dirty_self.add(module.module_id)
        for dep_id in _reverse_dependents({module.module_id}, self._modules):
            self._checked[dep_id] = False

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        for other_id, other_mod in self._modules.items():
            if other_id != module_id and module_id in other_mod.imports:
                raise type_link.MissingImportError(
                    message=f"Cannot remove '{module_id}': imported by '{other_id}'",
                    module_id=other_id,
                    missing_import=module_id,
                )
        self._modules.pop(module_id)
        self._checked.pop(module_id, None)
        self._recheck_counts.pop(module_id, None)
        self._snapshots.pop(module_id, None)
        self._dirty_self.discard(module_id)

    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        for rem in removals:
            if rem not in self._modules:
                raise type_link.UnknownModuleError(
                    message=f"Module '{rem}' is not registered",
                    module_id=rem,
                )
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_recheck_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_dirty_self = set(self._dirty_self)

        for rem in removals:
            staged_modules.pop(rem, None)
            staged_checked.pop(rem, None)
            staged_recheck_counts.pop(rem, None)
            staged_snapshots.pop(rem, None)
            staged_dirty_self.discard(rem)

        upserted_ids: set[str] = set()
        for mod in upserts:
            staged_modules[mod.module_id] = mod
            staged_checked[mod.module_id] = False
            staged_recheck_counts.setdefault(mod.module_id, 0)
            staged_dirty_self.add(mod.module_id)
            upserted_ids.add(mod.module_id)

        for mid, mod in staged_modules.items():
            for imp in mod.imports:
                if imp not in staged_modules:
                    raise type_link.MissingImportError(
                        message=f"Module '{mid}' imports unregistered module '{imp}'",
                        module_id=mid,
                        missing_import=imp,
                    )

        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                message="Workspace batch introduces a dependency cycle",
                cycle=cycle,
            )

        for dep_id in _reverse_dependents(upserted_ids, staged_modules):
            staged_checked[dep_id] = False

        report = _run_check_staged(
            staged_modules,
            staged_checked,
            staged_recheck_counts,
            staged_snapshots,
            staged_dirty_self,
        )
        self._modules = staged_modules
        self._checked = staged_checked
        self._recheck_counts = staged_recheck_counts
        self._snapshots = staged_snapshots
        self._dirty_self = staged_dirty_self
        return report

    def check_workspace(self) -> type_link.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_recheck_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_dirty_self = set(self._dirty_self)

        report = _run_check_staged(
            staged_modules,
            staged_checked,
            staged_recheck_counts,
            staged_snapshots,
            staged_dirty_self,
        )
        self._checked = staged_checked
        self._recheck_counts = staged_recheck_counts
        self._snapshots = staged_snapshots
        self._dirty_self = staged_dirty_self
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> type_link.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        if not self._checked.get(module_id, False):
            raise type_link.TypeCheckError(
                message=f"Module '{module_id}' is unchecked",
                module_id=module_id,
                binding_name=binding_name,
            )
        exported = self._snapshots[module_id].exported_bindings
        if binding_name not in exported:
            raise type_link.TypeCheckError(
                message=f"Binding '{binding_name}' not found in module '{module_id}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        return exported[binding_name]

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link.TypeTerm,
    ) -> type_link.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        module = self._modules[module_id]
        visible_traits = _collect_visible_traits(module, self._modules)
        if trait_name not in visible_traits:
            raise type_link.TypeCheckError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id=module_id,
                trait_name=trait_name,
            )
        _validate_record_fields(target_type, module_id)
        visible_impls = _collect_visible_impls(module_id, self._modules)
        matches: list[type_link.TraitImpl] = []
        for _, _, impl in visible_impls:
            if impl.trait_name == trait_name and _heads_unify(
                impl.head, target_type, visible_impls, module_id
            ):
                matches.append(impl)
        if len(matches) != 1:
            raise type_link.TypeCheckError(
                message=f"Expected unique impl for '{trait_name}' in module '{module_id}', found {len(matches)}",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(self._modules.keys())

    def get_module(self, module_id: str) -> type_link.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked.get(module_id, False)

    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:58:35Z
# LAST_CHANGED: 2026-11-22T18:58:35Z
# CHANGES:
# - [2026-11-22T18:58:35Z] [kind:behavior] [Lines: NEW] Delta: Updated +47 (_InferContext.__init__, _InferContext.fresh_tvar, _dedup_ordered, _find_cycle)
# COVERAGE_AUDIT: 2026-11-22T18:58:35Z
# QA_AUDIT: 2026-11-22T18:58:35Z
# TEST_REQ_AUDIT: 2026-11-22T18:58:35Z
# --- END AUTOFAB METADATA ---

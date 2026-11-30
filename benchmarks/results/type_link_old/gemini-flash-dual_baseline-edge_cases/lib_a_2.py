# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_092857_gemini-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-22T09:28:57.695152+00:00
# Benchmark Task: type_link_old
# Model: gemini-flash (Tier 3)
# Methodology: dual_baseline
# Harness: antigravity
# Run Index: 2
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,425,571
#   Cached Inbound Tokens:   30,764,102
#   Outbound Tokens:         417,088
#   Total Tokens:            32,606,761
#   Financial Cost ($USD):   $7.5738
#   Wall Clock Duration:     1683.86s
#   Step Latencies (s):      []
#   Role Execution Rounds:   cross_qa_a: 3, cross_qa_b: 2, dual_baseline_a: 3, dual_baseline_b: 3, dual_spec_qa_a: 4, dual_spec_qa_b: 4, edge_cases: 2 (Total: 21)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       47
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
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
    """Raised when Hindley-Milner type inference, unification, or binding lookup fails."""

    module_id: str
    binding_name: str


@data_type
@dataclass
class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, orphan rules, supertrait entailment, or overlap checks fail."""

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

    ...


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
        """Return whether module_id currently holds a certified checked state."""
        ...

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T09:55:48Z
# LAST_CHANGED: 2026-11-22T09:55:48Z
# CHANGES:
# - [2026-11-22T09:55:48Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-22T09:55:48Z
# QA_AUDIT: 2026-11-22T09:55:48Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Concrete implementation of incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
from typing import Callable, Collection, Iterable, Sequence
from support.lib.framework import operation, override
from support.lib.lifecycle import singleton, system
from . import type_link_old


@dataclass(frozen=True)
class _ModuleSnapshot:
    """Certified compilation snapshot for an analyzed module."""

    module_def: type_link_old.ModuleDef
    exported_schemes: dict[str, type_link_old.Scheme]
    exported_digest: tuple[object, ...]
    dep_digests: dict[str, tuple[object, ...]]
    dep_reg_ids: dict[str, int]
    trait_closure_digest: tuple[object, ...]


class _FreshCounter:
    """Monotonic counter for allocating fresh type variable identifiers."""

    def __init__(self) -> None:
        self._next = 0

    def fresh(self, prefix: str = "_v") -> type_link_old.TVar:
        idx = self._next
        self._next += 1
        return type_link_old.TVar(f"{prefix}{idx}")


def _validate_no_dup_records(
    term: type_link_old.TypeTerm,
    make_error: Callable[[str], Exception],
) -> None:
    """Validate that no TRecord nested inside term contains duplicate field names."""
    if isinstance(term, type_link_old.TVar):
        return
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _validate_no_dup_records(arg, make_error)
        return
    if isinstance(term, type_link_old.TFun):
        _validate_no_dup_records(term.param, make_error)
        _validate_no_dup_records(term.ret, make_error)
        return
    if isinstance(term, type_link_old.TRecord):
        seen: set[str] = set()
        for fname, ftype in term.fields:
            if fname in seen:
                raise make_error(f"Duplicate record field '{fname}'")
            seen.add(fname)
            _validate_no_dup_records(ftype, make_error)
        return
    assert isinstance(term, type_link_old.TProj)
    _validate_no_dup_records(term.target, make_error)


def _ftv(term: type_link_old.TypeTerm) -> set[str]:
    """Return free type variable names in a TypeTerm."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        res: set[str] = set()
        for arg in term.args:
            res |= _ftv(arg)
        return res
    if isinstance(term, type_link_old.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link_old.TRecord):
        res = set()
        for _, ftype in term.fields:
            res |= _ftv(ftype)
        return res
    assert isinstance(term, type_link_old.TProj)
    return _ftv(term.target)


def _ftv_scheme(scheme: type_link_old.Scheme) -> set[str]:
    """Return free type variable names in a Scheme."""
    vars_all = _ftv(scheme.body)
    for c in scheme.constraints:
        vars_all |= _ftv(c.target)
    return vars_all - set(scheme.quantified)


def _ftv_env(env: dict[str, type_link_old.Scheme]) -> set[str]:
    """Return free type variable names across an environment mapping."""
    res: set[str] = set()
    for scheme in env.values():
        res |= _ftv_scheme(scheme)
    return res


def _apply_subst(subst: dict[str, type_link_old.TypeTerm], term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Apply a variable-to-term substitution homomorphically over a TypeTerm."""
    if isinstance(term, type_link_old.TVar):
        bound = subst.get(term.name)
        if bound is not None and bound != term:
            return _apply_subst(subst, bound)
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_apply_subst(subst, a) for a in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_apply_subst(subst, term.param), _apply_subst(subst, term.ret))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(tuple((k, _apply_subst(subst, v)) for k, v in term.fields))
    assert isinstance(term, type_link_old.TProj)
    return type_link_old.TProj(_apply_subst(subst, term.target), term.trait_name, term.assoc_name)


def _match_pattern(
    pattern: type_link_old.TypeTerm,
    concrete: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
) -> bool:
    """One-way pattern match pattern against concrete, updating subst on success."""
    if isinstance(pattern, type_link_old.TVar):
        existing = subst.get(pattern.name)
        if existing is not None:
            return existing == concrete
        subst[pattern.name] = concrete
        return True
    if isinstance(pattern, type_link_old.TCon) and isinstance(concrete, type_link_old.TCon):
        if pattern.name != concrete.name or len(pattern.args) != len(concrete.args):
            return False
        return all(_match_pattern(p, c, subst) for p, c in zip(pattern.args, concrete.args))
    if isinstance(pattern, type_link_old.TFun) and isinstance(concrete, type_link_old.TFun):
        return _match_pattern(pattern.param, concrete.param, subst) and _match_pattern(
            pattern.ret, concrete.ret, subst
        )
    if isinstance(pattern, type_link_old.TRecord) and isinstance(concrete, type_link_old.TRecord):
        p_sorted = sorted(pattern.fields, key=lambda kv: kv[0])
        c_sorted = sorted(concrete.fields, key=lambda kv: kv[0])
        if [k for k, _ in p_sorted] != [k for k, _ in c_sorted]:
            return False
        return all(_match_pattern(pt, ct, subst) for (_, pt), (_, ct) in zip(p_sorted, c_sorted))
    if isinstance(pattern, type_link_old.TProj) and isinstance(concrete, type_link_old.TProj):
        return (
            pattern.trait_name == concrete.trait_name
            and pattern.assoc_name == concrete.assoc_name
            and _match_pattern(pattern.target, concrete.target, subst)
        )
    return False


def _normalize_proj(
    term: type_link_old.TypeTerm,
    visible_impls: Sequence[type_link_old.TraitImpl],
    seen: frozenset[tuple[type_link_old.TypeTerm, str, str]] = frozenset(),
) -> type_link_old.TypeTerm:
    """Normalize associated type projections and sort record fields canonically."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_normalize_proj(a, visible_impls, seen) for a in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _normalize_proj(term.param, visible_impls, seen),
            _normalize_proj(term.ret, visible_impls, seen),
        )
    if isinstance(term, type_link_old.TRecord):
        norm_fields = tuple(
            sorted(
                ((k, _normalize_proj(v, visible_impls, seen)) for k, v in term.fields),
                key=lambda kv: kv[0],
            )
        )
        return type_link_old.TRecord(norm_fields)
    assert isinstance(term, type_link_old.TProj)
    norm_target = _normalize_proj(term.target, visible_impls, seen)
    key = (norm_target, term.trait_name, term.assoc_name)
    if key in seen:
        return type_link_old.TProj(norm_target, term.trait_name, term.assoc_name)
    for impl in visible_impls:
        if impl.trait_name != term.trait_name:
            continue
        match_subst: dict[str, type_link_old.TypeTerm] = {}
        if _match_pattern(impl.head, norm_target, match_subst):
            for assoc_name, bound_ty in impl.assoc_bindings:
                if assoc_name == term.assoc_name:
                    substituted = _apply_subst(match_subst, bound_ty)
                    return _normalize_proj(substituted, visible_impls, seen | {key})
    return type_link_old.TProj(norm_target, term.trait_name, term.assoc_name)


def _try_unify(
    t1: type_link_old.TypeTerm,
    t2: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
    visible_impls: Sequence[type_link_old.TraitImpl],
) -> bool:
    """Attempt structural unification with occurs check, mutating subst on success."""
    u1 = _normalize_proj(_apply_subst(subst, t1), visible_impls)
    u2 = _normalize_proj(_apply_subst(subst, t2), visible_impls)
    if u1 == u2:
        return True
    if isinstance(u1, type_link_old.TVar):
        if u1.name in _ftv(u2):
            return False
        subst[u1.name] = u2
        return True
    if isinstance(u2, type_link_old.TVar):
        if u2.name in _ftv(u1):
            return False
        subst[u2.name] = u1
        return True
    if isinstance(u1, type_link_old.TCon) and isinstance(u2, type_link_old.TCon):
        if u1.name != u2.name or len(u1.args) != len(u2.args):
            return False
        return all(_try_unify(a1, a2, subst, visible_impls) for a1, a2 in zip(u1.args, u2.args))
    if isinstance(u1, type_link_old.TFun) and isinstance(u2, type_link_old.TFun):
        return _try_unify(u1.param, u2.param, subst, visible_impls) and _try_unify(
            u1.ret, u2.ret, subst, visible_impls
        )
    if isinstance(u1, type_link_old.TRecord) and isinstance(u2, type_link_old.TRecord):
        if [k for k, _ in u1.fields] != [k for k, _ in u2.fields]:
            return False
        return all(_try_unify(v1, v2, subst, visible_impls) for (_, v1), (_, v2) in zip(u1.fields, u2.fields))
    if isinstance(u1, type_link_old.TProj) and isinstance(u2, type_link_old.TProj):
        return (
            u1.trait_name == u2.trait_name
            and u1.assoc_name == u2.assoc_name
            and _try_unify(u1.target, u2.target, subst, visible_impls)
        )
    return False


def _unify_or_raise(
    t1: type_link_old.TypeTerm,
    t2: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
    visible_impls: Sequence[type_link_old.TraitImpl],
    module_id: str,
    binding_name: str,
) -> None:
    """Unify two TypeTerms or raise TypeCheckError."""
    if not _try_unify(t1, t2, subst, visible_impls):
        raise type_link_old.TypeCheckError(
            f"Cannot unify {t1} with {t2} in binding '{binding_name}'",
            module_id,
            binding_name,
        )


def _freshen_term(term: type_link_old.TypeTerm, prefix: str, mapping: dict[str, type_link_old.TVar]) -> type_link_old.TypeTerm:
    """Rename all type variables in term with a deterministic prefix."""
    if isinstance(term, type_link_old.TVar):
        renamed = mapping.get(term.name)
        if renamed is None:
            renamed = type_link_old.TVar(f"{prefix}{len(mapping)}")
            mapping[term.name] = renamed
        return renamed
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_freshen_term(a, prefix, mapping) for a in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _freshen_term(term.param, prefix, mapping),
            _freshen_term(term.ret, prefix, mapping),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(tuple((k, _freshen_term(v, prefix, mapping)) for k, v in term.fields))
    assert isinstance(term, type_link_old.TProj)
    return type_link_old.TProj(
        _freshen_term(term.target, prefix, mapping),
        term.trait_name,
        term.assoc_name,
    )


def _canonical_term_key(term: type_link_old.TypeTerm) -> tuple[object, ...]:
    """Produce a comparable structural sort key for canonicalizing constraint order."""
    if isinstance(term, type_link_old.TVar):
        return ("TVar", term.name)
    if isinstance(term, type_link_old.TCon):
        return ("TCon", term.name, tuple(_canonical_term_key(a) for a in term.args))
    if isinstance(term, type_link_old.TFun):
        return ("TFun", _canonical_term_key(term.param), _canonical_term_key(term.ret))
    if isinstance(term, type_link_old.TRecord):
        return ("TRecord", tuple((k, _canonical_term_key(v)) for k, v in term.fields))
    assert isinstance(term, type_link_old.TProj)
    return ("TProj", _canonical_term_key(term.target), term.trait_name, term.assoc_name)


def _collect_preorder_vars(
    term: type_link_old.TypeTerm,
    quantified_set: set[str],
    mapping: dict[str, str],
) -> None:
    """Assign canonical t0, t1, ... names to quantified variables in pre-order."""
    if isinstance(term, type_link_old.TVar):
        if term.name in quantified_set and term.name not in mapping:
            mapping[term.name] = f"t{len(mapping)}"
        return
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _collect_preorder_vars(arg, quantified_set, mapping)
        return
    if isinstance(term, type_link_old.TFun):
        _collect_preorder_vars(term.param, quantified_set, mapping)
        _collect_preorder_vars(term.ret, quantified_set, mapping)
        return
    if isinstance(term, type_link_old.TRecord):
        for _, ftype in term.fields:
            _collect_preorder_vars(ftype, quantified_set, mapping)
        return
    assert isinstance(term, type_link_old.TProj)
    _collect_preorder_vars(term.target, quantified_set, mapping)


def _canonical_record_sort(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Recursively sort TRecord fields by field name."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_canonical_record_sort(a) for a in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_canonical_record_sort(term.param), _canonical_record_sort(term.ret))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(sorted(((k, _canonical_record_sort(v)) for k, v in term.fields), key=lambda kv: kv[0]))
        )
    assert isinstance(term, type_link_old.TProj)
    return type_link_old.TProj(_canonical_record_sort(term.target), term.trait_name, term.assoc_name)


def _transitive_supertraits(trait_name: str, visible_traits: dict[str, type_link_old.TraitDef]) -> set[str]:
    """Return all transitive supertrait names of trait_name."""
    result: set[str] = set()
    stack = list(visible_traits[trait_name].supertraits)
    while stack:
        sup = stack.pop()
        if sup not in result:
            result.add(sup)
            stack.extend(visible_traits[sup].supertraits)
    return result


def _subsumption_reduce(
    constraints: Sequence[type_link_old.TraitConstraint],
    visible_traits: dict[str, type_link_old.TraitDef],
) -> tuple[type_link_old.TraitConstraint, ...]:
    """Deduplicate constraints and drop supertrait-subsumed bounds on the same target."""
    unique: list[type_link_old.TraitConstraint] = []
    seen: set[type_link_old.TraitConstraint] = set()
    for c in constraints:
        norm_c = type_link_old.TraitConstraint(c.trait_name, _canonical_record_sort(c.target))
        if norm_c not in seen:
            seen.add(norm_c)
            unique.append(norm_c)
    kept: list[type_link_old.TraitConstraint] = []
    for c in unique:
        subsumed = False
        for other in unique:
            if other.target == c.target and other.trait_name != c.trait_name:
                if c.trait_name in _transitive_supertraits(other.trait_name, visible_traits):
                    subsumed = True
                    break
        if not subsumed:
            kept.append(c)
    kept.sort(key=lambda c: (c.trait_name, _canonical_term_key(c.target)))
    return tuple(kept)


def _alpha_normalize_scheme(
    quantified_set: set[str],
    body: type_link_old.TypeTerm,
    constraints: Sequence[type_link_old.TraitConstraint],
    visible_traits: dict[str, type_link_old.TraitDef],
) -> type_link_old.Scheme:
    """Canonicalize record fields, constraints, and quantified variable names."""
    canon_body = _canonical_record_sort(body)
    canon_constraints = _subsumption_reduce(constraints, visible_traits)
    mapping: dict[str, str] = {}
    _collect_preorder_vars(canon_body, quantified_set, mapping)
    subst: dict[str, type_link_old.TypeTerm] = {old: type_link_old.TVar(new) for old, new in mapping.items()}
    norm_body = _apply_subst(subst, canon_body)
    norm_constraints = tuple(
        sorted(
            (type_link_old.TraitConstraint(c.trait_name, _apply_subst(subst, c.target)) for c in canon_constraints),
            key=lambda c: (c.trait_name, _canonical_term_key(c.target)),
        )
    )
    return type_link_old.Scheme(
        quantified=tuple(mapping.values()),
        body=norm_body,
        constraints=norm_constraints,
    )


def _alpha_normalize_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Alpha-normalize all variables in a standalone TypeTerm."""
    canon = _canonical_record_sort(term)
    mapping: dict[str, str] = {}
    _collect_preorder_vars(canon, _ftv(canon), mapping)
    subst: dict[str, type_link_old.TypeTerm] = {old: type_link_old.TVar(new) for old, new in mapping.items()}
    return _apply_subst(subst, canon)


def _is_syntactic_value(expr: type_link_old.Expr) -> bool:
    """Return whether expr qualifies as a non-expansive syntactic value."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_syntactic_value(fexpr) for _, fexpr in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_local_binding_deps(
    expr: type_link_old.Expr,
    bound: frozenset[str],
    module_bindings: set[str],
    out: list[str],
) -> None:
    """Collect unqualified free variable references targeting bindings in the same module."""
    if isinstance(expr, type_link_old.Var):
        if "." not in expr.name and expr.name not in bound and expr.name in module_bindings:
            if expr.name not in out:
                out.append(expr.name)
        return
    if isinstance(expr, type_link_old.Lit):
        return
    if isinstance(expr, type_link_old.Lam):
        _free_local_binding_deps(expr.body, bound | {expr.param}, module_bindings, out)
        return
    if isinstance(expr, type_link_old.App):
        _free_local_binding_deps(expr.func, bound, module_bindings, out)
        _free_local_binding_deps(expr.arg, bound, module_bindings, out)
        return
    if isinstance(expr, type_link_old.Let):
        _free_local_binding_deps(expr.value, bound, module_bindings, out)
        _free_local_binding_deps(expr.body, bound | {expr.name}, module_bindings, out)
        return
    if isinstance(expr, type_link_old.Record):
        for _, fexpr in expr.fields:
            _free_local_binding_deps(fexpr, bound, module_bindings, out)
        return
    if isinstance(expr, type_link_old.FieldAccess):
        _free_local_binding_deps(expr.target, bound, module_bindings, out)
        return
    assert isinstance(expr, type_link_old.TraitMethodCall)
    _free_local_binding_deps(expr.receiver, bound, module_bindings, out)
    for arg in expr.args:
        _free_local_binding_deps(arg, bound, module_bindings, out)


def _tarjan_sccs(bindings: Sequence[type_link_old.BindingDef]) -> list[list[type_link_old.BindingDef]]:
    """Partition module bindings into dependency-first strongly connected components."""
    binding_map = {b.name: b for b in bindings}
    binding_names = set(binding_map.keys())
    deps: dict[str, list[str]] = {}
    for b in bindings:
        d: list[str] = []
        _free_local_binding_deps(b.expr, frozenset(), binding_names, d)
        deps[b.name] = d

    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[type_link_old.BindingDef]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in deps[node]:
            if nxt not in indices:
                strongconnect(nxt)
                lowlink[node] = min(lowlink[node], lowlink[nxt])
            elif nxt in on_stack:
                lowlink[node] = min(lowlink[node], indices[nxt])
        if lowlink[node] == indices[node]:
            comp: list[type_link_old.BindingDef] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(binding_map[w])
                if w == node:
                    break
            sccs.append(comp)

    for b in bindings:
        if b.name not in indices:
            strongconnect(b.name)
    return sccs


def _find_cycle(modules: dict[str, type_link_old.ModuleDef]) -> tuple[str, ...] | None:
    """Return a directed dependency cycle tuple if one exists, else None."""
    state: dict[str, int] = {}
    path: list[str] = []

    def dfs(mod_id: str) -> tuple[str, ...] | None:
        state[mod_id] = 1
        path.append(mod_id)
        for imp in modules[mod_id].imports:
            imp_state = state.get(imp, 0)
            if imp_state == 1:
                idx = path.index(imp)
                return tuple(path[idx:] + [imp])
            if imp_state == 0:
                found = dfs(imp)
                if found is not None:
                    return found
        path.pop()
        state[mod_id] = 2
        return None

    for mod_id in sorted(modules.keys()):
        if state.get(mod_id, 0) == 0:
            found = dfs(mod_id)
            if found is not None:
                return found
    return None


def _topological_order(modules: dict[str, type_link_old.ModuleDef]) -> list[str]:
    """Return deterministic dependency-first topological order of registered modules."""
    in_degree: dict[str, int] = {}
    dependents: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        unique_imps = set(mod.imports)
        in_degree[mid] = len(unique_imps)
        for imp in unique_imps:
            dependents[imp].append(mid)
    heap = [mid for mid, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)
    order: list[str] = []
    while heap:
        cur = heapq.heappop(heap)
        order.append(cur)
        for dep in dependents[cur]:
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                heapq.heappush(heap, dep)
    return order


def _collect_reverse_dependents(
    root_ids: Iterable[str],
    modules: dict[str, type_link_old.ModuleDef],
) -> set[str]:
    """Return root_ids together with all modules that transitively import them."""
    reverse: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        for imp in mod.imports:
            reverse[imp].append(mid)
    visited: set[str] = set(root_ids)
    stack = list(root_ids)
    while stack:
        cur = stack.pop()
        for dep in reverse[cur]:
            if dep not in visited:
                visited.add(dep)
                stack.append(dep)
    return visited


def _canonical_trait_def(trait: type_link_old.TraitDef) -> tuple[object, ...]:
    """Canonical structural tuple representing a TraitDef for digest comparison."""
    methods = tuple(
        sorted(
            (
                m.name,
                tuple(_canonical_record_sort(p) for p in m.params),
                _canonical_record_sort(m.ret),
            )
            for m in trait.methods
        )
    )
    return (
        trait.name,
        trait.type_param,
        tuple(sorted(trait.supertraits)),
        methods,
        tuple(sorted(trait.assoc_types)),
    )


def _canonical_trait_impl(impl: type_link_old.TraitImpl) -> tuple[object, ...]:
    """Canonical structural tuple representing a TraitImpl for digest comparison."""
    norm_head = _alpha_normalize_term(impl.head)
    bounds = tuple(
        sorted(
            ((b.trait_name, _canonical_record_sort(b.target)) for b in impl.bounds),
            key=lambda kv: (kv[0], _canonical_term_key(kv[1])),
        )
    )
    assocs = tuple(sorted((k, _canonical_record_sort(v)) for k, v in impl.assoc_bindings))
    return (impl.trait_name, norm_head, bounds, assocs)


def _build_exported_digest(
    module: type_link_old.ModuleDef,
    exported_schemes: dict[str, type_link_old.Scheme],
) -> tuple[object, ...]:
    """Build canonical exported signature digest for early-cutoff comparison."""
    bindings_part = tuple(sorted(exported_schemes.items(), key=lambda kv: kv[0]))
    type_decls_part = tuple(sorted(module.type_decls))
    traits_part = tuple(sorted((_canonical_trait_def(t) for t in module.traits), key=lambda t: str(t[0])))
    impls_part = tuple(sorted((_canonical_trait_impl(i) for i in module.impls), key=repr))
    return (bindings_part, type_decls_part, traits_part, impls_part)


def _transitive_impls(
    module: type_link_old.ModuleDef,
    modules: dict[str, type_link_old.ModuleDef],
) -> list[type_link_old.TraitImpl]:
    """Collect visible TraitImpls across module's transitive import closure plus local impls."""
    visited: set[str] = set()
    ordered_mods: list[type_link_old.ModuleDef] = []

    def visit(mod_id: str) -> None:
        if mod_id in visited:
            return
        visited.add(mod_id)
        mod = modules[mod_id]
        for imp in mod.imports:
            visit(imp)
        ordered_mods.append(mod)

    visit(module.module_id)
    impls: list[type_link_old.TraitImpl] = []
    for mod in ordered_mods:
        impls.extend(mod.impls)
    return impls


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = system

    def __init__(self) -> None:
        self._modules: dict[str, type_link_old.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _ModuleSnapshot] = {}
        self._directly_dirty: set[str] = set()
        self._reg_ids: dict[str, int] = {}
        self._next_reg_id: int = 1

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link_old.DuplicateModuleError(
                f"Module '{module.module_id}' is already registered",
                module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                f"Module '{module.module_id}' cannot import itself",
                (module.module_id, module.module_id),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link_old.MissingImportError(
                    f"Module '{module.module_id}' declares unregistered import '{imp}'",
                    module.module_id,
                    imp,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._recheck_counts[module.module_id] = 0
        self._directly_dirty.add(module.module_id)
        self._reg_ids[module.module_id] = self._next_reg_id
        self._next_reg_id += 1

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                f"Module '{module.module_id}' is not registered",
                module.module_id,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link_old.MissingImportError(
                    f"Module '{module.module_id}' declares unregistered import '{imp}'",
                    module.module_id,
                    imp,
                )
        staged_modules = dict(self._modules)
        staged_modules[module.module_id] = module
        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                f"Updating '{module.module_id}' introduces dependency cycle: {' -> '.join(cycle)}",
                cycle,
            )
        self._modules = staged_modules
        self._directly_dirty.add(module.module_id)
        for dep_id in _collect_reverse_dependents([module.module_id], self._modules):
            self._checked[dep_id] = False

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                f"Module '{module_id}' is not registered",
                module_id,
            )
        for other_id in sorted(self._modules.keys()):
            if other_id != module_id and module_id in self._modules[other_id].imports:
                raise type_link_old.MissingImportError(
                    f"Cannot remove '{module_id}'; still imported by '{other_id}'",
                    other_id,
                    module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._recheck_counts[module_id]
        self._snapshots.pop(module_id, None)
        self._directly_dirty.discard(module_id)
        self._reg_ids.pop(module_id, None)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_dirty = set(self._directly_dirty)
        staged_reg_ids = dict(self._reg_ids)
        next_reg_id = self._next_reg_id

        for rem_id in removals:
            if rem_id not in staged_modules:
                raise type_link_old.UnknownModuleError(
                    f"Module '{rem_id}' is not registered",
                    rem_id,
                )
            del staged_modules[rem_id]
            del staged_checked[rem_id]
            del staged_counts[rem_id]
            staged_snapshots.pop(rem_id, None)
            staged_dirty.discard(rem_id)
            staged_reg_ids.pop(rem_id, None)

        updated_roots: list[str] = []
        for mod in upserts:
            mid = mod.module_id
            if mid in staged_modules:
                staged_modules[mid] = mod
            else:
                staged_modules[mid] = mod
                staged_counts[mid] = 0
                staged_reg_ids[mid] = next_reg_id
                next_reg_id += 1
            staged_checked[mid] = False
            staged_dirty.add(mid)
            updated_roots.append(mid)

        for mid in sorted(staged_modules.keys()):
            for imp in staged_modules[mid].imports:
                if imp not in staged_modules:
                    raise type_link_old.MissingImportError(
                        f"Module '{mid}' declares unregistered import '{imp}'",
                        mid,
                        imp,
                    )

        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                f"Batch introduces dependency cycle: {' -> '.join(cycle)}",
                cycle,
            )

        for dep_id in _collect_reverse_dependents(updated_roots, staged_modules):
            staged_checked[dep_id] = False

        report = self._run_check_staged(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_dirty,
            staged_reg_ids,
        )
        self._modules = staged_modules
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._directly_dirty = staged_dirty
        self._reg_ids = staged_reg_ids
        self._next_reg_id = next_reg_id
        return report

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_dirty = set(self._directly_dirty)
        staged_reg_ids = dict(self._reg_ids)
        report = self._run_check_staged(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_dirty,
            staged_reg_ids,
        )
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._directly_dirty = staged_dirty
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                f"Module '{module_id}' is not registered",
                module_id,
            )
        if not self._checked[module_id]:
            raise type_link_old.TypeCheckError(
                f"Module '{module_id}' has not been checked",
                module_id,
                binding_name,
            )
        schemes = self._snapshots[module_id].exported_schemes
        if binding_name not in schemes:
            raise type_link_old.TypeCheckError(
                f"Binding '{binding_name}' not found in module '{module_id}'",
                module_id,
                binding_name,
            )
        return schemes[binding_name]

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                f"Module '{module_id}' is not registered",
                module_id,
            )
        _validate_no_dup_records(
            target_type,
            lambda msg: type_link_old.TraitCoherenceError(msg, module_id, trait_name),
        )
        visible_traits = self._collect_visible_traits(self._modules[module_id], self._modules)
        if trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id,
                trait_name,
            )
        visible_impls = _transitive_impls(self._modules[module_id], self._modules)
        matches: list[type_link_old.TraitImpl] = []
        for impl in visible_impls:
            if impl.trait_name != trait_name:
                continue
            freshened = _freshen_term(impl.head, "__resolve_", {})
            if _try_unify(freshened, target_type, {}, visible_impls):
                matches.append(impl)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                f"Expected unique impl of '{trait_name}' for {target_type} in '{module_id}', found {len(matches)}",
                module_id,
                trait_name,
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(self._modules.keys())

    @override
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked.get(module_id, False)

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts.get(module_id, 0)

    def _collect_visible_traits(
        self,
        module: type_link_old.ModuleDef,
        modules: dict[str, type_link_old.ModuleDef],
    ) -> dict[str, type_link_old.TraitDef]:
        """Collect TraitDefs declared locally or in direct imports."""
        visible: dict[str, type_link_old.TraitDef] = {}
        for imp in module.imports:
            for trait in modules[imp].traits:
                visible[trait.name] = trait
        for trait in module.traits:
            visible[trait.name] = trait
        return visible

    def _run_check_staged(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        checked: dict[str, bool],
        counts: dict[str, int],
        snapshots: dict[str, _ModuleSnapshot],
        dirty: set[str],
        reg_ids: dict[str, int],
    ) -> type_link_old.WorkspaceReport:
        """Execute incremental topological verification over staged state dictionaries."""
        order = _topological_order(modules)
        checked_list: list[str] = []
        skipped_list: list[str] = []

        for mid in order:
            mod = modules[mid]
            if checked[mid]:
                skipped_list.append(mid)
                continue

            visible_impls = _transitive_impls(mod, modules)
            trait_closure_digest = tuple(sorted((_canonical_trait_impl(i) for i in visible_impls), key=repr))
            prior_snap = snapshots.get(mid)
            can_skip = (
                mid not in dirty
                and prior_snap is not None
                and prior_snap.module_def == mod
                and prior_snap.trait_closure_digest == trait_closure_digest
                and all(
                    snapshots[imp].exported_digest == prior_snap.dep_digests.get(imp)
                    and reg_ids[imp] == prior_snap.dep_reg_ids.get(imp)
                    for imp in mod.imports
                )
            )
            if can_skip:
                checked[mid] = True
                skipped_list.append(mid)
                continue

            exported_schemes = self._verify_module(mod, modules, snapshots, visible_impls)
            exported_digest = _build_exported_digest(mod, exported_schemes)
            snapshots[mid] = _ModuleSnapshot(
                module_def=mod,
                exported_schemes=exported_schemes,
                exported_digest=exported_digest,
                dep_digests={imp: snapshots[imp].exported_digest for imp in mod.imports},
                dep_reg_ids={imp: reg_ids[imp] for imp in mod.imports},
                trait_closure_digest=trait_closure_digest,
            )
            checked[mid] = True
            counts[mid] += 1
            dirty.discard(mid)
            checked_list.append(mid)

        total_bindings = sum(len(snapshots[mid].exported_schemes) for mid in order)
        return type_link_old.WorkspaceReport(
            checked_modules=tuple(checked_list),
            skipped_modules=tuple(skipped_list),
            total_bindings=total_bindings,
        )

    def _verify_module(
        self,
        module: type_link_old.ModuleDef,
        modules: dict[str, type_link_old.ModuleDef],
        snapshots: dict[str, _ModuleSnapshot],
        visible_impls: list[type_link_old.TraitImpl],
    ) -> dict[str, type_link_old.Scheme]:
        """Verify trait coherence and infer alpha-normalized binding schemes for module."""
        mid = module.module_id
        visible_traits: dict[str, type_link_old.TraitDef] = {}
        for imp in module.imports:
            for trait in modules[imp].traits:
                visible_traits[trait.name] = trait

        local_trait_names: set[str] = set()
        for trait in module.traits:
            if trait.name in local_trait_names or trait.name in visible_traits:
                raise type_link_old.TraitCoherenceError(
                    f"Duplicate trait '{trait.name}' in module '{mid}'",
                    mid,
                    trait.name,
                )
            local_trait_names.add(trait.name)
            visible_traits[trait.name] = trait

        self._check_trait_defs(module, visible_traits)
        self._check_trait_impls(module, local_trait_names, visible_traits, visible_impls)

        imported_schemes: dict[str, dict[str, type_link_old.Scheme]] = {
            imp: snapshots[imp].exported_schemes for imp in module.imports
        }
        return self._check_module_bindings(
            module,
            imported_schemes,
            visible_traits,
            visible_impls,
        )

    def _check_trait_defs(
        self,
        module: type_link_old.ModuleDef,
        visible_traits: dict[str, type_link_old.TraitDef],
    ) -> None:
        """Validate trait method/associated-type uniqueness, record fields, and supertrait acyclicity."""
        mid = module.module_id
        for trait in module.traits:
            seen_methods: set[str] = set()
            for method in trait.methods:
                if method.name in seen_methods:
                    raise type_link_old.TraitCoherenceError(
                        f"Duplicate method '{method.name}' on trait '{trait.name}'",
                        mid,
                        trait.name,
                    )
                seen_methods.add(method.name)
                for param_ty in method.params:
                    _validate_no_dup_records(
                        param_ty,
                        lambda msg, tname=trait.name: type_link_old.TraitCoherenceError(msg, mid, tname),
                    )
                _validate_no_dup_records(
                    method.ret,
                    lambda msg, tname=trait.name: type_link_old.TraitCoherenceError(msg, mid, tname),
                )

            seen_assocs: set[str] = set()
            for assoc in trait.assoc_types:
                if assoc in seen_assocs:
                    raise type_link_old.TraitCoherenceError(
                        f"Duplicate associated type '{assoc}' on trait '{trait.name}'",
                        mid,
                        trait.name,
                    )
                seen_assocs.add(assoc)

            for sup in trait.supertraits:
                if sup not in visible_traits:
                    raise type_link_old.TraitCoherenceError(
                        f"Unknown supertrait '{sup}' on trait '{trait.name}'",
                        mid,
                        trait.name,
                    )

        state: dict[str, int] = {}

        def visit_trait(tname: str) -> None:
            state[tname] = 1
            for sup in visible_traits[tname].supertraits:
                s = state.get(sup, 0)
                if s == 1:
                    raise type_link_old.TraitCoherenceError(
                        f"Supertrait cycle involving '{sup}'",
                        mid,
                        sup,
                    )
                if s == 0:
                    visit_trait(sup)
            state[tname] = 2

        for tname in visible_traits:
            if state.get(tname, 0) == 0:
                visit_trait(tname)

    def _check_trait_impls(
        self,
        module: type_link_old.ModuleDef,
        local_trait_names: set[str],
        visible_traits: dict[str, type_link_old.TraitDef],
        visible_impls: list[type_link_old.TraitImpl],
    ) -> None:
        """Validate orphan rules, record fields, head overlap, and supertrait entailment."""
        mid = module.module_id
        local_type_decls = set(module.type_decls)

        for impl in module.impls:
            if impl.trait_name not in visible_traits:
                raise type_link_old.TraitCoherenceError(
                    f"Impl references unknown or non-visible trait '{impl.trait_name}'",
                    mid,
                    impl.trait_name,
                )
            _validate_no_dup_records(
                impl.head,
                lambda msg, tname=impl.trait_name: type_link_old.TraitCoherenceError(msg, mid, tname),
            )
            for bound in impl.bounds:
                if bound.trait_name not in visible_traits:
                    raise type_link_old.TraitCoherenceError(
                        f"Impl bound references unknown or non-visible trait '{bound.trait_name}'",
                        mid,
                        bound.trait_name,
                    )
                _validate_no_dup_records(
                    bound.target,
                    lambda msg, tname=impl.trait_name: type_link_old.TraitCoherenceError(msg, mid, tname),
                )
            for _, assoc_ty in impl.assoc_bindings:
                _validate_no_dup_records(
                    assoc_ty,
                    lambda msg, tname=impl.trait_name: type_link_old.TraitCoherenceError(msg, mid, tname),
                )

            is_local_trait = impl.trait_name in local_trait_names
            is_local_head = isinstance(impl.head, type_link_old.TCon) and impl.head.name in local_type_decls
            if not (is_local_trait or is_local_head):
                raise type_link_old.TraitCoherenceError(
                    f"Orphan impl of '{impl.trait_name}' for {impl.head} in module '{mid}'",
                    mid,
                    impl.trait_name,
                )

        for i in range(len(visible_impls)):
            impl_a = visible_impls[i]
            for j in range(i + 1, len(visible_impls)):
                impl_b = visible_impls[j]
                if impl_a.trait_name != impl_b.trait_name:
                    continue
                head_a = _freshen_term(impl_a.head, "__ov_a_", {})
                head_b = _freshen_term(impl_b.head, "__ov_b_", {})
                if _try_unify(head_a, head_b, {}, visible_impls):
                    raise type_link_old.TraitCoherenceError(
                        f"Overlapping trait impls for '{impl_a.trait_name}': {impl_a.head} and {impl_b.head}",
                        mid,
                        impl_a.trait_name,
                    )

        for impl in module.impls:
            trait_def = visible_traits[impl.trait_name]
            for sup in trait_def.supertraits:
                matched_super: type_link_old.TraitImpl | None = None
                matched_subst: dict[str, type_link_old.TypeTerm] = {}
                for cand in visible_impls:
                    if cand.trait_name != sup:
                        continue
                    candidate_subst: dict[str, type_link_old.TypeTerm] = {}
                    if _match_pattern(cand.head, impl.head, candidate_subst):
                        matched_super = cand
                        matched_subst = candidate_subst
                        break
                if matched_super is None:
                    raise type_link_old.TraitCoherenceError(
                        f"Missing supertrait impl '{sup}' for '{impl.trait_name}' head {impl.head}",
                        mid,
                        impl.trait_name,
                    )
                for req_bound in matched_super.bounds:
                    req = type_link_old.TraitConstraint(
                        req_bound.trait_name,
                        _normalize_proj(_apply_subst(matched_subst, req_bound.target), visible_impls),
                    )
                    if not self._discharge_constraint(
                        req,
                        impl.bounds,
                        visible_traits,
                        visible_impls,
                        mid,
                        0,
                        frozenset(),
                        None,
                    ):
                        raise type_link_old.TraitCoherenceError(
                            f"Impl '{impl.trait_name}' fails to entail supertrait bound {req}",
                            mid,
                            impl.trait_name,
                        )

    def _discharge_constraint(
        self,
        c: type_link_old.TraitConstraint,
        assumed: tuple[type_link_old.TraitConstraint, ...],
        visible_traits: dict[str, type_link_old.TraitDef],
        visible_impls: Sequence[type_link_old.TraitImpl],
        module_id: str,
        depth: int,
        seen: frozenset[type_link_old.TraitConstraint],
        out: list[type_link_old.TraitConstraint] | None,
    ) -> bool:
        """Recursively discharge a trait constraint against assumed bounds and visible impls."""
        norm_target = _normalize_proj(c.target, visible_impls)
        norm_c = type_link_old.TraitConstraint(c.trait_name, norm_target)
        if depth > 32 or norm_c in seen:
            raise type_link_old.TraitCoherenceError(
                f"Cyclic or overly deep constraint discharge for {norm_c}",
                module_id,
                norm_c.trait_name,
            )
        for b in assumed:
            if b.target == norm_target and (
                b.trait_name == norm_c.trait_name
                or norm_c.trait_name in _transitive_supertraits(b.trait_name, visible_traits)
            ):
                return True
        for cand in visible_impls:
            if cand.trait_name != norm_c.trait_name:
                continue
            m_subst: dict[str, type_link_old.TypeTerm] = {}
            if _match_pattern(cand.head, norm_target, m_subst):
                return all(
                    self._discharge_constraint(
                        type_link_old.TraitConstraint(
                            cb.trait_name,
                            _normalize_proj(_apply_subst(m_subst, cb.target), visible_impls),
                        ),
                        assumed,
                        visible_traits,
                        visible_impls,
                        module_id,
                        depth + 1,
                        seen | {norm_c},
                        out,
                    )
                    for cb in cand.bounds
                )
        if out is None:
            return False
        if not _ftv(norm_target):
            raise type_link_old.TraitCoherenceError(
                f"No trait implementation of '{norm_c.trait_name}' for {norm_target}",
                module_id,
                norm_c.trait_name,
            )
        out.append(norm_c)
        return True

    def _check_module_bindings(
        self,
        module: type_link_old.ModuleDef,
        imported_schemes: dict[str, dict[str, type_link_old.Scheme]],
        visible_traits: dict[str, type_link_old.TraitDef],
        visible_impls: list[type_link_old.TraitImpl],
    ) -> dict[str, type_link_old.Scheme]:
        """Type-check module bindings in Tarjan SCC order and return exported alpha-normalized schemes."""
        mid = module.module_id
        sccs = _tarjan_sccs(module.bindings)
        counter = _FreshCounter()
        module_env: dict[str, type_link_old.Scheme] = {}

        for scc in sccs:
            subst: dict[str, type_link_old.TypeTerm] = {}
            scc_tvars: dict[str, type_link_old.TVar] = {}
            scc_env = dict(module_env)
            for b in scc:
                tv = counter.fresh()
                scc_tvars[b.name] = tv
                scc_env[b.name] = type_link_old.Scheme((), tv)

            raw_constraints: list[type_link_old.TraitConstraint] = []
            for b in scc:
                inferred_ty, b_cs = self._infer_expr(
                    b.expr,
                    scc_env,
                    subst,
                    counter,
                    module,
                    b.name,
                    imported_schemes,
                    visible_traits,
                    visible_impls,
                )
                _unify_or_raise(scc_tvars[b.name], inferred_ty, subst, visible_impls, mid, b.name)
                raw_constraints.extend(b_cs)

            final_types: dict[str, type_link_old.TypeTerm] = {
                b.name: _normalize_proj(_apply_subst(subst, scc_tvars[b.name]), visible_impls) for b in scc
            }
            norm_cs = [
                type_link_old.TraitConstraint(
                    c.trait_name,
                    _normalize_proj(_apply_subst(subst, c.target), visible_impls),
                )
                for c in raw_constraints
            ]
            reduced_cs = self._reduce_constraints(norm_cs, visible_traits, visible_impls, mid)

            env_ftv = _ftv_env(module_env)
            for b in scc:
                if not _is_syntactic_value(b.expr):
                    if _ftv(final_types[b.name]) - env_ftv:
                        raise type_link_old.TypeCheckError(
                            f"Value restriction: expansive binding '{b.name}' retains free type variables",
                            mid,
                            b.name,
                        )

            per_binding_ftv = {b.name: _ftv(final_types[b.name]) - env_ftv for b in scc}
            for c in reduced_cs:
                c_vars = _ftv(c.target) - env_ftv
                if not any(c_vars.issubset(b_ftv) for b_ftv in per_binding_ftv.values()):
                    raise type_link_old.TraitCoherenceError(
                        f"Ambiguous trait constraint {c} in binding SCC",
                        mid,
                        c.trait_name,
                    )

            for b in scc:
                q_vars = per_binding_ftv[b.name]
                b_cs = [c for c in reduced_cs if (_ftv(c.target) - env_ftv).issubset(q_vars)]
                module_env[b.name] = _alpha_normalize_scheme(q_vars, final_types[b.name], b_cs, visible_traits)

        return module_env

    def _reduce_constraints(
        self,
        constraints: Sequence[type_link_old.TraitConstraint],
        visible_traits: dict[str, type_link_old.TraitDef],
        visible_impls: Sequence[type_link_old.TraitImpl],
        module_id: str,
    ) -> tuple[type_link_old.TraitConstraint, ...]:
        """Discharge concrete constraints recursively and reduce remaining constraints."""
        out: list[type_link_old.TraitConstraint] = []
        for c in constraints:
            self._discharge_constraint(c, (), visible_traits, visible_impls, module_id, 0, frozenset(), out)
        return _subsumption_reduce(out, visible_traits)

    def _instantiate(
        self,
        scheme: type_link_old.Scheme,
        counter: _FreshCounter,
    ) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
        """Instantiate a polymorphic Scheme with fresh unification variables."""
        if not scheme.quantified:
            return scheme.body, list(scheme.constraints)
        subst: dict[str, type_link_old.TypeTerm] = {q: counter.fresh() for q in scheme.quantified}
        inst_body = _apply_subst(subst, scheme.body)
        inst_cs = [type_link_old.TraitConstraint(c.trait_name, _apply_subst(subst, c.target)) for c in scheme.constraints]
        return inst_body, inst_cs

    def _lookup_var(
        self,
        name: str,
        env: dict[str, type_link_old.Scheme],
        module: type_link_old.ModuleDef,
        binding_name: str,
        imported_schemes: dict[str, dict[str, type_link_old.Scheme]],
    ) -> type_link_old.Scheme:
        """Resolve a local, module-local, or imported binding reference."""
        mid = module.module_id
        if "." in name:
            imp_mod, imp_binding = name.split(".", 1)
            if imp_mod not in imported_schemes or imp_binding not in imported_schemes[imp_mod]:
                raise type_link_old.TypeCheckError(
                    f"Unresolved qualified variable '{name}'",
                    mid,
                    binding_name,
                )
            return imported_schemes[imp_mod][imp_binding]
        if name in env:
            return env[name]
        for imp in module.imports:
            if name in imported_schemes[imp]:
                return imported_schemes[imp][name]
        raise type_link_old.TypeCheckError(
            f"Unbound variable '{name}'",
            mid,
            binding_name,
        )

    def _infer_expr(
        self,
        expr: type_link_old.Expr,
        env: dict[str, type_link_old.Scheme],
        subst: dict[str, type_link_old.TypeTerm],
        counter: _FreshCounter,
        module: type_link_old.ModuleDef,
        binding_name: str,
        imported_schemes: dict[str, dict[str, type_link_old.Scheme]],
        visible_traits: dict[str, type_link_old.TraitDef],
        visible_impls: Sequence[type_link_old.TraitImpl],
    ) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
        """Infer a TypeTerm and constraint list for an expression."""
        mid = module.module_id
        if isinstance(expr, type_link_old.Var):
            scheme = self._lookup_var(expr.name, env, module, binding_name, imported_schemes)
            return self._instantiate(scheme, counter)

        if isinstance(expr, type_link_old.Lit):
            if expr.kind not in ("Int", "Bool", "Str"):
                raise type_link_old.TypeCheckError(
                    f"Unknown scalar literal kind '{expr.kind}'",
                    mid,
                    binding_name,
                )
            return type_link_old.TCon(expr.kind, ()), []

        if isinstance(expr, type_link_old.Lam):
            param_tv = counter.fresh()
            body_env = dict(env)
            body_env[expr.param] = type_link_old.Scheme((), param_tv)
            body_ty, body_cs = self._infer_expr(
                expr.body,
                body_env,
                subst,
                counter,
                module,
                binding_name,
                imported_schemes,
                visible_traits,
                visible_impls,
            )
            return type_link_old.TFun(param_tv, body_ty), body_cs

        if isinstance(expr, type_link_old.App):
            func_ty, func_cs = self._infer_expr(
                expr.func,
                env,
                subst,
                counter,
                module,
                binding_name,
                imported_schemes,
                visible_traits,
                visible_impls,
            )
            arg_ty, arg_cs = self._infer_expr(
                expr.arg,
                env,
                subst,
                counter,
                module,
                binding_name,
                imported_schemes,
                visible_traits,
                visible_impls,
            )
            ret_tv = counter.fresh()
            _unify_or_raise(func_ty, type_link_old.TFun(arg_ty, ret_tv), subst, visible_impls, mid, binding_name)
            return ret_tv, func_cs + arg_cs

        if isinstance(expr, type_link_old.Let):
            val_ty, val_cs = self._infer_expr(
                expr.value,
                env,
                subst,
                counter,
                module,
                binding_name,
                imported_schemes,
                visible_traits,
                visible_impls,
            )
            val_ty = _normalize_proj(_apply_subst(subst, val_ty), visible_impls)
            norm_val_cs = [
                type_link_old.TraitConstraint(
                    c.trait_name,
                    _normalize_proj(_apply_subst(subst, c.target), visible_impls),
                )
                for c in val_cs
            ]
            if _is_syntactic_value(expr.value):
                reduced_val_cs = self._reduce_constraints(norm_val_cs, visible_traits, visible_impls, mid)
                env_sub_ftv: set[str] = set()
                for s in env.values():
                    sub_s = type_link_old.Scheme(
                        s.quantified,
                        _apply_subst(subst, s.body),
                        tuple(
                            type_link_old.TraitConstraint(c.trait_name, _apply_subst(subst, c.target))
                            for c in s.constraints
                        ),
                    )
                    env_sub_ftv |= _ftv_scheme(sub_s)
                q_vars = _ftv(val_ty) - env_sub_ftv
                attached_cs: list[type_link_old.TraitConstraint] = []
                deferred_cs: list[type_link_old.TraitConstraint] = []
                for c in reduced_val_cs:
                    c_vars = _ftv(c.target) - env_sub_ftv
                    if not c_vars:
                        deferred_cs.append(c)
                    elif c_vars.issubset(q_vars):
                        attached_cs.append(c)
                    else:
                        raise type_link_old.TraitCoherenceError(
                            f"Ambiguous trait constraint {c} in let-binding '{expr.name}'",
                            mid,
                            c.trait_name,
                        )
                let_scheme = type_link_old.Scheme(tuple(sorted(q_vars)), val_ty, tuple(attached_cs))
            else:
                let_scheme = type_link_old.Scheme((), val_ty, ())
                deferred_cs = norm_val_cs

            body_env = dict(env)
            body_env[expr.name] = let_scheme
            body_ty, body_cs = self._infer_expr(
                expr.body,
                body_env,
                subst,
                counter,
                module,
                binding_name,
                imported_schemes,
                visible_traits,
                visible_impls,
            )
            return body_ty, deferred_cs + body_cs

        if isinstance(expr, type_link_old.Record):
            seen_fields: set[str] = set()
            inferred_fields: list[tuple[str, type_link_old.TypeTerm]] = []
            field_cs: list[type_link_old.TraitConstraint] = []
            for fname, fexpr in expr.fields:
                if fname in seen_fields:
                    raise type_link_old.TypeCheckError(
                        f"Duplicate record field '{fname}' in record literal",
                        mid,
                        binding_name,
                    )
                seen_fields.add(fname)
                fty, fcs = self._infer_expr(
                    fexpr,
                    env,
                    subst,
                    counter,
                    module,
                    binding_name,
                    imported_schemes,
                    visible_traits,
                    visible_impls,
                )
                inferred_fields.append((fname, fty))
                field_cs.extend(fcs)
            inferred_fields.sort(key=lambda kv: kv[0])
            return type_link_old.TRecord(tuple(inferred_fields)), field_cs

        if isinstance(expr, type_link_old.FieldAccess):
            target_ty, target_cs = self._infer_expr(
                expr.target,
                env,
                subst,
                counter,
                module,
                binding_name,
                imported_schemes,
                visible_traits,
                visible_impls,
            )
            resolved = _normalize_proj(_apply_subst(subst, target_ty), visible_impls)
            if not isinstance(resolved, type_link_old.TRecord):
                raise type_link_old.TypeCheckError(
                    f"Field access '.{expr.field_name}' requires a record type, got {resolved}",
                    mid,
                    binding_name,
                )
            for fname, ftype in resolved.fields:
                if fname == expr.field_name:
                    return ftype, target_cs
            raise type_link_old.TypeCheckError(
                f"Record type {resolved} has no field '{expr.field_name}'",
                mid,
                binding_name,
            )

        assert isinstance(expr, type_link_old.TraitMethodCall)
        if expr.trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                f"Unknown or non-visible trait '{expr.trait_name}' in method call",
                mid,
                expr.trait_name,
            )
        trait_def = visible_traits[expr.trait_name]
        method_sig: type_link_old.MethodSig | None = None
        for m in trait_def.methods:
            if m.name == expr.method_name:
                method_sig = m
                break
        if method_sig is None:
            raise type_link_old.TypeCheckError(
                f"Trait '{expr.trait_name}' has no method '{expr.method_name}'",
                mid,
                binding_name,
            )
        if len(expr.args) != len(method_sig.params):
            raise type_link_old.TypeCheckError(
                f"Method '{expr.trait_name}.{expr.method_name}' expects {len(method_sig.params)} args, got {len(expr.args)}",
                mid,
                binding_name,
            )

        recv_ty, recv_cs = self._infer_expr(
            expr.receiver,
            env,
            subst,
            counter,
            module,
            binding_name,
            imported_schemes,
            visible_traits,
            visible_impls,
        )
        method_subst: dict[str, type_link_old.TypeTerm] = {trait_def.type_param: recv_ty}
        extra_vars: set[str] = set()
        for p in method_sig.params:
            extra_vars |= _ftv(p)
        extra_vars |= _ftv(method_sig.ret)
        extra_vars.discard(trait_def.type_param)
        for ev in sorted(extra_vars):
            method_subst[ev] = counter.fresh()

        all_cs = list(recv_cs)
        for arg_expr, param_ty in zip(expr.args, method_sig.params):
            arg_ty, arg_cs = self._infer_expr(
                arg_expr,
                env,
                subst,
                counter,
                module,
                binding_name,
                imported_schemes,
                visible_traits,
                visible_impls,
            )
            all_cs.extend(arg_cs)
            expected_param = _apply_subst(method_subst, param_ty)
            _unify_or_raise(arg_ty, expected_param, subst, visible_impls, mid, binding_name)

        all_cs.append(type_link_old.TraitConstraint(expr.trait_name, recv_ty))
        ret_ty = _apply_subst(method_subst, method_sig.ret)
        return ret_ty, all_cs

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T09:56:57Z
# LAST_CHANGED: 2026-11-22T09:55:48Z
# CHANGES:
# - [2026-11-22T09:55:48Z] [kind:behavior] [Lines: NEW] Delta: Updated ~1 (TypeLinkerImpl.resolve_trait_impl)
# COVERAGE_AUDIT: 2026-11-22T09:55:48Z
# CROSS_QA_A_AUDIT: 2026-11-22T09:56:56Z
# CROSS_QA_B_AUDIT: 2026-11-22T09:56:57Z
# QA_AUDIT: 2026-11-22T09:55:48Z
# TEST_REQ_AUDIT: 2026-11-22T09:56:02Z
# --- END AUTOFAB METADATA ---

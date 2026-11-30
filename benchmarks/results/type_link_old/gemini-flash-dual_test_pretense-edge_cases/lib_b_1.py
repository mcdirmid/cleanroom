# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_102559_gemini-flash_type_link_old_dual_test_pretense
# Timestamp: 2026-11-22T10:25:59.328045+00:00
# Benchmark Task: type_link_old
# Model: gemini-flash (Tier 3)
# Methodology: dual_test_pretense
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,892,667
#   Cached Inbound Tokens:   44,615,407
#   Outbound Tokens:         513,240
#   Total Tokens:            47,021,314
#   Financial Cost ($USD):   $10.0345
#   Wall Clock Duration:     2432.14s
#   Step Latencies (s):      []
#   Role Execution Rounds:   cross_qa_tp_a: 3, cross_qa_tp_b: 3, dual_baseline_a: 3, dual_pretense_baseline: 9, dual_pretense_spec_qa: 4, dual_spec_qa_a: 3, edge_cases: 1 (Total: 26)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       16
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Low-level interface definitions for incremental Hindley-Milner type checking and linking."""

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
        """Return whether module_id currently holds a certified checked state."""
        ...

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T11:00:37Z
# LAST_CHANGED: 2026-11-22T11:00:37Z
# CHANGES:
# - [2026-11-22T11:00:37Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-22T11:00:37Z
# QA_AUDIT: 2026-11-22T11:00:37Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Concrete in-memory implementation of the incremental Hindley-Milner type linker."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
from typing import Any, Collection, Optional, Sequence
from support.lib.lifecycle import singleton, system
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
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeLinker,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)


_MAX_DISCHARGE_DEPTH = 32


@dataclass(frozen=True)
class _CertifiedSnapshot:
    """Immutable snapshot of a checked module's exported schemes and digests."""

    schemes: dict[str, Scheme]
    impls_digest: tuple[Any, ...]
    digest: tuple[Any, ...]


class _FreshCounter:
    """Mutable counter generating fresh unification variable names."""

    def __init__(self) -> None:
        self.count = 0

    def next_var(self) -> TVar:
        idx = self.count
        self.count += 1
        return TVar(f"_u{idx}")


def _ftv_term(term: TypeTerm) -> set[str]:
    """Return free type variable names in a TypeTerm."""
    if isinstance(term, TVar):
        return {term.name}
    if isinstance(term, TCon):
        res: set[str] = set()
        for arg in term.args:
            res.update(_ftv_term(arg))
        return res
    if isinstance(term, TFun):
        return _ftv_term(term.param) | _ftv_term(term.ret)
    if isinstance(term, TRecord):
        res_rec: set[str] = set()
        for _, ft in term.fields:
            res_rec.update(_ftv_term(ft))
        return res_rec
    assert isinstance(term, TProj)
    return _ftv_term(term.target)


def _apply_subst(subst: dict[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    """Apply a variable substitution homomorphically to a TypeTerm."""
    if isinstance(term, TVar):
        return subst.get(term.name, term)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_apply_subst(subst, a) for a in term.args))
    if isinstance(term, TFun):
        return TFun(_apply_subst(subst, term.param), _apply_subst(subst, term.ret))
    if isinstance(term, TRecord):
        return TRecord(tuple((fn, _apply_subst(subst, ft)) for fn, ft in term.fields))
    assert isinstance(term, TProj)
    return TProj(_apply_subst(subst, term.target), term.trait_name, term.assoc_name)


def _bind_var(subst: dict[str, TypeTerm], var_name: str, term: TypeTerm) -> None:
    """Bind var_name to term while keeping the substitution idempotent."""
    delta = {var_name: term}
    for key in list(subst.keys()):
        subst[key] = _apply_subst(delta, subst[key])
    subst[var_name] = term


def _validate_record_fields_term(
    term: TypeTerm,
    module_id: str,
    trait_name: str,
) -> None:
    """Ensure every TRecord within term has unique field names."""
    if isinstance(term, TCon):
        for arg in term.args:
            _validate_record_fields_term(arg, module_id, trait_name)
    elif isinstance(term, TFun):
        _validate_record_fields_term(term.param, module_id, trait_name)
        _validate_record_fields_term(term.ret, module_id, trait_name)
    elif isinstance(term, TRecord):
        seen: set[str] = set()
        for fn, ft in term.fields:
            if fn in seen:
                raise TraitCoherenceError(
                    message=f"Duplicate record field '{fn}'",
                    module_id=module_id,
                    trait_name=trait_name,
                )
            seen.add(fn)
            _validate_record_fields_term(ft, module_id, trait_name)
    elif isinstance(term, TProj):
        _validate_record_fields_term(term.target, module_id, trait_name)


def _match_pattern(pattern: TypeTerm, target: TypeTerm, env: dict[str, TypeTerm]) -> bool:
    """One-way pattern match pattern against target, populating env."""
    if isinstance(pattern, TVar):
        if pattern.name in env:
            return env[pattern.name] == target
        env[pattern.name] = target
        return True
    if isinstance(pattern, TCon) and isinstance(target, TCon):
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(_match_pattern(p, t, env) for p, t in zip(pattern.args, target.args))
    if isinstance(pattern, TFun) and isinstance(target, TFun):
        return _match_pattern(pattern.param, target.param, env) and _match_pattern(
            pattern.ret, target.ret, env
        )
    if isinstance(pattern, TRecord) and isinstance(target, TRecord):
        d1 = dict(pattern.fields)
        d2 = dict(target.fields)
        if d1.keys() != d2.keys():
            return False
        return all(_match_pattern(d1[k], d2[k], env) for k in sorted(d1.keys()))
    if isinstance(pattern, TProj) and isinstance(target, TProj):
        return (
            pattern.trait_name == target.trait_name
            and pattern.assoc_name == target.assoc_name
            and _match_pattern(pattern.target, target.target, env)
        )
    return False


def _normalize_projections(
    term: TypeTerm,
    visible_impls: Sequence[TraitImpl],
    seen: frozenset[tuple[TypeTerm, str, str]],
) -> TypeTerm:
    """Reduce TProj nodes via visible TraitImpl assoc_bindings while guarding cycles."""
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_normalize_projections(a, visible_impls, seen) for a in term.args))
    if isinstance(term, TFun):
        return TFun(
            _normalize_projections(term.param, visible_impls, seen),
            _normalize_projections(term.ret, visible_impls, seen),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((fn, _normalize_projections(ft, visible_impls, seen)) for fn, ft in term.fields)
        )
    assert isinstance(term, TProj)
    norm_target = _normalize_projections(term.target, visible_impls, seen)
    key = (norm_target, term.trait_name, term.assoc_name)
    if key in seen:
        return TProj(norm_target, term.trait_name, term.assoc_name)
    for impl in visible_impls:
        if impl.trait_name == term.trait_name:
            env: dict[str, TypeTerm] = {}
            if _match_pattern(impl.head, norm_target, env):
                assoc_map = dict(impl.assoc_bindings)
                if term.assoc_name in assoc_map:
                    reduced = _apply_subst(env, assoc_map[term.assoc_name])
                    return _normalize_projections(reduced, visible_impls, seen | {key})
    return TProj(norm_target, term.trait_name, term.assoc_name)


def _unify(
    t1: TypeTerm,
    t2: TypeTerm,
    subst: dict[str, TypeTerm],
    visible_impls: Sequence[TraitImpl],
    module_id: str,
    binding_name: str,
) -> None:
    """Structurally unify two TypeTerms under subst with occurs check."""
    u1 = _normalize_projections(_apply_subst(subst, t1), visible_impls, frozenset())
    u2 = _normalize_projections(_apply_subst(subst, t2), visible_impls, frozenset())
    if u1 == u2:
        return
    if isinstance(u1, TVar):
        if u1.name in _ftv_term(u2):
            raise TypeCheckError(
                message=f"Occurs check failed for '{u1.name}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        _bind_var(subst, u1.name, u2)
        return
    if isinstance(u2, TVar):
        if u2.name in _ftv_term(u1):
            raise TypeCheckError(
                message=f"Occurs check failed for '{u2.name}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        _bind_var(subst, u2.name, u1)
        return
    if isinstance(u1, TCon) and isinstance(u2, TCon):
        if u1.name != u2.name or len(u1.args) != len(u2.args):
            raise TypeCheckError(
                message=f"Type constructor mismatch: {u1.name} vs {u2.name}",
                module_id=module_id,
                binding_name=binding_name,
            )
        for a1, a2 in zip(u1.args, u2.args):
            _unify(a1, a2, subst, visible_impls, module_id, binding_name)
        return
    if isinstance(u1, TFun) and isinstance(u2, TFun):
        _unify(u1.param, u2.param, subst, visible_impls, module_id, binding_name)
        _unify(u1.ret, u2.ret, subst, visible_impls, module_id, binding_name)
        return
    if isinstance(u1, TRecord) and isinstance(u2, TRecord):
        d1 = dict(u1.fields)
        d2 = dict(u2.fields)
        if d1.keys() != d2.keys():
            raise TypeCheckError(
                message="Record fields mismatch during unification",
                module_id=module_id,
                binding_name=binding_name,
            )
        for key in sorted(d1.keys()):
            _unify(d1[key], d2[key], subst, visible_impls, module_id, binding_name)
        return
    if isinstance(u1, TProj) and isinstance(u2, TProj):
        if u1.trait_name != u2.trait_name or u1.assoc_name != u2.assoc_name:
            raise TypeCheckError(
                message="Projection mismatch during unification",
                module_id=module_id,
                binding_name=binding_name,
            )
        _unify(u1.target, u2.target, subst, visible_impls, module_id, binding_name)
        return
    raise TypeCheckError(
        message=f"Cannot unify {u1} with {u2}",
        module_id=module_id,
        binding_name=binding_name,
    )


def _freshen_with_prefix(term: TypeTerm, prefix: str) -> TypeTerm:
    """Rename all TVars in term with a deterministic prefix."""
    if isinstance(term, TVar):
        return TVar(f"{prefix}{term.name}")
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_freshen_with_prefix(a, prefix) for a in term.args))
    if isinstance(term, TFun):
        return TFun(_freshen_with_prefix(term.param, prefix), _freshen_with_prefix(term.ret, prefix))
    if isinstance(term, TRecord):
        return TRecord(tuple((fn, _freshen_with_prefix(ft, prefix)) for fn, ft in term.fields))
    assert isinstance(term, TProj)
    return TProj(_freshen_with_prefix(term.target, prefix), term.trait_name, term.assoc_name)


def _unify_boolean(
    t1: TypeTerm,
    t2: TypeTerm,
    subst: dict[str, TypeTerm],
    visible_impls: Sequence[TraitImpl],
) -> bool:
    """Attempt structural unification without raising, returning True iff unifiable."""
    u1 = _normalize_projections(_apply_subst(subst, t1), visible_impls, frozenset())
    u2 = _normalize_projections(_apply_subst(subst, t2), visible_impls, frozenset())
    if u1 == u2:
        return True
    if isinstance(u1, TVar):
        if u1.name in _ftv_term(u2):
            return False
        _bind_var(subst, u1.name, u2)
        return True
    if isinstance(u2, TVar):
        if u2.name in _ftv_term(u1):
            return False
        _bind_var(subst, u2.name, u1)
        return True
    if isinstance(u1, TCon) and isinstance(u2, TCon):
        if u1.name != u2.name or len(u1.args) != len(u2.args):
            return False
        return all(_unify_boolean(a1, a2, subst, visible_impls) for a1, a2 in zip(u1.args, u2.args))
    if isinstance(u1, TFun) and isinstance(u2, TFun):
        return _unify_boolean(u1.param, u2.param, subst, visible_impls) and _unify_boolean(
            u1.ret, u2.ret, subst, visible_impls
        )
    if isinstance(u1, TRecord) and isinstance(u2, TRecord):
        d1 = dict(u1.fields)
        d2 = dict(u2.fields)
        if d1.keys() != d2.keys():
            return False
        return all(_unify_boolean(d1[k], d2[k], subst, visible_impls) for k in sorted(d1.keys()))
    if isinstance(u1, TProj) and isinstance(u2, TProj):
        if u1.trait_name != u2.trait_name or u1.assoc_name != u2.assoc_name:
            return False
        return _unify_boolean(u1.target, u2.target, subst, visible_impls)
    return False


def _canonicalize_term(term: TypeTerm) -> TypeTerm:
    """Sort TRecord field names recursively for canonical representation."""
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_canonicalize_term(a) for a in term.args))
    if isinstance(term, TFun):
        return TFun(_canonicalize_term(term.param), _canonicalize_term(term.ret))
    if isinstance(term, TRecord):
        return TRecord(
            tuple((fn, _canonicalize_term(ft)) for fn, ft in sorted(term.fields, key=lambda item: item[0]))
        )
    assert isinstance(term, TProj)
    return TProj(_canonicalize_term(term.target), term.trait_name, term.assoc_name)


def _term_sort_key(term: TypeTerm) -> tuple[Any, ...]:
    """Deterministic structural sort key for TypeTerms."""
    if isinstance(term, TVar):
        return (0, term.name)
    if isinstance(term, TCon):
        return (1, term.name, tuple(_term_sort_key(a) for a in term.args))
    if isinstance(term, TFun):
        return (2, _term_sort_key(term.param), _term_sort_key(term.ret))
    if isinstance(term, TRecord):
        return (3, tuple((fn, _term_sort_key(ft)) for fn, ft in sorted(term.fields, key=lambda x: x[0])))
    assert isinstance(term, TProj)
    return (4, _term_sort_key(term.target), term.trait_name, term.assoc_name)


def _collect_preorder_vars(term: TypeTerm, q_set: set[str], rename: dict[str, str]) -> None:
    """Record quantified variables in first-appearance pre-order."""
    if isinstance(term, TVar):
        if term.name in q_set and term.name not in rename:
            rename[term.name] = f"t{len(rename)}"
    elif isinstance(term, TCon):
        for arg in term.args:
            _collect_preorder_vars(arg, q_set, rename)
    elif isinstance(term, TFun):
        _collect_preorder_vars(term.param, q_set, rename)
        _collect_preorder_vars(term.ret, q_set, rename)
    elif isinstance(term, TRecord):
        for _, ft in sorted(term.fields, key=lambda item: item[0]):
            _collect_preorder_vars(ft, q_set, rename)
    elif isinstance(term, TProj):
        _collect_preorder_vars(term.target, q_set, rename)


def _alpha_normalize_scheme(
    quantified: set[str],
    body: TypeTerm,
    constraints: Sequence[TraitConstraint],
) -> Scheme:
    """Canonicalize and alpha-rename a polymorphic Scheme."""
    canon_body = _canonicalize_term(body)
    rename: dict[str, str] = {}
    _collect_preorder_vars(canon_body, quantified, rename)
    subst: dict[str, TypeTerm] = {old: TVar(new) for old, new in rename.items()}
    norm_body = _canonicalize_term(_apply_subst(subst, canon_body))
    norm_cs_set: set[TraitConstraint] = set()
    for c in constraints:
        norm_target = _canonicalize_term(_apply_subst(subst, _canonicalize_term(c.target)))
        norm_cs_set.add(TraitConstraint(c.trait_name, norm_target))
    norm_cs = tuple(
        sorted(norm_cs_set, key=lambda c: (c.trait_name, _term_sort_key(c.target)))
    )
    return Scheme(
        quantified=tuple(f"t{i}" for i in range(len(rename))),
        body=norm_body,
        constraints=norm_cs,
    )


def _canonical_trait_def(td: TraitDef) -> tuple[Any, ...]:
    """Return a canonical alpha-normalized tuple representing a TraitDef."""
    q_vars: set[str] = {td.type_param}
    for m in td.methods:
        for p in m.params:
            q_vars.update(_ftv_term(p))
        q_vars.update(_ftv_term(m.ret))
    rename: dict[str, str] = {td.type_param: "t0"}
    sorted_methods = sorted(td.methods, key=lambda m: m.name)
    for m in sorted_methods:
        for p in m.params:
            _collect_preorder_vars(_canonicalize_term(p), q_vars, rename)
        _collect_preorder_vars(_canonicalize_term(m.ret), q_vars, rename)
    subst: dict[str, TypeTerm] = {old: TVar(new) for old, new in rename.items()}
    canon_methods = tuple(
        (
            m.name,
            tuple(_canonicalize_term(_apply_subst(subst, p)) for p in m.params),
            _canonicalize_term(_apply_subst(subst, m.ret)),
        )
        for m in sorted_methods
    )
    return (
        td.name,
        tuple(sorted(td.supertraits)),
        canon_methods,
        tuple(sorted(td.assoc_types)),
    )


def _canonical_trait_impl(ti: TraitImpl) -> tuple[Any, ...]:
    """Return a canonical alpha-normalized tuple representing a TraitImpl."""
    q_vars = _ftv_term(ti.head)
    for b in ti.bounds:
        q_vars.update(_ftv_term(b.target))
    for _, val in ti.assoc_bindings:
        q_vars.update(_ftv_term(val))
    canon_head = _canonicalize_term(ti.head)
    rename: dict[str, str] = {}
    _collect_preorder_vars(canon_head, q_vars, rename)
    sorted_bounds = sorted(ti.bounds, key=lambda b: (b.trait_name, _term_sort_key(_canonicalize_term(b.target))))
    for b in sorted_bounds:
        _collect_preorder_vars(_canonicalize_term(b.target), q_vars, rename)
    sorted_assocs = sorted(ti.assoc_bindings, key=lambda kv: kv[0])
    for _, val in sorted_assocs:
        _collect_preorder_vars(_canonicalize_term(val), q_vars, rename)
    subst: dict[str, TypeTerm] = {old: TVar(new) for old, new in rename.items()}
    norm_head = _canonicalize_term(_apply_subst(subst, canon_head))
    norm_bounds = tuple(
        sorted(
            (TraitConstraint(b.trait_name, _canonicalize_term(_apply_subst(subst, b.target))) for b in sorted_bounds),
            key=lambda b: (b.trait_name, _term_sort_key(b.target)),
        )
    )
    norm_assocs = tuple(
        (k, _canonicalize_term(_apply_subst(subst, v))) for k, v in sorted_assocs
    )
    return (ti.trait_name, norm_head, norm_bounds, norm_assocs)


def _is_syntactic_value(expr: Expr) -> bool:
    """Return True iff expr satisfies the ML value restriction syntactic value rule."""
    if isinstance(expr, (Var, Lit, Lam)):
        return True
    if isinstance(expr, Record):
        return all(_is_syntactic_value(fe) for _, fe in expr.fields)
    if isinstance(expr, Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_unqualified_vars(expr: Expr, bound: frozenset[str], local_names: set[str]) -> set[str]:
    """Extract free unqualified Var references naming bindings in local_names."""
    if isinstance(expr, Var):
        if "." not in expr.name and expr.name not in bound and expr.name in local_names:
            return {expr.name}
        return set()
    if isinstance(expr, Lit):
        return set()
    if isinstance(expr, Lam):
        return _free_unqualified_vars(expr.body, bound | {expr.param}, local_names)
    if isinstance(expr, App):
        return _free_unqualified_vars(expr.func, bound, local_names) | _free_unqualified_vars(
            expr.arg, bound, local_names
        )
    if isinstance(expr, Let):
        return _free_unqualified_vars(expr.value, bound, local_names) | _free_unqualified_vars(
            expr.body, bound | {expr.name}, local_names
        )
    if isinstance(expr, Record):
        res: set[str] = set()
        for _, fe in expr.fields:
            res.update(_free_unqualified_vars(fe, bound, local_names))
        return res
    if isinstance(expr, FieldAccess):
        return _free_unqualified_vars(expr.target, bound, local_names)
    assert isinstance(expr, TraitMethodCall)
    res_mc = _free_unqualified_vars(expr.receiver, bound, local_names)
    for arg in expr.args:
        res_mc.update(_free_unqualified_vars(arg, bound, local_names))
    return res_mc


def _tarjan_sccs(nodes: list[str], edges: dict[str, list[str]]) -> list[list[str]]:
    """Partition nodes into dependency-first strongly connected components."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []
    node_order = {name: i for i, name in enumerate(nodes)}

    def strongconnect(v: str) -> None:
        nonlocal index_counter
        indices[v] = index_counter
        lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)
        for w in edges[v]:
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            comp.sort(key=lambda name: node_order[name])
            sccs.append(comp)

    for n in nodes:
        if n not in indices:
            strongconnect(n)
    return sccs


def _find_cycle(graph: dict[str, tuple[str, ...]]) -> Optional[tuple[str, ...]]:
    """Return a directed cycle tuple if graph is cyclic, else None."""
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(u: str) -> Optional[tuple[str, ...]]:
        state[u] = 1
        stack.append(u)
        for v in graph[u]:
            v_state = state.get(v, 0)
            if v_state == 1:
                idx = stack.index(v)
                return tuple(stack[idx:] + [v])
            if v_state == 0:
                found = dfs(v)
                if found is not None:
                    return found
        stack.pop()
        state[u] = 2
        return None

    for node in sorted(graph.keys()):
        if state.get(node, 0) == 0:
            cycle = dfs(node)
            if cycle is not None:
                return cycle
    return None


def _topo_sort(graph: dict[str, tuple[str, ...]]) -> list[str]:
    """Return dependency-first topological ordering of an acyclic graph."""
    in_degree: dict[str, int] = {}
    dependents: dict[str, list[str]] = {mid: [] for mid in graph}
    for mid, imps in graph.items():
        unique_imps = set(imps)
        in_degree[mid] = len(unique_imps)
        for imp in unique_imps:
            dependents[imp].append(mid)
    heap = [mid for mid, deg in in_degree.items() if deg == 0]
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


def _collect_reverse_dependents(
    start_id: str,
    modules: dict[str, ModuleDef],
) -> set[str]:
    """Collect start_id and all modules transitively importing it."""
    rev_graph: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        for imp in mod.imports:
            rev_graph[imp].append(mid)
    visited: set[str] = {start_id}
    queue = [start_id]
    while queue:
        curr = queue.pop()
        for dep in rev_graph[curr]:
            if dep not in visited:
                visited.add(dep)
                queue.append(dep)
    return visited


def _collect_transitive_closure(
    module_id: str,
    modules: dict[str, ModuleDef],
) -> list[str]:
    """Collect module_id and all transitive imports in deterministic order."""
    visited: set[str] = set()
    order: list[str] = []

    def visit(mid: str) -> None:
        if mid in visited:
            return
        visited.add(mid)
        for imp in modules[mid].imports:
            visit(imp)
        order.append(mid)

    visit(module_id)
    return order


def _supertrait_closure(
    trait_name: str,
    traits_map: dict[str, TraitDef],
) -> set[str]:
    """Return all strict transitive supertraits of trait_name."""
    result: set[str] = set()
    stack = list(traits_map[trait_name].supertraits)
    while stack:
        sup = stack.pop()
        if sup not in result:
            result.add(sup)
            if sup in traits_map:
                stack.extend(traits_map[sup].supertraits)
    return result


def _reduce_constraints(
    constraints: Sequence[TraitConstraint],
    visible_impls: Sequence[TraitImpl],
    traits_map: dict[str, TraitDef],
    module_id: str,
    trait_context: str,
) -> list[TraitConstraint]:
    """Recursively reduce non-TVar trait constraints with depth and cycle checks."""
    residuals: list[TraitConstraint] = []

    def step(c: TraitConstraint, depth: int, active: frozenset[TraitConstraint]) -> None:
        norm_target = _canonicalize_term(_normalize_projections(c.target, visible_impls, frozenset()))
        norm_c = TraitConstraint(c.trait_name, norm_target)
        if isinstance(norm_target, TVar):
            residuals.append(norm_c)
            return
        if depth > _MAX_DISCHARGE_DEPTH:
            raise TraitCoherenceError(
                message=f"Constraint discharge depth exceeded {_MAX_DISCHARGE_DEPTH} for {c.trait_name}",
                module_id=module_id,
                trait_name=c.trait_name,
            )
        if norm_c in active:
            raise TraitCoherenceError(
                message=f"Cyclic constraint discharge for {c.trait_name}",
                module_id=module_id,
                trait_name=c.trait_name,
            )
        for impl in visible_impls:
            if impl.trait_name == norm_c.trait_name:
                env: dict[str, TypeTerm] = {}
                if _match_pattern(impl.head, norm_target, env):
                    next_active = active | {norm_c}
                    for bound in impl.bounds:
                        sub_bound = TraitConstraint(bound.trait_name, _apply_subst(env, bound.target))
                        step(sub_bound, depth + 1, next_active)
                    return
        raise TraitCoherenceError(
            message=f"No visible implementation of {norm_c.trait_name} for {norm_target}",
            module_id=module_id,
            trait_name=norm_c.trait_name,
        )

    for c in constraints:
        step(c, 0, frozenset())

    # Deduplicate and drop supertrait-subsumed constraints on the same target
    unique_residuals = list(dict.fromkeys(residuals))
    subsumed: set[TraitConstraint] = set()
    for c in unique_residuals:
        if c.trait_name in traits_map:
            for sup in _supertrait_closure(c.trait_name, traits_map):
                subsumed.add(TraitConstraint(sup, c.target))
    return [c for c in unique_residuals if c not in subsumed]


def _check_supertrait_entailment(
    req: TraitConstraint,
    assumed: set[TraitConstraint],
    visible_impls: Sequence[TraitImpl],
    depth: int,
    active: frozenset[TraitConstraint],
) -> bool:
    """Return True iff req is entailed by assumed bounds and visible impls."""
    norm_target = _canonicalize_term(_normalize_projections(req.target, visible_impls, frozenset()))
    norm_req = TraitConstraint(req.trait_name, norm_target)
    if norm_req in assumed:
        return True
    if isinstance(norm_target, TVar):
        return False
    if depth > _MAX_DISCHARGE_DEPTH or norm_req in active:
        return False
    for impl in visible_impls:
        if impl.trait_name == norm_req.trait_name:
            env: dict[str, TypeTerm] = {}
            if _match_pattern(impl.head, norm_target, env):
                next_active = active | {norm_req}
                return all(
                    _check_supertrait_entailment(
                        TraitConstraint(b.trait_name, _apply_subst(env, b.target)),
                        assumed,
                        visible_impls,
                        depth + 1,
                        next_active,
                    )
                    for b in impl.bounds
                )
    return False


def _instantiate_scheme(scheme: Scheme, counter: _FreshCounter) -> tuple[TypeTerm, list[TraitConstraint]]:
    """Instantiate a quantified Scheme with fresh unification variables."""
    subst: dict[str, TypeTerm] = {q: counter.next_var() for q in scheme.quantified}
    body = _apply_subst(subst, scheme.body)
    cs = [TraitConstraint(c.trait_name, _apply_subst(subst, c.target)) for c in scheme.constraints]
    return body, cs


def _instantiate_method_sig(
    trait_def: TraitDef,
    sig: MethodSig,
    recv_ty: TypeTerm,
    counter: _FreshCounter,
) -> tuple[list[TypeTerm], TypeTerm]:
    """Instantiate a trait MethodSig substituting trait type_param with recv_ty."""
    extra_vars: set[str] = set()
    for p in sig.params:
        extra_vars.update(_ftv_term(p))
    extra_vars.update(_ftv_term(sig.ret))
    extra_vars.discard(trait_def.type_param)
    subst: dict[str, TypeTerm] = {trait_def.type_param: recv_ty}
    for v in sorted(extra_vars):
        subst[v] = counter.next_var()
    params = [_apply_subst(subst, p) for p in sig.params]
    ret = _apply_subst(subst, sig.ret)
    return params, ret


def _check_module_coherence(
    module: ModuleDef,
    modules: dict[str, ModuleDef],
) -> tuple[dict[str, TraitDef], list[TraitImpl], dict[str, TraitDef]]:
    """Verify trait definitions, orphan rule, overlap, and bounded supertrait entailment."""
    mod_id = module.module_id
    local_traits: dict[str, TraitDef] = {}
    for td in module.traits:
        if td.name in local_traits:
            raise TraitCoherenceError(
                message=f"Duplicate trait '{td.name}' in module '{mod_id}'",
                module_id=mod_id,
                trait_name=td.name,
            )
        local_traits[td.name] = td

    visible_traits: dict[str, TraitDef] = dict(local_traits)
    for imp_id in module.imports:
        for td in modules[imp_id].traits:
            if td.name in visible_traits and visible_traits[td.name] != td:
                raise TraitCoherenceError(
                    message=f"Conflicting trait definition '{td.name}' in '{mod_id}'",
                    module_id=mod_id,
                    trait_name=td.name,
                )
            visible_traits[td.name] = td

    closure_ids = _collect_transitive_closure(mod_id, modules)
    all_closure_traits: dict[str, TraitDef] = {}
    for cid in closure_ids:
        for td in modules[cid].traits:
            all_closure_traits[td.name] = td

    for td in module.traits:
        seen_methods: set[str] = set()
        for m in td.methods:
            if m.name in seen_methods:
                raise TraitCoherenceError(
                    message=f"Duplicate method '{m.name}' in trait '{td.name}'",
                    module_id=mod_id,
                    trait_name=td.name,
                )
            seen_methods.add(m.name)
            for p in m.params:
                _validate_record_fields_term(p, mod_id, td.name)
            _validate_record_fields_term(m.ret, mod_id, td.name)
        seen_assocs: set[str] = set()
        for assoc in td.assoc_types:
            if assoc in seen_assocs:
                raise TraitCoherenceError(
                    message=f"Duplicate associated type '{assoc}' in trait '{td.name}'",
                    module_id=mod_id,
                    trait_name=td.name,
                )
            seen_assocs.add(assoc)
        for sup in td.supertraits:
            if sup not in visible_traits:
                raise TraitCoherenceError(
                    message=f"Unknown supertrait '{sup}' in trait '{td.name}'",
                    module_id=mod_id,
                    trait_name=td.name,
                )

    super_graph = {tname: td.supertraits for tname, td in all_closure_traits.items()}
    super_cycle = _find_cycle(super_graph)
    if super_cycle is not None:
        raise TraitCoherenceError(
            message=f"Supertrait cycle detected: {super_cycle}",
            module_id=mod_id,
            trait_name=super_cycle[0],
        )

    local_type_decls = set(module.type_decls)
    visible_impls: list[TraitImpl] = []
    for cid in closure_ids:
        visible_impls.extend(modules[cid].impls)

    for ti in module.impls:
        if ti.trait_name not in visible_traits:
            raise TraitCoherenceError(
                message=f"Unknown trait '{ti.trait_name}' in TraitImpl",
                module_id=mod_id,
                trait_name=ti.trait_name,
            )
        _validate_record_fields_term(ti.head, mod_id, ti.trait_name)
        for b in ti.bounds:
            if b.trait_name not in visible_traits:
                raise TraitCoherenceError(
                    message=f"Unknown bound trait '{b.trait_name}' in TraitImpl",
                    module_id=mod_id,
                    trait_name=ti.trait_name,
                )
            _validate_record_fields_term(b.target, mod_id, ti.trait_name)
        for _, assoc_ty in ti.assoc_bindings:
            _validate_record_fields_term(assoc_ty, mod_id, ti.trait_name)
        is_local_trait = ti.trait_name in local_traits
        is_local_head = isinstance(ti.head, TCon) and ti.head.name in local_type_decls
        if not (is_local_trait or is_local_head):
            raise TraitCoherenceError(
                message=f"Orphan rule violation for impl {ti.trait_name} on {ti.head}",
                module_id=mod_id,
                trait_name=ti.trait_name,
            )

    for idx_a in range(len(visible_impls)):
        ia = visible_impls[idx_a]
        for idx_b in range(idx_a + 1, len(visible_impls)):
            ib = visible_impls[idx_b]
            if ia.trait_name == ib.trait_name:
                h1 = _freshen_with_prefix(ia.head, "__L_")
                h2 = _freshen_with_prefix(ib.head, "__R_")
                if _unify_boolean(h1, h2, {}, visible_impls):
                    raise TraitCoherenceError(
                        message=f"Overlapping implementations for trait '{ia.trait_name}'",
                        module_id=mod_id,
                        trait_name=ia.trait_name,
                    )

    for ti in module.impls:
        td = visible_traits[ti.trait_name]
        if not td.supertraits:
            continue
        assumed: set[TraitConstraint] = set()
        for b in ti.bounds:
            norm_b_target = _canonicalize_term(_normalize_projections(b.target, visible_impls, frozenset()))
            assumed.add(TraitConstraint(b.trait_name, norm_b_target))
            for sup in _supertrait_closure(b.trait_name, all_closure_traits):
                assumed.add(TraitConstraint(sup, norm_b_target))
        norm_head = _canonicalize_term(_normalize_projections(ti.head, visible_impls, frozenset()))
        for sup_name in td.supertraits:
            matched_super: Optional[tuple[TraitImpl, dict[str, TypeTerm]]] = None
            for cand in visible_impls:
                if cand.trait_name == sup_name:
                    env: dict[str, TypeTerm] = {}
                    if _match_pattern(cand.head, norm_head, env):
                        matched_super = (cand, env)
                        break
            if matched_super is None:
                raise TraitCoherenceError(
                    message=f"Missing supertrait '{sup_name}' implementation for '{ti.trait_name}'",
                    module_id=mod_id,
                    trait_name=ti.trait_name,
                )
            sup_impl, match_env = matched_super
            for sb in sup_impl.bounds:
                req = TraitConstraint(sb.trait_name, _apply_subst(match_env, sb.target))
                if not _check_supertrait_entailment(req, assumed, visible_impls, 0, frozenset()):
                    raise TraitCoherenceError(
                        message=f"Supertrait bound '{req.trait_name}' not entailed by impl '{ti.trait_name}'",
                        module_id=mod_id,
                        trait_name=ti.trait_name,
                    )

    return visible_traits, visible_impls, all_closure_traits


def _type_check_module(
    module: ModuleDef,
    modules: dict[str, ModuleDef],
    snapshots: dict[str, _CertifiedSnapshot],
) -> _CertifiedSnapshot:
    """Type-check a single module after coherence verification and produce its snapshot."""
    mod_id = module.module_id
    visible_traits, visible_impls, all_closure_traits = _check_module_coherence(module, modules)
    counter = _FreshCounter()
    subst: dict[str, TypeTerm] = {}
    env: dict[str, Scheme] = {}

    def lookup_var(name: str, active_env: dict[str, Scheme], binding_ctx: str) -> Scheme:
        if "." in name:
            dep_id, bind_name = name.split(".", 1)
            if dep_id not in module.imports:
                raise TypeCheckError(
                    message=f"Qualified module '{dep_id}' is not directly imported",
                    module_id=mod_id,
                    binding_name=binding_ctx,
                )
            dep_schemes = snapshots[dep_id].schemes
            if bind_name not in dep_schemes:
                raise TypeCheckError(
                    message=f"Binding '{bind_name}' not found in '{dep_id}'",
                    module_id=mod_id,
                    binding_name=binding_ctx,
                )
            return dep_schemes[bind_name]
        if name in active_env:
            return active_env[name]
        for imp_id in module.imports:
            dep_schemes = snapshots[imp_id].schemes
            if name in dep_schemes:
                return dep_schemes[name]
        raise TypeCheckError(
            message=f"Unbound variable '{name}'",
            module_id=mod_id,
            binding_name=binding_ctx,
        )

    def env_ftvs(active_env: dict[str, Scheme]) -> set[str]:
        res: set[str] = set()
        for scheme in active_env.values():
            applied_body = _apply_subst(subst, scheme.body)
            res.update(_ftv_term(applied_body) - set(scheme.quantified))
            for c in scheme.constraints:
                applied_c = _apply_subst(subst, c.target)
                res.update(_ftv_term(applied_c) - set(scheme.quantified))
        return res

    def infer(
        expr: Expr,
        active_env: dict[str, Scheme],
        binding_ctx: str,
    ) -> tuple[TypeTerm, list[TraitConstraint]]:
        if isinstance(expr, Lit):
            if expr.kind not in ("Int", "Bool", "Str"):
                raise TypeCheckError(
                    message=f"Unsupported literal kind '{expr.kind}'",
                    module_id=mod_id,
                    binding_name=binding_ctx,
                )
            return TCon(expr.kind, ()), []
        if isinstance(expr, Var):
            scheme = lookup_var(expr.name, active_env, binding_ctx)
            return _instantiate_scheme(scheme, counter)
        if isinstance(expr, Lam):
            param_ty = counter.next_var()
            inner_env = dict(active_env)
            inner_env[expr.param] = Scheme((), param_ty, ())
            body_ty, body_cs = infer(expr.body, inner_env, binding_ctx)
            return TFun(param_ty, body_ty), body_cs
        if isinstance(expr, App):
            func_ty, func_cs = infer(expr.func, active_env, binding_ctx)
            arg_ty, arg_cs = infer(expr.arg, active_env, binding_ctx)
            ret_ty = counter.next_var()
            _unify(func_ty, TFun(arg_ty, ret_ty), subst, visible_impls, mod_id, binding_ctx)
            return ret_ty, func_cs + arg_cs
        if isinstance(expr, Let):
            val_ty, val_cs = infer(expr.value, active_env, binding_ctx)
            resolved_val_ty = _normalize_projections(_apply_subst(subst, val_ty), visible_impls, frozenset())
            applied_cs = [
                TraitConstraint(
                    c.trait_name,
                    _normalize_projections(_apply_subst(subst, c.target), visible_impls, frozenset()),
                )
                for c in val_cs
            ]
            reduced_cs = _reduce_constraints(applied_cs, visible_impls, all_closure_traits, mod_id, "")
            outer_ftvs = env_ftvs(active_env)
            propagated_cs: list[TraitConstraint] = []
            if _is_syntactic_value(expr.value):
                val_ftvs = _ftv_term(resolved_val_ty)
                q_vars = val_ftvs - outer_ftvs
                local_cs: list[TraitConstraint] = []
                for rc in reduced_cs:
                    c_ftvs = _ftv_term(rc.target)
                    if c_ftvs <= outer_ftvs:
                        propagated_cs.append(rc)
                    elif not (c_ftvs <= val_ftvs):
                        raise TraitCoherenceError(
                            message=f"Ambiguous constraint '{rc.trait_name}' in let binding '{expr.name}'",
                            module_id=mod_id,
                            trait_name=rc.trait_name,
                        )
                    else:
                        local_cs.append(rc)
                let_scheme = _alpha_normalize_scheme(q_vars, resolved_val_ty, local_cs)
            else:
                let_scheme = Scheme((), resolved_val_ty, ())
                propagated_cs = reduced_cs
            inner_env = dict(active_env)
            inner_env[expr.name] = let_scheme
            body_ty, body_cs = infer(expr.body, inner_env, binding_ctx)
            return body_ty, propagated_cs + body_cs
        if isinstance(expr, Record):
            seen_fields: set[str] = set()
            field_types: list[tuple[str, TypeTerm]] = []
            all_cs: list[TraitConstraint] = []
            for fname, fexpr in expr.fields:
                if fname in seen_fields:
                    raise TypeCheckError(
                        message=f"Duplicate record field '{fname}'",
                        module_id=mod_id,
                        binding_name=binding_ctx,
                    )
                seen_fields.add(fname)
                fty, fcs = infer(fexpr, active_env, binding_ctx)
                field_types.append((fname, fty))
                all_cs.extend(fcs)
            return TRecord(tuple(field_types)), all_cs
        if isinstance(expr, FieldAccess):
            target_ty, target_cs = infer(expr.target, active_env, binding_ctx)
            resolved_target = _normalize_projections(
                _apply_subst(subst, target_ty), visible_impls, frozenset()
            )
            if not isinstance(resolved_target, TRecord):
                raise TypeCheckError(
                    message=f"Field access '{expr.field_name}' on non-record type {resolved_target}",
                    module_id=mod_id,
                    binding_name=binding_ctx,
                )
            field_map = dict(resolved_target.fields)
            if expr.field_name not in field_map:
                raise TypeCheckError(
                    message=f"Missing record field '{expr.field_name}'",
                    module_id=mod_id,
                    binding_name=binding_ctx,
                )
            return field_map[expr.field_name], target_cs
        assert isinstance(expr, TraitMethodCall)
        if expr.trait_name not in visible_traits:
            raise TraitCoherenceError(
                message=f"Unknown or non-visible trait '{expr.trait_name}'",
                module_id=mod_id,
                trait_name=expr.trait_name,
            )
        td = visible_traits[expr.trait_name]
        method_sig: Optional[MethodSig] = None
        for m in td.methods:
            if m.name == expr.method_name:
                method_sig = m
                break
        if method_sig is None:
            raise TraitCoherenceError(
                message=f"Unknown method '{expr.method_name}' on trait '{expr.trait_name}'",
                module_id=mod_id,
                trait_name=expr.trait_name,
            )
        if len(expr.args) != len(method_sig.params):
            raise TypeCheckError(
                message=f"Argument count mismatch for '{expr.trait_name}.{expr.method_name}'",
                module_id=mod_id,
                binding_name=binding_ctx,
            )
        recv_ty, all_mc = infer(expr.receiver, active_env, binding_ctx)
        inst_params, inst_ret = _instantiate_method_sig(td, method_sig, recv_ty, counter)
        for arg_expr, expected_ty in zip(expr.args, inst_params):
            arg_ty, arg_cs = infer(arg_expr, active_env, binding_ctx)
            all_mc.extend(arg_cs)
            _unify(arg_ty, expected_ty, subst, visible_impls, mod_id, binding_ctx)
        all_mc.append(TraitConstraint(expr.trait_name, recv_ty))
        return inst_ret, all_mc

    binding_map: dict[str, BindingDef] = {b.name: b for b in module.bindings}
    ordered_names = list(binding_map.keys())
    local_name_set = set(ordered_names)
    dep_edges: dict[str, list[str]] = {}
    for bname in ordered_names:
        deps = _free_unqualified_vars(binding_map[bname].expr, frozenset(), local_name_set)
        dep_edges[bname] = [d for d in ordered_names if d in deps]

    sccs = _tarjan_sccs(ordered_names, dep_edges)
    exported_schemes: dict[str, Scheme] = {}

    for scc in sccs:
        mono_vars: dict[str, TVar] = {bname: counter.next_var() for bname in scc}
        for bname, tv in mono_vars.items():
            env[bname] = Scheme((), tv, ())
        scc_constraints: list[TraitConstraint] = []
        for bname in scc:
            bdef = binding_map[bname]
            inferred_ty, b_cs = infer(bdef.expr, env, bname)
            scc_constraints.extend(b_cs)
            _unify(mono_vars[bname], inferred_ty, subst, visible_impls, mod_id, bname)

        applied_scc_cs = [
            TraitConstraint(
                c.trait_name,
                _normalize_projections(_apply_subst(subst, c.target), visible_impls, frozenset()),
            )
            for c in scc_constraints
        ]
        reduced_scc_cs = _reduce_constraints(applied_scc_cs, visible_impls, all_closure_traits, mod_id, "")

        scc_final_types: dict[str, TypeTerm] = {}
        scc_body_ftvs: set[str] = set()
        for bname in scc:
            final_ty = _normalize_projections(_apply_subst(subst, mono_vars[bname]), visible_impls, frozenset())
            scc_final_types[bname] = final_ty
            scc_body_ftvs.update(_ftv_term(final_ty))
            if not _is_syntactic_value(binding_map[bname].expr) and _ftv_term(final_ty):
                raise TypeCheckError(
                    message=f"Value restriction failed for expansive binding '{bname}'",
                    module_id=mod_id,
                    binding_name=bname,
                )

        for rc in reduced_scc_cs:
            if not (_ftv_term(rc.target) <= scc_body_ftvs):
                raise TraitCoherenceError(
                    message=f"Ambiguous constraint '{rc.trait_name}' in SCC",
                    module_id=mod_id,
                    trait_name=rc.trait_name,
                )

        for bname in scc:
            final_ty = scc_final_types[bname]
            b_ftvs = _ftv_term(final_ty)
            b_cs = [rc for rc in reduced_scc_cs if _ftv_term(rc.target) <= b_ftvs]
            scheme = _alpha_normalize_scheme(b_ftvs, final_ty, b_cs)
            env[bname] = scheme
            exported_schemes[bname] = scheme

    impls_digest = tuple(
        sorted(
            (_canonical_trait_impl(ti) for ti in module.impls),
            key=lambda item: (
                item[0],
                _term_sort_key(item[1]),
                tuple((b.trait_name, _term_sort_key(b.target)) for b in item[2]),
                tuple((k, _term_sort_key(v)) for k, v in item[3]),
            ),
        )
    )
    traits_digest = tuple(sorted((_canonical_trait_def(td) for td in module.traits), key=lambda item: item[0]))
    digest = (
        tuple(sorted(exported_schemes.items(), key=lambda kv: kv[0])),
        tuple(sorted(module.type_decls)),
        traits_digest,
        impls_digest,
    )
    return _CertifiedSnapshot(schemes=exported_schemes, impls_digest=impls_digest, digest=digest)


@singleton
class TypeLinkerImpl(TypeLinker):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = system

    def __init__(self) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._dirty_self: dict[str, bool] = {}
        self._recheck_count: dict[str, int] = {}
        self._snapshots: dict[str, Optional[_CertifiedSnapshot]] = {}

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
                message=f"Module '{mid}' imports itself",
                cycle=(mid, mid),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise MissingImportError(
                    message=f"Module '{mid}' imports unregistered module '{imp}'",
                    module_id=mid,
                    missing_import=imp,
                )
        self._modules[mid] = module
        self._checked[mid] = False
        self._dirty_self[mid] = True
        self._recheck_count[mid] = 0
        self._snapshots[mid] = None

    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        mid = module.module_id
        if mid not in self._modules:
            raise UnknownModuleError(
                message=f"Module '{mid}' is not registered",
                module_id=mid,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise MissingImportError(
                    message=f"Module '{mid}' imports unregistered module '{imp}'",
                    module_id=mid,
                    missing_import=imp,
                )
        staged_graph = {m_id: m.imports for m_id, m in self._modules.items()}
        staged_graph[mid] = module.imports
        cycle = _find_cycle(staged_graph)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                message=f"Updating '{mid}' introduces dependency cycle {cycle}",
                cycle=cycle,
            )
        self._modules[mid] = module
        self._dirty_self[mid] = True
        for dep_id in _collect_reverse_dependents(mid, self._modules):
            self._checked[dep_id] = False

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        for other_id in sorted(self._modules.keys()):
            if other_id != module_id and module_id in self._modules[other_id].imports:
                raise MissingImportError(
                    message=f"Cannot remove '{module_id}' while imported by '{other_id}'",
                    module_id=other_id,
                    missing_import=module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._dirty_self[module_id]
        del self._recheck_count[module_id]
        del self._snapshots[module_id]

    def _run_staged_check(
        self,
        modules: dict[str, ModuleDef],
        checked: dict[str, bool],
        dirty_self: dict[str, bool],
        recheck_count: dict[str, int],
        snapshots: dict[str, Optional[_CertifiedSnapshot]],
    ) -> WorkspaceReport:
        """Execute incremental check with early cutoff over staged state dictionaries."""
        graph = {mid: mod.imports for mid, mod in modules.items()}
        topo_order = _topo_sort(graph)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        sig_changed: dict[str, bool] = {}
        impls_changed: dict[str, bool] = {}
        certified_schemes: dict[str, _CertifiedSnapshot] = {}

        for mid in topo_order:
            mod = modules[mid]
            if checked[mid]:
                existing_snap = snapshots[mid]
                assert existing_snap is not None
                certified_schemes[mid] = existing_snap
                sig_changed[mid] = False
                impls_changed[mid] = False
                skipped_modules.append(mid)
                continue

            prior_snap = snapshots[mid]
            direct_sig_changed = any(sig_changed[imp] for imp in mod.imports)
            closure_ids = _collect_transitive_closure(mid, modules)
            transitive_impls_changed = any(impls_changed[cid] for cid in closure_ids if cid != mid)

            if (
                not dirty_self[mid]
                and prior_snap is not None
                and not direct_sig_changed
                and not transitive_impls_changed
            ):
                checked[mid] = True
                certified_schemes[mid] = prior_snap
                sig_changed[mid] = False
                impls_changed[mid] = False
                skipped_modules.append(mid)
                continue

            new_snap = _type_check_module(mod, modules, certified_schemes)
            recheck_count[mid] += 1
            checked[mid] = True
            dirty_self[mid] = False
            snapshots[mid] = new_snap
            certified_schemes[mid] = new_snap
            sig_changed[mid] = prior_snap is None or new_snap.digest != prior_snap.digest
            impls_changed[mid] = prior_snap is None or new_snap.impls_digest != prior_snap.impls_digest
            checked_modules.append(mid)

        total_bindings = sum(len(snap.schemes) for snap in certified_schemes.values())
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
        staged_dirty = dict(self._dirty_self)
        staged_counts = dict(self._recheck_count)
        staged_snaps = dict(self._snapshots)

        for rem_id in removals:
            if rem_id not in staged_modules:
                raise UnknownModuleError(
                    message=f"Module '{rem_id}' is not registered",
                    module_id=rem_id,
                )
            del staged_modules[rem_id]
            del staged_checked[rem_id]
            del staged_dirty[rem_id]
            del staged_counts[rem_id]
            del staged_snaps[rem_id]

        upserted_ids: list[str] = []
        for mod in upserts:
            mid = mod.module_id
            upserted_ids.append(mid)
            staged_modules[mid] = mod
            staged_checked[mid] = False
            staged_dirty[mid] = True
            if mid not in staged_counts:
                staged_counts[mid] = 0
                staged_snaps[mid] = None

        for mid in sorted(staged_modules.keys()):
            mod = staged_modules[mid]
            for imp in mod.imports:
                if imp not in staged_modules:
                    raise MissingImportError(
                        message=f"Module '{mid}' imports missing module '{imp}'",
                        module_id=mid,
                        missing_import=imp,
                    )

        staged_graph = {mid: mod.imports for mid, mod in staged_modules.items()}
        cycle = _find_cycle(staged_graph)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                message=f"Batch introduces dependency cycle {cycle}",
                cycle=cycle,
            )

        for mid in upserted_ids:
            for dep_id in _collect_reverse_dependents(mid, staged_modules):
                staged_checked[dep_id] = False

        report = self._run_staged_check(
            staged_modules,
            staged_checked,
            staged_dirty,
            staged_counts,
            staged_snaps,
        )
        self._modules = staged_modules
        self._checked = staged_checked
        self._dirty_self = staged_dirty
        self._recheck_count = staged_counts
        self._snapshots = staged_snaps
        return report

    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_dirty = dict(self._dirty_self)
        staged_counts = dict(self._recheck_count)
        staged_snaps = dict(self._snapshots)

        report = self._run_staged_check(
            staged_modules,
            staged_checked,
            staged_dirty,
            staged_counts,
            staged_snaps,
        )
        self._checked = staged_checked
        self._dirty_self = staged_dirty
        self._recheck_count = staged_counts
        self._snapshots = staged_snaps
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        snap = self._snapshots.get(module_id)
        if not self._checked[module_id] or snap is None or binding_name not in snap.schemes:
            raise TypeCheckError(
                message=f"Binding '{binding_name}' unavailable in module '{module_id}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        return snap.schemes[binding_name]

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        _validate_record_fields_term(target_type, module_id, trait_name)
        mod = self._modules[module_id]
        visible_trait_names: set[str] = {td.name for td in mod.traits}
        for imp_id in mod.imports:
            visible_trait_names.update(td.name for td in self._modules[imp_id].traits)
        if trait_name not in visible_trait_names:
            raise TraitCoherenceError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id=module_id,
                trait_name=trait_name,
            )
        closure_ids = _collect_transitive_closure(module_id, self._modules)
        visible_impls: list[TraitImpl] = []
        for cid in closure_ids:
            visible_impls.extend(self._modules[cid].impls)
        freshened_target = _freshen_with_prefix(target_type, "__T_")
        matches: list[TraitImpl] = []
        for ti in visible_impls:
            if ti.trait_name == trait_name:
                freshened_head = _freshen_with_prefix(ti.head, "__H_")
                if _unify_boolean(freshened_head, freshened_target, {}, visible_impls):
                    matches.append(ti)
        if len(matches) != 1:
            raise TraitCoherenceError(
                message=f"Expected unique impl for '{trait_name}' matching {target_type}, found {len(matches)}",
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
        return self._recheck_count.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T11:06:22Z
# LAST_CHANGED: 2026-11-22T11:00:37Z
# CHANGES:
# - [2026-11-22T11:00:37Z] [kind:behavior] [Lines: NEW] Delta: Updated ~1 (TypeLinkerImpl.resolve_trait_impl)
# COVERAGE_AUDIT: 2026-11-22T11:00:37Z
# CROSS_QA_A_AUDIT: 2026-11-22T11:06:22Z
# CROSS_QA_B_AUDIT: 2026-11-22T11:06:23Z
# PRE_REQ_AUDIT: 2026-11-22T11:00:51Z
# QA_AUDIT: 2026-11-22T11:00:37Z
# --- END AUTOFAB METADATA ---

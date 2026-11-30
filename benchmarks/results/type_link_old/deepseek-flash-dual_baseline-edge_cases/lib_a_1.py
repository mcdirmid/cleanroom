# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261120_210925_deepseek-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-20T21:09:25.822882+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_baseline
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 886,466
#   Cached Inbound Tokens:   187,285,504
#   Outbound Tokens:         738,092
#   Total Tokens:            188,910,062
#   Financial Cost ($USD):   $1.1377
#   Wall Clock Duration:     3992.95s
#   Step Latencies (s):      [72.9, 99.4, 837.2, 171.2, 1073.4, 273.8, 121.4, 161.6, 159.1, 73.6, 105.2, 73.5, 105.5, 41.8, 285.7, 94.4, 53.0, 114.1, 82.3, 86.2, 211.2, 41.6, 63.5, 63.7, 156.7, 94.9, 52.7, 73.6, 41.9, 41.8, 126.6, 84.9, 134.9, 81.9, 52.7, 84.4, 105.4, 63.0, 41.9, 73.8, 31.2, 20.6]
#   Role Execution Rounds:   cross_qa: 6, dual_baseline_a: 5, dual_baseline_b: 12, dual_spec_qa_a: 5, dual_spec_qa_b: 11, edge_cases: 3 (Total: 42)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       317
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Incremental Hindley-Milner type checking and linking interface types."""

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
    """Raised when inference, unification, or binding lookup fails."""

    module_id: str
    binding_name: str


@data_type
@dataclass
class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, orphan rules, supertrait entailment, or overlap checks fail."""

    module_id: str
    trait_name: str


@data_type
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
# LAST_CLEANED: 2026-11-20T22:06:44Z
# LAST_CHANGED: 2026-11-20T22:06:44Z
# CHANGES:
# - [2026-11-20T22:06:44Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:06:44Z
# QA_AUDIT: 2026-11-20T22:06:44Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""Declarative external mechanics for incremental Hindley-Milner type checking.

This component documents the equational unification laws, associated type
normalization rules, let-polymorphic generalization restrictions, trait
coherence axioms, and the incremental early-cutoff law. The laws are realized
directly by the dependent implementation component, which is why no standalone
library surface is declared here beyond this projection.
"""

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:06:44Z
# LAST_CHANGED: 2026-11-20T22:06:44Z
# CHANGES:
# - [2026-11-20T22:06:44Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:06:44Z
# QA_AUDIT: 2026-11-20T22:06:44Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Incremental Hindley-Milner type linker, trait coherence verifier, and module linker."""

from __future__ import annotations

import heapq
import itertools
from dataclasses import dataclass
from typing import Collection, Mapping, Sequence

from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import InTier, SystemTier, singleton

from . import type_link_old

_FRESH_COUNTER = itertools.count()


def _fresh_name() -> str:
    """Produce a distinct fresh unification variable name."""
    return f"_t{next(_FRESH_COUNTER)}"


@dataclass(frozen=True)
class _Scope:
    """Visibility context for a module being checked."""

    module_id: str
    traits: dict[str, type_link_old.TraitDef]
    impls: tuple[type_link_old.TraitImpl, ...]


@dataclass(frozen=True)
class _Digest:
    """Certified exported signature digest of a checked module."""

    bindings: tuple[tuple[str, tuple[object, ...]], ...]
    type_decls: tuple[str, ...]
    traits: tuple[tuple[object, ...], ...]
    impls: tuple[tuple[object, ...], ...]


@dataclass(frozen=True)
class _Certification:
    """Snapshot binding a module's certified digest to the dependency state it saw."""

    digest: _Digest
    version: int
    dependencies: tuple[tuple[str, _Digest], ...]


class _UnificationFailure(Exception):
    """Internal signal that two type terms cannot be unified."""


def _subst_term(term: type_link_old.TypeTerm, subst: Mapping[str, type_link_old.TypeTerm]) -> type_link_old.TypeTerm:
    """Apply a type substitution recursively over a type term."""
    if isinstance(term, type_link_old.TVar):
        replacement = subst.get(term.name)
        if replacement is None:
            return term
        return _subst_term(replacement, subst)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_subst_term(arg, subst) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_subst_term(term.param, subst), _subst_term(term.ret, subst))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(tuple((name, _subst_term(field, subst)) for name, field in term.fields))
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(_subst_term(term.target, subst), term.trait_name, term.assoc_name)
    return unreachable("unknown type term")


def _free_type_vars(term: type_link_old.TypeTerm) -> set[str]:
    """Collect the free type variable names occurring in a type term."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        names: set[str] = set()
        for arg in term.args:
            names |= _free_type_vars(arg)
        return names
    if isinstance(term, type_link_old.TFun):
        return _free_type_vars(term.param) | _free_type_vars(term.ret)
    if isinstance(term, type_link_old.TRecord):
        names = set()
        for _, field in term.fields:
            names |= _free_type_vars(field)
        return names
    if isinstance(term, type_link_old.TProj):
        return _free_type_vars(term.target)
    return unreachable("unknown type term")


def _canonical(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Canonicalize a type term by sorting record fields structurally."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_canonical(arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_canonical(term.param), _canonical(term.ret))
    if isinstance(term, type_link_old.TRecord):
        ordered = sorted(((name, _canonical(field)) for name, field in term.fields), key=lambda item: item[0])
        return type_link_old.TRecord(tuple(ordered))
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(_canonical(term.target), term.trait_name, term.assoc_name)
    return unreachable("unknown type term")


def _term_key(term: type_link_old.TypeTerm) -> tuple[object, ...]:
    """Produce a deterministic structural key for ordering constraints."""
    if isinstance(term, type_link_old.TVar):
        return ("v", term.name)
    if isinstance(term, type_link_old.TCon):
        return ("c", term.name, tuple(_term_key(arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return ("f", _term_key(term.param), _term_key(term.ret))
    if isinstance(term, type_link_old.TRecord):
        return ("r", tuple((name, _term_key(field)) for name, field in sorted(term.fields, key=lambda item: item[0])))
    if isinstance(term, type_link_old.TProj):
        return ("p", _term_key(term.target), term.trait_name, term.assoc_name)
    return unreachable("unknown type term")


def _collect_vars(term: type_link_old.TypeTerm, ordered: list[str]) -> None:
    """Collect type variable names in first-appearance pre-order."""
    if isinstance(term, type_link_old.TVar):
        if term.name not in ordered:
            ordered.append(term.name)
        return
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _collect_vars(arg, ordered)
        return
    if isinstance(term, type_link_old.TFun):
        _collect_vars(term.param, ordered)
        _collect_vars(term.ret, ordered)
        return
    if isinstance(term, type_link_old.TRecord):
        for _, field in sorted(term.fields, key=lambda item: item[0]):
            _collect_vars(field, ordered)
        return
    if isinstance(term, type_link_old.TProj):
        _collect_vars(term.target, ordered)
    else:
        unreachable("unknown type term")


def _canonical_constraints(
    constraints: Sequence[type_link_old.TraitConstraint],
) -> tuple[type_link_old.TraitConstraint, ...]:
    """Sort constraints deterministically by trait name and target shape."""
    ordered = sorted(
        constraints,
        key=lambda constraint: (constraint.trait_name, _term_key(_canonical(constraint.target))),
    )
    return tuple(ordered)


def _record_has_duplicate_fields(fields: Sequence[tuple[str, type_link_old.TypeTerm]]) -> bool:
    """Detect repeated field names in a record field sequence."""
    names = [name for name, _ in fields]
    return len(set(names)) != len(names)


def _check_record_well_formed(term: type_link_old.TypeTerm, module_id: str, trait_name: str) -> None:
    """Reject records with duplicate field names anywhere in a contracted type term."""
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _check_record_well_formed(arg, module_id, trait_name)
        return
    if isinstance(term, type_link_old.TFun):
        _check_record_well_formed(term.param, module_id, trait_name)
        _check_record_well_formed(term.ret, module_id, trait_name)
        return
    if isinstance(term, type_link_old.TRecord):
        if _record_has_duplicate_fields(term.fields):
            raise type_link_old.TraitCoherenceError("record declares duplicate field names", module_id, trait_name)
        for _, field in term.fields:
            _check_record_well_formed(field, module_id, trait_name)
        return
    if isinstance(term, type_link_old.TProj):
        _check_record_well_formed(term.target, module_id, trait_name)


def _fresh_into(term: type_link_old.TypeTerm, mapping: dict[str, type_link_old.TypeTerm]) -> type_link_old.TypeTerm:
    """Rename type variables to fresh names using a shared renaming map."""
    if isinstance(term, type_link_old.TVar):
        if term.name not in mapping:
            mapping[term.name] = type_link_old.TVar(_fresh_name())
        return mapping[term.name]
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_fresh_into(arg, mapping) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_fresh_into(term.param, mapping), _fresh_into(term.ret, mapping))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(tuple((name, _fresh_into(field, mapping)) for name, field in term.fields))
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(_fresh_into(term.target, mapping), term.trait_name, term.assoc_name)
    return unreachable("unknown type term")


def _freshen(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Rename all type variables in a term to fresh unification variables."""
    return _fresh_into(term, {})


def _freshen_impl(
    impl: type_link_old.TraitImpl,
) -> tuple[type_link_old.TypeTerm, tuple[type_link_old.TraitConstraint, ...], tuple[tuple[str, type_link_old.TypeTerm], ...]]:
    """Freshen an implementation head together with its bounds and associated bindings."""
    mapping: dict[str, type_link_old.TypeTerm] = {}
    head = _fresh_into(impl.head, mapping)
    bounds = tuple(
        type_link_old.TraitConstraint(bound.trait_name, _fresh_into(bound.target, mapping))
        for bound in impl.bounds
    )
    assoc = tuple((name, _fresh_into(term, mapping)) for name, term in impl.assoc_bindings)
    return head, bounds, assoc


def _match_into(
    pattern: type_link_old.TypeTerm,
    target: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
) -> bool:
    """Match a trait head pattern one-way against a concrete target type."""
    if isinstance(pattern, type_link_old.TVar):
        existing = subst.get(pattern.name)
        if existing is not None:
            return _canonical(_subst_term(existing, subst)) == _canonical(target)
        subst[pattern.name] = target
        return True
    if isinstance(pattern, type_link_old.TCon):
        if not isinstance(target, type_link_old.TCon) or pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(_match_into(x, y, subst) for x, y in zip(pattern.args, target.args))
    if isinstance(pattern, type_link_old.TFun):
        if not isinstance(target, type_link_old.TFun):
            return False
        return _match_into(pattern.param, target.param, subst) and _match_into(pattern.ret, target.ret, subst)
    if isinstance(pattern, type_link_old.TRecord):
        if not isinstance(target, type_link_old.TRecord):
            return False
        pattern_fields = dict(pattern.fields)
        target_fields = dict(target.fields)
        if set(pattern_fields) != set(target_fields):
            return False
        return all(_match_into(pattern_fields[name], target_fields[name], subst) for name in sorted(pattern_fields))
    if isinstance(pattern, type_link_old.TProj):
        if not isinstance(target, type_link_old.TProj):
            return False
        if pattern.trait_name != target.trait_name or pattern.assoc_name != target.assoc_name:
            return False
        return _match_into(pattern.target, target.target, subst)
    return unreachable("unknown type term")


def _match_pattern(
    pattern: type_link_old.TypeTerm,
    target: type_link_old.TypeTerm,
) -> dict[str, type_link_old.TypeTerm] | None:
    """Return a one-way pattern substitution or None when matching fails."""
    subst: dict[str, type_link_old.TypeTerm] = {}
    if not _match_into(pattern, _canonical(target), subst):
        return None
    return {name: _canonical(_subst_term(value, subst)) for name, value in subst.items()}


def _normalize(
    term: type_link_old.TypeTerm,
    impls: Sequence[type_link_old.TraitImpl],
    seen: frozenset[tuple[str, str, tuple[object, ...]]] = frozenset(),
) -> type_link_old.TypeTerm:
    """Normalize associated type projections against visible implementations."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_normalize(arg, impls, seen) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_normalize(term.param, impls, seen), _normalize(term.ret, impls, seen))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(tuple((name, _normalize(field, impls, seen)) for name, field in term.fields))
    assert isinstance(term, type_link_old.TProj)
    target = _normalize(term.target, impls, seen)
    if isinstance(target, type_link_old.TVar):
        return type_link_old.TProj(target, term.trait_name, term.assoc_name)
    matches: list[tuple[type_link_old.TraitImpl, dict[str, type_link_old.TypeTerm], tuple[tuple[str, type_link_old.TypeTerm], ...]]] = []
    for impl in impls:
        if impl.trait_name != term.trait_name:
            continue
        head, _, assoc = _freshen_impl(impl)
        matched = _match_pattern(head, target)
        if matched is not None:
            matches.append((impl, matched, assoc))
    if len(matches) != 1:
        return type_link_old.TProj(target, term.trait_name, term.assoc_name)
    impl, matched, assoc = matches[0]
    bindings = dict(assoc)
    if term.assoc_name not in bindings:
        return type_link_old.TProj(target, term.trait_name, term.assoc_name)
    key = (term.trait_name, term.assoc_name, _term_key(_canonical(target)))
    if key in seen:
        raise type_link_old.TraitCoherenceError("cyclic associated type projection", "", term.trait_name)
    return _normalize(_subst_term(bindings[term.assoc_name], matched), impls, seen | {key})


def _unify(
    left: type_link_old.TypeTerm,
    right: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
    impls: Sequence[type_link_old.TraitImpl],
) -> None:
    """Unify two type terms, extending the substitution or raising a failure."""
    a = _normalize(_subst_term(left, subst), impls)
    b = _normalize(_subst_term(right, subst), impls)
    if _canonical(a) == _canonical(b):
        return
    if isinstance(a, type_link_old.TVar):
        if a.name in _free_type_vars(b):
            raise _UnificationFailure()
        subst[a.name] = b
        return
    if isinstance(b, type_link_old.TVar):
        if b.name in _free_type_vars(a):
            raise _UnificationFailure()
        subst[b.name] = a
        return
    if isinstance(a, type_link_old.TCon) and isinstance(b, type_link_old.TCon):
        if a.name != b.name or len(a.args) != len(b.args):
            raise _UnificationFailure()
        for x, y in zip(a.args, b.args):
            _unify(x, y, subst, impls)
        return
    if isinstance(a, type_link_old.TFun) and isinstance(b, type_link_old.TFun):
        _unify(a.param, b.param, subst, impls)
        _unify(a.ret, b.ret, subst, impls)
        return
    if isinstance(a, type_link_old.TRecord) and isinstance(b, type_link_old.TRecord):
        a_fields = dict(a.fields)
        b_fields = dict(b.fields)
        if set(a_fields) != set(b_fields):
            raise _UnificationFailure()
        for name in sorted(a_fields):
            _unify(a_fields[name], b_fields[name], subst, impls)
        return
    if isinstance(a, type_link_old.TProj) and isinstance(b, type_link_old.TProj):
        if a.trait_name != b.trait_name or a.assoc_name != b.assoc_name:
            raise _UnificationFailure()
        _unify(a.target, b.target, subst, impls)
        return
    raise _UnificationFailure()


def _instantiate(scheme: type_link_old.Scheme) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
    """Instantiate a scheme's quantified variables with fresh unification variables."""
    mapping = {name: type_link_old.TVar(_fresh_name()) for name in scheme.quantified}
    body = _subst_term(scheme.body, mapping)
    constraints = [
        type_link_old.TraitConstraint(constraint.trait_name, _subst_term(constraint.target, mapping))
        for constraint in scheme.constraints
    ]
    return body, constraints


def _env_free_vars(env: Sequence[type_link_old.Scheme]) -> set[str]:
    """Collect free type variables across a collection of schemes."""
    names: set[str] = set()
    for scheme in env:
        names |= _free_type_vars(scheme.body)
        for constraint in scheme.constraints:
            names |= _free_type_vars(constraint.target)
        names -= set(scheme.quantified)
    return names


def _supertrait_names(trait_name: str, traits: dict[str, type_link_old.TraitDef]) -> set[str]:
    """Compute the transitive supertrait closure of a trait."""
    result: set[str] = set()
    pending = [trait_name]
    while pending:
        current = pending.pop()
        for supertrait in traits[current].supertraits:
            if supertrait not in result:
                result.add(supertrait)
                pending.append(supertrait)
    return result


def _entails(
    bounds: Sequence[type_link_old.TraitConstraint],
    constraint: type_link_old.TraitConstraint,
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[type_link_old.TraitImpl],
    seen: frozenset[tuple[str, tuple[object, ...]]],
) -> bool:
    """Decide whether bounds entail a constraint via supertraits and recursive impl discharge."""
    key = (constraint.trait_name, _term_key(_canonical(constraint.target)))
    if key in seen:
        return False
    for bound in bounds:
        if _canonical(bound.target) != _canonical(constraint.target):
            continue
        if bound.trait_name == constraint.trait_name:
            return True
        if constraint.trait_name in _supertrait_names(bound.trait_name, traits):
            return True
    for impl in impls:
        if impl.trait_name != constraint.trait_name:
            continue
        head, impl_bounds, _ = _freshen_impl(impl)
        matched = _match_pattern(head, constraint.target)
        if matched is None:
            continue
        if all(
            _entails(
                bounds,
                type_link_old.TraitConstraint(bound.trait_name, _subst_term(bound.target, matched)),
                traits,
                impls,
                seen | {key},
            )
            for bound in impl.bounds
        ):
            return True
    return False


def _satisfies(
    constraint: type_link_old.TraitConstraint,
    impls: Sequence[type_link_old.TraitImpl],
    seen: frozenset[tuple[str, tuple[object, ...]]] = frozenset(),
) -> bool:
    """Recursively discharge a ground constraint through visible implementation bounds."""
    key = (constraint.trait_name, _term_key(_canonical(constraint.target)))
    if key in seen:
        return False
    for impl in impls:
        if impl.trait_name != constraint.trait_name:
            continue
        head, impl_bounds, _ = _freshen_impl(impl)
        matched = _match_pattern(head, constraint.target)
        if matched is None:
            continue
        satisfied = True
        for bound in impl_bounds:
            instantiated = type_link_old.TraitConstraint(bound.trait_name, _subst_term(bound.target, matched))
            if not _satisfies(instantiated, impls, seen | {key}):
                satisfied = False
                break
        if satisfied:
            return True
    return False


def _generalize(
    body: type_link_old.TypeTerm,
    constraints: Sequence[type_link_old.TraitConstraint],
    env: Sequence[type_link_old.Scheme],
    scope: _Scope,
) -> type_link_old.Scheme:
    """Generalize a type with its constraints, discharging ground requirements."""
    body_vars = _free_type_vars(body)
    env_vars = _env_free_vars(env)
    quantified = body_vars - env_vars
    kept: list[type_link_old.TraitConstraint] = []
    for constraint in constraints:
        resolved = constraint.target
        if not _free_type_vars(resolved):
            if not _satisfies(type_link_old.TraitConstraint(constraint.trait_name, resolved), scope.impls):
                raise type_link_old.TraitCoherenceError(
                    "constraint has no matching implementation", scope.module_id, constraint.trait_name
                )
            continue
        if _free_type_vars(resolved) - body_vars - env_vars:
            raise type_link_old.TraitCoherenceError(
                "generalized constraint is ambiguous", scope.module_id, constraint.trait_name
            )
        redundant = False
        for existing in list(kept):
            if not isinstance(existing.target, type_link_old.TVar) or not isinstance(resolved, type_link_old.TVar):
                continue
            if existing.target.name != resolved.name:
                continue
            if constraint.trait_name in _supertrait_names(existing.trait_name, scope.traits):
                redundant = True
                break
            if existing.trait_name in _supertrait_names(constraint.trait_name, scope.traits):
                kept.remove(existing)
        if redundant:
            continue
        kept.append(type_link_old.TraitConstraint(constraint.trait_name, resolved))
    scheme = type_link_old.Scheme(tuple(sorted(quantified)), _canonical(body), _canonical_constraints(kept))
    return _alpha_normalize(scheme)


def _alpha_normalize(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    """Alpha-normalize a scheme by canonical constraint ordering and sequential renaming."""
    body = _canonical(scheme.body)
    constraints = _canonical_constraints(scheme.constraints)
    ordered: list[str] = []
    _collect_vars(body, ordered)
    for constraint in constraints:
        _collect_vars(constraint.target, ordered)
    quantified = [name for name in ordered if name in set(scheme.quantified)]
    mapping: dict[str, type_link_old.TypeTerm] = {name: type_link_old.TVar(f"t{index}") for index, name in enumerate(quantified)}
    renamed = tuple(f"t{index}" for index in range(len(quantified)))
    return type_link_old.Scheme(
        renamed,
        _subst_term(body, mapping),
        tuple(
            type_link_old.TraitConstraint(constraint.trait_name, _subst_term(constraint.target, mapping))
            for constraint in constraints
        ),
    )


def _is_value(expr: type_link_old.Expr) -> bool:
    """Classify an expression as an ML syntactic value."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_value(field) for _, field in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_value(expr.value) and _is_value(expr.body)
    return False


def _infer(
    expr: type_link_old.Expr,
    env: dict[str, type_link_old.Scheme],
    mono: dict[str, type_link_old.TypeTerm],
    constraints: list[type_link_old.TraitConstraint],
    subst: dict[str, type_link_old.TypeTerm],
    scope: _Scope,
    binding_name: str,
) -> type_link_old.TypeTerm:
    """Infer the principal type of an expression under an environment."""
    if isinstance(expr, type_link_old.Var):
        local = mono.get(expr.name)
        if local is not None:
            return _subst_term(local, subst)
        scheme = env.get(expr.name)
        if scheme is None:
            raise type_link_old.TypeCheckError("unbound variable", scope.module_id, binding_name)
        body, emitted = _instantiate(scheme)
        constraints.extend(emitted)
        return body
    if isinstance(expr, type_link_old.Lit):
        return type_link_old.TCon(expr.kind)
    if isinstance(expr, type_link_old.Lam):
        parameter = type_link_old.TVar(_fresh_name())
        inner_mono = dict(mono)
        inner_mono[expr.param] = parameter
        body_type = _infer(expr.body, env, inner_mono, constraints, subst, scope, binding_name)
        return type_link_old.TFun(_subst_term(parameter, subst), _subst_term(body_type, subst))
    if isinstance(expr, type_link_old.App):
        start = len(constraints)
        function_type = _infer(expr.func, env, mono, constraints, subst, scope, binding_name)
        argument_type = _infer(expr.arg, env, mono, constraints, subst, scope, binding_name)
        result = type_link_old.TVar(_fresh_name())
        try:
            _unify(function_type, type_link_old.TFun(argument_type, result), subst, scope.impls)
        except _UnificationFailure:
            del constraints[start:]
            raise type_link_old.TypeCheckError("function application mismatch", scope.module_id, binding_name)
        return result
    if isinstance(expr, type_link_old.Let):
        start = len(constraints)
        value_type = _infer(expr.value, env, mono, constraints, subst, scope, binding_name)
        resolved_value = _subst_term(value_type, subst)
        inner_env = dict(env)
        inner_mono = dict(mono)
        inner_mono.pop(expr.name, None)
        if _is_value(expr.value):
            emitted = constraints[start:]
            del constraints[start:]
            mono_schemes = [type_link_old.Scheme((), term, ()) for term in inner_mono.values()]
            inner_env[expr.name] = _generalize(resolved_value, emitted, list(env.values()) + mono_schemes, scope)
        else:
            inner_env[expr.name] = type_link_old.Scheme((), _canonical(resolved_value), ())
        return _infer(expr.body, inner_env, inner_mono, constraints, subst, scope, binding_name)
    if isinstance(expr, type_link_old.Record):
        if _record_has_duplicate_fields([(name, type_link_old.TVar("_")) for name, _ in expr.fields]):
            raise type_link_old.TypeCheckError("record literal has duplicate fields", scope.module_id, binding_name)
        fields: list[tuple[str, type_link_old.TypeTerm]] = []
        for name, field in expr.fields:
            fields.append((name, _infer(field, env, mono, constraints, subst, scope, binding_name)))
        return type_link_old.TRecord(tuple(sorted(fields, key=lambda item: item[0])))
    if isinstance(expr, type_link_old.FieldAccess):
        target = _infer(expr.target, env, mono, constraints, subst, scope, binding_name)
        resolved = _subst_term(target, subst)
        if isinstance(resolved, type_link_old.TRecord):
            for name, field in resolved.fields:
                if name == expr.field_name:
                    return field
            raise type_link_old.TypeCheckError("missing record field", scope.module_id, binding_name)
        if isinstance(resolved, type_link_old.TVar):
            field_type = type_link_old.TVar(_fresh_name())
            _unify(resolved, type_link_old.TRecord(((expr.field_name, field_type),)), subst, scope.impls)
            return field_type
        raise type_link_old.TypeCheckError("record field access on non-record", scope.module_id, binding_name)
    if isinstance(expr, type_link_old.TraitMethodCall):
        trait = scope.traits.get(expr.trait_name)
        if trait is None:
            raise type_link_old.TraitCoherenceError("trait is not visible", scope.module_id, expr.trait_name)
        signature = next((method for method in trait.methods if method.name == expr.method_name), None)
        if signature is None:
            raise type_link_old.TypeCheckError("trait method is not declared", scope.module_id, binding_name)
        receiver_type = _infer(expr.receiver, env, mono, constraints, subst, scope, binding_name)
        mapping = {trait.type_param: _subst_term(receiver_type, subst)}
        parameters = [_subst_term(parameter, mapping) for parameter in signature.params]
        result_type = _subst_term(signature.ret, mapping)
        if len(parameters) != len(expr.args):
            raise type_link_old.TypeCheckError("trait method arity mismatch", scope.module_id, binding_name)
        for argument, parameter in zip(expr.args, parameters):
            argument_type = _infer(argument, env, mono, constraints, subst, scope, binding_name)
            try:
                _unify(parameter, argument_type, subst, scope.impls)
            except _UnificationFailure:
                raise type_link_old.TypeCheckError("trait method argument mismatch", scope.module_id, binding_name)
        constraints.append(type_link_old.TraitConstraint(trait.name, _subst_term(receiver_type, subst)))
        return result_type
    return unreachable("unsupported expression")


def _free_names(expr: type_link_old.Expr) -> set[str]:
    """Collect free variable names referenced by an expression."""
    if isinstance(expr, type_link_old.Var):
        return {expr.name}
    if isinstance(expr, type_link_old.Lit):
        return set()
    if isinstance(expr, type_link_old.Lam):
        return _free_names(expr.body) - {expr.param}
    if isinstance(expr, type_link_old.App):
        return _free_names(expr.func) | _free_names(expr.arg)
    if isinstance(expr, type_link_old.Let):
        return _free_names(expr.value) | (_free_names(expr.body) - {expr.name})
    if isinstance(expr, type_link_old.Record):
        names: set[str] = set()
        for _, field in expr.fields:
            names |= _free_names(field)
        return names
    if isinstance(expr, type_link_old.FieldAccess):
        return _free_names(expr.target)
    if isinstance(expr, type_link_old.TraitMethodCall):
        names = _free_names(expr.receiver)
        for argument in expr.args:
            names |= _free_names(argument)
        return names
    return unreachable("unknown expression")


def _strongly_connected(bindings: Sequence[type_link_old.BindingDef]) -> list[list[str]]:
    """Partition bindings into dependency-order Tarjan strongly connected components."""
    by_name = {binding.name: binding for binding in bindings}
    order = {binding.name: index for index, binding in enumerate(bindings)}
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[list[str]] = []
    counter = itertools.count()

    def visit(name: str) -> None:
        index[name] = next(counter)
        low[name] = index[name]
        stack.append(name)
        on_stack.add(name)
        for reference in sorted(_free_names(by_name[name].expr)):
            if reference not in by_name:
                continue
            if reference not in index:
                visit(reference)
                low[name] = min(low[name], low[reference])
            elif reference in on_stack:
                low[name] = min(low[name], index[reference])
        if low[name] == index[name]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == name:
                    break
            components.append(sorted(component, key=lambda item: order[item]))

    for binding in bindings:
        if binding.name not in index:
            visit(binding.name)
    return components


def _topological_order(modules: dict[str, type_link_old.ModuleDef]) -> list[str]:
    """Order module identifiers dependency-first with deterministic tie-breaking."""
    indegree = {module_id: len(set(module.imports)) for module_id, module in modules.items()}
    dependents: dict[str, list[str]] = {module_id: [] for module_id in modules}
    for module_id, module in modules.items():
        for imported in set(module.imports):
            dependents[imported].append(module_id)
    ready = [module_id for module_id, degree in indegree.items() if degree == 0]
    heapq.heapify(ready)
    ordered: list[str] = []
    while ready:
        current = heapq.heappop(ready)
        ordered.append(current)
        for dependent in dependents[current]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                heapq.heappush(ready, dependent)
    return ordered


def _find_cycle(modules: dict[str, type_link_old.ModuleDef]) -> tuple[str, ...] | None:
    """Return one directed import cycle in the module graph, if any."""
    color: dict[str, int] = {}
    path: list[str] = []

    def visit(module_id: str) -> tuple[str, ...] | None:
        color[module_id] = 1
        path.append(module_id)
        for imported in modules[module_id].imports:
            state = color.get(imported, 0)
            if state == 1:
                cycle = path[path.index(imported):]
                return (*cycle, imported)
            if state == 0:
                found = visit(imported)
                if found is not None:
                    return found
        path.pop()
        color[module_id] = 2
        return None

    for module_id in sorted(modules):
        if color.get(module_id, 0) == 0:
            found = visit(module_id)
            if found is not None:
                return found
    return None


def _import_closure(modules: dict[str, type_link_old.ModuleDef], module_id: str) -> set[str]:
    """Collect all modules transitively imported by a module."""
    seen: set[str] = set()
    pending = list(modules[module_id].imports)
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        pending.extend(modules[current].imports)
    return seen


def _transitive_dependents(modules: dict[str, type_link_old.ModuleDef], module_id: str) -> set[str]:
    """Collect all modules transitively importing a given module."""
    seen: set[str] = set()
    pending = [module_id]
    while pending:
        current = pending.pop()
        for other_id, other in modules.items():
            if current in other.imports and other_id not in seen:
                seen.add(other_id)
                pending.append(other_id)
    return seen


def _visible_traits(modules: dict[str, type_link_old.ModuleDef], module_id: str) -> dict[str, type_link_old.TraitDef]:
    """Collect traits declared anywhere in a module's transitive import closure."""
    traits: dict[str, type_link_old.TraitDef] = {}
    for current in [module_id, *sorted(_import_closure(modules, module_id))]:
        for trait in modules[current].traits:
            traits.setdefault(trait.name, trait)
    return traits


def _visible_impls(modules: dict[str, type_link_old.ModuleDef], module_id: str) -> tuple[type_link_old.TraitImpl, ...]:
    """Collect implementations across the transitive import closure."""
    impls: list[type_link_old.TraitImpl] = []
    for current in [module_id, *sorted(_import_closure(modules, module_id))]:
        impls.extend(modules[current].impls)
    return tuple(impls)


def _check_trait_definitions(traits: dict[str, type_link_old.TraitDef]) -> None:
    """Verify visible traits declare unique members, records, and an acyclic supertrait graph."""
    for trait in traits.values():
        method_names = [method.name for method in trait.methods]
        if len(set(method_names)) != len(method_names):
            raise type_link_old.TraitCoherenceError("trait declares duplicate methods", "", trait.name)
        if len(set(trait.assoc_types)) != len(trait.assoc_types):
            raise type_link_old.TraitCoherenceError("trait declares duplicate associated types", "", trait.name)
        for method in trait.methods:
            for parameter in method.params:
                _check_record_well_formed(parameter, "", trait.name)
            _check_record_well_formed(method.ret, "", trait.name)
    for trait in traits.values():
        pending = [trait.name]
        seen: set[str] = set()
        while pending:
            current = pending.pop()
            for supertrait in traits[current].supertraits:
                if supertrait not in traits:
                    raise type_link_old.TraitCoherenceError(
                        "supertrait is not declared in the visible closure", "", trait.name
                    )
                if supertrait == trait.name:
                    raise type_link_old.TraitCoherenceError("supertrait graph is cyclic", "", trait.name)
                if supertrait not in seen:
                    seen.add(supertrait)
                    pending.append(supertrait)


def _check_impls(
    module: type_link_old.ModuleDef,
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[type_link_old.TraitImpl],
) -> None:
    """Verify bounded impl well-formedness, orphan legality, and supertrait entailment."""
    declared_traits = {trait.name for trait in module.traits}
    for impl in module.impls:
        trait = traits.get(impl.trait_name)
        if trait is None:
            raise type_link_old.TraitCoherenceError(
                "implementation references an invisible trait", module.module_id, impl.trait_name
            )
        _check_record_well_formed(impl.head, module.module_id, impl.trait_name)
        head_vars = _free_type_vars(impl.head)
        for bound in impl.bounds:
            if bound.trait_name not in traits:
                raise type_link_old.TraitCoherenceError(
                    "bound references an invisible trait", module.module_id, impl.trait_name
                )
            if not _free_type_vars(bound.target) <= head_vars:
                raise type_link_old.TraitCoherenceError(
                    "bound mentions variables outside the impl head", module.module_id, impl.trait_name
                )
            _check_record_well_formed(bound.target, module.module_id, impl.trait_name)
        binding_names = [name for name, _ in impl.assoc_bindings]
        if len(set(binding_names)) != len(binding_names) or set(binding_names) != set(trait.assoc_types):
            raise type_link_old.TraitCoherenceError(
                "associated type bindings do not match the trait", module.module_id, impl.trait_name
            )
        for _, binding in impl.assoc_bindings:
            _check_record_well_formed(binding, module.module_id, impl.trait_name)
        if impl.trait_name not in declared_traits:
            legal = isinstance(impl.head, type_link_old.TCon) and impl.head.name in set(module.type_decls)
            if not legal:
                raise type_link_old.TraitCoherenceError(
                    "orphan implementation is not legal", module.module_id, impl.trait_name
                )
        for supertrait in _supertrait_names(impl.trait_name, traits):
            matched: dict[str, type_link_old.TypeTerm] | None = None
            candidate: type_link_old.TraitImpl | None = None
            chosen_bounds: tuple[type_link_old.TraitConstraint, ...] = ()
            for possible in impls:
                if possible.trait_name != supertrait:
                    continue
                head, candidate_bounds, _ = _freshen_impl(possible)
                matched = _match_pattern(head, impl.head)
                if matched is not None:
                    chosen_bounds = candidate_bounds
                    candidate = possible
                    break
            if candidate is None or matched is None:
                raise type_link_old.TraitCoherenceError(
                    "supertrait lacks a matching implementation", module.module_id, impl.trait_name
                )
            for bound in chosen_bounds:
                instantiated = type_link_old.TraitConstraint(bound.trait_name, _subst_term(bound.target, matched))
                if not _entails(impl.bounds, instantiated, traits, impls, frozenset()):
                    raise type_link_old.TraitCoherenceError(
                        "supertrait bounds are not entailed", module.module_id, impl.trait_name
                    )


def _check_overlap(impls: Sequence[type_link_old.TraitImpl]) -> None:
    """Reject visible implementations of the same trait whose freshened heads unify."""
    for left_index, left in enumerate(impls):
        for right in impls[left_index + 1:]:
            if left.trait_name != right.trait_name:
                continue
            try:
                _unify(_freshen(left.head), _freshen(right.head), {}, impls)
            except _UnificationFailure:
                continue
            raise type_link_old.TraitCoherenceError("overlapping implementations are forbidden", "", left.trait_name)


def _validate_module(
    module: type_link_old.ModuleDef,
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[type_link_old.TraitImpl],
) -> None:
    """Run all trait coherence checks for a module against its visible closure."""
    _check_trait_definitions(traits)
    _check_impls(module, traits, impls)
    _check_overlap(impls)


def _check_module_types(
    module: type_link_old.ModuleDef,
    imported_schemes: dict[str, type_link_old.Scheme],
    scope: _Scope,
) -> dict[str, type_link_old.Scheme]:
    """Infer and generalize every top-level binding of a module."""
    by_name: dict[str, type_link_old.BindingDef] = {}
    for binding in module.bindings:
        if binding.name in by_name:
            raise type_link_old.TypeCheckError("duplicate binding name", module.module_id, binding.name)
        by_name[binding.name] = binding
    env: dict[str, type_link_old.Scheme] = dict(imported_schemes)
    exported: dict[str, type_link_old.Scheme] = {}
    subst: dict[str, type_link_old.TypeTerm] = {}
    for component in _strongly_connected(module.bindings):
        placeholders = {name: type_link_old.TVar(_fresh_name()) for name in component}
        mono: dict[str, type_link_old.TypeTerm] = dict(placeholders)
        component_constraints: dict[str, list[type_link_old.TraitConstraint]] = {}
        for name in component:
            constraints: list[type_link_old.TraitConstraint] = []
            component_constraints[name] = constraints
            inferred = _infer(by_name[name].expr, env, mono, constraints, subst, scope, name)
            try:
                _unify(placeholders[name], inferred, subst, scope.impls)
            except _UnificationFailure:
                raise type_link_old.TypeCheckError("binding type does not unify", module.module_id, name)
        for name in component:
            resolved = _subst_term(placeholders[name], subst)
            emitted = [
                type_link_old.TraitConstraint(constraint.trait_name, _subst_term(constraint.target, subst))
                for constraint in component_constraints[name]
            ]
            if not _is_value(by_name[name].expr):
                remaining = _free_type_vars(resolved) - _env_free_vars(list(env.values()))
                if remaining:
                    raise type_link_old.TypeCheckError(
                        "expansive binding leaves free type variables", module.module_id, name
                    )
            scheme = _generalize(resolved, emitted, list(env.values()), scope)
            env[name] = scheme
            exported[name] = scheme
    return exported


def _scheme_key(scheme: type_link_old.Scheme) -> tuple[object, ...]:
    """Produce a deterministic key for a normalized scheme."""
    return (
        scheme.quantified,
        _term_key(scheme.body),
        tuple((constraint.trait_name, _term_key(constraint.target)) for constraint in scheme.constraints),
    )


def _trait_key(trait: type_link_old.TraitDef) -> tuple[object, ...]:
    """Produce a deterministic canonical key for a trait declaration."""
    methods = tuple(
        sorted(
            (
                method.name,
                tuple(_term_key(_canonical(parameter)) for parameter in method.params),
                _term_key(_canonical(method.ret)),
            )
            for method in trait.methods
        )
    )
    return (trait.name, tuple(sorted(trait.supertraits)), methods, tuple(sorted(trait.assoc_types)))


def _impl_key(impl: type_link_old.TraitImpl) -> tuple[object, ...]:
    """Produce a deterministic canonical key covering an implementation's full meaning."""
    ordered: list[str] = []
    _collect_vars(impl.head, ordered)
    for bound in impl.bounds:
        _collect_vars(bound.target, ordered)
    for _, term in impl.assoc_bindings:
        _collect_vars(term, ordered)
    mapping: dict[str, type_link_old.TypeTerm] = {
        name: type_link_old.TVar(f"t{index}") for index, name in enumerate(ordered)
    }
    head = _term_key(_subst_term(impl.head, mapping))
    bounds = tuple(
        sorted((bound.trait_name, _term_key(_subst_term(bound.target, mapping))) for bound in impl.bounds)
    )
    assoc = tuple(
        sorted((name, _term_key(_subst_term(term, mapping))) for name, term in impl.assoc_bindings)
    )
    return (impl.trait_name, head, bounds, assoc)


def _module_digest(module: type_link_old.ModuleDef, schemes: dict[str, type_link_old.Scheme]) -> _Digest:
    """Compute a module's exported signature digest."""
    return _Digest(
        bindings=tuple(sorted((name, _scheme_key(scheme)) for name, scheme in schemes.items())),
        type_decls=tuple(sorted(module.type_decls)),
        traits=tuple(sorted(_trait_key(trait) for trait in module.traits)),
        impls=tuple(sorted(_impl_key(impl) for impl in module.impls)),
    )


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker, InTier[SystemTier]):
    """In-memory incremental type checker, coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, type_link_old.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._counts: dict[str, int] = {}
        self._schemes: dict[str, dict[str, type_link_old.Scheme]] = {}
        self._certs: dict[str, _Certification] = {}
        self._versions: dict[str, int] = {}

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link_old.DuplicateModuleError("module identifier is already registered", module.module_id)
        if module.module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports itself", (module.module_id, module.module_id)
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise type_link_old.MissingImportError("module imports an unregistered module", module.module_id, imported)
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._counts[module.module_id] = 0
        self._schemes[module.module_id] = {}
        self._versions[module.module_id] = 0
        self._certs.pop(module.module_id, None)

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module identifier is not registered", module.module_id)
        staged = dict(self._modules)
        staged[module.module_id] = module
        for imported in module.imports:
            if imported not in staged:
                raise type_link_old.MissingImportError("module imports an unregistered module", module.module_id, imported)
        cycle = _find_cycle(staged)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError("module imports form a cycle", cycle)
        self._modules[module.module_id] = module
        self._versions[module.module_id] += 1
        self._checked[module.module_id] = False
        for dependent in _transitive_dependents(self._modules, module.module_id):
            self._checked[dependent] = False

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module identifier is not registered", module_id)
        for other_id in sorted(self._modules):
            if other_id != module_id and module_id in self._modules[other_id].imports:
                raise type_link_old.MissingImportError("module is still imported", other_id, module_id)
        del self._modules[module_id]
        del self._checked[module_id]
        del self._counts[module_id]
        del self._schemes[module_id]
        del self._versions[module_id]
        self._certs.pop(module_id, None)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        modules = dict(self._modules)
        checked = dict(self._checked)
        counts = dict(self._counts)
        schemes = dict(self._schemes)
        certs = dict(self._certs)
        versions = dict(self._versions)
        for removal in removals:
            if removal not in modules:
                raise type_link_old.UnknownModuleError("module identifier is not registered", removal)
            del modules[removal]
            checked.pop(removal, None)
            counts.pop(removal, None)
            schemes.pop(removal, None)
            certs.pop(removal, None)
            versions.pop(removal, None)
        for module in upserts:
            modules[module.module_id] = module
            versions[module.module_id] = versions.get(module.module_id, 0) + 1
            checked[module.module_id] = False
            counts.setdefault(module.module_id, 0)
            schemes.setdefault(module.module_id, {})
            certs.pop(module.module_id, None)
            for dependent in _transitive_dependents(modules, module.module_id):
                checked[dependent] = False
        for current_id in sorted(modules):
            for imported in modules[current_id].imports:
                if imported not in modules:
                    raise type_link_old.MissingImportError(
                        "module imports an unregistered module", current_id, imported
                    )
        cycle = _find_cycle(modules)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError("module imports form a cycle", cycle)
        report = self._run_check(modules, checked, counts, schemes, certs, versions)
        self._modules = modules
        self._checked = checked
        self._counts = counts
        self._schemes = schemes
        self._certs = certs
        self._versions = versions
        return report

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        modules = dict(self._modules)
        checked = dict(self._checked)
        counts = dict(self._counts)
        schemes = dict(self._schemes)
        certs = dict(self._certs)
        versions = dict(self._versions)
        report = self._run_check(modules, checked, counts, schemes, certs, versions)
        self._checked = checked
        self._counts = counts
        self._schemes = schemes
        self._certs = certs
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module identifier is not registered", module_id)
        if not self._checked[module_id]:
            raise type_link_old.TypeCheckError("module is not checked", module_id, binding_name)
        scheme = self._schemes[module_id].get(binding_name)
        if scheme is None:
            raise type_link_old.TypeCheckError("binding is not exported", module_id, binding_name)
        return scheme

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module identifier is not registered", module_id)
        traits = _visible_traits(self._modules, module_id)
        if trait_name not in traits:
            raise type_link_old.TraitCoherenceError("trait is not visible", module_id, trait_name)
        impls = _visible_impls(self._modules, module_id)
        matches: list[type_link_old.TraitImpl] = []
        for impl in impls:
            if impl.trait_name != trait_name:
                continue
            try:
                _unify(_freshen(impl.head), target_type, {}, impls)
            except _UnificationFailure:
                continue
            matches.append(impl)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError("no unique implementation matches the target", module_id, trait_name)
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules))

    @override
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module identifier is not registered", module_id)
        return self._modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module identifier is not registered", module_id)
        return self._checked[module_id]

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module identifier is not registered", module_id)
        return self._counts[module_id]

    def _run_check(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        checked: dict[str, bool],
        counts: dict[str, int],
        schemes: dict[str, dict[str, type_link_old.Scheme]],
        certs: dict[str, _Certification],
        versions: dict[str, int],
    ) -> type_link_old.WorkspaceReport:
        """Execute incremental checking over a workspace state, mutating the given copies."""
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        for module_id in _topological_order(modules):
            certification = certs.get(module_id)
            if certification is not None and checked[module_id]:
                skipped_modules.append(module_id)
                continue
            closure = sorted(_import_closure(modules, module_id))
            current_dependencies = tuple(
                (dependency, certs[dependency].digest) for dependency in closure if dependency in certs
            )
            restorable = (
                certification is not None
                and versions[module_id] == certification.version
                and current_dependencies == certification.dependencies
            )
            if restorable:
                checked[module_id] = True
                skipped_modules.append(module_id)
                continue
            module = modules[module_id]
            traits = _visible_traits(modules, module_id)
            impls = _visible_impls(modules, module_id)
            scope = _Scope(module_id, traits, impls)
            _validate_module(module, traits, impls)
            imported_schemes: dict[str, type_link_old.Scheme] = {}
            for imported in module.imports:
                imported_schemes.update(schemes[imported])
            exported = _check_module_types(module, imported_schemes, scope)
            schemes[module_id] = exported
            certs[module_id] = _Certification(
                digest=_module_digest(module, exported),
                version=versions[module_id],
                dependencies=current_dependencies,
            )
            counts[module_id] += 1
            checked[module_id] = True
            checked_modules.append(module_id)
        total = sum(len(modules[module_id].bindings) for module_id in checked_modules)
        return type_link_old.WorkspaceReport(tuple(checked_modules), tuple(skipped_modules), total)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:15:42Z
# LAST_CHANGED: 2026-11-20T22:06:44Z
# CHANGES:
# - [2026-11-20T22:06:44Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:06:44Z
# CROSS_QA_AUDIT: 2026-11-20T22:15:42Z
# QA_AUDIT: 2026-11-20T22:06:44Z
# TEST_REQ_AUDIT: 2026-11-20T22:06:50Z
# --- END AUTOFAB METADATA ---

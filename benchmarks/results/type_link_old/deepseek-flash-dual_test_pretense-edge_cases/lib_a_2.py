# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261121_002155_deepseek-flash_type_link_old_dual_test_pretense
# Timestamp: 2026-11-21T00:21:55.740043+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_test_pretense
# Harness: dsh
# Run Index: 2
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 975,779
#   Cached Inbound Tokens:   146,564,220
#   Outbound Tokens:         811,071
#   Total Tokens:            148,351,070
#   Financial Cost ($USD):   $1.0727
#   Wall Clock Duration:     6202.34s
#   Step Latencies (s):      [75.0, 918.7, 105.4, 1103.5, 76.8, 211.8, 74.3, 284.5, 180.5, 159.2, 159.3, 84.8, 63.4, 31.5, 95.2, 149.4, 63.4, 31.7, 42.1, 175.2, 53.0, 42.2, 20.8, 984.1, 53.0, 42.1, 44.8, 31.7, 42.3, 20.8, 363.1, 74.5, 85.0, 23.3, 397.3, 128.2, 42.2, 23.4, 170.8, 63.5, 31.9, 64.2, 85.9, 42.6, 306.2, 74.3, 74.5, 52.9, 106.7, 53.1, 53.1, 63.6, 23.4, 63.7, 63.9, 52.9, 23.4, 20.9]
#   Role Execution Rounds:   cross_qa_tp_a: 8, cross_qa_tp_b: 6, dual_baseline_a: 6, dual_pretense_baseline: 15, dual_pretense_spec_qa: 15, dual_spec_qa_a: 6, edge_cases: 2 (Total: 58)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       156
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Interface types and service protocol for incremental Hindley-Milner type linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Protocol, Sequence

from support.lib.framework import data_type, operation, singleton_type, test_only, variant
from support.lib.lifecycle import Singleton, SystemTier


class TypeLinkError(Exception):
    """Base contract error for incremental type linking operations."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


class UnknownModuleError(TypeLinkError):
    """Raised when referencing an unregistered module identifier."""

    def __init__(self, message: str, module_id: str) -> None:
        super().__init__(message)
        self.module_id = module_id


class DuplicateModuleError(TypeLinkError):
    """Raised when registering a module identifier that already exists."""

    def __init__(self, message: str, module_id: str) -> None:
        super().__init__(message)
        self.module_id = module_id


class ModuleDependencyCycleError(TypeLinkError):
    """Raised when module imports form a directed dependency cycle."""

    def __init__(self, message: str, cycle: tuple[str, ...]) -> None:
        super().__init__(message)
        self.cycle = cycle


class MissingImportError(TypeLinkError):
    """Raised when a module declares an unregistered import or a required module is still imported."""

    def __init__(self, message: str, module_id: str, missing_import: str) -> None:
        super().__init__(message)
        self.module_id = module_id
        self.missing_import = missing_import


class TypeCheckError(TypeLinkError):
    """Raised when Hindley-Milner type inference, unification, or binding lookup fails."""

    def __init__(self, message: str, module_id: str, binding_name: str) -> None:
        super().__init__(message)
        self.module_id = module_id
        self.binding_name = binding_name


class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, orphan rules, supertrait entailment, or overlap checks fail."""

    def __init__(self, message: str, module_id: str, trait_name: str) -> None:
        super().__init__(message)
        self.module_id = module_id
        self.trait_name = trait_name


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
# LAST_CLEANED: 2026-11-21T01:50:32Z
# LAST_CHANGED: 2026-11-21T01:50:32Z
# CHANGES:
# - [2026-11-21T01:50:32Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:50:32Z
# QA_AUDIT: 2026-11-21T01:50:32Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""Declarative Hindley-Milner type algebra, unification, and trait coherence laws.

This module realizes the external mechanics described by the type linker
specification: free type variables, substitution congruence, unification with
occurs-check finiteness, associated type projection normalization, constraint
reduction, canonical alpha-normalization, and trait coherence verification.
"""

from __future__ import annotations

from typing import Callable, Sequence, cast

from . import type_link_old


class _UnificationError(Exception):
    """Internal signal that two type terms fail to unify."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def free_type_vars(term: type_link_old.TypeTerm) -> set[str]:
    """Return the set of type variable names occurring anywhere in a term."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        collected: set[str] = set()
        for arg in term.args:
            collected |= free_type_vars(arg)
        return collected
    if isinstance(term, type_link_old.TFun):
        return free_type_vars(term.param) | free_type_vars(term.ret)
    if isinstance(term, type_link_old.TRecord):
        collected = set()
        for _, field_type in term.fields:
            collected |= free_type_vars(field_type)
        return collected
    projection = cast(type_link_old.TProj, term)
    return free_type_vars(projection.target)


def free_constraint_vars(constraint: type_link_old.TraitConstraint) -> set[str]:
    """Return the free type variables occurring in a trait constraint."""
    return free_type_vars(constraint.target)


def free_scheme_vars(scheme: type_link_old.Scheme) -> set[str]:
    """Return the free type variables occurring in a scheme outside its quantifiers."""
    variables = free_type_vars(scheme.body)
    for constraint in scheme.constraints:
        variables |= free_constraint_vars(constraint)
    return variables - set(scheme.quantified)


def apply_substitution(
    term: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
) -> type_link_old.TypeTerm:
    """Apply a substitution homomorphically over every type term constructor."""
    if isinstance(term, type_link_old.TVar):
        replacement = subst.get(term.name)
        if replacement is None:
            return term
        return apply_substitution(replacement, subst)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(apply_substitution(arg, subst) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            apply_substitution(term.param, subst),
            apply_substitution(term.ret, subst),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, apply_substitution(field_type, subst)) for name, field_type in term.fields)
        )
    projection = cast(type_link_old.TProj, term)
    return type_link_old.TProj(
        apply_substitution(projection.target, subst),
        projection.trait_name,
        projection.assoc_name,
    )


def rename_variables(
    term: type_link_old.TypeTerm,
    mapping: dict[str, str],
) -> type_link_old.TypeTerm:
    """Rename type variables according to a variable-name mapping."""
    if isinstance(term, type_link_old.TVar):
        return type_link_old.TVar(mapping.get(term.name, term.name))
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(rename_variables(arg, mapping) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            rename_variables(term.param, mapping),
            rename_variables(term.ret, mapping),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, rename_variables(field_type, mapping)) for name, field_type in term.fields)
        )
    projection = cast(type_link_old.TProj, term)
    return type_link_old.TProj(
        rename_variables(projection.target, mapping),
        projection.trait_name,
        projection.assoc_name,
    )


def canonical_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Sort record fields recursively into their canonical order."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(canonical_term(arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(canonical_term(term.param), canonical_term(term.ret))
    if isinstance(term, type_link_old.TRecord):
        sorted_fields = tuple(
            sorted(
                ((name, canonical_term(field_type)) for name, field_type in term.fields),
                key=lambda field: field[0],
            )
        )
        return type_link_old.TRecord(sorted_fields)
    projection = cast(type_link_old.TProj, term)
    return type_link_old.TProj(
        canonical_term(projection.target),
        projection.trait_name,
        projection.assoc_name,
    )


def _collect_variables(term: type_link_old.TypeTerm, order: list[str]) -> None:
    if isinstance(term, type_link_old.TVar):
        if term.name not in order:
            order.append(term.name)
        return
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _collect_variables(arg, order)
        return
    if isinstance(term, type_link_old.TFun):
        _collect_variables(term.param, order)
        _collect_variables(term.ret, order)
        return
    if isinstance(term, type_link_old.TRecord):
        for _, field_type in term.fields:
            _collect_variables(field_type, order)
        return
    _collect_variables(cast(type_link_old.TProj, term).target, order)


def alpha_normalize_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Rename free variables of a term in first-appearance order to t0, t1, ..."""
    canonical = canonical_term(term)
    ordered: list[str] = []
    _collect_variables(canonical, ordered)
    mapping = {name: f"t{index}" for index, name in enumerate(ordered)}
    return rename_variables(canonical, mapping)


def alpha_normalize_scheme(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    """Canonicalize record fields, constraint order, and quantified variable names."""
    body = canonical_term(scheme.body)
    constraints = tuple(
        sorted(
            (canonical_constraint(constraint) for constraint in scheme.constraints),
            key=lambda constraint: (constraint.trait_name, repr(constraint.target)),
        )
    )
    ordered: list[str] = []
    _collect_variables(body, ordered)
    for constraint in constraints:
        _collect_variables(constraint.target, ordered)
    quantified_set = set(scheme.quantified)
    appearance = [name for name in ordered if name in quantified_set]
    mapping = {name: f"t{index}" for index, name in enumerate(appearance)}
    renamed_body = rename_variables(body, mapping)
    renamed_constraints = tuple(
        type_link_old.TraitConstraint(constraint.trait_name, rename_variables(constraint.target, mapping))
        for constraint in constraints
    )
    return type_link_old.Scheme(
        tuple(mapping[name] for name in appearance),
        renamed_body,
        renamed_constraints,
    )


def canonical_trait_def(trait: type_link_old.TraitDef) -> tuple[object, ...]:
    """Produce a hashable canonical representation of a trait declaration."""
    methods = tuple(
        sorted(
            (
                method.name,
                tuple(canonical_term(param) for param in method.params),
                canonical_term(method.ret),
            )
            for method in trait.methods
        )
    )
    return (
        trait.name,
        trait.type_param,
        tuple(sorted(trait.supertraits)),
        methods,
        tuple(sorted(trait.assoc_types)),
    )


def canonical_impl_entry(impl: type_link_old.TraitImpl) -> tuple[str, type_link_old.TypeTerm]:
    """Produce the canonical exported digest entry for a trait implementation."""
    return (impl.trait_name, alpha_normalize_term(impl.head))


def canonical_constraint(constraint: type_link_old.TraitConstraint) -> type_link_old.TraitConstraint:
    """Canonicalize a trait constraint target."""
    return type_link_old.TraitConstraint(constraint.trait_name, canonical_term(constraint.target))


def _match_term(
    pattern: type_link_old.TypeTerm,
    target: type_link_old.TypeTerm,
    bound: dict[str, type_link_old.TypeTerm],
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
) -> bool:
    """Structurally match a pattern term against a target, binding pattern variables only."""
    if isinstance(pattern, type_link_old.TVar):
        existing = bound.get(pattern.name)
        if existing is None:
            bound[pattern.name] = target
            return True
        return _match_term(existing, target, bound, impls, traits, module_id)
    resolved = normalize_term(target, {}, impls, traits, module_id)
    if isinstance(pattern, type_link_old.TCon):
        if not isinstance(resolved, type_link_old.TCon):
            return False
        if pattern.name != resolved.name or len(pattern.args) != len(resolved.args):
            return False
        return all(
            _match_term(left, right, bound, impls, traits, module_id)
            for left, right in zip(pattern.args, resolved.args)
        )
    if isinstance(pattern, type_link_old.TFun):
        if not isinstance(resolved, type_link_old.TFun):
            return False
        return _match_term(
            pattern.param, resolved.param, bound, impls, traits, module_id
        ) and _match_term(pattern.ret, resolved.ret, bound, impls, traits, module_id)
    if isinstance(pattern, type_link_old.TRecord):
        if not isinstance(resolved, type_link_old.TRecord):
            return False
        pattern_names = [name for name, _ in pattern.fields]
        target_names = [name for name, _ in resolved.fields]
        if len(set(target_names)) != len(target_names):
            return False
        if set(pattern_names) != set(target_names):
            return False
        pattern_fields = dict(pattern.fields)
        target_fields = dict(resolved.fields)
        return all(
            _match_term(pattern_fields[name], target_fields[name], bound, impls, traits, module_id)
            for name in sorted(pattern_fields)
        )
    if not isinstance(resolved, type_link_old.TProj):
        return False
    projection = cast(type_link_old.TProj, pattern)
    if projection.trait_name != resolved.trait_name or projection.assoc_name != resolved.assoc_name:
        return False
    return _match_term(projection.target, resolved.target, bound, impls, traits, module_id)


def _match_head(
    pattern: type_link_old.TypeTerm,
    target: type_link_old.TypeTerm,
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
    counter: list[int],
) -> dict[str, type_link_old.TypeTerm] | None:
    """One-way pattern match a trait head against a target type term."""
    mapping: dict[str, str] = {}
    for variable in sorted(free_type_vars(pattern)):
        counter[0] += 1
        mapping[variable] = f"$match{counter[0]}"
    freshened = rename_variables(pattern, mapping)
    bound: dict[str, type_link_old.TypeTerm] = {}
    if not _match_term(freshened, target, bound, impls, traits, module_id):
        return None
    return {variable: bound[fresh_name] for variable, fresh_name in mapping.items()}


def normalize_term(
    term: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
    seen: frozenset[tuple[str, str, str]] = frozenset(),
) -> type_link_old.TypeTerm:
    """Apply a substitution and normalize associated type projections."""
    resolved = apply_substitution(term, subst)
    if isinstance(resolved, type_link_old.TVar):
        return resolved
    if isinstance(resolved, type_link_old.TCon):
        return type_link_old.TCon(
            resolved.name,
            tuple(normalize_term(arg, {}, impls, traits, module_id, seen) for arg in resolved.args),
        )
    if isinstance(resolved, type_link_old.TFun):
        return type_link_old.TFun(
            normalize_term(resolved.param, {}, impls, traits, module_id, seen),
            normalize_term(resolved.ret, {}, impls, traits, module_id, seen),
        )
    if isinstance(resolved, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                (name, normalize_term(field_type, {}, impls, traits, module_id, seen))
                for name, field_type in resolved.fields
            )
        )
    projection = cast(type_link_old.TProj, resolved)
    target = normalize_term(projection.target, {}, impls, traits, module_id, seen)
    key = (projection.trait_name, projection.assoc_name, repr(canonical_term(target)))
    if key in seen:
        raise type_link_old.TraitCoherenceError(
            f"cyclic associated type projection {projection.trait_name}.{projection.assoc_name}",
            module_id,
            projection.trait_name,
        )
    counter = [0]
    for impl in impls:
        if impl.trait_name != projection.trait_name:
            continue
        binding: type_link_old.TypeTerm | None = None
        for assoc_name, assoc_type in impl.assoc_bindings:
            if assoc_name == projection.assoc_name:
                binding = assoc_type
                break
        if binding is None:
            continue
        matched = _match_head(impl.head, target, impls, traits, module_id, counter)
        if matched is None:
            continue
        instantiated = apply_substitution(binding, matched)
        return normalize_term(instantiated, {}, impls, traits, module_id, seen | {key})
    return type_link_old.TProj(target, projection.trait_name, projection.assoc_name)


def _unify_record(
    left: type_link_old.TRecord,
    right: type_link_old.TRecord,
    subst: dict[str, type_link_old.TypeTerm],
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
) -> None:
    left_names = [name for name, _ in left.fields]
    right_names = [name for name, _ in right.fields]
    if len(set(left_names)) != len(left_names) or len(set(right_names)) != len(right_names):
        raise _UnificationError("record types must not contain duplicate field names")
    if set(left_names) != set(right_names):
        raise _UnificationError("record types must have identical field-name sets")
    left_fields = dict(left.fields)
    right_fields = dict(right.fields)
    for name in sorted(left_fields):
        unify(left_fields[name], right_fields[name], subst, impls, traits, module_id)


def unify(
    left: type_link_old.TypeTerm,
    right: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
) -> None:
    """Unify two type terms, extending the substitution in place."""
    left = normalize_term(left, subst, impls, traits, module_id)
    right = normalize_term(right, subst, impls, traits, module_id)
    if isinstance(left, type_link_old.TVar):
        if isinstance(right, type_link_old.TVar) and right.name == left.name:
            return
        if left.name in free_type_vars(right):
            raise _UnificationError(f"occurs check failed for type variable {left.name}")
        subst[left.name] = right
        return
    if isinstance(right, type_link_old.TVar):
        if right.name in free_type_vars(left):
            raise _UnificationError(f"occurs check failed for type variable {right.name}")
        subst[right.name] = left
        return
    if isinstance(left, type_link_old.TCon) and isinstance(right, type_link_old.TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise _UnificationError(f"cannot unify {left.name} with {right.name}")
        for left_arg, right_arg in zip(left.args, right.args):
            unify(left_arg, right_arg, subst, impls, traits, module_id)
        return
    if isinstance(left, type_link_old.TFun) and isinstance(right, type_link_old.TFun):
        unify(left.param, right.param, subst, impls, traits, module_id)
        unify(left.ret, right.ret, subst, impls, traits, module_id)
        return
    if isinstance(left, type_link_old.TRecord) and isinstance(right, type_link_old.TRecord):
        _unify_record(left, right, subst, impls, traits, module_id)
        return
    if isinstance(left, type_link_old.TProj) and isinstance(right, type_link_old.TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            raise _UnificationError("projections disagree on trait or associated type")
        unify(left.target, right.target, subst, impls, traits, module_id)
        return
    raise _UnificationError("type terms have incompatible shapes")


def instantiate_scheme(
    scheme: type_link_old.Scheme,
    fresh: Callable[[], str],
) -> tuple[type_link_old.TypeTerm, tuple[type_link_old.TraitConstraint, ...]]:
    """Instantiate quantified variables with distinct fresh unification variables."""
    mapping = {name: fresh() for name in scheme.quantified}
    body = rename_variables(scheme.body, mapping)
    constraints = tuple(
        type_link_old.TraitConstraint(
            constraint.trait_name,
            rename_variables(constraint.target, mapping),
        )
        for constraint in scheme.constraints
    )
    return body, constraints


def _trait_supertraits(name: str, traits: dict[str, type_link_old.TraitDef]) -> tuple[str, ...]:
    return traits[name].supertraits


def is_supertrait(
    possibility: str,
    trait_name: str,
    traits: dict[str, type_link_old.TraitDef],
) -> bool:
    """Return whether possibility is a transitive supertrait of trait_name."""
    pending = list(_trait_supertraits(trait_name, traits))
    visited: set[str] = set()
    while pending:
        current = pending.pop()
        if current == possibility:
            return True
        if current in visited:
            continue
        visited.add(current)
        pending.extend(_trait_supertraits(current, traits))
    return False


def _constraint_entailed(
    bound: type_link_old.TraitConstraint,
    context: Sequence[type_link_old.TraitConstraint],
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
    visiting: frozenset[tuple[str, str]],
    depth: int,
) -> bool:
    key = (bound.trait_name, repr(canonical_term(bound.target)))
    if key in visiting:
        raise type_link_old.TraitCoherenceError(
            f"cyclic trait constraint reduction for {bound.trait_name}",
            module_id,
            bound.trait_name,
        )
    if depth > 32:
        raise type_link_old.TraitCoherenceError(
            f"trait constraint reduction exceeded depth for {bound.trait_name}",
            module_id,
            bound.trait_name,
        )
    counter = [0]
    for candidate in context:
        if candidate.trait_name != bound.trait_name:
            continue
        try:
            unify(candidate.target, bound.target, {}, impls, traits, module_id)
        except _UnificationError:
            continue
        return True
    for candidate in context:
        if candidate.trait_name == bound.trait_name:
            continue
        if is_supertrait(bound.trait_name, candidate.trait_name, traits):
            try:
                unify(candidate.target, bound.target, {}, impls, traits, module_id)
            except _UnificationError:
                continue
            return True
    for impl in impls:
        if impl.trait_name != bound.trait_name:
            continue
        matched = _match_head(impl.head, bound.target, impls, traits, module_id, counter)
        if matched is None:
            continue
        all_entailed = True
        for implied in impl.bounds:
            instantiated = type_link_old.TraitConstraint(
                implied.trait_name,
                apply_substitution(implied.target, matched),
            )
            if not _constraint_entailed(
                instantiated,
                context,
                impls,
                traits,
                module_id,
                visiting | {key},
                depth + 1,
            ):
                all_entailed = False
                break
        if all_entailed:
            return True
    return False


def reduce_constraints(
    constraints: Sequence[type_link_old.TraitConstraint],
    quantified: Sequence[str],
    body: type_link_old.TypeTerm,
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
) -> tuple[type_link_old.TraitConstraint, ...]:
    """Reduce generalized and concrete constraints against visible implementations."""
    unique: list[type_link_old.TraitConstraint] = []
    for constraint in constraints:
        canonical = canonical_constraint(constraint)
        if canonical not in unique:
            unique.append(canonical)
    quantified_set = set(quantified)
    generalized: list[type_link_old.TraitConstraint] = []
    for constraint in unique:
        variables = free_constraint_vars(constraint)
        if variables & quantified_set:
            generalized.append(constraint)
        else:
            if not _constraint_entailed(
                constraint,
                (),
                impls,
                traits,
                module_id,
                frozenset(),
                0,
            ):
                raise type_link_old.TraitCoherenceError(
                    f"no implementation satisfies {constraint.trait_name}",
                    module_id,
                    constraint.trait_name,
                )
    kept: list[type_link_old.TraitConstraint] = []
    for constraint in generalized:
        redundant = False
        for other in generalized:
            if other is constraint:
                continue
            if other.target != constraint.target:
                continue
            if is_supertrait(constraint.trait_name, other.trait_name, traits):
                redundant = True
                break
        if not redundant:
            kept.append(constraint)
    return tuple(kept)


def _check_distinct_record_fields(
    term: type_link_old.TypeTerm,
    module_id: str,
    trait_name: str,
) -> None:
    if isinstance(term, type_link_old.TVar):
        return
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _check_distinct_record_fields(arg, module_id, trait_name)
        return
    if isinstance(term, type_link_old.TFun):
        _check_distinct_record_fields(term.param, module_id, trait_name)
        _check_distinct_record_fields(term.ret, module_id, trait_name)
        return
    if isinstance(term, type_link_old.TRecord):
        names = [name for name, _ in term.fields]
        if len(set(names)) != len(names):
            raise type_link_old.TraitCoherenceError(
                f"duplicate record field names in trait {trait_name}",
                module_id,
                trait_name,
            )
        for _, field_type in term.fields:
            _check_distinct_record_fields(field_type, module_id, trait_name)
        return
    _check_distinct_record_fields(cast(type_link_old.TProj, term).target, module_id, trait_name)


def _check_trait_definitions(
    visible_traits: Sequence[type_link_old.TraitDef],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
) -> None:
    for trait in visible_traits:
        method_names = [method.name for method in trait.methods]
        if len(set(method_names)) != len(method_names):
            raise type_link_old.TraitCoherenceError(
                f"duplicate method names on trait {trait.name}",
                module_id,
                trait.name,
            )
        if len(set(trait.assoc_types)) != len(trait.assoc_types):
            raise type_link_old.TraitCoherenceError(
                f"duplicate associated type names on trait {trait.name}",
                module_id,
                trait.name,
            )
        for supertrait in trait.supertraits:
            if supertrait not in traits:
                raise type_link_old.TraitCoherenceError(
                    f"unknown supertrait {supertrait} of {trait.name}",
                    module_id,
                    trait.name,
                )
        for method in trait.methods:
            for param in method.params:
                _check_distinct_record_fields(param, module_id, trait.name)
            _check_distinct_record_fields(method.ret, module_id, trait.name)
    for trait in visible_traits:
        pending: list[tuple[str, tuple[str, ...]]] = [(trait.name, ())]
        while pending:
            current, path = pending.pop()
            if current in path:
                raise type_link_old.TraitCoherenceError(
                    f"cyclic supertrait hierarchy at {current}",
                    module_id,
                    current,
                )
            for supertrait in _trait_supertraits(current, traits):
                pending.append((supertrait, path + (current,)))


def _check_impl_well_formedness(
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
) -> None:
    for impl in impls:
        _check_distinct_record_fields(impl.head, module_id, impl.trait_name)
        for bound in impl.bounds:
            _check_distinct_record_fields(bound.target, module_id, impl.trait_name)
            if bound.trait_name not in traits:
                raise type_link_old.TraitCoherenceError(
                    f"bound references unknown trait {bound.trait_name}",
                    module_id,
                    impl.trait_name,
                )
            if not free_type_vars(bound.target) <= free_type_vars(impl.head):
                raise type_link_old.TraitCoherenceError(
                    f"bound variable escapes implementation head for {impl.trait_name}",
                    module_id,
                    impl.trait_name,
                )
        assoc_names = [name for name, _ in impl.assoc_bindings]
        trait = traits.get(impl.trait_name)
        required = set(trait.assoc_types) if trait is not None else set()
        if len(set(assoc_names)) != len(assoc_names) or set(assoc_names) != required:
            raise type_link_old.TraitCoherenceError(
                f"associated type bindings do not match trait {impl.trait_name}",
                module_id,
                impl.trait_name,
            )
        for _, assoc_type in impl.assoc_bindings:
            _check_distinct_record_fields(assoc_type, module_id, impl.trait_name)


def _check_orphans(module: type_link_old.ModuleDef, module_id: str) -> None:
    for impl in module.impls:
        local_trait = impl.trait_name in {trait.name for trait in module.traits}
        local_head = isinstance(impl.head, type_link_old.TCon) and impl.head.name in set(module.type_decls)
        if not local_trait and not local_head:
            raise type_link_old.TraitCoherenceError(
                f"orphan implementation of trait {impl.trait_name}",
                module_id,
                impl.trait_name,
            )


def _fresh_head_mapping(
    head: type_link_old.TypeTerm,
    prefix: str,
    counter: list[int],
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for variable in sorted(free_type_vars(head)):
        counter[0] += 1
        mapping[variable] = f"{prefix}{counter[0]}"
    return mapping


def _heads_overlap(
    left: type_link_old.TraitImpl,
    right: type_link_old.TraitImpl,
    module_id: str,
) -> bool:
    counter = [0]
    freshened_left = rename_variables(
        left.head,
        _fresh_head_mapping(left.head, "$overlapLeft", counter),
    )
    freshened_right = rename_variables(
        right.head,
        _fresh_head_mapping(right.head, "$overlapRight", counter),
    )
    try:
        unify(freshened_left, freshened_right, {}, (), {}, module_id)
    except _UnificationError:
        return False
    return True


def _check_overlap(
    visible_impls: Sequence[type_link_old.TraitImpl],
    module_id: str,
) -> None:
    for left_index, left in enumerate(visible_impls):
        for right in visible_impls[left_index + 1 :]:
            if left.trait_name != right.trait_name:
                continue
            if _heads_overlap(left, right, module_id):
                raise type_link_old.TraitCoherenceError(
                    f"overlapping implementations of trait {left.trait_name}",
                    module_id,
                    left.trait_name,
                )


def _check_supertrait_entailment(
    impls_to_check: Sequence[type_link_old.TraitImpl],
    visible_impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, type_link_old.TraitDef],
    module_id: str,
) -> None:
    for impl in impls_to_check:
        trait = traits.get(impl.trait_name)
        if trait is None:
            continue
        for supertrait in trait.supertraits:
            counter = [0]
            satisfied = False
            for candidate in visible_impls:
                if candidate.trait_name != supertrait:
                    continue
                counter[0] += 1
                mapping = {
                    variable: f"$super{counter[0]}_{index}"
                    for index, variable in enumerate(sorted(free_type_vars(candidate.head)))
                }
                freshened = rename_variables(candidate.head, mapping)
                subst: dict[str, type_link_old.TypeTerm] = {}
                try:
                    unify(freshened, impl.head, subst, visible_impls, traits, module_id)
                except _UnificationError:
                    continue
                all_entailed = True
                for bound in candidate.bounds:
                    instantiated = type_link_old.TraitConstraint(
                        bound.trait_name,
                        apply_substitution(bound.target, subst),
                    )
                    if not _constraint_entailed(
                        instantiated,
                        impl.bounds,
                        visible_impls,
                        traits,
                        module_id,
                        frozenset(),
                        0,
                    ):
                        all_entailed = False
                        break
                if all_entailed:
                    satisfied = True
                    break
            if not satisfied:
                raise type_link_old.TraitCoherenceError(
                    f"missing entailed supertrait {supertrait} for {impl.trait_name}",
                    module_id,
                    impl.trait_name,
                )


def check_trait_coherence(
    module: type_link_old.ModuleDef,
    visible_traits: Sequence[type_link_old.TraitDef],
    visible_impls: Sequence[type_link_old.TraitImpl],
    module_id: str,
) -> None:
    """Verify the full trait coherence closure visible from a module."""
    traits: dict[str, type_link_old.TraitDef] = {}
    for trait in visible_traits:
        traits[trait.name] = trait
    _check_trait_definitions(visible_traits, traits, module_id)
    _check_impl_well_formedness(module.impls, traits, module_id)
    _check_orphans(module, module_id)
    _check_overlap(visible_impls, module_id)
    _check_supertrait_entailment(module.impls, visible_impls, traits, module_id)


def _referenced_bindings(expr: type_link_old.Expr, names: set[str]) -> set[str]:
    if isinstance(expr, type_link_old.Var):
        return {expr.name} & names
    if isinstance(expr, type_link_old.Lit):
        return set()
    if isinstance(expr, type_link_old.Lam):
        return _referenced_bindings(expr.body, names)
    if isinstance(expr, type_link_old.App):
        return _referenced_bindings(expr.func, names) | _referenced_bindings(expr.arg, names)
    if isinstance(expr, type_link_old.Let):
        return _referenced_bindings(expr.value, names) | _referenced_bindings(expr.body, names)
    if isinstance(expr, type_link_old.Record):
        collected: set[str] = set()
        for _, field_expr in expr.fields:
            collected |= _referenced_bindings(field_expr, names)
        return collected
    if isinstance(expr, type_link_old.FieldAccess):
        return _referenced_bindings(expr.target, names)
    call = cast(type_link_old.TraitMethodCall, expr)
    collected = _referenced_bindings(call.receiver, names)
    for arg in call.args:
        collected |= _referenced_bindings(arg, names)
    return collected


def top_level_dependencies(module: type_link_old.ModuleDef) -> dict[str, set[str]]:
    """Map each top-level binding to the sibling bindings its expression references."""
    names = {binding.name for binding in module.bindings}
    return {binding.name: _referenced_bindings(binding.expr, names) for binding in module.bindings}


def syntactic_value(expr: type_link_old.Expr) -> bool:
    """Return whether an expression is an ML syntactic value."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(syntactic_value(field_expr) for _, field_expr in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return syntactic_value(expr.value) and syntactic_value(expr.body)
    return False


def strongly_connected_components(
    dependencies: dict[str, set[str]],
) -> list[list[str]]:
    """Partition bindings into dependency-ordered strongly connected components."""
    index_counter = [0]
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def visit(node: str) -> None:
        indices[node] = index_counter[0]
        lowlinks[node] = index_counter[0]
        index_counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for dependency in sorted(dependencies[node]):
            if dependency not in indices:
                visit(dependency)
                lowlinks[node] = min(lowlinks[node], lowlinks[dependency])
            elif dependency in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[dependency])
        if lowlinks[node] == indices[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            components.append(sorted(component))

    for name in sorted(dependencies):
        if name not in indices:
            visit(name)
    return components

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T01:50:32Z
# LAST_CHANGED: 2026-11-21T01:50:32Z
# CHANGES:
# - [2026-11-21T01:50:32Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:50:32Z
# QA_AUDIT: 2026-11-21T01:50:32Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, linker, and trait coherence verifier."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Collection, Iterable, Sequence, cast

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import singleton

from . import type_link_old
from . import type_link_old_ext


@dataclass
class _Workspace:
    """Mutable bookkeeping for the registered module workspace."""

    modules: dict[str, type_link_old.ModuleDef] = field(default_factory=dict)
    checked: dict[str, bool] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    schemes: dict[str, dict[str, type_link_old.Scheme]] = field(default_factory=dict)
    signatures: dict[str, tuple[object, ...]] = field(default_factory=dict)
    dirty: set[str] = field(default_factory=set)
    invalidated: set[str] = field(default_factory=set)
    forced: set[str] = field(default_factory=set)


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._workspace = _Workspace()
        self._fresh_counter = 0
        self._subst: dict[str, type_link_old.TypeTerm] = {}
        self._module: type_link_old.ModuleDef | None = None
        self._module_id = ""
        self._current_binding = ""
        self._visible_impls: tuple[type_link_old.TraitImpl, ...] = ()
        self._visible_traits: dict[str, type_link_old.TraitDef] = {}
        self._gamma: dict[str, type_link_old.Scheme] = {}
        self._active = self._workspace

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        workspace = self._workspace
        module_id = module.module_id
        if module_id in workspace.modules:
            raise type_link_old.DuplicateModuleError(
                f"module {module_id} is already registered",
                module_id,
            )
        if module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                f"module {module_id} imports itself",
                (module_id,),
            )
        seen_imports: set[str] = set()
        for imported in module.imports:
            if imported in seen_imports:
                raise type_link_old.MissingImportError(
                    f"module {module_id} repeatedly imports {imported}",
                    module_id,
                    imported,
                )
            seen_imports.add(imported)
        for imported in module.imports:
            if imported not in workspace.modules:
                raise type_link_old.MissingImportError(
                    f"module {module_id} imports unregistered module {imported}",
                    module_id,
                    imported,
                )
        workspace.modules[module_id] = module
        workspace.checked[module_id] = False
        workspace.counts[module_id] = 0
        workspace.dirty.add(module_id)

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        workspace = self._workspace
        module_id = module.module_id
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        for imported in module.imports:
            if imported not in workspace.modules:
                raise type_link_old.MissingImportError(
                    f"module {module_id} imports unregistered module {imported}",
                    module_id,
                    imported,
                )
        seen_imports: set[str] = set()
        for imported in module.imports:
            if imported in seen_imports:
                raise type_link_old.MissingImportError(
                    f"module {module_id} repeatedly imports {imported}",
                    module_id,
                    imported,
                )
            seen_imports.add(imported)
        graph = {name: set(existing.imports) for name, existing in workspace.modules.items()}
        graph[module_id] = set(module.imports)
        cycle = _find_cycle(graph)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                f"updating module {module_id} introduces a dependency cycle",
                cycle,
            )
        workspace.modules[module_id] = module
        workspace.dirty.add(module_id)
        workspace.checked[module_id] = False
        for dependent in _transitive_dependents(workspace.modules, module_id):
            workspace.checked[dependent] = False
            workspace.invalidated.add(dependent)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        workspace = self._workspace
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        for name, module in workspace.modules.items():
            if name != module_id and module_id in module.imports:
                raise type_link_old.MissingImportError(
                    f"module {name} still imports {module_id}",
                    name,
                    module_id,
                )
        del workspace.modules[module_id]
        del workspace.checked[module_id]
        del workspace.counts[module_id]
        workspace.schemes.pop(module_id, None)
        workspace.signatures.pop(module_id, None)
        workspace.dirty.discard(module_id)
        workspace.invalidated.discard(module_id)
        workspace.forced.discard(module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        if not upserts and not removals:
            return type_link_old.WorkspaceReport((), (), 0)
        staged = copy.deepcopy(self._workspace)
        upsert_ids: set[str] = set()
        for module in upserts:
            module_id = module.module_id
            upsert_ids.add(module_id)
            staged.modules[module_id] = module
            staged.checked[module_id] = False
            staged.counts.setdefault(module_id, 0)
            staged.dirty.add(module_id)
        removed_ids: set[str] = set()
        for module_id in removals:
            if module_id not in staged.modules:
                raise type_link_old.UnknownModuleError(
                    f"module {module_id} is not registered",
                    module_id,
                )
            removed_ids.add(module_id)
        for module_id in removed_ids:
            for name, module in staged.modules.items():
                if name not in removed_ids and module_id in module.imports:
                    raise type_link_old.MissingImportError(
                        f"module {name} still imports {module_id}",
                        name,
                        module_id,
                    )
        for module_id in removed_ids:
            del staged.modules[module_id]
            staged.checked.pop(module_id, None)
            staged.counts.pop(module_id, None)
            staged.schemes.pop(module_id, None)
            staged.signatures.pop(module_id, None)
            staged.dirty.discard(module_id)
            staged.invalidated.discard(module_id)
            staged.forced.discard(module_id)
            upsert_ids.discard(module_id)
        graph: dict[str, set[str]] = {}
        for name, module in staged.modules.items():
            seen_imports: set[str] = set()
            for imported in module.imports:
                if imported in seen_imports:
                    raise type_link_old.MissingImportError(
                        f"module {name} repeatedly imports {imported}",
                        name,
                        imported,
                    )
                seen_imports.add(imported)
            for imported in module.imports:
                if imported not in staged.modules:
                    raise type_link_old.MissingImportError(
                        f"module {name} imports unregistered module {imported}",
                        name,
                        imported,
                    )
            if name in module.imports:
                raise type_link_old.ModuleDependencyCycleError(
                    f"module {name} imports itself",
                    (name,),
                )
            graph[name] = set(module.imports)
        cycle = _find_cycle(graph)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                "workspace batch introduces a dependency cycle",
                cycle,
            )
        for module_id in sorted(upsert_ids):
            for dependent in _transitive_dependents(staged.modules, module_id):
                staged.checked[dependent] = False
                staged.invalidated.add(dependent)
        report = self._check_state(staged)
        self._workspace = staged
        return report

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged = copy.deepcopy(self._workspace)
        report = self._check_state(staged)
        self._workspace = staged
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        workspace = self._workspace
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        schemes = workspace.schemes.get(module_id, {})
        if not workspace.checked.get(module_id, False) or binding_name not in schemes:
            raise type_link_old.TypeCheckError(
                f"binding {binding_name} is not certified in module {module_id}",
                module_id,
                binding_name,
            )
        return type_link_old_ext.alpha_normalize_scheme(schemes[binding_name])

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        workspace = self._workspace
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        module = workspace.modules[module_id]
        direct = _direct_modules(workspace, module)
        visible_traits: list[type_link_old.TraitDef] = []
        for current in direct:
            visible_traits.extend(current.traits)
        if trait_name not in {trait.name for trait in visible_traits}:
            raise type_link_old.TraitCoherenceError(
                f"trait {trait_name} is not visible from {module_id}",
                module_id,
                trait_name,
            )
        closure = _closure_modules(workspace, module_id)
        candidate_impls = [
            impl
            for current in closure
            for impl in current.impls
            if impl.trait_name == trait_name
        ]
        traits = {trait.name: trait for trait in visible_traits}
        matches: list[type_link_old.TraitImpl] = []
        for impl in candidate_impls:
            mapping = {
                variable: f"$query{index}"
                for index, variable in enumerate(sorted(type_link_old_ext.free_type_vars(impl.head)))
            }
            freshened = type_link_old_ext.rename_variables(impl.head, mapping)
            try:
                type_link_old_ext.unify(freshened, target_type, {}, candidate_impls, traits, module_id)
            except type_link_old_ext._UnificationError:
                continue
            matches.append(impl)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                f"expected one implementation of {trait_name}, found {len(matches)}",
                module_id,
                trait_name,
            )
        return matches[0]

    @test_only
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._workspace.modules))

    @test_only
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        if module_id not in self._workspace.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        return self._workspace.modules[module_id]

    @test_only
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._workspace.checked.get(module_id, False)

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._workspace.counts.get(module_id, 0)

    def _new_var(self) -> str:
        self._fresh_counter += 1
        return f"u{self._fresh_counter}"

    def _instantiate(
        self,
        scheme: type_link_old.Scheme,
    ) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
        instantiated, constraints = type_link_old_ext.instantiate_scheme(scheme, self._new_var)
        return instantiated, list(constraints)

    def _check_state(self, workspace: _Workspace) -> type_link_old.WorkspaceReport:
        order = _topological_order(workspace.modules)
        checked: list[str] = []
        skipped: list[str] = []
        changed: set[str] = set()
        total_bindings = 0
        for module_id in order:
            module = workspace.modules[module_id]
            if (
                workspace.checked.get(module_id, False)
                and module_id not in workspace.dirty
                and module_id not in workspace.invalidated
                and module_id not in workspace.forced
            ):
                skipped.append(module_id)
                continue
            if (
                not workspace.checked.get(module_id, False)
                and module_id not in workspace.dirty
                and module_id not in workspace.forced
                and all(
                    workspace.checked.get(imported, False) and imported not in changed
                    for imported in module.imports
                )
            ):
                workspace.checked[module_id] = True
                workspace.invalidated.discard(module_id)
                skipped.append(module_id)
                continue
            schemes, signature = self._analyze_module(workspace, module)
            workspace.checked[module_id] = True
            workspace.counts[module_id] = workspace.counts.get(module_id, 0) + 1
            workspace.dirty.discard(module_id)
            workspace.invalidated.discard(module_id)
            workspace.forced.discard(module_id)
            prior = workspace.signatures.get(module_id)
            workspace.signatures[module_id] = signature
            workspace.schemes[module_id] = schemes
            checked.append(module_id)
            total_bindings += len(module.bindings)
            if prior is None or prior != signature:
                changed.add(module_id)
                if prior is not None and (prior[2] != signature[2] or prior[3] != signature[3]):
                    for dependent in _transitive_dependents(workspace.modules, module_id):
                        workspace.forced.add(dependent)
                        workspace.checked[dependent] = False
        return type_link_old.WorkspaceReport(
            tuple(checked),
            tuple(skipped),
            total_bindings,
        )

    def _analyze_module(
        self,
        workspace: _Workspace,
        module: type_link_old.ModuleDef,
    ) -> tuple[dict[str, type_link_old.Scheme], tuple[object, ...]]:
        self._subst = {}
        self._active = workspace
        self._module = module
        self._module_id = module.module_id
        direct = _direct_modules(workspace, module)
        visible_traits: list[type_link_old.TraitDef] = []
        for current in direct:
            visible_traits.extend(current.traits)
        self._visible_traits = {trait.name: trait for trait in visible_traits}
        closure = _closure_modules(workspace, module.module_id)
        self._visible_impls = tuple(impl for current in closure for impl in current.impls)
        type_link_old_ext.check_trait_coherence(
            module,
            visible_traits,
            self._visible_impls,
            module.module_id,
        )
        schemes = self._infer_module(workspace, module)
        signature = _signature(module, schemes)
        return schemes, signature

    def _infer_module(
        self,
        workspace: _Workspace,
        module: type_link_old.ModuleDef,
    ) -> dict[str, type_link_old.Scheme]:
        names = [binding.name for binding in module.bindings]
        for index, name in enumerate(names):
            if name in names[:index]:
                raise type_link_old.TypeCheckError(
                    f"duplicate binding {name} in module {module.module_id}",
                    module.module_id,
                    name,
                )
        gamma: dict[str, type_link_old.Scheme] = {}
        for imported in module.imports:
            gamma.update(workspace.schemes.get(imported, {}))
        self._gamma = gamma
        dependencies = type_link_old_ext.top_level_dependencies(module)
        components = type_link_old_ext.strongly_connected_components(dependencies)
        definitions = {binding.name: binding for binding in module.bindings}
        for component in components:
            placeholders: dict[str, type_link_old.TypeTerm] = {}
            for name in component:
                placeholders[name] = type_link_old.TVar(self._new_var())
            group_gamma = dict(gamma)
            for name, placeholder in placeholders.items():
                group_gamma[name] = type_link_old.Scheme((), placeholder)
            results: dict[str, tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]] = {}
            for name in component:
                binding = definitions[name]
                self._current_binding = name
                inferred, constraints = self._infer(binding.expr, group_gamma, {})
                self._unify(inferred, placeholders[name])
                results[name] = (placeholders[name], constraints)
            for name in component:
                inferred_type, constraints = results[name]
                gamma[name] = self._generalize(
                    inferred_type,
                    constraints,
                    tuple(gamma.values()),
                    top_level=True,
                    expansive=not type_link_old_ext.syntactic_value(definitions[name].expr),
                )
        return gamma

    def _infer(
        self,
        expr: type_link_old.Expr,
        gamma: dict[str, type_link_old.Scheme],
        env: dict[str, type_link_old.Scheme],
    ) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
        if isinstance(expr, type_link_old.Var):
            return self._lookup(expr.name, gamma, env)
        if isinstance(expr, type_link_old.Lit):
            return type_link_old.TCon(expr.kind, ()), []
        if isinstance(expr, type_link_old.Lam):
            parameter = type_link_old.TVar(self._new_var())
            extended = dict(env)
            extended[expr.param] = type_link_old.Scheme((), parameter)
            body_type, body_constraints = self._infer(expr.body, gamma, extended)
            return type_link_old.TFun(parameter, body_type), body_constraints
        if isinstance(expr, type_link_old.App):
            function_type, function_constraints = self._infer(expr.func, gamma, env)
            argument_type, argument_constraints = self._infer(expr.arg, gamma, env)
            result = type_link_old.TVar(self._new_var())
            self._unify(function_type, type_link_old.TFun(argument_type, result))
            return result, function_constraints + argument_constraints
        if isinstance(expr, type_link_old.Let):
            value_type, value_constraints = self._infer(expr.value, gamma, env)
            scheme = self._generalize(
                value_type,
                value_constraints,
                tuple(env.values()) + tuple(gamma.values()),
                top_level=False,
                expansive=not type_link_old_ext.syntactic_value(expr.value),
            )
            extended = dict(env)
            extended[expr.name] = scheme
            return self._infer(expr.body, gamma, extended)
        if isinstance(expr, type_link_old.Record):
            fields: list[tuple[str, type_link_old.TypeTerm]] = []
            constraints: list[type_link_old.TraitConstraint] = []
            for field_name, field_expr in expr.fields:
                field_type, field_constraints = self._infer(field_expr, gamma, env)
                fields.append((field_name, field_type))
                constraints.extend(field_constraints)
            return type_link_old.TRecord(tuple(fields)), constraints
        if isinstance(expr, type_link_old.FieldAccess):
            target_type, target_constraints = self._infer(expr.target, gamma, env)
            resolved = type_link_old_ext.normalize_term(
                target_type,
                self._subst,
                self._visible_impls,
                self._visible_traits,
                self._module_id,
            )
            if isinstance(resolved, type_link_old.TRecord):
                for field_name, field_type in resolved.fields:
                    if field_name == expr.field_name:
                        return field_type, target_constraints
                raise type_link_old.TypeCheckError(
                    f"record type has no field {expr.field_name}",
                    self._module_id,
                    self._current_binding,
                )
            field_type = type_link_old.TVar(self._new_var())
            self._unify(target_type, type_link_old.TRecord(((expr.field_name, field_type),)))
            return field_type, target_constraints
        return self._infer_trait_call(cast(type_link_old.TraitMethodCall, expr), gamma, env)

    def _infer_trait_call(
        self,
        expr: type_link_old.TraitMethodCall,
        gamma: dict[str, type_link_old.Scheme],
        env: dict[str, type_link_old.Scheme],
    ) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
        trait = self._visible_traits.get(expr.trait_name)
        if trait is None:
            raise type_link_old.TypeCheckError(
                f"trait {expr.trait_name} is not visible",
                self._module_id,
                self._current_binding,
            )
        method = None
        for declared in trait.methods:
            if declared.name == expr.method_name:
                method = declared
                break
        if method is None:
            raise type_link_old.TypeCheckError(
                f"trait {expr.trait_name} has no method {expr.method_name}",
                self._module_id,
                self._current_binding,
            )
        receiver_type, receiver_constraints = self._infer(expr.receiver, gamma, env)
        argument_types: list[type_link_old.TypeTerm] = []
        argument_constraints: list[type_link_old.TraitConstraint] = []
        for argument in expr.args:
            argument_type, constraints = self._infer(argument, gamma, env)
            argument_types.append(argument_type)
            argument_constraints.extend(constraints)
        if len(argument_types) != len(method.params):
            raise type_link_old.TypeCheckError(
                f"method {expr.method_name} expects {len(method.params)} arguments",
                self._module_id,
                self._current_binding,
            )
        substitution: dict[str, type_link_old.TypeTerm] = {}
        signature_variables = type_link_old_ext.free_type_vars(method.ret)
        for parameter in method.params:
            signature_variables |= type_link_old_ext.free_type_vars(parameter)
        for variable in signature_variables:
            if variable == trait.type_param:
                substitution[variable] = receiver_type
            else:
                substitution[variable] = type_link_old.TVar(self._new_var())
        for parameter, argument_type in zip(method.params, argument_types):
            self._unify(
                type_link_old_ext.apply_substitution(parameter, substitution),
                argument_type,
            )
        result = type_link_old_ext.apply_substitution(method.ret, substitution)
        constraints = (
            receiver_constraints
            + argument_constraints
            + [type_link_old.TraitConstraint(expr.trait_name, receiver_type)]
        )
        return result, constraints

    def _lookup(
        self,
        name: str,
        gamma: dict[str, type_link_old.Scheme],
        env: dict[str, type_link_old.Scheme],
    ) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
        if name in env:
            return self._instantiate(env[name])
        if "." in name:
            prefix, _, suffix = name.partition(".")
            if self._module is not None and prefix in self._module.imports:
                imported_schemes = self._active.schemes.get(prefix, {})
                if suffix in imported_schemes:
                    return self._instantiate(imported_schemes[suffix])
                raise type_link_old.TypeCheckError(
                    f"module {prefix} has no binding {suffix}",
                    self._module_id,
                    self._current_binding,
                )
        if name in gamma:
            return self._instantiate(gamma[name])
        raise type_link_old.TypeCheckError(
            f"unbound binding {name}",
            self._module_id,
            self._current_binding,
        )

    def _generalize(
        self,
        inferred_type: type_link_old.TypeTerm,
        constraints: Sequence[type_link_old.TraitConstraint],
        gamma_schemes: Iterable[type_link_old.Scheme],
        *,
        top_level: bool,
        expansive: bool,
    ) -> type_link_old.Scheme:
        resolved = type_link_old_ext.apply_substitution(inferred_type, self._subst)
        resolved_constraints = [
            type_link_old.TraitConstraint(
                constraint.trait_name,
                type_link_old_ext.apply_substitution(constraint.target, self._subst),
            )
            for constraint in constraints
        ]
        gamma_variables: set[str] = set()
        for scheme in gamma_schemes:
            gamma_variables |= type_link_old_ext.free_scheme_vars(scheme)
        free_variables = type_link_old_ext.free_type_vars(resolved) - gamma_variables
        if top_level and expansive and free_variables:
            raise type_link_old.TypeCheckError(
                f"expansive binding {self._current_binding} leaves free type variables",
                self._module_id,
                self._current_binding,
            )
        quantified = () if expansive else tuple(sorted(free_variables))
        reduced = type_link_old_ext.reduce_constraints(
            resolved_constraints,
            quantified,
            resolved,
            self._visible_impls,
            self._visible_traits,
            self._module_id,
        )
        return type_link_old.Scheme(quantified, resolved, reduced)

    def _unify(self, left: type_link_old.TypeTerm, right: type_link_old.TypeTerm) -> None:
        try:
            type_link_old_ext.unify(
                left,
                right,
                self._subst,
                self._visible_impls,
                self._visible_traits,
                self._module_id,
            )
        except type_link_old_ext._UnificationError as error:
            raise type_link_old.TypeCheckError(
                f"type unification failed: {error.detail}",
                self._module_id,
                self._current_binding,
            ) from error


def _direct_modules(workspace: _Workspace, module: type_link_old.ModuleDef) -> list[type_link_old.ModuleDef]:
    direct = [module]
    for imported in module.imports:
        direct.append(workspace.modules[imported])
    return direct


def _closure_modules(workspace: _Workspace, module_id: str) -> list[type_link_old.ModuleDef]:
    collected: set[str] = {module_id}
    frontier = [module_id]
    while frontier:
        current = frontier.pop()
        for imported in workspace.modules[current].imports:
            if imported not in collected:
                collected.add(imported)
                frontier.append(imported)
    return [workspace.modules[name] for name in sorted(collected)]


def _transitive_dependents(
    modules: dict[str, type_link_old.ModuleDef],
    module_id: str,
) -> list[str]:
    dependents: set[str] = set()
    frontier = [module_id]
    while frontier:
        current = frontier.pop()
        for name, module in modules.items():
            if name in dependents or name == module_id:
                continue
            if current in module.imports:
                dependents.add(name)
                frontier.append(name)
    return sorted(dependents)


def _topological_order(modules: dict[str, type_link_old.ModuleDef]) -> list[str]:
    remaining = {name: set(module.imports) for name, module in modules.items()}
    order: list[str] = []
    while remaining:
        ready = sorted(name for name, imports in remaining.items() if not imports)
        for name in ready:
            order.append(name)
            del remaining[name]
        for imports in remaining.values():
            imports.difference_update(ready)
    return order


def _find_cycle(graph: dict[str, set[str]]) -> tuple[str, ...] | None:
    color: dict[str, int] = {}
    for start in sorted(graph):
        if color.get(start, 0) != 0:
            continue
        path = [start]
        color[start] = 1
        stack: list[tuple[str, list[str]]] = [(start, sorted(graph[start]))]
        while stack:
            node, neighbors = stack[-1]
            if not neighbors:
                color[node] = 2
                stack.pop()
                path.pop()
                continue
            neighbor = neighbors.pop(0)
            if color.get(neighbor, 0) == 1:
                index = path.index(neighbor)
                return tuple(path[index:])
            if color.get(neighbor, 0) == 0:
                color[neighbor] = 1
                path.append(neighbor)
                stack.append((neighbor, sorted(graph[neighbor])))
    return None


def _signature(
    module: type_link_old.ModuleDef,
    schemes: dict[str, type_link_old.Scheme],
) -> tuple[object, ...]:
    bindings = tuple(
        sorted(
            (
                (name, type_link_old_ext.alpha_normalize_scheme(scheme))
                for name, scheme in schemes.items()
            ),
            key=lambda entry: entry[0],
        )
    )
    type_decls = tuple(sorted(module.type_decls))
    traits = tuple(sorted((type_link_old_ext.canonical_trait_def(trait) for trait in module.traits), key=repr))
    impls = tuple(sorted((type_link_old_ext.canonical_impl_entry(impl) for impl in module.impls), key=repr))
    return (bindings, type_decls, traits, impls)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T02:05:01Z
# LAST_CHANGED: 2026-11-21T01:50:32Z
# CHANGES:
# - [2026-11-21T01:50:32Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:50:32Z
# CROSS_QA_A_AUDIT: 2026-11-21T02:05:01Z
# CROSS_QA_B_AUDIT: 2026-11-21T02:05:03Z
# QA_AUDIT: 2026-11-21T01:50:32Z
# TEST_REQ_AUDIT: 2026-11-21T01:50:40Z
# --- END AUTOFAB METADATA ---

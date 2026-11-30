# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261121_002148_deepseek-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-21T00:21:48.873585+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_baseline
# Harness: dsh
# Run Index: 2
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 810,442
#   Cached Inbound Tokens:   100,930,176
#   Outbound Tokens:         630,246
#   Total Tokens:            102,370,864
#   Financial Cost ($USD):   $0.8025
#   Wall Clock Duration:     2768.86s
#   Step Latencies (s):      [74.9, 786.0, 843.2, 73.6, 87.2, 279.5, 230.8, 102.8, 127.7, 31.4, 119.4, 92.4, 68.6, 52.6, 31.4, 42.1, 131.6, 191.9, 53.0, 53.0, 190.4, 116.2, 44.5, 31.4, 32.0, 127.1, 60.5, 49.3, 63.4, 74.0, 41.9, 12.5, 87.3, 52.7, 21.0, 49.4, 60.1, 42.6, 85.5, 92.8, 60.2, 31.5, 12.5, 20.7]
#   Role Execution Rounds:   cross_qa_a: 4, cross_qa_b: 4, dual_baseline_a: 8, dual_baseline_b: 8, dual_spec_qa_a: 8, dual_spec_qa_b: 8, edge_cases: 4 (Total: 44)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       312
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Interface declarations for incremental Hindley-Milner type checking and linking."""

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
# LAST_CLEANED: 2026-11-21T01:06:56Z
# LAST_CHANGED: 2026-11-21T01:06:56Z
# CHANGES:
# - [2026-11-21T01:06:56Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:06:56Z
# QA_AUDIT: 2026-11-21T01:06:56Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""Mathematical mechanics for Hindley-Milner unification and canonical type signatures.

This module realizes the equational axioms, occurs-check finiteness, associated type
normalization, alpha-normalization, and exported signature digests used by the
incremental type linker.
"""

from __future__ import annotations

from typing import Iterable, Mapping

from support.lib.framework import unreachable

from type_link_old.lib_b.type_link_old import (
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TraitConstraint,
    TraitDef,
    TypeTerm,
    TVar,
)


class UnificationFailure(Exception):
    """Internal signal that two type terms do not unify."""


def free_type_vars(term: TypeTerm) -> set[str]:
    """Collect every type variable name occurring in a type term."""
    if isinstance(term, TVar):
        return {term.name}
    if isinstance(term, TCon):
        names: set[str] = set()
        for arg in term.args:
            names |= free_type_vars(arg)
        return names
    if isinstance(term, TFun):
        return free_type_vars(term.param) | free_type_vars(term.ret)
    if isinstance(term, TRecord):
        names = set()
        for _field, field_type in term.fields:
            names |= free_type_vars(field_type)
        return names
    if isinstance(term, TProj):
        return free_type_vars(term.target)
    unreachable("unsupported type term")
    raise AssertionError("unreachable")


def substitute(term: TypeTerm, mapping: Mapping[str, TypeTerm]) -> TypeTerm:
    """Apply a substitution homomorphically over the type term structure."""
    if isinstance(term, TVar):
        return mapping.get(term.name, term)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(substitute(arg, mapping) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(substitute(term.param, mapping), substitute(term.ret, mapping))
    if isinstance(term, TRecord):
        return TRecord(
            tuple((field, substitute(field_type, mapping)) for field, field_type in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            substitute(term.target, mapping),
            term.trait_name,
            term.assoc_name,
        )
    unreachable("unsupported type term")
    raise AssertionError("unreachable")


def substitute_constraints(
    constraints: Iterable[TraitConstraint],
    mapping: Mapping[str, TypeTerm],
) -> tuple[TraitConstraint, ...]:
    """Apply a substitution to every target of a constraint sequence."""
    return tuple(
        TraitConstraint(constraint.trait_name, substitute(constraint.target, mapping))
        for constraint in constraints
    )


def _bind(name: str, term: TypeTerm, mapping: dict[str, TypeTerm]) -> None:
    """Bind a unification variable, rejecting cyclic infinite types."""
    if name in free_type_vars(term):
        raise UnificationFailure("occurs check failed")
    mapping[name] = term


def _unify(left: TypeTerm, right: TypeTerm, mapping: dict[str, TypeTerm]) -> None:
    left = substitute(left, mapping)
    right = substitute(right, mapping)
    if left == right:
        return
    if isinstance(left, TVar):
        _bind(left.name, right, mapping)
        return
    if isinstance(right, TVar):
        _bind(right.name, left, mapping)
        return
    if isinstance(left, TCon) and isinstance(right, TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise UnificationFailure("distinct type constructors")
        for left_arg, right_arg in zip(left.args, right.args):
            _unify(left_arg, right_arg, mapping)
        return
    if isinstance(left, TFun) and isinstance(right, TFun):
        _unify(left.param, right.param, mapping)
        _unify(left.ret, right.ret, mapping)
        return
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        left_names = tuple(sorted(field for field, _ in left.fields))
        right_names = tuple(sorted(field for field, _ in right.fields))
        if len(set(left_names)) != len(left_names) or len(set(right_names)) != len(right_names):
            raise UnificationFailure("duplicate record field names")
        if left_names != right_names:
            raise UnificationFailure("distinct record field sets")
        left_fields = sorted(left.fields, key=lambda item: item[0])
        right_fields = sorted(right.fields, key=lambda item: item[0])
        for (_, left_type), (_, right_type) in zip(left_fields, right_fields):
            _unify(left_type, right_type, mapping)
        return
    if isinstance(left, TProj) and isinstance(right, TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            raise UnificationFailure("distinct associated type projections")
        _unify(left.target, right.target, mapping)
        return
    raise UnificationFailure("incompatible type terms")


def unify(left: TypeTerm, right: TypeTerm) -> dict[str, TypeTerm]:
    """Unify two type terms, returning their most general substitution."""
    mapping: dict[str, TypeTerm] = {}
    _unify(left, right, mapping)
    return mapping


def match_pattern(pattern: TypeTerm, actual: TypeTerm) -> dict[str, TypeTerm] | None:
    """Match an implementation head pattern one-way against a concrete type term."""
    bindings: dict[str, TypeTerm] = {}
    if _match(pattern, actual, bindings):
        return bindings
    return None


def _match(pattern: TypeTerm, actual: TypeTerm, bindings: dict[str, TypeTerm]) -> bool:
    if isinstance(pattern, TVar):
        bound = bindings.get(pattern.name)
        if bound is None:
            bindings[pattern.name] = actual
            return True
        return bound == actual
    if isinstance(pattern, TCon) and isinstance(actual, TCon):
        if pattern.name != actual.name or len(pattern.args) != len(actual.args):
            return False
        return all(
            _match(pattern_arg, actual_arg, bindings)
            for pattern_arg, actual_arg in zip(pattern.args, actual.args)
        )
    if isinstance(pattern, TFun) and isinstance(actual, TFun):
        return _match(pattern.param, actual.param, bindings) and _match(
            pattern.ret, actual.ret, bindings
        )
    if isinstance(pattern, TRecord) and isinstance(actual, TRecord):
        pattern_names = tuple(sorted(field for field, _ in pattern.fields))
        actual_names = tuple(sorted(field for field, _ in actual.fields))
        if pattern_names != actual_names:
            return False
        pattern_fields = sorted(pattern.fields, key=lambda item: item[0])
        actual_fields = sorted(actual.fields, key=lambda item: item[0])
        return all(
            _match(pattern_type, actual_type, bindings)
            for (_, pattern_type), (_, actual_type) in zip(pattern_fields, actual_fields)
        )
    if isinstance(pattern, TProj) and isinstance(actual, TProj):
        return (
            pattern.trait_name == actual.trait_name
            and pattern.assoc_name == actual.assoc_name
            and _match(pattern.target, actual.target, bindings)
        )
    return False


class FreshSupply:
    """Deterministic supply of fresh unification variable names."""

    def __init__(self) -> None:
        self._counter = 0

    def fresh(self, prefix: str = "u") -> TVar:
        """Create a distinct fresh type variable."""
        name = f"{prefix}{self._counter}"
        self._counter += 1
        return TVar(name)

    def freshen(self, term: TypeTerm) -> TypeTerm:
        """Replace every free variable in a term with a distinct fresh variable."""
        mapping: dict[str, TypeTerm] = {}
        for name in sorted(free_type_vars(term)):
            mapping[name] = self.fresh("f")
        return substitute(term, mapping)


def alpha_normalize_term(term: TypeTerm) -> TypeTerm:
    """Rename free variables of a term in first-appearance pre-order to t0, t1, ..."""
    order: list[str] = []
    _collect_variables(term, order)
    mapping = {name: TVar(f"t{index}") for index, name in enumerate(order)}
    return substitute(term, mapping)


def _collect_variables(term: TypeTerm, order: list[str]) -> None:
    if isinstance(term, TVar):
        if term.name not in order:
            order.append(term.name)
        return
    if isinstance(term, TCon):
        for arg in term.args:
            _collect_variables(arg, order)
        return
    if isinstance(term, TFun):
        _collect_variables(term.param, order)
        _collect_variables(term.ret, order)
        return
    if isinstance(term, TRecord):
        for _field, field_type in sorted(term.fields, key=lambda item: item[0]):
            _collect_variables(field_type, order)
        return
    if isinstance(term, TProj):
        _collect_variables(term.target, order)
        return
    unreachable("unsupported type term")
    raise AssertionError("unreachable")


def canonical_term(term: TypeTerm) -> tuple[object, ...]:
    """Reduce a type term to a deterministic structural tuple."""
    if isinstance(term, TVar):
        return ("var", term.name)
    if isinstance(term, TCon):
        return ("con", term.name, tuple(canonical_term(arg) for arg in term.args))
    if isinstance(term, TFun):
        return ("fun", canonical_term(term.param), canonical_term(term.ret))
    if isinstance(term, TRecord):
        return (
            "rec",
            tuple(
                (field, canonical_term(field_type))
                for field, field_type in sorted(term.fields, key=lambda item: item[0])
            ),
        )
    if isinstance(term, TProj):
        return ("proj", canonical_term(term.target), term.trait_name, term.assoc_name)
    unreachable("unsupported type term")
    raise AssertionError("unreachable")


def canonical_constraints(constraints: Iterable[TraitConstraint]) -> tuple[tuple[object, ...], ...]:
    """Reduce a constraint sequence to a sorted deterministic structural tuple."""
    return tuple(
        sorted(
            (constraint.trait_name, canonical_term(constraint.target)) for constraint in constraints
        )
    )


def sort_record_fields(term: TypeTerm) -> TypeTerm:
    """Canonicalize every record in a term to ascending field-name order."""
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(sort_record_fields(arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(
            sort_record_fields(term.param), sort_record_fields(term.ret)
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple(
                sorted(
                    (
                        (field, sort_record_fields(field_type))
                        for field, field_type in term.fields
                    ),
                    key=lambda item: item[0],
                )
            )
        )
    if isinstance(term, TProj):
        return TProj(
            sort_record_fields(term.target), term.trait_name, term.assoc_name
        )
    unreachable("unsupported type term")
    raise AssertionError("unreachable")


def alpha_normalize_scheme(scheme: Scheme) -> Scheme:
    """Canonicalize a scheme's records, constraints, and quantified variables."""
    order: list[str] = []
    _collect_variables(scheme.body, order)
    for constraint in scheme.constraints:
        _collect_variables(constraint.target, order)
    mapping = {name: TVar(f"t{index}") for index, name in enumerate(order)}
    renamed_body = sort_record_fields(substitute(scheme.body, mapping))
    renamed_constraints = sorted(
        substitute_constraints(scheme.constraints, mapping),
        key=lambda constraint: (
            constraint.trait_name,
            repr(canonical_term(constraint.target)),
        ),
    )
    quantified = tuple(
        f"t{index}" for index, name in enumerate(order) if name in scheme.quantified
    )
    return Scheme(quantified, renamed_body, tuple(renamed_constraints))


def canonical_trait_def(trait: TraitDef) -> tuple[object, ...]:
    """Reduce a trait declaration to a sorted deterministic structural tuple."""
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
        "trait",
        trait.name,
        trait.type_param,
        tuple(sorted(trait.supertraits)),
        methods,
        tuple(sorted(trait.assoc_types)),
    )


def record_field_names(term: TypeTerm) -> tuple[str, ...]:
    """Collect record field names for duplicate detection."""
    names: list[str] = []
    _collect_record_names(term, names)
    return tuple(names)


def _collect_record_names(term: TypeTerm, names: list[str]) -> None:
    if isinstance(term, TVar):
        return
    if isinstance(term, TCon):
        for arg in term.args:
            _collect_record_names(arg, names)
        return
    if isinstance(term, TFun):
        _collect_record_names(term.param, names)
        _collect_record_names(term.ret, names)
        return
    if isinstance(term, TRecord):
        for field, field_type in term.fields:
            names.append(field)
            _collect_record_names(field_type, names)
        return
    if isinstance(term, TProj):
        _collect_record_names(term.target, names)
        return
    unreachable("unsupported type term")
    raise AssertionError("unreachable")


def has_duplicate_record_fields(term: TypeTerm) -> bool:
    """Report whether any record inside a term repeats a field name."""
    return len(record_field_names(term)) != len(set(record_field_names(term)))

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T01:06:56Z
# LAST_CHANGED: 2026-11-21T01:06:56Z
# CHANGES:
# - [2026-11-21T01:06:56Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:06:56Z
# QA_AUDIT: 2026-11-21T01:06:56Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from typing import Collection, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from support.lib.framework import unreachable
from support.lib.lifecycle import singleton

from type_link_old.lib_b import type_link_old
from type_link_old.lib_b.type_link_old_ext import (
    FreshSupply,
    UnificationFailure,
    alpha_normalize_scheme,
    alpha_normalize_term,
    canonical_constraints,
    canonical_term,
    canonical_trait_def,
    free_type_vars,
    has_duplicate_record_fields,
    match_pattern,
    substitute,
    substitute_constraints,
    unify,
)

Substitution = Dict[str, type_link_old.TypeTerm]


def _is_syntactic_value(expr: type_link_old.Expr) -> bool:
    """Report whether an expression is an ML syntactic value that may generalize."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_syntactic_value(field_expr) for _name, field_expr in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


class _Inference:
    """Environment-scoped Hindley-Milner inference for one module."""

    def __init__(
        self,
        linker: "TypeLinkerImpl",
        modules: Dict[str, type_link_old.ModuleDef],
        module: type_link_old.ModuleDef,
        imported: Dict[str, Dict[str, type_link_old.Scheme]],
        environment: Dict[str, type_link_old.Scheme],
    ) -> None:
        self.linker = linker
        self.modules = modules
        self.module = module
        self.imported = imported
        self.environment = dict(environment)
        self.substitution: Substitution = {}
        self.supply = FreshSupply()
        self.traits = linker._visible_traits(modules, module.module_id)
        self.impls = linker._visible_impls(modules, module.module_id)

    def fresh(self, prefix: str) -> type_link_old.TVar:
        """Create a fresh unification variable."""
        return self.supply.fresh(prefix)

    def resolve(self, term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        """Fully apply the current substitution to a term."""
        current = term
        while True:
            updated = substitute(current, self.substitution)
            if updated == current:
                return current
            current = updated

    def resolve_constraints(
        self, constraints: Iterable[type_link_old.TraitConstraint]
    ) -> List[type_link_old.TraitConstraint]:
        """Fully apply the current substitution to a constraint sequence."""
        return [
            type_link_old.TraitConstraint(constraint.trait_name, self.resolve(constraint.target))
            for constraint in constraints
        ]

    def normalize(self, term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        """Normalize associated type projections visible from this module."""
        return self.linker._normalize(term, self.modules, self.module.module_id)

    def unify_terms(self, left: type_link_old.TypeTerm, right: type_link_old.TypeTerm) -> None:
        """Unify two terms, reporting a type error when they are incompatible."""
        try:
            mapping = unify(self.resolve(left), self.resolve(right))
        except UnificationFailure:
            raise type_link_old.TypeCheckError(
                "type terms do not unify", self.module.module_id, ""
            ) from None
        for name, value in mapping.items():
            self.substitution[name] = value

    def instantiate(self, scheme: type_link_old.Scheme) -> Tuple[type_link_old.TypeTerm, List[type_link_old.TraitConstraint]]:
        """Instantiate a scheme's quantified variables with fresh unification variables."""
        mapping: Substitution = {
            name: self.fresh("i") for name in scheme.quantified
        }
        body = substitute(scheme.body, mapping)
        constraints = list(substitute_constraints(scheme.constraints, mapping))
        return body, constraints

    def infer(
        self, expr: type_link_old.Expr, environment: Dict[str, type_link_old.Scheme]
    ) -> Tuple[type_link_old.TypeTerm, List[type_link_old.TraitConstraint]]:
        """Infer the type of an expression under an environment."""
        if isinstance(expr, type_link_old.Var):
            return self.infer_var(expr, environment)
        if isinstance(expr, type_link_old.Lit):
            return type_link_old.TCon(expr.kind), []
        if isinstance(expr, type_link_old.Lam):
            parameter_type = self.fresh("p")
            extended = dict(environment)
            extended[expr.param] = type_link_old.Scheme((), parameter_type)
            body_type, body_constraints = self.infer(expr.body, extended)
            return type_link_old.TFun(parameter_type, body_type), body_constraints
        if isinstance(expr, type_link_old.App):
            function_type, function_constraints = self.infer(expr.func, environment)
            argument_type, argument_constraints = self.infer(expr.arg, environment)
            result_type = self.fresh("r")
            self.unify_terms(function_type, type_link_old.TFun(argument_type, result_type))
            return result_type, function_constraints + argument_constraints
        if isinstance(expr, type_link_old.Let):
            return self.infer_let(expr, environment)
        if isinstance(expr, type_link_old.Record):
            field_types = []
            constraints: List[type_link_old.TraitConstraint] = []
            for name, field_expr in expr.fields:
                field_type, field_constraints = self.infer(field_expr, environment)
                field_types.append((name, field_type))
                constraints.extend(field_constraints)
            return type_link_old.TRecord(tuple(field_types)), constraints
        if isinstance(expr, type_link_old.FieldAccess):
            target_type, target_constraints = self.infer(expr.target, environment)
            resolved = self.normalize(self.resolve(target_type))
            if isinstance(resolved, type_link_old.TRecord):
                names = [field for field, _term in resolved.fields]
                if len(names) != len(set(names)):
                    raise type_link_old.TypeCheckError(
                        "record repeats a field name", self.module.module_id, expr.field_name
                    )
                fields = dict(resolved.fields)
                if expr.field_name not in fields:
                    raise type_link_old.TypeCheckError(
                        "record field is absent", self.module.module_id, expr.field_name
                    )
                return fields[expr.field_name], target_constraints
            field_type = self.fresh("f")
            self.unify_terms(
                resolved,
                type_link_old.TRecord(((expr.field_name, field_type),)),
            )
            return field_type, target_constraints
        if isinstance(expr, type_link_old.TraitMethodCall):
            return self.infer_trait_call(expr, environment)
        unreachable("unsupported expression")
        raise AssertionError("unreachable")

    def infer_var(
        self, expr: type_link_old.Var, environment: Dict[str, type_link_old.Scheme]
    ) -> Tuple[type_link_old.TypeTerm, List[type_link_old.TraitConstraint]]:
        """Infer a variable reference, resolving module-qualified names against imports."""
        if "." in expr.name:
            module_id, binding_name = expr.name.split(".", 1)
            if module_id not in self.module.imports:
                raise type_link_old.TypeCheckError(
                    "qualified binding is not imported", self.module.module_id, expr.name
                )
            scheme = self.imported.get(module_id, {}).get(binding_name)
            if scheme is None:
                raise type_link_old.TypeCheckError(
                    "unknown qualified binding", self.module.module_id, expr.name
                )
            return self.instantiate(scheme)
        scheme = environment.get(expr.name)
        if scheme is None:
            raise type_link_old.TypeCheckError(
                "unknown or unsupported variable", self.module.module_id, expr.name
            )
        return self.instantiate(scheme)

    def infer_let(
        self, expr: type_link_old.Let, environment: Dict[str, type_link_old.Scheme]
    ) -> Tuple[type_link_old.TypeTerm, List[type_link_old.TraitConstraint]]:
        """Infer a let-polymorphic local binding with the value restriction."""
        value_type, value_constraints = self.infer(expr.value, environment)
        resolved_value = self.normalize(self.resolve(value_type))
        if _is_syntactic_value(expr.value):
            scheme = self.generalize(resolved_value, value_constraints, environment)
            body_constraints: List[type_link_old.TraitConstraint] = []
        else:
            scheme = type_link_old.Scheme(
                (), resolved_value, self.reduce_constraints(value_constraints, set())
            )
            body_constraints = self.resolve_constraints(value_constraints)
        extended = dict(environment)
        extended[expr.name] = scheme
        body_type, inferred = self.infer(expr.body, extended)
        return body_type, body_constraints + list(inferred)

    def infer_trait_call(
        self, expr: type_link_old.TraitMethodCall, environment: Dict[str, type_link_old.Scheme]
    ) -> Tuple[type_link_old.TypeTerm, List[type_link_old.TraitConstraint]]:
        """Infer a trait method dispatch against the declared method signature."""
        trait = self.traits.get(expr.trait_name)
        if trait is None:
            raise type_link_old.TypeCheckError(
                "trait is not visible", self.module.module_id, expr.method_name
            )
        signature = next(
            (method for method in trait.methods if method.name == expr.method_name), None
        )
        if signature is None:
            raise type_link_old.TypeCheckError(
                "trait method is not declared", self.module.module_id, expr.method_name
            )
        receiver_type, receiver_constraints = self.infer(expr.receiver, environment)
        mapping: Substitution = {trait.type_param: self.resolve(receiver_type)}
        parameters = [substitute(parameter, mapping) for parameter in signature.params]
        if len(parameters) != len(expr.args):
            raise type_link_old.TypeCheckError(
                "trait method arity mismatch", self.module.module_id, expr.method_name
            )
        constraints = list(receiver_constraints)
        for parameter, argument in zip(parameters, expr.args):
            argument_type, argument_constraints = self.infer(argument, environment)
            self.unify_terms(parameter, argument_type)
            constraints.extend(argument_constraints)
        constraints.append(
            type_link_old.TraitConstraint(expr.trait_name, self.resolve(receiver_type))
        )
        return substitute(signature.ret, mapping), constraints

    def generalize(
        self,
        inferred_type: type_link_old.TypeTerm,
        constraints: Iterable[type_link_old.TraitConstraint],
        environment: Dict[str, type_link_old.Scheme],
    ) -> type_link_old.Scheme:
        """Generalize a type and reduce its qualified constraints."""
        quantified = free_type_vars(inferred_type) - environment_free_vars(environment)
        reduced = self.reduce_constraints(constraints, quantified)
        return type_link_old.Scheme(tuple(sorted(quantified)), inferred_type, reduced)

    def reduce_constraints(
        self,
        constraints: Iterable[type_link_old.TraitConstraint],
        quantified: Set[str],
    ) -> Tuple[type_link_old.TraitConstraint, ...]:
        """Discharge concrete constraints, keep generalized ones, and drop redundant supertraits."""
        resolved = self.resolve_constraints(constraints)
        kept: List[type_link_old.TraitConstraint] = []
        for constraint in resolved:
            target = self.normalize(self.resolve(constraint.target))
            if free_type_vars(target) & quantified:
                candidate = type_link_old.TraitConstraint(constraint.trait_name, target)
            elif isinstance(target, type_link_old.TVar):
                candidate = type_link_old.TraitConstraint(constraint.trait_name, target)
            else:
                matches = self.linker._matching_impls(self.impls, constraint.trait_name, target)
                if not matches:
                    raise type_link_old.TraitCoherenceError(
                        "concrete constraint has no implementation",
                        self.module.module_id,
                        constraint.trait_name,
                    )
                self.discharge_constraint(
                    constraint.trait_name, target, 64, set()
                )
                continue
            if all(candidate != existing for existing in kept):
                kept.append(candidate)
        closure = self.linker._supertrait_closure(self.module.module_id, self.traits)
        specific: List[type_link_old.TraitConstraint] = []
        for index, constraint in enumerate(kept):
            implied = False
            for other_index, other in enumerate(kept):
                if index == other_index or other.target != constraint.target:
                    continue
                if constraint.trait_name in closure.get(other.trait_name, set()):
                    implied = True
                    break
            if not implied:
                specific.append(constraint)
        return tuple(specific)

    def discharge_constraint(
        self,
        trait_name: str,
        target: type_link_old.TypeTerm,
        budget: int,
        seen: Set[Tuple[str, Tuple[object, ...]]],
    ) -> None:
        """Recursively discharge a concrete constraint through matching impl bounds."""
        resolved_target = self.normalize(self.resolve(target))
        key = (trait_name, canonical_term(resolved_target))
        if key in seen:
            raise type_link_old.TraitCoherenceError(
                "trait reduction revisits a constraint",
                self.module.module_id,
                trait_name,
            )
        if budget <= 0:
            raise type_link_old.TraitCoherenceError(
                "trait reduction exceeds its depth budget",
                self.module.module_id,
                trait_name,
            )
        matches = self.linker._matching_impls(
            self.impls, trait_name, resolved_target
        )
        if not matches:
            raise type_link_old.TraitCoherenceError(
                "concrete constraint has no implementation",
                self.module.module_id,
                trait_name,
            )
        impl = matches[0]
        bindings = match_pattern(impl.head, resolved_target) or {}
        nested_seen = set(seen)
        nested_seen.add(key)
        for bound in impl.bounds:
            self.discharge_constraint(
                bound.trait_name,
                self.normalize(substitute(bound.target, bindings)),
                budget - 1,
                nested_seen,
            )

    def infer_scc(self, names: Sequence[str]) -> Dict[str, type_link_old.Scheme]:
        """Infer and jointly generalize one top-level binding SCC."""
        bindings = {binding.name: binding for binding in self.module.bindings}
        placeholders = {name: self.fresh("scc") for name in names}
        local_environment = dict(self.environment)
        for name in names:
            local_environment[name] = type_link_old.Scheme((), placeholders[name])
        types: Dict[str, type_link_old.TypeTerm] = {}
        constraints: List[type_link_old.TraitConstraint] = []
        for name in names:
            inferred, inferred_constraints = self.infer(bindings[name].expr, local_environment)
            self.unify_terms(placeholders[name], inferred)
            types[name] = inferred
            constraints.extend(inferred_constraints)
        for name in names:
            types[name] = self.normalize(self.resolve(types[name]))
        quantified: Set[str] = set()
        environment_vars = environment_free_vars(self.environment)
        for name in names:
            extra = free_type_vars(types[name]) - environment_vars
            if not _is_syntactic_value(bindings[name].expr):
                if extra:
                    raise type_link_old.TypeCheckError(
                        "expansive binding leaves a free type variable",
                        self.module.module_id,
                        name,
                    )
            else:
                quantified |= extra
        reduced = self.reduce_constraints(constraints, quantified)
        schemes: Dict[str, type_link_old.Scheme] = {}
        for name in names:
            body_variables = free_type_vars(types[name])
            for constraint in reduced:
                ambiguous = (
                    free_type_vars(constraint.target) & quantified
                ) - body_variables
                if ambiguous:
                    raise type_link_old.TraitCoherenceError(
                        "generalized constraint is ambiguous",
                        self.module.module_id,
                        constraint.trait_name,
                    )
            scheme = type_link_old.Scheme(
                tuple(sorted(quantified)), types[name], reduced
            )
            schemes[name] = scheme
            self.environment[name] = scheme
        return schemes


def environment_free_vars(environment: Dict[str, type_link_old.Scheme]) -> Set[str]:
    """Collect every free type variable occurring across an environment."""
    names: Set[str] = set()
    for scheme in environment.values():
        names |= free_type_vars(scheme.body)
        for constraint in scheme.constraints:
            names |= free_type_vars(constraint.target)
        names -= set(scheme.quantified)
    return names


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental type checker and linker over a module workspace."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: Dict[str, type_link_old.ModuleDef] = {}
        self._digests: Dict[str, Tuple[object, ...]] = {}
        self._schemes: Dict[str, Dict[str, type_link_old.Scheme]] = {}
        self._dirty: Set[str] = set()
        self._changed: Set[str] = set()
        self._rechecks: Dict[str, int] = {}

    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        self._validate_registration(module)
        self._modules[module.module_id] = module
        self._dirty.add(module.module_id)
        self._changed.add(module.module_id)
        self._rechecks[module.module_id] = 0

    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                "module is not registered", module.module_id
            )
        self._validate_imports(module, self._modules)
        staged = dict(self._modules)
        staged[module.module_id] = module
        cycle = self._find_cycle(staged)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports form a cycle", cycle
            )
        self._modules[module.module_id] = module
        self._dirty.add(module.module_id)
        self._changed.add(module.module_id)
        for dependent in self._transitive_dependents(module.module_id):
            self._dirty.add(dependent)

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module is not registered", module_id)
        for other in self._modules.values():
            if module_id in other.imports:
                raise type_link_old.MissingImportError(
                    "module is still imported", other.module_id, module_id
                )
        self._modules.pop(module_id)
        self._digests.pop(module_id, None)
        self._schemes.pop(module_id, None)
        self._dirty.discard(module_id)
        self._changed.discard(module_id)
        self._rechecks.pop(module_id, None)

    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        if not upserts and not removals:
            return type_link_old.WorkspaceReport((), (), 0)
        modules = dict(self._modules)
        digests = dict(self._digests)
        schemes = {key: dict(value) for key, value in self._schemes.items()}
        dirty = set(self._dirty)
        changed = set(self._changed)
        rechecks = dict(self._rechecks)

        upserted_ids = {module.module_id for module in upserts}
        for module_id in removals:
            if module_id not in modules and module_id not in upserted_ids:
                raise type_link_old.UnknownModuleError("module is not registered", module_id)
        removal_set = {module_id for module_id in removals if module_id not in upserted_ids}
        survivors = {
            module_id: module
            for module_id, module in modules.items()
            if module_id not in removal_set
        }
        for module_id in removal_set:
            for survivor in survivors.values():
                if module_id in survivor.imports:
                    raise type_link_old.MissingImportError(
                        "module is still imported", survivor.module_id, module_id
                    )
        for module_id in removal_set:
            modules.pop(module_id)
            digests.pop(module_id, None)
            schemes.pop(module_id, None)
            dirty.discard(module_id)
            changed.discard(module_id)
            rechecks.pop(module_id, None)

        for module in upserts:
            if module.module_id in modules:
                modules[module.module_id] = module
                dirty.add(module.module_id)
                changed.add(module.module_id)
                for dependent in self._dependents_in(modules, module.module_id):
                    dirty.add(dependent)
            else:
                modules[module.module_id] = module
                dirty.add(module.module_id)
                changed.add(module.module_id)
                rechecks.setdefault(module.module_id, 0)

        for module in modules.values():
            self._validate_imports(module, modules)
        cycle = self._find_cycle(modules)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports form a cycle", cycle
            )

        checked, skipped, total = self._run_check(
            modules, digests, schemes, dirty, changed, rechecks
        )
        self._modules = modules
        self._digests = digests
        self._schemes = schemes
        self._dirty = dirty
        self._changed = changed
        self._rechecks = rechecks
        return type_link_old.WorkspaceReport(tuple(checked), tuple(skipped), total)

    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        modules = dict(self._modules)
        digests = dict(self._digests)
        schemes = {key: dict(value) for key, value in self._schemes.items()}
        dirty = set(self._dirty)
        changed = set(self._changed)
        rechecks = dict(self._rechecks)
        checked, skipped, total = self._run_check(
            modules, digests, schemes, dirty, changed, rechecks
        )
        self._digests = digests
        self._schemes = schemes
        self._dirty = dirty
        self._changed = changed
        self._rechecks = rechecks
        return type_link_old.WorkspaceReport(tuple(checked), tuple(skipped), total)

    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module is not registered", module_id)
        if module_id in self._dirty or module_id not in self._schemes:
            raise type_link_old.TypeCheckError(
                "module is unchecked or binding is absent", module_id, binding_name
            )
        scheme = self._schemes[module_id].get(binding_name)
        if scheme is None:
            raise type_link_old.TypeCheckError(
                "module is unchecked or binding is absent", module_id, binding_name
            )
        return alpha_normalize_scheme(scheme)

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError("module is not registered", module_id)
        traits = self._visible_traits(self._modules, module_id)
        if trait_name not in traits:
            raise type_link_old.TraitCoherenceError(
                "trait is not visible", module_id, trait_name
            )
        impls = self._visible_impls(self._modules, module_id)
        matches = self._matching_impls(impls, trait_name, target_type)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                "trait implementation is not unique", module_id, trait_name
            )
        return matches[0]

    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules))

    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return (
            module_id in self._modules
            and module_id not in self._dirty
            and module_id in self._digests
        )

    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._rechecks.get(module_id, 0)

    def _validate_registration(self, module: type_link_old.ModuleDef) -> None:
        """Validate a newly registered module identifier and its imports."""
        if module.module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports itself", (module.module_id, module.module_id)
            )
        if module.module_id in self._modules:
            raise type_link_old.DuplicateModuleError(
                "module is already registered", module.module_id
            )
        self._validate_imports(module, self._modules)

    def _validate_imports(
        self,
        module: type_link_old.ModuleDef,
        modules: Dict[str, type_link_old.ModuleDef],
    ) -> None:
        """Validate that every declared import is registered."""
        for imported in module.imports:
            if imported not in modules:
                raise type_link_old.MissingImportError(
                    "imported module is not registered", module.module_id, imported
                )

    def _transitive_dependents(self, module_id: str) -> Set[str]:
        """Collect every module that transitively imports module_id."""
        return self._dependents_in(self._modules, module_id)

    def _dependents_in(
        self, modules: Dict[str, type_link_old.ModuleDef], module_id: str
    ) -> Set[str]:
        """Collect transitive dependents within a supplied module mapping."""
        dependents: Set[str] = set()
        frontier = [module_id]
        while frontier:
            current = frontier.pop()
            for candidate in modules.values():
                if current in candidate.imports and candidate.module_id not in dependents:
                    dependents.add(candidate.module_id)
                    frontier.append(candidate.module_id)
        dependents.discard(module_id)
        return dependents

    def _find_cycle(
        self, modules: Dict[str, type_link_old.ModuleDef]
    ) -> Optional[Tuple[str, ...]]:
        """Return an ordered import cycle when one exists."""
        state: Dict[str, int] = {}
        stack: List[str] = []

        def visit(module_id: str) -> Optional[Tuple[str, ...]]:
            state[module_id] = 1
            stack.append(module_id)
            for imported in modules[module_id].imports:
                imported_state = state.get(imported, 0)
                if imported_state == 1:
                    start = stack.index(imported)
                    return tuple(stack[start:] + [imported])
                if imported_state == 0:
                    found = visit(imported)
                    if found is not None:
                        return found
            stack.pop()
            state[module_id] = 2
            return None

        for module_id in sorted(modules):
            if state.get(module_id, 0) == 0:
                found = visit(module_id)
                if found is not None:
                    return found
        return None

    def _topological_order(
        self, modules: Dict[str, type_link_old.ModuleDef]
    ) -> List[str]:
        """Order registered modules dependency-first with a deterministic tie-break."""
        remaining = {
            module_id: set(module.imports) & set(modules) for module_id, module in modules.items()
        }
        order: List[str] = []
        ready = sorted(module_id for module_id, imports in remaining.items() if not imports)
        while ready:
            current = ready.pop(0)
            order.append(current)
            for module_id in sorted(remaining):
                if current in remaining[module_id]:
                    remaining[module_id].discard(current)
                    if not remaining[module_id]:
                        ready.append(module_id)
            ready.sort()
        return order

    def _visible_traits(
        self, modules: Dict[str, type_link_old.ModuleDef], module_id: str
    ) -> Dict[str, type_link_old.TraitDef]:
        """Collect traits declared in a module and its direct imports."""
        module = modules[module_id]
        traits: Dict[str, type_link_old.TraitDef] = {}
        for owner in [module_id] + sorted(module.imports):
            for trait in modules[owner].traits:
                traits.setdefault(trait.name, trait)
        return traits

    def _visible_impls(
        self, modules: Dict[str, type_link_old.ModuleDef], module_id: str
    ) -> List[type_link_old.TraitImpl]:
        """Collect trait implementations across a module's transitive import closure."""
        seen: Set[str] = set()
        frontier = [module_id]
        impls: List[type_link_old.TraitImpl] = []
        while frontier:
            current = frontier.pop(0)
            if current in seen:
                continue
            seen.add(current)
            impls.extend(modules[current].impls)
            for imported in modules[current].imports:
                frontier.append(imported)
        return impls

    def _supertrait_closure(
        self, module_id: str, traits: Dict[str, type_link_old.TraitDef]
    ) -> Dict[str, Set[str]]:
        """Compute transitive supertrait closures, rejecting cycles and unknown traits."""
        closure: Dict[str, Set[str]] = {}
        state: Dict[str, int] = {}

        def visit(name: str) -> Set[str]:
            current_state = state.get(name, 0)
            if current_state == 1:
                raise type_link_old.TraitCoherenceError(
                    "supertrait graph contains a cycle", module_id, name
                )
            if current_state == 2:
                return closure[name]
            trait = traits.get(name)
            if trait is None:
                raise type_link_old.TraitCoherenceError(
                    "supertrait is not visible", module_id, name
                )
            state[name] = 1
            collected: Set[str] = set()
            for supertrait in trait.supertraits:
                collected.add(supertrait)
                collected |= visit(supertrait)
            state[name] = 2
            closure[name] = collected
            return collected

        for name in sorted(traits):
            visit(name)
        return closure

    def _check_coherence(
        self, modules: Dict[str, type_link_old.ModuleDef], module_id: str
    ) -> None:
        """Validate trait, impl, orphan, entailment, and overlap axioms for one module."""
        traits = self._visible_traits(modules, module_id)
        impls = self._visible_impls(modules, module_id)
        closure = self._supertrait_closure(module_id, traits)
        for trait in traits.values():
            self._check_trait_def(module_id, trait)
        module = modules[module_id]
        for impl in module.impls:
            self._check_impl(module_id, module, impl, traits, impls, closure)
        self._check_overlap(module_id, impls)

    def _check_trait_def(self, module_id: str, trait: type_link_old.TraitDef) -> None:
        """Validate uniqueness of trait members and record well-formedness."""
        method_names = [method.name for method in trait.methods]
        if len(method_names) != len(set(method_names)):
            raise type_link_old.TraitCoherenceError(
                "trait declares a duplicate method", module_id, trait.name
            )
        if len(trait.assoc_types) != len(set(trait.assoc_types)):
            raise type_link_old.TraitCoherenceError(
                "trait declares a duplicate associated type", module_id, trait.name
            )
        for method in trait.methods:
            for parameter in method.params:
                if has_duplicate_record_fields(parameter):
                    raise type_link_old.TraitCoherenceError(
                        "record repeats a field name", module_id, trait.name
                    )
            if has_duplicate_record_fields(method.ret):
                raise type_link_old.TraitCoherenceError(
                    "record repeats a field name", module_id, trait.name
                )

    def _check_impl(
        self,
        module_id: str,
        module: type_link_old.ModuleDef,
        impl: type_link_old.TraitImpl,
        traits: Dict[str, type_link_old.TraitDef],
        impls: List[type_link_old.TraitImpl],
        closure: Dict[str, Set[str]],
    ) -> None:
        """Validate bounded impl well-formedness, orphan legality, and supertrait entailment."""
        trait = traits.get(impl.trait_name)
        if trait is None:
            raise type_link_old.TraitCoherenceError(
                "implemented trait is not visible", module_id, impl.trait_name
            )
        if has_duplicate_record_fields(impl.head):
            raise type_link_old.TraitCoherenceError(
                "record repeats a field name", module_id, impl.trait_name
            )
        for constraint in impl.bounds:
            if has_duplicate_record_fields(constraint.target):
                raise type_link_old.TraitCoherenceError(
                    "record repeats a field name", module_id, impl.trait_name
                )
        binding_names = [name for name, _term in impl.assoc_bindings]
        if len(binding_names) != len(set(binding_names)):
            raise type_link_old.TraitCoherenceError(
                "associated type is bound twice", module_id, impl.trait_name
            )
        if set(binding_names) != set(trait.assoc_types):
            raise type_link_old.TraitCoherenceError(
                "associated type bindings do not match the trait", module_id, impl.trait_name
            )
        for _name, bound_type in impl.assoc_bindings:
            if has_duplicate_record_fields(bound_type):
                raise type_link_old.TraitCoherenceError(
                    "record repeats a field name", module_id, impl.trait_name
                )
        for constraint in impl.bounds:
            if constraint.trait_name not in traits:
                raise type_link_old.TraitCoherenceError(
                    "bound trait is not visible", module_id, impl.trait_name
                )
            if not free_type_vars(constraint.target) <= free_type_vars(impl.head):
                raise type_link_old.TraitCoherenceError(
                    "bound mentions a variable absent from the impl head",
                    module_id,
                    impl.trait_name,
                )
        if impl.trait_name not in {trait_def.name for trait_def in module.traits}:
            head = impl.head
            if isinstance(head, type_link_old.TProj):
                pass
            elif not (
                isinstance(head, type_link_old.TCon) and head.name in module.type_decls
            ):
                raise type_link_old.TraitCoherenceError(
                    "orphan trait implementation", module_id, impl.trait_name
                )
        for super_name in sorted(closure.get(impl.trait_name, set())):
            if not self._has_entailed_super_impl(
                impl, super_name, impls, closure
            ):
                raise type_link_old.TraitCoherenceError(
                    "supertrait implementation is not entailed",
                    module_id,
                    impl.trait_name,
                )

    def _has_entailed_super_impl(
        self,
        impl: type_link_old.TraitImpl,
        super_name: str,
        impls: List[type_link_old.TraitImpl],
        closure: Dict[str, Set[str]],
    ) -> bool:
        """Report whether a matching supertrait implementation discharges all of its bounds."""
        for candidate in impls:
            if candidate.trait_name != super_name:
                continue
            bindings = match_pattern(candidate.head, impl.head)
            if bindings is None:
                continue
            required = [
                type_link_old.TraitConstraint(
                    constraint.trait_name, substitute(constraint.target, bindings)
                )
                for constraint in candidate.bounds
            ]
            if all(
                self._entails(constraint, impl.bounds, impls, closure, set())
                for constraint in required
            ):
                return True
        return False

    def _entails(
        self,
        required: type_link_old.TraitConstraint,
        bounds: Iterable[type_link_old.TraitConstraint],
        impls: List[type_link_old.TraitImpl],
        closure: Dict[str, Set[str]],
        seen: Set[Tuple[str, Tuple[object, ...]]],
    ) -> bool:
        """Report whether a bound is entailed by declared bounds or recursive implementation discharge."""
        for bound in bounds:
            if bound.target == required.target:
                if bound.trait_name == required.trait_name:
                    return True
                if required.trait_name in closure.get(bound.trait_name, set()):
                    return True
        key = (required.trait_name, canonical_term(required.target))
        if key in seen:
            return False
        seen.add(key)
        for candidate in impls:
            if candidate.trait_name != required.trait_name:
                continue
            bindings = match_pattern(candidate.head, required.target)
            if bindings is None:
                continue
            if all(
                self._entails(
                    type_link_old.TraitConstraint(
                        constraint.trait_name, substitute(constraint.target, bindings)
                    ),
                    bounds,
                    impls,
                    closure,
                    seen,
                )
                for constraint in candidate.bounds
            ):
                return True
        return False

    def _check_overlap(self, module_id: str, impls: List[type_link_old.TraitImpl]) -> None:
        """Reject distinct implementations whose freshened heads admit a common unifier."""
        for left_index, left in enumerate(impls):
            for right in impls[left_index + 1 :]:
                if left.trait_name != right.trait_name:
                    continue
                supply = FreshSupply()
                try:
                    unify(supply.freshen(left.head), supply.freshen(right.head))
                except UnificationFailure:
                    continue
                raise type_link_old.TraitCoherenceError(
                    "trait implementations overlap", module_id, left.trait_name
                )

    def _matching_impls(
        self,
        impls: List[type_link_old.TraitImpl],
        trait_name: str,
        target: type_link_old.TypeTerm,
    ) -> List[type_link_old.TraitImpl]:
        """Collect visible implementations of a trait whose head matches a target term."""
        matches: List[type_link_old.TraitImpl] = []
        for impl in impls:
            if impl.trait_name != trait_name:
                continue
            supply = FreshSupply()
            try:
                unify(supply.freshen(impl.head), target)
            except UnificationFailure:
                continue
            matches.append(impl)
        return matches

    def _normalize(
        self,
        term: type_link_old.TypeTerm,
        modules: Dict[str, type_link_old.ModuleDef],
        module_id: str,
    ) -> type_link_old.TypeTerm:
        """Normalize associated type projections using visible implementations."""
        impls = self._visible_impls(modules, module_id)
        return self._normalize_term(term, impls, module_id, set())

    def _normalize_term(
        self,
        term: type_link_old.TypeTerm,
        impls: List[type_link_old.TraitImpl],
        module_id: str,
        seen: Set[Tuple[type_link_old.TypeTerm, str, str]],
    ) -> type_link_old.TypeTerm:
        """Normalize one term, detecting cyclic associated type projections."""
        if isinstance(term, type_link_old.TVar):
            return term
        if isinstance(term, type_link_old.TCon):
            return type_link_old.TCon(
                term.name,
                tuple(
                    self._normalize_term(arg, impls, module_id, set(seen))
                    for arg in term.args
                ),
            )
        if isinstance(term, type_link_old.TFun):
            return type_link_old.TFun(
                self._normalize_term(term.param, impls, module_id, set(seen)),
                self._normalize_term(term.ret, impls, module_id, set(seen)),
            )
        if isinstance(term, type_link_old.TRecord):
            return type_link_old.TRecord(
                tuple(
                    (name, self._normalize_term(field_type, impls, module_id, set(seen)))
                    for name, field_type in term.fields
                )
            )
        if isinstance(term, type_link_old.TProj):
            target = self._normalize_term(term.target, impls, module_id, set(seen))
            key = (target, term.trait_name, term.assoc_name)
            if key in seen:
                raise type_link_old.TraitCoherenceError(
                    "associated type projection is cyclic", module_id, term.trait_name
                )
            seen = set(seen)
            seen.add(key)
            if isinstance(target, type_link_old.TVar):
                return type_link_old.TProj(target, term.trait_name, term.assoc_name)
            for impl in impls:
                if impl.trait_name != term.trait_name:
                    continue
                bindings = match_pattern(impl.head, target)
                if bindings is None:
                    continue
                bound = next(
                    (
                        bound_type
                        for name, bound_type in impl.assoc_bindings
                        if name == term.assoc_name
                    ),
                    None,
                )
                if bound is None:
                    raise type_link_old.TraitCoherenceError(
                        "associated type is not bound", module_id, term.trait_name
                    )
                return self._normalize_term(
                    substitute(bound, bindings), impls, module_id, seen
                )
            return type_link_old.TProj(target, term.trait_name, term.assoc_name)
        unreachable("unsupported type term")
        raise AssertionError("unreachable")

    def _run_check(
        self,
        modules: Dict[str, type_link_old.ModuleDef],
        digests: Dict[str, Tuple[object, ...]],
        schemes: Dict[str, Dict[str, type_link_old.Scheme]],
        dirty: Set[str],
        changed: Set[str],
        rechecks: Dict[str, int],
    ) -> Tuple[List[str], List[str], int]:
        """Incrementally certify dirty modules, applying early cutoff to stable dependents."""
        order = self._topological_order(modules)
        unstable: Set[str] = set()
        unstable_traits: Set[str] = set()
        tainted: Set[str] = set()
        checked: List[str] = []
        skipped: List[str] = []
        total = 0
        for module_id in order:
            module = modules[module_id]
            if module_id not in dirty and module_id in digests:
                skipped.append(module_id)
                continue
            upstream_unstable = any(
                imported in unstable for imported in module.imports
            )
            upstream_trait_unstable = any(
                imported in unstable_traits or imported in tainted
                for imported in module.imports
            )
            if (
                module_id in digests
                and module_id not in changed
                and not upstream_unstable
                and not upstream_trait_unstable
            ):
                dirty.discard(module_id)
                skipped.append(module_id)
                continue
            self._check_coherence(modules, module_id)
            module_schemes = self._infer_module(modules, module, schemes)
            digest = self._module_digest(module, module_schemes)
            prior = digests.get(module_id)
            if prior is not None and (prior[2], prior[3]) != (digest[2], digest[3]):
                unstable_traits.add(module_id)
            if prior != digest:
                unstable.add(module_id)
            if upstream_trait_unstable:
                tainted.add(module_id)
            digests[module_id] = digest
            schemes[module_id] = module_schemes
            dirty.discard(module_id)
            changed.discard(module_id)
            rechecks[module_id] = rechecks.get(module_id, 0) + 1
            checked.append(module_id)
            total += len(module.bindings)
        return checked, skipped, total

    def _infer_module(
        self,
        modules: Dict[str, type_link_old.ModuleDef],
        module: type_link_old.ModuleDef,
        schemes: Dict[str, Dict[str, type_link_old.Scheme]],
    ) -> Dict[str, type_link_old.Scheme]:
        """Infer and generalize every top-level binding of a module."""
        environment: Dict[str, type_link_old.Scheme] = {}
        for imported in module.imports:
            for name, scheme in schemes.get(imported, {}).items():
                environment.setdefault(name, scheme)
        names = [binding.name for binding in module.bindings]
        if len(names) != len(set(names)):
            duplicate = next(
                name for name in names if names.count(name) > 1
            )
            raise type_link_old.TypeCheckError(
                "duplicate top-level binding", module.module_id, duplicate
            )
        inference = _Inference(self, modules, module, schemes, environment)
        inferred: Dict[str, type_link_old.Scheme] = {}
        for component in self._strongly_connected_components(module):
            inferred.update(inference.infer_scc(component))
        return inferred

    def _strongly_connected_components(
        self, module: type_link_old.ModuleDef
    ) -> List[List[str]]:
        """Partition top-level bindings into dependency SCCs in dependency-first order."""
        names = [binding.name for binding in module.bindings]
        name_set = set(names)
        references: Dict[str, Set[str]] = {name: set() for name in names}
        for binding in module.bindings:
            self._collect_references(binding.expr, references[binding.name])
        adjacency = {
            name: sorted(target for target in references[name] if target in name_set)
            for name in names
        }
        index_counter = [0]
        indices: Dict[str, int] = {}
        lowlinks: Dict[str, int] = {}
        stack: List[str] = []
        on_stack: Set[str] = set()
        components: List[List[str]] = []

        def strong_connect(name: str) -> None:
            indices[name] = index_counter[0]
            lowlinks[name] = index_counter[0]
            index_counter[0] += 1
            stack.append(name)
            on_stack.add(name)
            for target in adjacency[name]:
                if target not in indices:
                    strong_connect(target)
                    lowlinks[name] = min(lowlinks[name], lowlinks[target])
                elif target in on_stack:
                    lowlinks[name] = min(lowlinks[name], indices[target])
            if lowlinks[name] == indices[name]:
                component: List[str] = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == name:
                        break
                components.append(sorted(component, key=lambda item: names.index(item)))

        for name in names:
            if name not in indices:
                strong_connect(name)
        return components

    def _collect_references(self, expr: type_link_old.Expr, collected: Set[str]) -> None:
        """Collect bare variable references appearing in an expression."""
        if isinstance(expr, type_link_old.Var):
            if "." not in expr.name:
                collected.add(expr.name)
            return
        if isinstance(expr, type_link_old.Lam):
            self._collect_references(expr.body, collected)
            return
        if isinstance(expr, type_link_old.App):
            self._collect_references(expr.func, collected)
            self._collect_references(expr.arg, collected)
            return
        if isinstance(expr, type_link_old.Let):
            self._collect_references(expr.value, collected)
            self._collect_references(expr.body, collected)
            return
        if isinstance(expr, type_link_old.Record):
            for _name, field_expr in expr.fields:
                self._collect_references(field_expr, collected)
            return
        if isinstance(expr, type_link_old.FieldAccess):
            self._collect_references(expr.target, collected)
            return
        if isinstance(expr, type_link_old.TraitMethodCall):
            self._collect_references(expr.receiver, collected)
            for argument in expr.args:
                self._collect_references(argument, collected)

    def _module_digest(
        self,
        module: type_link_old.ModuleDef,
        schemes: Dict[str, type_link_old.Scheme],
    ) -> Tuple[object, ...]:
        """Compute the exported signature digest used for early cutoff."""
        bindings = tuple(
            sorted(
                (
                    (
                        binding.name,
                        normalized.quantified,
                        canonical_term(normalized.body),
                        canonical_constraints(normalized.constraints),
                    )
                    for binding in module.bindings
                    for normalized in (alpha_normalize_scheme(schemes[binding.name]),)
                ),
                key=lambda item: item[0],
            )
        )
        traits = tuple(
            canonical_trait_def(trait)
            for trait in sorted(module.traits, key=lambda declared: declared.name)
        )
        impls = tuple(
            sorted(
                (
                    impl.trait_name,
                    canonical_term(alpha_normalize_term(impl.head)),
                )
                for impl in module.impls
            )
        )
        return (bindings, tuple(sorted(module.type_decls)), traits, impls)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T01:07:41Z
# LAST_CHANGED: 2026-11-21T01:06:56Z
# CHANGES:
# - [2026-11-21T01:06:56Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:06:56Z
# CROSS_QA_A_AUDIT: 2026-11-21T01:07:39Z
# CROSS_QA_B_AUDIT: 2026-11-21T01:07:41Z
# QA_AUDIT: 2026-11-21T01:06:56Z
# TEST_REQ_AUDIT: 2026-11-21T01:07:01Z
# --- END AUTOFAB METADATA ---

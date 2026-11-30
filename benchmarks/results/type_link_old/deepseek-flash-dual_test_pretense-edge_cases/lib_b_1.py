# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261120_210937_deepseek-flash_type_link_old_dual_test_pretense
# Timestamp: 2026-11-20T21:09:37.611453+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_test_pretense
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,144,938
#   Cached Inbound Tokens:   230,987,392
#   Outbound Tokens:         950,509
#   Total Tokens:            233,082,839
#   Financial Cost ($USD):   $1.4350
#   Wall Clock Duration:     5500.59s
#   Step Latencies (s):      [85.7, 303.2, 860.6, 639.0, 147.7, 200.6, 337.9, 163.0, 108.9, 66.3, 74.5, 199.3, 126.7, 275.5, 96.4, 10.2, 123.0, 17.9, 10.3, 10.2, 10.2, 10.2, 10.2, 10.2, 92.3, 20.3, 152.2, 39.4, 127.2, 276.0, 126.8, 158.7, 42.5, 103.3, 62.4, 84.3, 52.5, 63.1, 84.3, 138.0, 52.5, 105.6, 169.7, 73.6, 42.0, 41.8, 84.4, 52.8, 52.5, 84.2, 20.7, 41.7, 31.3, 52.5, 126.8, 115.9, 52.6, 63.3, 41.8, 52.4, 73.8, 63.0, 41.8, 94.8, 62.9, 41.9, 31.4, 41.9, 20.7]
#   Role Execution Rounds:   cross_qa_tp: 17, dual_baseline_a: 13, dual_pretense_baseline: 10, dual_pretense_spec_qa: 14, dual_spec_qa_a: 13, edge_cases: 1, low: 1 (Total: 69)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       150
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
@dataclass(frozen=True)
class TypeLinkError(Exception):
    """Base contract error for incremental type linking operations."""

    message: str


@data_type
@dataclass(frozen=True)
class UnknownModuleError(TypeLinkError):
    """Raised when referencing an unregistered module identifier."""

    module_id: str


@data_type
@dataclass(frozen=True)
class DuplicateModuleError(TypeLinkError):
    """Raised when registering a module identifier that already exists."""

    module_id: str


@data_type
@dataclass(frozen=True)
class ModuleDependencyCycleError(TypeLinkError):
    """Raised when module imports form a directed dependency cycle."""

    cycle: tuple[str, ...]


@data_type
@dataclass(frozen=True)
class MissingImportError(TypeLinkError):
    """Raised when a module declares an unregistered import or a needed import remains."""

    module_id: str
    missing_import: str


@data_type
@dataclass(frozen=True)
class TypeCheckError(TypeLinkError):
    """Raised when Hindley-Milner inference, unification, or binding lookup fails."""

    module_id: str
    binding_name: str


@data_type
@dataclass(frozen=True)
class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, orphan rules, entailment, or overlap checks fail."""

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
    """Trait declaration with supertraits, associated types, and method signatures."""

    name: str
    type_param: str
    supertraits: tuple[str, ...] = ()
    methods: tuple[MethodSig, ...] = ()
    assoc_types: tuple[str, ...] = ()


@data_type
@dataclass(frozen=True)
class TraitImpl:
    """Trait implementation with a head term, bounds, and associated bindings."""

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
    """Incremental Hindley-Milner type checker, coherence verifier, and linker."""

    @operation
    def register_module(self, module: ModuleDef) -> None:
        """Register a new module definition in an unchecked state.

        PRECONDITIONS:
            - WHEN module.module_id is already registered, MUST raise DuplicateModuleError.
            - WHEN module.module_id appears in module.imports, MUST raise ModuleDependencyCycleError.
            - WHEN any import in module.imports is not registered, MUST raise MissingImportError.

        POSTCONDITIONS:
            - MUST record module as registered and unchecked without modifying existing modules
              or check counts.
        """
        ...

    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its dependents.

        PRECONDITIONS:
            - WHEN module.module_id is not registered, MUST raise UnknownModuleError.
            - WHEN any import in module.imports is not registered, MUST raise MissingImportError.
            - WHEN updating module.imports introduces a dependency cycle, MUST raise
              ModuleDependencyCycleError.

        POSTCONDITIONS:
            - MUST replace the module definition and mark the module and its transitive
              dependents unchecked.
        """
        ...

    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports.

        PRECONDITIONS:
            - WHEN module_id is not registered, MUST raise UnknownModuleError.
            - WHEN another registered module imports module_id, MUST raise MissingImportError.

        POSTCONDITIONS:
            - MUST remove module_id from the registered workspace.
        """
        ...

    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace.

        PRECONDITIONS:
            - WHEN any removal is unregistered or remains imported by a surviving module,
              MUST raise UnknownModuleError or MissingImportError.
            - WHEN any resulting module has an unregistered import, MUST raise MissingImportError.
            - WHEN the resulting import graph contains a directed cycle, MUST raise
              ModuleDependencyCycleError.
            - WHEN any trait coherence, orphan, supertrait, or overlap check fails, MUST raise
              TraitCoherenceError.
            - WHEN any Hindley-Milner type inference or unification check fails, MUST raise
              TypeCheckError.

        POSTCONDITIONS:
            - MUST commit all upserts and removals atomically, apply early-cutoff memoization,
              and return the resulting WorkspaceReport.
        """
        ...

    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order.

        PRECONDITIONS:
            - WHEN any trait coherence, orphan, supertrait, or overlap check fails, MUST raise
              TraitCoherenceError.
            - WHEN any Hindley-Milner type inference or unification check fails, MUST raise
              TypeCheckError.

        POSTCONDITIONS:
            - MUST verify unchecked modules in dependency-first topological order, skip downstream
              dependents when an updated module's normalized exported signature matches its prior
              certified snapshot, and return a WorkspaceReport.
        """
        ...

    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal type scheme for a checked binding.

        PRECONDITIONS:
            - WHEN module_id is not registered, MUST raise UnknownModuleError.
            - WHEN module_id is unchecked or binding_name is absent from module_id, MUST raise
              TypeCheckError.

        POSTCONDITIONS:
            - MUST return the canonical alpha-normalized principal Scheme for binding_name.
        """
        ...

    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        """Resolve the unique visible trait implementation matching target_type.

        PRECONDITIONS:
            - WHEN module_id is not registered, MUST raise UnknownModuleError.
            - WHEN trait_name is not visible in module_id or zero or multiple visible
              implementations unify with target_type, MUST raise TraitCoherenceError.

        POSTCONDITIONS:
            - MUST return the unique TraitImpl in module_id's visible transitive closure whose
              head unifies with target_type.
        """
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
# LAST_CLEANED: 2026-11-20T22:37:42Z
# LAST_CHANGED: 2026-11-20T22:37:42Z
# CHANGES:
# - [2026-11-20T22:37:42Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:37:42Z
# QA_AUDIT: 2026-11-20T22:37:42Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""External mechanics for incremental Hindley-Milner type checking and linking.

This module realizes the equational and structural laws of the external type
linking boundary as pure helpers: free type variable collection, capture-free
substitution, one-way trait-head matching, associated type projection
normalization, structural unification with an occurs check, record field
canonicalization, and polymorphic scheme instantiation.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from .type_link_old import (
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitConstraint,
    TraitImpl,
    TypeTerm,
)


def free_type_vars(term: TypeTerm) -> frozenset[str]:
    """Return every type variable name occurring in a type term."""
    if isinstance(term, TVar):
        return frozenset((term.name,))
    if isinstance(term, TCon):
        collected: set[str] = set()
        for argument in term.args:
            collected.update(free_type_vars(argument))
        return frozenset(collected)
    if isinstance(term, TFun):
        return free_type_vars(term.param) | free_type_vars(term.ret)
    if isinstance(term, TRecord):
        collected = set()
        for _, field_type in term.fields:
            collected.update(free_type_vars(field_type))
        return frozenset(collected)
    if isinstance(term, TProj):
        return free_type_vars(term.target)
    raise AssertionError("unexpected type term")


def scheme_free_type_vars(scheme: Scheme) -> frozenset[str]:
    """Return free type variables of a scheme after removing quantified names."""
    collected: set[str] = set(free_type_vars(scheme.body))
    for constraint in scheme.constraints:
        collected.update(free_type_vars(constraint.target))
    return frozenset(collected - set(scheme.quantified))


def apply_substitution(
    substitution: Mapping[str, TypeTerm],
    term: TypeTerm,
) -> TypeTerm:
    """Distribute a type variable substitution homomorphically over a term."""
    if isinstance(term, TVar):
        return substitution.get(term.name, term)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(apply_substitution(substitution, a) for a in term.args))
    if isinstance(term, TFun):
        return TFun(
            apply_substitution(substitution, term.param),
            apply_substitution(substitution, term.ret),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, apply_substitution(substitution, t)) for name, t in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            apply_substitution(substitution, term.target),
            term.trait_name,
            term.assoc_name,
        )
    raise AssertionError("unexpected type term")


def occurs_in(name: str, term: TypeTerm) -> bool:
    """Return whether a type variable name occurs anywhere inside a term."""
    return name in free_type_vars(term)


def match_pattern(pattern: TypeTerm, target: TypeTerm) -> dict[str, TypeTerm] | None:
    """Match an implementation head pattern one way against a target term."""
    bindings: dict[str, TypeTerm] = {}
    if _match_into(pattern, target, bindings):
        return bindings
    return None


def _match_into(
    pattern: TypeTerm,
    target: TypeTerm,
    bindings: dict[str, TypeTerm],
) -> bool:
    """Accumulate one-way pattern bindings without rebinding a variable differently."""
    if isinstance(pattern, TVar):
        bound = bindings.get(pattern.name)
        if bound is None:
            bindings[pattern.name] = target
            return True
        return bound == target
    if isinstance(pattern, TCon):
        if not isinstance(target, TCon):
            return False
        if target.name != pattern.name or len(target.args) != len(pattern.args):
            return False
        return all(
            _match_into(pattern_argument, target_argument, bindings)
            for pattern_argument, target_argument in zip(pattern.args, target.args)
        )
    if isinstance(pattern, TFun):
        if not isinstance(target, TFun):
            return False
        return _match_into(pattern.param, target.param, bindings) and _match_into(
            pattern.ret, target.ret, bindings
        )
    if isinstance(pattern, TRecord):
        if not isinstance(target, TRecord):
            return False
        pattern_fields = dict(pattern.fields)
        target_fields = dict(target.fields)
        if set(pattern_fields) != set(target_fields):
            return False
        return all(
            _match_into(pattern_fields[name], target_fields[name], bindings)
            for name in sorted(pattern_fields)
        )
    if isinstance(pattern, TProj):
        if not isinstance(target, TProj):
            return False
        if target.trait_name != pattern.trait_name:
            return False
        if target.assoc_name != pattern.assoc_name:
            return False
        return _match_into(pattern.target, target.target, bindings)
    raise AssertionError("unexpected type pattern")


def normalize_projections(term: TypeTerm, impls: Sequence[TraitImpl]) -> TypeTerm:
    """Rewrite associated type projections whose target matches a visible impl."""
    if isinstance(term, TProj):
        normalized_target = normalize_projections(term.target, impls)
        for impl in impls:
            if impl.trait_name != term.trait_name:
                continue
            bindings = match_pattern(impl.head, normalized_target)
            if bindings is None:
                continue
            bound = _lookup_assoc(impl.assoc_bindings, term.assoc_name)
            if bound is not None:
                return apply_substitution(bindings, bound)
        return TProj(normalized_target, term.trait_name, term.assoc_name)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(normalize_projections(a, impls) for a in term.args))
    if isinstance(term, TFun):
        return TFun(
            normalize_projections(term.param, impls),
            normalize_projections(term.ret, impls),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, normalize_projections(t, impls)) for name, t in term.fields)
        )
    if isinstance(term, TVar):
        return term
    raise AssertionError("unexpected type term")


def _lookup_assoc(
    bindings: tuple[tuple[str, TypeTerm], ...],
    assoc_name: str,
) -> TypeTerm | None:
    """Return the bound type term for an associated type name, if present."""
    for name, bound in bindings:
        if name == assoc_name:
            return bound
    return None


def unify(left: TypeTerm, right: TypeTerm) -> tuple[bool, dict[str, TypeTerm]]:
    """Unify two type terms, returning success and the accumulated substitution."""
    substitution: dict[str, TypeTerm] = {}
    if _unify_into(left, right, substitution):
        return True, substitution
    return False, {}


def _unify_into(
    left: TypeTerm,
    right: TypeTerm,
    substitution: dict[str, TypeTerm],
) -> bool:
    """Unify two terms under a mutable substitution with an occurs check."""
    resolved_left = apply_substitution(substitution, left)
    resolved_right = apply_substitution(substitution, right)
    if isinstance(resolved_left, TVar):
        if isinstance(resolved_right, TVar) and resolved_right.name == resolved_left.name:
            return True
        if occurs_in(resolved_left.name, resolved_right):
            return False
        substitution[resolved_left.name] = resolved_right
        return True
    if isinstance(resolved_right, TVar):
        if occurs_in(resolved_right.name, resolved_left):
            return False
        substitution[resolved_right.name] = resolved_left
        return True
    if isinstance(resolved_left, TCon):
        if not isinstance(resolved_right, TCon):
            return False
        if resolved_left.name != resolved_right.name:
            return False
        if len(resolved_left.args) != len(resolved_right.args):
            return False
        return all(
            _unify_into(left_argument, right_argument, substitution)
            for left_argument, right_argument in zip(resolved_left.args, resolved_right.args)
        )
    if isinstance(resolved_left, TFun):
        if not isinstance(resolved_right, TFun):
            return False
        return _unify_into(resolved_left.param, resolved_right.param, substitution) and (
            _unify_into(resolved_left.ret, resolved_right.ret, substitution)
        )
    if isinstance(resolved_left, TRecord):
        if not isinstance(resolved_right, TRecord):
            return False
        left_fields = dict(resolved_left.fields)
        right_fields = dict(resolved_right.fields)
        if len(left_fields) != len(resolved_left.fields):
            return False
        if len(right_fields) != len(resolved_right.fields):
            return False
        if set(left_fields) != set(right_fields):
            return False
        return all(
            _unify_into(left_fields[name], right_fields[name], substitution)
            for name in sorted(left_fields)
        )
    if isinstance(resolved_left, TProj):
        if not isinstance(resolved_right, TProj):
            return False
        if resolved_left.trait_name != resolved_right.trait_name:
            return False
        if resolved_left.assoc_name != resolved_right.assoc_name:
            return False
        return _unify_into(resolved_left.target, resolved_right.target, substitution)
    raise AssertionError("unexpected type term")


def sort_record_fields(term: TypeTerm) -> TypeTerm:
    """Canonicalize a term by sorting every record's fields by field name."""
    if isinstance(term, TRecord):
        return TRecord(
            tuple(
                sorted(
                    ((name, sort_record_fields(field_type)) for name, field_type in term.fields),
                    key=lambda pair: pair[0],
                )
            )
        )
    if isinstance(term, TCon):
        return TCon(term.name, tuple(sort_record_fields(a) for a in term.args))
    if isinstance(term, TFun):
        return TFun(sort_record_fields(term.param), sort_record_fields(term.ret))
    if isinstance(term, TProj):
        return TProj(sort_record_fields(term.target), term.trait_name, term.assoc_name)
    if isinstance(term, TVar):
        return term
    raise AssertionError("unexpected type term")


def instantiate(
    scheme: Scheme,
    fresh_names: Sequence[str],
) -> tuple[TypeTerm, tuple[TraitConstraint, ...]]:
    """Replace quantified variables with distinct fresh variables and emit constraints."""
    mapping = {name: TVar(fresh) for name, fresh in zip(scheme.quantified, fresh_names)}
    body = apply_substitution(mapping, scheme.body)
    constraints = tuple(
        TraitConstraint(constraint.trait_name, apply_substitution(mapping, constraint.target))
        for constraint in scheme.constraints
    )
    return body, constraints


def rename_variables(term: TypeTerm, names: Sequence[str]) -> tuple[TypeTerm, dict[str, str]]:
    """Rename every distinct type variable in first-appearance order to fresh names."""
    mapping: dict[str, str] = {}
    return _rename_into(term, names, mapping), mapping


def _rename_into(term: TypeTerm, names: Sequence[str], mapping: dict[str, str]) -> TypeTerm:
    """Recursively rename variables, allocating names on first appearance."""
    if isinstance(term, TVar):
        if term.name not in mapping:
            mapping[term.name] = names[len(mapping) % len(names)]
        return TVar(mapping[term.name])
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_rename_into(a, names, mapping) for a in term.args))
    if isinstance(term, TFun):
        return TFun(
            _rename_into(term.param, names, mapping),
            _rename_into(term.ret, names, mapping),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, _rename_into(t, names, mapping)) for name, t in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            _rename_into(term.target, names, mapping),
            term.trait_name,
            term.assoc_name,
        )
    raise AssertionError("unexpected type term")

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T21:46:04Z
# LAST_CHANGED: 2026-11-20T21:46:04Z
# CHANGES:
# - [2026-11-20T21:46:04Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T21:46:04Z
# QA_AUDIT: 2026-11-20T21:46:04Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory implementation of the incremental Hindley-Milner type linker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Sequence

from support.lib.framework import operation, override
from support.lib.lifecycle import InTier, SystemTier, singleton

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
from .type_link_old_laws import (
    apply_substitution,
    free_type_vars,
    match_pattern,
    instantiate,
    normalize_projections,
    scheme_free_type_vars,
    sort_record_fields,
    unify,
)


@dataclass(frozen=True)
class _CertifiedModule:
    """Certified observable exports of a successfully checked module."""

    module: ModuleDef
    schemes: tuple[tuple[str, Scheme], ...]
    exported_digest: str
    trait_closure_digest: str
    imports: tuple[tuple[str, str, str], ...]


@dataclass
class _Inference:
    """Mutable inference scratch state for one module check."""

    module_id: str
    substitution: dict[str, TypeTerm]
    constraints: list[TraitConstraint]
    counter: int = 0

    def fresh(self) -> TVar:
        self.counter += 1
        return TVar(f"v{self.counter}")


@singleton
class TypeLinkerImpl(TypeLinker, InTier[SystemTier]):
    """In-memory incremental type checker, coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._rechecks: dict[str, int] = {}
        self._snapshots: dict[str, _CertifiedModule] = {}

    @override
    @operation
    def register_module(self, module: ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise DuplicateModuleError(
                f"module '{module.module_id}' is already registered",
                module.module_id,
            )
        if module.module_id in module.imports:
            raise ModuleDependencyCycleError(
                f"module '{module.module_id}' imports itself",
                (module.module_id,),
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module '{module.module_id}' imports unknown module '{imported}'",
                    module.module_id,
                    imported,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._rechecks[module.module_id] = 0
        self._snapshots.pop(module.module_id, None)

    @override
    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate its dependents."""
        module_id = module.module_id
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module '{module_id}' is not registered",
                module_id,
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module '{module_id}' imports unknown module '{imported}'",
                    module_id,
                    imported,
                )
        staged = dict(self._modules)
        staged[module_id] = module
        self._topological_order(staged)
        self._modules = staged
        for dependent in self._reverse_closure(staged, module_id):
            self._checked[dependent] = False

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module '{module_id}' is not registered",
                module_id,
            )
        for importer, module in self._modules.items():
            if module_id in module.imports:
                raise MissingImportError(
                    f"module '{importer}' still imports '{module_id}'",
                    importer,
                    module_id,
                )
        self._remove_from_state(module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply module upserts and removals and verify the workspace."""
        if not upserts and not removals:
            total = sum(len(module.bindings) for module in self._modules.values())
            return WorkspaceReport((), (), total)
        modules = dict(self._modules)
        checked = dict(self._checked)
        rechecks = dict(self._rechecks)
        snapshots = dict(self._snapshots)
        removed = set(removals)
        for module_id in removals:
            if module_id not in modules:
                raise UnknownModuleError(
                    f"module '{module_id}' is not registered",
                    module_id,
                )
        for module_id in removals:
            for importer, module in modules.items():
                if importer in removed:
                    continue
                if module_id in module.imports:
                    raise MissingImportError(
                        f"module '{importer}' still imports '{module_id}'",
                        importer,
                        module_id,
                    )
        for module_id in removals:
            modules.pop(module_id)
            checked.pop(module_id, None)
            rechecks.pop(module_id, None)
            snapshots.pop(module_id, None)
        for module in upserts:
            modules[module.module_id] = module
            checked.setdefault(module.module_id, False)
            rechecks.setdefault(module.module_id, 0)
        for module in modules.values():
            for imported in module.imports:
                if imported not in modules:
                    raise MissingImportError(
                        f"module '{module.module_id}' imports unknown module '{imported}'",
                        module.module_id,
                        imported,
                    )
        self._topological_order(modules)
        for module in upserts:
            for dependent in self._reverse_closure(modules, module.module_id):
                checked[dependent] = False
        report, checked, rechecks, snapshots = self._check_staged(
            modules,
            checked,
            rechecks,
            snapshots,
        )
        self._modules = modules
        self._checked = checked
        self._rechecks = rechecks
        self._snapshots = snapshots
        return report

    @override
    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check all unchecked modules in dependency-first order."""
        report, checked, rechecks, snapshots = self._check_staged(
            dict(self._modules),
            dict(self._checked),
            dict(self._rechecks),
            dict(self._snapshots),
        )
        self._checked = checked
        self._rechecks = rechecks
        self._snapshots = snapshots
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal scheme for a checked binding."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module '{module_id}' is not registered",
                module_id,
            )
        snapshot = self._snapshots.get(module_id)
        if not self._checked.get(module_id, False) or snapshot is None:
            raise TypeCheckError(
                f"module '{module_id}' is not checked",
                module_id,
                binding_name,
            )
        for name, scheme in snapshot.schemes:
            if name == binding_name:
                return scheme
        raise TypeCheckError(
            f"binding '{binding_name}' is not exported by module '{module_id}'",
            module_id,
            binding_name,
        )

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        """Resolve the unique visible trait implementation matching target_type."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module '{module_id}' is not registered",
                module_id,
            )
        visible_modules = self._visible_modules(module_id)
        traits, impls = self._visible_declarations(visible_modules)
        if trait_name not in traits:
            raise TraitCoherenceError(
                f"trait '{trait_name}' is not visible from module '{module_id}'",
                module_id,
                trait_name,
            )
        visible = [impl for impl, _ in impls]
        normalized = self._normalize_resolution(
            target_type,
            visible,
            module_id,
            trait_name,
            frozenset(),
            None,
        )
        matches: list[TraitImpl] = []
        for impl in visible:
            if impl.trait_name != trait_name:
                continue
            head = impl.head
            if isinstance(head, TProj):
                head = self._normalize_resolution(
                    head,
                    visible,
                    module_id,
                    trait_name,
                    frozenset(),
                    impl,
                )
            freshened = self._freshen(head, "r")
            if unify(freshened, normalized)[0]:
                matches.append(impl)
        if len(matches) != 1:
            raise TraitCoherenceError(
                f"trait '{trait_name}' has {len(matches)} matching implementations",
                module_id,
                trait_name,
            )
        return matches[0]

    def _normalize_resolution(
        self,
        term: TypeTerm,
        impls: Sequence[TraitImpl],
        module_id: str,
        trait_name: str,
        seen: frozenset[tuple[TypeTerm, str, str]],
        excluded: TraitImpl | None,
    ) -> TypeTerm:
        """Normalize projections for resolution, rejecting cyclic associated types."""
        if isinstance(term, TProj):
            target = self._normalize_resolution(
                term.target,
                impls,
                module_id,
                trait_name,
                seen,
                excluded,
            )
            if isinstance(target, TVar):
                raise TraitCoherenceError(
                    f"projection on a bare type variable cannot normalize for '{trait_name}'",
                    module_id,
                    trait_name,
                )
            key = (target, term.trait_name, term.assoc_name)
            if key in seen:
                raise TraitCoherenceError(
                    f"cyclic associated type projection for '{trait_name}'",
                    module_id,
                    trait_name,
                )
            for impl in impls:
                if impl is excluded:
                    continue
                if impl.trait_name != term.trait_name:
                    continue
                bindings = match_pattern(impl.head, target)
                if bindings is None:
                    continue
                assoc_bindings = dict(impl.assoc_bindings)
                rewritten = apply_substitution(
                    bindings,
                    assoc_bindings.get(term.assoc_name, term),
                )
                return self._normalize_resolution(
                    rewritten,
                    impls,
                    module_id,
                    trait_name,
                    seen | {key},
                    excluded,
                )
            raise TraitCoherenceError(
                f"projection '{term.assoc_name}' does not normalize for '{trait_name}'",
                module_id,
                trait_name,
            )
        return term

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules))

    @override
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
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
        return self._rechecks.get(module_id, 0)

    def _remove_from_state(self, module_id: str) -> None:
        """Drop a module and every certification artifact tied to it."""
        del self._modules[module_id]
        self._checked.pop(module_id, None)
        self._rechecks.pop(module_id, None)
        self._snapshots.pop(module_id, None)

    def _topological_order(self, modules: dict[str, ModuleDef]) -> list[str]:
        """Return a deterministic dependency-first ordering or reject a cycle."""
        order: list[str] = []
        visited: set[str] = set()
        active: list[str] = []

        def visit(module_id: str) -> None:
            if module_id in visited:
                return
            if module_id in active:
                start = active.index(module_id)
                raise ModuleDependencyCycleError(
                    f"module dependency cycle involving '{module_id}'",
                    tuple(active[start:] + [module_id]),
                )
            active.append(module_id)
            for imported in modules[module_id].imports:
                visit(imported)
            active.pop()
            visited.add(module_id)
            order.append(module_id)

        for module_id in sorted(modules):
            visit(module_id)
        return order

    def _reverse_closure(self, modules: dict[str, ModuleDef], module_id: str) -> set[str]:
        """Return module_id plus every module transitively importing it."""
        closure = {module_id}
        changed = True
        while changed:
            changed = False
            for other_id, module in modules.items():
                if other_id in closure:
                    continue
                if closure.intersection(module.imports):
                    closure.add(other_id)
                    changed = True
        return closure

    def _visible_modules(self, module_id: str) -> list[str]:
        """Return the deterministic transitive import closure including module_id."""
        seen: set[str] = set()
        pending = [module_id]
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            pending.extend(self._modules[current].imports)
        return sorted(seen)

    def _visible_declarations(
        self,
        module_ids: Sequence[str],
    ) -> tuple[dict[str, TraitDef], list[tuple[TraitImpl, str]]]:
        """Collect visible trait definitions and implementations with owners."""
        traits: dict[str, TraitDef] = {}
        impls: list[tuple[TraitImpl, str]] = []
        for visible_id in module_ids:
            module = self._modules[visible_id]
            for trait in module.traits:
                traits[trait.name] = trait
            for impl in module.impls:
                impls.append((impl, visible_id))
        return traits, impls

    def _check_staged(
        self,
        modules: dict[str, ModuleDef],
        checked: dict[str, bool],
        rechecks: dict[str, int],
        snapshots: dict[str, _CertifiedModule],
    ) -> tuple[WorkspaceReport, dict[str, bool], dict[str, int], dict[str, _CertifiedModule]]:
        """Check staged modules and return committed copies without mutating inputs."""
        staged_checked = dict(checked)
        staged_rechecks = dict(rechecks)
        staged_snapshots = dict(snapshots)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        previous_modules = self._modules
        self._modules = modules
        try:
            for module_id in self._topological_order(modules):
                module = modules[module_id]
                previous = staged_snapshots.get(module_id)
                if staged_checked.get(module_id, False) and previous is not None:
                    skipped_modules.append(module_id)
                    continue
                if previous is not None and self._cutoff_applies(module, previous, staged_snapshots):
                    staged_checked[module_id] = True
                    skipped_modules.append(module_id)
                    continue
                certified = self._certify(modules, module, staged_snapshots)
                staged_snapshots[module_id] = certified
                staged_checked[module_id] = True
                staged_rechecks[module_id] = staged_rechecks.get(module_id, 0) + 1
                checked_modules.append(module_id)
        finally:
            self._modules = previous_modules
        total = sum(len(module.bindings) for module in modules.values())
        report = WorkspaceReport(tuple(checked_modules), tuple(skipped_modules), total)
        return report, staged_checked, staged_rechecks, staged_snapshots

    def _cutoff_applies(
        self,
        module: ModuleDef,
        previous: _CertifiedModule,
        snapshots: dict[str, _CertifiedModule],
    ) -> bool:
        """Return whether a dependent's certified exports remain valid unchanged."""
        if previous.module != module:
            return False
        recorded = {entry[0]: (entry[1], entry[2]) for entry in previous.imports}
        for imported in module.imports:
            current = snapshots[imported]
            if (current.exported_digest, current.trait_closure_digest) != recorded[imported]:
                return False
        return True

    def _certify(
        self,
        modules: dict[str, ModuleDef],
        module: ModuleDef,
        snapshots: dict[str, _CertifiedModule],
    ) -> _CertifiedModule:
        """Certify a single module against its visible transitive closure."""
        visible_ids = self._visible_ids(modules, module.module_id)
        traits, impls = self._visible_declarations(visible_ids)
        self._validate_coherence(modules, module.module_id, traits, impls)
        schemes = self._infer_module(modules, module, snapshots, traits)
        exported = self._export_digest(module, schemes)
        closure = self._closure_digest(visible_ids)
        imports = tuple(
            (
                imported,
                snapshots[imported].exported_digest,
                snapshots[imported].trait_closure_digest,
            )
            for imported in module.imports
        )
        return _CertifiedModule(module, schemes, exported, closure, imports)

    def _visible_ids(self, modules: dict[str, ModuleDef], module_id: str) -> list[str]:
        """Return the transitive import closure of a staged module."""
        seen: set[str] = set()
        pending = [module_id]
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            pending.extend(modules[current].imports)
        return sorted(seen)

    def _validate_coherence(
        self,
        modules: dict[str, ModuleDef],
        module_id: str,
        traits: dict[str, TraitDef],
        impls: list[tuple[TraitImpl, str]],
    ) -> None:
        """Verify supertrait acyclicity, membership, well-formedness, and overlap."""
        self._require_acyclic_supertraits(module_id, traits)
        for trait in traits.values():
            method_names = [method.name for method in trait.methods]
            if len(method_names) != len(set(method_names)):
                raise TraitCoherenceError(
                    f"trait '{trait.name}' declares duplicate methods",
                    module_id,
                    trait.name,
                )
            if len(trait.assoc_types) != len(set(trait.assoc_types)):
                raise TraitCoherenceError(
                    f"trait '{trait.name}' declares duplicate associated types",
                    module_id,
                    trait.name,
                )
            for method in trait.methods:
                for term in (*method.params, method.ret):
                    if self._has_duplicate_fields(term):
                        raise TraitCoherenceError(
                            f"trait '{trait.name}' declares a duplicate record field",
                            module_id,
                            trait.name,
                        )
        for impl, owner_id in impls:
            if self._has_duplicate_fields(impl.head):
                raise TraitCoherenceError(
                    f"implementation of '{impl.trait_name}' has duplicate record fields",
                    owner_id,
                    impl.trait_name,
                )
            for bound in impl.bounds:
                if self._has_duplicate_fields(bound.target):
                    raise TraitCoherenceError(
                        f"implementation of '{impl.trait_name}' has duplicate record fields",
                        owner_id,
                        impl.trait_name,
                    )
            for _, bound_term in impl.assoc_bindings:
                if self._has_duplicate_fields(bound_term):
                    raise TraitCoherenceError(
                        f"implementation of '{impl.trait_name}' has duplicate record fields",
                        owner_id,
                        impl.trait_name,
                    )
        for impl, owner_id in impls:
            owner = modules[owner_id]
            trait = traits.get(impl.trait_name)
            if trait is None:
                raise TraitCoherenceError(
                    f"implementation references unknown trait '{impl.trait_name}'",
                    owner_id,
                    impl.trait_name,
                )
            declared_locally = any(t.name == impl.trait_name for t in owner.traits)
            local_constructor = isinstance(impl.head, TCon) and impl.head.name in owner.type_decls
            if not declared_locally and not local_constructor:
                raise TraitCoherenceError(
                    f"implementation of '{impl.trait_name}' violates the orphan rule",
                    owner_id,
                    impl.trait_name,
                )
            head_vars = free_type_vars(impl.head)
            for bound in impl.bounds:
                if bound.trait_name not in traits:
                    raise TraitCoherenceError(
                        f"implementation bound references unknown trait '{bound.trait_name}'",
                        owner_id,
                        impl.trait_name,
                    )
                if not free_type_vars(bound.target) <= head_vars:
                    raise TraitCoherenceError(
                        f"implementation bound contains variables outside its head",
                        owner_id,
                        impl.trait_name,
                    )
            binding_names = [name for name, _ in impl.assoc_bindings]
            if len(binding_names) != len(set(binding_names)):
                raise TraitCoherenceError(
                    f"implementation of '{impl.trait_name}' duplicates an associated binding",
                    owner_id,
                    impl.trait_name,
                )
            if set(binding_names) != set(trait.assoc_types):
                raise TraitCoherenceError(
                    f"implementation of '{impl.trait_name}' binds the wrong associated types",
                    owner_id,
                    impl.trait_name,
                )
            self._require_entailed_supertraits(traits, impls, impl, owner_id)
        self._require_non_overlapping(impls, module_id)

    def _require_acyclic_supertraits(
        self,
        module_id: str,
        traits: dict[str, TraitDef],
    ) -> None:
        """Reject a cyclic supertrait graph and invisible supertrait edges."""
        for trait in traits.values():
            for supertrait in trait.supertraits:
                if supertrait not in traits:
                    raise TraitCoherenceError(
                        f"trait '{trait.name}' names an invisible supertrait '{supertrait}'",
                        module_id,
                        trait.name,
                    )
        done: set[str] = set()
        active: list[str] = []

        def visit(name: str) -> None:
            if name in done:
                return
            if name in active:
                raise TraitCoherenceError(
                    f"supertrait cycle detected at '{name}'",
                    module_id,
                    name,
                )
            active.append(name)
            for supertrait in traits[name].supertraits:
                visit(supertrait)
            active.pop()
            done.add(name)

        for name in sorted(traits):
            visit(name)

    def _require_entailed_supertraits(
        self,
        traits: dict[str, TraitDef],
        impls: list[tuple[TraitImpl, str]],
        impl: TraitImpl,
        module_id: str,
    ) -> None:
        """Require every supertrait impl and its bounds to be entailed."""
        trait = traits[impl.trait_name]
        for supertrait in trait.supertraits:
            matched = False
            for candidate, _ in impls:
                if candidate.trait_name != supertrait:
                    continue
                freshened = self._freshen(candidate.head, "s")
                success, substitution = unify(freshened, impl.head)
                if not success:
                    continue
                matched = True
                for bound in candidate.bounds:
                    instantiated = apply_substitution(substitution, bound.target)
                    if not self._constraint_entailed(impls, candidate.trait_name, instantiated):
                        raise TraitCoherenceError(
                            f"implementation of '{impl.trait_name}' misses an entailed bound",
                            module_id,
                            impl.trait_name,
                        )
            if not matched:
                raise TraitCoherenceError(
                    f"implementation of '{impl.trait_name}' misses supertrait '{supertrait}'",
                    module_id,
                    impl.trait_name,
                )

    def _constraint_entailed(
        self,
        impls: list[tuple[TraitImpl, str]],
        trait_name: str,
        target: TypeTerm,
    ) -> bool:
        """Return whether some visible impl head discharges a concrete bound."""
        for candidate, _ in impls:
            if candidate.trait_name != trait_name:
                continue
            freshened = self._freshen(candidate.head, "e")
            if unify(freshened, target)[0]:
                return True
        return False

    def _impl_entailed(
        self,
        impls: Sequence[TraitImpl],
        trait_name: str,
        target: TypeTerm,
    ) -> bool:
        """Return whether an impl head in a plain visible list discharges a bound."""
        for candidate in impls:
            if candidate.trait_name != trait_name:
                continue
            freshened = self._freshen(candidate.head, "e")
            if unify(freshened, target)[0]:
                return True
        return False

    def _require_non_overlapping(
        self,
        impls: list[tuple[TraitImpl, str]],
        module_id: str,
    ) -> None:
        """Reject two impls of one trait whose freshened heads unify."""
        for index, (first, _) in enumerate(impls):
            for second, _ in impls[index + 1 :]:
                if first.trait_name != second.trait_name:
                    continue
                left = self._freshen(first.head, "l")
                right = self._freshen(second.head, "r")
                if unify(left, right)[0]:
                    raise TraitCoherenceError(
                        f"overlapping implementations of '{first.trait_name}'",
                        module_id,
                        first.trait_name,
                    )

    def _has_duplicate_fields(self, term: TypeTerm) -> bool:
        """Return whether a term contains a record with duplicate field names."""
        if isinstance(term, TRecord):
            names = [name for name, _ in term.fields]
            if len(names) != len(set(names)):
                return True
            return any(self._has_duplicate_fields(field) for _, field in term.fields)
        if isinstance(term, TCon):
            return any(self._has_duplicate_fields(argument) for argument in term.args)
        if isinstance(term, TFun):
            return self._has_duplicate_fields(term.param) or self._has_duplicate_fields(
                term.ret
            )
        if isinstance(term, TProj):
            return self._has_duplicate_fields(term.target)
        if isinstance(term, TVar):
            return False
        raise AssertionError("unexpected term")

    def _infer_module(
        self,
        modules: dict[str, ModuleDef],
        module: ModuleDef,
        snapshots: dict[str, _CertifiedModule],
        traits: dict[str, TraitDef],
    ) -> tuple[tuple[str, Scheme], ...]:
        """Infer generalized schemes for dependency components of bindings."""
        environment: dict[str, Scheme] = {}
        for imported in module.imports:
            for name, scheme in snapshots[imported].schemes:
                environment[name] = scheme
        seen: set[str] = set()
        by_name: dict[str, BindingDef] = {}
        for binding in module.bindings:
            if binding.name in seen:
                raise TypeCheckError(
                    f"duplicate binding '{binding.name}'",
                    module.module_id,
                    binding.name,
                )
            seen.add(binding.name)
            by_name[binding.name] = binding
        schemes: list[tuple[str, Scheme]] = []
        infer = _Inference(module.module_id, {}, [], 0)
        for component in self._binding_components(module.bindings):
            placeholders = {name: infer.fresh() for name in component}
            component_environment = dict(environment)
            for name, placeholder in placeholders.items():
                component_environment[name] = Scheme((), placeholder)
            results: list[tuple[str, Expr, TypeTerm, list[TraitConstraint]]] = []
            for name in component:
                binding = by_name[name]
                inferred, constraints = self._infer_expr(
                    binding.expr,
                    component_environment,
                    {},
                    traits,
                    infer,
                    name,
                )
                resolved = self._resolve(inferred, infer.substitution)
                self._unify(placeholders[name], resolved, infer, name)
                results.append((name, binding.expr, resolved, constraints))
            generalized: list[tuple[str, Scheme]] = []
            for name, expression, inferred_type, constraints in results:
                resolved_type = self._resolve(inferred_type, infer.substitution)
                if self._is_value(expression):
                    scheme = self._generalize(
                        resolved_type,
                        constraints,
                        environment,
                        traits,
                        infer.substitution,
                        module.module_id,
                    )
                else:
                    leftover = free_type_vars(resolved_type) - self._environment_free_vars(
                        environment,
                        infer.substitution,
                    )
                    if leftover:
                        raise TypeCheckError(
                            f"binding '{name}' leaves ungeneralized type variables",
                            module.module_id,
                            name,
                        )
                    scheme = self._monomorphic_scheme(
                        resolved_type,
                        constraints,
                        traits,
                        infer.substitution,
                        module.module_id,
                    )
                generalized.append((name, self._alpha_normalize(scheme, infer.substitution)))
            for name, alpha in generalized:
                schemes.append((name, alpha))
                environment[name] = alpha
        return tuple(sorted(schemes))

    def _binding_components(self, bindings: Sequence[BindingDef]) -> list[list[str]]:
        """Partition bindings into dependency-first strongly connected components."""
        by_name = {binding.name: binding for binding in bindings}
        edges = {
            binding.name: [
                reference
                for reference in self._free_references(binding.expr, frozenset())
                if reference in by_name
            ]
            for binding in bindings
        }
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        active: list[str] = []
        on_stack: set[str] = set()
        components: list[list[str]] = []
        counter = [0]

        def strong_connect(name: str) -> None:
            index[name] = counter[0]
            low[name] = counter[0]
            counter[0] += 1
            active.append(name)
            on_stack.add(name)
            for reference in edges[name]:
                if reference not in index:
                    strong_connect(reference)
                    low[name] = min(low[name], low[reference])
                elif reference in on_stack:
                    low[name] = min(low[name], index[reference])
            if low[name] == index[name]:
                component: list[str] = []
                while True:
                    member = active.pop()
                    on_stack.remove(member)
                    component.append(member)
                    if member == name:
                        break
                components.append(component)

        for binding in bindings:
            if binding.name not in index:
                strong_connect(binding.name)
        return components

    def _free_references(self, expr: Expr, bound: frozenset[str]) -> list[str]:
        """Collect free variable references of an expression."""
        if isinstance(expr, Var):
            return [] if expr.name in bound else [expr.name]
        if isinstance(expr, Lit):
            return []
        if isinstance(expr, Lam):
            return self._free_references(expr.body, bound | {expr.param})
        if isinstance(expr, App):
            return self._free_references(expr.func, bound) + self._free_references(
                expr.arg, bound
            )
        if isinstance(expr, Let):
            return self._free_references(expr.value, bound) + [
                reference
                for reference in self._free_references(expr.body, bound | {expr.name})
            ]
        if isinstance(expr, Record):
            references: list[str] = []
            for _, value in expr.fields:
                references.extend(self._free_references(value, bound))
            return references
        if isinstance(expr, FieldAccess):
            return self._free_references(expr.target, bound)
        if isinstance(expr, TraitMethodCall):
            references = self._free_references(expr.receiver, bound)
            for argument in expr.args:
                references.extend(self._free_references(argument, bound))
            return references
        raise AssertionError("unexpected expression")

    def _infer_expr(
        self,
        expr: Expr,
        environment: dict[str, Scheme],
        local: dict[str, TypeTerm],
        traits: dict[str, TraitDef],
        infer: _Inference,
        binding_name: str,
    ) -> tuple[TypeTerm, list[TraitConstraint]]:
        """Infer the type of an expression together with emitted constraints."""
        if isinstance(expr, Var):
            if expr.name in local:
                return local[expr.name], []
            scheme = environment.get(expr.name)
            if scheme is None:
                raise TypeCheckError(
                    f"unbound variable '{expr.name}'",
                    infer.module_id,
                    binding_name,
                )
            fresh_names = [infer.fresh().name for _ in scheme.quantified]
            body, instantiated_constraints = instantiate(scheme, fresh_names)
            return body, list(instantiated_constraints)
        if isinstance(expr, Lit):
            return TCon(expr.kind), []
        if isinstance(expr, Lam):
            parameter = infer.fresh()
            extended = dict(local)
            extended[expr.param] = parameter
            body, constraints = self._infer_expr(
                expr.body,
                environment,
                extended,
                traits,
                infer,
                binding_name,
            )
            return TFun(parameter, body), constraints
        if isinstance(expr, App):
            function, function_constraints = self._infer_expr(
                expr.func,
                environment,
                local,
                traits,
                infer,
                binding_name,
            )
            argument, argument_constraints = self._infer_expr(
                expr.arg,
                environment,
                local,
                traits,
                infer,
                binding_name,
            )
            result = infer.fresh()
            self._unify(function, TFun(argument, result), infer, binding_name)
            return result, function_constraints + argument_constraints
        if isinstance(expr, Let):
            value, value_constraints = self._infer_expr(
                expr.value,
                environment,
                local,
                traits,
                infer,
                binding_name,
            )
            resolved = self._resolve(value, infer.substitution)
            if self._is_value(expr.value):
                scheme = self._generalize(
                    resolved,
                    value_constraints,
                    environment,
                    traits,
                    infer.substitution,
                    infer.module_id,
                )
            else:
                scheme = self._monomorphic_scheme(
                    resolved,
                    value_constraints,
                    traits,
                    infer.substitution,
                    infer.module_id,
                )
            extended_environment = dict(environment)
            extended_environment[expr.name] = self._alpha_normalize(
                scheme,
                infer.substitution,
            )
            body, body_constraints = self._infer_expr(
                expr.body,
                extended_environment,
                local,
                traits,
                infer,
                binding_name,
            )
            return body, value_constraints + body_constraints
        if isinstance(expr, Record):
            names = [name for name, _ in expr.fields]
            if len(names) != len(set(names)):
                raise TypeCheckError(
                    "record literal declares duplicate fields",
                    infer.module_id,
                    binding_name,
                )
            fields: list[tuple[str, TypeTerm]] = []
            constraints: list[TraitConstraint] = []
            for name, value in expr.fields:
                field_type, field_constraints = self._infer_expr(
                    value,
                    environment,
                    local,
                    traits,
                    infer,
                    binding_name,
                )
                fields.append((name, field_type))
                constraints.extend(field_constraints)
            return TRecord(tuple(sorted(fields))), constraints
        if isinstance(expr, FieldAccess):
            target, target_constraints = self._infer_expr(
                expr.target,
                environment,
                local,
                traits,
                infer,
                binding_name,
            )
            field_type = infer.fresh()
            self._unify(
                target,
                TRecord(((expr.field_name, field_type),)),
                infer,
                binding_name,
            )
            return field_type, target_constraints
        if isinstance(expr, TraitMethodCall):
            method = self._find_method(traits, expr.trait_name, expr.method_name, infer, binding_name)
            trait = traits[expr.trait_name]
            fresh_names = [
                infer.fresh().name
                for _ in range(
                    self._signature_variable_count(method, trait.type_param)
                )
            ]
            mapping = self._signature_mapping(method, trait.type_param, fresh_names)
            receiver, receiver_constraints = self._infer_expr(
                expr.receiver,
                environment,
                local,
                traits,
                infer,
                binding_name,
            )
            constraints = list(receiver_constraints)
            parameters: list[TypeTerm] = []
            for argument in expr.args:
                argument_type, argument_constraints = self._infer_expr(
                    argument,
                    environment,
                    local,
                    traits,
                    infer,
                    binding_name,
                )
                parameters.append(argument_type)
                constraints.extend(argument_constraints)
            parameter_type = apply_substitution(mapping, TVar(trait.type_param))
            self._unify(receiver, parameter_type, infer, binding_name)
            if len(parameters) != len(method.params):
                raise TypeCheckError(
                    f"method '{expr.method_name}' called with the wrong arity",
                    infer.module_id,
                    binding_name,
                )
            for expected, actual in zip(method.params, parameters):
                self._unify(apply_substitution(mapping, expected), actual, infer, binding_name)
            constraints.append(TraitConstraint(expr.trait_name, receiver))
            return apply_substitution(mapping, method.ret), constraints
        raise AssertionError("unexpected expression")

    def _find_method(
        self,
        traits: dict[str, TraitDef],
        trait_name: str,
        method_name: str,
        infer: _Inference,
        binding_name: str,
    ) -> MethodSig:
        """Look up a method signature on a visible trait."""
        trait = traits.get(trait_name)
        if trait is None:
            raise TraitCoherenceError(
                f"trait '{trait_name}' is not visible",
                infer.module_id,
                trait_name,
            )
        for method in trait.methods:
            if method.name == method_name:
                return method
        raise TraitCoherenceError(
            f"trait '{trait_name}' declares no method '{method_name}'",
            infer.module_id,
            trait_name,
        )

    def _signature_variable_count(self, method: MethodSig, type_param: str) -> int:
        """Count distinct type variables appearing in a method signature."""
        names: set[str] = {type_param}
        for term in (*method.params, method.ret):
            names.update(free_type_vars(term))
        return len(names)

    def _signature_mapping(
        self,
        method: MethodSig,
        type_param: str,
        fresh_names: Sequence[str],
    ) -> dict[str, TypeTerm]:
        """Map each distinct method signature variable to a fresh variable."""
        mapping: dict[str, TypeTerm] = {type_param: TVar(fresh_names[0])}
        for term in (*method.params, method.ret):
            for name in sorted(free_type_vars(term)):
                if name not in mapping:
                    mapping[name] = TVar(fresh_names[len(mapping)])
        return mapping

    def _unify(
        self,
        left: TypeTerm,
        right: TypeTerm,
        infer: _Inference,
        binding_name: str,
    ) -> None:
        """Unify two terms, recording a type error on failure."""
        resolved_left = self._resolve(left, infer.substitution)
        resolved_right = self._resolve(right, infer.substitution)
        success, extension = unify(resolved_left, resolved_right)
        if not success:
            raise TypeCheckError(
                f"cannot unify inferred types for '{binding_name}'",
                infer.module_id,
                binding_name,
            )
        for name, term in extension.items():
            infer.substitution[name] = term

    def _resolve(self, term: TypeTerm, substitution: dict[str, TypeTerm]) -> TypeTerm:
        """Apply a substitution repeatedly until the term stops changing."""
        resolved = apply_substitution(substitution, term)
        while True:
            extended = apply_substitution(substitution, resolved)
            if extended == resolved:
                return resolved
            resolved = extended

    def _is_value(self, expr: Expr) -> bool:
        """Return whether an expression is a syntactic value for generalization."""
        if isinstance(expr, (Var, Lit, Lam)):
            return True
        if isinstance(expr, Record):
            return all(self._is_value(value) for _, value in expr.fields)
        if isinstance(expr, Let):
            return self._is_value(expr.value) and self._is_value(expr.body)
        return False

    def _environment_free_vars(
        self,
        environment: dict[str, Scheme],
        substitution: dict[str, TypeTerm],
    ) -> frozenset[str]:
        """Compute free variables of the inference environment after substitution."""
        collected: set[str] = set()
        for scheme in environment.values():
            resolved = Scheme(
                scheme.quantified,
                self._resolve(scheme.body, substitution),
                tuple(
                    TraitConstraint(c.trait_name, self._resolve(c.target, substitution))
                    for c in scheme.constraints
                ),
            )
            collected.update(scheme_free_type_vars(resolved))
        return frozenset(collected)

    def _generalize(
        self,
        body: TypeTerm,
        constraints: list[TraitConstraint],
        environment: dict[str, Scheme],
        traits: dict[str, TraitDef],
        substitution: dict[str, TypeTerm],
        module_id: str,
    ) -> Scheme:
        """Quantify free variables and reduce qualified trait constraints."""
        resolved_constraints = [
            TraitConstraint(c.trait_name, self._resolve(c.target, substitution))
            for c in constraints
        ]
        body_vars = free_type_vars(body)
        constraint_vars: set[str] = set()
        for constraint in resolved_constraints:
            constraint_vars.update(free_type_vars(constraint.target))
        environment_vars = self._environment_free_vars(environment, substitution)
        quantified = sorted((body_vars | constraint_vars) - environment_vars)
        for constraint in resolved_constraints:
            extra = (free_type_vars(constraint.target) & set(quantified)) - body_vars
            if extra:
                raise TraitCoherenceError(
                    f"ambiguous constraint on trait '{constraint.trait_name}'",
                    module_id,
                    constraint.trait_name,
                )
        reduced = self._reduce_constraints(resolved_constraints, traits, module_id)
        return Scheme(tuple(quantified), body, reduced)

    def _monomorphic_scheme(
        self,
        body: TypeTerm,
        constraints: list[TraitConstraint],
        traits: dict[str, TraitDef],
        substitution: dict[str, TypeTerm],
        module_id: str,
    ) -> Scheme:
        """Build a scheme without quantifiers for an expansive expression."""
        resolved_constraints = [
            TraitConstraint(c.trait_name, self._resolve(c.target, substitution))
            for c in constraints
        ]
        reduced = self._reduce_constraints(resolved_constraints, traits, module_id)
        return Scheme((), body, reduced)

    def _reduce_constraints(
        self,
        constraints: list[TraitConstraint],
        traits: dict[str, TraitDef],
        module_id: str,
    ) -> tuple[TraitConstraint, ...]:
        """Reduce concrete constraints and drop weaker supertrait bounds."""
        kept: list[TraitConstraint] = []
        for constraint in constraints:
            if not free_type_vars(constraint.target):
                if not self._constraint_resolvable(traits, constraint):
                    raise TraitCoherenceError(
                        f"no implementation satisfies '{constraint.trait_name}'",
                        module_id,
                        constraint.trait_name,
                    )
                continue
            kept.append(constraint)
        reduced: list[TraitConstraint] = []
        for index, constraint in enumerate(kept):
            dominated = False
            for other_index, other in enumerate(kept):
                if index == other_index or constraint.target != other.target:
                    continue
                if constraint.trait_name == other.trait_name:
                    if other_index < index:
                        dominated = True
                        break
                    continue
                if constraint.trait_name in self._supertrait_closure(
                    other.trait_name, traits
                ):
                    dominated = True
                    break
            if not dominated:
                reduced.append(constraint)
        return tuple(
            sorted(reduced, key=lambda c: (c.trait_name, self._term_key(c.target)))
        )

    def _constraint_resolvable(
        self,
        traits: dict[str, TraitDef],
        constraint: TraitConstraint,
    ) -> bool:
        """Return whether a matching impl discharges its own bounds at use site."""
        visible = self._visible_impls(traits)
        for impl in visible:
            if impl.trait_name != constraint.trait_name:
                continue
            success, extension = unify(self._freshen(impl.head, "c"), constraint.target)
            if not success:
                continue
            entailed = True
            for bound in impl.bounds:
                instantiated = apply_substitution(extension, bound.target)
                if not self._impl_entailed(visible, bound.trait_name, instantiated):
                    entailed = False
                    break
            if entailed:
                return True
        return False

    def _visible_impls(self, traits: dict[str, TraitDef]) -> list[TraitImpl]:
        """Return all impls declared by modules visible from the active check."""
        impls: list[TraitImpl] = []
        for module in self._modules.values():
            impls.extend(module.impls)
        return impls

    def _supertrait_closure(
        self,
        trait_name: str,
        traits: dict[str, TraitDef],
    ) -> set[str]:
        """Return the transitive supertrait names of a trait."""
        closure: set[str] = set()
        pending = [trait_name]
        while pending:
            current = pending.pop()
            for supertrait in traits[current].supertraits:
                if supertrait not in closure:
                    closure.add(supertrait)
                    pending.append(supertrait)
        return closure

    def _alpha_normalize(
        self,
        scheme: Scheme,
        substitution: dict[str, TypeTerm],
    ) -> Scheme:
        """Canonicalize a scheme by sorting records and renaming quantifiers."""
        body = sort_record_fields(self._resolve(scheme.body, substitution))
        constraints = [
            TraitConstraint(
                c.trait_name,
                sort_record_fields(self._resolve(c.target, substitution)),
            )
            for c in scheme.constraints
        ]
        order: list[str] = []

        def collect(term: TypeTerm) -> None:
            for name in self._term_variable_order(term):
                if name in scheme.quantified and name not in order:
                    order.append(name)

        collect(body)
        for constraint in constraints:
            collect(constraint.target)
        mapping = {name: TVar(f"t{index}") for index, name in enumerate(order)}
        renamed_body = apply_substitution(mapping, body)
        renamed_constraints = tuple(
            sorted(
                {
                    TraitConstraint(
                        c.trait_name,
                        apply_substitution(mapping, c.target),
                    )
                    for c in constraints
                },
                key=lambda c: (c.trait_name, self._term_key(c.target)),
            )
        )
        return Scheme(tuple(mapping[name].name for name in order), renamed_body, renamed_constraints)

    def _term_variable_order(self, term: TypeTerm) -> list[str]:
        """Return variable names in first-appearance pre-order."""
        names: list[str] = []
        self._collect_variables(term, names)
        return names

    def _collect_variables(self, term: TypeTerm, names: list[str]) -> None:
        """Append distinct variable names to an accumulator in pre-order."""
        if isinstance(term, TVar):
            if term.name not in names:
                names.append(term.name)
            return
        if isinstance(term, TCon):
            for argument in term.args:
                self._collect_variables(argument, names)
            return
        if isinstance(term, TFun):
            self._collect_variables(term.param, names)
            self._collect_variables(term.ret, names)
            return
        if isinstance(term, TRecord):
            for _, field in term.fields:
                self._collect_variables(field, names)
            return
        if isinstance(term, TProj):
            self._collect_variables(term.target, names)
            return
        raise AssertionError("unexpected term")

    def _export_digest(
        self,
        module: ModuleDef,
        schemes: tuple[tuple[str, Scheme], ...],
    ) -> str:
        """Compute the exported signature digest used for early cutoff."""
        bindings = tuple(sorted((name, self._scheme_key(scheme)) for name, scheme in schemes))
        traits = tuple(sorted(self._trait_key(trait) for trait in module.traits))
        impls = tuple(sorted((impl.trait_name, self._term_key(impl.head)) for impl in module.impls))
        return repr((bindings, tuple(sorted(module.type_decls)), traits, impls))

    def _closure_digest(self, visible_ids: Sequence[str]) -> str:
        """Compute the visible trait declaration and implementation closure digest."""
        traits: list[tuple[object, ...]] = []
        impls: list[tuple[object, ...]] = []
        for visible_id in visible_ids:
            module = self._modules[visible_id]
            traits.extend(self._trait_key(trait) for trait in module.traits)
            impls.extend(self._impl_key(impl) for impl in module.impls)
        return repr((tuple(sorted(traits)), tuple(sorted(impls))))

    def _trait_key(self, trait: TraitDef) -> tuple[object, ...]:
        """Build a deterministic structural key for a trait declaration."""
        methods = tuple(
            sorted(
                (method.name, tuple(self._term_key(p) for p in method.params), self._term_key(method.ret))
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

    def _impl_key(self, impl: TraitImpl) -> tuple[object, ...]:
        """Build a deterministic structural key for a trait implementation."""
        return (
            impl.trait_name,
            self._term_key(impl.head),
            tuple(sorted((b.trait_name, self._term_key(b.target)) for b in impl.bounds)),
            tuple(sorted((name, self._term_key(term)) for name, term in impl.assoc_bindings)),
        )

    def _scheme_key(self, scheme: Scheme) -> tuple[object, ...]:
        """Build a deterministic structural key for a normalized scheme."""
        return (
            scheme.quantified,
            self._term_key(scheme.body),
            tuple(sorted((c.trait_name, self._term_key(c.target)) for c in scheme.constraints)),
        )

    def _term_key(self, term: TypeTerm) -> tuple[object, ...]:
        """Build a deterministic structural key for a type term."""
        if isinstance(term, TVar):
            return ("var", term.name)
        if isinstance(term, TCon):
            return ("con", term.name, tuple(self._term_key(a) for a in term.args))
        if isinstance(term, TFun):
            return ("fun", self._term_key(term.param), self._term_key(term.ret))
        if isinstance(term, TRecord):
            return ("rec", tuple((name, self._term_key(t)) for name, t in term.fields))
        if isinstance(term, TProj):
            return (
                "proj",
                self._term_key(term.target),
                term.trait_name,
                term.assoc_name,
            )
        raise AssertionError("unexpected term")

    def _freshen(self, term: TypeTerm, prefix: str) -> TypeTerm:
        """Replace every type variable with a fresh prefixed variable."""
        mapping = {
            name: TVar(f"_{prefix}_{index}")
            for index, name in enumerate(sorted(free_type_vars(term)))
        }
        return apply_substitution(mapping, term)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:41:01Z
# LAST_CHANGED: 2026-11-20T22:37:42Z
# CHANGES:
# - [2026-11-20T22:37:42Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:37:42Z
# CROSS_QA_AUDIT: 2026-11-20T22:41:01Z
# PRE_REQ_AUDIT: 2026-11-20T22:37:48Z
# QA_AUDIT: 2026-11-20T22:37:42Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_laws.py ===
"""External mechanics for incremental Hindley-Milner type checking and linking.

This module realizes the equational and structural laws of the external type
linking boundary as pure helpers: free type variable collection, capture-free
substitution, one-way trait-head matching, associated type projection
normalization, structural unification with an occurs check, record field
canonicalization, and polymorphic scheme instantiation.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from .type_link_old import (
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitConstraint,
    TraitImpl,
    TypeTerm,
)


def free_type_vars(term: TypeTerm) -> frozenset[str]:
    """Return every type variable name occurring in a type term."""
    if isinstance(term, TVar):
        return frozenset((term.name,))
    if isinstance(term, TCon):
        collected: set[str] = set()
        for argument in term.args:
            collected.update(free_type_vars(argument))
        return frozenset(collected)
    if isinstance(term, TFun):
        return free_type_vars(term.param) | free_type_vars(term.ret)
    if isinstance(term, TRecord):
        collected = set()
        for _, field_type in term.fields:
            collected.update(free_type_vars(field_type))
        return frozenset(collected)
    if isinstance(term, TProj):
        return free_type_vars(term.target)
    raise AssertionError("unexpected type term")


def scheme_free_type_vars(scheme: Scheme) -> frozenset[str]:
    """Return free type variables of a scheme after removing quantified names."""
    collected: set[str] = set(free_type_vars(scheme.body))
    for constraint in scheme.constraints:
        collected.update(free_type_vars(constraint.target))
    return frozenset(collected - set(scheme.quantified))


def apply_substitution(
    substitution: Mapping[str, TypeTerm],
    term: TypeTerm,
) -> TypeTerm:
    """Distribute a type variable substitution homomorphically over a term."""
    if isinstance(term, TVar):
        return substitution.get(term.name, term)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(apply_substitution(substitution, a) for a in term.args))
    if isinstance(term, TFun):
        return TFun(
            apply_substitution(substitution, term.param),
            apply_substitution(substitution, term.ret),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, apply_substitution(substitution, t)) for name, t in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            apply_substitution(substitution, term.target),
            term.trait_name,
            term.assoc_name,
        )
    raise AssertionError("unexpected type term")


def occurs_in(name: str, term: TypeTerm) -> bool:
    """Return whether a type variable name occurs anywhere inside a term."""
    return name in free_type_vars(term)


def match_pattern(pattern: TypeTerm, target: TypeTerm) -> dict[str, TypeTerm] | None:
    """Match an implementation head pattern one way against a target term."""
    bindings: dict[str, TypeTerm] = {}
    if _match_into(pattern, target, bindings):
        return bindings
    return None


def _match_into(
    pattern: TypeTerm,
    target: TypeTerm,
    bindings: dict[str, TypeTerm],
) -> bool:
    """Accumulate one-way pattern bindings without rebinding a variable differently."""
    if isinstance(pattern, TVar):
        bound = bindings.get(pattern.name)
        if bound is None:
            bindings[pattern.name] = target
            return True
        return bound == target
    if isinstance(pattern, TCon):
        if not isinstance(target, TCon):
            return False
        if target.name != pattern.name or len(target.args) != len(pattern.args):
            return False
        return all(
            _match_into(pattern_argument, target_argument, bindings)
            for pattern_argument, target_argument in zip(pattern.args, target.args)
        )
    if isinstance(pattern, TFun):
        if not isinstance(target, TFun):
            return False
        return _match_into(pattern.param, target.param, bindings) and _match_into(
            pattern.ret, target.ret, bindings
        )
    if isinstance(pattern, TRecord):
        if not isinstance(target, TRecord):
            return False
        pattern_fields = dict(pattern.fields)
        target_fields = dict(target.fields)
        if set(pattern_fields) != set(target_fields):
            return False
        return all(
            _match_into(pattern_fields[name], target_fields[name], bindings)
            for name in sorted(pattern_fields)
        )
    if isinstance(pattern, TProj):
        if not isinstance(target, TProj):
            return False
        if target.trait_name != pattern.trait_name:
            return False
        if target.assoc_name != pattern.assoc_name:
            return False
        return _match_into(pattern.target, target.target, bindings)
    raise AssertionError("unexpected type pattern")


def normalize_projections(term: TypeTerm, impls: Sequence[TraitImpl]) -> TypeTerm:
    """Rewrite associated type projections whose target matches a visible impl."""
    if isinstance(term, TProj):
        normalized_target = normalize_projections(term.target, impls)
        for impl in impls:
            if impl.trait_name != term.trait_name:
                continue
            bindings = match_pattern(impl.head, normalized_target)
            if bindings is None:
                continue
            bound = _lookup_assoc(impl.assoc_bindings, term.assoc_name)
            if bound is not None:
                return apply_substitution(bindings, bound)
        return TProj(normalized_target, term.trait_name, term.assoc_name)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(normalize_projections(a, impls) for a in term.args))
    if isinstance(term, TFun):
        return TFun(
            normalize_projections(term.param, impls),
            normalize_projections(term.ret, impls),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, normalize_projections(t, impls)) for name, t in term.fields)
        )
    if isinstance(term, TVar):
        return term
    raise AssertionError("unexpected type term")


def _lookup_assoc(
    bindings: tuple[tuple[str, TypeTerm], ...],
    assoc_name: str,
) -> TypeTerm | None:
    """Return the bound type term for an associated type name, if present."""
    for name, bound in bindings:
        if name == assoc_name:
            return bound
    return None


def unify(left: TypeTerm, right: TypeTerm) -> tuple[bool, dict[str, TypeTerm]]:
    """Unify two type terms, returning success and the accumulated substitution."""
    substitution: dict[str, TypeTerm] = {}
    if _unify_into(left, right, substitution):
        return True, substitution
    return False, {}


def _unify_into(
    left: TypeTerm,
    right: TypeTerm,
    substitution: dict[str, TypeTerm],
) -> bool:
    """Unify two terms under a mutable substitution with an occurs check."""
    resolved_left = apply_substitution(substitution, left)
    resolved_right = apply_substitution(substitution, right)
    if isinstance(resolved_left, TVar):
        if isinstance(resolved_right, TVar) and resolved_right.name == resolved_left.name:
            return True
        if occurs_in(resolved_left.name, resolved_right):
            return False
        substitution[resolved_left.name] = resolved_right
        return True
    if isinstance(resolved_right, TVar):
        if occurs_in(resolved_right.name, resolved_left):
            return False
        substitution[resolved_right.name] = resolved_left
        return True
    if isinstance(resolved_left, TCon):
        if not isinstance(resolved_right, TCon):
            return False
        if resolved_left.name != resolved_right.name:
            return False
        if len(resolved_left.args) != len(resolved_right.args):
            return False
        return all(
            _unify_into(left_argument, right_argument, substitution)
            for left_argument, right_argument in zip(resolved_left.args, resolved_right.args)
        )
    if isinstance(resolved_left, TFun):
        if not isinstance(resolved_right, TFun):
            return False
        return _unify_into(resolved_left.param, resolved_right.param, substitution) and (
            _unify_into(resolved_left.ret, resolved_right.ret, substitution)
        )
    if isinstance(resolved_left, TRecord):
        if not isinstance(resolved_right, TRecord):
            return False
        left_fields = dict(resolved_left.fields)
        right_fields = dict(resolved_right.fields)
        if len(left_fields) != len(resolved_left.fields):
            return False
        if len(right_fields) != len(resolved_right.fields):
            return False
        if set(left_fields) != set(right_fields):
            return False
        return all(
            _unify_into(left_fields[name], right_fields[name], substitution)
            for name in sorted(left_fields)
        )
    if isinstance(resolved_left, TProj):
        if not isinstance(resolved_right, TProj):
            return False
        if resolved_left.trait_name != resolved_right.trait_name:
            return False
        if resolved_left.assoc_name != resolved_right.assoc_name:
            return False
        return _unify_into(resolved_left.target, resolved_right.target, substitution)
    raise AssertionError("unexpected type term")


def sort_record_fields(term: TypeTerm) -> TypeTerm:
    """Canonicalize a term by sorting every record's fields by field name."""
    if isinstance(term, TRecord):
        return TRecord(
            tuple(
                sorted(
                    ((name, sort_record_fields(field_type)) for name, field_type in term.fields),
                    key=lambda pair: pair[0],
                )
            )
        )
    if isinstance(term, TCon):
        return TCon(term.name, tuple(sort_record_fields(a) for a in term.args))
    if isinstance(term, TFun):
        return TFun(sort_record_fields(term.param), sort_record_fields(term.ret))
    if isinstance(term, TProj):
        return TProj(sort_record_fields(term.target), term.trait_name, term.assoc_name)
    if isinstance(term, TVar):
        return term
    raise AssertionError("unexpected type term")


def instantiate(
    scheme: Scheme,
    fresh_names: Sequence[str],
) -> tuple[TypeTerm, tuple[TraitConstraint, ...]]:
    """Replace quantified variables with distinct fresh variables and emit constraints."""
    mapping = {name: TVar(fresh) for name, fresh in zip(scheme.quantified, fresh_names)}
    body = apply_substitution(mapping, scheme.body)
    constraints = tuple(
        TraitConstraint(constraint.trait_name, apply_substitution(mapping, constraint.target))
        for constraint in scheme.constraints
    )
    return body, constraints


def rename_variables(term: TypeTerm, names: Sequence[str]) -> tuple[TypeTerm, dict[str, str]]:
    """Rename every distinct type variable in first-appearance order to fresh names."""
    mapping: dict[str, str] = {}
    return _rename_into(term, names, mapping), mapping


def _rename_into(term: TypeTerm, names: Sequence[str], mapping: dict[str, str]) -> TypeTerm:
    """Recursively rename variables, allocating names on first appearance."""
    if isinstance(term, TVar):
        if term.name not in mapping:
            mapping[term.name] = names[len(mapping) % len(names)]
        return TVar(mapping[term.name])
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_rename_into(a, names, mapping) for a in term.args))
    if isinstance(term, TFun):
        return TFun(
            _rename_into(term.param, names, mapping),
            _rename_into(term.ret, names, mapping),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, _rename_into(t, names, mapping)) for name, t in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            _rename_into(term.target, names, mapping),
            term.trait_name,
            term.assoc_name,
        )
    raise AssertionError("unexpected type term")

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:37:42Z
# LAST_CHANGED: 2026-11-20T22:37:42Z
# CHANGES:
# - [2026-11-20T22:37:42Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:37:42Z
# QA_AUDIT: 2026-11-20T22:37:42Z
# --- END AUTOFAB METADATA ---

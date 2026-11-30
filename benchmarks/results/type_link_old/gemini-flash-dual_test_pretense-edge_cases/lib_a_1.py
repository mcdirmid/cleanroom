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
"""Interface specification for incremental Hindley-Milner type checking and linking."""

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

    def __post_init__(self) -> None:
        super().__init__(self.message)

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
# LAST_CLEANED: 2026-11-22T11:05:16Z
# LAST_CHANGED: 2026-11-22T11:05:16Z
# CHANGES:
# - [2026-11-22T11:05:16Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-22T11:05:16Z
# QA_AUDIT: 2026-11-22T11:05:16Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Concrete implementation of incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Any, Callable, Collection, Mapping, Sequence

from support.lib.lifecycle import singleton, system

from . import type_link_old


MAX_BOUND_DISCHARGE_DEPTH = 32


class _UnificationError(Exception):
    """Internal signal raised when structural unification or occurs-check fails."""


@dataclass(frozen=True)
class _ModuleSnapshot:
    """Certified snapshot of a module's exported signature and visibility closure."""

    module_def: type_link_old.ModuleDef
    schemes: dict[str, type_link_old.Scheme]
    digest: tuple[Any, ...]
    direct_import_digests: dict[str, tuple[Any, ...]]
    transitive_impl_closure: tuple[tuple[Any, ...], ...]


class _FreshSupply:
    """Deterministic generator for fresh internal type variable names."""

    def __init__(self) -> None:
        self._counter = 0

    def next_var(self) -> type_link_old.TVar:
        """Allocate a fresh type variable."""
        name = f"_v{self._counter}"
        self._counter += 1
        return type_link_old.TVar(name)


def _check_no_duplicate_fields(
    field_names: Sequence[str],
    make_error: Callable[[str], Exception],
) -> None:
    """Raise contracted error if any record field names are duplicated."""
    if len(field_names) != len(set(field_names)):
        raise make_error("Duplicate record field names are not permitted.")


def _validate_term_records(
    term: type_link_old.TypeTerm,
    make_error: Callable[[str], Exception],
) -> None:
    """Recursively validate that no TRecord within term contains duplicate field names."""
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _validate_term_records(arg, make_error)
    elif isinstance(term, type_link_old.TFun):
        _validate_term_records(term.param, make_error)
        _validate_term_records(term.ret, make_error)
    elif isinstance(term, type_link_old.TRecord):
        _check_no_duplicate_fields([k for k, _ in term.fields], make_error)
        for _, fty in term.fields:
            _validate_term_records(fty, make_error)
    elif isinstance(term, type_link_old.TProj):
        _validate_term_records(term.target, make_error)


def _ftv(term: type_link_old.TypeTerm) -> set[str]:
    """Compute free type variable names in a TypeTerm."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        result: set[str] = set()
        for arg in term.args:
            result.update(_ftv(arg))
        return result
    if isinstance(term, type_link_old.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link_old.TRecord):
        result = set()
        for _, fty in term.fields:
            result.update(_ftv(fty))
        return result
    assert isinstance(term, type_link_old.TProj)
    return _ftv(term.target)


def _apply_subst(
    term: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
) -> type_link_old.TypeTerm:
    """Homomorphically apply a variable substitution to a TypeTerm."""
    if isinstance(term, type_link_old.TVar):
        if term.name in subst:
            bound = subst[term.name]
            if bound == term:
                return term
            return _apply_subst(bound, subst)
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_apply_subst(arg, subst) for arg in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _apply_subst(term.param, subst),
            _apply_subst(term.ret, subst),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((k, _apply_subst(v, subst)) for k, v in term.fields),
        )
    assert isinstance(term, type_link_old.TProj)
    return type_link_old.TProj(
        _apply_subst(term.target, subst),
        term.trait_name,
        term.assoc_name,
    )


def _sort_record_fields(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Recursively sort TRecord fields canonically by field name."""
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_sort_record_fields(a) for a in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _sort_record_fields(term.param),
            _sort_record_fields(term.ret),
        )
    if isinstance(term, type_link_old.TRecord):
        sorted_fields = tuple(
            (k, _sort_record_fields(v))
            for k, v in sorted(term.fields, key=lambda kv: kv[0])
        )
        return type_link_old.TRecord(sorted_fields)
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _sort_record_fields(term.target),
            term.trait_name,
            term.assoc_name,
        )
    return term


def _term_sort_key(term: type_link_old.TypeTerm) -> tuple[Any, ...]:
    """Produce a deterministic comparable key for any TypeTerm."""
    if isinstance(term, type_link_old.TVar):
        return (0, term.name)
    if isinstance(term, type_link_old.TCon):
        return (1, term.name, tuple(_term_sort_key(a) for a in term.args))
    if isinstance(term, type_link_old.TFun):
        return (2, _term_sort_key(term.param), _term_sort_key(term.ret))
    if isinstance(term, type_link_old.TRecord):
        return (
            3,
            tuple(
                (k, _term_sort_key(v))
                for k, v in sorted(term.fields, key=lambda kv: kv[0])
            ),
        )
    assert isinstance(term, type_link_old.TProj)
    return (4, _term_sort_key(term.target), term.trait_name, term.assoc_name)


def _match_pattern(
    pattern: type_link_old.TypeTerm,
    target: type_link_old.TypeTerm,
    bindings: dict[str, type_link_old.TypeTerm],
) -> bool:
    """One-way pattern match pattern against target, mutating bindings on success."""
    norm_pattern = _sort_record_fields(pattern)
    norm_target = _sort_record_fields(target)
    if isinstance(norm_pattern, type_link_old.TVar):
        if norm_pattern.name in bindings:
            return bindings[norm_pattern.name] == norm_target
        bindings[norm_pattern.name] = norm_target
        return True
    if isinstance(norm_pattern, type_link_old.TCon) and isinstance(
        norm_target, type_link_old.TCon
    ):
        if norm_pattern.name != norm_target.name or len(norm_pattern.args) != len(
            norm_target.args
        ):
            return False
        return all(
            _match_pattern(pa, ta, bindings)
            for pa, ta in zip(norm_pattern.args, norm_target.args)
        )
    if isinstance(norm_pattern, type_link_old.TFun) and isinstance(
        norm_target, type_link_old.TFun
    ):
        return _match_pattern(
            norm_pattern.param, norm_target.param, bindings
        ) and _match_pattern(norm_pattern.ret, norm_target.ret, bindings)
    if isinstance(norm_pattern, type_link_old.TRecord) and isinstance(
        norm_target, type_link_old.TRecord
    ):
        p_names = [k for k, _ in norm_pattern.fields]
        t_names = [k for k, _ in norm_target.fields]
        if p_names != t_names:
            return False
        return all(
            _match_pattern(pv, tv, bindings)
            for (_, pv), (_, tv) in zip(norm_pattern.fields, norm_target.fields)
        )
    if isinstance(norm_pattern, type_link_old.TProj) and isinstance(
        norm_target, type_link_old.TProj
    ):
        if (
            norm_pattern.trait_name != norm_target.trait_name
            or norm_pattern.assoc_name != norm_target.assoc_name
        ):
            return False
        return _match_pattern(norm_pattern.target, norm_target.target, bindings)
    return False


def _normalize_type(
    term: type_link_old.TypeTerm,
    visible_impls: Sequence[type_link_old.TraitImpl],
    seen: frozenset[tuple[type_link_old.TypeTerm, str, str]] = frozenset(),
) -> type_link_old.TypeTerm:
    """Normalize TRecord field ordering and reduce TProj terms using visible TraitImpls."""
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_normalize_type(a, visible_impls, seen) for a in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _normalize_type(term.param, visible_impls, seen),
            _normalize_type(term.ret, visible_impls, seen),
        )
    if isinstance(term, type_link_old.TRecord):
        sorted_fields = tuple(
            (k, _normalize_type(v, visible_impls, seen))
            for k, v in sorted(term.fields, key=lambda kv: kv[0])
        )
        return type_link_old.TRecord(sorted_fields)
    if isinstance(term, type_link_old.TProj):
        norm_target = _normalize_type(term.target, visible_impls, seen)
        proj_key = (norm_target, term.trait_name, term.assoc_name)
        if proj_key in seen:
            return type_link_old.TProj(norm_target, term.trait_name, term.assoc_name)
        for impl in visible_impls:
            if impl.trait_name != term.trait_name:
                continue
            bindings: dict[str, type_link_old.TypeTerm] = {}
            if _match_pattern(impl.head, norm_target, bindings):
                for assoc_name, assoc_ty in impl.assoc_bindings:
                    if assoc_name == term.assoc_name:
                        inst_assoc = _apply_subst(assoc_ty, bindings)
                        return _normalize_type(
                            inst_assoc,
                            visible_impls,
                            seen | {proj_key},
                        )
        return type_link_old.TProj(norm_target, term.trait_name, term.assoc_name)
    return term


def _unify_terms(
    t1: type_link_old.TypeTerm,
    t2: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
    visible_impls: Sequence[type_link_old.TraitImpl],
) -> None:
    """Structurally unify two type terms under subst with occurs-check."""
    u1 = _normalize_type(_apply_subst(t1, subst), visible_impls)
    u2 = _normalize_type(_apply_subst(t2, subst), visible_impls)
    if u1 == u2:
        return
    if isinstance(u1, type_link_old.TVar):
        if u1.name in _ftv(u2):
            raise _UnificationError(f"Occurs check failed for {u1.name}")
        subst[u1.name] = u2
        return
    if isinstance(u2, type_link_old.TVar):
        if u2.name in _ftv(u1):
            raise _UnificationError(f"Occurs check failed for {u2.name}")
        subst[u2.name] = u1
        return
    if isinstance(u1, type_link_old.TCon) and isinstance(u2, type_link_old.TCon):
        if u1.name != u2.name or len(u1.args) != len(u2.args):
            raise _UnificationError(f"Type constructor mismatch: {u1.name} vs {u2.name}")
        for a1, a2 in zip(u1.args, u2.args):
            _unify_terms(a1, a2, subst, visible_impls)
        return
    if isinstance(u1, type_link_old.TFun) and isinstance(u2, type_link_old.TFun):
        _unify_terms(u1.param, u2.param, subst, visible_impls)
        _unify_terms(u1.ret, u2.ret, subst, visible_impls)
        return
    if isinstance(u1, type_link_old.TRecord) and isinstance(u2, type_link_old.TRecord):
        names1 = [k for k, _ in u1.fields]
        names2 = [k for k, _ in u2.fields]
        if names1 != names2:
            raise _UnificationError("Record field mismatch")
        for (_, v1), (_, v2) in zip(u1.fields, u2.fields):
            _unify_terms(v1, v2, subst, visible_impls)
        return
    if isinstance(u1, type_link_old.TProj) and isinstance(u2, type_link_old.TProj):
        if u1.trait_name != u2.trait_name or u1.assoc_name != u2.assoc_name:
            raise _UnificationError("Associated type projection mismatch")
        _unify_terms(u1.target, u2.target, subst, visible_impls)
        return
    raise _UnificationError(f"Cannot unify {u1} with {u2}")


def _freshen_term(
    term: type_link_old.TypeTerm,
    prefix: str,
) -> type_link_old.TypeTerm:
    """Prefix all TVar names in term to isolate variable namespaces."""
    if isinstance(term, type_link_old.TVar):
        return type_link_old.TVar(f"{prefix}{term.name}")
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_freshen_term(a, prefix) for a in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _freshen_term(term.param, prefix),
            _freshen_term(term.ret, prefix),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((k, _freshen_term(v, prefix)) for k, v in term.fields)
        )
    assert isinstance(term, type_link_old.TProj)
    return type_link_old.TProj(
        _freshen_term(term.target, prefix),
        term.trait_name,
        term.assoc_name,
    )


def _terms_unify(
    t1: type_link_old.TypeTerm,
    t2: type_link_old.TypeTerm,
    visible_impls: Sequence[type_link_old.TraitImpl],
) -> bool:
    """Test whether two freshened type terms unify."""
    subst: dict[str, type_link_old.TypeTerm] = {}
    try:
        _unify_terms(_freshen_term(t1, "l_"), _freshen_term(t2, "r_"), subst, visible_impls)
        return True
    except _UnificationError:
        return False


def _collect_var_order(
    term: type_link_old.TypeTerm,
    allowed: set[str] | None,
    mapping: dict[str, str],
) -> None:
    """Assign t0, t1, ... in first-appearance pre-order over term."""
    if isinstance(term, type_link_old.TVar):
        if (allowed is None or term.name in allowed) and term.name not in mapping:
            mapping[term.name] = f"t{len(mapping)}"
    elif isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _collect_var_order(arg, allowed, mapping)
    elif isinstance(term, type_link_old.TFun):
        _collect_var_order(term.param, allowed, mapping)
        _collect_var_order(term.ret, allowed, mapping)
    elif isinstance(term, type_link_old.TRecord):
        for _, fty in sorted(term.fields, key=lambda kv: kv[0]):
            _collect_var_order(fty, allowed, mapping)
    else:
        assert isinstance(term, type_link_old.TProj)
        _collect_var_order(term.target, allowed, mapping)


def _alpha_normalize_scheme(
    quantified: Sequence[str],
    body: type_link_old.TypeTerm,
    constraints: Sequence[type_link_old.TraitConstraint],
) -> type_link_old.Scheme:
    """Canonically alpha-normalize a polymorphic Scheme to t0, t1, ..."""
    sorted_body = _sort_record_fields(body)
    allowed = set(quantified)
    mapping: dict[str, str] = {}
    _collect_var_order(sorted_body, allowed, mapping)
    subst: dict[str, type_link_old.TypeTerm] = {
        k: type_link_old.TVar(v) for k, v in mapping.items()
    }
    norm_body = _apply_subst(sorted_body, subst)
    norm_constraints = sorted(
        {
            type_link_old.TraitConstraint(
                c.trait_name,
                _apply_subst(_sort_record_fields(c.target), subst),
            )
            for c in constraints
        },
        key=lambda c: (c.trait_name, _term_sort_key(c.target)),
    )
    return type_link_old.Scheme(
        quantified=tuple(mapping.values()),
        body=norm_body,
        constraints=tuple(norm_constraints),
    )


def _canonicalize_trait_def(td: type_link_old.TraitDef) -> tuple[Any, ...]:
    """Produce a canonical comparable representation of a TraitDef."""
    methods = tuple(
        sorted(
            (
                (
                    m.name,
                    tuple(_sort_record_fields(p) for p in m.params),
                    _sort_record_fields(m.ret),
                )
                for m in td.methods
            ),
            key=lambda item: item[0],
        )
    )
    return (
        td.name,
        td.type_param,
        tuple(sorted(td.supertraits)),
        methods,
        tuple(sorted(td.assoc_types)),
    )


def _canonicalize_trait_impl(impl: type_link_old.TraitImpl) -> tuple[Any, ...]:
    """Produce a canonical alpha-normalized representation of a TraitImpl."""
    sorted_head = _sort_record_fields(impl.head)
    mapping: dict[str, str] = {}
    _collect_var_order(sorted_head, None, mapping)
    for b in impl.bounds:
        _collect_var_order(_sort_record_fields(b.target), None, mapping)
    for _, aty in impl.assoc_bindings:
        _collect_var_order(_sort_record_fields(aty), None, mapping)
    subst: dict[str, type_link_old.TypeTerm] = {
        k: type_link_old.TVar(v) for k, v in mapping.items()
    }
    norm_head = _apply_subst(sorted_head, subst)
    norm_bounds = tuple(
        sorted(
            (
                (b.trait_name, _apply_subst(_sort_record_fields(b.target), subst))
                for b in impl.bounds
            ),
            key=lambda item: (item[0], _term_sort_key(item[1])),
        )
    )
    norm_assocs = tuple(
        sorted(
            (
                (name, _apply_subst(_sort_record_fields(aty), subst))
                for name, aty in impl.assoc_bindings
            ),
            key=lambda item: (item[0], _term_sort_key(item[1])),
        )
    )
    return (
        impl.trait_name,
        _term_sort_key(norm_head),
        tuple((b[0], _term_sort_key(b[1])) for b in norm_bounds),
        tuple((a[0], _term_sort_key(a[1])) for a in norm_assocs),
    )


def _compute_module_digest(
    module: type_link_old.ModuleDef,
    schemes: dict[str, type_link_old.Scheme],
) -> tuple[Any, ...]:
    """Build the canonical exported signature digest for early-cutoff comparison."""
    sorted_schemes = tuple(
        (
            name,
            (
                sch.quantified,
                _term_sort_key(sch.body),
                tuple((c.trait_name, _term_sort_key(c.target)) for c in sch.constraints),
            ),
        )
        for name, sch in sorted(schemes.items())
    )
    sorted_type_decls = tuple(sorted(module.type_decls))
    sorted_traits = tuple(
        sorted((_canonicalize_trait_def(t) for t in module.traits), key=lambda x: x[0])
    )
    sorted_impls = tuple(
        sorted(
            (_canonicalize_trait_impl(i) for i in module.impls),
            key=lambda x: (x[0], x[1], x[2], x[3]),
        )
    )
    return (sorted_schemes, sorted_type_decls, sorted_traits, sorted_impls)


def _is_syntactic_value(expr: type_link_old.Expr) -> bool:
    """Return whether expr is a syntactic value eligible for ML generalization."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_syntactic_value(fexpr) for _, fexpr in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_unqualified_vars(expr: type_link_old.Expr, bound: set[str]) -> set[str]:
    """Collect free unqualified Var references inside an expression."""
    if isinstance(expr, type_link_old.Var):
        if "." not in expr.name and expr.name not in bound:
            return {expr.name}
        return set()
    if isinstance(expr, type_link_old.Lam):
        return _free_unqualified_vars(expr.body, bound | {expr.param})
    if isinstance(expr, type_link_old.App):
        return _free_unqualified_vars(expr.func, bound) | _free_unqualified_vars(
            expr.arg, bound
        )
    if isinstance(expr, type_link_old.Let):
        return _free_unqualified_vars(expr.value, bound) | _free_unqualified_vars(
            expr.body, bound | {expr.name}
        )
    if isinstance(expr, type_link_old.Record):
        result: set[str] = set()
        for _, fexpr in expr.fields:
            result.update(_free_unqualified_vars(fexpr, bound))
        return result
    if isinstance(expr, type_link_old.FieldAccess):
        return _free_unqualified_vars(expr.target, bound)
    if isinstance(expr, type_link_old.TraitMethodCall):
        result = _free_unqualified_vars(expr.receiver, bound)
        for arg in expr.args:
            result.update(_free_unqualified_vars(arg, bound))
        return result
    return set()


def _tarjan_scc(
    nodes: Sequence[str],
    edges: Mapping[str, Sequence[str]],
) -> list[list[str]]:
    """Partition nodes into dependency-first strongly connected components."""
    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    sccs: list[list[str]] = []

    def strongconnect(node: str) -> None:
        nonlocal index
        indices[node] = index
        lowlink[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)

        for dep in edges[node]:
            if dep not in indices:
                strongconnect(dep)
                lowlink[node] = min(lowlink[node], lowlink[dep])
            elif dep in on_stack:
                lowlink[node] = min(lowlink[node], indices[dep])

        if lowlink[node] == indices[node]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == node:
                    break
            sccs.append(comp)

    for n in nodes:
        if n not in indices:
            strongconnect(n)
    return sccs


def _find_cycle(imports_map: dict[str, tuple[str, ...]]) -> tuple[str, ...] | None:
    """Detect a directed cycle in imports_map and return the cycle tuple if present."""
    state: dict[str, int] = {}
    path: list[str] = []

    def dfs(node: str) -> tuple[str, ...] | None:
        state[node] = 1
        path.append(node)
        for dep in imports_map[node]:
            st = state.get(dep, 0)
            if st == 1:
                idx = path.index(dep)
                return tuple(path[idx:] + [dep])
            if st == 0:
                cyc = dfs(dep)
                if cyc is not None:
                    return cyc
        path.pop()
        state[node] = 2
        return None

    for mod_id in sorted(imports_map):
        if state.get(mod_id, 0) == 0:
            cyc = dfs(mod_id)
            if cyc is not None:
                return cyc
    return None


def _topo_order(imports_map: dict[str, tuple[str, ...]]) -> list[str]:
    """Compute deterministic dependency-first topological ordering of modules."""
    dependents: dict[str, list[str]] = {m: [] for m in imports_map}
    in_deg: dict[str, int] = {}
    for mod_id, imps in imports_map.items():
        unique_imps = set(imps)
        in_deg[mod_id] = len(unique_imps)
        for imp in unique_imps:
            dependents[imp].append(mod_id)
    heap = [m for m, deg in in_deg.items() if deg == 0]
    heapq.heapify(heap)
    order: list[str] = []
    while heap:
        curr = heapq.heappop(heap)
        order.append(curr)
        for dep in dependents[curr]:
            in_deg[dep] -= 1
            if in_deg[dep] == 0:
                heapq.heappush(heap, dep)
    return order


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = system

    def __init__(self) -> None:
        """Initialize empty module registry, snapshots, and check counters."""
        self._modules: dict[str, type_link_old.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _ModuleSnapshot] = {}
        self._dirty_self: set[str] = set()

    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link_old.DuplicateModuleError(
                message=f"Module '{module.module_id}' is already registered.",
                module_id=module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                message=f"Module '{module.module_id}' cannot import itself.",
                cycle=(module.module_id, module.module_id),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link_old.MissingImportError(
                    message=f"Module '{module.module_id}' imports unregistered module '{imp}'.",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._recheck_counts[module.module_id] = 0
        self._dirty_self.add(module.module_id)

    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"Module '{module.module_id}' is not registered.",
                module_id=module.module_id,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link_old.MissingImportError(
                    message=f"Module '{module.module_id}' imports unregistered module '{imp}'.",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        staged_imports = {m_id: m.imports for m_id, m in self._modules.items()}
        staged_imports[module.module_id] = module.imports
        cycle = _find_cycle(staged_imports)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                message=f"Updating '{module.module_id}' introduces dependency cycle {cycle}.",
                cycle=cycle,
            )
        self._modules[module.module_id] = module
        self._dirty_self.add(module.module_id)
        for dep in self._transitive_dependents(self._modules, {module.module_id}):
            self._checked[dep] = False

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"Module '{module_id}' is not registered.",
                module_id=module_id,
            )
        for other_id, other_mod in self._modules.items():
            if other_id != module_id and module_id in other_mod.imports:
                raise type_link_old.MissingImportError(
                    message=f"Cannot remove '{module_id}'; still imported by '{other_id}'.",
                    module_id=other_id,
                    missing_import=module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._recheck_counts[module_id]
        self._snapshots.pop(module_id, None)
        self._dirty_self.discard(module_id)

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
        staged_dirty = set(self._dirty_self)

        removed_set: set[str] = set()
        for rem_id in removals:
            if rem_id not in staged_modules:
                raise type_link_old.UnknownModuleError(
                    message=f"Module '{rem_id}' is not registered.",
                    module_id=rem_id,
                )
            removed_set.add(rem_id)
            del staged_modules[rem_id]
            del staged_checked[rem_id]
            del staged_counts[rem_id]
            staged_snapshots.pop(rem_id, None)
            staged_dirty.discard(rem_id)

        reset_modules: set[str] = set()
        for mod in upserts:
            if mod.module_id in removed_set:
                reset_modules.add(mod.module_id)
            staged_modules[mod.module_id] = mod
            staged_checked[mod.module_id] = False
            staged_counts.setdefault(mod.module_id, 0)
            staged_dirty.add(mod.module_id)

        for mod_id, mod in staged_modules.items():
            for imp in mod.imports:
                if imp not in staged_modules:
                    raise type_link_old.MissingImportError(
                        message=f"Module '{mod_id}' imports unregistered module '{imp}'.",
                        module_id=mod_id,
                        missing_import=imp,
                    )

        cycle = _find_cycle({m_id: m.imports for m_id, m in staged_modules.items()})
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                message=f"Workspace batch introduces dependency cycle {cycle}.",
                cycle=cycle,
            )

        for dep in self._transitive_dependents(staged_modules, staged_dirty):
            staged_checked[dep] = False
        forced_recheck = self._transitive_dependents(staged_modules, reset_modules)
        staged_dirty.update(forced_recheck)

        report = self._run_check_staged(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_dirty,
        )

        self._modules = staged_modules
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._dirty_self = staged_dirty
        return report

    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_dirty = set(self._dirty_self)

        report = self._run_check_staged(
            self._modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_dirty,
        )

        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._dirty_self = staged_dirty
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"Module '{module_id}' is not registered.",
                module_id=module_id,
            )
        if not self._checked.get(module_id, False):
            raise type_link_old.TypeCheckError(
                message=f"Module '{module_id}' is not checked.",
                module_id=module_id,
                binding_name=binding_name,
            )
        snapshot = self._snapshots[module_id]
        if binding_name not in snapshot.schemes:
            raise type_link_old.TypeCheckError(
                message=f"Binding '{binding_name}' not found in module '{module_id}'.",
                module_id=module_id,
                binding_name=binding_name,
            )
        return snapshot.schemes[binding_name]

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"Module '{module_id}' is not registered.",
                module_id=module_id,
            )
        _validate_term_records(
            target_type,
            lambda msg: type_link_old.TraitCoherenceError(
                message=msg,
                module_id=module_id,
                trait_name=trait_name,
            ),
        )
        visible_traits = self._collect_direct_traits(self._modules, module_id)
        if trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'.",
                module_id=module_id,
                trait_name=trait_name,
            )
        visible_impls = self._collect_transitive_impls(self._modules, module_id)
        matches = [
            impl
            for impl in visible_impls
            if impl.trait_name == trait_name
            and _terms_unify(impl.head, target_type, visible_impls)
        ]
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                message=f"Expected unique impl for '{trait_name}' matching {target_type}, found {len(matches)}.",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules.keys()))

    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked.get(module_id, False)

    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts.get(module_id, 0)

    def _transitive_dependents(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        seeds: set[str],
    ) -> set[str]:
        """Collect seeds and all modules that transitively import any module in seeds."""
        reverse_deps: dict[str, list[str]] = {m_id: [] for m_id in modules}
        for m_id, mod in modules.items():
            for imp in set(mod.imports):
                reverse_deps[imp].append(m_id)
        visited = set(seeds)
        queue = list(seeds)
        while queue:
            curr = queue.pop()
            for dep in reverse_deps[curr]:
                if dep not in visited:
                    visited.add(dep)
                    queue.append(dep)
        return visited

    def _collect_direct_traits(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
    ) -> dict[str, type_link_old.TraitDef]:
        """Collect visible TraitDefs declared in module_id and its direct imports."""
        mod = modules[module_id]
        traits: dict[str, type_link_old.TraitDef] = {}
        sources = [module_id] + list(dict.fromkeys(mod.imports))
        for src_id in sources:
            for td in modules[src_id].traits:
                if td.name in traits:
                    raise type_link_old.TraitCoherenceError(
                        message=f"Duplicate visible trait definition '{td.name}' in '{module_id}'.",
                        module_id=module_id,
                        trait_name=td.name,
                    )
                traits[td.name] = td
        return traits

    def _collect_transitive_traits(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
    ) -> dict[str, type_link_old.TraitDef]:
        """Collect TraitDefs across module_id's transitive import closure."""
        traits: dict[str, type_link_old.TraitDef] = {}
        for m_id in self._transitive_closure_order(modules, module_id):
            for td in modules[m_id].traits:
                traits.setdefault(td.name, td)
        return traits

    def _collect_transitive_impls(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
    ) -> list[type_link_old.TraitImpl]:
        """Collect TraitImpls across module_id's transitive import closure."""
        order = self._transitive_closure_order(modules, module_id)
        impls: list[type_link_old.TraitImpl] = []
        for m_id in order:
            impls.extend(modules[m_id].impls)
        return impls

    def _transitive_closure_order(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
    ) -> list[str]:
        """Return deterministic list of module_id and all its transitive imports."""
        visited: set[str] = set()
        result: list[str] = []

        def visit(curr: str) -> None:
            if curr in visited:
                return
            visited.add(curr)
            result.append(curr)
            for imp in modules[curr].imports:
                visit(imp)

        visit(module_id)
        return result

    def _run_check_staged(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        checked: dict[str, bool],
        counts: dict[str, int],
        snapshots: dict[str, _ModuleSnapshot],
        dirty_self: set[str],
    ) -> type_link_old.WorkspaceReport:
        """Execute incremental check with early cutoff across staged workspace state."""
        order = _topo_order({m_id: m.imports for m_id, m in modules.items()})
        checked_modules: list[str] = []
        skipped_modules: list[str] = []

        for mod_id in order:
            mod = modules[mod_id]
            if checked.get(mod_id, False):
                skipped_modules.append(mod_id)
                continue

            visible_impls = self._collect_transitive_impls(modules, mod_id)
            closure_key = tuple(
                sorted(
                    (_canonicalize_trait_impl(i) for i in visible_impls),
                    key=lambda x: (x[0], x[1], x[2], x[3]),
                )
            )
            direct_digests = {imp: snapshots[imp].digest for imp in mod.imports}

            prior = snapshots.get(mod_id)
            if (
                mod_id not in dirty_self
                and prior is not None
                and prior.module_def == mod
                and prior.direct_import_digests == direct_digests
                and prior.transitive_impl_closure == closure_key
            ):
                checked[mod_id] = True
                skipped_modules.append(mod_id)
                continue

            schemes = self._check_single_module(modules, mod_id, snapshots, visible_impls)
            digest = _compute_module_digest(mod, schemes)
            snapshots[mod_id] = _ModuleSnapshot(
                module_def=mod,
                schemes=schemes,
                digest=digest,
                direct_import_digests=direct_digests,
                transitive_impl_closure=closure_key,
            )
            checked[mod_id] = True
            counts[mod_id] = counts.get(mod_id, 0) + 1
            dirty_self.discard(mod_id)
            checked_modules.append(mod_id)

        total_bindings = sum(len(snapshots[m_id].schemes) for m_id in order)
        return type_link_old.WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    def _check_single_module(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
        snapshots: dict[str, _ModuleSnapshot],
        visible_impls: Sequence[type_link_old.TraitImpl],
    ) -> dict[str, type_link_old.Scheme]:
        """Verify trait coherence and type-check all bindings in module_id."""
        mod = modules[module_id]
        visible_traits = self._collect_direct_traits(modules, module_id)
        all_traits = self._collect_transitive_traits(modules, module_id)
        self._verify_trait_coherence(mod, visible_traits, all_traits, visible_impls)
        return self._check_module_bindings(
            mod,
            snapshots,
            visible_traits,
            all_traits,
            visible_impls,
        )

    def _verify_trait_coherence(
        self,
        mod: type_link_old.ModuleDef,
        visible_traits: dict[str, type_link_old.TraitDef],
        all_traits: dict[str, type_link_old.TraitDef],
        visible_impls: Sequence[type_link_old.TraitImpl],
    ) -> None:
        """Enforce trait structure, supertrait acyclicity, orphan rule, overlap, and entailment."""
        mod_id = mod.module_id
        for td in mod.traits:
            method_names = [m.name for m in td.methods]
            if len(method_names) != len(set(method_names)):
                raise type_link_old.TraitCoherenceError(
                    message=f"Trait '{td.name}' declares duplicate method names.",
                    module_id=mod_id,
                    trait_name=td.name,
                )
            if len(td.assoc_types) != len(set(td.assoc_types)):
                raise type_link_old.TraitCoherenceError(
                    message=f"Trait '{td.name}' declares duplicate associated types.",
                    module_id=mod_id,
                    trait_name=td.name,
                )
            for m in td.methods:
                for p in m.params:
                    _validate_term_records(
                        p,
                        lambda msg, tn=td.name: type_link_old.TraitCoherenceError(
                            message=msg,
                            module_id=mod_id,
                            trait_name=tn,
                        ),
                    )
                _validate_term_records(
                    m.ret,
                    lambda msg, tn=td.name: type_link_old.TraitCoherenceError(
                        message=msg,
                        module_id=mod_id,
                        trait_name=tn,
                    ),
                )
            for sup in td.supertraits:
                if sup not in visible_traits:
                    raise type_link_old.TraitCoherenceError(
                        message=f"Trait '{td.name}' references unknown supertrait '{sup}'.",
                        module_id=mod_id,
                        trait_name=td.name,
                    )

        super_graph = {name: td.supertraits for name, td in all_traits.items()}
        sup_cycle = _find_cycle(super_graph)
        if sup_cycle is not None:
            raise type_link_old.TraitCoherenceError(
                message=f"Supertrait cycle detected: {sup_cycle}.",
                module_id=mod_id,
                trait_name=sup_cycle[0],
            )

        local_trait_names = {td.name for td in mod.traits}
        local_type_decls = set(mod.type_decls)

        for impl in mod.impls:
            if impl.trait_name not in visible_traits:
                raise type_link_old.TraitCoherenceError(
                    message=f"TraitImpl references unknown trait '{impl.trait_name}'.",
                    module_id=mod_id,
                    trait_name=impl.trait_name,
                )
            has_local_trait = impl.trait_name in local_trait_names
            has_local_head = (
                isinstance(impl.head, type_link_old.TCon)
                and impl.head.name in local_type_decls
            )
            if not (has_local_trait or has_local_head):
                raise type_link_old.TraitCoherenceError(
                    message=f"Orphan TraitImpl for trait '{impl.trait_name}' and head {impl.head}.",
                    module_id=mod_id,
                    trait_name=impl.trait_name,
                )
            err_fn = lambda msg, tn=impl.trait_name: type_link_old.TraitCoherenceError(
                message=msg,
                module_id=mod_id,
                trait_name=tn,
            )
            _validate_term_records(impl.head, err_fn)
            for b in impl.bounds:
                if b.trait_name not in visible_traits:
                    raise type_link_old.TraitCoherenceError(
                        message=f"TraitImpl bound references unknown trait '{b.trait_name}'.",
                        module_id=mod_id,
                        trait_name=impl.trait_name,
                    )
                _validate_term_records(b.target, err_fn)
            for _, aty in impl.assoc_bindings:
                _validate_term_records(aty, err_fn)

        impls_by_trait: dict[str, list[type_link_old.TraitImpl]] = {}
        for impl in visible_impls:
            impls_by_trait.setdefault(impl.trait_name, []).append(impl)

        for tname, t_impls in impls_by_trait.items():
            for idx_a in range(len(t_impls)):
                for idx_b in range(idx_a + 1, len(t_impls)):
                    if _terms_unify(t_impls[idx_a].head, t_impls[idx_b].head, visible_impls):
                        raise type_link_old.TraitCoherenceError(
                            message=f"Overlapping implementations for trait '{tname}'.",
                            module_id=mod_id,
                            trait_name=tname,
                        )

        for impl in mod.impls:
            td = visible_traits[impl.trait_name]
            for sup_name in td.supertraits:
                self._verify_supertrait_entailment(
                    mod_id,
                    impl,
                    sup_name,
                    all_traits,
                    visible_impls,
                )

    def _is_supertrait_of(
        self,
        candidate_sup: str,
        sub_trait: str,
        visible_traits: dict[str, type_link_old.TraitDef],
    ) -> bool:
        """Return whether candidate_sup equals or is a transitive supertrait of sub_trait."""
        if candidate_sup == sub_trait:
            return True
        visited: set[str] = {sub_trait}
        stack = list(visible_traits[sub_trait].supertraits)
        while stack:
            curr = stack.pop()
            if curr == candidate_sup:
                return True
            if curr not in visited:
                visited.add(curr)
                stack.extend(visible_traits[curr].supertraits)
        return False

    def _verify_supertrait_entailment(
        self,
        mod_id: str,
        impl: type_link_old.TraitImpl,
        sup_name: str,
        visible_traits: dict[str, type_link_old.TraitDef],
        visible_impls: Sequence[type_link_old.TraitImpl],
    ) -> None:
        """Verify that a visible supertrait impl matches impl.head with entailed bounds."""
        for sup_impl in visible_impls:
            if sup_impl.trait_name != sup_name:
                continue
            theta: dict[str, type_link_old.TypeTerm] = {}
            if _match_pattern(sup_impl.head, impl.head, theta):
                required = [
                    type_link_old.TraitConstraint(
                        b.trait_name,
                        _normalize_type(_apply_subst(b.target, theta), visible_impls),
                    )
                    for b in sup_impl.bounds
                ]
                residuals = self._reduce_constraints(
                    mod_id,
                    required,
                    visible_traits,
                    visible_impls,
                )
                if all(
                    isinstance(req.target, type_link_old.TVar)
                    and any(
                        b.target == req.target
                        and self._is_supertrait_of(req.trait_name, b.trait_name, visible_traits)
                        for b in impl.bounds
                    )
                    for req in residuals
                ):
                    return
                raise type_link_old.TraitCoherenceError(
                    message=f"Impl for '{impl.trait_name}' fails bound entailment for supertrait '{sup_name}'.",
                    module_id=mod_id,
                    trait_name=impl.trait_name,
                )
        raise type_link_old.TraitCoherenceError(
            message=f"Missing supertrait '{sup_name}' impl matching '{impl.trait_name}' head.",
            module_id=mod_id,
            trait_name=impl.trait_name,
        )

    def _reduce_constraints(
        self,
        mod_id: str,
        constraints: Sequence[type_link_old.TraitConstraint],
        visible_traits: dict[str, type_link_old.TraitDef],
        visible_impls: Sequence[type_link_old.TraitImpl],
    ) -> list[type_link_old.TraitConstraint]:
        """Discharge non-TVar constraints recursively and subsume supertrait constraints."""
        residuals: list[type_link_old.TraitConstraint] = []
        for c in constraints:
            norm_target = _normalize_type(c.target, visible_impls)
            residuals.extend(
                self._discharge_single(
                    mod_id,
                    c.trait_name,
                    norm_target,
                    visible_impls,
                    depth=0,
                    active=frozenset(),
                )
            )
        deduped: list[type_link_old.TraitConstraint] = []
        for rc in residuals:
            if rc not in deduped:
                deduped.append(rc)
        filtered: list[type_link_old.TraitConstraint] = []
        for rc in deduped:
            subsumed = any(
                other != rc
                and other.target == rc.target
                and self._is_supertrait_of(rc.trait_name, other.trait_name, visible_traits)
                for other in deduped
            )
            if not subsumed:
                filtered.append(rc)
        return filtered

    def _discharge_single(
        self,
        mod_id: str,
        trait_name: str,
        target: type_link_old.TypeTerm,
        visible_impls: Sequence[type_link_old.TraitImpl],
        depth: int,
        active: frozenset[tuple[str, tuple[Any, ...]]],
    ) -> list[type_link_old.TraitConstraint]:
        """Recursively discharge a single concrete constraint up to depth 32."""
        if depth > MAX_BOUND_DISCHARGE_DEPTH:
            raise type_link_old.TraitCoherenceError(
                message=f"Constraint discharge depth exceeded {MAX_BOUND_DISCHARGE_DEPTH} for '{trait_name}'.",
                module_id=mod_id,
                trait_name=trait_name,
            )
        if isinstance(target, type_link_old.TVar):
            return [type_link_old.TraitConstraint(trait_name, target)]
        key = (trait_name, _term_sort_key(target))
        if key in active:
            raise type_link_old.TraitCoherenceError(
                message=f"Cyclic constraint discharge detected for '{trait_name}' on {target}.",
                module_id=mod_id,
                trait_name=trait_name,
            )
        next_active = active | {key}
        for impl in visible_impls:
            if impl.trait_name != trait_name:
                continue
            theta: dict[str, type_link_old.TypeTerm] = {}
            if _match_pattern(impl.head, target, theta):
                collected: list[type_link_old.TraitConstraint] = []
                for bound in impl.bounds:
                    bound_target = _normalize_type(
                        _apply_subst(bound.target, theta),
                        visible_impls,
                    )
                    collected.extend(
                        self._discharge_single(
                            mod_id,
                            bound.trait_name,
                            bound_target,
                            visible_impls,
                            depth + 1,
                            next_active,
                        )
                    )
                return collected
        raise type_link_old.TraitCoherenceError(
            message=f"No visible impl for '{trait_name}' matches {target}.",
            module_id=mod_id,
            trait_name=trait_name,
        )

    def _check_module_bindings(
        self,
        mod: type_link_old.ModuleDef,
        snapshots: dict[str, _ModuleSnapshot],
        visible_traits: dict[str, type_link_old.TraitDef],
        all_traits: dict[str, type_link_old.TraitDef],
        visible_impls: Sequence[type_link_old.TraitImpl],
    ) -> dict[str, type_link_old.Scheme]:
        """Infer and generalize all top-level bindings in dependency-first SCC order."""
        binding_map = {b.name: b for b in mod.bindings}
        binding_names = [b.name for b in mod.bindings]
        local_name_set = set(binding_names)
        deps: dict[str, list[str]] = {
            b.name: sorted(_free_unqualified_vars(b.expr, set()) & local_name_set)
            for b in mod.bindings
        }
        sccs = _tarjan_scc(binding_names, deps)
        imported_schemes = {imp: snapshots[imp].schemes for imp in mod.imports}

        supply = _FreshSupply()
        subst: dict[str, type_link_old.TypeTerm] = {}
        local_env: dict[str, type_link_old.Scheme] = {}
        exported: dict[str, type_link_old.Scheme] = {}

        for scc in sccs:
            scc_tvars: dict[str, type_link_old.TVar] = {}
            for name in scc:
                tv = supply.next_var()
                scc_tvars[name] = tv
                local_env[name] = type_link_old.Scheme((), tv, ())

            per_binding_constraints: dict[str, list[type_link_old.TraitConstraint]] = {}
            for name in scc:
                b_def = binding_map[name]
                inferred_ty, b_cons = self._infer_expr(
                    mod=mod,
                    binding_name=name,
                    expr=b_def.expr,
                    env=local_env,
                    imported_schemes=imported_schemes,
                    visible_traits=visible_traits,
                    all_traits=all_traits,
                    visible_impls=visible_impls,
                    subst=subst,
                    supply=supply,
                )
                try:
                    _unify_terms(scc_tvars[name], inferred_ty, subst, visible_impls)
                except _UnificationError as exc:
                    raise type_link_old.TypeCheckError(
                        message=str(exc),
                        module_id=mod.module_id,
                        binding_name=name,
                    ) from exc
                per_binding_constraints[name] = b_cons

            all_scc_constraints: list[type_link_old.TraitConstraint] = []
            resolved_types: dict[str, type_link_old.TypeTerm] = {}
            reduced_by_binding: dict[str, list[type_link_old.TraitConstraint]] = {}
            for name in scc:
                final_ty = _normalize_type(_apply_subst(scc_tvars[name], subst), visible_impls)
                resolved_types[name] = final_ty
                raw_cons = [
                    type_link_old.TraitConstraint(
                        c.trait_name,
                        _normalize_type(_apply_subst(c.target, subst), visible_impls),
                    )
                    for c in per_binding_constraints[name]
                ]
                red = self._reduce_constraints(
                    mod.module_id,
                    raw_cons,
                    all_traits,
                    visible_impls,
                )
                reduced_by_binding[name] = red
                all_scc_constraints.extend(red)

            joint_residuals = self._reduce_constraints(
                mod.module_id,
                all_scc_constraints,
                all_traits,
                visible_impls,
            )

            for name in scc:
                b_def = binding_map[name]
                final_ty = resolved_types[name]
                body_ftv = _ftv(final_ty)
                for c in reduced_by_binding[name]:
                    if not (_ftv(c.target) <= body_ftv):
                        raise type_link_old.TraitCoherenceError(
                            message=f"Ambiguous constraint {c} in binding '{name}'.",
                            module_id=mod.module_id,
                            trait_name=c.trait_name,
                        )
                member_cons = [
                    c for c in joint_residuals if _ftv(c.target) <= body_ftv
                ]
                if _is_syntactic_value(b_def.expr):
                    scheme = _alpha_normalize_scheme(
                        tuple(sorted(body_ftv)),
                        final_ty,
                        member_cons,
                    )
                else:
                    if body_ftv:
                        raise type_link_old.TypeCheckError(
                            message=f"Value restriction violated for expansive binding '{name}'.",
                            module_id=mod.module_id,
                            binding_name=name,
                        )
                    scheme = type_link_old.Scheme(
                        quantified=(),
                        body=_sort_record_fields(final_ty),
                        constraints=(),
                    )
                local_env[name] = scheme
                exported[name] = scheme

        return exported

    def _instantiate_scheme(
        self,
        scheme: type_link_old.Scheme,
        supply: _FreshSupply,
    ) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
        """Instantiate quantified variables in a Scheme with fresh type variables."""
        inst_map: dict[str, type_link_old.TypeTerm] = {
            q: supply.next_var() for q in scheme.quantified
        }
        ty = _apply_subst(scheme.body, inst_map)
        cons = [
            type_link_old.TraitConstraint(c.trait_name, _apply_subst(c.target, inst_map))
            for c in scheme.constraints
        ]
        return ty, cons

    def _lookup_var_scheme(
        self,
        mod: type_link_old.ModuleDef,
        binding_name: str,
        var_name: str,
        env: dict[str, type_link_old.Scheme],
        imported_schemes: dict[str, dict[str, type_link_old.Scheme]],
    ) -> type_link_old.Scheme:
        """Resolve local, module-local, direct-import, or qualified variable scheme."""
        if "." in var_name:
            imp_mod, imp_binding = var_name.split(".", 1)
            if imp_mod in imported_schemes and imp_binding in imported_schemes[imp_mod]:
                return imported_schemes[imp_mod][imp_binding]
            raise type_link_old.TypeCheckError(
                message=f"Unknown qualified binding '{var_name}'.",
                module_id=mod.module_id,
                binding_name=binding_name,
            )
        if var_name in env:
            return env[var_name]
        for imp_mod in mod.imports:
            if var_name in imported_schemes[imp_mod]:
                return imported_schemes[imp_mod][var_name]
        raise type_link_old.TypeCheckError(
            message=f"Unbound variable '{var_name}'.",
            module_id=mod.module_id,
            binding_name=binding_name,
        )

    def _infer_expr(
        self,
        mod: type_link_old.ModuleDef,
        binding_name: str,
        expr: type_link_old.Expr,
        env: dict[str, type_link_old.Scheme],
        imported_schemes: dict[str, dict[str, type_link_old.Scheme]],
        visible_traits: dict[str, type_link_old.TraitDef],
        all_traits: dict[str, type_link_old.TraitDef],
        visible_impls: Sequence[type_link_old.TraitImpl],
        subst: dict[str, type_link_old.TypeTerm],
        supply: _FreshSupply,
    ) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
        """Perform Algorithm W type inference and constraint collection on expr."""
        if isinstance(expr, type_link_old.Lit):
            if expr.kind not in ("Int", "Bool", "Str"):
                raise type_link_old.TypeCheckError(
                    message=f"Unsupported literal kind '{expr.kind}'.",
                    module_id=mod.module_id,
                    binding_name=binding_name,
                )
            return type_link_old.TCon(expr.kind, ()), []

        if isinstance(expr, type_link_old.Var):
            scheme = self._lookup_var_scheme(
                mod,
                binding_name,
                expr.name,
                env,
                imported_schemes,
            )
            return self._instantiate_scheme(scheme, supply)

        if isinstance(expr, type_link_old.Lam):
            param_tv = supply.next_var()
            ext_env = dict(env)
            ext_env[expr.param] = type_link_old.Scheme((), param_tv, ())
            body_ty, cons = self._infer_expr(
                mod,
                binding_name,
                expr.body,
                ext_env,
                imported_schemes,
                visible_traits,
                all_traits,
                visible_impls,
                subst,
                supply,
            )
            return type_link_old.TFun(_apply_subst(param_tv, subst), body_ty), cons

        if isinstance(expr, type_link_old.App):
            func_ty, c1 = self._infer_expr(
                mod,
                binding_name,
                expr.func,
                env,
                imported_schemes,
                visible_traits,
                all_traits,
                visible_impls,
                subst,
                supply,
            )
            arg_ty, c2 = self._infer_expr(
                mod,
                binding_name,
                expr.arg,
                env,
                imported_schemes,
                visible_traits,
                all_traits,
                visible_impls,
                subst,
                supply,
            )
            ret_tv = supply.next_var()
            try:
                _unify_terms(
                    func_ty,
                    type_link_old.TFun(arg_ty, ret_tv),
                    subst,
                    visible_impls,
                )
            except _UnificationError as exc:
                raise type_link_old.TypeCheckError(
                    message=str(exc),
                    module_id=mod.module_id,
                    binding_name=binding_name,
                ) from exc
            return _normalize_type(_apply_subst(ret_tv, subst), visible_impls), c1 + c2

        if isinstance(expr, type_link_old.Let):
            val_ty, c_val = self._infer_expr(
                mod,
                binding_name,
                expr.value,
                env,
                imported_schemes,
                visible_traits,
                all_traits,
                visible_impls,
                subst,
                supply,
            )
            val_ty = _normalize_type(_apply_subst(val_ty, subst), visible_impls)
            applied_c_val = [
                type_link_old.TraitConstraint(
                    c.trait_name,
                    _normalize_type(_apply_subst(c.target, subst), visible_impls),
                )
                for c in c_val
            ]
            reduced_c_val = self._reduce_constraints(
                mod.module_id,
                applied_c_val,
                all_traits,
                visible_impls,
            )
            env_ftv: set[str] = set()
            for sch in env.values():
                sch_vars = _ftv(_apply_subst(sch.body, subst)) - set(sch.quantified)
                env_ftv.update(sch_vars)

            ext_env = dict(env)
            outer_cons: list[type_link_old.TraitConstraint] = []
            if _is_syntactic_value(expr.value):
                val_ftv = _ftv(val_ty)
                inner_cons: list[type_link_old.TraitConstraint] = []
                for rc in reduced_c_val:
                    rc_ftv = _ftv(rc.target)
                    if rc_ftv <= env_ftv:
                        outer_cons.append(rc)
                    elif rc_ftv <= val_ftv:
                        inner_cons.append(rc)
                    else:
                        raise type_link_old.TraitCoherenceError(
                            message=f"Ambiguous constraint {rc} in let-binding '{expr.name}'.",
                            module_id=mod.module_id,
                            trait_name=rc.trait_name,
                        )
                q_vars = tuple(sorted(val_ftv - env_ftv))
                ext_env[expr.name] = type_link_old.Scheme(q_vars, val_ty, tuple(inner_cons))
            else:
                outer_cons.extend(reduced_c_val)
                ext_env[expr.name] = type_link_old.Scheme((), val_ty, ())

            body_ty, c_body = self._infer_expr(
                mod,
                binding_name,
                expr.body,
                ext_env,
                imported_schemes,
                visible_traits,
                all_traits,
                visible_impls,
                subst,
                supply,
            )
            return body_ty, outer_cons + c_body

        if isinstance(expr, type_link_old.Record):
            _check_no_duplicate_fields(
                [k for k, _ in expr.fields],
                lambda msg: type_link_old.TypeCheckError(
                    message=msg,
                    module_id=mod.module_id,
                    binding_name=binding_name,
                ),
            )
            inferred_fields: list[tuple[str, type_link_old.TypeTerm]] = []
            all_cons: list[type_link_old.TraitConstraint] = []
            for fname, fexpr in expr.fields:
                fty, fcons = self._infer_expr(
                    mod,
                    binding_name,
                    fexpr,
                    env,
                    imported_schemes,
                    visible_traits,
                    all_traits,
                    visible_impls,
                    subst,
                    supply,
                )
                inferred_fields.append((fname, fty))
                all_cons.extend(fcons)
            return type_link_old.TRecord(tuple(inferred_fields)), all_cons

        if isinstance(expr, type_link_old.FieldAccess):
            target_ty, cons = self._infer_expr(
                mod,
                binding_name,
                expr.target,
                env,
                imported_schemes,
                visible_traits,
                all_traits,
                visible_impls,
                subst,
                supply,
            )
            resolved = _normalize_type(_apply_subst(target_ty, subst), visible_impls)
            if isinstance(resolved, type_link_old.TRecord):
                for fname, fty in resolved.fields:
                    if fname == expr.field_name:
                        return fty, cons
            raise type_link_old.TypeCheckError(
                message=f"Field '{expr.field_name}' not accessible on type {resolved}.",
                module_id=mod.module_id,
                binding_name=binding_name,
            )

        assert isinstance(expr, type_link_old.TraitMethodCall)
        if expr.trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Unknown or non-visible trait '{expr.trait_name}'.",
                module_id=mod.module_id,
                trait_name=expr.trait_name,
            )
        trait_def = visible_traits[expr.trait_name]
        method_sig = next(
            (m for m in trait_def.methods if m.name == expr.method_name),
            None,
        )
        if method_sig is None:
            raise type_link_old.TraitCoherenceError(
                message=f"Unknown method '{expr.method_name}' on trait '{expr.trait_name}'.",
                module_id=mod.module_id,
                trait_name=expr.trait_name,
            )
        if len(expr.args) != len(method_sig.params):
            raise type_link_old.TypeCheckError(
                message=f"Method '{expr.method_name}' expects {len(method_sig.params)} args, got {len(expr.args)}.",
                module_id=mod.module_id,
                binding_name=binding_name,
            )

        recv_ty, recv_cons = self._infer_expr(
            mod,
            binding_name,
            expr.receiver,
            env,
            imported_schemes,
            visible_traits,
            all_traits,
            visible_impls,
            subst,
            supply,
        )
        all_cons = list(recv_cons)
        arg_tys: list[type_link_old.TypeTerm] = []
        for arg in expr.args:
            aty, acons = self._infer_expr(
                mod,
                binding_name,
                arg,
                env,
                imported_schemes,
                visible_traits,
                all_traits,
                visible_impls,
                subst,
                supply,
            )
            arg_tys.append(aty)
            all_cons.extend(acons)

        method_ftvs: set[str] = set()
        for p in method_sig.params:
            method_ftvs.update(_ftv(p))
        method_ftvs.update(_ftv(method_sig.ret))
        method_subst: dict[str, type_link_old.TypeTerm] = {
            v: supply.next_var() for v in method_ftvs if v != trait_def.type_param
        }
        method_subst[trait_def.type_param] = recv_ty

        for arg_ty, param_ty in zip(arg_tys, method_sig.params):
            inst_param = _apply_subst(param_ty, method_subst)
            try:
                _unify_terms(arg_ty, inst_param, subst, visible_impls)
            except _UnificationError as exc:
                raise type_link_old.TypeCheckError(
                    message=str(exc),
                    module_id=mod.module_id,
                    binding_name=binding_name,
                ) from exc

        inst_ret = _normalize_type(
            _apply_subst(_apply_subst(method_sig.ret, method_subst), subst),
            visible_impls,
        )
        final_recv = _normalize_type(_apply_subst(recv_ty, subst), visible_impls)
        all_cons.append(type_link_old.TraitConstraint(expr.trait_name, final_recv))
        return inst_ret, all_cons

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T11:06:22Z
# LAST_CHANGED: 2026-11-22T11:05:16Z
# CHANGES:
# - [2026-11-22T11:05:16Z] [kind:behavior] [Lines: NEW] Delta: Updated +1 (TypeLinkerImpl._collect_transitive_traits); ~4 (TypeLinkerImpl._check_single_module, TypeLinkerImpl._verify_trait_coherence, TypeLinkerImpl._check_module_bindings, TypeLinkerImpl._infer_ex
# COVERAGE_AUDIT: 2026-11-22T11:05:16Z
# CROSS_QA_A_AUDIT: 2026-11-22T11:06:22Z
# CROSS_QA_B_AUDIT: 2026-11-22T11:06:23Z
# QA_AUDIT: 2026-11-22T11:05:16Z
# TEST_REQ_AUDIT: 2026-11-22T11:05:33Z
# --- END AUTOFAB METADATA ---

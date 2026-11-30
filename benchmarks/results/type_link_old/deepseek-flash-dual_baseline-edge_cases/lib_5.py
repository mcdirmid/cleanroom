# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_170557_deepseek-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-22T17:05:57.393569+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_baseline
# Harness: dsh
# Run Index: 5
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 601,177
#   Cached Inbound Tokens:   45,084,800
#   Outbound Tokens:         461,751
#   Total Tokens:            46,147,728
#   Financial Cost ($USD):   $0.5025
#   Wall Clock Duration:     1712.80s
#   Step Latencies (s):      [93.2, 680.8, 725.3, 86.7, 189.5, 74.0, 33.6, 52.5, 73.5, 116.6, 63.8, 222.7, 101.6, 47.8, 102.8, 90.0, 42.0, 31.4, 238.6, 12.3, 10.1]
#   Role Execution Rounds:   cross_qa_a: 2, cross_qa_b: 2, dual_baseline_a: 4, dual_baseline_b: 4, dual_spec_qa_a: 4, dual_spec_qa_b: 4, edge_cases: 1 (Total: 21)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       196
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Interface specification for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Protocol, Sequence, Tuple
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

    cycle: Tuple[str, ...]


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
    args: Tuple[TypeTerm, ...] = ()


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

    fields: Tuple[Tuple[str, TypeTerm], ...]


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

    quantified: Tuple[str, ...]
    body: TypeTerm
    constraints: Tuple[TraitConstraint, ...] = ()


@data_type
@dataclass(frozen=True)
class Expr:
    """Base expression node in the module AST."""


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
        kind: Built-in scalar type constructor name.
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

    fields: Tuple[Tuple[str, Expr], ...]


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
    args: Tuple[Expr, ...] = ()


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
    params: Tuple[TypeTerm, ...]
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
    supertraits: Tuple[str, ...] = ()
    methods: Tuple[MethodSig, ...] = ()
    assoc_types: Tuple[str, ...] = ()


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
    bounds: Tuple[TraitConstraint, ...] = ()
    assoc_bindings: Tuple[Tuple[str, TypeTerm], ...] = ()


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
    imports: Tuple[str, ...] = ()
    type_decls: Tuple[str, ...] = ()
    traits: Tuple[TraitDef, ...] = ()
    impls: Tuple[TraitImpl, ...] = ()
    bindings: Tuple[BindingDef, ...] = ()


@data_type
@dataclass(frozen=True)
class WorkspaceReport:
    """Summary of an incremental workspace check or atomic batch.

    Args:
        checked_modules: Ordered tuple of module identifiers re-checked during this pass.
        skipped_modules: Ordered tuple of module identifiers skipped via early cutoff or clean state.
        total_bindings: Total number of exported bindings across all post-commit certified modules.
    """

    checked_modules: Tuple[str, ...]
    skipped_modules: Tuple[str, ...]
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
# LAST_CLEANED: 2026-11-22T17:30:12Z
# LAST_CHANGED: 2026-11-22T17:30:12Z
# CHANGES:
# - [2026-11-22T17:30:12Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-22T17:30:12Z
# QA_AUDIT: 2026-11-22T17:30:12Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Concrete in-memory implementation of the incremental type linker."""

from __future__ import annotations

from typing import Any, Collection, Dict, List, Optional, Sequence, Set, Tuple

from support.lib.framework import operation, override, unreachable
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
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)

_MAX_BOUND_DEPTH = 32


class _UnifyFailure(Exception):
    """Internal signal that two type terms cannot be unified."""


class _Fresh:
    """Allocates fresh inference variables with process-unique names."""

    def __init__(self) -> None:
        self._next = 0

    def variable(self) -> TVar:
        name = f"?{self._next}"
        self._next += 1
        return TVar(name)


class _State:
    """Mutable workspace state separated from the singleton facade."""

    def __init__(self) -> None:
        self.modules: Dict[str, ModuleDef] = {}
        self.checked: Dict[str, bool] = {}
        self.rechecks: Dict[str, int] = {}
        self.schemes: Dict[str, Dict[str, Scheme]] = {}
        self.digests: Dict[str, Any] = {}
        self.certified_defs: Dict[str, ModuleDef] = {}
        self.trait_stamps: Dict[str, Any] = {}
        self.forced: Set[str] = set()

    def clone(self) -> "_State":
        other = _State()
        other.modules = dict(self.modules)
        other.checked = dict(self.checked)
        other.rechecks = dict(self.rechecks)
        other.schemes = {key: dict(value) for key, value in self.schemes.items()}
        other.digests = dict(self.digests)
        other.certified_defs = dict(self.certified_defs)
        other.trait_stamps = dict(self.trait_stamps)
        other.forced = set(self.forced)
        return other


def _walk(substitution: Dict[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    while isinstance(term, TVar):
        replacement = substitution.get(term.name)
        if replacement is None or replacement == term:
            break
        term = replacement
    return term


def _apply(substitution: Dict[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    term = _walk(substitution, term)
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_apply(substitution, arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(
            _apply(substitution, term.param),
            _apply(substitution, term.ret),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, _apply(substitution, inner)) for name, inner in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            _apply(substitution, term.target),
            term.trait_name,
            term.assoc_name,
        )
    return unreachable("unknown type term")


def _occurs(name: str, term: TypeTerm) -> bool:
    if isinstance(term, TVar):
        return term.name == name
    if isinstance(term, TCon):
        return any(_occurs(name, arg) for arg in term.args)
    if isinstance(term, TFun):
        return _occurs(name, term.param) or _occurs(name, term.ret)
    if isinstance(term, TRecord):
        return any(_occurs(name, inner) for _, inner in term.fields)
    if isinstance(term, TProj):
        return _occurs(name, term.target)
    return unreachable("unknown type term")


def _unify(
    substitution: Dict[str, TypeTerm],
    left: TypeTerm,
    right: TypeTerm,
) -> None:
    left = _walk(substitution, left)
    right = _walk(substitution, right)
    if left == right:
        return
    if isinstance(right, TVar):
        left, right = right, left
    if isinstance(left, TVar):
        if _occurs(left.name, right):
            raise _UnifyFailure("recursive type")
        substitution[left.name] = right
        return
    if isinstance(left, TCon) and isinstance(right, TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise _UnifyFailure("constructor mismatch")
        for left_arg, right_arg in zip(left.args, right.args):
            _unify(substitution, left_arg, right_arg)
        return
    if isinstance(left, TFun) and isinstance(right, TFun):
        _unify(substitution, left.param, right.param)
        _unify(substitution, left.ret, right.ret)
        return
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        left_fields = dict(left.fields)
        right_fields = dict(right.fields)
        if set(left_fields) != set(right_fields):
            raise _UnifyFailure("record mismatch")
        for name in sorted(left_fields):
            _unify(substitution, left_fields[name], right_fields[name])
        return
    if isinstance(left, TProj) and isinstance(right, TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            raise _UnifyFailure("projection mismatch")
        _unify(substitution, left.target, right.target)
        return
    raise _UnifyFailure("type mismatch")


def _unifiable(left: TypeTerm, right: TypeTerm) -> bool:
    try:
        _unify({}, left, right)
    except _UnifyFailure:
        return False
    return True


def _match(pattern: TypeTerm, target: TypeTerm, mapping: Dict[str, TypeTerm]) -> bool:
    if isinstance(pattern, TVar):
        if pattern.name in mapping:
            return mapping[pattern.name] == target
        mapping[pattern.name] = target
        return True
    if isinstance(pattern, TCon):
        if not isinstance(target, TCon):
            return False
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(
            _match(pattern_arg, target_arg, mapping)
            for pattern_arg, target_arg in zip(pattern.args, target.args)
        )
    if isinstance(pattern, TFun):
        if not isinstance(target, TFun):
            return False
        return _match(pattern.param, target.param, mapping) and _match(
            pattern.ret, target.ret, mapping
        )
    if isinstance(pattern, TRecord):
        if not isinstance(target, TRecord):
            return False
        pattern_fields = dict(pattern.fields)
        target_fields = dict(target.fields)
        if set(pattern_fields) != set(target_fields):
            return False
        return all(
            _match(pattern_fields[name], target_fields[name], mapping)
            for name in sorted(pattern_fields)
        )
    if isinstance(pattern, TProj):
        if not isinstance(target, TProj):
            return False
        if (
            pattern.trait_name != target.trait_name
            or pattern.assoc_name != target.assoc_name
        ):
            return False
        return _match(pattern.target, target.target, mapping)
    return unreachable("unknown type term")


def _freshen(
    term: TypeTerm,
    fresh: _Fresh,
    mapping: Dict[str, TypeTerm],
) -> TypeTerm:
    if isinstance(term, TVar):
        if term.name not in mapping:
            mapping[term.name] = fresh.variable()
        return mapping[term.name]
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_freshen(arg, fresh, mapping) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(
            _freshen(term.param, fresh, mapping),
            _freshen(term.ret, fresh, mapping),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, _freshen(inner, fresh, mapping)) for name, inner in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            _freshen(term.target, fresh, mapping),
            term.trait_name,
            term.assoc_name,
        )
    return unreachable("unknown type term")


def _rename(term: TypeTerm, mapping: Dict[str, TypeTerm]) -> TypeTerm:
    if isinstance(term, TVar):
        return mapping.get(term.name, term)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_rename(arg, mapping) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_rename(term.param, mapping), _rename(term.ret, mapping))
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, _rename(inner, mapping)) for name, inner in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            _rename(term.target, mapping),
            term.trait_name,
            term.assoc_name,
        )
    return unreachable("unknown type term")


def _type_free_vars(term: TypeTerm, into: Optional[Set[str]] = None) -> Set[str]:
    result = set() if into is None else into
    if isinstance(term, TVar):
        result.add(term.name)
    elif isinstance(term, TCon):
        for arg in term.args:
            _type_free_vars(arg, result)
    elif isinstance(term, TFun):
        _type_free_vars(term.param, result)
        _type_free_vars(term.ret, result)
    elif isinstance(term, TRecord):
        for _, inner in term.fields:
            _type_free_vars(inner, result)
    elif isinstance(term, TProj):
        _type_free_vars(term.target, result)
    else:
        unreachable("unknown type term")
    return result


def _has_duplicate_record(term: TypeTerm) -> bool:
    if isinstance(term, TCon):
        return any(_has_duplicate_record(arg) for arg in term.args)
    if isinstance(term, TFun):
        return _has_duplicate_record(term.param) or _has_duplicate_record(term.ret)
    if isinstance(term, TRecord):
        names = [name for name, _ in term.fields]
        if len(set(names)) != len(names):
            return True
        return any(_has_duplicate_record(inner) for _, inner in term.fields)
    if isinstance(term, TProj):
        return _has_duplicate_record(term.target)
    return False


def _canonical_var(name: str, mapping: Dict[str, str]) -> str:
    if name not in mapping:
        mapping[name] = f"t{len(mapping)}"
    return mapping[name]


def _canonical_term(term: TypeTerm, mapping: Dict[str, str]) -> Any:
    if isinstance(term, TVar):
        return ("v", _canonical_var(term.name, mapping))
    if isinstance(term, TCon):
        return (
            "c",
            term.name,
            tuple(_canonical_term(arg, mapping) for arg in term.args),
        )
    if isinstance(term, TFun):
        return (
            "f",
            _canonical_term(term.param, mapping),
            _canonical_term(term.ret, mapping),
        )
    if isinstance(term, TRecord):
        return (
            "r",
            tuple(
                sorted(
                    (name, _canonical_term(inner, mapping))
                    for name, inner in term.fields
                )
            ),
        )
    if isinstance(term, TProj):
        return (
            "p",
            _canonical_term(term.target, mapping),
            term.trait_name,
            term.assoc_name,
        )
    return unreachable("unknown type term")


def _canonical_trait(trait: TraitDef) -> Any:
    mapping: Dict[str, str] = {}
    _canonical_var(trait.type_param, mapping)
    methods = []
    for method in trait.methods:
        methods.append(
            (
                method.name,
                tuple(_canonical_term(param, mapping) for param in method.params),
                _canonical_term(method.ret, mapping),
            )
        )
    return (
        trait.name,
        tuple(trait.supertraits),
        tuple(methods),
        tuple(trait.assoc_types),
    )


def _canonical_impl(impl: TraitImpl) -> Any:
    mapping: Dict[str, str] = {}
    bounds = tuple(
        sorted(
            (
                constraint.trait_name,
                _canonical_term(constraint.target, mapping),
            )
            for constraint in impl.bounds
        )
    )
    assoc = tuple(
        (name, _canonical_term(term, mapping)) for name, term in impl.assoc_bindings
    )
    head = _canonical_term(impl.head, mapping)
    return (impl.trait_name, head, bounds, assoc)


def _type_key(term: TypeTerm) -> Any:
    return _canonical_term(term, {})


def _constraint_key(constraint: TraitConstraint) -> Any:
    return (constraint.trait_name, _type_key(constraint.target))


def _rename_quantified(term: TypeTerm, mapping: Dict[str, str]) -> TypeTerm:
    if isinstance(term, TVar):
        renamed = mapping.get(term.name)
        if renamed is None:
            return term
        return TVar(renamed)
    if isinstance(term, TCon):
        return TCon(
            term.name,
            tuple(_rename_quantified(arg, mapping) for arg in term.args),
        )
    if isinstance(term, TFun):
        return TFun(
            _rename_quantified(term.param, mapping),
            _rename_quantified(term.ret, mapping),
        )
    if isinstance(term, TRecord):
        renamed_fields = [
            (name, _rename_quantified(inner, mapping))
            for name, inner in term.fields
        ]
        renamed_fields.sort(key=lambda field: field[0])
        return TRecord(tuple(renamed_fields))
    if isinstance(term, TProj):
        return TProj(
            _rename_quantified(term.target, mapping),
            term.trait_name,
            term.assoc_name,
        )
    return unreachable("unknown type term")


def _alpha_normalize(scheme: Scheme) -> Scheme:
    quantified = set(scheme.quantified)
    mapping: Dict[str, str] = {}

    def visit(term: TypeTerm) -> None:
        if isinstance(term, TVar):
            if term.name in quantified and term.name not in mapping:
                mapping[term.name] = f"t{len(mapping)}"
        elif isinstance(term, TCon):
            for argument in term.args:
                visit(argument)
        elif isinstance(term, TFun):
            visit(term.param)
            visit(term.ret)
        elif isinstance(term, TRecord):
            for _, inner in sorted(term.fields, key=lambda field: field[0]):
                visit(inner)
        elif isinstance(term, TProj):
            visit(term.target)
        else:
            unreachable("unknown type term")

    visit(scheme.body)
    for constraint in scheme.constraints:
        visit(constraint.target)
    body = _rename_quantified(scheme.body, mapping)
    constraints = tuple(
        sorted(
            (
                TraitConstraint(
                    constraint.trait_name,
                    _rename_quantified(constraint.target, mapping),
                )
                for constraint in scheme.constraints
            ),
            key=_constraint_key,
        )
    )
    order = tuple(mapping.values())
    return Scheme(order, body, constraints)


def _scheme_free_vars(scheme: Scheme) -> Set[str]:
    variables = _type_free_vars(scheme.body)
    for constraint in scheme.constraints:
        _type_free_vars(constraint.target, variables)
    return variables - set(scheme.quantified)


def _scheme_canonical(scheme: Scheme) -> Any:
    return (
        scheme.quantified,
        _type_key(scheme.body),
        tuple(_constraint_key(constraint) for constraint in scheme.constraints),
    )


def _is_value(expr: Expr) -> bool:
    if isinstance(expr, (Var, Lit, Lam)):
        return True
    if isinstance(expr, Record):
        return all(_is_value(inner) for _, inner in expr.fields)
    if isinstance(expr, Let):
        return _is_value(expr.value) and _is_value(expr.body)
    return False


def _binding_references(expr: Expr, bound: Set[str], into: Set[str]) -> Set[str]:
    if isinstance(expr, Var):
        if "." not in expr.name and expr.name not in bound:
            into.add(expr.name)
    elif isinstance(expr, Lam):
        _binding_references(expr.body, bound | {expr.param}, into)
    elif isinstance(expr, Let):
        _binding_references(expr.value, bound, into)
        _binding_references(expr.body, bound | {expr.name}, into)
    elif isinstance(expr, App):
        _binding_references(expr.func, bound, into)
        _binding_references(expr.arg, bound, into)
    elif isinstance(expr, Record):
        for _, inner in expr.fields:
            _binding_references(inner, bound, into)
    elif isinstance(expr, FieldAccess):
        _binding_references(expr.target, bound, into)
    elif isinstance(expr, TraitMethodCall):
        _binding_references(expr.receiver, bound, into)
        for inner in expr.args:
            _binding_references(inner, bound, into)
    return into


def _binding_sccs(bindings: Sequence[BindingDef]) -> List[List[str]]:
    names = [binding.name for binding in bindings]
    name_set = set(names)
    edges: Dict[str, Set[str]] = {}
    for binding in bindings:
        references = _binding_references(binding.expr, set(), set())
        edges[binding.name] = {name for name in references if name in name_set}
    index: Dict[str, int] = {}
    low: Dict[str, int] = {}
    on_stack: Set[str] = set()
    stack: List[str] = []
    components: List[List[str]] = []
    counter = [0]

    def visit(name: str) -> None:
        index[name] = counter[0]
        low[name] = counter[0]
        counter[0] += 1
        stack.append(name)
        on_stack.add(name)
        for dependency in sorted(edges.get(name, set())):
            if dependency not in index:
                visit(dependency)
                low[name] = min(low[name], low[dependency])
            elif dependency in on_stack:
                low[name] = min(low[name], index[dependency])
        if low[name] == index[name]:
            component: List[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == name:
                    break
            components.append(component)

    for name in names:
        if name not in index:
            visit(name)
    order = {name: position for position, name in enumerate(names)}
    component_of: Dict[str, int] = {}
    for position, component in enumerate(components):
        for member in component:
            component_of[member] = position
    dependencies: Dict[int, Set[int]] = {
        position: set() for position in range(len(components))
    }
    for name in names:
        for dependency in edges.get(name, set()):
            source = component_of[name]
            target = component_of[dependency]
            if source != target:
                dependencies[source].add(target)
    processed: Set[int] = set()
    ordered: List[List[str]] = []
    while len(ordered) < len(components):
        ready = [
            position
            for position in range(len(components))
            if position not in processed
            and dependencies[position] <= processed
        ]
        chosen = min(
            ready,
            key=lambda position: min(
                order[member] for member in components[position]
            ),
        )
        processed.add(chosen)
        member_list = sorted(components[chosen], key=lambda member: order[member])
        ordered.append(member_list)
    return ordered


def _transitive_closure(modules: Dict[str, ModuleDef], module_id: str) -> Set[str]:
    seen: Set[str] = set()
    pending = [module_id]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        pending.extend(modules[current].imports)
    return seen


def _reverse_dependents(modules: Dict[str, ModuleDef], module_id: str) -> Set[str]:
    dependents: Set[str] = {module_id}
    changed = True
    while changed:
        changed = False
        for current, module in modules.items():
            if current in dependents:
                continue
            if any(dependency in dependents for dependency in module.imports):
                dependents.add(current)
                changed = True
    return dependents


def _topological_order(modules: Dict[str, ModuleDef]) -> List[str]:
    remaining = set(modules)
    ordered: List[str] = []
    while remaining:
        ready = sorted(
            module_id
            for module_id in remaining
            if all(
                dependency not in remaining
                for dependency in modules[module_id].imports
            )
        )
        chosen = ready[0]
        ordered.append(chosen)
        remaining.discard(chosen)
    return ordered


def _find_cycle(modules: Dict[str, ModuleDef]) -> Optional[Tuple[str, ...]]:
    status: Dict[str, int] = {}
    stack: List[str] = []

    def visit(module_id: str) -> Optional[Tuple[str, ...]]:
        status[module_id] = 1
        stack.append(module_id)
        for dependency in modules[module_id].imports:
            if status.get(dependency) == 1:
                start = stack.index(dependency)
                return tuple(stack[start:])
            if status.get(dependency) != 2:
                cycle = visit(dependency)
                if cycle is not None:
                    return cycle
        stack.pop()
        status[module_id] = 2
        return None

    for module_id in sorted(modules):
        if status.get(module_id, 0) == 0:
            cycle = visit(module_id)
            if cycle is not None:
                return cycle
    return None


def _visible_traits(
    modules: Dict[str, ModuleDef],
    module: ModuleDef,
) -> Dict[str, TraitDef]:
    traits: Dict[str, TraitDef] = {}
    for dependency in module.imports:
        for trait in modules[dependency].traits:
            traits.setdefault(trait.name, trait)
    for trait in module.traits:
        traits[trait.name] = trait
    return traits


def _visible_impls(
    modules: Dict[str, ModuleDef],
    module: ModuleDef,
) -> List[TraitImpl]:
    closure = _transitive_closure(modules, module.module_id)
    impls: List[TraitImpl] = []
    for module_id in sorted(closure):
        impls.extend(modules[module_id].impls)
    return impls


def _impls_for_trait(
    modules: Dict[str, ModuleDef],
    module: ModuleDef,
    trait_name: str,
) -> List[TraitImpl]:
    return [
        impl
        for impl in _visible_impls(modules, module)
        if impl.trait_name == trait_name
    ]


def _supertrait_closure(traits: Dict[str, TraitDef], name: str) -> Set[str]:
    seen: Set[str] = set()
    pending = [name]
    while pending:
        current = pending.pop()
        trait = traits.get(current)
        if trait is None:
            continue
        for supertrait in trait.supertraits:
            if supertrait not in seen:
                seen.add(supertrait)
                pending.append(supertrait)
    seen.discard(name)
    return seen


def _check_supertrait_cycles(
    traits: Dict[str, TraitDef],
    module_id: str,
) -> None:
    status: Dict[str, int] = {}

    def visit(name: str) -> Optional[str]:
        status[name] = 1
        trait = traits[name]
        for supertrait in trait.supertraits:
            if supertrait not in traits:
                continue
            if status.get(supertrait) == 1:
                return supertrait
            if status.get(supertrait) != 2:
                cycle = visit(supertrait)
                if cycle is not None:
                    return cycle
        status[name] = 2
        return None

    for name in sorted(traits):
        if status.get(name, 0) == 0:
            cycle = visit(name)
            if cycle is not None:
                raise TraitCoherenceError(
                    f"supertrait cycle involving {cycle}", module_id, cycle
                )


def _impl_entails(
    super_impl: TraitImpl,
    impl: TraitImpl,
    traits: Dict[str, TraitDef],
) -> bool:
    mapping: Dict[str, TypeTerm] = {}
    if not _match(super_impl.head, impl.head, mapping):
        return False
    for bound in super_impl.bounds:
        target = _apply(mapping, bound.target)
        entailed = False
        for candidate in impl.bounds:
            if not _unifiable(candidate.target, target):
                continue
            if candidate.trait_name == bound.trait_name:
                entailed = True
                break
            if bound.trait_name in _supertrait_closure(traits, candidate.trait_name):
                entailed = True
                break
        if not entailed:
            return False
    return True


def _normalize_projections(
    modules: Dict[str, ModuleDef],
    module: ModuleDef,
    term: TypeTerm,
    seen: Set[Any],
) -> TypeTerm:
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(
            term.name,
            tuple(
                _normalize_projections(modules, module, arg, seen)
                for arg in term.args
            ),
        )
    if isinstance(term, TFun):
        return TFun(
            _normalize_projections(modules, module, term.param, seen),
            _normalize_projections(modules, module, term.ret, seen),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple(
                (
                    name,
                    _normalize_projections(modules, module, inner, seen),
                )
                for name, inner in term.fields
            )
        )
    if isinstance(term, TProj):
        target = _normalize_projections(modules, module, term.target, seen)
        key = (_type_key(target), term.trait_name, term.assoc_name)
        if key in seen:
            return TProj(target, term.trait_name, term.assoc_name)
        updated = seen | {key}
        for impl in _impls_for_trait(modules, module, term.trait_name):
            mapping: Dict[str, TypeTerm] = {}
            if not _match(impl.head, target, mapping):
                continue
            for assoc_name, assoc_term in impl.assoc_bindings:
                if assoc_name == term.assoc_name:
                    return _normalize_projections(
                        modules,
                        module,
                        _apply(mapping, assoc_term),
                        updated,
                    )
            return TProj(target, term.trait_name, term.assoc_name)
        return TProj(target, term.trait_name, term.assoc_name)
    return unreachable("unknown type term")


def _matching_impls(
    modules: Dict[str, ModuleDef],
    module: ModuleDef,
    trait_name: str,
    target: TypeTerm,
) -> List[TraitImpl]:
    matches: List[TraitImpl] = []
    for impl in _impls_for_trait(modules, module, trait_name):
        mapping: Dict[str, TypeTerm] = {}
        if _match(impl.head, target, mapping):
            matches.append(impl)
    return matches


def _drop_subsumed(
    constraints: Sequence[TraitConstraint],
    traits: Dict[str, TraitDef],
) -> List[TraitConstraint]:
    result: List[TraitConstraint] = []
    for constraint in constraints:
        subsumed = False
        for other in constraints:
            if other is constraint:
                continue
            if other.target != constraint.target:
                continue
            if constraint.trait_name in _supertrait_closure(traits, other.trait_name):
                subsumed = True
                break
        if not subsumed:
            result.append(constraint)
    return result


class _Checker:
    """Encapsulates one module's coherence and inference evaluation."""

    def __init__(
        self,
        modules: Dict[str, ModuleDef],
        schemes: Dict[str, Dict[str, Scheme]],
        fresh: _Fresh,
    ) -> None:
        self._modules = modules
        self._schemes = schemes
        self._fresh = fresh

    def check(self, module: ModuleDef) -> Tuple[Dict[str, Scheme], Any, Any]:
        traits = _visible_traits(self._modules, module)
        impls = _visible_impls(self._modules, module)
        self._check_coherence(module, traits, impls)
        schemes = self._infer_module(module, traits)
        digest = (
            tuple(
                sorted(
                    (name, _scheme_canonical(scheme))
                    for name, scheme in schemes.items()
                )
            ),
            tuple(sorted(module.type_decls)),
            tuple(sorted(_canonical_trait(trait) for trait in module.traits)),
            tuple(sorted(_canonical_impl(impl) for impl in module.impls)),
        )
        stamp = self._trait_stamp(module)
        return schemes, digest, stamp

    def _trait_stamp(self, module: ModuleDef) -> Any:
        closure = _transitive_closure(self._modules, module.module_id)
        definitions = []
        implementations = []
        for module_id in sorted(closure):
            current = self._modules[module_id]
            definitions.extend(_canonical_trait(trait) for trait in current.traits)
            implementations.extend(_canonical_impl(impl) for impl in current.impls)
        return (tuple(sorted(definitions)), tuple(sorted(implementations)))

    def _check_coherence(
        self,
        module: ModuleDef,
        traits: Dict[str, TraitDef],
        impls: Sequence[TraitImpl],
    ) -> None:
        local_traits = {trait.name for trait in module.traits}
        local_types = set(module.type_decls)
        for trait in module.traits:
            method_names = [method.name for method in trait.methods]
            if len(set(method_names)) != len(method_names):
                raise TraitCoherenceError(
                    f"duplicate trait method in {trait.name}",
                    module.module_id,
                    trait.name,
                )
            if len(set(trait.assoc_types)) != len(trait.assoc_types):
                raise TraitCoherenceError(
                    f"duplicate associated type in {trait.name}",
                    module.module_id,
                    trait.name,
                )
            for method in trait.methods:
                for param in method.params:
                    if _has_duplicate_record(param):
                        raise TraitCoherenceError(
                            f"duplicate record field in signature of {method.name}",
                            module.module_id,
                            trait.name,
                        )
                if _has_duplicate_record(method.ret):
                    raise TraitCoherenceError(
                        f"duplicate record field in signature of {method.name}",
                        module.module_id,
                        trait.name,
                    )
        _check_supertrait_cycles(traits, module.module_id)
        for impl in module.impls:
            if _has_duplicate_record(impl.head):
                raise TraitCoherenceError(
                    f"duplicate record field in impl of {impl.trait_name}",
                    module.module_id,
                    impl.trait_name,
                )
            for bound in impl.bounds:
                if _has_duplicate_record(bound.target):
                    raise TraitCoherenceError(
                        f"duplicate record field in impl bound of {impl.trait_name}",
                        module.module_id,
                        impl.trait_name,
                    )
            for _, assoc_term in impl.assoc_bindings:
                if _has_duplicate_record(assoc_term):
                    raise TraitCoherenceError(
                        f"duplicate record field in assoc binding of {impl.trait_name}",
                        module.module_id,
                        impl.trait_name,
                    )
            local_head = isinstance(impl.head, TCon) and impl.head.name in local_types
            if impl.trait_name not in local_traits and not local_head:
                raise TraitCoherenceError(
                    f"orphan implementation of {impl.trait_name}",
                    module.module_id,
                    impl.trait_name,
                )
        for impl in module.impls:
            trait = traits.get(impl.trait_name)
            if trait is None:
                continue
            for supertrait in sorted(_supertrait_closure(traits, trait.name)):
                candidates = [
                    candidate
                    for candidate in impls
                    if candidate.trait_name == supertrait
                ]
                if not any(
                    _impl_entails(candidate, impl, traits)
                    for candidate in candidates
                ):
                    raise TraitCoherenceError(
                        f"supertrait {supertrait} is not entailed by {impl.trait_name}",
                        module.module_id,
                        impl.trait_name,
                    )
        grouped: Dict[str, List[TraitImpl]] = {}
        for impl in impls:
            grouped.setdefault(impl.trait_name, []).append(impl)
        for trait_name in sorted(grouped):
            group = grouped[trait_name]
            for first_index in range(len(group)):
                for second_index in range(first_index + 1, len(group)):
                    if _unifiable(
                        _freshen(group[first_index].head, self._fresh, {}),
                        _freshen(group[second_index].head, self._fresh, {}),
                    ):
                        raise TraitCoherenceError(
                            f"overlapping implementations of {trait_name}",
                            module.module_id,
                            trait_name,
                        )

    def _infer_module(
        self,
        module: ModuleDef,
        traits: Dict[str, TraitDef],
    ) -> Dict[str, Scheme]:
        substitution: Dict[str, TypeTerm] = {}
        environment: Dict[str, Scheme] = {}
        for dependency in module.imports:
            for name, scheme in self._schemes.get(dependency, {}).items():
                environment.setdefault(name, scheme)
        exported: Dict[str, Scheme] = {}
        bindings = {binding.name: binding for binding in module.bindings}
        for component in _binding_sccs(module.bindings):
            placeholders: Dict[str, TypeTerm] = {}
            for name in component:
                variable = self._fresh.variable()
                placeholders[name] = variable
                environment[name] = Scheme((), variable)
            component_constraints: Dict[str, List[TraitConstraint]] = {}
            for name in component:
                constraints: List[TraitConstraint] = []
                component_constraints[name] = constraints
                try:
                    term = self._infer_expr(
                        module,
                        traits,
                        environment,
                        substitution,
                        bindings[name].expr,
                        name,
                        constraints,
                    )
                    _unify(substitution, placeholders[name], term)
                except _UnifyFailure as failure:
                    raise TypeCheckError(
                        f"unification failed for {name}: {failure}",
                        module.module_id,
                        name,
                    )
            gamma_environment = {
                key: value
                for key, value in environment.items()
                if key not in placeholders
            }
            for name in component:
                term = _apply(substitution, placeholders[name])
                if not _is_value(bindings[name].expr) and _type_free_vars(term):
                    raise TypeCheckError(
                        f"value restriction violation for {name}",
                        module.module_id,
                        name,
                    )
                scheme = self._generalize(
                    module,
                    traits,
                    gamma_environment,
                    term,
                    component_constraints[name],
                    substitution,
                )
                environment[name] = scheme
                exported[name] = scheme
        return exported

    def _generalize(
        self,
        module: ModuleDef,
        traits: Dict[str, TraitDef],
        environment: Dict[str, Scheme],
        term: TypeTerm,
        constraints: Sequence[TraitConstraint],
        substitution: Dict[str, TypeTerm],
    ) -> Scheme:
        gamma: Set[str] = set()
        for scheme in environment.values():
            gamma |= _scheme_free_vars(scheme)
        term = _normalize_projections(self._modules, module, term, set())
        applied = [
            TraitConstraint(constraint.trait_name, _apply(substitution, constraint.target))
            for constraint in constraints
        ]
        reduced = self._reduce_constraints(module, applied, set(), 0)
        reduced = _drop_subsumed(reduced, traits)
        candidates = _type_free_vars(term)
        for constraint in reduced:
            _type_free_vars(constraint.target, candidates)
        quantified = candidates - gamma
        body_vars = _type_free_vars(term)
        for constraint in reduced:
            for variable in _type_free_vars(constraint.target):
                if variable in quantified and variable not in body_vars:
                    raise TraitCoherenceError(
                        f"ambiguous constraint on {variable}",
                        module.module_id,
                        constraint.trait_name,
                    )
        return _alpha_normalize(
            Scheme(tuple(sorted(quantified)), term, tuple(reduced))
        )

    def _reduce_constraints(
        self,
        module: ModuleDef,
        constraints: Sequence[TraitConstraint],
        seen: Set[Any],
        depth: int,
    ) -> List[TraitConstraint]:
        residual: List[TraitConstraint] = []
        for constraint in constraints:
            target = _normalize_projections(
                self._modules, module, constraint.target, set()
            )
            if isinstance(target, TVar):
                residual.append(TraitConstraint(constraint.trait_name, target))
                continue
            if depth > _MAX_BOUND_DEPTH:
                raise TraitCoherenceError(
                    f"bound discharge exceeded depth for {constraint.trait_name}",
                    module.module_id,
                    constraint.trait_name,
                )
            key = (constraint.trait_name, _type_key(target))
            if key in seen:
                raise TraitCoherenceError(
                    f"cyclic bound discharge for {constraint.trait_name}",
                    module.module_id,
                    constraint.trait_name,
                )
            matches = _matching_impls(
                self._modules, module, constraint.trait_name, target
            )
            if not matches:
                raise TraitCoherenceError(
                    f"no implementation of {constraint.trait_name}",
                    module.module_id,
                    constraint.trait_name,
                )
            impl = matches[0]
            mapping: Dict[str, TypeTerm] = {}
            _match(impl.head, target, mapping)
            next_seen = seen | {key}
            for bound in impl.bounds:
                self._reduce_constraints(
                    module,
                    [
                        TraitConstraint(
                            bound.trait_name, _apply(mapping, bound.target)
                        )
                    ],
                    next_seen,
                    depth + 1,
                )
        return residual

    def _instantiate(
        self,
        scheme: Scheme,
    ) -> Tuple[TypeTerm, List[TraitConstraint]]:
        mapping: Dict[str, TypeTerm] = {}
        for name in scheme.quantified:
            mapping[name] = self._fresh.variable()
        body = _rename(scheme.body, mapping)
        constraints = [
            TraitConstraint(
                constraint.trait_name, _rename(constraint.target, mapping)
            )
            for constraint in scheme.constraints
        ]
        return body, constraints

    def _infer_expr(
        self,
        module: ModuleDef,
        traits: Dict[str, TraitDef],
        environment: Dict[str, Scheme],
        substitution: Dict[str, TypeTerm],
        expr: Expr,
        binding_name: str,
        constraints: List[TraitConstraint],
    ) -> TypeTerm:
        if isinstance(expr, Var):
            return self._infer_var(
                module, environment, expr, binding_name, constraints
            )
        if isinstance(expr, Lit):
            return TCon(expr.kind)
        if isinstance(expr, Lam):
            variable = self._fresh.variable()
            inner_environment = dict(environment)
            inner_environment[expr.param] = Scheme((), variable)
            body = self._infer_expr(
                module,
                traits,
                inner_environment,
                substitution,
                expr.body,
                binding_name,
                constraints,
            )
            return TFun(variable, body)
        if isinstance(expr, App):
            function_type = self._infer_expr(
                module,
                traits,
                environment,
                substitution,
                expr.func,
                binding_name,
                constraints,
            )
            argument_type = self._infer_expr(
                module,
                traits,
                environment,
                substitution,
                expr.arg,
                binding_name,
                constraints,
            )
            parameter = self._fresh.variable()
            result = self._fresh.variable()
            _unify(substitution, function_type, TFun(parameter, result))
            _unify(substitution, parameter, argument_type)
            return result
        if isinstance(expr, Let):
            value_constraints: List[TraitConstraint] = []
            value_type = self._infer_expr(
                module,
                traits,
                environment,
                substitution,
                expr.value,
                binding_name,
                value_constraints,
            )
            scheme = self._generalize(
                module,
                traits,
                environment,
                _apply(substitution, value_type),
                value_constraints,
                substitution,
            )
            inner_environment = dict(environment)
            inner_environment[expr.name] = scheme
            return self._infer_expr(
                module,
                traits,
                inner_environment,
                substitution,
                expr.body,
                binding_name,
                constraints,
            )
        if isinstance(expr, Record):
            names = [name for name, _ in expr.fields]
            if len(set(names)) != len(names):
                raise TypeCheckError(
                    f"duplicate record field in {binding_name}",
                    module.module_id,
                    binding_name,
                )
            fields = tuple(
                (
                    name,
                    self._infer_expr(
                        module,
                        traits,
                        environment,
                        substitution,
                        inner,
                        binding_name,
                        constraints,
                    ),
                )
                for name, inner in expr.fields
            )
            return TRecord(fields)
        if isinstance(expr, FieldAccess):
            target = _apply(
                substitution,
                self._infer_expr(
                    module,
                    traits,
                    environment,
                    substitution,
                    expr.target,
                    binding_name,
                    constraints,
                ),
            )
            if isinstance(target, TRecord):
                for name, inner in target.fields:
                    if name == expr.field_name:
                        return inner
                raise TypeCheckError(
                    f"missing field {expr.field_name} in {binding_name}",
                    module.module_id,
                    binding_name,
                )
            field_type = self._fresh.variable()
            _unify(
                substitution,
                target,
                TRecord(((expr.field_name, field_type),)),
            )
            return field_type
        if isinstance(expr, TraitMethodCall):
            return self._infer_trait_call(
                module,
                traits,
                environment,
                substitution,
                expr,
                binding_name,
                constraints,
            )
        return unreachable("unknown expression")

    def _infer_var(
        self,
        module: ModuleDef,
        environment: Dict[str, Scheme],
        expr: Var,
        binding_name: str,
        constraints: List[TraitConstraint],
    ) -> TypeTerm:
        scheme: Optional[Scheme] = None
        if "." in expr.name:
            target_module, target_name = expr.name.split(".", 1)
            if target_module in module.imports:
                scheme = self._schemes.get(target_module, {}).get(target_name)
        else:
            scheme = environment.get(expr.name)
        if scheme is None:
            raise TypeCheckError(
                f"unbound binding {expr.name}",
                module.module_id,
                binding_name,
            )
        body, instantiated = self._instantiate(scheme)
        constraints.extend(instantiated)
        return body

    def _instantiate_method(
        self,
        method: MethodSig,
        trait: TraitDef,
        receiver: TypeTerm,
    ) -> Tuple[Tuple[TypeTerm, ...], TypeTerm]:
        mapping: Dict[str, TypeTerm] = {trait.type_param: receiver}
        params = tuple(
            _freshen(param, self._fresh, mapping) for param in method.params
        )
        ret = _freshen(method.ret, self._fresh, mapping)
        return params, ret

    def _infer_trait_call(
        self,
        module: ModuleDef,
        traits: Dict[str, TraitDef],
        environment: Dict[str, Scheme],
        substitution: Dict[str, TypeTerm],
        expr: TraitMethodCall,
        binding_name: str,
        constraints: List[TraitConstraint],
    ) -> TypeTerm:
        trait = traits.get(expr.trait_name)
        if trait is None:
            raise TraitCoherenceError(
                f"unknown trait {expr.trait_name}",
                module.module_id,
                expr.trait_name,
            )
        method: Optional[MethodSig] = None
        for candidate in trait.methods:
            if candidate.name == expr.method_name:
                method = candidate
                break
        if method is None:
            raise TraitCoherenceError(
                f"unknown method {expr.method_name}",
                module.module_id,
                expr.trait_name,
            )
        receiver = self._infer_expr(
            module,
            traits,
            environment,
            substitution,
            expr.receiver,
            binding_name,
            constraints,
        )
        params, ret = self._instantiate_method(method, trait, receiver)
        for argument, expected in zip(expr.args, params):
            argument_type = self._infer_expr(
                module,
                traits,
                environment,
                substitution,
                argument,
                binding_name,
                constraints,
            )
            _unify(substitution, expected, argument_type)
        constraints.append(TraitConstraint(expr.trait_name, receiver))
        return ret


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker, InTier[SystemTier]):
    tier = "system"

    def __init__(self) -> None:
        self._state = _State()
        self._fresh = _Fresh()

    def _run_check(self, state: _State) -> WorkspaceReport:
        prior_digests = dict(state.digests)
        checker = _Checker(state.modules, state.schemes, self._fresh)
        checked: List[str] = []
        skipped: List[str] = []
        for module_id in _topological_order(state.modules):
            if state.checked.get(module_id, False):
                skipped.append(module_id)
                continue
            if self._can_skip(state, module_id, prior_digests):
                state.checked[module_id] = True
                skipped.append(module_id)
                continue
            schemes, digest, stamp = checker.check(state.modules[module_id])
            state.schemes[module_id] = schemes
            state.digests[module_id] = digest
            state.certified_defs[module_id] = state.modules[module_id]
            state.trait_stamps[module_id] = stamp
            state.checked[module_id] = True
            state.rechecks[module_id] = state.rechecks.get(module_id, 0) + 1
            state.forced.discard(module_id)
            checked.append(module_id)
        total = sum(
            len(state.schemes.get(module_id, {}))
            for module_id, is_checked in state.checked.items()
            if is_checked
        )
        return WorkspaceReport(tuple(checked), tuple(skipped), total)

    def _can_skip(
        self,
        state: _State,
        module_id: str,
        prior_digests: Dict[str, Any],
    ) -> bool:
        if module_id not in state.digests:
            return False
        if state.certified_defs.get(module_id) != state.modules[module_id]:
            return False
        if module_id in state.forced:
            return False
        for dependency in state.modules[module_id].imports:
            if state.digests.get(dependency) != prior_digests.get(dependency):
                return False
        checker = _Checker(state.modules, state.schemes, self._fresh)
        return state.trait_stamps.get(module_id) == checker._trait_stamp(
            state.modules[module_id]
        )

    def _mark_unchecked(self, state: _State, module_id: str) -> None:
        for dependent in _reverse_dependents(state.modules, module_id):
            state.checked[dependent] = False

    @override
    @operation
    def register_module(self, module: ModuleDef) -> None:
        stage = self._state.clone()
        if module.module_id in stage.modules:
            raise DuplicateModuleError(
                f"module {module.module_id} is already registered",
                module.module_id,
            )
        if module.module_id in module.imports:
            raise ModuleDependencyCycleError(
                f"module {module.module_id} imports itself",
                (module.module_id,),
            )
        for dependency in module.imports:
            if dependency not in stage.modules:
                raise MissingImportError(
                    f"module {module.module_id} imports missing {dependency}",
                    module.module_id,
                    dependency,
                )
        stage.modules[module.module_id] = module
        stage.checked[module.module_id] = False
        stage.rechecks[module.module_id] = 0
        stage.forced.add(module.module_id)
        self._state = stage

    @override
    @operation
    def update_module(self, module: ModuleDef) -> None:
        stage = self._state.clone()
        if module.module_id not in stage.modules:
            raise UnknownModuleError(
                f"module {module.module_id} is not registered",
                module.module_id,
            )
        for dependency in module.imports:
            if dependency not in stage.modules:
                raise MissingImportError(
                    f"module {module.module_id} imports missing {dependency}",
                    module.module_id,
                    dependency,
                )
        stage.modules[module.module_id] = module
        cycle = _find_cycle(stage.modules)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                f"update of {module.module_id} introduces a cycle",
                cycle,
            )
        self._mark_unchecked(stage, module.module_id)
        stage.forced.add(module.module_id)
        self._state = stage

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        stage = self._state.clone()
        if module_id not in stage.modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        for other_id, module in stage.modules.items():
            if other_id != module_id and module_id in module.imports:
                raise MissingImportError(
                    f"module {module_id} is still imported by {other_id}",
                    other_id,
                    module_id,
                )
        self._delete(stage, module_id)
        self._state = stage

    def _delete(self, state: _State, module_id: str) -> None:
        state.modules.pop(module_id, None)
        state.checked.pop(module_id, None)
        state.rechecks.pop(module_id, None)
        state.schemes.pop(module_id, None)
        state.digests.pop(module_id, None)
        state.certified_defs.pop(module_id, None)
        state.trait_stamps.pop(module_id, None)
        state.forced.discard(module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        stage = self._state.clone()
        for module_id in removals:
            if module_id not in stage.modules:
                raise UnknownModuleError(
                    f"module {module_id} is not registered", module_id
                )
        for module_id in removals:
            self._delete(stage, module_id)
        for module in upserts:
            if module.module_id in stage.modules:
                stage.modules[module.module_id] = module
                self._mark_unchecked(stage, module.module_id)
                stage.forced.add(module.module_id)
            else:
                stage.modules[module.module_id] = module
                stage.checked[module.module_id] = False
                stage.rechecks[module.module_id] = 0
                stage.forced.add(module.module_id)
        for module_id, module in stage.modules.items():
            if module_id in module.imports:
                raise ModuleDependencyCycleError(
                    f"module {module_id} imports itself", (module_id,)
                )
        for module_id, module in stage.modules.items():
            for dependency in module.imports:
                if dependency not in stage.modules:
                    raise MissingImportError(
                        f"module {module_id} imports missing {dependency}",
                        module_id,
                        dependency,
                    )
        cycle = _find_cycle(stage.modules)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                "batch introduces a dependency cycle", cycle
            )
        report = self._run_check(stage)
        self._state = stage
        return report

    @override
    @operation
    def check_workspace(self) -> WorkspaceReport:
        stage = self._state.clone()
        report = self._run_check(stage)
        self._state = stage
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        if module_id not in self._state.modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        if not self._state.checked.get(module_id, False):
            raise TypeCheckError(
                f"module {module_id} is not checked",
                module_id,
                binding_name,
            )
        scheme = self._state.schemes.get(module_id, {}).get(binding_name)
        if scheme is None:
            raise TypeCheckError(
                f"binding {binding_name} is not exported by {module_id}",
                module_id,
                binding_name,
            )
        return scheme

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        if module_id not in self._state.modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        module = self._state.modules[module_id]
        traits = _visible_traits(self._state.modules, module)
        if trait_name not in traits:
            raise TraitCoherenceError(
                f"trait {trait_name} is not visible", module_id, trait_name
            )
        matches = [
            impl
            for impl in _impls_for_trait(self._state.modules, module, trait_name)
            if _unifiable(_freshen(impl.head, self._fresh, {}), target_type)
        ]
        if len(matches) != 1:
            raise TraitCoherenceError(
                f"trait {trait_name} does not resolve uniquely",
                module_id,
                trait_name,
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        return sorted(self._state.modules)

    @override
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
        return self._state.modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        return self._state.checked.get(module_id, False)

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        return self._state.rechecks.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T17:34:24Z
# LAST_CHANGED: 2026-11-22T17:30:12Z
# CHANGES:
# - [2026-11-22T17:30:12Z] [kind:behavior] [Lines: NEW] Delta: Updated ~3 (_impl_entails, _Checker._check_coherence, _Checker._generalize)
# COVERAGE_AUDIT: 2026-11-22T17:30:12Z
# CROSS_QA_A_AUDIT: 2026-11-22T17:34:21Z
# CROSS_QA_B_AUDIT: 2026-11-22T17:34:24Z
# QA_AUDIT: 2026-11-22T17:30:12Z
# TEST_REQ_AUDIT: 2026-11-22T17:30:18Z
# --- END AUTOFAB METADATA ---

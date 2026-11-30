# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_175002_deepseek-flash_type_link_baseline
# Timestamp: 2026-11-22T17:50:02.092634+00:00
# Benchmark Task: type_link
# Model: deepseek-flash (Tier 2)
# Methodology: baseline
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 80,152
#   Cached Inbound Tokens:   10,673,792
#   Outbound Tokens:         158,837
#   Total Tokens:            10,912,781
#   Financial Cost ($USD):   $0.1393
#   Wall Clock Duration:     928.34s
#   Step Latencies (s):      [913.2]
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       72
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link.py ===
"""Incremental Hindley-Milner type checking, trait coherence, and module linking interfaces."""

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
        cycle: Ordered tuple of module identifiers forming a directed cycle.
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
    """Raised when polymorphic type inference, unification, or binding lookup fails.

    Args:
        message: Diagnostic description of the error.
        module_id: Module identifier where the type error occurred.
        binding_name: Binding name associated with the error.
    """

    module_id: str
    binding_name: str


@data_type
@dataclass
class TypeCheckError(TypeLinkError):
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
        checked_modules: Tuple of module identifiers re-checked during this pass.
        skipped_modules: Tuple of module identifiers skipped via early cutoff or clean state.
        total_bindings: Total number of exported bindings across all certified modules.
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

    @test_only
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        """Return a canonical digest string of module_id's most recent certified exported signature."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:05:30Z
# LAST_CHANGED: 2026-11-22T18:05:30Z
# CHANGES:
# - [2026-11-22T18:05:30Z] [kind:behavior] [Lines: NEW] Delta: Updated +12 (TypeLinkError.__str__, TypeLinker.register_module, TypeLinker.update_module, TypeLinker.remove_module)
# COVERAGE_AUDIT: 2026-11-22T18:05:30Z
# QA_AUDIT: 2026-11-22T18:05:30Z
# TEST_REQ_AUDIT: 2026-11-22T18:05:30Z
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""In-memory incremental polymorphic type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any, Collection, NoReturn, Optional, Sequence

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import InTier, SystemTier, singleton

from . import type_link
from .type_link import (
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
    ModuleDependencyCycleError,
    ModuleDef,
    Record,
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitConstraint,
    TraitMethodCall,
        TraitDef,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)

_MAX_CONSTRAINT_DEPTH = 32
_FRESH_SERIAL = itertools.count()


def _fresh_name(prefix: str) -> str:
    return f"{prefix}{next(_FRESH_SERIAL)}"


def _resolve(term: TypeTerm, subst: dict[str, TypeTerm]) -> TypeTerm:
    while isinstance(term, TVar) and term.name in subst:
        term = subst[term.name]
    return term


def _apply_subst(term: TypeTerm, subst: dict[str, TypeTerm]) -> TypeTerm:
    if isinstance(term, TVar):
        if term.name in subst:
            return _apply_subst(subst[term.name], subst)
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_apply_subst(arg, subst) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_apply_subst(term.param, subst), _apply_subst(term.ret, subst))
    if isinstance(term, TRecord):
        return TRecord(tuple((name, _apply_subst(field_type, subst)) for name, field_type in term.fields))
    if isinstance(term, TProj):
        return TProj(_apply_subst(term.target, subst), term.trait_name, term.assoc_name)
    raise AssertionError("unexpected type term")


def _apply_constraint(constraint: TraitConstraint, subst: dict[str, TypeTerm]) -> TraitConstraint:
    return TraitConstraint(constraint.trait_name, _apply_subst(constraint.target, subst))


def _free_vars(term: TypeTerm) -> list[str]:
    order: list[str] = []
    seen: set[str] = set()

    def visit(current: TypeTerm) -> None:
        if isinstance(current, TVar):
            if current.name not in seen:
                seen.add(current.name)
                order.append(current.name)
        elif isinstance(current, TCon):
            for arg in current.args:
                visit(arg)
        elif isinstance(current, TFun):
            visit(current.param)
            visit(current.ret)
        elif isinstance(current, TRecord):
            for _, field_type in current.fields:
                visit(field_type)
        elif isinstance(current, TProj):
            visit(current.target)

    visit(term)
    return order


def _free_var_set(term: TypeTerm) -> set[str]:
    return set(_free_vars(term))


def _rename_vars(term: TypeTerm, mapping: dict[str, TypeTerm]) -> TypeTerm:
    if isinstance(term, TVar):
        return mapping.get(term.name, term)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_rename_vars(arg, mapping) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_rename_vars(term.param, mapping), _rename_vars(term.ret, mapping))
    if isinstance(term, TRecord):
        return TRecord(tuple((name, _rename_vars(field_type, mapping)) for name, field_type in term.fields))
    if isinstance(term, TProj):
        return TProj(_rename_vars(term.target, mapping), term.trait_name, term.assoc_name)
    raise AssertionError("unexpected type term")


def _freshen(term: TypeTerm, mapping: dict[str, TypeTerm]) -> TypeTerm:
    if isinstance(term, TVar):
        if term.name not in mapping:
            mapping[term.name] = TVar(_fresh_name("_h"))
        return mapping[term.name]
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_freshen(arg, mapping) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_freshen(term.param, mapping), _freshen(term.ret, mapping))
    if isinstance(term, TRecord):
        return TRecord(tuple((name, _freshen(field_type, mapping)) for name, field_type in term.fields))
    if isinstance(term, TProj):
        return TProj(_freshen(term.target, mapping), term.trait_name, term.assoc_name)
    raise AssertionError("unexpected type term")


def _canonical_type(term: TypeTerm) -> TypeTerm:
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_canonical_type(arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_canonical_type(term.param), _canonical_type(term.ret))
    if isinstance(term, TRecord):
        fields = tuple(sorted(((name, _canonical_type(field_type)) for name, field_type in term.fields), key=lambda pair: pair[0]))
        return TRecord(fields)
    if isinstance(term, TProj):
        return TProj(_canonical_type(term.target), term.trait_name, term.assoc_name)
    raise AssertionError("unexpected type term")


def _type_key(term: TypeTerm) -> str:
    if isinstance(term, TVar):
        return term.name
    if isinstance(term, TCon):
        return f"{term.name}(" + ",".join(_type_key(arg) for arg in term.args) + ")"
    if isinstance(term, TFun):
        return f"({_type_key(term.param)}->{_type_key(term.ret)})"
    if isinstance(term, TRecord):
        fields = sorted(term.fields, key=lambda pair: pair[0])
        return "{" + ",".join(f"{name}:{_type_key(field_type)}" for name, field_type in fields) + "}"
    if isinstance(term, TProj):
        return f"<{_type_key(term.target)}|{term.trait_name}::{term.assoc_name}>"
    raise AssertionError("unexpected type term")


def _types_equal(left: TypeTerm, right: TypeTerm) -> bool:
    return _canonical_type(left) == _canonical_type(right)


def _duplicate_field_name(term: TypeTerm) -> Optional[str]:
    if isinstance(term, TRecord):
        seen: set[str] = set()
        for name, field_type in term.fields:
            if name in seen:
                return name
            seen.add(name)
            nested = _duplicate_field_name(field_type)
            if nested is not None:
                return nested
    elif isinstance(term, TCon):
        for arg in term.args:
            nested = _duplicate_field_name(arg)
            if nested is not None:
                return nested
    elif isinstance(term, TFun):
        nested = _duplicate_field_name(term.param)
        if nested is not None:
            return nested
        return _duplicate_field_name(term.ret)
    elif isinstance(term, TProj):
        return _duplicate_field_name(term.target)
    return None


def _unify(left: TypeTerm, right: TypeTerm, subst: dict[str, TypeTerm]) -> bool:
    left = _resolve(left, subst)
    right = _resolve(right, subst)
    if isinstance(left, TVar) and isinstance(right, TVar) and left.name == right.name:
        return True
    if isinstance(left, TVar):
        if left.name in _free_var_set(right):
            return False
        subst[left.name] = right
        return True
    if isinstance(right, TVar):
        if right.name in _free_var_set(left):
            return False
        subst[right.name] = left
        return True
    if isinstance(left, TCon) and isinstance(right, TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            return False
        return all(_unify(left_arg, right_arg, subst) for left_arg, right_arg in zip(left.args, right.args))
    if isinstance(left, TFun) and isinstance(right, TFun):
        return _unify(left.param, right.param, subst) and _unify(left.ret, right.ret, subst)
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        left_fields = sorted(left.fields, key=lambda pair: pair[0])
        right_fields = sorted(right.fields, key=lambda pair: pair[0])
        if len(left_fields) != len(right_fields):
            return False
        if any(left_name != right_name for (left_name, _), (right_name, _) in zip(left_fields, right_fields)):
            return False
        return all(_unify(left_type, right_type, subst) for (_, left_type), (_, right_type) in zip(left_fields, right_fields))
    if isinstance(left, TProj) and isinstance(right, TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            return False
        return _unify(left.target, right.target, subst)
    return False


def _constraint_key(constraint: TraitConstraint) -> tuple[str, str]:
    return (constraint.trait_name, _type_key(_canonical_type(constraint.target)))


def _canonical_trait(trait: TraitDef) -> tuple[Any, ...]:
    methods = tuple(
        (method.name, tuple(_canonical_type(param) for param in method.params), _canonical_type(method.ret))
        for method in trait.methods
    )
    return (trait.name, trait.type_param, tuple(trait.supertraits), methods, tuple(trait.assoc_types))


def _canonical_impl(impl: type_link.TraitImpl) -> tuple[Any, ...]:
    bounds = tuple((bound.trait_name, _canonical_type(bound.target)) for bound in impl.bounds)
    assoc = tuple((name, _canonical_type(term)) for name, term in impl.assoc_bindings)
    return (impl.trait_name, _canonical_type(impl.head), bounds, assoc)


def _alpha_term(term: TypeTerm) -> TypeTerm:
    order = _free_vars(term)
    mapping: dict[str, TypeTerm] = {name: TVar(f"t{index}") for index, name in enumerate(order)}
    return _rename_vars(_canonical_type(term), mapping)


def _canonical_scheme(scheme: Scheme) -> Scheme:
    body = _canonical_type(scheme.body)
    constraints = [TraitConstraint(constraint.trait_name, _canonical_type(constraint.target)) for constraint in scheme.constraints]
    order: list[str] = []
    seen: set[str] = set()

    def collect(term: TypeTerm) -> None:
        for name in _free_vars(term):
            if name not in seen:
                seen.add(name)
                order.append(name)

    collect(body)
    for constraint in constraints:
        collect(constraint.target)
    quantified = set(scheme.quantified)
    mapping: dict[str, TypeTerm] = {}
    quant_index = 0
    for name in order:
        if name in quantified:
            mapping[name] = TVar(f"t{quant_index}")
            quant_index += 1
    renamed_body = _rename_vars(body, mapping)
    renamed_constraints: dict[tuple[str, str], TraitConstraint] = {}
    for constraint in constraints:
        renamed = TraitConstraint(constraint.trait_name, _rename_vars(constraint.target, mapping))
        renamed_constraints[_constraint_key(renamed)] = renamed
    ordered_constraints = tuple(renamed_constraints[key] for key in sorted(renamed_constraints))
    return Scheme(tuple(f"t{index}" for index in range(quant_index)), renamed_body, ordered_constraints)


def _supertrait_closure(trait_name: str, traits: dict[str, TraitDef]) -> list[str]:
    order: list[str] = []
    seen: set[str] = set()

    def visit(name: str) -> None:
        trait = traits[name]
        for supertrait in trait.supertraits:
            if supertrait in seen:
                continue
            seen.add(supertrait)
            order.append(supertrait)
            visit(supertrait)

    visit(trait_name)
    return order


def _find_supertrait_cycle(traits: dict[str, TraitDef]) -> Optional[tuple[str, ...]]:
    color: dict[str, int] = {}
    parent: dict[str, str] = {}

    def visit(name: str) -> Optional[tuple[str, ...]]:
        color[name] = 1
        trait = traits[name]
        for supertrait in trait.supertraits:
            if color.get(supertrait) == 1:
                path = [supertrait]
                current = name
                while current != supertrait:
                    path.append(current)
                    current = parent.get(current, supertrait)
                path.reverse()
                return tuple(path)
            if color.get(supertrait, 0) == 0:
                parent[supertrait] = name
                found = visit(supertrait)
                if found is not None:
                    return found
        color[name] = 2
        return None

    for name in sorted(traits):
        if color.get(name, 0) == 0:
            found = visit(name)
            if found is not None:
                return found
    return None


def _is_syntactic_value(expr: Expr) -> bool:
    if isinstance(expr, (Var, Lit, Lam)):
        return True
    if isinstance(expr, Record):
        return all(_is_syntactic_value(value) for _, value in expr.fields)
    if isinstance(expr, Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_unqualified_vars(expr: Expr, bound: frozenset[str]) -> list[str]:
    order: list[str] = []
    seen: set[str] = set()

    def visit(current: Expr, scope: frozenset[str]) -> None:
        if isinstance(current, Var):
            name = current.name
            if "." not in name and name not in scope and name not in seen:
                seen.add(name)
                order.append(name)
        elif isinstance(current, Lit):
            return
        elif isinstance(current, Lam):
            visit(current.body, scope | {current.param})
        elif isinstance(current, App):
            visit(current.func, scope)
            visit(current.arg, scope)
        elif isinstance(current, Let):
            visit(current.value, scope)
            visit(current.body, scope | {current.name})
        elif isinstance(current, Record):
            for _, value in current.fields:
                visit(value, scope)
        elif isinstance(current, FieldAccess):
            visit(current.target, scope)
        elif isinstance(current, TraitMethodCall):
            visit(current.receiver, scope)
            for arg in current.args:
                visit(arg, scope)

    visit(expr, bound)
    return order


def _binding_groups(bindings: Sequence[BindingDef]) -> list[list[BindingDef]]:
    by_name = {binding.name: binding for binding in bindings}
    declaration_order = [binding.name for binding in bindings]
    declaration_index = {name: index for index, name in enumerate(declaration_order)}
    edges: dict[str, list[str]] = {name: [] for name in declaration_order}
    for binding in bindings:
        for free_name in _free_unqualified_vars(binding.expr, frozenset()):
            if free_name in by_name and free_name not in edges[binding.name]:
                edges[binding.name].append(free_name)
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []
    counter = [0]

    def strong_connect(node: str) -> None:
        index[node] = counter[0]
        low[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for successor in edges[node]:
            if successor not in index:
                strong_connect(successor)
                low[node] = min(low[node], low[successor])
            elif successor in on_stack:
                low[node] = min(low[node], index[successor])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break
            components.append(component)

    for name in declaration_order:
        if name not in index:
            strong_connect(name)
    groups: list[list[BindingDef]] = []
    for component in components:
        ordered = sorted(component, key=lambda name: declaration_index[name])
        groups.append([by_name[name] for name in ordered])
    return groups


@dataclass
class _ModuleState:
    definition: ModuleDef
    checked: bool = False
    recheck_count: int = 0
    self_dirty: bool = True
    snapshot: Optional[Any] = None
    schemes: dict[str, Scheme] = field(default_factory=dict)
    import_snapshots: dict[str, Any] = field(default_factory=dict)
    trait_closure_digest: Optional[str] = None

    def clone(self) -> _ModuleState:
        return _ModuleState(
            definition=self.definition,
            checked=self.checked,
            recheck_count=self.recheck_count,
            self_dirty=self.self_dirty,
            snapshot=self.snapshot,
            schemes=dict(self.schemes),
            import_snapshots=dict(self.import_snapshots),
            trait_closure_digest=self.trait_closure_digest,
        )


def _find_import_cycle(definitions: dict[str, ModuleDef]) -> Optional[tuple[str, ...]]:
    color: dict[str, int] = {}
    parent: dict[str, str] = {}

    def visit(name: str) -> Optional[tuple[str, ...]]:
        color[name] = 1
        for imported in definitions[name].imports:
            if color.get(imported) == 1:
                path = [imported]
                current = name
                while current != imported:
                    path.append(current)
                    current = parent.get(current, imported)
                path.reverse()
                return tuple(path)
            if color.get(imported, 0) == 0:
                parent[imported] = name
                found = visit(imported)
                if found is not None:
                    return found
        color[name] = 2
        return None

    for name in sorted(definitions):
        if color.get(name, 0) == 0:
            found = visit(name)
            if found is not None:
                return found
    return None


def _topological_order(modules: dict[str, _ModuleState]) -> list[str]:
    dependencies: dict[str, list[str]] = {}
    dependents: dict[str, list[str]] = {name: [] for name in modules}
    indegree: dict[str, int] = {}
    for name, state in modules.items():
        unique = list(dict.fromkeys(state.definition.imports))
        dependencies[name] = [imported for imported in unique if imported in modules]
        indegree[name] = len(dependencies[name])
        for imported in dependencies[name]:
            dependents[imported].append(name)
    ready = sorted(name for name, degree in indegree.items() if degree == 0)
    order: list[str] = []
    while ready:
        current = ready.pop(0)
        order.append(current)
        for dependent in sorted(dependents[current]):
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                ready.append(dependent)
                ready.sort()
    return order


def _visible_impls(modules: dict[str, _ModuleState], module_id: str) -> list[type_link.TraitImpl]:
    result: list[type_link.TraitImpl] = []
    seen: set[str] = set()
    queue = [module_id]
    while queue:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        definition = modules[current].definition
        result.extend(definition.impls)
        queue.extend(definition.imports)
    return result


def _visible_traits(modules: dict[str, _ModuleState], module_id: str) -> dict[str, TraitDef]:
    definition = modules[module_id].definition
    traits: dict[str, TraitDef] = {}
    for trait in definition.traits:
        traits.setdefault(trait.name, trait)
    for imported in definition.imports:
        for trait in modules[imported].definition.traits:
            traits.setdefault(trait.name, trait)
    return traits


def _visible_type_decls(modules: dict[str, _ModuleState], module_id: str) -> set[str]:
    definition = modules[module_id].definition
    declarations = set(definition.type_decls)
    for imported in definition.imports:
        declarations.update(modules[imported].definition.type_decls)
    return declarations


def _export_signature(module: ModuleDef, schemes: dict[str, Scheme]) -> Any:
    bindings = tuple(sorted(((name, scheme) for name, scheme in schemes.items()), key=lambda pair: pair[0]))
    traits = tuple(_canonical_trait(trait) for trait in module.traits)
    impls = tuple((impl.trait_name, _alpha_term(impl.head)) for impl in module.impls)
    return (bindings, tuple(module.type_decls), traits, impls)


def _module_trait_signature(module: ModuleDef) -> Any:
    traits = tuple(_canonical_trait(trait) for trait in module.traits)
    impls = tuple(_canonical_impl(impl) for impl in module.impls)
    return (traits, impls)


def _closure_trait_digest(modules: dict[str, _ModuleState], module_id: str) -> str:
    seen: set[str] = set()
    parts: list[tuple[str, str]] = []
    queue = [module_id]
    while queue:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        definition = modules[current].definition
        parts.append((current, repr(_module_trait_signature(definition))))
        queue.extend(definition.imports)
    parts.sort()
    return repr(parts)


class _ModuleChecker:
    def __init__(
        self,
        modules: dict[str, _ModuleState],
        module: ModuleDef,
        traits: dict[str, TraitDef],
        impls: list[type_link.TraitImpl],
        type_decls: set[str],
    ) -> None:
        self._modules = modules
        self._module = module
        self._traits = traits
        self._impls = impls
        self._type_decls = type_decls
        self._subst: dict[str, TypeTerm] = {}
        self._constraints: list[TraitConstraint] = []
        self._scopes: list[dict[str, Scheme]] = []
        self._module_schemes: dict[str, Scheme] = {}
        self._canonical_schemes: dict[str, Scheme] = {}
        self._current_binding = ""

    @property
    def module_id(self) -> str:
        return self._module.module_id

    def run(self) -> dict[str, Scheme]:
        self._check_coherence()
        for group in _binding_groups(self._module.bindings):
            self._check_group(group)
        return dict(self._canonical_schemes)

    def _fresh(self, prefix: str = "_v") -> TVar:
        return TVar(_fresh_name(prefix))

    def _apply(self, term: TypeTerm) -> TypeTerm:
        return _apply_subst(term, self._subst)

    def _raise_type(self, message: str) -> NoReturn:
        raise TypeCheckError(message, self.module_id, self._current_binding)

    def _raise_trait(self, message: str, trait_name: str) -> NoReturn:
        raise TypeCheckError(message, self.module_id, trait_name)

    def _unify_or_fail(self, left: TypeTerm, right: TypeTerm) -> None:
        if not _unify(left, right, self._subst):
            self._raise_type("type unification failed")

    def _import_scheme(self, imported: str, binding_name: str) -> Optional[Scheme]:
        return self._modules[imported].schemes.get(binding_name)

    def _lookup(self, name: str) -> TypeTerm:
        if "." in name:
            imported, _, binding_name = name.partition(".")
            if imported in self._module.imports:
                scheme = self._import_scheme(imported, binding_name)
                if scheme is not None:
                    return self._instantiate(scheme)
            self._raise_type(f"unresolved qualified binding {name}")
        for scope in reversed(self._scopes):
            if name in scope:
                return self._instantiate(scope[name])
        if name in self._module_schemes:
            return self._instantiate(self._module_schemes[name])
        for imported in dict.fromkeys(self._module.imports):
            scheme = self._import_scheme(imported, name)
            if scheme is not None:
                return self._instantiate(scheme)
        self._raise_type(f"unresolved binding {name}")

    def _instantiate(self, scheme: Scheme) -> TypeTerm:
        mapping: dict[str, TypeTerm] = {name: self._fresh("_i") for name in scheme.quantified}
        for constraint in scheme.constraints:
            self._constraints.append(_apply_constraint(constraint, mapping))
        return _apply_subst(scheme.body, mapping)

    def _env_free_vars(self, excluded: set[str]) -> set[str]:
        variables: set[str] = set()
        schemes: list[Scheme] = []
        for scope in self._scopes:
            schemes.extend(scope.values())
        for name, scheme in self._module_schemes.items():
            if name not in excluded:
                schemes.append(scheme)
        for imported in dict.fromkeys(self._module.imports):
            state = self._modules.get(imported)
            if state is not None and state.checked:
                schemes.extend(state.schemes.values())
        for scheme in schemes:
            quantified = set(scheme.quantified)
            variables.update(variable for variable in _free_vars(scheme.body) if variable not in quantified)
        return variables

    def _infer(self, expr: Expr) -> TypeTerm:
        if isinstance(expr, Var):
            return self._lookup(expr.name)
        if isinstance(expr, Lit):
            return TCon(expr.kind)
        if isinstance(expr, Lam):
            parameter_type = self._fresh()
            self._scopes.append({expr.param: Scheme((), parameter_type)})
            body_type = self._infer(expr.body)
            self._scopes.pop()
            return TFun(parameter_type, body_type)
        if isinstance(expr, App):
            function_type = self._infer(expr.func)
            argument_type = self._infer(expr.arg)
            result_type = self._fresh()
            self._unify_or_fail(function_type, TFun(argument_type, result_type))
            return self._reduce_projection(self._apply(result_type))
        if isinstance(expr, Let):
            mark = len(self._constraints)
            value_type = self._infer(expr.value)
            value_constraints = self._constraints[mark:]
            del self._constraints[mark:]
            scheme, leftover = self._generalize_local(expr.value, value_type, value_constraints)
            self._constraints.extend(leftover)
            self._scopes.append({expr.name: scheme})
            body_type = self._infer(expr.body)
            self._scopes.pop()
            return body_type
        if isinstance(expr, Record):
            names: set[str] = set()
            fields: list[tuple[str, TypeTerm]] = []
            for name, value in expr.fields:
                if name in names:
                    self._raise_type(f"duplicate record field {name}")
                names.add(name)
                fields.append((name, self._infer(value)))
            return TRecord(tuple(fields))
        if isinstance(expr, FieldAccess):
            target_type = self._infer(expr.target)
            resolved = self._apply(target_type)
            if isinstance(resolved, TRecord):
                for name, field_type in resolved.fields:
                    if name == expr.field_name:
                        return field_type
                self._raise_type(f"missing record field {expr.field_name}")
            field_type = self._fresh()
            self._unify_or_fail(target_type, TRecord(((expr.field_name, field_type),)))
            return field_type
        if isinstance(expr, TraitMethodCall):
            return self._infer_trait_call(expr)
        raise AssertionError("unexpected expression")

    def _infer_trait_call(self, expr: TraitMethodCall) -> TypeTerm:
        trait = self._traits.get(expr.trait_name)
        if trait is None:
            self._raise_trait(f"unknown trait {expr.trait_name}", expr.trait_name)
        found = self._find_method(trait, expr.method_name)
        if found is None:
            self._raise_trait(f"unknown trait method {expr.method_name}", expr.trait_name)
        owner, method = found
        receiver_type = self._infer(expr.receiver)
        parameter_types, return_type = self._instantiate_method(owner, method, receiver_type)
        for argument, parameter_type in zip(expr.args, parameter_types):
            argument_type = self._infer(argument)
            self._unify_or_fail(argument_type, parameter_type)
        self._constraints.append(TraitConstraint(expr.trait_name, receiver_type))
        return self._reduce_projection(return_type)

    def _find_method(self, trait: TraitDef, method_name: str) -> Optional[tuple[TraitDef, MethodSig]]:
        for method in trait.methods:
            if method.name == method_name:
                return (trait, method)
        for supertrait_name in trait.supertraits:
            found = self._find_method(self._traits[supertrait_name], method_name)
            if found is not None:
                return found
        return None

    def _instantiate_method(self, trait: TraitDef, method: MethodSig, receiver_type: TypeTerm) -> tuple[list[TypeTerm], TypeTerm]:
        mapping: dict[str, TypeTerm] = {}
        for name in _free_vars(method.ret):
            if name != trait.type_param and name not in mapping:
                mapping[name] = self._fresh("_m")
        for parameter in method.params:
            for name in _free_vars(parameter):
                if name != trait.type_param and name not in mapping:
                    mapping[name] = self._fresh("_m")
        mapping[trait.type_param] = receiver_type
        parameters = [_apply_subst(parameter, mapping) for parameter in method.params]
        return (parameters, _apply_subst(method.ret, mapping))

    def _match_impl(self, impl: type_link.TraitImpl, target: TypeTerm) -> Optional[tuple[dict[str, TypeTerm], list[tuple[str, TypeTerm]], list[TraitConstraint]]]:
        remap: dict[str, TypeTerm] = {}
        fresh_head = _freshen(impl.head, remap)
        mapping: dict[str, TypeTerm] = {}
        if not _unify(fresh_head, target, mapping):
            return None
        assoc = [(name, _apply_subst(_freshen(term, remap), mapping)) for name, term in impl.assoc_bindings]
        bounds = [TraitConstraint(bound.trait_name, _apply_subst(_freshen(bound.target, remap), mapping)) for bound in impl.bounds]
        return (mapping, assoc, bounds)

    def _matching_impls(self, trait_name: str, target: TypeTerm) -> list[tuple[type_link.TraitImpl, dict[str, TypeTerm], list[tuple[str, TypeTerm]], list[TraitConstraint]]]:
        matches: list[tuple[type_link.TraitImpl, dict[str, TypeTerm], list[tuple[str, TypeTerm]], list[TraitConstraint]]] = []
        for impl in self._impls:
            if impl.trait_name != trait_name:
                continue
            matched = self._match_impl(impl, target)
            if matched is not None:
                mapping, assoc, bounds = matched
                matches.append((impl, mapping, assoc, bounds))
        return matches

    def _unique_matching_impl(self, trait_name: str, target: TypeTerm) -> tuple[dict[str, TypeTerm], list[tuple[str, TypeTerm]], list[TraitConstraint]]:
        matches = self._matching_impls(trait_name, target)
        if len(matches) != 1:
            self._raise_trait(f"no unique implementation for trait {trait_name}", trait_name)
        return (matches[0][1], matches[0][2], matches[0][3])

    def _reduce_projection(self, term: TypeTerm, seen: Optional[set[str]] = None) -> TypeTerm:
        if seen is None:
            seen = set()
        if isinstance(term, TVar):
            return term
        if isinstance(term, TCon):
            return TCon(term.name, tuple(self._reduce_projection(arg, seen) for arg in term.args))
        if isinstance(term, TFun):
            return TFun(self._reduce_projection(term.param, seen), self._reduce_projection(term.ret, seen))
        if isinstance(term, TRecord):
            return TRecord(tuple((name, self._reduce_projection(field_type, seen)) for name, field_type in term.fields))
        if isinstance(term, TProj):
            target = self._reduce_projection(term.target, seen)
            projection = TProj(target, term.trait_name, term.assoc_name)
            if isinstance(target, TVar):
                return projection
            key = _type_key(projection)
            if key in seen:
                return projection
            seen.add(key)
            mapping, assoc, _ = self._unique_matching_impl(term.trait_name, target)
            for name, assoc_term in assoc:
                if name == term.assoc_name:
                    return self._reduce_projection(_apply_subst(assoc_term, mapping), seen)
            return projection
        raise AssertionError("unexpected type term")

    def _discharge(self, trait_name: str, target: TypeTerm, depth: int, seen: set[tuple[str, str]]) -> None:
        if depth > _MAX_CONSTRAINT_DEPTH:
            self._raise_trait(f"constraint discharge for trait {trait_name} exceeded depth", trait_name)
        target = self._reduce_projection(target)
        key = (trait_name, _type_key(target))
        if key in seen:
            self._raise_trait(f"cyclic constraint discharge for trait {trait_name}", trait_name)
        mapping, _, bounds = self._unique_matching_impl(trait_name, target)
        next_seen = set(seen)
        next_seen.add(key)
        for bound in bounds:
            bound_target = _apply_subst(bound.target, mapping)
            if isinstance(bound_target, TVar):
                continue
            self._discharge(bound.trait_name, bound_target, depth + 1, next_seen)

    def _drop_subsumed(self, constraints: Sequence[TraitConstraint]) -> list[TraitConstraint]:
        unique: list[TraitConstraint] = []
        keys: set[tuple[str, str]] = set()
        for constraint in constraints:
            key = _constraint_key(constraint)
            if key in keys:
                continue
            keys.add(key)
            unique.append(constraint)
        result: list[TraitConstraint] = []
        for constraint in unique:
            subsumed = False
            for other in unique:
                if other is constraint:
                    continue
                if other.trait_name == constraint.trait_name:
                    continue
                if not _types_equal(other.target, constraint.target):
                    continue
                if constraint.trait_name in _supertrait_closure(other.trait_name, self._traits):
                    subsumed = True
                    break
            if not subsumed:
                result.append(constraint)
        return result

    def _generalize_local(self, value: Expr, value_type: TypeTerm, constraints: Sequence[TraitConstraint]) -> tuple[Scheme, list[TraitConstraint]]:
        body = self._apply(value_type)
        resolved_constraints: list[TraitConstraint] = []
        for constraint in constraints:
            target = self._reduce_projection(self._apply(constraint.target))
            resolved_constraints.append(TraitConstraint(constraint.trait_name, target))
        env_variables = self._env_free_vars(set())
        body_variables = set(_free_vars(body))
        syntactic = _is_syntactic_value(value)
        residual: list[TraitConstraint] = []
        leftover: list[TraitConstraint] = []
        for constraint in resolved_constraints:
            variables = set(_free_vars(constraint.target))
            if not variables:
                self._discharge(constraint.trait_name, constraint.target, 1, set())
                continue
            if not syntactic or variables <= env_variables:
                leftover.append(constraint)
                continue
            residual.append(constraint)
        if not syntactic:
            return (Scheme((), body, ()), leftover)
        quantified = tuple(variable for variable in _free_vars(body) if variable not in env_variables)
        quantified_set = set(quantified)
        scheme_constraints = tuple(constraint for constraint in self._drop_subsumed(residual) if set(_free_vars(constraint.target)) <= quantified_set)
        return (Scheme(quantified, body, scheme_constraints), leftover)

    def _check_group(self, group: Sequence[BindingDef]) -> None:
        monomorphic: dict[str, TVar] = {binding.name: self._fresh("_g") for binding in group}
        for name, variable in monomorphic.items():
            self._module_schemes[name] = Scheme((), variable)
        mark = len(self._constraints)
        types: list[TypeTerm] = []
        for binding in group:
            self._current_binding = binding.name
            value_type = self._infer(binding.expr)
            self._unify_or_fail(value_type, monomorphic[binding.name])
            types.append(monomorphic[binding.name])
        constraints = self._constraints[mark:]
        del self._constraints[mark:]
        resolved_types = [self._apply(term) for term in types]
        group_variables: set[str] = set()
        for resolved in resolved_types:
            group_variables.update(_free_vars(resolved))
        resolved_constraints: list[TraitConstraint] = []
        for constraint in constraints:
            target = self._reduce_projection(self._apply(constraint.target))
            resolved_constraints.append(TraitConstraint(constraint.trait_name, target))
        residual: list[TraitConstraint] = []
        for constraint in resolved_constraints:
            variables = set(_free_vars(constraint.target))
            if not variables:
                self._discharge(constraint.trait_name, constraint.target, 1, set())
                continue
            if not variables <= group_variables:
                self._raise_trait(f"ambiguous constraint for trait {constraint.trait_name}", constraint.trait_name)
            residual.append(constraint)
        reduced = self._drop_subsumed(residual)
        for binding, resolved in zip(group, resolved_types):
            self._current_binding = binding.name
            syntactic = _is_syntactic_value(binding.expr)
            own_variables = _free_vars(resolved)
            if not syntactic and own_variables:
                self._raise_type("expansive top-level binding retains free type variables")
            quantified = tuple(own_variables) if syntactic else ()
            quantified_set = set(quantified)
            scheme_constraints = tuple(
                constraint for constraint in reduced if set(_free_vars(constraint.target)) <= quantified_set
            )
            scheme = Scheme(quantified, resolved, scheme_constraints)
            self._module_schemes[binding.name] = scheme
            self._canonical_schemes[binding.name] = _canonical_scheme(scheme)

    def _check_coherence(self) -> None:
        local_trait_names = {trait.name for trait in self._module.traits}
        local_type_names = set(self._module.type_decls)
        for trait in self._traits.values():
            for supertrait_name in trait.supertraits:
                if supertrait_name not in self._traits:
                    self._raise_trait(f"unknown supertrait {supertrait_name}", trait.name)
        for trait in self._module.traits:
            method_names: set[str] = set()
            for method in trait.methods:
                if method.name in method_names:
                    self._raise_trait(f"duplicate trait method {method.name}", trait.name)
                method_names.add(method.name)
                for parameter in method.params:
                    if _duplicate_field_name(parameter) is not None:
                        self._raise_trait("duplicate record field in trait method signature", trait.name)
                if _duplicate_field_name(method.ret) is not None:
                    self._raise_trait("duplicate record field in trait method signature", trait.name)
            assoc_names: set[str] = set()
            for assoc_name in trait.assoc_types:
                if assoc_name in assoc_names:
                    self._raise_trait(f"duplicate associated type {assoc_name}", trait.name)
                assoc_names.add(assoc_name)
        cycle = _find_supertrait_cycle(self._traits)
        if cycle is not None:
            self._raise_trait("supertrait cycle detected", cycle[0])
        for impl in self._module.impls:
            trait = self._traits.get(impl.trait_name)
            if trait is None:
                self._raise_trait(f"unknown trait {impl.trait_name}", impl.trait_name)
            if _duplicate_field_name(impl.head) is not None:
                self._raise_trait("duplicate record field in implementation head", impl.trait_name)
            for bound in impl.bounds:
                if _duplicate_field_name(bound.target) is not None:
                    self._raise_trait("duplicate record field in implementation bound", impl.trait_name)
            for _, assoc_type in impl.assoc_bindings:
                if _duplicate_field_name(assoc_type) is not None:
                    self._raise_trait("duplicate record field in associated type binding", impl.trait_name)
            local_trait = impl.trait_name in local_trait_names
            local_head = isinstance(impl.head, TCon) and impl.head.name in local_type_names
            if not local_trait and not local_head:
                self._raise_trait(f"orphan implementation for trait {impl.trait_name}", impl.trait_name)
        for index, first in enumerate(self._impls):
            for second in self._impls[index + 1:]:
                if first.trait_name != second.trait_name:
                    continue
                if self._heads_overlap(first.head, second.head):
                    self._raise_trait(f"overlapping implementations for trait {first.trait_name}", first.trait_name)
        for impl in self._module.impls:
            self._check_impl_entailment(impl, self._traits[impl.trait_name])

    def _heads_overlap(self, left: TypeTerm, right: TypeTerm) -> bool:
        left_mapping: dict[str, TypeTerm] = {}
        right_mapping: dict[str, TypeTerm] = {}
        left_fresh = _freshen(left, left_mapping)
        right_fresh = _freshen(right, right_mapping)
        return _unify(left_fresh, right_fresh, {})

    def _freshened_unifies(self, head: TypeTerm, target: TypeTerm) -> bool:
        mapping: dict[str, TypeTerm] = {}
        fresh_head = _freshen(head, mapping)
        return _unify(fresh_head, target, {})

    def _check_impl_entailment(self, impl: type_link.TraitImpl, trait: TraitDef) -> None:
        for supertrait_name in _supertrait_closure(trait.name, self._traits):
            matches = [candidate for candidate in self._impls if candidate.trait_name == supertrait_name and self._freshened_unifies(candidate.head, impl.head)]
            if len(matches) != 1:
                self._raise_trait(f"missing unique implementation for supertrait {supertrait_name}", impl.trait_name)
            matched = self._match_impl(matches[0], impl.head)
            assert matched is not None
            mapping, _, bounds = matched
            for bound in bounds:
                bound_target = _apply_subst(bound.target, mapping)
                if not self._bounds_entail(impl.bounds, bound.trait_name, bound_target):
                    self._raise_trait(f"supertrait bound {bound.trait_name} is not entailed", impl.trait_name)

    def _bounds_entail(self, bounds: Sequence[TraitConstraint], trait_name: str, target: TypeTerm) -> bool:
        for bound in bounds:
            if not _types_equal(bound.target, target):
                continue
            if bound.trait_name == trait_name:
                return True
            if trait_name in _supertrait_closure(bound.trait_name, self._traits):
                return True
        return False


def _check_module(modules: dict[str, _ModuleState], state: _ModuleState) -> dict[str, Scheme]:
    definition = state.definition
    checker = _ModuleChecker(
        modules,
        definition,
        _visible_traits(modules, definition.module_id),
        _visible_impls(modules, definition.module_id),
        _visible_type_decls(modules, definition.module_id),
    )
    return checker.run()


def _can_skip(modules: dict[str, _ModuleState], module_id: str) -> bool:
    state = modules[module_id]
    if state.self_dirty or state.snapshot is None or state.trait_closure_digest is None:
        return False
    if _closure_trait_digest(modules, module_id) != state.trait_closure_digest:
        return False
    for imported in dict.fromkeys(state.definition.imports):
        imported_state = modules[imported]
        if state.import_snapshots.get(imported) != imported_state.snapshot:
            return False
    return True


def _run_check(modules: dict[str, _ModuleState]) -> WorkspaceReport:
    order = _topological_order(modules)
    checked: list[str] = []
    skipped: list[str] = []
    for module_id in order:
        state = modules[module_id]
        if state.checked:
            skipped.append(module_id)
            continue
        if _can_skip(modules, module_id):
            state.checked = True
            state.self_dirty = False
            skipped.append(module_id)
            continue
        state.recheck_count += 1
        schemes = _check_module(modules, state)
        state.schemes = schemes
        state.snapshot = _export_signature(state.definition, schemes)
        state.import_snapshots = {
            imported: modules[imported].snapshot for imported in dict.fromkeys(state.definition.imports)
        }
        state.trait_closure_digest = _closure_trait_digest(modules, module_id)
        state.checked = True
        state.self_dirty = False
        checked.append(module_id)
    total_bindings = sum(len(state.definition.bindings) for state in modules.values())
    return WorkspaceReport(tuple(checked), tuple(skipped), total_bindings)


@singleton
class TypeLinkerImpl(type_link.TypeLinker, InTier[SystemTier]):
    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, _ModuleState] = {}

    @override
    @operation
    def register_module(self, module: ModuleDef) -> None:
        if module.module_id in self._modules:
            raise DuplicateModuleError(f"module {module.module_id} is already registered", module.module_id)
        if module.module_id in module.imports:
            raise ModuleDependencyCycleError(f"module {module.module_id} imports itself", (module.module_id,))
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(f"module {module.module_id} imports unregistered module {imported}", module.module_id, imported)
        self._modules[module.module_id] = _ModuleState(module)

    @override
    @operation
    def update_module(self, module: ModuleDef) -> None:
        if module.module_id not in self._modules:
            raise UnknownModuleError(f"module {module.module_id} is not registered", module.module_id)
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(f"module {module.module_id} imports unregistered module {imported}", module.module_id, imported)
        definitions = {module_id: state.definition for module_id, state in self._modules.items()}
        definitions[module.module_id] = module
        cycle = _find_import_cycle(definitions)
        if cycle is not None:
            raise ModuleDependencyCycleError(f"importing {module.module_id} introduces a cycle", cycle)
        self._modules[module.module_id].definition = module
        _invalidate(self._modules, module.module_id)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        if module_id not in self._modules:
            raise UnknownModuleError(f"module {module_id} is not registered", module_id)
        for candidate_id, state in self._modules.items():
            if candidate_id != module_id and module_id in state.definition.imports:
                raise MissingImportError(f"module {module_id} is still imported by {candidate_id}", candidate_id, module_id)
        del self._modules[module_id]

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        staged = {module_id: state.clone() for module_id, state in self._modules.items()}
        for removed in removals:
            if removed not in staged:
                raise UnknownModuleError(f"module {removed} is not registered", removed)
            del staged[removed]
        for module in upserts:
            existing = staged.get(module.module_id)
            if existing is None:
                staged[module.module_id] = _ModuleState(module)
            else:
                existing.definition = module
                existing.checked = False
                existing.self_dirty = True
        for module_id, state in staged.items():
            for imported in state.definition.imports:
                if imported not in staged:
                    raise MissingImportError(f"module {module_id} imports unregistered module {imported}", module_id, imported)
        cycle = _find_import_cycle({module_id: state.definition for module_id, state in staged.items()})
        if cycle is not None:
            raise ModuleDependencyCycleError("batch introduces an import cycle", cycle)
        for module in upserts:
            _invalidate(staged, module.module_id)
        report = _run_check(staged)
        self._modules = staged
        return report

    @override
    @operation
    def check_workspace(self) -> WorkspaceReport:
        staged = {module_id: state.clone() for module_id, state in self._modules.items()}
        report = _run_check(staged)
        self._modules = staged
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        if module_id not in self._modules:
            raise UnknownModuleError(f"module {module_id} is not registered", module_id)
        state = self._modules[module_id]
        if not state.checked or binding_name not in state.schemes:
            raise TypeCheckError(f"binding {binding_name} is not available in module {module_id}", module_id, binding_name)
        return state.schemes[binding_name]

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> type_link.TraitImpl:
        if module_id not in self._modules:
            raise UnknownModuleError(f"module {module_id} is not registered", module_id)
        traits = _visible_traits(self._modules, module_id)
        if trait_name not in traits:
            raise TypeCheckError(f"trait {trait_name} is not visible in module {module_id}", module_id, trait_name)
        candidates: list[type_link.TraitImpl] = []
        for impl in _visible_impls(self._modules, module_id):
            if impl.trait_name != trait_name:
                continue
            fresh: dict[str, TypeTerm] = {}
            fresh_head = _freshen(impl.head, fresh)
            fresh_target_mapping: dict[str, TypeTerm] = {}
            fresh_target = _freshen(target_type, fresh_target_mapping)
            if _unify(fresh_head, fresh_target, {}):
                candidates.append(impl)
        if len(candidates) != 1:
            raise TypeCheckError(f"trait {trait_name} does not resolve to a unique implementation", module_id, trait_name)
        return candidates[0]

    @override
    @test_only
    @operation
    def module_ids(self) -> Collection[str]:
        return tuple(self._modules.keys())

    @override
    @test_only
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
        return self._modules[module_id].definition

    @override
    @test_only
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        state = self._modules.get(module_id)
        return state is not None and state.checked

    @override
    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        state = self._modules.get(module_id)
        if state is None:
            return 0
        return state.recheck_count

    @override
    @test_only
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        state = self._modules.get(module_id)
        if state is None or state.snapshot is None:
            return None
        return repr(state.snapshot)


def _invalidate(modules: dict[str, _ModuleState], module_id: str) -> None:
    state = modules[module_id]
    state.checked = False
    state.self_dirty = True
    seen = {module_id}
    queue = [module_id]
    while queue:
        current = queue.pop(0)
        for candidate_id, candidate in modules.items():
            if candidate_id in seen:
                continue
            if current in candidate.definition.imports:
                candidate.checked = False
                seen.add(candidate_id)
                queue.append(candidate_id)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:05:30Z
# LAST_CHANGED: 2026-11-22T18:05:30Z
# CHANGES:
# - [2026-11-22T18:05:30Z] [kind:behavior] [Lines: NEW] Delta: Updated +77 (_fresh_name, _resolve, _apply_subst, _apply_constraint)
# COVERAGE_AUDIT: 2026-11-22T18:05:30Z
# QA_AUDIT: 2026-11-22T18:05:30Z
# TEST_REQ_AUDIT: 2026-11-22T18:05:30Z
# --- END AUTOFAB METADATA ---

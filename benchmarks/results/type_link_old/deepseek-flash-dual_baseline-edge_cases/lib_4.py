# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261121_051614_deepseek-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-21T05:16:14.444056+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_baseline
# Harness: dsh
# Run Index: 4
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 713,067
#   Cached Inbound Tokens:   68,874,112
#   Outbound Tokens:         549,091
#   Total Tokens:            70,136,270
#   Financial Cost ($USD):   $0.6430
#   Wall Clock Duration:     2507.36s
#   Step Latencies (s):      [103.8, 793.4, 116.1, 924.9, 93.2, 84.8, 197.6, 84.5, 63.2, 164.3, 267.2, 224.5, 209.2, 113.0, 118.3, 23.3, 138.2, 42.0, 42.6, 81.2, 166.7, 170.1, 23.3, 22.6]
#   Role Execution Rounds:   cross_qa_a: 3, cross_qa_b: 3, dual_baseline_a: 4, dual_baseline_b: 4, dual_spec_qa_a: 4, dual_spec_qa_b: 4, edge_cases: 2 (Total: 24)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       190
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Incremental Hindley-Milner type checking and linking interfaces."""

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
# LAST_CLEANED: 2026-11-21T05:54:00Z
# LAST_CHANGED: 2026-11-21T05:54:00Z
# CHANGES:
# - [2026-11-21T05:54:00Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T05:54:00Z
# QA_AUDIT: 2026-11-21T05:54:00Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Incremental Hindley-Milner type checking and linking implementation."""

from __future__ import annotations

from typing import Any, Collection, Mapping, Optional, Sequence
from support.lib.lifecycle import singleton, system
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


class _TypeFailure(Exception):
    """Internal type inference failure carrying a diagnostic."""


class _UnificationError(_TypeFailure):
    """Internal structural unification failure."""


class _Fresh:
    """Monotonic fresh type-variable name generator."""

    def __init__(self) -> None:
        self._count = 0

    def var(self) -> TVar:
        name = f"_g{self._count}"
        self._count += 1
        return TVar(name)


class _ModuleState:
    """Mutable per-module registration and certification record."""

    def __init__(self, definition: ModuleDef) -> None:
        self.definition = definition
        self.checked = False
        self.recheck_count = 0
        self.snapshot: dict[str, Scheme] = {}
        self.digest: Optional[tuple[Any, ...]] = None
        self.updated = True

    def clone(self) -> "_ModuleState":
        cloned = _ModuleState(self.definition)
        cloned.checked = self.checked
        cloned.recheck_count = self.recheck_count
        cloned.snapshot = dict(self.snapshot)
        cloned.digest = self.digest
        cloned.updated = self.updated
        return cloned


def _free_vars(term: TypeTerm) -> set[str]:
    if isinstance(term, TVar):
        return {term.name}
    if isinstance(term, TCon):
        names: set[str] = set()
        for arg in term.args:
            names |= _free_vars(arg)
        return names
    if isinstance(term, TFun):
        return _free_vars(term.param) | _free_vars(term.ret)
    if isinstance(term, TRecord):
        names = set()
        for _, field_type in term.fields:
            names |= _free_vars(field_type)
        return names
    assert isinstance(term, TProj)
    return _free_vars(term.target)


def _canonical(term: TypeTerm) -> TypeTerm:
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_canonical(arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_canonical(term.param), _canonical(term.ret))
    if isinstance(term, TRecord):
        fields = sorted(
            ((name, _canonical(field_type)) for name, field_type in term.fields),
            key=lambda item: item[0],
        )
        return TRecord(tuple(fields))
    assert isinstance(term, TProj)
    return TProj(_canonical(term.target), term.trait_name, term.assoc_name)


def _substitute(term: TypeTerm, mapping: Mapping[str, TypeTerm]) -> TypeTerm:
    if isinstance(term, TVar):
        replacement = mapping.get(term.name)
        return term if replacement is None else replacement
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_substitute(arg, mapping) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_substitute(term.param, mapping), _substitute(term.ret, mapping))
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, _substitute(field_type, mapping)) for name, field_type in term.fields)
        )
    assert isinstance(term, TProj)
    return TProj(_substitute(term.target, mapping), term.trait_name, term.assoc_name)


def _apply(substitution: dict[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    if isinstance(term, TVar):
        bound = substitution.get(term.name)
        if bound is None:
            return term
        return _apply(substitution, bound)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_apply(substitution, arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_apply(substitution, term.param), _apply(substitution, term.ret))
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, _apply(substitution, field_type)) for name, field_type in term.fields)
        )
    assert isinstance(term, TProj)
    return TProj(_apply(substitution, term.target), term.trait_name, term.assoc_name)


def _occurs(name: str, term: TypeTerm) -> bool:
    return name in _free_vars(term)


def _bind(name: str, term: TypeTerm, substitution: dict[str, TypeTerm]) -> None:
    if _occurs(name, term):
        raise _UnificationError(f"occurs check failed for {name}")
    substitution[name] = term


def _unify(
    left: TypeTerm,
    right: TypeTerm,
    substitution: dict[str, TypeTerm],
) -> None:
    left = _apply(substitution, left)
    right = _apply(substitution, right)
    if left == right:
        return
    if isinstance(left, TVar):
        _bind(left.name, right, substitution)
        return
    if isinstance(right, TVar):
        _bind(right.name, left, substitution)
        return
    if isinstance(left, TCon) and isinstance(right, TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise _UnificationError("type constructors do not match")
        for left_arg, right_arg in zip(left.args, right.args):
            _unify(left_arg, right_arg, substitution)
        return
    if isinstance(left, TFun) and isinstance(right, TFun):
        _unify(left.param, right.param, substitution)
        _unify(left.ret, right.ret, substitution)
        return
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        left_fields = sorted(left.fields, key=lambda item: item[0])
        right_fields = sorted(right.fields, key=lambda item: item[0])
        if [name for name, _ in left_fields] != [name for name, _ in right_fields]:
            raise _UnificationError("record fields do not match")
        for (_, left_type), (_, right_type) in zip(left_fields, right_fields):
            _unify(left_type, right_type, substitution)
        return
    if isinstance(left, TProj) and isinstance(right, TProj):
        if (
            left.trait_name != right.trait_name
            or left.assoc_name != right.assoc_name
        ):
            raise _UnificationError("type projections do not match")
        _unify(left.target, right.target, substitution)
        return
    raise _UnificationError("type terms do not match")


def _freshen(term: TypeTerm, fresh: _Fresh) -> TypeTerm:
    mapping: dict[str, TypeTerm] = {}
    for name in sorted(_free_vars(term)):
        mapping[name] = fresh.var()
    return _substitute(term, mapping)


def _term_signature(term: TypeTerm) -> Any:
    if isinstance(term, TVar):
        return ("var", term.name)
    if isinstance(term, TCon):
        return ("con", term.name, tuple(_term_signature(arg) for arg in term.args))
    if isinstance(term, TFun):
        return ("fun", _term_signature(term.param), _term_signature(term.ret))
    if isinstance(term, TRecord):
        fields = sorted(term.fields, key=lambda item: item[0])
        return ("record", tuple((name, _term_signature(field_type)) for name, field_type in fields))
    assert isinstance(term, TProj)
    return (
        "proj",
        _term_signature(term.target),
        term.trait_name,
        term.assoc_name,
    )


def _constraint_signature(constraint: TraitConstraint) -> Any:
    return (constraint.trait_name, _term_signature(constraint.target))


def _scheme_signature(scheme: Scheme) -> Any:
    return (
        scheme.quantified,
        _term_signature(scheme.body),
        tuple(_constraint_signature(constraint) for constraint in scheme.constraints),
    )


def _trait_signature(trait: TraitDef) -> Any:
    methods = tuple(
        sorted(
            (
                method.name,
                tuple(_term_signature(_canonical(param)) for param in method.params),
                _term_signature(_canonical(method.ret)),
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


def _impl_signature(impl: TraitImpl) -> Any:
    bounds = tuple(
        sorted(
            (bound.trait_name, _term_signature(_canonical(bound.target)))
            for bound in impl.bounds
        )
    )
    bindings = tuple(
        sorted((name, _term_signature(_canonical(term))) for name, term in impl.assoc_bindings)
    )
    return (
        impl.trait_name,
        _term_signature(_canonical(impl.head)),
        bounds,
        bindings,
    )


def _module_digest(definition: ModuleDef, snapshot: dict[str, Scheme]) -> tuple[Any, ...]:
    bindings = tuple(sorted((name, _scheme_signature(scheme)) for name, scheme in snapshot.items()))
    declarations = tuple(sorted(definition.type_decls))
    traits = tuple(sorted(_trait_signature(trait) for trait in definition.traits))
    impls = tuple(sorted(_impl_signature(impl) for impl in definition.impls))
    return (("bindings", bindings), ("decls", declarations), ("traits", traits), ("impls", impls))


def _scheme_free_vars(scheme: Scheme) -> set[str]:
    names = _free_vars(scheme.body)
    for constraint in scheme.constraints:
        names |= _free_vars(constraint.target)
    return names - set(scheme.quantified)


def _normalize_scheme(
    body: TypeTerm,
    constraints: Sequence[TraitConstraint],
    quantified: set[str],
) -> Scheme:
    canonical_body = _canonical(body)
    canonical_constraints = sorted(
        {
            _constraint_signature(TraitConstraint(constraint.trait_name, _canonical(constraint.target))): TraitConstraint(
                constraint.trait_name, _canonical(constraint.target)
            )
            for constraint in constraints
        }.values(),
        key=_constraint_signature,
    )
    order: list[str] = []

    def visit(term: TypeTerm) -> None:
        if isinstance(term, TVar):
            if term.name in quantified and term.name not in order:
                order.append(term.name)
            return
        if isinstance(term, TCon):
            for arg in term.args:
                visit(arg)
            return
        if isinstance(term, TFun):
            visit(term.param)
            visit(term.ret)
            return
        if isinstance(term, TRecord):
            for _, field_type in sorted(term.fields, key=lambda item: item[0]):
                visit(field_type)
            return
        assert isinstance(term, TProj)
        visit(term.target)

    visit(canonical_body)
    for constraint in canonical_constraints:
        visit(constraint.target)
    mapping = {name: TVar(f"t{index}") for index, name in enumerate(order)}
    normalized_constraints = tuple(
        TraitConstraint(constraint.trait_name, _substitute(constraint.target, mapping))
        for constraint in canonical_constraints
    )
    return Scheme(
        tuple(f"t{index}" for index in range(len(order))),
        _substitute(canonical_body, mapping),
        normalized_constraints,
    )


def _instantiate(scheme: Scheme, fresh: _Fresh) -> tuple[TypeTerm, tuple[TraitConstraint, ...]]:
    mapping = {name: fresh.var() for name in scheme.quantified}
    body = _substitute(scheme.body, mapping)
    constraints = tuple(
        TraitConstraint(constraint.trait_name, _substitute(constraint.target, mapping))
        for constraint in scheme.constraints
    )
    return body, constraints


def _has_duplicate_fields(term: TypeTerm) -> bool:
    if isinstance(term, TVar):
        return False
    if isinstance(term, TCon):
        return any(_has_duplicate_fields(arg) for arg in term.args)
    if isinstance(term, TFun):
        return _has_duplicate_fields(term.param) or _has_duplicate_fields(term.ret)
    if isinstance(term, TRecord):
        names = [name for name, _ in term.fields]
        if len(names) != len(set(names)):
            return True
        return any(_has_duplicate_fields(field_type) for _, field_type in term.fields)
    assert isinstance(term, TProj)
    return _has_duplicate_fields(term.target)


def _is_value(expr: Expr) -> bool:
    return isinstance(expr, (Lam, Lit, Var))


def _depth_first_order(modules: dict[str, _ModuleState]) -> tuple[str, ...]:
    order: list[str] = []
    visited: set[str] = set()

    def visit(module_id: str) -> None:
        if module_id in visited:
            return
        visited.add(module_id)
        for imported in sorted(modules[module_id].definition.imports):
            visit(imported)
        order.append(module_id)

    for module_id in sorted(modules):
        visit(module_id)
    return tuple(order)


def _find_cycle(definitions: dict[str, ModuleDef]) -> Optional[tuple[str, ...]]:
    states: dict[str, int] = {}
    stack: list[str] = []

    def visit(module_id: str) -> Optional[tuple[str, ...]]:
        states[module_id] = 1
        stack.append(module_id)
        for imported in definitions[module_id].imports:
            if states.get(imported, 0) == 0:
                found = visit(imported)
                if found is not None:
                    return found
            elif states[imported] == 1:
                start = stack.index(imported)
                return tuple(stack[start:]) + (imported,)
        stack.pop()
        states[module_id] = 2
        return None

    for module_id in sorted(definitions):
        if states.get(module_id, 0) == 0:
            found = visit(module_id)
            if found is not None:
                return found
    return None


def _closure(module_id: str, modules: dict[str, _ModuleState]) -> list[str]:
    order: list[str] = []
    visited: set[str] = set()

    def visit(current: str) -> None:
        if current in visited:
            return
        visited.add(current)
        for imported in modules[current].definition.imports:
            visit(imported)
        order.append(current)

    visit(module_id)
    return order


def _trait_map(closure: Sequence[str], modules: dict[str, _ModuleState]) -> dict[str, TraitDef]:
    traits: dict[str, TraitDef] = {}
    for module_id in closure:
        for trait in modules[module_id].definition.traits:
            if trait.name not in traits:
                traits[trait.name] = trait
    return traits


def _impls_of(closure: Sequence[str], modules: dict[str, _ModuleState]) -> list[TraitImpl]:
    impls: list[TraitImpl] = []
    for module_id in closure:
        impls.extend(modules[module_id].definition.impls)
    return impls


def _ancestors(trait_name: str, traits: dict[str, TraitDef]) -> set[str]:
    names: set[str] = set()
    pending = [trait_name]
    while pending:
        current = pending.pop()
        if current in names:
            continue
        names.add(current)
        trait = traits.get(current)
        if trait is not None:
            pending.extend(trait.supertraits)
    return names


def _check_trait_cycles(traits: dict[str, TraitDef], module_id: str) -> None:
    states: dict[str, int] = {}
    stack: list[str] = []

    def visit(name: str) -> None:
        states[name] = 1
        stack.append(name)
        trait = traits.get(name)
        if trait is not None:
            for supertrait in trait.supertraits:
                if states.get(supertrait, 0) == 0:
                    visit(supertrait)
                elif states.get(supertrait) == 1:
                    raise TraitCoherenceError(
                        f"supertrait cycle involving {supertrait}", module_id, name
                    )
        stack.pop()
        states[name] = 2

    for name in sorted(traits):
        if states.get(name, 0) == 0:
            visit(name)


def _check_trait_definitions(traits: dict[str, TraitDef], module_id: str) -> None:
    for trait in traits.values():
        method_names = [method.name for method in trait.methods]
        if len(method_names) != len(set(method_names)):
            raise TraitCoherenceError(
                f"duplicate method in trait {trait.name}", module_id, trait.name
            )
        if len(trait.assoc_types) != len(set(trait.assoc_types)):
            raise TraitCoherenceError(
                f"duplicate associated type in trait {trait.name}", module_id, trait.name
            )
        for method in trait.methods:
            for param in method.params:
                if _has_duplicate_fields(param):
                    raise TraitCoherenceError(
                        f"duplicate record fields in trait {trait.name}",
                        module_id,
                        trait.name,
                    )
            if _has_duplicate_fields(method.ret):
                raise TraitCoherenceError(
                    f"duplicate record fields in trait {trait.name}",
                    module_id,
                    trait.name,
                )


def _check_impl_terms(impl: TraitImpl, traits: dict[str, TraitDef], module_id: str) -> None:
    if _has_duplicate_fields(impl.head):
        raise TraitCoherenceError(
            f"duplicate record fields in impl head for {impl.trait_name}",
            module_id,
            impl.trait_name,
        )
    for bound in impl.bounds:
        if _has_duplicate_fields(bound.target):
            raise TraitCoherenceError(
                f"duplicate record fields in impl bound for {impl.trait_name}",
                module_id,
                impl.trait_name,
            )
    names = [name for name, _ in impl.assoc_bindings]
    if len(names) != len(set(names)):
        raise TraitCoherenceError(
            f"duplicate associated binding in impl for {impl.trait_name}",
            module_id,
            impl.trait_name,
        )
    for name, term in impl.assoc_bindings:
        if _has_duplicate_fields(term):
            raise TraitCoherenceError(
                f"duplicate record fields in impl binding for {impl.trait_name}",
                module_id,
                impl.trait_name,
            )
        trait = traits.get(impl.trait_name)
        if trait is not None and name not in trait.assoc_types:
            raise TraitCoherenceError(
                f"undeclared associated type {name} for {impl.trait_name}",
                module_id,
                impl.trait_name,
            )


def _check_orphan(impl: TraitImpl, definition: ModuleDef) -> None:
    local_traits = {trait.name for trait in definition.traits}
    local_types = set(definition.type_decls)
    head_is_local = isinstance(impl.head, TCon) and impl.head.name in local_types
    if impl.trait_name not in local_traits and not head_is_local:
        raise TraitCoherenceError(
            f"orphan trait implementation for {impl.trait_name}",
            definition.module_id,
            impl.trait_name,
        )


def _one_way_match(
    pattern: TypeTerm,
    term: TypeTerm,
    substitution: dict[str, TypeTerm],
) -> bool:
    term = _apply(substitution, term)
    if isinstance(pattern, TVar):
        bound = substitution.get(pattern.name)
        if bound is not None:
            try:
                _unify(bound, term, {})
            except _UnificationError:
                return False
            return True
        substitution[pattern.name] = term
        return True
    if isinstance(pattern, TCon):
        if (
            not isinstance(term, TCon)
            or pattern.name != term.name
            or len(pattern.args) != len(term.args)
        ):
            return False
        return all(
            _one_way_match(left, right, substitution)
            for left, right in zip(pattern.args, term.args)
        )
    if isinstance(pattern, TFun):
        if not isinstance(term, TFun):
            return False
        return _one_way_match(pattern.param, term.param, substitution) and _one_way_match(
            pattern.ret, term.ret, substitution
        )
    if isinstance(pattern, TRecord):
        if not isinstance(term, TRecord):
            return False
        pattern_fields = sorted(pattern.fields, key=lambda item: item[0])
        term_fields = sorted(term.fields, key=lambda item: item[0])
        if [name for name, _ in pattern_fields] != [name for name, _ in term_fields]:
            return False
        return all(
            _one_way_match(left, right, substitution)
            for (_, left), (_, right) in zip(pattern_fields, term_fields)
        )
    assert isinstance(pattern, TProj)
    if (
        not isinstance(term, TProj)
        or pattern.trait_name != term.trait_name
        or pattern.assoc_name != term.assoc_name
    ):
        return False
    return _one_way_match(pattern.target, term.target, substitution)


def _reduce_projections(
    term: TypeTerm,
    impls: Sequence[TraitImpl],
    seen: set[tuple[str, object]],
) -> TypeTerm:
    if isinstance(term, TProj):
        key = (
            term.trait_name,
            _term_signature(_canonical(term.target)),
        )
        if key in seen:
            return term
        seen.add(key)
        for impl in impls:
            if impl.trait_name != term.trait_name:
                continue
            substitution: dict[str, TypeTerm] = {}
            if not _one_way_match(_freshen(impl.head, _Fresh()), term.target, substitution):
                continue
            for name, bound in impl.assoc_bindings:
                if name == term.assoc_name:
                    return _reduce_projections(
                        _apply(substitution, bound), impls, seen
                    )
        return term
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(
            term.name,
            tuple(_reduce_projections(arg, impls, seen) for arg in term.args),
        )
    if isinstance(term, TFun):
        return TFun(
            _reduce_projections(term.param, impls, seen),
            _reduce_projections(term.ret, impls, seen),
        )
    assert isinstance(term, TRecord)
    return TRecord(
        tuple(
            (name, _reduce_projections(field_type, impls, seen))
            for name, field_type in term.fields
        )
    )


def _match_impls(
    trait_name: str,
    target_type: TypeTerm,
    impls: Sequence[TraitImpl],
) -> list[tuple[TraitImpl, dict[str, TypeTerm]]]:
    target = _reduce_projections(target_type, impls, set())
    matches: list[tuple[TraitImpl, dict[str, TypeTerm]]] = []
    for impl in impls:
        if impl.trait_name != trait_name:
            continue
        substitution: dict[str, TypeTerm] = {}
        if _one_way_match(_freshen(impl.head, _Fresh()), target, substitution):
            matches.append((impl, substitution))
    return matches


def _bound_is_entailed(
    target: TypeTerm,
    supertrait: str,
    bounds: Sequence[TraitConstraint],
    traits: dict[str, TraitDef],
    impls: Sequence[TraitImpl],
) -> bool:
    canonical_target = _canonical(target)
    for bound in bounds:
        if supertrait in _ancestors(bound.trait_name, traits):
            if _canonical(bound.target) == canonical_target:
                return True
    for impl in impls:
        if impl.trait_name != supertrait:
            continue
        substitution: dict[str, TypeTerm] = {}
        try:
            _unify(_freshen(impl.head, _Fresh()), target, substitution)
        except _UnificationError:
            continue
        return True
    return False


def _check_entailment(
    impl: TraitImpl,
    traits: dict[str, TraitDef],
    impls: Sequence[TraitImpl],
    module_id: str,
) -> None:
    for index, bound in enumerate(impl.bounds):
        trait = traits.get(bound.trait_name)
        if trait is None:
            continue
        others = tuple(
            other for position, other in enumerate(impl.bounds) if position != index
        )
        for supertrait in sorted(_ancestors(bound.trait_name, traits) - {bound.trait_name}):
            if not _bound_is_entailed(bound.target, supertrait, others, traits, impls):
                raise TraitCoherenceError(
                    f"supertrait {supertrait} is not entailed for {bound.trait_name}",
                    module_id,
                    impl.trait_name,
                )


def _check_overlap(impls: Sequence[TraitImpl], module_id: str) -> None:
    for left_index, left in enumerate(impls):
        for right in impls[left_index + 1 :]:
            if left.trait_name != right.trait_name:
                continue
            try:
                _unify(
                    _freshen(left.head, _Fresh()),
                    _freshen(right.head, _Fresh()),
                    {},
                )
            except _UnificationError:
                continue
            raise TraitCoherenceError(
                f"overlapping implementations for {left.trait_name}",
                module_id,
                left.trait_name,
            )


def _check_coherence(module_id: str, modules: dict[str, _ModuleState]) -> None:
    closure = _closure(module_id, modules)
    traits = _trait_map(closure, modules)
    impls = _impls_of(closure, modules)
    _check_trait_cycles(traits, module_id)
    _check_trait_definitions(traits, module_id)
    definition = modules[module_id].definition
    for impl in definition.impls:
        _check_orphan(impl, definition)
    for impl in impls:
        _check_impl_terms(impl, traits, module_id)
        _check_entailment(impl, traits, impls, module_id)
    _check_overlap(impls, module_id)


class _InferenceContext:
    """Type inference environment and fresh-variable state for one module."""

    def __init__(
        self,
        imports: dict[str, dict[str, Scheme]],
        traits: dict[str, TraitDef],
    ) -> None:
        self.imports = imports
        self.traits = traits
        self.fresh = _Fresh()
        self.substitution: dict[str, TypeTerm] = {}


def _lookup_scheme(
    name: str,
    environment: dict[str, Scheme],
    context: _InferenceContext,
) -> Scheme:
    if "." in name:
        module_id, _, binding_name = name.partition(".")
        snapshot = context.imports.get(module_id)
        if snapshot is not None and binding_name in snapshot:
            return snapshot[binding_name]
        raise _TypeFailure(f"unknown qualified reference {name}")
    if name in environment:
        return environment[name]
    for snapshot in context.imports.values():
        if name in snapshot:
            return snapshot[name]
    raise _TypeFailure(f"unknown binding {name}")


def _method_signature(
    expr: TraitMethodCall,
    receiver_type: TypeTerm,
    environment: dict[str, Scheme],
    context: _InferenceContext,
    constraints: list[TraitConstraint],
) -> TypeTerm:
    trait = context.traits.get(expr.trait_name)
    if trait is None:
        raise _TypeFailure(f"unknown trait {expr.trait_name}")
    method: Optional[MethodSig] = None
    for candidate in trait.methods:
        if candidate.name == expr.method_name:
            method = candidate
            break
    if method is None:
        raise _TypeFailure(f"unknown trait method {expr.method_name}")
    mapping: dict[str, TypeTerm] = {trait.type_param: receiver_type}
    for assoc_name in trait.assoc_types:
        mapping[assoc_name] = context.fresh.var()
    params = tuple(_substitute(param, mapping) for param in method.params)
    if len(params) != len(expr.args):
        raise _TypeFailure(f"wrong argument count for {expr.method_name}")
    for param, arg in zip(params, expr.args):
        arg_type = _infer(arg, environment, context, constraints)
        _unify(param, arg_type, context.substitution)
    return _apply(context.substitution, _substitute(method.ret, mapping))


def _infer(
    expr: Expr,
    environment: dict[str, Scheme],
    context: _InferenceContext,
    constraints: list[TraitConstraint],
) -> TypeTerm:
    if isinstance(expr, Lit):
        return TCon(expr.kind)
    if isinstance(expr, Var):
        body, pending = _instantiate(_lookup_scheme(expr.name, environment, context), context.fresh)
        constraints.extend(pending)
        return _apply(context.substitution, body)
    if isinstance(expr, Lam):
        parameter = context.fresh.var()
        extended = dict(environment)
        extended[expr.param] = Scheme((), parameter)
        body = _infer(expr.body, extended, context, constraints)
        return _apply(context.substitution, TFun(parameter, body))
    if isinstance(expr, App):
        function = _infer(expr.func, environment, context, constraints)
        argument = _infer(expr.arg, environment, context, constraints)
        result = context.fresh.var()
        _unify(function, TFun(argument, result), context.substitution)
        return _apply(context.substitution, result)
    if isinstance(expr, Let):
        value = _apply(context.substitution, _infer(expr.value, environment, context, constraints))
        if _is_value(expr.value):
            quantified = _free_vars(value) - _environment_free_vars(environment)
            scheme = _normalize_scheme(value, (), quantified)
        else:
            scheme = Scheme((), _canonical(value))
        extended = dict(environment)
        extended[expr.name] = scheme
        return _infer(expr.body, extended, context, constraints)
    if isinstance(expr, Record):
        names = [name for name, _ in expr.fields]
        if len(names) != len(set(names)):
            raise _TypeFailure("duplicate record fields")
        return TRecord(
            tuple(
                (
                    name,
                    _apply(
                        context.substitution,
                        _infer(value, environment, context, constraints),
                    ),
                )
                for name, value in expr.fields
            )
        )
    if isinstance(expr, FieldAccess):
        target = _apply(
            context.substitution,
            _infer(expr.target, environment, context, constraints),
        )
        if isinstance(target, TVar):
            field = context.fresh.var()
            _unify(target, TRecord(((expr.field_name, field),)), context.substitution)
            return _apply(context.substitution, field)
        if isinstance(target, TRecord):
            for name, field_type in target.fields:
                if name == expr.field_name:
                    return field_type
            raise _TypeFailure(f"record has no field {expr.field_name}")
        raise _TypeFailure(f"field access on non-record for {expr.field_name}")
    assert isinstance(expr, TraitMethodCall)
    receiver = _apply(
        context.substitution,
        _infer(expr.receiver, environment, context, constraints),
    )
    constraints.append(TraitConstraint(expr.trait_name, receiver))
    return _method_signature(expr, receiver, environment, context, constraints)


def _environment_free_vars(environment: dict[str, Scheme]) -> set[str]:
    names: set[str] = set()
    for scheme in environment.values():
        names |= _scheme_free_vars(scheme)
    return names


def _free_references(expr: Expr, bound: set[str]) -> set[str]:
    if isinstance(expr, Lit):
        return set()
    if isinstance(expr, Var):
        if "." in expr.name or expr.name in bound:
            return set()
        return {expr.name}
    if isinstance(expr, Lam):
        return _free_references(expr.body, bound | {expr.param})
    if isinstance(expr, App):
        return _free_references(expr.func, bound) | _free_references(expr.arg, bound)
    if isinstance(expr, Let):
        return _free_references(expr.value, bound) | _free_references(
            expr.body, bound | {expr.name}
        )
    if isinstance(expr, Record):
        names: set[str] = set()
        for _, value in expr.fields:
            names |= _free_references(value, bound)
        return names
    if isinstance(expr, FieldAccess):
        return _free_references(expr.target, bound)
    assert isinstance(expr, TraitMethodCall)
    names = _free_references(expr.receiver, bound)
    for arg in expr.args:
        names |= _free_references(arg, bound)
    return names


def _binding_components(definition: ModuleDef) -> list[list[str]]:
    names = [binding.name for binding in definition.bindings]
    known = set(names)
    dependencies = {
        binding.name: _free_references(binding.expr, set()) & known for binding in definition.bindings
    }
    index = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def strong_connect(name: str) -> None:
        nonlocal index
        indices[name] = index
        lowlinks[name] = index
        index += 1
        stack.append(name)
        on_stack.add(name)
        for dependency in sorted(dependencies[name]):
            if dependency not in indices:
                strong_connect(dependency)
                lowlinks[name] = min(lowlinks[name], lowlinks[dependency])
            elif dependency in on_stack:
                lowlinks[name] = min(lowlinks[name], indices[dependency])
        if lowlinks[name] == indices[name]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == name:
                    break
            components.append(sorted(component))

    for name in sorted(names):
        if name not in indices:
            strong_connect(name)
    return components


def _infer_module(module_id: str, modules: dict[str, _ModuleState]) -> dict[str, Scheme]:
    definition = modules[module_id].definition
    closure = _closure(module_id, modules)
    traits = _trait_map(closure, modules)
    imports: dict[str, dict[str, Scheme]] = {}
    for imported in definition.imports:
        imports[imported] = dict(modules[imported].snapshot)
    context = _InferenceContext(imports, traits)
    environment: dict[str, Scheme] = {}
    snapshot: dict[str, Scheme] = {}
    for component in _binding_components(definition):
        monomorphic = {name: context.fresh.var() for name in component}
        extended = dict(environment)
        for name, variable in monomorphic.items():
            extended[name] = Scheme((), variable)
        for binding in definition.bindings:
            if binding.name not in monomorphic:
                continue
            local_constraints: list[TraitConstraint] = []
            try:
                term = _apply(
                    context.substitution,
                    _infer(binding.expr, extended, context, local_constraints),
                )
                _unify(term, monomorphic[binding.name], context.substitution)
            except _TypeFailure as failure:
                raise TypeCheckError(str(failure), module_id, binding.name) from failure
            term = _apply(context.substitution, term)
            applied_constraints = [
                TraitConstraint(constraint.trait_name, _apply(context.substitution, constraint.target))
                for constraint in local_constraints
            ]
            known = _free_vars(term)
            environment_free = _environment_free_vars(environment)
            if not _is_value(binding.expr) and not known <= environment_free:
                raise TypeCheckError(
                    "value restriction rejects ungeneralized type variables",
                    module_id,
                    binding.name,
                )
            quantified = known - environment_free
            for constraint in applied_constraints:
                unresolved = _free_vars(constraint.target) - known - environment_free
                if unresolved:
                    raise TraitCoherenceError(
                        f"trait constraint for {constraint.trait_name} mentions an unquantified variable",
                        module_id,
                        constraint.trait_name,
                    )
            constraints = tuple(
                constraint
                for constraint in applied_constraints
                if _free_vars(constraint.target) <= quantified
                or not _free_vars(constraint.target)
            )
            scheme = _normalize_scheme(term, constraints, quantified)
            environment[binding.name] = scheme
            snapshot[binding.name] = scheme
    impls = _impls_of(closure, modules)
    for binding_name, scheme in snapshot.items():
        snapshot[binding_name] = _reduce_scheme(scheme, impls, traits, module_id)
    return snapshot


def _discharge_one(
    constraint: TraitConstraint,
    impls: Sequence[TraitImpl],
    depth: int,
    seen: frozenset[tuple[str, object]],
    module_id: str,
) -> None:
    if depth > 32:
        raise TraitCoherenceError(
            f"constraint discharge exceeded depth for {constraint.trait_name}",
            module_id,
            constraint.trait_name,
        )
    key = (constraint.trait_name, _term_signature(_canonical(constraint.target)))
    if key in seen:
        raise TraitCoherenceError(
            f"cyclic constraint discharge for {constraint.trait_name}",
            module_id,
            constraint.trait_name,
        )
    matches = _match_impls(constraint.trait_name, constraint.target, impls)
    if len(matches) != 1:
        raise TraitCoherenceError(
            f"cannot discharge constraint for {constraint.trait_name}",
            module_id,
            constraint.trait_name,
        )
    impl, substitution = matches[0]
    for bound in impl.bounds:
        _discharge_one(
            TraitConstraint(bound.trait_name, _apply(substitution, bound.target)),
            impls,
            depth + 1,
            seen | {key},
            module_id,
        )


def _reduce_scheme(
    scheme: Scheme,
    impls: Sequence[TraitImpl],
    traits: dict[str, TraitDef],
    module_id: str,
) -> Scheme:
    retained: list[TraitConstraint] = []
    for constraint in scheme.constraints:
        if not _free_vars(constraint.target):
            _discharge_one(constraint, impls, 0, frozenset(), module_id)
            continue
        retained.append(constraint)
    superseded: set[int] = set()
    for index, constraint in enumerate(retained):
        supers = _ancestors(constraint.trait_name, traits) - {constraint.trait_name}
        canonical_target = _canonical(constraint.target)
        for other_index, other in enumerate(retained):
            if other_index == index or other_index in superseded:
                continue
            if _canonical(other.target) == canonical_target and other.trait_name in supers:
                superseded.add(other_index)
    remaining = tuple(
        constraint for index, constraint in enumerate(retained) if index not in superseded
    )
    return Scheme(
        scheme.quantified,
        scheme.body,
        tuple(sorted(remaining, key=_constraint_signature)),
    )


def _check_module(module_id: str, modules: dict[str, _ModuleState]) -> dict[str, Scheme]:
    _check_coherence(module_id, modules)
    return _infer_module(module_id, modules)


def _run_check(
    modules: dict[str, _ModuleState],
) -> WorkspaceReport:
    order = _depth_first_order(modules)
    dirty = [module_id for module_id in order if not modules[module_id].checked]
    if not dirty:
        skipped = tuple(module_id for module_id in order if modules[module_id].checked)
        total = sum(len(state.snapshot) for state in modules.values() if state.checked)
        return WorkspaceReport((), skipped, total)
    changed: set[str] = set()
    impl_changed: set[str] = set()
    checked: list[str] = []
    skipped_list: list[str] = []
    for module_id in order:
        state = modules[module_id]
        if state.checked:
            skipped_list.append(module_id)
            continue
        imports = state.definition.imports
        if not state.updated and not any(
            imported in changed or imported in impl_changed for imported in imports
        ):
            state.checked = True
            skipped_list.append(module_id)
            continue
        snapshot = _check_module(module_id, modules)
        digest = _module_digest(state.definition, snapshot)
        previous = state.digest
        own_impl_changed = previous is None or previous[2:] != digest[2:]
        closure_changed = own_impl_changed or any(
            imported in impl_changed for imported in imports
        )
        state.checked = True
        state.recheck_count += 1
        state.snapshot = snapshot
        state.digest = digest
        state.updated = False
        checked.append(module_id)
        if previous != digest:
            changed.add(module_id)
        if closure_changed:
            impl_changed.add(module_id)
    total = sum(len(modules[module_id].snapshot) for module_id in checked)
    return WorkspaceReport(tuple(checked), tuple(skipped_list), total)


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    tier = system

    def __init__(self) -> None:
        self._modules: dict[str, _ModuleState] = {}

    def register_module(self, module: ModuleDef) -> None:
        module_id = module.module_id
        if module_id in self._modules:
            raise DuplicateModuleError(
                f"module {module_id} is already registered", module_id
            )
        if module_id in module.imports:
            raise ModuleDependencyCycleError(
                f"module {module_id} imports itself", (module_id, module_id)
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module {module_id} imports unregistered module {imported}",
                    module_id,
                    imported,
                )
        self._modules[module_id] = _ModuleState(module)

    def update_module(self, module: ModuleDef) -> None:
        module_id = module.module_id
        if module_id not in self._modules:
            raise UnknownModuleError(f"module {module_id} is not registered", module_id)
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module {module_id} imports unregistered module {imported}",
                    module_id,
                    imported,
                )
        definitions = {
            registered: state.definition for registered, state in self._modules.items()
        }
        definitions[module_id] = module
        cycle = _find_cycle(definitions)
        if cycle is not None:
            raise ModuleDependencyCycleError("module update introduces a cycle", cycle)
        state = self._modules[module_id]
        state.definition = module
        state.checked = False
        state.updated = True
        for dependent in self._reverse_dependents(module_id):
            dependent_state = self._modules[dependent]
            dependent_state.checked = False
            dependent_state.updated = False

    def remove_module(self, module_id: str) -> None:
        if module_id not in self._modules:
            raise UnknownModuleError(f"module {module_id} is not registered", module_id)
        for registered, state in self._modules.items():
            if registered != module_id and module_id in state.definition.imports:
                raise MissingImportError(
                    f"module {module_id} is still imported by {registered}",
                    registered,
                    module_id,
                )
        del self._modules[module_id]

    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        staged = {module_id: state.clone() for module_id, state in self._modules.items()}
        for module_id in removals:
            if module_id not in staged:
                raise UnknownModuleError(
                    f"module {module_id} is not registered", module_id
                )
            del staged[module_id]
        for module in upserts:
            existing = staged.get(module.module_id)
            if existing is None:
                staged[module.module_id] = _ModuleState(module)
            else:
                existing.definition = module
                existing.checked = False
                existing.updated = True
        for module_id, state in staged.items():
            for imported in state.definition.imports:
                if imported not in staged:
                    raise MissingImportError(
                        f"module {module_id} imports unregistered module {imported}",
                        module_id,
                        imported,
                    )
        cycle = _find_cycle(
            {module_id: state.definition for module_id, state in staged.items()}
        )
        if cycle is not None:
            raise ModuleDependencyCycleError("batch introduces a cycle", cycle)
        report = _run_check(staged)
        self._modules = staged
        return report

    def check_workspace(self) -> WorkspaceReport:
        staged = {module_id: state.clone() for module_id, state in self._modules.items()}
        report = _run_check(staged)
        self._modules = staged
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        state = self._modules.get(module_id)
        if state is None:
            raise UnknownModuleError(f"module {module_id} is not registered", module_id)
        if not state.checked:
            raise TypeCheckError(
                f"module {module_id} is not checked", module_id, binding_name
            )
        scheme = state.snapshot.get(binding_name)
        if scheme is None:
            raise TypeCheckError(
                f"binding {binding_name} is absent from {module_id}",
                module_id,
                binding_name,
            )
        return scheme

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        if module_id not in self._modules:
            raise UnknownModuleError(f"module {module_id} is not registered", module_id)
        closure = _closure(module_id, self._modules)
        traits = _trait_map(closure, self._modules)
        if trait_name not in traits:
            raise TraitCoherenceError(
                f"trait {trait_name} is not visible", module_id, trait_name
            )
        matches = _match_impls(trait_name, target_type, _impls_of(closure, self._modules))
        if len(matches) != 1:
            raise TraitCoherenceError(
                f"trait {trait_name} has no unique implementation",
                module_id,
                trait_name,
            )
        return matches[0][0]

    def module_ids(self) -> Collection[str]:
        return list(self._modules.keys())

    def get_module(self, module_id: str) -> ModuleDef:
        state = self._modules.get(module_id)
        if state is None:
            raise UnknownModuleError(f"module {module_id} is not registered", module_id)
        return state.definition

    def is_module_checked(self, module_id: str) -> bool:
        state = self._modules.get(module_id)
        return state is not None and state.checked

    def recheck_count(self, module_id: str) -> int:
        state = self._modules.get(module_id)
        return 0 if state is None else state.recheck_count

    def _reverse_dependents(self, module_id: str) -> set[str]:
        affected: set[str] = set()
        frontier = {module_id}
        while frontier:
            discovered: set[str] = set()
            for registered, state in self._modules.items():
                if registered in affected:
                    continue
                if any(imported in frontier for imported in state.definition.imports):
                    discovered.add(registered)
            affected |= discovered
            frontier = discovered
        affected.discard(module_id)
        return affected

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T05:57:45Z
# LAST_CHANGED: 2026-11-21T05:54:00Z
# CHANGES:
# - [2026-11-21T05:54:00Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T05:54:00Z
# CROSS_QA_A_AUDIT: 2026-11-21T05:57:43Z
# CROSS_QA_B_AUDIT: 2026-11-21T05:57:45Z
# QA_AUDIT: 2026-11-21T05:54:00Z
# TEST_REQ_AUDIT: 2026-11-21T05:54:05Z
# --- END AUTOFAB METADATA ---

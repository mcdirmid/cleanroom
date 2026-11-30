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

    message: str = ""

    def __str__(self) -> str:
        return self.message


@data_type
@dataclass
class UnknownModuleError(TypeLinkError):
    """Raised when referencing an unregistered module identifier."""

    module_id: str = ""


@data_type
@dataclass
class DuplicateModuleError(TypeLinkError):
    """Raised when registering a module identifier that already exists."""

    module_id: str = ""


@data_type
@dataclass
class ModuleDependencyCycleError(TypeLinkError):
    """Raised when module imports form a directed dependency cycle."""

    cycle: tuple[str, ...] = ()


@data_type
@dataclass
class MissingImportError(TypeLinkError):
    """Raised when a module declares an unregistered import or is still imported."""

    module_id: str = ""
    missing_import: str = ""


@data_type
@dataclass
class TypeCheckError(TypeLinkError):
    """Raised when Hindley-Milner type inference, unification, or lookup fails."""

    module_id: str = ""
    binding_name: str = ""


@data_type
@dataclass
class TraitCoherenceError(TypeLinkError):
    """Raised when trait coherence, orphan, or overlap checks fail."""

    module_id: str = ""
    trait_name: str = ""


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
    """Trait declaration with supertraits, associated types, and method signatures."""

    name: str
    type_param: str
    supertraits: tuple[str, ...] = ()
    methods: tuple[MethodSig, ...] = ()
    assoc_types: tuple[str, ...] = ()


@data_type
@dataclass(frozen=True)
class TraitImpl:
    """Trait implementation associating a trait with a head type term."""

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
        """Resolve the unique visible trait implementation matching target_type."""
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
# LAST_CLEANED: 2026-11-21T02:03:52Z
# LAST_CHANGED: 2026-11-21T02:03:52Z
# CHANGES:
# - [2026-11-21T02:03:52Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T02:03:52Z
# QA_AUDIT: 2026-11-21T02:03:52Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""External boundary module: equational laws are realized directly by dependent components."""

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T02:03:52Z
# LAST_CHANGED: 2026-11-21T02:03:52Z
# CHANGES:
# - [2026-11-21T02:03:52Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T02:03:52Z
# QA_AUDIT: 2026-11-21T02:03:52Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Concrete incremental Hindley-Milner type checker and module linker."""

from __future__ import annotations

from typing import Callable, Collection, Mapping, Optional, Sequence, cast

from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import singleton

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
    TraitCoherenceError,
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

MAX_REDUCTION_DEPTH = 64



def free_type_vars(term: TypeTerm) -> set[str]:
    """Return every type variable name occurring in a type term."""
    if isinstance(term, TVar):
        return {term.name}
    if isinstance(term, TCon):
        result: set[str] = set()
        for argument in term.args:
            result |= free_type_vars(argument)
        return result
    if isinstance(term, TFun):
        return free_type_vars(term.param) | free_type_vars(term.ret)
    if isinstance(term, TRecord):
        result = set()
        for _name, field_type in term.fields:
            result |= free_type_vars(field_type)
        return result
    assert isinstance(term, TProj)
    return free_type_vars(term.target)


def free_type_vars_in_constraints(constraints: Sequence[TraitConstraint]) -> set[str]:
    """Return every type variable name occurring across trait constraint targets."""
    result: set[str] = set()
    for constraint in constraints:
        result |= free_type_vars(constraint.target)
    return result


def free_type_vars_in_scheme(scheme: Scheme) -> set[str]:
    """Return the free variables of a scheme body and its constraints, minus quantified names."""
    names = free_type_vars(scheme.body) | free_type_vars_in_constraints(scheme.constraints)
    return names - set(scheme.quantified)


def occurs(name: str, term: TypeTerm) -> bool:
    """Report whether a type variable occurs anywhere inside a term."""
    if isinstance(term, TVar):
        return term.name == name
    if isinstance(term, TCon):
        return any(occurs(name, argument) for argument in term.args)
    if isinstance(term, TFun):
        return occurs(name, term.param) or occurs(name, term.ret)
    if isinstance(term, TRecord):
        return any(occurs(name, field_type) for _field, field_type in term.fields)
    assert isinstance(term, TProj)
    return occurs(name, term.target)


def substitute(term: TypeTerm, substitution: Mapping[str, TypeTerm]) -> TypeTerm:
    """Apply a variable substitution homomorphically over all type constructors."""
    pending: TypeTerm = term
    seen: set[str] = set()
    while isinstance(pending, TVar) and pending.name in substitution:
        if pending.name in seen:
            with unreachable():
                return pending
        seen.add(pending.name)
        pending = substitution[pending.name]
    if isinstance(pending, TVar):
        return pending
    if isinstance(pending, TCon):
        return TCon(pending.name, tuple(substitute(argument, substitution) for argument in pending.args))
    if isinstance(pending, TFun):
        return TFun(substitute(pending.param, substitution), substitute(pending.ret, substitution))
    if isinstance(pending, TRecord):
        return TRecord(tuple((name, substitute(field_type, substitution)) for name, field_type in pending.fields))
    assert isinstance(pending, TProj)
    return TProj(
        substitute(pending.target, substitution),
        pending.trait_name,
        pending.assoc_name,
    )


def substitute_constraints(
    constraints: Sequence[TraitConstraint],
    substitution: Mapping[str, TypeTerm],
) -> tuple[TraitConstraint, ...]:
    """Apply a substitution to every trait constraint target."""
    return tuple(
        TraitConstraint(constraint.trait_name, substitute(constraint.target, substitution))
        for constraint in constraints
    )


def unify(left: TypeTerm, right: TypeTerm) -> Optional[dict[str, TypeTerm]]:
    """Unify two type terms, returning the composed substitution or no solution."""
    substitution: dict[str, TypeTerm] = {}
    if _unify(left, right, substitution):
        return substitution
    return None


def _unify(left: TypeTerm, right: TypeTerm, substitution: dict[str, TypeTerm]) -> bool:
    left = substitute(left, substitution)
    right = substitute(right, substitution)
    if isinstance(left, TVar):
        if isinstance(right, TVar) and left.name == right.name:
            return True
        if occurs(left.name, right):
            return False
        substitution[left.name] = right
        return True
    if isinstance(right, TVar):
        return _unify(right, left, substitution)
    if isinstance(left, TCon) and isinstance(right, TCon):
        return (
            left.name == right.name
            and len(left.args) == len(right.args)
            and _unify_arguments(left.args, right.args, substitution)
        )
    if isinstance(left, TFun) and isinstance(right, TFun):
        return _unify(left.param, right.param, substitution) and _unify(left.ret, right.ret, substitution)
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        return _unify_records(left, right, substitution)
    if isinstance(left, TProj) and isinstance(right, TProj):
        return (
            left.trait_name == right.trait_name
            and left.assoc_name == right.assoc_name
            and _unify(left.target, right.target, substitution)
        )
    return False


def _unify_arguments(
    left: Sequence[TypeTerm],
    right: Sequence[TypeTerm],
    substitution: dict[str, TypeTerm],
) -> bool:
    for left_argument, right_argument in zip(left, right):
        if not _unify(left_argument, right_argument, substitution):
            return False
    return True


def _unify_records(
    left: TRecord,
    right: TRecord,
    substitution: dict[str, TypeTerm],
) -> bool:
    left_names = [name for name, _field in left.fields]
    right_names = [name for name, _field in right.fields]
    if len(set(right_names)) != len(right_names):
        return False
    if set(left_names) != set(right_names):
        return False
    left_fields = dict(left.fields)
    for name, right_type in right.fields:
        if not _unify(left_fields[name], right_type, substitution):
            return False
    return True


def canonicalize_term(term: TypeTerm) -> TypeTerm:
    """Sort record fields recursively to obtain a canonical type term shape."""
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(canonicalize_term(argument) for argument in term.args))
    if isinstance(term, TFun):
        return TFun(canonicalize_term(term.param), canonicalize_term(term.ret))
    if isinstance(term, TRecord):
        fields = tuple(
            sorted(
                ((name, canonicalize_term(field_type)) for name, field_type in term.fields),
                key=lambda entry: entry[0],
            )
        )
        return TRecord(fields)
    assert isinstance(term, TProj)
    return TProj(canonicalize_term(term.target), term.trait_name, term.assoc_name)


def canonicalize_constraints(
    constraints: Sequence[TraitConstraint],
) -> tuple[TraitConstraint, ...]:
    """Sort and deduplicate trait constraints by canonical target rendering."""
    canonical = [
        TraitConstraint(constraint.trait_name, canonicalize_term(constraint.target))
        for constraint in constraints
    ]
    canonical.sort(key=lambda constraint: (constraint.trait_name, repr(constraint.target)))
    result: list[TraitConstraint] = []
    for constraint in canonical:
        if constraint not in result:
            result.append(constraint)
    return tuple(result)


def first_appearance_vars(term: TypeTerm) -> list[str]:
    """Return type variable names in first-appearance pre-order."""
    if isinstance(term, TVar):
        return [term.name]
    if isinstance(term, TCon):
        names: list[str] = []
        for argument in term.args:
            for name in first_appearance_vars(argument):
                if name not in names:
                    names.append(name)
        return names
    if isinstance(term, TFun):
        names = first_appearance_vars(term.param)
        for name in first_appearance_vars(term.ret):
            if name not in names:
                names.append(name)
        return names
    if isinstance(term, TRecord):
        names = []
        for _field, field_type in term.fields:
            for name in first_appearance_vars(field_type):
                if name not in names:
                    names.append(name)
        return names
    assert isinstance(term, TProj)
    return first_appearance_vars(term.target)


def alpha_normalize_scheme(scheme: Scheme) -> Scheme:
    """Canonically sort a scheme and rename quantified variables to t0, t1, ..."""
    body = canonicalize_term(scheme.body)
    constraints = canonicalize_constraints(scheme.constraints)
    ordered: list[str] = []
    for name in first_appearance_vars(body):
        if name in scheme.quantified and name not in ordered:
            ordered.append(name)
    mapping = {
        name: TVar(f"t{index}")
        for index, name in enumerate(ordered)
        if f"t{index}" != name
    }
    renamed_constraints = tuple(
        TraitConstraint(constraint.trait_name, substitute(constraint.target, mapping))
        for constraint in constraints
    )
    return Scheme(
        tuple(f"t{index}" for index in range(len(ordered))),
        substitute(body, mapping),
        renamed_constraints,
    )


def alpha_normalize_term(term: TypeTerm) -> TypeTerm:
    """Canonically sort a type term and rename variables to t0, t1, ..."""
    canonical = canonicalize_term(term)
    ordered = first_appearance_vars(canonical)
    mapping = {
        name: TVar(f"t{index}")
        for index, name in enumerate(ordered)
        if f"t{index}" != name
    }
    return substitute(canonical, mapping)


def instantiate(
    scheme: Scheme,
    fresh_name: Callable[[], str],
) -> tuple[TypeTerm, tuple[TraitConstraint, ...]]:
    """Replace quantified variables with fresh unification variables and emit constraints."""
    mapping = {name: TVar(fresh_name()) for name in scheme.quantified}
    return substitute(scheme.body, mapping), substitute_constraints(scheme.constraints, mapping)


def match_head(pattern: TypeTerm, target: TypeTerm) -> Optional[dict[str, TypeTerm]]:
    """One-way pattern match an impl head against a target type term."""
    substitution: dict[str, TypeTerm] = {}
    if _match(pattern, target, substitution):
        return substitution
    return None


def _match(pattern: TypeTerm, target: TypeTerm, substitution: dict[str, TypeTerm]) -> bool:
    if isinstance(pattern, TVar):
        if pattern.name in substitution:
            return substitute(substitution[pattern.name], substitution) == target
        substitution[pattern.name] = target
        return True
    if isinstance(pattern, TCon) and isinstance(target, TCon):
        return (
            pattern.name == target.name
            and len(pattern.args) == len(target.args)
            and all(
                _match(left, right, substitution)
                for left, right in zip(pattern.args, target.args)
            )
        )
    if isinstance(pattern, TFun) and isinstance(target, TFun):
        return _match(pattern.param, target.param, substitution) and _match(
            pattern.ret, target.ret, substitution
        )
    if isinstance(pattern, TRecord) and isinstance(target, TRecord):
        pattern_names = [name for name, _field in pattern.fields]
        target_names = [name for name, _field in target.fields]
        if set(pattern_names) != set(target_names):
            return False
        target_fields = dict(target.fields)
        return all(
            _match(field_type, target_fields[name], substitution)
            for name, field_type in pattern.fields
        )
    if isinstance(pattern, TProj) and isinstance(target, TProj):
        return (
            pattern.trait_name == target.trait_name
            and pattern.assoc_name == target.assoc_name
            and _match(pattern.target, target.target, substitution)
        )
    return pattern == target


def record_fields_distinct(term: TypeTerm) -> bool:
    """Report whether every record inside a term declares distinct field names."""
    if isinstance(term, TVar):
        return True
    if isinstance(term, TCon):
        return all(record_fields_distinct(argument) for argument in term.args)
    if isinstance(term, TFun):
        return record_fields_distinct(term.param) and record_fields_distinct(term.ret)
    if isinstance(term, TRecord):
        names = [name for name, _field in term.fields]
        return len(set(names)) == len(names) and all(
            record_fields_distinct(field_type) for _name, field_type in term.fields
        )
    assert isinstance(term, TProj)
    return record_fields_distinct(term.target)


def method_signature_distinct(signature: MethodSig) -> bool:
    """Report whether every record in a method signature has distinct field names."""
    return all(record_fields_distinct(param) for param in signature.params) and record_fields_distinct(
        signature.ret
    )


def canonical_trait(trait: TraitDef) -> str:
    """Render a trait declaration canonically for signature digesting."""
    methods = tuple(
        sorted(
            (
                (
                    signature.name,
                    tuple(repr(canonicalize_term(param)) for param in signature.params),
                    repr(canonicalize_term(signature.ret)),
                )
                for signature in trait.methods
            ),
            key=lambda entry: entry[0],
        )
    )
    return repr(
        (
            trait.name,
            trait.type_param,
            tuple(sorted(trait.supertraits)),
            methods,
            tuple(sorted(trait.assoc_types)),
        )
    )


def canonical_impl(implementation: TraitImpl) -> str:
    """Render a trait implementation canonically for signature digesting."""
    return repr((implementation.trait_name, repr(alpha_normalize_term(implementation.head))))


def signature_digest(
    bindings: Mapping[str, Scheme],
    type_decls: Sequence[str],
    traits: Sequence[TraitDef],
    impls: Sequence[TraitImpl],
) -> str:
    """Compute the exported signature digest of a checked module."""
    entries: list[str] = []
    for name in sorted(bindings):
        entries.append("binding:" + repr((name, repr(alpha_normalize_scheme(bindings[name])))))
    for declared in sorted(type_decls):
        entries.append("type:" + repr(declared))
    for trait in sorted(canonical_trait(entry) for entry in traits):
        entries.append("trait:" + trait)
    for implementation in sorted(canonical_impl(entry) for entry in impls):
        entries.append("impl:" + implementation)
    return "\n".join(entries)


@singleton
class TypeLinkerImpl(TypeLinker):
    """In-memory incremental type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._snapshots: dict[str, str] = {}
        self._trait_snapshots: dict[str, str] = {}
        self._schemes: dict[str, dict[str, Scheme]] = {}
        self._rechecks: dict[str, int] = {}
        self._dirty: set[str] = set()
        self._fresh_counter = 0

    # ------------------------------------------------------------------
    # Module lifecycle operations
    # ------------------------------------------------------------------

    @override
    @operation
    def register_module(self, module: ModuleDef) -> None:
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
        duplicate_import = self._duplicate_import(module)
        if duplicate_import is not None:
            raise MissingImportError(
                f"module '{module.module_id}' repeats import '{duplicate_import}'",
                module.module_id,
                duplicate_import,
            )
        self._require_known_imports(module)
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._rechecks[module.module_id] = 0
        self._dirty.add(module.module_id)

    @override
    @operation
    def update_module(self, module: ModuleDef) -> None:
        if module.module_id not in self._modules:
            raise UnknownModuleError(
                f"module '{module.module_id}' is not registered",
                module.module_id,
            )
        duplicate_import = self._duplicate_import(module)
        if duplicate_import is not None:
            raise MissingImportError(
                f"module '{module.module_id}' repeats import '{duplicate_import}'",
                module.module_id,
                duplicate_import,
            )
        self._require_known_imports(module)
        staged = dict(self._modules)
        staged[module.module_id] = module
        cycle = self._find_cycle(staged)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                f"module update introduces dependency cycle {cycle}",
                cycle,
            )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._dirty.add(module.module_id)
        for dependent in self._dependents(module.module_id):
            self._checked[dependent] = False

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module '{module_id}' is not registered",
                module_id,
            )
        for module in self._modules.values():
            if module.module_id != module_id and module_id in module.imports:
                raise MissingImportError(
                    f"module '{module_id}' is still imported by '{module.module_id}'",
                    module.module_id,
                    module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._rechecks[module_id]
        self._snapshots.pop(module_id, None)
        self._trait_snapshots.pop(module_id, None)
        self._schemes.pop(module_id, None)
        self._dirty.discard(module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        if not upserts and not removals:
            return WorkspaceReport((), (), 0)
        staged = dict(self._modules)
        removed_ids = set(removals)
        for removed in removals:
            if removed not in staged:
                raise UnknownModuleError(
                    f"module '{removed}' is not registered",
                    removed,
                )
        for module in staged.values():
            if module.module_id in removed_ids:
                continue
            for imported in module.imports:
                if imported in removed_ids:
                    raise MissingImportError(
                        f"module '{module.module_id}' still imports removed module '{imported}'",
                        module.module_id,
                        imported,
                    )
        for upsert in upserts:
            duplicate_import = self._duplicate_import(upsert)
            if duplicate_import is not None:
                raise MissingImportError(
                    f"module '{upsert.module_id}' repeats import '{duplicate_import}'",
                    upsert.module_id,
                    duplicate_import,
                )
        for removed in removals:
            del staged[removed]
        for upsert in upserts:
            staged[upsert.module_id] = upsert
        for module in staged.values():
            for imported in module.imports:
                if imported not in staged:
                    raise MissingImportError(
                        f"module '{module.module_id}' imports unknown module '{imported}'",
                        module.module_id,
                        imported,
                    )
        cycle = self._find_cycle(staged)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                f"workspace batch introduces dependency cycle {cycle}",
                cycle,
            )
        saved_modules = self._modules
        saved_checked = self._checked
        saved_rechecks = self._rechecks
        saved_snapshots = self._snapshots
        saved_trait_snapshots = self._trait_snapshots
        saved_schemes = self._schemes
        saved_dirty = self._dirty
        self._modules = staged
        self._checked = dict(self._checked)
        self._rechecks = dict(self._rechecks)
        self._snapshots = dict(self._snapshots)
        self._trait_snapshots = dict(self._trait_snapshots)
        self._schemes = dict(self._schemes)
        self._dirty = set(self._dirty)
        for removed in removals:
            self._checked.pop(removed, None)
            self._rechecks.pop(removed, None)
            self._snapshots.pop(removed, None)
            self._trait_snapshots.pop(removed, None)
            self._schemes.pop(removed, None)
            self._dirty.discard(removed)
        for upsert in upserts:
            self._checked[upsert.module_id] = False
            self._rechecks.setdefault(upsert.module_id, 0)
            self._dirty.add(upsert.module_id)
            for dependent in self._dependents(upsert.module_id):
                self._checked[dependent] = False
        try:
            return self._check_workspace()
        except Exception:
            self._modules = saved_modules
            self._checked = saved_checked
            self._rechecks = saved_rechecks
            self._snapshots = saved_snapshots
            self._trait_snapshots = saved_trait_snapshots
            self._schemes = saved_schemes
            self._dirty = saved_dirty
            raise

    @override
    @operation
    def check_workspace(self) -> WorkspaceReport:
        return self._check_workspace()

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        self._require_module(module_id)
        if not self._checked[module_id]:
            raise TypeCheckError(
                f"module '{module_id}' is not checked",
                module_id,
                binding_name,
            )
        schemes = self._schemes.get(module_id, {})
        if binding_name not in schemes:
            raise TypeCheckError(
                f"binding '{binding_name}' is not exported by '{module_id}'",
                module_id,
                binding_name,
            )
        return alpha_normalize_scheme(schemes[binding_name])

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        module = self._require_module(module_id)
        traits = self._visible_traits(module)
        if trait_name not in traits:
            raise TraitCoherenceError(
                f"trait '{trait_name}' is not visible in '{module_id}'",
                module_id,
                trait_name,
            )
        matches: list[TraitImpl] = []
        for implementation in self._visible_impls(module):
            if implementation.trait_name != trait_name:
                continue
            if self._heads_unify(implementation.head, target_type):
                matches.append(implementation)
        if len(matches) != 1:
            raise TraitCoherenceError(
                f"trait '{trait_name}' has {len(matches)} matching implementations",
                module_id,
                trait_name,
            )
        return matches[0]

    # ------------------------------------------------------------------
    # Test-only observability
    # ------------------------------------------------------------------

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        return tuple(sorted(self._modules))

    @override
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
        return self._require_module(module_id)

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        return self._checked.get(module_id, False)

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        return self._rechecks.get(module_id, 0)

    # ------------------------------------------------------------------
    # Incremental checking
    # ------------------------------------------------------------------

    def _check_workspace(self) -> WorkspaceReport:
        saved_checked = self._checked
        saved_rechecks = self._rechecks
        saved_snapshots = self._snapshots
        saved_trait_snapshots = self._trait_snapshots
        saved_schemes = self._schemes
        saved_dirty = self._dirty
        self._checked = dict(self._checked)
        self._rechecks = dict(self._rechecks)
        self._snapshots = dict(self._snapshots)
        self._trait_snapshots = dict(self._trait_snapshots)
        self._schemes = dict(self._schemes)
        self._dirty = set(self._dirty)
        try:
            return self._check_workspace_staged()
        except Exception:
            self._checked = saved_checked
            self._rechecks = saved_rechecks
            self._snapshots = saved_snapshots
            self._trait_snapshots = saved_trait_snapshots
            self._schemes = saved_schemes
            self._dirty = saved_dirty
            raise

    def _check_workspace_staged(self) -> WorkspaceReport:
        order = self._topological_order()
        invalidated = set(self._dirty) | {
            module_id
            for module_id in order
            if not self._checked[module_id] and module_id not in self._snapshots
        }
        trait_invalidated: set[str] = set()
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        total_bindings = 0
        for module_id in order:
            module = self._modules[module_id]
            upstream_changed = any(dependency in invalidated for dependency in module.imports)
            upstream_trait_changed = any(
                dependency in trait_invalidated for dependency in module.imports
            )
            certified = self._checked[module_id] or module_id in self._snapshots
            if (
                module_id not in self._dirty
                and certified
                and not upstream_changed
                and not upstream_trait_changed
            ):
                skipped_modules.append(module_id)
                continue
            self._check_module(module_id)
            self._rechecks[module_id] += 1
            checked_modules.append(module_id)
            total_bindings += len(module.bindings)
            digest = self._digest(module_id)
            trait_digest = self._trait_digest(module_id)
            trait_changed = trait_digest != self._trait_snapshots.get(module_id)
            if (
                digest == self._snapshots.get(module_id)
                and not upstream_changed
                and not upstream_trait_changed
            ):
                invalidated.discard(module_id)
            else:
                invalidated.add(module_id)
            if trait_changed or upstream_trait_changed:
                trait_invalidated.add(module_id)
                invalidated.add(module_id)
            self._snapshots[module_id] = digest
            self._trait_snapshots[module_id] = trait_digest
            self._checked[module_id] = True
            self._dirty.discard(module_id)
        return WorkspaceReport(tuple(checked_modules), tuple(skipped_modules), total_bindings)

    def _check_module(self, module_id: str) -> None:
        module = self._modules[module_id]
        self._check_coherence(module)
        self._schemes[module_id] = self._infer_module(module)

    def _digest(self, module_id: str) -> str:
        module = self._modules[module_id]
        return signature_digest(
            self._schemes.get(module_id, {}),
            module.type_decls,
            module.traits,
            module.impls,
        )

    def _trait_digest(self, module_id: str) -> str:
        module = self._modules[module_id]
        return signature_digest({}, module.type_decls, module.traits, module.impls)

    def _require_module(self, module_id: str) -> ModuleDef:
        module = self._modules.get(module_id)
        if module is None:
            raise UnknownModuleError(
                f"module '{module_id}' is not registered",
                module_id,
            )
        return module

    def _require_known_imports(self, module: ModuleDef) -> None:
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module '{module.module_id}' imports unknown module '{imported}'",
                    module.module_id,
                    imported,
                )

    @staticmethod
    def _duplicate_import(module: ModuleDef) -> str | None:
        seen: set[str] = set()
        for imported in module.imports:
            if imported in seen:
                return imported
            seen.add(imported)
        return None

    def _dependents(self, module_id: str) -> list[str]:
        found: set[str] = set()
        pending = [module_id]
        while pending:
            current = pending.pop()
            for module in self._modules.values():
                if current in module.imports and module.module_id not in found:
                    found.add(module.module_id)
                    pending.append(module.module_id)
        return sorted(found)

    def _topological_order(self) -> list[str]:
        remaining = {
            module_id: set(module.imports) for module_id, module in self._modules.items()
        }
        order: list[str] = []
        while remaining:
            ready = sorted(module_id for module_id, imports in remaining.items() if not imports)
            for module_id in ready:
                order.append(module_id)
                del remaining[module_id]
            satisfied = set(ready)
            for imports in remaining.values():
                imports -= satisfied
        return order

    def _find_cycle(self, modules: dict[str, ModuleDef]) -> tuple[str, ...] | None:
        visiting: set[str] = set()
        visited: set[str] = set()
        stack: list[str] = []

        def visit(module_id: str) -> tuple[str, ...] | None:
            if module_id in visited:
                return None
            if module_id in visiting:
                index = stack.index(module_id)
                return tuple(stack[index:])
            visiting.add(module_id)
            stack.append(module_id)
            for imported in modules[module_id].imports:
                cycle = visit(imported)
                if cycle is not None:
                    return cycle
            stack.pop()
            visiting.discard(module_id)
            visited.add(module_id)
            return None

        for module_id in sorted(modules):
            cycle = visit(module_id)
            if cycle is not None:
                return cycle
        return None

    # ------------------------------------------------------------------
    # Visibility
    # ------------------------------------------------------------------

    def _closure(self, module: ModuleDef) -> list[str]:
        seen: list[str] = []
        pending = [module.module_id]
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.append(current)
            pending.extend(self._modules[current].imports)
        return sorted(seen)

    def _visible_traits(self, module: ModuleDef) -> dict[str, TraitDef]:
        traits: dict[str, TraitDef] = {}
        for declared in module.traits:
            traits[declared.name] = declared
        for imported in module.imports:
            for declared in self._modules[imported].traits:
                traits[declared.name] = declared
        return traits

    def _visible_impls(self, module: ModuleDef) -> list[TraitImpl]:
        implementations: list[TraitImpl] = []
        for module_id in self._closure(module):
            implementations.extend(self._modules[module_id].impls)
        return implementations

    # ------------------------------------------------------------------
    # Trait coherence
    # ------------------------------------------------------------------

    def _check_coherence(self, module: ModuleDef) -> None:
        traits = self._visible_traits(module)
        self._check_trait_declarations(module, traits)
        self._check_supertrait_acyclic(module, traits)
        implementations = self._visible_impls(module)
        for implementation in implementations:
            self._check_impl(module, implementation, traits)
        self._check_overlap(module, implementations)
        self._check_entailment(module, implementations, traits)

    def _check_trait_declarations(self, module: ModuleDef, traits: dict[str, TraitDef]) -> None:
        for trait in traits.values():
            method_names = [signature.name for signature in trait.methods]
            if len(set(method_names)) != len(method_names):
                raise TraitCoherenceError(
                    f"trait '{trait.name}' declares duplicate methods",
                    module.module_id,
                    trait.name,
                )
            if len(set(trait.assoc_types)) != len(trait.assoc_types):
                raise TraitCoherenceError(
                    f"trait '{trait.name}' declares duplicate associated types",
                    module.module_id,
                    trait.name,
                )
            for supertrait in trait.supertraits:
                if supertrait not in traits:
                    raise TraitCoherenceError(
                        f"trait '{trait.name}' has unknown supertrait '{supertrait}'",
                        module.module_id,
                        trait.name,
                    )
            for signature in trait.methods:
                if not method_signature_distinct(signature):
                    raise TraitCoherenceError(
                        f"trait '{trait.name}' method '{signature.name}' repeats record fields",
                        module.module_id,
                        trait.name,
                    )

    def _check_supertrait_acyclic(self, module: ModuleDef, traits: dict[str, TraitDef]) -> None:
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(trait_name: str) -> None:
            if trait_name in visited:
                return
            if trait_name in visiting:
                raise TraitCoherenceError(
                    f"supertrait cycle reaches '{trait_name}'",
                    module.module_id,
                    trait_name,
                )
            visiting.add(trait_name)
            for supertrait in traits[trait_name].supertraits:
                visit(supertrait)
            visiting.discard(trait_name)
            visited.add(trait_name)

        for trait_name in sorted(traits):
            visit(trait_name)

    def _check_impl(
        self,
        module: ModuleDef,
        implementation: TraitImpl,
        traits: dict[str, TraitDef],
    ) -> None:
        if implementation.trait_name not in traits:
            if implementation in module.impls:
                self._check_orphan(module, implementation)
            return
        if not record_fields_distinct(implementation.head):
            raise TraitCoherenceError(
                f"implementation head for '{implementation.trait_name}' repeats record fields",
                module.module_id,
                implementation.trait_name,
            )
        head_vars = free_type_vars(implementation.head)
        for bound in implementation.bounds:
            if bound.trait_name not in traits:
                raise TraitCoherenceError(
                    f"implementation bound references unknown trait '{bound.trait_name}'",
                    module.module_id,
                    implementation.trait_name,
                )
            if not free_type_vars(bound.target) <= head_vars:
                raise TraitCoherenceError(
                    f"implementation bound for '{implementation.trait_name}' escapes its head",
                    module.module_id,
                    implementation.trait_name,
                )
            if not record_fields_distinct(bound.target):
                raise TraitCoherenceError(
                    f"implementation bound for '{implementation.trait_name}' repeats record fields",
                    module.module_id,
                    implementation.trait_name,
                )
        trait = traits[implementation.trait_name]
        assoc_names = [name for name, _term in implementation.assoc_bindings]
        if len(set(assoc_names)) != len(assoc_names) or set(assoc_names) != set(trait.assoc_types):
            raise TraitCoherenceError(
                f"implementation for '{implementation.trait_name}' binds the wrong associated types",
                module.module_id,
                implementation.trait_name,
            )
        for _name, term in implementation.assoc_bindings:
            if not record_fields_distinct(term):
                raise TraitCoherenceError(
                    f"implementation associated binding for '{implementation.trait_name}' repeats record fields",
                    module.module_id,
                    implementation.trait_name,
                )
        if implementation in module.impls:
            self._check_orphan(module, implementation)

    def _check_orphan(self, module: ModuleDef, implementation: TraitImpl) -> None:
        local_traits = {trait.name for trait in module.traits}
        if implementation.trait_name in local_traits:
            return
        if isinstance(implementation.head, TCon) and implementation.head.name in set(module.type_decls):
            return
        raise TraitCoherenceError(
            f"implementation of foreign trait '{implementation.trait_name}' is an orphan",
            module.module_id,
            implementation.trait_name,
        )

    def _check_overlap(self, module: ModuleDef, implementations: list[TraitImpl]) -> None:
        for index in range(len(implementations)):
            first = implementations[index]
            for second in implementations[index + 1 :]:
                if first.trait_name != second.trait_name:
                    continue
                if self._heads_unify(first.head, second.head):
                    raise TraitCoherenceError(
                        f"overlapping implementations of trait '{first.trait_name}'",
                        module.module_id,
                        first.trait_name,
                    )

    def _check_entailment(
        self,
        module: ModuleDef,
        implementations: list[TraitImpl],
        traits: dict[str, TraitDef],
    ) -> None:
        for implementation in implementations:
            if implementation.trait_name not in traits:
                continue
            for supertrait in traits[implementation.trait_name].supertraits:
                matched = False
                for candidate in implementations:
                    if candidate.trait_name != supertrait:
                        continue
                    freshened = self._freshen_impl(candidate)
                    substitution = match_head(freshened.head, implementation.head)
                    if substitution is None:
                        continue
                    matched = True
                    for bound in freshened.bounds:
                        instantiated = TraitConstraint(
                            bound.trait_name,
                            substitute(bound.target, substitution),
                        )
                        if not self._entailed(
                            instantiated,
                            implementation.bounds,
                            implementations,
                            traits,
                            set(),
                        ):
                            raise TraitCoherenceError(
                                f"supertrait bound of '{implementation.trait_name}' is not entailed",
                                module.module_id,
                                implementation.trait_name,
                            )
                    break
                if not matched:
                    raise TraitCoherenceError(
                        f"supertrait '{supertrait}' of '{implementation.trait_name}' has no implementation",
                        module.module_id,
                        implementation.trait_name,
                    )

    def _entailed(
        self,
        required: TraitConstraint,
        available: Sequence[TraitConstraint],
        implementations: Sequence[TraitImpl],
        traits: dict[str, TraitDef],
        visited: set[tuple[str, str]],
    ) -> bool:
        for bound in available:
            matched = bound.trait_name == required.trait_name
            if not matched and bound.trait_name in traits:
                matched = required.trait_name in self._supertrait_closure(
                    traits, bound.trait_name
                )
            if matched and unify(bound.target, required.target) is not None:
                return True
        key = (required.trait_name, repr(required.target))
        if key in visited:
            raise TraitCoherenceError(
                f"recursive bound discharge for trait '{required.trait_name}' does not terminate",
                "",
                required.trait_name,
            )
        visited.add(key)
        for candidate in implementations:
            if candidate.trait_name != required.trait_name:
                continue
            freshened = self._freshen_impl(candidate)
            substitution = match_head(freshened.head, required.target)
            if substitution is None:
                continue
            for bound in freshened.bounds:
                instantiated = TraitConstraint(
                    bound.trait_name,
                    substitute(bound.target, substitution),
                )
                if not self._entailed(
                    instantiated, available, implementations, traits, visited
                ):
                    return False
            return True
        return False

    # ------------------------------------------------------------------
    # Inference
    # ------------------------------------------------------------------

    def _fresh(self, prefix: str = "u") -> str:
        self._fresh_counter += 1
        return f"{prefix}{self._fresh_counter}"

    def _infer_module(self, module: ModuleDef) -> dict[str, Scheme]:
        names = [binding.name for binding in module.bindings]
        if len(set(names)) != len(names):
            duplicate = next(name for name in names if names.count(name) > 1)
            raise TypeCheckError(
                "module declares duplicate binding names",
                module.module_id,
                duplicate,
            )
        groups = self._binding_sccs(module.bindings)
        gamma: dict[str, Scheme] = {}
        for group in groups:
            group_names = {binding.name for binding in group}
            provisional = {name: TVar(self._fresh("m")) for name in group_names}
            group_env = dict(gamma)
            for name in group_names:
                group_env[name] = Scheme((), provisional[name])
            substitution: dict[str, TypeTerm] = {}
            binding_constraints: dict[str, list[TraitConstraint]] = {}
            for binding in group:
                constraints: list[TraitConstraint] = []
                inferred = self._infer(binding.expr, group_env, substitution, constraints, module)
                binding_constraints[binding.name] = constraints
                if not self._unify(provisional[binding.name], inferred, substitution, module):
                    raise TypeCheckError(
                        f"binding '{binding.name}' is recursively ill-typed",
                        module.module_id,
                        binding.name,
                    )
            for binding in group:
                inferred = substitute(provisional[binding.name], substitution)
                constraints = [
                    TraitConstraint(constraint.trait_name, substitute(constraint.target, substitution))
                    for constraint in binding_constraints[binding.name]
                ]
                gamma[binding.name] = self._scheme_for(module, binding, inferred, constraints, gamma)
        return gamma

    def _scheme_for(
        self,
        module: ModuleDef,
        binding: BindingDef,
        inferred: TypeTerm,
        constraints: Sequence[TraitConstraint],
        gamma: dict[str, Scheme],
    ) -> Scheme:
        reduced = self._reduce_constraints(
            [(constraint.trait_name, constraint.target) for constraint in constraints],
            module,
        )
        reduced_constraints = tuple(
            TraitConstraint(trait_name, target) for trait_name, target in reduced
        )
        if self._is_value(binding.expr):
            environment_vars = self._environment_vars(gamma)
            body_vars = free_type_vars(inferred)
            quantified = (
                body_vars | free_type_vars_in_constraints(reduced_constraints)
            ) - environment_vars
            return alpha_normalize_scheme(
                Scheme(tuple(sorted(quantified)), inferred, reduced_constraints)
            )
        ungeneralized = free_type_vars(inferred) - self._environment_vars(gamma)
        if ungeneralized:
            raise TypeCheckError(
                f"binding '{binding.name}' is expansive and leaves type variables ungeneralized",
                module.module_id,
                binding.name,
            )
        return alpha_normalize_scheme(Scheme((), inferred))

    @staticmethod
    def _environment_vars(gamma: dict[str, Scheme]) -> set[str]:
        variables: set[str] = set()
        for scheme in gamma.values():
            variables |= free_type_vars_in_scheme(scheme)
        return variables

    def _binding_sccs(self, bindings: Sequence[BindingDef]) -> list[list[BindingDef]]:
        by_name = {binding.name: binding for binding in bindings}
        references = {
            binding.name: sorted(
                {reference for reference in self._referenced_names(binding.expr) if reference in by_name}
            )
            for binding in bindings
        }
        index_counter = [0]
        indexes: dict[str, int] = {}
        lowlinks: dict[str, int] = {}
        stack: list[str] = []
        on_stack: set[str] = set()
        groups: list[list[BindingDef]] = []

        def strong_connect(name: str) -> None:
            indexes[name] = index_counter[0]
            lowlinks[name] = index_counter[0]
            index_counter[0] += 1
            stack.append(name)
            on_stack.add(name)
            for reference in references[name]:
                if reference not in indexes:
                    strong_connect(reference)
                    lowlinks[name] = min(lowlinks[name], lowlinks[reference])
                elif reference in on_stack:
                    lowlinks[name] = min(lowlinks[name], indexes[reference])
            if lowlinks[name] == indexes[name]:
                component: list[str] = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == name:
                        break
                component.sort()
                groups.append([by_name[member] for member in component])

        for binding in bindings:
            if binding.name not in indexes:
                strong_connect(binding.name)
        return groups

    def _referenced_names(self, expr: Expr) -> set[str]:
        if isinstance(expr, Var):
            return {expr.name}
        if isinstance(expr, Lit):
            return set()
        if isinstance(expr, Lam):
            return self._referenced_names(expr.body)
        if isinstance(expr, App):
            return self._referenced_names(expr.func) | self._referenced_names(expr.arg)
        if isinstance(expr, Let):
            return self._referenced_names(expr.value) | self._referenced_names(expr.body)
        if isinstance(expr, Record):
            names: set[str] = set()
            for _field, value in expr.fields:
                names |= self._referenced_names(value)
            return names
        if isinstance(expr, FieldAccess):
            return self._referenced_names(expr.target)
        method_call = cast(TraitMethodCall, expr)
        names = self._referenced_names(method_call.receiver)
        for argument in method_call.args:
            names |= self._referenced_names(argument)
        return names

    def _infer(
        self,
        expr: Expr,
        environment: dict[str, Scheme],
        substitution: dict[str, TypeTerm],
        constraints: list[TraitConstraint],
        module: ModuleDef,
    ) -> TypeTerm:
        if isinstance(expr, Var):
            return self._infer_variable(expr, environment, substitution, constraints, module)
        if isinstance(expr, Lit):
            return TCon(expr.kind, ())
        if isinstance(expr, Lam):
            parameter_type = TVar(self._fresh("a"))
            extended = dict(environment)
            extended[expr.param] = Scheme((), parameter_type)
            body_type = self._infer(expr.body, extended, substitution, constraints, module)
            return TFun(substitute(parameter_type, substitution), body_type)
        if isinstance(expr, App):
            function_type = self._infer(expr.func, environment, substitution, constraints, module)
            argument_variable = TVar(self._fresh("a"))
            result_variable = TVar(self._fresh("r"))
            if not self._unify(
                function_type,
                TFun(argument_variable, result_variable),
                substitution,
                module,
            ):
                raise TypeCheckError(
                    "application target is not a function",
                    module.module_id,
                    "",
                )
            argument_type = self._infer(expr.arg, environment, substitution, constraints, module)
            if not self._unify(argument_variable, argument_type, substitution, module):
                raise TypeCheckError(
                    "application argument does not match parameter type",
                    module.module_id,
                    "",
                )
            return substitute(result_variable, substitution)
        if isinstance(expr, Let):
            start = len(constraints)
            value_type = self._infer(expr.value, environment, substitution, constraints, module)
            scheme = self._let_scheme(
                expr, value_type, constraints, start, environment, module
            )
            extended = dict(environment)
            extended[expr.name] = scheme
            return self._infer(expr.body, extended, substitution, constraints, module)
        if isinstance(expr, Record):
            fields = tuple(
                (field, self._infer(value, environment, substitution, constraints, module))
                for field, value in expr.fields
            )
            return TRecord(fields)
        if isinstance(expr, FieldAccess):
            target_type = self._infer(expr.target, environment, substitution, constraints, module)
            return self._infer_field(target_type, expr.field_name, substitution, module)
        return self._infer_method_call(
            cast(TraitMethodCall, expr),
            environment,
            substitution,
            constraints,
            module,
        )

    def _infer_variable(
        self,
        expr: Var,
        environment: dict[str, Scheme],
        substitution: dict[str, TypeTerm],
        constraints: list[TraitConstraint],
        module: ModuleDef,
    ) -> TypeTerm:
        if "." in expr.name:
            qualifier, _separator, name = expr.name.partition(".")
            return self._imported_type(qualifier, name, module, substitution)
        if expr.name in environment:
            inferred, emitted = instantiate(environment[expr.name], lambda: self._fresh("i"))
            constraints.extend(emitted)
            return substitute(inferred, substitution)
        for imported in module.imports:
            schemes = self._schemes.get(imported, {})
            if expr.name in schemes:
                inferred, emitted = instantiate(schemes[expr.name], lambda: self._fresh("i"))
                constraints.extend(emitted)
                return substitute(inferred, substitution)
        raise TypeCheckError(
            f"unbound variable '{expr.name}'",
            module.module_id,
            expr.name,
        )

    def _imported_type(
        self,
        qualifier: str,
        name: str,
        module: ModuleDef,
        substitution: dict[str, TypeTerm],
    ) -> TypeTerm:
        if qualifier not in module.imports:
            raise TypeCheckError(
                f"module '{qualifier}' is not imported",
                module.module_id,
                f"{qualifier}.{name}",
            )
        schemes = self._schemes.get(qualifier, {})
        if name not in schemes:
            raise TypeCheckError(
                f"module '{qualifier}' does not export '{name}'",
                module.module_id,
                f"{qualifier}.{name}",
            )
        inferred, _emitted = instantiate(schemes[name], lambda: self._fresh("i"))
        return substitute(inferred, substitution)

    def _let_scheme(
        self,
        expr: Let,
        value_type: TypeTerm,
        constraints: list[TraitConstraint],
        start: int,
        environment: dict[str, Scheme],
        module: ModuleDef,
    ) -> Scheme:
        reduced = self._reduce_constraints(
            [(constraint.trait_name, constraint.target) for constraint in constraints[start:]],
            module,
        )
        del constraints[start:]
        reduced_constraints = tuple(TraitConstraint(trait, target) for trait, target in reduced)
        if self._is_value(expr.value):
            environment_vars = self._environment_vars(environment)
            quantified = (
                free_type_vars(value_type) | free_type_vars_in_constraints(reduced_constraints)
            ) - environment_vars
            return alpha_normalize_scheme(
                Scheme(tuple(sorted(quantified)), value_type, reduced_constraints)
            )
        return alpha_normalize_scheme(Scheme((), value_type))

    def _is_value(self, expr: Expr) -> bool:
        if isinstance(expr, (Var, Lit, Lam)):
            return True
        if isinstance(expr, Record):
            return all(self._is_value(value) for _field, value in expr.fields)
        if isinstance(expr, Let):
            return self._is_value(expr.value) and self._is_value(expr.body)
        return False

    def _infer_field(
        self,
        target_type: TypeTerm,
        field_name: str,
        substitution: dict[str, TypeTerm],
        module: ModuleDef,
    ) -> TypeTerm:
        resolved = substitute(target_type, substitution)
        if isinstance(resolved, TVar):
            field_type = TVar(self._fresh("a"))
            self._unify(resolved, TRecord(((field_name, field_type),)), substitution, module)
            return substitute(field_type, substitution)
        if isinstance(resolved, TRecord):
            for name, field_type in resolved.fields:
                if name == field_name:
                    return substitute(field_type, substitution)
            raise TypeCheckError(
                f"record has no field '{field_name}'",
                module.module_id,
                field_name,
            )
        raise TypeCheckError(
            f"field '{field_name}' is selected from a non-record type",
            module.module_id,
            field_name,
        )

    def _infer_method_call(
        self,
        expr: TraitMethodCall,
        environment: dict[str, Scheme],
        substitution: dict[str, TypeTerm],
        constraints: list[TraitConstraint],
        module: ModuleDef,
    ) -> TypeTerm:
        traits = self._visible_traits(module)
        if expr.trait_name not in traits:
            raise TypeCheckError(
                f"trait '{expr.trait_name}' is not visible",
                module.module_id,
                expr.method_name,
            )
        trait = traits[expr.trait_name]
        signature: MethodSig | None = None
        for method in trait.methods:
            if method.name == expr.method_name:
                signature = method
                break
        if signature is None:
            raise TypeCheckError(
                f"trait '{expr.trait_name}' has no method '{expr.method_name}'",
                module.module_id,
                expr.method_name,
            )
        parameters, return_type, type_parameter = self._instantiate_signature(
            signature, trait.type_param
        )
        receiver_type = self._infer(expr.receiver, environment, substitution, constraints, module)
        constraints.append(
            TraitConstraint(expr.trait_name, substitute(receiver_type, substitution))
        )
        self._unify(receiver_type, type_parameter, substitution, module)
        if len(expr.args) != len(parameters):
            raise TypeCheckError(
                f"trait method '{expr.method_name}' arity mismatch",
                module.module_id,
                expr.method_name,
            )
        for argument, parameter_type in zip(expr.args, parameters):
            argument_type = self._infer(argument, environment, substitution, constraints, module)
            if not self._unify(parameter_type, argument_type, substitution, module):
                raise TypeCheckError(
                    f"trait method '{expr.method_name}' argument mismatch",
                    module.module_id,
                    expr.method_name,
                )
        return substitute(return_type, substitution)

    def _instantiate_signature(
        self,
        signature: MethodSig,
        type_parameter: str,
    ) -> tuple[tuple[TypeTerm, ...], TypeTerm, TypeTerm]:
        variables: list[str] = [type_parameter]
        for parameter in signature.params:
            for name in first_appearance_vars(parameter):
                if name not in variables:
                    variables.append(name)
        for name in first_appearance_vars(signature.ret):
            if name not in variables:
                variables.append(name)
        mapping = {name: TVar(self._fresh("s")) for name in variables}
        parameters = tuple(substitute(parameter, mapping) for parameter in signature.params)
        return_type = substitute(signature.ret, mapping)
        return parameters, return_type, mapping[type_parameter]

    # ------------------------------------------------------------------
    # Constraint reduction and unification helpers
    # ------------------------------------------------------------------

    def _reduce_constraints(
        self,
        constraints: Sequence[tuple[str, TypeTerm]],
        module: ModuleDef,
    ) -> list[tuple[str, TypeTerm]]:
        traits = self._visible_traits(module)
        implementations = self._visible_impls(module)
        reduced: list[tuple[str, TypeTerm]] = []
        pending: list[tuple[str, TypeTerm, int]] = [
            (trait_name, target, 0) for trait_name, target in constraints
        ]
        visited: set[tuple[str, str]] = set()
        while pending:
            trait_name, target, depth = pending.pop(0)
            if depth > MAX_REDUCTION_DEPTH:
                raise TraitCoherenceError(
                    f"constraint reduction for '{trait_name}' exceeds the depth bound",
                    module.module_id,
                    trait_name,
                )
            normalized = self._normalize_projection(target, module, implementations, set())
            if isinstance(normalized, TVar):
                reduced.append((trait_name, normalized))
                continue
            key = (trait_name, repr(normalized))
            if key in visited:
                raise TraitCoherenceError(
                    f"constraint reduction for '{trait_name}' does not terminate",
                    module.module_id,
                    trait_name,
                )
            visited.add(key)
            match = self._match_impl(trait_name, normalized, implementations)
            if match is None:
                raise TraitCoherenceError(
                    f"constraint on '{trait_name}' has no visible implementation",
                    module.module_id,
                    trait_name,
                )
            implementation, substitution = match
            for bound in implementation.bounds:
                pending.append(
                    (bound.trait_name, substitute(bound.target, substitution), depth + 1)
                )
        result: list[tuple[str, TypeTerm]] = []
        for trait_name, target in reduced:
            redundant = False
            for other_trait, other_target in reduced:
                if other_target == target and other_trait in traits:
                    if trait_name in self._supertrait_closure(traits, other_trait):
                        redundant = True
                        break
            if not redundant and (trait_name, target) not in result:
                result.append((trait_name, target))
        return result

    def _supertrait_closure(self, traits: dict[str, TraitDef], trait_name: str) -> set[str]:
        found: set[str] = set()
        pending = list(traits[trait_name].supertraits)
        while pending:
            current = pending.pop()
            if current in found:
                continue
            found.add(current)
            pending.extend(traits[current].supertraits)
        return found

    def _match_impl(
        self,
        trait_name: str,
        target: TypeTerm,
        implementations: Sequence[TraitImpl],
    ) -> tuple[TraitImpl, dict[str, TypeTerm]] | None:
        for implementation in implementations:
            if implementation.trait_name != trait_name:
                continue
            freshened = self._freshen_impl(implementation)
            substitution = match_head(freshened.head, target)
            if substitution is not None:
                return freshened, substitution
        return None

    def _normalize_projection(
        self,
        term: TypeTerm,
        module: ModuleDef,
        implementations: Sequence[TraitImpl],
        visited: set[tuple[str, str, str]],
    ) -> TypeTerm:
        if isinstance(term, TVar):
            return term
        if isinstance(term, TCon):
            return TCon(
                term.name,
                tuple(
                    self._normalize_projection(argument, module, implementations, visited)
                    for argument in term.args
                ),
            )
        if isinstance(term, TFun):
            return TFun(
                self._normalize_projection(term.param, module, implementations, visited),
                self._normalize_projection(term.ret, module, implementations, visited),
            )
        if isinstance(term, TRecord):
            return TRecord(
                tuple(
                    (
                        name,
                        self._normalize_projection(field_type, module, implementations, visited),
                    )
                    for name, field_type in term.fields
                )
            )
        assert isinstance(term, TProj)
        target = self._normalize_projection(term.target, module, implementations, visited)
        for implementation in implementations:
            if implementation.trait_name != term.trait_name:
                continue
            freshened = self._freshen_impl(implementation)
            substitution = match_head(freshened.head, target)
            if substitution is None:
                continue
            binding = dict(freshened.assoc_bindings)
            if term.assoc_name not in binding:
                return TProj(target, term.trait_name, term.assoc_name)
            key = (term.trait_name, term.assoc_name, repr(target))
            if key in visited:
                raise TraitCoherenceError(
                    f"associated type '{term.assoc_name}' normalizes cyclically",
                    module.module_id,
                    term.trait_name,
                )
            resolved = substitute(binding[term.assoc_name], substitution)
            return self._normalize_projection(
                resolved,
                module,
                implementations,
                visited | {key},
            )
        return TProj(target, term.trait_name, term.assoc_name)

    def _unify(
        self,
        left: TypeTerm,
        right: TypeTerm,
        substitution: dict[str, TypeTerm],
        module: ModuleDef,
    ) -> bool:
        implementations = self._visible_impls(module)
        resolved_left = self._normalize_projection(
            substitute(left, substitution),
            module,
            implementations,
            set(),
        )
        resolved_right = self._normalize_projection(
            substitute(right, substitution),
            module,
            implementations,
            set(),
        )
        result = unify(resolved_left, resolved_right)
        if result is None:
            return False
        for name, term in result.items():
            substitution[name] = term
        return True

    def _freshen_impl(self, implementation: TraitImpl) -> TraitImpl:
        terms: list[TypeTerm] = [implementation.head]
        terms.extend(bound.target for bound in implementation.bounds)
        terms.extend(term for _name, term in implementation.assoc_bindings)
        names: list[str] = []
        for term in terms:
            for name in first_appearance_vars(term):
                if name not in names:
                    names.append(name)
        mapping = {name: TVar(self._fresh("h")) for name in names}
        return TraitImpl(
            implementation.trait_name,
            substitute(implementation.head, mapping),
            tuple(
                TraitConstraint(bound.trait_name, substitute(bound.target, mapping))
                for bound in implementation.bounds
            ),
            tuple(
                (name, substitute(term, mapping))
                for name, term in implementation.assoc_bindings
            ),
        )

    def _freshen_head(self, head: TypeTerm) -> TypeTerm:
        mapping = {name: TVar(self._fresh("h")) for name in first_appearance_vars(head)}
        return substitute(head, mapping)

    def _heads_unify(self, left: TypeTerm, right: TypeTerm) -> bool:
        return unify(self._freshen_head(left), self._freshen_head(right)) is not None

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T02:05:01Z
# LAST_CHANGED: 2026-11-21T02:03:52Z
# CHANGES:
# - [2026-11-21T02:03:52Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T02:03:52Z
# CROSS_QA_A_AUDIT: 2026-11-21T02:05:01Z
# CROSS_QA_B_AUDIT: 2026-11-21T02:05:03Z
# PRE_REQ_AUDIT: 2026-11-21T02:03:59Z
# QA_AUDIT: 2026-11-21T02:03:52Z
# --- END AUTOFAB METADATA ---

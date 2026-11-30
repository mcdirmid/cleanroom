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
"""Low-level interface for incremental Hindley-Milner type checking and linking."""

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

    def __str__(self) -> str:
        return self.message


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
    """Raised when a module declares an unregistered import or a required module is still imported."""

    module_id: str
    missing_import: str


@data_type
@dataclass(frozen=True)
class TypeCheckError(TypeLinkError):
    """Raised when Hindley-Milner type inference, unification, or binding lookup fails."""

    module_id: str
    binding_name: str


@data_type
@dataclass(frozen=True)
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
# LAST_CLEANED: 2026-11-21T01:06:27Z
# LAST_CHANGED: 2026-11-21T01:06:27Z
# CHANGES:
# - [2026-11-21T01:06:27Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:06:27Z
# QA_AUDIT: 2026-11-21T01:06:27Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""External boundary specification for the type linking and inference laws.

This module declares no standalone library surface. The external component
specifies the declarative mathematical laws that the implementation component
realizes directly: substitution congruence and unify with the occurs check,
associated type projection normalization, free type variable collection,
let-polymorphic generalization under the value restriction, trait coherence
and supertrait entailment, and the exported signature digest used for
incremental early cutoff.
"""

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T01:06:27Z
# LAST_CHANGED: 2026-11-21T01:06:27Z
# CHANGES:
# - [2026-11-21T01:06:27Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:06:27Z
# QA_AUDIT: 2026-11-21T01:06:27Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from typing import Collection, Mapping, Sequence

from support.lib.framework import override
from support.lib.lifecycle import singleton

from . import type_link_old


_MaxDepth = 64


class _FreshSupply:
    """Allocates fresh type variable names for instantiation and freshening."""

    def __init__(self) -> None:
        self._counter = 0

    def fresh(self) -> str:
        """Return an unused type variable name."""
        self._counter += 1
        return f"_{self._counter}"


class _LinkState:
    """Mutable workspace records shared by incremental checking phases."""

    def __init__(self) -> None:
        self.modules: dict[str, type_link_old.ModuleDef] = {}
        self.checked: dict[str, bool] = {}
        self.snapshots: dict[str, dict[str, type_link_old.Scheme]] = {}
        self.digests: dict[str, object] = {}
        self.trait_digests: dict[str, object] = {}
        self.recheck_counts: dict[str, int] = {}
        self.own_dirty: set[str] = set()

    def clone(self) -> _LinkState:
        """Return an independent copy of the workspace records."""
        copy = _LinkState()
        copy.modules = dict(self.modules)
        copy.checked = dict(self.checked)
        copy.snapshots = dict(self.snapshots)
        copy.digests = dict(self.digests)
        copy.trait_digests = dict(self.trait_digests)
        copy.recheck_counts = dict(self.recheck_counts)
        copy.own_dirty = set(self.own_dirty)
        return copy


def _apply(substitution: Mapping[str, type_link_old.TypeTerm], term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Substitute bound type variables homomorphically over a type term."""
    if isinstance(term, type_link_old.TVar):
        replacement = substitution.get(term.name)
        if replacement is None:
            return term
        return _apply(substitution, replacement)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_apply(substitution, arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_apply(substitution, term.param), _apply(substitution, term.ret))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _apply(substitution, field_type)) for name, field_type in term.fields)
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _apply(substitution, term.target),
            term.trait_name,
            term.assoc_name,
        )
    raise AssertionError("unhandled type term")


def _rename_vars(
    mapping: Mapping[str, type_link_old.TypeTerm],
    term: type_link_old.TypeTerm,
) -> type_link_old.TypeTerm:
    """Rename variables once without following chained mappings."""
    if isinstance(term, type_link_old.TVar):
        return mapping.get(term.name, term)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_rename_vars(mapping, arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _rename_vars(mapping, term.param), _rename_vars(mapping, term.ret)
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _rename_vars(mapping, field_type)) for name, field_type in term.fields)
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _rename_vars(mapping, term.target), term.trait_name, term.assoc_name
        )
    raise AssertionError("unhandled type term")


def _ftv(term: type_link_old.TypeTerm) -> set[str]:
    """Collect the free type variable names occurring in a type term."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        names: set[str] = set()
        for arg in term.args:
            names |= _ftv(arg)
        return names
    if isinstance(term, type_link_old.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link_old.TRecord):
        names = set()
        for _, field_type in term.fields:
            names |= _ftv(field_type)
        return names
    if isinstance(term, type_link_old.TProj):
        return _ftv(term.target)
    raise AssertionError("unhandled type term")


def _occurs(name: str, term: type_link_old.TypeTerm) -> bool:
    """Return whether a type variable occurs anywhere inside a type term."""
    return name in _ftv(term)


def _unify(
    substitution: dict[str, type_link_old.TypeTerm],
    left: type_link_old.TypeTerm,
    right: type_link_old.TypeTerm,
) -> bool:
    """Extend a substitution so two type terms become structurally identical."""
    left = _apply(substitution, left)
    right = _apply(substitution, right)
    if isinstance(left, type_link_old.TVar) and isinstance(right, type_link_old.TVar):
        if left.name == right.name:
            return True
        substitution[left.name] = right
        return True
    if isinstance(left, type_link_old.TVar):
        # The occurs check forbids cyclic or infinite bindings.
        if _occurs(left.name, right):
            return False
        substitution[left.name] = right
        return True
    if isinstance(right, type_link_old.TVar):
        if _occurs(right.name, left):
            return False
        substitution[right.name] = left
        return True
    if isinstance(left, type_link_old.TCon) and isinstance(right, type_link_old.TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            return False
        for left_arg, right_arg in zip(left.args, right.args):
            if not _unify(substitution, left_arg, right_arg):
                return False
        return True
    if isinstance(left, type_link_old.TFun) and isinstance(right, type_link_old.TFun):
        if not _unify(substitution, left.param, right.param):
            return False
        return _unify(substitution, left.ret, right.ret)
    if isinstance(left, type_link_old.TRecord) and isinstance(right, type_link_old.TRecord):
        left_fields = dict(left.fields)
        right_fields = dict(right.fields)
        # Duplicate field names make a record malformed, so unification fails.
        if len(left_fields) != len(left.fields) or len(right_fields) != len(right.fields):
            return False
        if set(left_fields) != set(right_fields):
            return False
        for name in sorted(left_fields):
            if not _unify(substitution, left_fields[name], right_fields[name]):
                return False
        return True
    if isinstance(left, type_link_old.TProj) and isinstance(right, type_link_old.TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            return False
        return _unify(substitution, left.target, right.target)
    return False


def _freshen(term: type_link_old.TypeTerm, supply: _FreshSupply) -> type_link_old.TypeTerm:
    """Rename every type variable in a term to a distinct fresh variable."""
    mapping: dict[str, type_link_old.TypeTerm] = {}

    def rename(current: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        if isinstance(current, type_link_old.TVar):
            replacement = mapping.get(current.name)
            if replacement is None:
                replacement = type_link_old.TVar(supply.fresh())
                mapping[current.name] = replacement
            return replacement
        if isinstance(current, type_link_old.TCon):
            return type_link_old.TCon(current.name, tuple(rename(arg) for arg in current.args))
        if isinstance(current, type_link_old.TFun):
            return type_link_old.TFun(rename(current.param), rename(current.ret))
        if isinstance(current, type_link_old.TRecord):
            return type_link_old.TRecord(
                tuple((name, rename(field_type)) for name, field_type in current.fields)
            )
        if isinstance(current, type_link_old.TProj):
            return type_link_old.TProj(rename(current.target), current.trait_name, current.assoc_name)
        raise AssertionError("unhandled type term")

    return rename(term)


def _match(
    pattern: type_link_old.TypeTerm,
    value: type_link_old.TypeTerm,
) -> dict[str, type_link_old.TypeTerm] | None:
    """Match a pattern type term against a value term by unification."""
    matched: dict[str, type_link_old.TypeTerm] = {}
    if _unify(matched, pattern, value):
        return matched
    return None


def _var_order(term: type_link_old.TypeTerm) -> list[str]:
    """List type variable names in first-appearance pre-order over a term."""
    result: list[str] = []

    def visit(current: type_link_old.TypeTerm) -> None:
        if isinstance(current, type_link_old.TVar):
            if current.name not in result:
                result.append(current.name)
            return
        if isinstance(current, type_link_old.TCon):
            for arg in current.args:
                visit(arg)
            return
        if isinstance(current, type_link_old.TFun):
            visit(current.param)
            visit(current.ret)
            return
        if isinstance(current, type_link_old.TRecord):
            for name, field_type in sorted(current.fields, key=lambda field: field[0]):
                visit(field_type)
            return
        if isinstance(current, type_link_old.TProj):
            visit(current.target)
            return
        raise AssertionError("unhandled type term")

    visit(term)
    return result


def _canonical_type(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Sort record fields and canonicalize nested type terms."""
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_canonical_type(arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_canonical_type(term.param), _canonical_type(term.ret))
    if isinstance(term, type_link_old.TRecord):
        fields = tuple(
            sorted(
                ((name, _canonical_type(field_type)) for name, field_type in term.fields),
                key=lambda field: field[0],
            )
        )
        return type_link_old.TRecord(fields)
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(_canonical_type(term.target), term.trait_name, term.assoc_name)
    return term


def _type_key(term: type_link_old.TypeTerm) -> str:
    """Produce a deterministic textual key for a type term."""
    if isinstance(term, type_link_old.TVar):
        return "v:" + term.name
    if isinstance(term, type_link_old.TCon):
        return "c:" + term.name + "(" + ",".join(_type_key(arg) for arg in term.args) + ")"
    if isinstance(term, type_link_old.TFun):
        return "f:" + _type_key(term.param) + "->" + _type_key(term.ret)
    if isinstance(term, type_link_old.TRecord):
        fields = sorted(term.fields, key=lambda field: field[0])
        return "r{" + ";".join(name + ":" + _type_key(field_type) for name, field_type in fields) + "}"
    if isinstance(term, type_link_old.TProj):
        return "p:" + term.trait_name + "." + term.assoc_name + "<" + _type_key(term.target) + ">"
    raise AssertionError("unhandled type term")


def _canonical_constraints(
    constraints: Sequence[type_link_old.TraitConstraint],
) -> tuple[type_link_old.TraitConstraint, ...]:
    """Canonicalize, sort, and deduplicate a sequence of trait constraints."""
    canonical: dict[tuple[str, str], type_link_old.TraitConstraint] = {}
    for constraint in constraints:
        target = _canonical_type(constraint.target)
        key = (constraint.trait_name, _type_key(target))
        canonical[key] = type_link_old.TraitConstraint(constraint.trait_name, target)
    ordered = sorted(canonical.values(), key=lambda item: (item.trait_name, _type_key(item.target)))
    return tuple(ordered)


def _normalize_head(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Canonicalize a type term and rename its variables in first-appearance order."""
    canonical = _canonical_type(term)
    mapping = {name: type_link_old.TVar(f"t{index}") for index, name in enumerate(_var_order(canonical))}
    return _rename_vars(mapping, canonical)


def _normalize_scheme(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    """Canonicalize a scheme and rename quantified variables in appearance order."""
    body = _canonical_type(scheme.body)
    constraints = _canonical_constraints(scheme.constraints)
    order = _var_order(body)
    mapping = {name: type_link_old.TVar(f"t{index}") for index, name in enumerate(order)}
    quantified = tuple(f"t{index}" for index in range(len(order)))
    return type_link_old.Scheme(
        quantified,
        _rename_vars(mapping, body),
        tuple(
            type_link_old.TraitConstraint(item.trait_name, _rename_vars(mapping, item.target))
            for item in constraints
        ),
    )


def _canonical_trait_def(trait: type_link_old.TraitDef) -> type_link_old.TraitDef:
    """Canonicalize a trait definition for signature digest comparison."""
    methods = tuple(
        type_link_old.MethodSig(
            method.name,
            tuple(_canonical_type(param) for param in method.params),
            _canonical_type(method.ret),
        )
        for method in sorted(trait.methods, key=lambda method: method.name)
    )
    return type_link_old.TraitDef(
        trait.name,
        trait.type_param,
        tuple(sorted(trait.supertraits)),
        methods,
        tuple(sorted(trait.assoc_types)),
    )


def _trait_digest(module: type_link_old.ModuleDef) -> tuple[object, object]:
    """Compute the trait declaration and implementation portion of a signature digest."""
    traits = tuple(sorted((_canonical_trait_def(trait) for trait in module.traits), key=repr))
    impls = tuple(
        sorted(
            ((impl.trait_name, _normalize_head(impl.head)) for impl in module.impls),
            key=lambda item: (item[0], _type_key(item[1])),
        )
    )
    return (traits, impls)


def _signature_digest(
    module: type_link_old.ModuleDef,
    schemes: dict[str, type_link_old.Scheme],
) -> object:
    """Compute the exported signature digest of a checked module."""
    bindings = tuple(
        sorted(
            ((name, _normalize_scheme(scheme)) for name, scheme in schemes.items()),
            key=lambda item: item[0],
        )
    )
    traits, impls = _trait_digest(module)
    return (bindings, tuple(sorted(module.type_decls)), traits, impls)


def _record_has_duplicates(term: type_link_old.TypeTerm) -> bool:
    """Detect duplicate record field names anywhere inside a type term."""
    if isinstance(term, type_link_old.TCon):
        return any(_record_has_duplicates(arg) for arg in term.args)
    if isinstance(term, type_link_old.TFun):
        return _record_has_duplicates(term.param) or _record_has_duplicates(term.ret)
    if isinstance(term, type_link_old.TRecord):
        names = [name for name, _ in term.fields]
        if len(set(names)) != len(names):
            return True
        return any(_record_has_duplicates(field_type) for _, field_type in term.fields)
    if isinstance(term, type_link_old.TProj):
        return _record_has_duplicates(term.target)
    return False


def _closure(state: _LinkState, module_id: str) -> list[str]:
    """List a module and all modules reachable through its imports."""
    seen: list[str] = []
    pending = [module_id]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.append(current)
        pending.extend(state.modules[current].imports)
    return seen


def _direct_trait_map(state: _LinkState, module_id: str) -> dict[str, type_link_old.TraitDef]:
    """Collect traits visible to a module from itself and its direct imports."""
    module = state.modules[module_id]
    traits: dict[str, type_link_old.TraitDef] = {}
    for imported in module.imports:
        for trait in state.modules[imported].traits:
            traits[trait.name] = trait
    for trait in module.traits:
        traits[trait.name] = trait
    return traits


def _closure_trait_map(state: _LinkState, module_id: str) -> dict[str, type_link_old.TraitDef]:
    """Collect all trait declarations across a module's transitive import closure."""
    traits: dict[str, type_link_old.TraitDef] = {}
    for member in _closure(state, module_id):
        for trait in state.modules[member].traits:
            if trait.name not in traits:
                traits[trait.name] = trait
    return traits


def _visible_impls(state: _LinkState, module_id: str) -> list[tuple[str, type_link_old.TraitImpl]]:
    """Collect trait implementations across a module's transitive import closure."""
    impls: list[tuple[str, type_link_old.TraitImpl]] = []
    for member in _closure(state, module_id):
        for impl in state.modules[member].impls:
            impls.append((member, impl))
    return impls


def _supertrait_names(traits: dict[str, type_link_old.TraitDef], trait_name: str) -> set[str]:
    """Collect the transitive supertraits of a visible trait."""
    result: set[str] = set()
    pending = list(traits[trait_name].supertraits) if trait_name in traits else []
    while pending:
        current = pending.pop()
        if current in result:
            continue
        result.add(current)
        pending.extend(traits[current].supertraits)
    return result


def _traits_acyclic(traits: dict[str, type_link_old.TraitDef], module_id: str) -> None:
    """Verify that the visible trait supertrait graph is strictly acyclic."""
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(name: str) -> None:
        if name in visited:
            return
        if name in visiting:
            raise type_link_old.TraitCoherenceError(
                f"trait supertrait cycle involving {name}", module_id, name
            )
        visiting.add(name)
        for supertrait in traits[name].supertraits:
            visit(supertrait)
        visiting.discard(name)
        visited.add(name)

    for name in sorted(traits):
        visit(name)


def _check_trait_definitions(traits: dict[str, type_link_old.TraitDef], module_id: str) -> None:
    """Validate visible trait definitions for uniqueness and well-formedness."""
    for name in sorted(traits):
        trait = traits[name]
        for supertrait in trait.supertraits:
            if supertrait not in traits:
                raise type_link_old.TraitCoherenceError(
                    f"trait {name} requires invisible supertrait {supertrait}", module_id, name
                )
        method_names = [method.name for method in trait.methods]
        if len(set(method_names)) != len(method_names):
            raise type_link_old.TraitCoherenceError(
                f"trait {name} declares duplicate method names", module_id, name
            )
        if len(set(trait.assoc_types)) != len(trait.assoc_types):
            raise type_link_old.TraitCoherenceError(
                f"trait {name} declares duplicate associated types", module_id, name
            )
        for method in trait.methods:
            for param in method.params:
                if _record_has_duplicates(param):
                    raise type_link_old.TraitCoherenceError(
                        f"trait {name} method {method.name} has duplicate record fields",
                        module_id,
                        name,
                    )
            if _record_has_duplicates(method.ret):
                raise type_link_old.TraitCoherenceError(
                    f"trait {name} method {method.name} has duplicate record fields",
                    module_id,
                    name,
                )
    _traits_acyclic(traits, module_id)


def _entail(
    bounds: Sequence[type_link_old.TraitConstraint],
    constraint: type_link_old.TraitConstraint,
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[tuple[str, type_link_old.TraitImpl]],
    module_id: str,
    depth: int,
    visiting: set[tuple[str, str]],
) -> bool:
    """Discharge a trait constraint from bounds, supertraits, and visible implementations."""
    if depth > _MaxDepth:
        raise type_link_old.TraitCoherenceError(
            f"trait reduction depth exceeded for {constraint.trait_name}",
            module_id,
            constraint.trait_name,
        )
    for bound in bounds:
        if bound.trait_name == constraint.trait_name and bound.target == constraint.target:
            return True
        if bound.target == constraint.target and constraint.trait_name in _supertrait_names(
            traits, bound.trait_name
        ):
            return True
    key = (constraint.trait_name, _type_key(constraint.target))
    if key in visiting:
        raise type_link_old.TraitCoherenceError(
            f"cyclic trait reduction for {constraint.trait_name}", module_id, constraint.trait_name
        )
    visiting = visiting | {key}
    matches: list[tuple[type_link_old.TraitImpl, dict[str, type_link_old.TypeTerm]]] = []
    for _, impl in impls:
        if impl.trait_name != constraint.trait_name:
            continue
        matched = _match(impl.head, constraint.target)
        if matched is not None:
            matches.append((impl, matched))
    if len(matches) != 1:
        raise type_link_old.TraitCoherenceError(
            f"no unique implementation of {constraint.trait_name}",
            module_id,
            constraint.trait_name,
        )
    impl, matched = matches[0]
    for bound in impl.bounds:
        instantiated = type_link_old.TraitConstraint(bound.trait_name, _apply(matched, bound.target))
        _entail(bounds, instantiated, traits, impls, module_id, depth + 1, visiting)
    return True


def _check_impl(
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[tuple[str, type_link_old.TraitImpl]],
    declaring_module: type_link_old.ModuleDef,
    impl: type_link_old.TraitImpl,
    module_id: str,
) -> None:
    """Validate one trait implementation for well-formedness, entailment, and orphan legality."""
    trait = traits.get(impl.trait_name)
    if trait is None:
        raise type_link_old.TraitCoherenceError(
            f"implementation references invisible trait {impl.trait_name}", module_id, impl.trait_name
        )
    head_vars = _ftv(impl.head)
    for bound in impl.bounds:
        if bound.trait_name not in traits:
            raise type_link_old.TraitCoherenceError(
                f"implementation bound references invisible trait {bound.trait_name}",
                module_id,
                impl.trait_name,
            )
        if not _ftv(bound.target) <= head_vars:
            raise type_link_old.TraitCoherenceError(
                f"implementation bound escapes the head of {impl.trait_name}",
                module_id,
                impl.trait_name,
            )
        if _record_has_duplicates(bound.target):
            raise type_link_old.TraitCoherenceError(
                f"implementation bound of {impl.trait_name} has duplicate record fields",
                module_id,
                impl.trait_name,
            )
    if _record_has_duplicates(impl.head):
        raise type_link_old.TraitCoherenceError(
            f"implementation head of {impl.trait_name} has duplicate record fields",
            module_id,
            impl.trait_name,
        )
    binding_names = [name for name, _ in impl.assoc_bindings]
    if len(set(binding_names)) != len(binding_names) or set(binding_names) != set(trait.assoc_types):
        raise type_link_old.TraitCoherenceError(
            f"implementation of {impl.trait_name} binds the wrong associated types",
            module_id,
            impl.trait_name,
        )
    for _, assoc_type in impl.assoc_bindings:
        if _record_has_duplicates(assoc_type):
            raise type_link_old.TraitCoherenceError(
                f"implementation associated type of {impl.trait_name} has duplicate record fields",
                module_id,
                impl.trait_name,
            )
    for supertrait in trait.supertraits:
        satisfied = False
        for _, candidate in impls:
            if candidate.trait_name != supertrait:
                continue
            matched = _match(candidate.head, impl.head)
            if matched is None:
                continue
            for bound in candidate.bounds:
                instantiated = type_link_old.TraitConstraint(bound.trait_name, _apply(matched, bound.target))
                _entail(impl.bounds, instantiated, traits, impls, module_id, 0, set())
            satisfied = True
            break
        if not satisfied:
            raise type_link_old.TraitCoherenceError(
                f"implementation of {impl.trait_name} does not entail supertrait {supertrait}",
                module_id,
                impl.trait_name,
            )
    trait_names = {declared.name for declared in declaring_module.traits}
    orphan_head = isinstance(impl.head, type_link_old.TProj) or (
        isinstance(impl.head, type_link_old.TCon)
        and impl.head.name in declaring_module.type_decls
    )
    if impl.trait_name not in trait_names and not orphan_head:
        raise type_link_old.TraitCoherenceError(
            f"orphan implementation of {impl.trait_name} in {declaring_module.module_id}",
            module_id,
            impl.trait_name,
        )


def _check_overlap(
    impls: Sequence[tuple[str, type_link_old.TraitImpl]],
    module_id: str,
) -> None:
    """Reject distinct visible implementations whose heads admit a common unifier."""
    supply = _FreshSupply()
    for index, (_, left) in enumerate(impls):
        for _, right in impls[index + 1 :]:
            if left.trait_name != right.trait_name:
                continue
            left_head = _freshen(left.head, supply)
            right_head = _freshen(right.head, supply)
            if _unify({}, left_head, right_head):
                raise type_link_old.TraitCoherenceError(
                    f"overlapping implementations of {left.trait_name}",
                    module_id,
                    left.trait_name,
                )


def _check_coherence(state: _LinkState, module_id: str) -> None:
    """Validate trait declarations, implementations, orphan rules, and overlap for a module."""
    direct_traits = _direct_trait_map(state, module_id)
    _check_trait_definitions(direct_traits, module_id)
    traits = _closure_trait_map(state, module_id)
    impls = _visible_impls(state, module_id)
    for declaring_id, impl in impls:
        _check_impl(traits, impls, state.modules[declaring_id], impl, module_id)
    _check_overlap(impls, module_id)


def _normalize_projection(
    term: type_link_old.TypeTerm,
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[tuple[str, type_link_old.TraitImpl]],
    module_id: str,
    depth: int,
    visiting: set[tuple[str, str]],
) -> type_link_old.TypeTerm:
    """Normalize associated type projections whose receiver matches a visible implementation."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_normalize_projection(arg, traits, impls, module_id, depth, visiting) for arg in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _normalize_projection(term.param, traits, impls, module_id, depth, visiting),
            _normalize_projection(term.ret, traits, impls, module_id, depth, visiting),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                (name, _normalize_projection(field_type, traits, impls, module_id, depth, visiting))
                for name, field_type in term.fields
            )
        )
    if isinstance(term, type_link_old.TProj):
        target = _normalize_projection(term.target, traits, impls, module_id, depth, visiting)
        if isinstance(target, type_link_old.TVar):
            return type_link_old.TProj(target, term.trait_name, term.assoc_name)
        key = (term.trait_name, _type_key(target))
        if key in visiting:
            raise type_link_old.TraitCoherenceError(
                f"cyclic associated type projection for {term.trait_name}",
                module_id,
                term.trait_name,
            )
        matches: list[tuple[type_link_old.TraitImpl, dict[str, type_link_old.TypeTerm]]] = []
        for _, impl in impls:
            if impl.trait_name != term.trait_name:
                continue
            matched = _match(impl.head, target)
            if matched is not None:
                matches.append((impl, matched))
        if not matches:
            return type_link_old.TProj(target, term.trait_name, term.assoc_name)
        impl, matched = matches[0]
        for name, assoc_type in impl.assoc_bindings:
            if name == term.assoc_name:
                return _normalize_projection(
                    _apply(matched, assoc_type),
                    traits,
                    impls,
                    module_id,
                    depth + 1,
                    visiting | {key},
                )
        raise type_link_old.TraitCoherenceError(
            f"implementation of {term.trait_name} does not bind {term.assoc_name}",
            module_id,
            term.trait_name,
        )
    raise AssertionError("unhandled type term")


def _normalize_term(
    term: type_link_old.TypeTerm,
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[tuple[str, type_link_old.TraitImpl]],
    module_id: str,
) -> type_link_old.TypeTerm:
    """Normalize associated type projections inside a fully inferred type term."""
    return _normalize_projection(term, traits, impls, module_id, 0, set())


def _is_value(expr: type_link_old.Expr) -> bool:
    """Return whether an expression is a syntactic value for the value restriction."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_value(field_expr) for _, field_expr in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_value(expr.value) and _is_value(expr.body)
    return False


def _referenced_bindings(expr: type_link_old.Expr, module_names: set[str]) -> set[str]:
    """Collect module-local binding names referenced by an expression."""
    referenced: set[str] = set()

    def visit(current: type_link_old.Expr, bound: set[str]) -> None:
        if isinstance(current, type_link_old.Var):
            if current.name in module_names and current.name not in bound:
                referenced.add(current.name)
            return
        if isinstance(current, type_link_old.Lam):
            visit(current.body, bound | {current.param})
            return
        if isinstance(current, type_link_old.Let):
            visit(current.value, bound)
            visit(current.body, bound | {current.name})
            return
        if isinstance(current, type_link_old.App):
            visit(current.func, bound)
            visit(current.arg, bound)
            return
        if isinstance(current, type_link_old.Record):
            for _, field_expr in current.fields:
                visit(field_expr, bound)
            return
        if isinstance(current, type_link_old.FieldAccess):
            visit(current.target, bound)
            return
        if isinstance(current, type_link_old.TraitMethodCall):
            visit(current.receiver, bound)
            for arg in current.args:
                visit(arg, bound)

    visit(expr, set())
    return referenced


def _binding_sccs(bindings: Sequence[type_link_old.BindingDef]) -> list[tuple[str, ...]]:
    """Partition top-level bindings into dependency-first strongly connected components."""
    names = [binding.name for binding in bindings]
    name_set = set(names)
    dependencies = {
        binding.name: sorted(_referenced_bindings(binding.expr, name_set))
        for binding in bindings
    }
    index_of: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[tuple[str, ...]] = []
    counter = 0

    def strong_connect(name: str) -> None:
        nonlocal counter
        index_of[name] = counter
        lowlink[name] = counter
        counter += 1
        stack.append(name)
        on_stack.add(name)
        for dependency in dependencies[name]:
            if dependency not in index_of:
                strong_connect(dependency)
                lowlink[name] = min(lowlink[name], lowlink[dependency])
            elif dependency in on_stack:
                lowlink[name] = min(lowlink[name], index_of[dependency])
        if lowlink[name] == index_of[name]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == name:
                    break
            components.append(tuple(sorted(component)))

    for name in names:
        if name not in index_of:
            strong_connect(name)
    return components


def _env_ftv(env: dict[str, type_link_old.Scheme]) -> set[str]:
    """Collect free type variables across all schemes in an environment."""
    names: set[str] = set()
    for scheme in env.values():
        bound = set(scheme.quantified)
        names |= (_ftv(scheme.body) - bound)
        for constraint in scheme.constraints:
            names |= (_ftv(constraint.target) - bound)
    return names


def _instantiate(
    scheme: type_link_old.Scheme,
    supply: _FreshSupply,
) -> tuple[type_link_old.TypeTerm, tuple[type_link_old.TraitConstraint, ...]]:
    """Instantiate a scheme with fresh variables and emit its instantiated constraints."""
    mapping = {name: type_link_old.TVar(supply.fresh()) for name in scheme.quantified}
    body = _apply(mapping, scheme.body)
    constraints = tuple(
        type_link_old.TraitConstraint(constraint.trait_name, _apply(mapping, constraint.target))
        for constraint in scheme.constraints
    )
    return body, constraints


def _reduce_constraints(
    constraints: Sequence[type_link_old.TraitConstraint],
    quantified: set[str],
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[tuple[str, type_link_old.TraitImpl]],
    module_id: str,
) -> tuple[type_link_old.TraitConstraint, ...]:
    """Reduce concrete constraints and drop redundant supertrait constraints on one variable."""
    retained: list[type_link_old.TraitConstraint] = []
    for constraint in constraints:
        if isinstance(constraint.target, type_link_old.TVar) or _ftv(constraint.target) & quantified:
            retained.append(constraint)
            continue
        _entail((), constraint, traits, impls, module_id, 0, set())
    groups: dict[str, list[type_link_old.TraitConstraint]] = {}
    for constraint in retained:
        groups.setdefault(_type_key(constraint.target), []).append(constraint)
    reduced: list[type_link_old.TraitConstraint] = []
    for group in groups.values():
        for candidate in group:
            redundant = False
            for other in group:
                if other is candidate or other.trait_name == candidate.trait_name:
                    continue
                if other.target == candidate.target and candidate.trait_name in _supertrait_names(
                    traits, other.trait_name
                ):
                    redundant = True
                    break
            if not redundant:
                reduced.append(candidate)
    return _canonical_constraints(reduced)


def _generalize(
    body: type_link_old.TypeTerm,
    constraints: Sequence[type_link_old.TraitConstraint],
    gamma_ftv: set[str],
    traits: dict[str, type_link_old.TraitDef],
    impls: Sequence[tuple[str, type_link_old.TraitImpl]],
    module_id: str,
) -> type_link_old.Scheme:
    """Generalize a type and its reduced constraints over variables absent from the environment."""
    body_vars = _ftv(body)
    for constraint in constraints:
        for name in _ftv(constraint.target):
            if name not in body_vars and name not in gamma_ftv:
                raise type_link_old.TraitCoherenceError(
                    f"ambiguous constraint on {constraint.trait_name}",
                    module_id,
                    constraint.trait_name,
                )
    quantified = tuple(sorted(body_vars - gamma_ftv))
    reduced = _reduce_constraints(constraints, set(quantified), traits, impls, module_id)
    return type_link_old.Scheme(quantified, body, reduced)


def _lookup_scheme(
    name: str,
    env: dict[str, type_link_old.Scheme],
    module: type_link_old.ModuleDef,
    state: _LinkState,
) -> type_link_old.Scheme:
    """Resolve a variable reference to its scheme from locals or module bindings."""
    if "." in name:
        qualifier, binding_name = name.split(".", 1)
        if qualifier not in module.imports:
            raise type_link_old.TypeCheckError(
                f"unknown qualified reference {name}", module.module_id, name
            )
        imported_snapshot = state.snapshots.get(qualifier, {})
        if binding_name not in imported_snapshot:
            raise type_link_old.TypeCheckError(
                f"unknown binding {binding_name}", module.module_id, binding_name
            )
        return imported_snapshot[binding_name]
    if name in env:
        return env[name]
    raise type_link_old.TypeCheckError(f"unknown binding {name}", module.module_id, name)


def _infer_expr(
    expr: type_link_old.Expr,
    binding_name: str,
    env: dict[str, type_link_old.Scheme],
    module: type_link_old.ModuleDef,
    state: _LinkState,
    supply: _FreshSupply,
    substitution: dict[str, type_link_old.TypeTerm],
    constraints: list[type_link_old.TraitConstraint],
    trait_map: dict[str, type_link_old.TraitDef],
    impls: Sequence[tuple[str, type_link_old.TraitImpl]],
) -> type_link_old.TypeTerm:
    """Infer the type term of an expression under an environment."""
    if isinstance(expr, type_link_old.Var):
        scheme = _lookup_scheme(expr.name, env, module, state)
        body, emitted = _instantiate(scheme, supply)
        constraints.extend(emitted)
        return body
    if isinstance(expr, type_link_old.Lit):
        return type_link_old.TCon(expr.kind, ())
    if isinstance(expr, type_link_old.Lam):
        parameter = type_link_old.TVar(supply.fresh())
        extended = dict(env)
        extended[expr.param] = type_link_old.Scheme((), parameter)
        body_type = _infer_expr(
            expr.body,
            binding_name,
            extended,
            module,
            state,
            supply,
            substitution,
            constraints,
            trait_map,
            impls,
        )
        return type_link_old.TFun(parameter, body_type)
    if isinstance(expr, type_link_old.App):
        function_type = _infer_expr(
            expr.func,
            binding_name,
            env,
            module,
            state,
            supply,
            substitution,
            constraints,
            trait_map,
            impls,
        )
        argument_type = _infer_expr(
            expr.arg,
            binding_name,
            env,
            module,
            state,
            supply,
            substitution,
            constraints,
            trait_map,
            impls,
        )
        result = type_link_old.TVar(supply.fresh())
        if not _unify(substitution, function_type, type_link_old.TFun(argument_type, result)):
            raise type_link_old.TypeCheckError(
                f"function application type mismatch at {binding_name}", module.module_id, binding_name
            )
        return result
    if isinstance(expr, type_link_old.Let):
        value_constraints: list[type_link_old.TraitConstraint] = []
        value_type = _infer_expr(
            expr.value,
            binding_name,
            env,
            module,
            state,
            supply,
            substitution,
            value_constraints,
            trait_map,
            impls,
        )
        extended = dict(env)
        value_type = _apply(substitution, value_type)
        applied_value_constraints = [
            type_link_old.TraitConstraint(
                item.trait_name, _apply(substitution, item.target)
            )
            for item in value_constraints
        ]
        if _is_value(expr.value):
            extended[expr.name] = _generalize(
                value_type,
                applied_value_constraints,
                _env_ftv(env),
                trait_map,
                impls,
                module.module_id,
            )
        else:
            extended[expr.name] = type_link_old.Scheme(
                (), value_type, tuple(applied_value_constraints)
            )
        return _infer_expr(
            expr.body,
            binding_name,
            extended,
            module,
            state,
            supply,
            substitution,
            constraints,
            trait_map,
            impls,
        )
    if isinstance(expr, type_link_old.Record):
        fields = tuple(
            (
                name,
                _infer_expr(
                    field_expr,
                    binding_name,
                    env,
                    module,
                    state,
                    supply,
                    substitution,
                    constraints,
                    trait_map,
                    impls,
                ),
            )
            for name, field_expr in expr.fields
        )
        return type_link_old.TRecord(fields)
    if isinstance(expr, type_link_old.FieldAccess):
        target_type = _infer_expr(
            expr.target,
            binding_name,
            env,
            module,
            state,
            supply,
            substitution,
            constraints,
            trait_map,
            impls,
        )
        field_type = type_link_old.TVar(supply.fresh())
        resolved = _apply(substitution, target_type)
        if isinstance(resolved, type_link_old.TRecord):
            field_names = [name for name, _ in resolved.fields]
            if len(set(field_names)) != len(field_names):
                raise type_link_old.TypeCheckError(
                    "field access on a record with duplicate fields",
                    module.module_id,
                    binding_name,
                )
            for name, declared_type in resolved.fields:
                if name == expr.field_name:
                    return declared_type
            raise type_link_old.TypeCheckError(
                f"record has no field {expr.field_name}", module.module_id, binding_name
            )
        if isinstance(resolved, type_link_old.TVar):
            substitution[resolved.name] = type_link_old.TRecord(((expr.field_name, field_type),))
            return field_type
        raise type_link_old.TypeCheckError(
            f"field access type mismatch at {binding_name}", module.module_id, binding_name
        )
    if isinstance(expr, type_link_old.TraitMethodCall):
        trait = trait_map.get(expr.trait_name)
        method = None
        if trait is not None:
            for declared in trait.methods:
                if declared.name == expr.method_name:
                    method = declared
                    break
        if trait is None or method is None:
            raise type_link_old.TypeCheckError(
                f"unknown trait method {expr.trait_name}.{expr.method_name}",
                module.module_id,
                binding_name,
            )
        receiver_type = _infer_expr(
            expr.receiver,
            binding_name,
            env,
            module,
            state,
            supply,
            substitution,
            constraints,
            trait_map,
            impls,
        )
        parameter_substitution = {trait.type_param: receiver_type}
        if len(method.params) != len(expr.args):
            raise type_link_old.TypeCheckError(
                f"trait method arity mismatch at {binding_name}", module.module_id, binding_name
            )
        for parameter, argument in zip(method.params, expr.args):
            argument_type = _infer_expr(
                argument,
                binding_name,
                env,
                module,
                state,
                supply,
                substitution,
                constraints,
                trait_map,
                impls,
            )
            if not _unify(
                substitution,
                _apply(parameter_substitution, parameter),
                argument_type,
            ):
                raise type_link_old.TypeCheckError(
                    f"trait method argument mismatch at {binding_name}", module.module_id, binding_name
                )
        constraints.append(
            type_link_old.TraitConstraint(expr.trait_name, receiver_type)
        )
        return _apply(parameter_substitution, method.ret)
    raise AssertionError("unhandled expression")


def _infer_module(state: _LinkState, module: type_link_old.ModuleDef) -> dict[str, type_link_old.Scheme]:
    """Infer the exported scheme of every top-level binding in a module."""
    names = [binding.name for binding in module.bindings]
    if len(set(names)) != len(names):
        raise type_link_old.TypeCheckError(
            "duplicate top-level binding name", module.module_id, _duplicate_name(names)
        )
    _check_coherence(state, module.module_id)
    trait_map = _direct_trait_map(state, module.module_id)
    impls = _visible_impls(state, module.module_id)
    env: dict[str, type_link_old.Scheme] = {}
    for imported in module.imports:
        for name, scheme in state.snapshots[imported].items():
            env[name] = scheme
    supply = _FreshSupply()
    substitution: dict[str, type_link_old.TypeTerm] = {}
    by_name = {binding.name: binding for binding in module.bindings}
    for component in _binding_sccs(module.bindings):
        group_variables = {name: type_link_old.TVar(supply.fresh()) for name in component}
        recursive_env = dict(env)
        for name, variable in group_variables.items():
            recursive_env[name] = type_link_old.Scheme((), variable)
        group_constraints: dict[str, list[type_link_old.TraitConstraint]] = {name: [] for name in component}
        for name in component:
            binding = by_name[name]
            inferred = _infer_expr(
                binding.expr,
                name,
                recursive_env,
                module,
                state,
                supply,
                substitution,
                group_constraints[name],
                trait_map,
                impls,
            )
            if not _unify(substitution, group_variables[name], inferred):
                raise type_link_old.TypeCheckError(
                    f"recursive binding type mismatch at {name}", module.module_id, name
                )
        gamma_ftv = _env_ftv(env)
        bodies: dict[str, type_link_old.TypeTerm] = {}
        applied_constraints: dict[str, list[type_link_old.TraitConstraint]] = {}
        for name in component:
            body = _apply(substitution, group_variables[name])
            bodies[name] = _normalize_term(body, trait_map, impls, module.module_id)
            applied_constraints[name] = [
                type_link_old.TraitConstraint(
                    item.trait_name,
                    _normalize_term(
                        _apply(substitution, item.target), trait_map, impls, module.module_id
                    ),
                )
                for item in group_constraints[name]
            ]
        if len(component) > 1:
            # Constraints are generalized jointly, so every member's body must mention
            # the variables constrained by any sibling.
            group_constraints_all = [
                constraint
                for name in component
                for constraint in applied_constraints[name]
            ]
            constrained_vars: set[str] = set()
            for constraint in group_constraints_all:
                constrained_vars |= _ftv(constraint.target)
            for name in component:
                if constrained_vars - _ftv(bodies[name]):
                    raise type_link_old.TraitCoherenceError(
                        "ambiguous constraint across a recursive component",
                        module.module_id,
                        group_constraints_all[0].trait_name,
                    )
        for name in component:
            binding = by_name[name]
            body = bodies[name]
            constraints = applied_constraints[name]
            if _is_value(binding.expr):
                scheme = _generalize(body, constraints, gamma_ftv, trait_map, impls, module.module_id)
            else:
                if _ftv(body) - gamma_ftv:
                    raise type_link_old.TypeCheckError(
                        f"value restriction rejects expansive binding {name}",
                        module.module_id,
                        name,
                    )
                scheme = _generalize(body, constraints, gamma_ftv, trait_map, impls, module.module_id)
            env[name] = scheme
    return {name: _normalize_scheme(env[name]) for name in names}


def _duplicate_name(names: Sequence[str]) -> str:
    """Return the first duplicated name in a sequence."""
    seen: set[str] = set()
    for name in names:
        if name in seen:
            return name
        seen.add(name)
    raise AssertionError("no duplicate name")


def _transitive_dependents(modules: dict[str, type_link_old.ModuleDef], module_id: str) -> set[str]:
    """Collect modules that directly or transitively import a module."""
    dependents: set[str] = set()
    added = True
    while added:
        added = False
        for current_id, current in modules.items():
            if current_id == module_id or current_id in dependents:
                continue
            if module_id in current.imports or any(dep in dependents for dep in current.imports):
                dependents.add(current_id)
                added = True
    return dependents


def _topological_order(modules: dict[str, type_link_old.ModuleDef]) -> list[str]:
    """Order modules dependency-first, rejecting dependency cycles."""
    order: list[str] = []
    marks: dict[str, int] = {}

    def visit(module_id: str, stack: list[str]) -> None:
        mark = marks.get(module_id, 0)
        if mark == 2:
            return
        if mark == 1:
            cycle_start = stack.index(module_id)
            cycle = tuple(stack[cycle_start:] + [module_id])
            raise type_link_old.ModuleDependencyCycleError(
                f"module dependency cycle {cycle}", cycle
            )
        marks[module_id] = 1
        stack.append(module_id)
        for imported in modules[module_id].imports:
            visit(imported, stack)
        stack.pop()
        marks[module_id] = 2
        order.append(module_id)

    for module_id in sorted(modules):
        visit(module_id, [])
    return order


def _require_acyclic(modules: dict[str, type_link_old.ModuleDef]) -> None:
    """Validate that a staged module graph remains acyclic."""
    _topological_order(modules)


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and linker."""

    tier = "system"

    def __init__(self) -> None:
        self._state = _LinkState()

    @override
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        state = self._state
        if module.module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                f"module {module.module_id} imports itself", (module.module_id, module.module_id)
            )
        if module.module_id in state.modules:
            raise type_link_old.DuplicateModuleError(
                f"module {module.module_id} is already registered", module.module_id
            )
        for imported in module.imports:
            if imported not in state.modules:
                raise type_link_old.MissingImportError(
                    f"module {module.module_id} imports unregistered module {imported}",
                    module.module_id,
                    imported,
                )
        state.modules[module.module_id] = module
        state.checked[module.module_id] = False
        state.recheck_counts[module.module_id] = 0
        state.own_dirty.add(module.module_id)

    @override
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        state = self._state
        if module.module_id not in state.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module.module_id} is not registered", module.module_id
            )
        for imported in module.imports:
            if imported not in state.modules:
                raise type_link_old.MissingImportError(
                    f"module {module.module_id} imports unregistered module {imported}",
                    module.module_id,
                    imported,
                )
        staged = dict(state.modules)
        staged[module.module_id] = module
        _require_acyclic(staged)
        dependents = _transitive_dependents(staged, module.module_id)
        state.modules[module.module_id] = module
        state.checked[module.module_id] = False
        for dependent in dependents:
            state.checked[dependent] = False
        state.own_dirty.add(module.module_id)

    @override
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        for other_id, other in state.modules.items():
            if other_id != module_id and module_id in other.imports:
                raise type_link_old.MissingImportError(
                    f"module {other_id} still imports {module_id}",
                    other_id,
                    module_id,
                )
        del state.modules[module_id]
        state.checked.pop(module_id, None)
        state.snapshots.pop(module_id, None)
        state.digests.pop(module_id, None)
        state.trait_digests.pop(module_id, None)
        state.recheck_counts.pop(module_id, None)
        state.own_dirty.discard(module_id)

    @override
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        if not upserts and not removals:
            # An empty batch performs no verification pass and reports no work.
            return type_link_old.WorkspaceReport((), (), 0)
        staged = self._state.clone()
        unique_removals = list(dict.fromkeys(removals))
        for module_id in unique_removals:
            if module_id not in staged.modules:
                raise type_link_old.UnknownModuleError(
                    f"module {module_id} is not registered", module_id
                )
        upsert_ids = {module.module_id for module in upserts}
        for module in upserts:
            staged.modules[module.module_id] = module
            staged.checked[module.module_id] = False
            staged.recheck_counts.setdefault(module.module_id, 0)
            staged.own_dirty.add(module.module_id)
        for module_id in unique_removals:
            if module_id in upsert_ids:
                continue
            del staged.modules[module_id]
            staged.checked.pop(module_id, None)
            staged.snapshots.pop(module_id, None)
            staged.digests.pop(module_id, None)
            staged.trait_digests.pop(module_id, None)
            staged.recheck_counts.pop(module_id, None)
            staged.own_dirty.discard(module_id)
        for module in staged.modules.values():
            for imported in module.imports:
                if imported not in staged.modules:
                    raise type_link_old.MissingImportError(
                        f"module {module.module_id} imports unregistered module {imported}",
                        module.module_id,
                        imported,
                    )
        _require_acyclic(staged.modules)
        dependents: set[str] = set()
        for module in upserts:
            dependents |= _transitive_dependents(staged.modules, module.module_id)
        for dependent in dependents:
            staged.checked[dependent] = False
        report = self._run_check(staged)
        self._commit(staged)
        return report

    @override
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged = self._state.clone()
        report = self._run_check(staged)
        self._commit(staged)
        return report

    @override
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        if not state.checked.get(module_id, False):
            raise type_link_old.TypeCheckError(
                f"module {module_id} is not checked", module_id, binding_name
            )
        snapshot = state.snapshots[module_id]
        if binding_name not in snapshot:
            raise type_link_old.TypeCheckError(
                f"binding {binding_name} is not exported", module_id, binding_name
            )
        return snapshot[binding_name]

    @override
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type."""
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        traits = _direct_trait_map(state, module_id)
        if trait_name not in traits:
            raise type_link_old.TraitCoherenceError(
                f"trait {trait_name} is not visible", module_id, trait_name
            )
        supply = _FreshSupply()
        matches: list[type_link_old.TraitImpl] = []
        for _, impl in _visible_impls(state, module_id):
            if impl.trait_name != trait_name:
                continue
            if _unify({}, _freshen(impl.head, supply), target_type):
                matches.append(impl)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                f"no unique implementation of {trait_name}", module_id, trait_name
            )
        return matches[0]

    @override
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._state.modules))

    @override
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._state.modules[module_id]

    @override
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._state.checked.get(module_id, False)

    @override
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._state.recheck_counts.get(module_id, 0)

    def _run_check(self, state: _LinkState) -> type_link_old.WorkspaceReport:
        """Incrementally check every unchecked module in one staged workspace pass."""
        order = _topological_order(state.modules)
        changed: dict[str, bool] = {}
        force_recheck: set[str] = set()
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        for module_id in order:
            module = state.modules[module_id]
            if state.checked.get(module_id, False):
                changed[module_id] = False
                skipped_modules.append(module_id)
                continue
            early_cutoff = (
                module_id not in state.own_dirty
                and module_id not in force_recheck
                and module_id in state.snapshots
                and all(changed.get(imported, False) is False for imported in module.imports)
            )
            if early_cutoff:
                state.checked[module_id] = True
                changed[module_id] = False
                skipped_modules.append(module_id)
                continue
            schemes = _infer_module(state, module)
            digest = _signature_digest(module, schemes)
            trait_digest = _trait_digest(module)
            prior_digest = state.digests.get(module_id)
            prior_trait_digest = state.trait_digests.get(module_id)
            state.digests[module_id] = digest
            state.trait_digests[module_id] = trait_digest
            state.snapshots[module_id] = schemes
            state.checked[module_id] = True
            state.recheck_counts[module_id] = state.recheck_counts.get(module_id, 0) + 1
            changed[module_id] = prior_digest is None or prior_digest != digest
            if prior_trait_digest is not None and prior_trait_digest != trait_digest:
                force_recheck |= _transitive_dependents(state.modules, module_id)
            checked_modules.append(module_id)
        state.own_dirty.clear()
        total_bindings = sum(len(state.modules[module_id].bindings) for module_id in checked_modules)
        return type_link_old.WorkspaceReport(
            tuple(checked_modules),
            tuple(skipped_modules),
            total_bindings,
        )

    def _commit(self, staged: _LinkState) -> None:
        """Replace the live workspace records with a successfully verified staged copy."""
        self._state = staged

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T01:07:41Z
# LAST_CHANGED: 2026-11-21T01:06:27Z
# CHANGES:
# - [2026-11-21T01:06:27Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:06:27Z
# CROSS_QA_A_AUDIT: 2026-11-21T01:07:39Z
# CROSS_QA_B_AUDIT: 2026-11-21T01:07:41Z
# QA_AUDIT: 2026-11-21T01:06:27Z
# TEST_REQ_AUDIT: 2026-11-21T01:06:32Z
# --- END AUTOFAB METADATA ---

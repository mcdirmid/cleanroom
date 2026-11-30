# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261121_031610_deepseek-flash_type_link_old_dual_test_pretense
# Timestamp: 2026-11-21T03:16:10.997443+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_test_pretense
# Harness: dsh
# Run Index: 3
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 834,458
#   Cached Inbound Tokens:   108,785,664
#   Outbound Tokens:         643,083
#   Total Tokens:            110,263,205
#   Financial Cost ($USD):   $0.8374
#   Wall Clock Duration:     3774.18s
#   Step Latencies (s):      [149.1, 773.9, 158.9, 1055.8, 128.6, 326.5, 128.3, 435.0, 84.5, 308.5, 95.4, 116.8, 116.6, 52.8, 74.1, 84.9, 42.0, 95.4, 42.0, 181.8, 229.2, 85.4, 157.5, 54.0, 65.4, 52.9, 52.7, 23.4, 42.2, 42.3, 42.1, 23.4, 53.0, 42.3, 52.8, 42.2, 31.4, 23.4, 20.8]
#   Role Execution Rounds:   cross_qa_tp_a: 4, cross_qa_tp_b: 4, dual_baseline_a: 3, dual_pretense_baseline: 12, dual_pretense_spec_qa: 12, dual_spec_qa_a: 3, edge_cases: 1 (Total: 39)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       113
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
# LAST_CLEANED: 2026-11-21T04:18:03Z
# LAST_CHANGED: 2026-11-21T04:18:03Z
# CHANGES:
# - [2026-11-21T04:18:03Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:18:03Z
# QA_AUDIT: 2026-11-21T04:18:03Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""Algorithmic mechanics for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .type_link_old import (
    App,
    BindingDef,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    ModuleDef,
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
    Var,
)

MAX_DISCHARGE_DEPTH = 32


class UnificationError(Exception):
    """Raised internally when two type terms cannot be unified."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def free_vars(term: TypeTerm) -> set[str]:
    """Return the free type variables of a type term."""
    if isinstance(term, TVar):
        return {term.name}
    if isinstance(term, TCon):
        result: set[str] = set()
        for arg in term.args:
            result |= free_vars(arg)
        return result
    if isinstance(term, TFun):
        return free_vars(term.param) | free_vars(term.ret)
    if isinstance(term, TRecord):
        result = set()
        for _, field_type in term.fields:
            result |= free_vars(field_type)
        return result
    if isinstance(term, TProj):
        return free_vars(term.target)
    return set()


def apply_substitution(subst: Mapping[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    """Apply a variable substitution homomorphically over a type term."""
    if isinstance(term, TVar):
        seen: set[str] = set()
        current = term
        while isinstance(current, TVar) and current.name in subst and current.name not in seen:
            seen.add(current.name)
            current = subst[current.name]
        return current
    if isinstance(term, TCon):
        return TCon(term.name, tuple(apply_substitution(subst, arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(
            apply_substitution(subst, term.param),
            apply_substitution(subst, term.ret),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, apply_substitution(subst, ty)) for name, ty in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            apply_substitution(subst, term.target),
            term.trait_name,
            term.assoc_name,
        )
    return term


def normalize_type(term: TypeTerm) -> TypeTerm:
    """Sort record fields recursively into canonical order."""
    if isinstance(term, TCon):
        return TCon(term.name, tuple(normalize_type(arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(normalize_type(term.param), normalize_type(term.ret))
    if isinstance(term, TRecord):
        return TRecord(
            tuple(
                sorted(
                    ((name, normalize_type(ty)) for name, ty in term.fields),
                    key=lambda item: item[0],
                )
            )
        )
    if isinstance(term, TProj):
        return TProj(normalize_type(term.target), term.trait_name, term.assoc_name)
    return term


def has_duplicate_fields(term: TypeTerm) -> bool:
    """Return whether any record inside the term repeats a field name."""
    if isinstance(term, TCon):
        return any(has_duplicate_fields(arg) for arg in term.args)
    if isinstance(term, TFun):
        return has_duplicate_fields(term.param) or has_duplicate_fields(term.ret)
    if isinstance(term, TRecord):
        names = [name for name, _ in term.fields]
        if len(names) != len(set(names)):
            return True
        return any(has_duplicate_fields(ty) for _, ty in term.fields)
    if isinstance(term, TProj):
        return has_duplicate_fields(term.target)
    return False


def freshen(term: TypeTerm, prefix: str) -> TypeTerm:
    """Rename every variable in a term to a fresh prefixed name."""
    if isinstance(term, TVar):
        return TVar(f"{prefix}.{term.name}")
    if isinstance(term, TCon):
        return TCon(term.name, tuple(freshen(arg, prefix) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(freshen(term.param, prefix), freshen(term.ret, prefix))
    if isinstance(term, TRecord):
        return TRecord(tuple((name, freshen(ty, prefix)) for name, ty in term.fields))
    if isinstance(term, TProj):
        return TProj(freshen(term.target, prefix), term.trait_name, term.assoc_name)
    return term


def unify_types(
    left: TypeTerm,
    right: TypeTerm,
    subst: dict[str, TypeTerm],
) -> None:
    """Unify two type terms, extending the substitution in place."""
    left = apply_substitution(subst, left)
    right = apply_substitution(subst, right)
    if left == right:
        return
    if isinstance(left, TVar):
        if left.name in free_vars(right):
            raise UnificationError(f"occurs check failed for {left.name}")
        subst[left.name] = right
        return
    if isinstance(right, TVar):
        if right.name in free_vars(left):
            raise UnificationError(f"occurs check failed for {right.name}")
        subst[right.name] = left
        return
    if isinstance(left, TCon) and isinstance(right, TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise UnificationError(f"cannot unify {left.name} with {right.name}")
        for left_arg, right_arg in zip(left.args, right.args):
            unify_types(left_arg, right_arg, subst)
        return
    if isinstance(left, TFun) and isinstance(right, TFun):
        unify_types(left.param, right.param, subst)
        unify_types(left.ret, right.ret, subst)
        return
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        left_fields = dict(left.fields)
        right_fields = dict(right.fields)
        if set(left_fields) != set(right_fields):
            raise UnificationError("record field sets differ")
        for name in sorted(left_fields):
            unify_types(left_fields[name], right_fields[name], subst)
        return
    if isinstance(left, TProj) and isinstance(right, TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            raise UnificationError("projection heads differ")
        unify_types(left.target, right.target, subst)
        return
    raise UnificationError("incompatible type shapes")


def try_unify(left: TypeTerm, right: TypeTerm, subst: dict[str, TypeTerm]) -> bool:
    """Attempt unification on a copy of the substitution, committing on success."""
    staged = dict(subst)
    try:
        unify_types(left, right, staged)
    except UnificationError:
        return False
    subst.clear()
    subst.update(staged)
    return True


def match_head(pattern: TypeTerm, target: TypeTerm) -> dict[str, TypeTerm] | None:
    """One-way pattern match a trait implementation head against a target type."""
    pattern = normalize_type(pattern)
    target = normalize_type(target)
    bindings: dict[str, TypeTerm] = {}
    if not _match_into(pattern, target, bindings):
        return None
    return bindings


def _match_into(
    pattern: TypeTerm,
    target: TypeTerm,
    bindings: dict[str, TypeTerm],
) -> bool:
    if isinstance(pattern, TVar):
        existing = bindings.get(pattern.name)
        if existing is None:
            bindings[pattern.name] = target
            return True
        return existing == target
    if isinstance(pattern, TCon) and isinstance(target, TCon):
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(
            _match_into(pat_arg, tgt_arg, bindings)
            for pat_arg, tgt_arg in zip(pattern.args, target.args)
        )
    if isinstance(pattern, TFun) and isinstance(target, TFun):
        return _match_into(pattern.param, target.param, bindings) and _match_into(
            pattern.ret, target.ret, bindings
        )
    if isinstance(pattern, TRecord) and isinstance(target, TRecord):
        pattern_fields = dict(pattern.fields)
        target_fields = dict(target.fields)
        if set(pattern_fields) != set(target_fields):
            return False
        return all(
            _match_into(pattern_fields[name], target_fields[name], bindings)
            for name in sorted(pattern_fields)
        )
    if isinstance(pattern, TProj) and isinstance(target, TProj):
        if pattern.trait_name != target.trait_name or pattern.assoc_name != target.assoc_name:
            return False
        return _match_into(pattern.target, target.target, bindings)
    return pattern == target


def normalize_projection(
    term: TypeTerm,
    impls: Sequence[TraitImpl],
    seen: frozenset[tuple[str, str]] = frozenset(),
) -> TypeTerm:
    """Reduce associated type projections using matching trait implementations."""
    if isinstance(term, TProj):
        key = (term.trait_name, term.assoc_name)
        target = normalize_projection(term.target, impls, seen)
        if key in seen:
            return TProj(target, term.trait_name, term.assoc_name)
        for impl in impls:
            if impl.trait_name != term.trait_name:
                continue
            matched = match_head(impl.head, target)
            if matched is None:
                continue
            for assoc_name, assoc_type in impl.assoc_bindings:
                if assoc_name != term.assoc_name:
                    continue
                substituted = apply_substitution(matched, assoc_type)
                return normalize_projection(substituted, impls, seen | {key})
        return TProj(target, term.trait_name, term.assoc_name)
    if isinstance(term, TCon):
        return TCon(
            term.name, tuple(normalize_projection(arg, impls, seen) for arg in term.args)
        )
    if isinstance(term, TFun):
        return TFun(
            normalize_projection(term.param, impls, seen),
            normalize_projection(term.ret, impls, seen),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple(
                (name, normalize_projection(ty, impls, seen))
                for name, ty in term.fields
            )
        )
    return term


def collect_var_references(expr: Expr) -> set[str]:
    """Collect unqualified variable references appearing in an expression."""
    if isinstance(expr, Var):
        return set() if "." in expr.name else {expr.name}
    if isinstance(expr, Lit):
        return set()
    if isinstance(expr, Lam):
        return collect_var_references(expr.body)
    if isinstance(expr, App):
        return collect_var_references(expr.func) | collect_var_references(expr.arg)
    if isinstance(expr, Let):
        return collect_var_references(expr.value) | collect_var_references(expr.body)
    if isinstance(expr, Record):
        result: set[str] = set()
        for _, value in expr.fields:
            result |= collect_var_references(value)
        return result
    if isinstance(expr, FieldAccess):
        return collect_var_references(expr.target)
    if isinstance(expr, TraitMethodCall):
        result = collect_var_references(expr.receiver)
        for arg in expr.args:
            result |= collect_var_references(arg)
        return result
    return set()


def strongly_connected_components(
    bindings: Sequence[BindingDef],
) -> list[list[str]]:
    """Partition bindings into dependency-first strongly connected components."""
    names = [binding.name for binding in bindings]
    local = set(names)
    dependencies: dict[str, set[str]] = {}
    for binding in bindings:
        dependencies[binding.name] = collect_var_references(binding.expr) & local

    index_counter = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def visit(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlinks[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)
        for dependency in names:
            if dependency not in dependencies[node]:
                continue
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
            component.reverse()
            components.append(component)

    for name in names:
        if name not in indices:
            visit(name)
    return components


def is_syntactic_value(expr: Expr) -> bool:
    """Return whether an expression is a syntactic value subject to generalization."""
    if isinstance(expr, (Var, Lit, Lam)):
        return True
    if isinstance(expr, Record):
        return all(is_syntactic_value(value) for _, value in expr.fields)
    return False


def scheme_free_vars(scheme: Scheme) -> set[str]:
    """Return the free variables of a scheme outside its quantifiers."""
    result = free_vars(scheme.body)
    for constraint in scheme.constraints:
        result |= free_vars(constraint.target)
    return result - set(scheme.quantified)


def environment_free_vars(env: Mapping[str, Scheme]) -> set[str]:
    """Return the union of free variables of every scheme in an environment."""
    result: set[str] = set()
    for scheme in env.values():
        result |= scheme_free_vars(scheme)
    return result


def instantiate(scheme: Scheme, fresh_names: Sequence[str]) -> TypeTerm:
    """Instantiate a quantified scheme with the supplied fresh variables."""
    subst = {
        name: TVar(fresh) for name, fresh in zip(scheme.quantified, fresh_names)
    }
    return normalize_type(apply_substitution(subst, scheme.body))


def _rename_first_appearance(
    quantified: Sequence[str],
    body: TypeTerm,
    constraints: Sequence[TraitConstraint],
) -> tuple[tuple[str, ...], TypeTerm, tuple[TraitConstraint, ...]]:
    order: list[str] = []

    def note(term: TypeTerm) -> None:
        for name in _preorder_vars(term):
            if name in quantified and name not in order:
                order.append(name)

    note(body)
    for constraint in constraints:
        note(constraint.target)
    for name in quantified:
        if name not in order:
            order.append(name)
    mapping = {name: TVar(f"t{index}") for index, name in enumerate(order)}
    new_body = apply_substitution(mapping, body)
    new_constraints = tuple(
        TraitConstraint(
            constraint.trait_name,
            apply_substitution(mapping, constraint.target),
        )
        for constraint in constraints
    )
    return tuple(mapping[name].name for name in order), new_body, new_constraints


def _preorder_vars(term: TypeTerm) -> list[str]:
    if isinstance(term, TVar):
        return [term.name]
    if isinstance(term, TCon):
        result: list[str] = []
        for arg in term.args:
            result.extend(_preorder_vars(arg))
        return result
    if isinstance(term, TFun):
        return _preorder_vars(term.param) + _preorder_vars(term.ret)
    if isinstance(term, TRecord):
        result = []
        for _, field_type in term.fields:
            result.extend(_preorder_vars(field_type))
        return result
    if isinstance(term, TProj):
        return _preorder_vars(term.target)
    return []


def canonicalize_constraints(
    constraints: Sequence[TraitConstraint],
    traits: Mapping[str, TraitDef],
) -> tuple[TraitConstraint, ...]:
    """Sort, deduplicate, and drop supertrait-subsumed constraints."""
    unique: list[TraitConstraint] = []
    for constraint in constraints:
        normalized = TraitConstraint(
            constraint.trait_name, normalize_type(constraint.target)
        )
        if normalized not in unique:
            unique.append(normalized)
    kept: list[TraitConstraint] = []
    for constraint in unique:
        subsumed = False
        for other in unique:
            if other is constraint or other.target != constraint.target:
                continue
            if constraint.trait_name in _supertrait_closure(other.trait_name, traits):
                subsumed = True
                break
        if not subsumed:
            kept.append(constraint)
    kept.sort(key=lambda item: (item.trait_name, _type_repr(item.target)))
    return tuple(kept)


def _supertrait_closure(
    trait_name: str,
    traits: Mapping[str, TraitDef],
    seen: frozenset[str] = frozenset(),
) -> set[str]:
    if trait_name in seen or trait_name not in traits:
        return set()
    result: set[str] = set()
    for supertrait in traits[trait_name].supertraits:
        result.add(supertrait)
        result |= _supertrait_closure(supertrait, traits, seen | {trait_name})
    return result


def alpha_normalize(scheme: Scheme) -> Scheme:
    """Alpha-normalize a scheme into canonical form."""
    constraints = canonicalize_constraints(scheme.constraints, {})
    renamed, body, normalized_constraints = _rename_first_appearance(
        scheme.quantified, normalize_type(scheme.body), constraints
    )
    return Scheme(renamed, body, normalized_constraints)


def _type_repr(term: TypeTerm) -> str:
    if isinstance(term, TVar):
        return term.name
    if isinstance(term, TCon):
        if not term.args:
            return term.name
        return f"{term.name}[{','.join(_type_repr(arg) for arg in term.args)}]"
    if isinstance(term, TFun):
        return f"({_type_repr(term.param)}->{_type_repr(term.ret)})"
    if isinstance(term, TRecord):
        fields = ",".join(f"{name}:{_type_repr(ty)}" for name, ty in term.fields)
        return "{" + fields + "}"
    if isinstance(term, TProj):
        return f"<{_type_repr(term.target)} as {term.trait_name}>{term.assoc_name}"
    return "?"


def scheme_repr(scheme: Scheme) -> str:
    """Render a scheme into a stable textual representation."""
    normalized = alpha_normalize(scheme)
    quantified = ",".join(normalized.quantified)
    constraints = ",".join(
        f"{constraint.trait_name}:{_type_repr(constraint.target)}"
        for constraint in normalized.constraints
    )
    return (
        f"forall[{quantified}].{_type_repr(normalized.body)}"
        f" where [{constraints}]"
    )


def trait_repr(trait: TraitDef) -> str:
    """Render a trait definition into a stable textual representation."""
    methods = sorted(
        f"{method.name}({','.join(_type_repr(param) for param in method.params)})"
        f":{_type_repr(method.ret)}"
        for method in trait.methods
    )
    return (
        f"trait {trait.name}<{trait.type_param}>"
        f" super[{','.join(sorted(trait.supertraits))}]"
        f" methods[{','.join(methods)}]"
        f" assoc[{','.join(sorted(trait.assoc_types))}]"
    )


def impl_repr(impl: TraitImpl) -> str:
    """Render a trait implementation into a stable textual representation."""
    bounds = sorted(
        f"{constraint.trait_name}:{_type_repr(normalize_type(constraint.target))}"
        for constraint in impl.bounds
    )
    assoc = sorted(
        f"{name}:{_type_repr(normalize_type(ty))}"
        for name, ty in impl.assoc_bindings
    )
    return (
        f"impl {impl.trait_name} for {_type_repr(normalize_type(impl.head))}"
        f" bounds[{','.join(bounds)}] assoc[{','.join(assoc)}]"
    )


def signature_digest(schemes: Mapping[str, Scheme]) -> str:
    """Build the exported binding signature digest for a module."""
    entries = sorted(f"{name}:{scheme_repr(scheme)}" for name, scheme in schemes.items())
    return "\n".join(entries)


def declaration_digest(module: ModuleDef) -> str:
    """Build the declaration digest covering local traits and implementations."""
    parts = [f"types[{','.join(sorted(module.type_decls))}]"]
    parts.extend(sorted(trait_repr(trait) for trait in module.traits))
    parts.extend(sorted(impl_repr(impl) for impl in module.impls))
    return "\n".join(parts)


def reduce_projection(
    module_id: str,
    term: TypeTerm,
    impls: Sequence[TraitImpl],
    traits: Mapping[str, TraitDef],
    seen: frozenset[str] = frozenset(),
) -> TypeTerm:
    """Reduce associated type projections, rejecting ambiguous reductions."""
    if isinstance(term, TProj):
        target = reduce_projection(module_id, term.target, impls, traits, seen)
        key = f"{term.trait_name}.{term.assoc_name}.{_type_repr(normalize_type(target))}"
        if key in seen:
            return TProj(target, term.trait_name, term.assoc_name)
        results: list[TypeTerm] = []
        for impl in impls:
            if impl.trait_name != term.trait_name:
                continue
            matched = match_head(impl.head, target)
            if matched is None:
                continue
            for assoc_name, assoc_type in impl.assoc_bindings:
                if assoc_name != term.assoc_name:
                    continue
                reduced = normalize_type(apply_substitution(matched, assoc_type))
                if reduced not in results:
                    results.append(reduced)
        if len(results) > 1:
            raise TraitCoherenceError(
                f"projection {term.trait_name}.{term.assoc_name} is ambiguous",
                module_id,
                term.trait_name,
            )
        if results:
            return reduce_projection(
                module_id, results[0], impls, traits, seen | {key}
            )
        return TProj(target, term.trait_name, term.assoc_name)
    if isinstance(term, TCon):
        return TCon(
            term.name,
            tuple(
                reduce_projection(module_id, arg, impls, traits, seen)
                for arg in term.args
            ),
        )
    if isinstance(term, TFun):
        return TFun(
            reduce_projection(module_id, term.param, impls, traits, seen),
            reduce_projection(module_id, term.ret, impls, traits, seen),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple(
                (name, reduce_projection(module_id, ty, impls, traits, seen))
                for name, ty in term.fields
            )
        )
    return term


def closure_ids(
    module_id: str,
    modules: Mapping[str, ModuleDef],
) -> list[str]:
    """Return the module and its transitive imports in dependency-first order."""
    ordered: list[str] = []
    visited: set[str] = set()

    def visit(current: str) -> None:
        if current in visited:
            return
        visited.add(current)
        for imported in modules[current].imports:
            visit(imported)
        ordered.append(current)

    visit(module_id)
    return ordered


def visible_declarations(
    module_id: str,
    modules: Mapping[str, ModuleDef],
) -> tuple[dict[str, TraitDef], list[TraitImpl]]:
    """Collect traits and implementations visible from a module's import closure."""
    traits: dict[str, TraitDef] = {}
    impls: list[TraitImpl] = []
    for closure_id in closure_ids(module_id, modules):
        closure_module = modules[closure_id]
        for trait in closure_module.traits:
            traits.setdefault(trait.name, trait)
        impls.extend(closure_module.impls)
    return traits, impls


def check_coherence(
    module: ModuleDef,
    traits: Mapping[str, TraitDef],
    impls: Sequence[TraitImpl],
) -> None:
    """Verify trait supertrait acyclicity, orphan legality, entailment, and head overlap."""
    for trait in traits.values():
        for method in trait.methods:
            if any(has_duplicate_fields(term) for term in method.params) or has_duplicate_fields(
                method.ret
            ):
                raise TypeCheckError(
                    f"trait {trait.name} declares a duplicate record field",
                    module.module_id,
                    trait.name,
                )
        if len(trait.methods) != len({method.name for method in trait.methods}):
            raise TraitCoherenceError(
                f"trait {trait.name} declares duplicate methods",
                module.module_id,
                trait.name,
            )
        if len(trait.assoc_types) != len(set(trait.assoc_types)):
            raise TraitCoherenceError(
                f"trait {trait.name} declares duplicate associated types",
                module.module_id,
                trait.name,
            )
    _check_supertrait_acyclicity(module, traits)
    local_traits = {trait.name for trait in module.traits}
    local_types = set(module.type_decls)
    for impl in impls:
        if (
            has_duplicate_fields(impl.head)
            or any(has_duplicate_fields(bound.target) for bound in impl.bounds)
            or any(has_duplicate_fields(term) for _, term in impl.assoc_bindings)
        ):
            raise TypeCheckError(
                f"implementation of {impl.trait_name} repeats a record field",
                module.module_id,
                impl.trait_name,
            )
        if len({name for name, _ in impl.assoc_bindings}) != len(impl.assoc_bindings):
            raise TraitCoherenceError(
                f"implementation of {impl.trait_name} binds an associated type twice",
                module.module_id,
                impl.trait_name,
            )
        trait = traits.get(impl.trait_name)
        if trait is not None:
            for assoc_name, _ in impl.assoc_bindings:
                if assoc_name not in trait.assoc_types:
                    raise TraitCoherenceError(
                        f"implementation of {impl.trait_name} binds undeclared "
                        f"associated type {assoc_name}",
                        module.module_id,
                        impl.trait_name,
                    )
        closure = _supertrait_closure(impl.trait_name, traits)
        for bound in impl.bounds:
            if bound.trait_name in closure:
                continue
            if not any(
                _bound_is_entailed(bound, candidate)
                for candidate in impls
                if candidate.trait_name == bound.trait_name
            ):
                raise TraitCoherenceError(
                    f"implementation of {impl.trait_name} requires unrelated trait "
                    f"{bound.trait_name}",
                    module.module_id,
                    impl.trait_name,
                )
        if impl in module.impls:
            root = _head_root(impl.head)
            if impl.trait_name not in local_traits and (
                root is None or root not in local_types
            ):
                raise TraitCoherenceError(
                    f"implementation of {impl.trait_name} is orphaned",
                    module.module_id,
                    impl.trait_name,
                )
    _check_overlap(module, impls)


def _bound_is_entailed(bound: TraitConstraint, candidate: TraitImpl) -> bool:
    """Return whether a visible impl head unifies with a required bound target."""
    subst: dict[str, TypeTerm] = {}
    return try_unify(
        freshen(candidate.head, "entail"), bound.target, subst
    )


def _head_root(term: TypeTerm) -> str | None:
    if isinstance(term, TCon):
        return term.name
    return None


def _check_supertrait_acyclicity(
    module: ModuleDef,
    traits: Mapping[str, TraitDef],
) -> None:
    visited: set[str] = set()
    active: set[str] = set()

    def visit(name: str) -> None:
        if name in active:
            raise TraitCoherenceError(
                f"trait {name} participates in a supertrait cycle",
                module.module_id,
                name,
            )
        if name in visited or name not in traits:
            return
        active.add(name)
        for supertrait in traits[name].supertraits:
            visit(supertrait)
        active.discard(name)
        visited.add(name)

    for name in traits:
        visit(name)


def _check_overlap(module: ModuleDef, impls: Sequence[TraitImpl]) -> None:
    for index, first in enumerate(impls):
        for second in impls[index + 1 :]:
            if first.trait_name != second.trait_name:
                continue
            subst: dict[str, TypeTerm] = {}
            left = freshen(first.head, "overlap.left")
            right = freshen(second.head, "overlap.right")
            if try_unify(left, right, subst):
                raise TraitCoherenceError(
                    f"implementation heads for {first.trait_name} overlap",
                    module.module_id,
                    first.trait_name,
                )


def discharge_constraints(
    module: ModuleDef,
    constraints: Sequence[TraitConstraint],
    impls: Sequence[TraitImpl],
    traits: Mapping[str, TraitDef],
) -> None:
    """Discharge concrete constraints recursively with a bounded depth."""
    for constraint in constraints:
        _discharge(module, constraint.trait_name, constraint.target, impls, traits, 0)


def _discharge(
    module: ModuleDef,
    trait_name: str,
    target: TypeTerm,
    impls: Sequence[TraitImpl],
    traits: Mapping[str, TraitDef],
    depth: int,
) -> None:
    if depth > MAX_DISCHARGE_DEPTH:
        raise TraitCoherenceError(
            f"constraint discharge for {trait_name} exceeded the depth bound",
            module.module_id,
            trait_name,
        )
    if trait_name not in traits:
        return
    for supertrait in traits[trait_name].supertraits:
        _discharge(
            module,
            supertrait,
            target,
            impls,
            traits,
            depth + 1,
        )
    for impl in impls:
        if impl.trait_name != trait_name:
            continue
        matched = match_head(impl.head, normalize_type(target))
        if matched is None:
            continue
        for bound in impl.bounds:
            bound_target = apply_substitution(matched, bound.target)
            _discharge(
                module,
                bound.trait_name,
                bound_target,
                impls,
                traits,
                depth + 1,
            )
        return
    return


class _Inferencer:
    """Local Hindley-Milner inference engine over a module's bindings."""

    def __init__(
        self,
        module_id: str,
        traits: Mapping[str, TraitDef],
        impls: Sequence[TraitImpl],
    ) -> None:
        self.module_id = module_id
        self.traits = traits
        self.impls = impls
        self.subst: dict[str, TypeTerm] = {}
        self.constraints: list[TraitConstraint] = []
        self._counter = 0

    def fresh(self) -> TVar:
        self._counter += 1
        return TVar(f"?{self._counter}")

    def apply(self, term: TypeTerm) -> TypeTerm:
        return apply_substitution(self.subst, term)

    def unify(self, left: TypeTerm, right: TypeTerm) -> None:
        try:
            unify_types(left, right, self.subst)
        except UnificationError as error:
            raise TypeCheckError(
                f"unification failure: {error.message}", self.module_id, ""
            ) from error

    def generalize(
        self,
        env: Mapping[str, Scheme],
        term: TypeTerm,
        expansive: bool,
    ) -> Scheme:
        body = self.apply(term)
        env_free = environment_free_vars(env)
        constraints = tuple(
            TraitConstraint(c.trait_name, self.apply(c.target))
            for c in self.constraints
        )
        constraint_free: set[str] = set()
        for constraint in constraints:
            constraint_free |= free_vars(constraint.target)
        free = (free_vars(body) | constraint_free) - env_free
        if expansive:
            if free:
                raise TypeCheckError(
                    "expansive binding retains ungeneralized type variables",
                    self.module_id,
                    "",
                )
            return Scheme((), body, canonicalize_constraints(constraints, self.traits))
        quantified = tuple(sorted(free))
        for constraint in constraints:
            missing = (
                set(free_vars(constraint.target)) & set(quantified)
            ) - free_vars(body)
            if missing:
                raise TraitCoherenceError(
                    "trait constraint mentions a variable absent from the body",
                    self.module_id,
                    constraint.trait_name,
                )
        constraints = canonicalize_constraints(constraints, self.traits)
        return Scheme(quantified, body, constraints)

    def instantiate(self, scheme: Scheme) -> TypeTerm:
        names = [self.fresh().name for _ in scheme.quantified]
        return instantiate(scheme, names)

    def infer(self, expr: Expr, env: Mapping[str, Scheme]) -> TypeTerm:
        if isinstance(expr, Var):
            scheme = env.get(expr.name)
            if scheme is None:
                raise TypeCheckError(
                    f"unbound variable {expr.name}", self.module_id, expr.name
                )
            return self.instantiate(scheme)
        if isinstance(expr, Lit):
            return TCon(expr.kind)
        if isinstance(expr, Lam):
            parameter = self.fresh()
            extended = dict(env)
            extended[expr.param] = Scheme((), parameter)
            return TFun(parameter, self.infer(expr.body, extended))
        if isinstance(expr, App):
            function_type = self.infer(expr.func, env)
            argument_type = self.infer(expr.arg, env)
            result = self.fresh()
            self.unify(function_type, TFun(argument_type, result))
            return result
        if isinstance(expr, Let):
            value_type = self.infer(expr.value, env)
            scheme = self.generalize(env, value_type, not is_syntactic_value(expr.value))
            extended = dict(env)
            extended[expr.name] = scheme
            return self.infer(expr.body, extended)
        if isinstance(expr, Record):
            names = [name for name, _ in expr.fields]
            if len(names) != len(set(names)):
                raise TypeCheckError(
                    "record literal repeats a field name", self.module_id, ""
                )
            fields = tuple((name, self.infer(value, env)) for name, value in expr.fields)
            return TRecord(tuple(sorted(fields, key=lambda item: item[0])))
        if isinstance(expr, FieldAccess):
            target_type = self.apply(self.infer(expr.target, env))
            if isinstance(target_type, TRecord):
                fields = dict(target_type.fields)
                selected = fields.get(expr.field_name)
                if selected is None:
                    raise TypeCheckError(
                        f"record has no field {expr.field_name}",
                        self.module_id,
                        expr.field_name,
                    )
                return selected
            field_type = self.fresh()
            self.unify(target_type, TRecord(((expr.field_name, field_type),)))
            return field_type
        if isinstance(expr, TraitMethodCall):
            return self._infer_trait_call(expr, env)
        raise TypeCheckError("unsupported expression form", self.module_id, "")

    def _infer_trait_call(
        self,
        expr: TraitMethodCall,
        env: Mapping[str, Scheme],
    ) -> TypeTerm:
        trait = self.traits.get(expr.trait_name)
        if trait is None:
            raise TraitCoherenceError(
                f"trait {expr.trait_name} is not visible",
                self.module_id,
                expr.trait_name,
            )
        method = next(
            (candidate for candidate in trait.methods if candidate.name == expr.method_name),
            None,
        )
        if method is None:
            raise TraitCoherenceError(
                f"trait {expr.trait_name} has no method {expr.method_name}",
                self.module_id,
                expr.trait_name,
            )
        receiver_type = self.apply(self.infer(expr.receiver, env))
        self.constraints.append(TraitConstraint(expr.trait_name, receiver_type))
        if len(expr.args) != len(method.params):
            raise TypeCheckError(
                "trait method arity mismatch", self.module_id, expr.method_name
            )
        matched: dict[str, TypeTerm] | None = None
        for impl in self.impls:
            if impl.trait_name != expr.trait_name:
                continue
            candidate = match_head(impl.head, receiver_type)
            if candidate is not None:
                matched = candidate
                break
        substitution = matched
        if substitution is None:
            substitution = {trait.type_param: receiver_type}
        for parameter, argument in zip(method.params, expr.args):
            expected = apply_substitution(substitution, parameter)
            self.unify(expected, self.infer(argument, env))
        return apply_substitution(substitution, method.ret)


def type_check_module(
    module: ModuleDef,
    imported_env: Mapping[str, Scheme],
    traits: Mapping[str, TraitDef],
    impls: Sequence[TraitImpl],
) -> dict[str, Scheme]:
    """Infer certified binding schemes for a module in dependency-first order."""
    names = [binding.name for binding in module.bindings]
    if len(names) != len(set(names)):
        raise TypeCheckError(
            "module declares a duplicate top-level binding", module.module_id, ""
        )
    env: dict[str, Scheme] = dict(imported_env)
    schemes: dict[str, Scheme] = {}
    bindings = {binding.name: binding for binding in module.bindings}
    for component in strongly_connected_components(module.bindings):
        placeholders: dict[str, TVar] = {}
        component_env = dict(env)
        for name in component:
            placeholder = TVar(f"rec.{module.module_id}.{name}")
            placeholders[name] = placeholder
            component_env[name] = Scheme((), placeholder)
        inferencer = _Inferencer(module.module_id, traits, impls)
        inferred: dict[str, TypeTerm] = {}
        expansive = False
        for name in component:
            inferred[name] = inferencer.infer(bindings[name].expr, component_env)
            expansive = expansive or not is_syntactic_value(bindings[name].expr)
        for name in component:
            inferencer.unify(placeholders[name], inferred[name])
        scheme = inferencer.generalize(
            component_env, inferred[component[0]], expansive
        )
        for name in component:
            single = Scheme(
                scheme.quantified,
                inferencer.apply(inferred[name]),
                scheme.constraints,
            )
            normalized = alpha_normalize(single)
            schemes[name] = normalized
            env[name] = normalized
    return schemes


def check_constraints(
    module: ModuleDef,
    schemes: Mapping[str, Scheme],
    traits: Mapping[str, TraitDef],
    impls: Sequence[TraitImpl],
) -> None:
    """Discharge every concrete constraint in certified schemes."""
    for scheme in schemes.values():
        concrete = [
            constraint
            for constraint in scheme.constraints
            if not free_vars(constraint.target)
        ]
        discharge_constraints(module, concrete, impls, traits)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:18:03Z
# LAST_CHANGED: 2026-11-21T04:18:03Z
# CHANGES:
# - [2026-11-21T04:18:03Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:18:03Z
# QA_AUDIT: 2026-11-21T04:18:03Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from support.lib.framework import operation, override
from support.lib.lifecycle import singleton

from . import type_link_old_ext as ext
from .type_link_old import (
    DuplicateModuleError,
    MissingImportError,
    ModuleDef,
    ModuleDependencyCycleError,
    Scheme,
    TraitCoherenceError,
    TraitImpl,
    TypeCheckError,
    TypeLinker,
    TypeTerm,
    UnknownModuleError,
    WorkspaceReport,
)


@dataclass
class _Certification:
    """Certified snapshot produced by a successful module check."""

    digest: str
    declarations: str
    closure: str
    schemes: dict[str, Scheme] = field(default_factory=dict)
    dependency_digests: tuple[tuple[str, str, str], ...] = ()


@singleton
class TypeLinkerImpl(TypeLinker):
    """In-memory incremental type checker and linker over registered modules."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._certs: dict[str, _Certification] = {}
        self._checked: set[str] = set()
        self._rechecks: dict[str, int] = {}

    @override
    @operation
    def register_module(self, module: ModuleDef) -> None:
        """Register a new module in an unchecked state."""
        if module.module_id in self._modules:
            raise DuplicateModuleError(
                f"module {module.module_id} is already registered",
                module.module_id,
            )
        if module.module_id in module.imports:
            raise ModuleDependencyCycleError(
                f"module {module.module_id} imports itself",
                (module.module_id, module.module_id),
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module {module.module_id} imports unknown module {imported}",
                    module.module_id,
                    imported,
                )
        self._modules[module.module_id] = module
        self._checked.discard(module.module_id)
        self._rechecks[module.module_id] = 0

    @override
    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module and invalidate it plus its transitive dependents."""
        if module.module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module.module_id} is not registered", module.module_id
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module {module.module_id} imports unknown module {imported}",
                    module.module_id,
                    imported,
                )
        staged = dict(self._modules)
        staged[module.module_id] = module
        cycle = _find_cycle(staged)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                f"updating module {module.module_id} introduces a cycle",
                cycle,
            )
        self._modules[module.module_id] = module
        dependents = _transitive_dependents(self._modules, module.module_id)
        dependents.add(module.module_id)
        for dependent in dependents:
            self._checked.discard(dependent)
        self._certs.pop(module.module_id, None)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        importer = _importer_of(self._modules, module_id)
        if importer is not None:
            raise MissingImportError(
                f"module {module_id} is still imported by {importer}",
                importer,
                module_id,
            )
        del self._modules[module_id]
        self._checked.discard(module_id)
        self._certs.pop(module_id, None)
        self._rechecks.pop(module_id, None)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply upserts and removals, then verify the staged workspace."""
        modules = dict(self._modules)
        checked = set(self._checked)
        certs = dict(self._certs)
        rechecks = dict(self._rechecks)
        for upsert in upserts:
            if upsert.module_id in modules:
                certs.pop(upsert.module_id, None)
                for dependent in _transitive_dependents(modules, upsert.module_id):
                    checked.discard(dependent)
            modules[upsert.module_id] = upsert
            checked.discard(upsert.module_id)
            rechecks.setdefault(upsert.module_id, 0)
        upsert_ids = {upsert.module_id for upsert in upserts}
        for removal in removals:
            if removal in upsert_ids:
                continue
            if removal not in modules:
                raise UnknownModuleError(
                    f"module {removal} is not registered", removal
                )
            importer = _importer_of(modules, removal)
            if importer is not None:
                raise MissingImportError(
                    f"module {removal} is still imported by {importer}",
                    importer,
                    removal,
                )
            del modules[removal]
            checked.discard(removal)
            certs.pop(removal, None)
            rechecks.pop(removal, None)
        for upsert in upserts:
            for imported in upsert.imports:
                if imported not in modules:
                    raise MissingImportError(
                        f"module {upsert.module_id} imports unknown module {imported}",
                        upsert.module_id,
                        imported,
                    )
        cycle = _find_cycle(modules)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                "workspace batch introduces a module dependency cycle", cycle
            )
        report = _run_check(modules, checked, certs, rechecks)
        self._modules = modules
        self._checked = checked
        self._certs = certs
        self._rechecks = rechecks
        return report

    @override
    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally check all unchecked modules in dependency-first order."""
        modules = dict(self._modules)
        checked = set(self._checked)
        certs = dict(self._certs)
        rechecks = dict(self._rechecks)
        report = _run_check(modules, checked, certs, rechecks)
        self._checked = checked
        self._certs = certs
        self._rechecks = rechecks
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal scheme of a checked binding."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        certification = self._certs.get(module_id)
        if certification is None or module_id not in self._checked:
            raise TypeCheckError(
                f"module {module_id} is not checked", module_id, binding_name
            )
        scheme = certification.schemes.get(binding_name)
        if scheme is None:
            raise TypeCheckError(
                f"module {module_id} has no binding {binding_name}",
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
        """Resolve the unique visible implementation matching a target type."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        traits, impls = ext.visible_declarations(module_id, self._modules)
        if trait_name not in traits:
            raise TraitCoherenceError(
                f"trait {trait_name} is not visible from {module_id}",
                module_id,
                trait_name,
            )
        normalized_target = ext.reduce_projection(module_id, target_type, impls, traits)
        matches: list[TraitImpl] = []
        for impl in impls:
            if impl.trait_name != trait_name:
                continue
            subst: dict[str, TypeTerm] = {}
            if ext.try_unify(
                ext.freshen(impl.head, "resolve"), normalized_target, subst
            ):
                matches.append(impl)
        if len(matches) != 1:
            raise TraitCoherenceError(
                f"trait {trait_name} resolves to {len(matches)} implementations",
                module_id,
                trait_name,
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules))

    @override
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
        """Return the registered module definition."""
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        return self._modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether the module holds a certified checked state."""
        return module_id in self._checked

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times the module has been re-checked."""
        return self._rechecks.get(module_id, 0)


def _importer_of(modules: dict[str, ModuleDef], module_id: str) -> str | None:
    for other_id in sorted(modules):
        if other_id != module_id and module_id in modules[other_id].imports:
            return other_id
    return None


def _transitive_dependents(
    modules: dict[str, ModuleDef],
    module_id: str,
) -> set[str]:
    direct: dict[str, set[str]] = {}
    for mid, module in modules.items():
        for imported in module.imports:
            direct.setdefault(imported, set()).add(mid)
    dependents: set[str] = set()
    frontier = [module_id]
    while frontier:
        current = frontier.pop()
        for dependent in direct.get(current, set()):
            if dependent not in dependents:
                dependents.add(dependent)
                frontier.append(dependent)
    return dependents


def _find_cycle(modules: dict[str, ModuleDef]) -> tuple[str, ...] | None:
    visited: set[str] = set()
    path: list[str] = []

    def visit(node: str) -> tuple[str, ...] | None:
        if node in path:
            return tuple(path[path.index(node) :])
        if node in visited:
            return None
        visited.add(node)
        path.append(node)
        for imported in modules[node].imports:
            found = visit(imported)
            if found is not None:
                return found
        path.pop()
        return None

    for module_id in sorted(modules):
        found = visit(module_id)
        if found is not None:
            return found
    return None


def _topological_order(modules: dict[str, ModuleDef]) -> list[str]:
    ordered: list[str] = []
    visited: set[str] = set()

    def visit(module_id: str) -> None:
        if module_id in visited:
            return
        visited.add(module_id)
        for imported in modules[module_id].imports:
            visit(imported)
        ordered.append(module_id)

    for module_id in sorted(modules):
        visit(module_id)
    return ordered


def _closure_declaration_digest(
    module_id: str,
    modules: dict[str, ModuleDef],
) -> str:
    parts = [
        ext.declaration_digest(modules[closure_id])
        for closure_id in ext.closure_ids(module_id, modules)
    ]
    return "\n".join(parts)


def _cutoff_holds(
    module: ModuleDef,
    certification: _Certification,
    modules: dict[str, ModuleDef],
    certs: dict[str, _Certification],
) -> bool:
    if certification.closure != _closure_declaration_digest(module.module_id, modules):
        return False
    for imported, recorded_digest, _ in certification.dependency_digests:
        if certs[imported].digest != recorded_digest:
            return False
    return True


def _run_check(
    modules: dict[str, ModuleDef],
    checked: set[str],
    certs: dict[str, _Certification],
    rechecks: dict[str, int],
) -> WorkspaceReport:
    checked_modules: list[str] = []
    skipped_modules: list[str] = []
    total_bindings = 0
    for module_id in _topological_order(modules):
        module = modules[module_id]
        if module_id in checked:
            skipped_modules.append(module_id)
            continue
        certification = certs.get(module_id)
        if certification is not None and _cutoff_holds(
            module, certification, modules, certs
        ):
            checked.add(module_id)
            skipped_modules.append(module_id)
            continue
        traits, impls = ext.visible_declarations(module_id, modules)
        ext.check_coherence(module, traits, impls)
        imported_env: dict[str, Scheme] = {}
        origins: dict[str, str] = {}
        for imported in module.imports:
            for name, scheme in certs[imported].schemes.items():
                origin = origins.get(name)
                if origin is not None and origin != imported:
                    raise TypeCheckError(
                        f"binding {name} is imported ambiguously", module_id, name
                    )
                origins[name] = imported
                imported_env[name] = scheme
                imported_env[f"{imported}.{name}"] = scheme
        schemes = ext.type_check_module(module, imported_env, traits, impls)
        ext.check_constraints(module, schemes, traits, impls)
        declarations = ext.declaration_digest(module)
        digest = ext.signature_digest(schemes)
        dependency_digests = tuple(
            (
                imported,
                certs[imported].digest,
                certs[imported].declarations,
            )
            for imported in sorted(set(module.imports))
        )
        certs[module_id] = _Certification(
            digest=digest,
            declarations=declarations,
            closure=_closure_declaration_digest(module_id, modules),
            schemes=schemes,
            dependency_digests=dependency_digests,
        )
        checked.add(module_id)
        rechecks[module_id] = rechecks.get(module_id, 0) + 1
        checked_modules.append(module_id)
        total_bindings += len(schemes)
    return WorkspaceReport(
        tuple(checked_modules), tuple(skipped_modules), total_bindings
    )

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:18:50Z
# LAST_CHANGED: 2026-11-21T04:18:03Z
# CHANGES:
# - [2026-11-21T04:18:03Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:18:03Z
# CROSS_QA_A_AUDIT: 2026-11-21T04:18:47Z
# CROSS_QA_B_AUDIT: 2026-11-21T04:18:50Z
# PRE_REQ_AUDIT: 2026-11-21T04:18:10Z
# QA_AUDIT: 2026-11-21T04:18:03Z
# --- END AUTOFAB METADATA ---

# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_165425_deepseek-flash_type_link_old_baseline
# Timestamp: 2026-11-22T16:54:25.745186+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: baseline
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 74,368
#   Cached Inbound Tokens:   6,458,496
#   Outbound Tokens:         105,052
#   Total Tokens:            6,637,916
#   Financial Cost ($USD):   $0.0936
#   Wall Clock Duration:     593.12s
#   Step Latencies (s):      [578.4]
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       82
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Interface contracts for incremental Hindley-Milner type checking and linking."""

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
        """Replace an existing module definition and invalidate its dependents."""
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
# LAST_CLEANED: 2026-11-22T17:04:18Z
# LAST_CHANGED: 2026-11-22T17:04:18Z
# CHANGES:
# - [2026-11-22T17:04:18Z] [kind:behavior] [Lines: NEW] Delta: Updated +12 (TypeLinkError.__str__, TypeLinker.register_module, TypeLinker.update_module, TypeLinker.remove_module)
# COVERAGE_AUDIT: 2026-11-22T17:04:18Z
# QA_AUDIT: 2026-11-22T17:04:18Z
# TEST_REQ_AUDIT: 2026-11-22T17:04:18Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from typing import Collection, Sequence, cast
from support.lib.framework import operation, override
from support.lib.lifecycle import InTier, SystemTier, singleton
from . import type_link_old
from .type_link_old import (
    App,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    MethodSig,
    ModuleDef,
    ModuleDependencyCycleError,
    MissingImportError,
    DuplicateModuleError,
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
    TraitMethodCall,
    TypeCheckError,
    TypeLinkError,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)


def _new_var(counter: list[int]) -> TVar:
    """Allocate a fresh type variable name from a monotonic counter."""
    name = f"v{counter[0]}"
    counter[0] += 1
    return TVar(name)


def _ftv(term: TypeTerm) -> set[str]:
    """Collect the free type variable names mentioned in a term."""
    if isinstance(term, TVar):
        return {term.name}
    if isinstance(term, TCon):
        result: set[str] = set()
        for arg in term.args:
            result |= _ftv(arg)
        return result
    if isinstance(term, TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, TRecord):
        result = set()
        for _, field_type in term.fields:
            result |= _ftv(field_type)
        return result
    if isinstance(term, TProj):
        return _ftv(term.target)
    raise AssertionError("unknown type term")


def _apply(subst: dict[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    """Apply a variable substitution homomorphically over a type term."""
    if isinstance(term, TVar):
        if term.name in subst:
            return _apply(subst, subst[term.name])
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_apply(subst, arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_apply(subst, term.param), _apply(subst, term.ret))
    if isinstance(term, TRecord):
        return TRecord(tuple((name, _apply(subst, field_type)) for name, field_type in term.fields))
    if isinstance(term, TProj):
        return TProj(_apply(subst, term.target), term.trait_name, term.assoc_name)
    raise AssertionError("unknown type term")


def _occurs(name: str, term: TypeTerm) -> bool:
    """Report whether a type variable occurs inside a term."""
    if isinstance(term, TVar):
        return term.name == name
    if isinstance(term, TCon):
        return any(_occurs(name, arg) for arg in term.args)
    if isinstance(term, TFun):
        return _occurs(name, term.param) or _occurs(name, term.ret)
    if isinstance(term, TRecord):
        return any(_occurs(name, field_type) for _, field_type in term.fields)
    if isinstance(term, TProj):
        return _occurs(name, term.target)
    raise AssertionError("unknown type term")


def _rename(term: TypeTerm, mapping: dict[str, str]) -> TypeTerm:
    """Rename type variables according to a mapping."""
    if isinstance(term, TVar):
        if term.name in mapping:
            return TVar(mapping[term.name])
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_rename(arg, mapping) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_rename(term.param, mapping), _rename(term.ret, mapping))
    if isinstance(term, TRecord):
        return TRecord(tuple((name, _rename(field_type, mapping)) for name, field_type in term.fields))
    if isinstance(term, TProj):
        return TProj(_rename(term.target, mapping), term.trait_name, term.assoc_name)
    raise AssertionError("unknown type term")


def _normalize(term: TypeTerm) -> TypeTerm:
    """Canonicalize a term by sorting record fields recursively."""
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(_normalize(arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(_normalize(term.param), _normalize(term.ret))
    if isinstance(term, TRecord):
        fields = tuple(sorted(((name, _normalize(field_type)) for name, field_type in term.fields), key=lambda pair: pair[0]))
        return TRecord(fields)
    if isinstance(term, TProj):
        return TProj(_normalize(term.target), term.trait_name, term.assoc_name)
    raise AssertionError("unknown type term")


def _alpha_term(term: TypeTerm) -> TypeTerm:
    """Rename every type variable in first-appearance order to a canonical name."""
    order: list[str] = []

    def visit(node: TypeTerm) -> None:
        if isinstance(node, TVar):
            if node.name not in order:
                order.append(node.name)
        elif isinstance(node, TCon):
            for arg in node.args:
                visit(arg)
        elif isinstance(node, TFun):
            visit(node.param)
            visit(node.ret)
        elif isinstance(node, TRecord):
            for _, field_type in node.fields:
                visit(field_type)
        elif isinstance(node, TProj):
            visit(node.target)

    visit(term)
    mapping = {name: f"t{index}" for index, name in enumerate(order)}
    return _rename(term, mapping)


def _alpha_normalize(scheme: Scheme) -> Scheme:
    """Alpha-normalize a scheme body and its constraints canonically."""
    order: list[str] = []

    def visit(node: TypeTerm) -> None:
        if isinstance(node, TVar):
            if node.name in scheme.quantified and node.name not in order:
                order.append(node.name)
        elif isinstance(node, TCon):
            for arg in node.args:
                visit(arg)
        elif isinstance(node, TFun):
            visit(node.param)
            visit(node.ret)
        elif isinstance(node, TRecord):
            for _, field_type in node.fields:
                visit(field_type)
        elif isinstance(node, TProj):
            visit(node.target)

    visit(scheme.body)
    for constraint in scheme.constraints:
        visit(constraint.target)
    mapping = {name: f"t{index}" for index, name in enumerate(order)}
    body = _normalize(_rename(scheme.body, mapping))
    constraints = tuple(
        sorted(
            (TraitConstraint(constraint.trait_name, _normalize(_rename(constraint.target, mapping))) for constraint in scheme.constraints),
            key=lambda item: (item.trait_name, repr(item.target)),
        )
    )
    return Scheme(tuple(f"t{index}" for index in range(len(order))), body, constraints)


def _unify(
    subst: dict[str, TypeTerm],
    left: TypeTerm,
    right: TypeTerm,
    module_id: str,
    binding_name: str,
) -> None:
    """Unify two type terms, updating the substitution or failing under contract."""
    left = _apply(subst, left)
    right = _apply(subst, right)
    if isinstance(left, TVar) and isinstance(right, TVar) and left.name == right.name:
        return
    if isinstance(left, TVar):
        if _occurs(left.name, right):
            raise TypeCheckError("recursive type", module_id, binding_name)
        subst[left.name] = right
        return
    if isinstance(right, TVar):
        if _occurs(right.name, left):
            raise TypeCheckError("recursive type", module_id, binding_name)
        subst[right.name] = left
        return
    if isinstance(left, TCon) and isinstance(right, TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise TypeCheckError("constructor mismatch", module_id, binding_name)
        for left_arg, right_arg in zip(left.args, right.args):
            _unify(subst, left_arg, right_arg, module_id, binding_name)
        return
    if isinstance(left, TFun) and isinstance(right, TFun):
        _unify(subst, left.param, right.param, module_id, binding_name)
        _unify(subst, left.ret, right.ret, module_id, binding_name)
        return
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        left_fields = sorted(left.fields, key=lambda pair: pair[0])
        right_fields = sorted(right.fields, key=lambda pair: pair[0])
        if [name for name, _ in left_fields] != [name for name, _ in right_fields]:
            raise TypeCheckError("record field mismatch", module_id, binding_name)
        for (_, left_type), (_, right_type) in zip(left_fields, right_fields):
            _unify(subst, left_type, right_type, module_id, binding_name)
        return
    if isinstance(left, TProj) and isinstance(right, TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            raise TypeCheckError("projection mismatch", module_id, binding_name)
        _unify(subst, left.target, right.target, module_id, binding_name)
        return
    raise TypeCheckError("cannot unify types", module_id, binding_name)


def _match(subst: dict[str, TypeTerm], pattern: TypeTerm, target: TypeTerm) -> bool:
    """One-way pattern match a pattern term against a target term."""
    pattern = _apply(subst, pattern)
    if isinstance(pattern, TVar):
        subst[pattern.name] = target
        return True
    if isinstance(pattern, TCon) and isinstance(target, TCon):
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(_match(subst, pattern_arg, target_arg) for pattern_arg, target_arg in zip(pattern.args, target.args))
    if isinstance(pattern, TFun) and isinstance(target, TFun):
        return _match(subst, pattern.param, target.param) and _match(subst, pattern.ret, target.ret)
    if isinstance(pattern, TRecord) and isinstance(target, TRecord):
        pattern_fields = sorted(pattern.fields, key=lambda pair: pair[0])
        target_fields = sorted(target.fields, key=lambda pair: pair[0])
        if [name for name, _ in pattern_fields] != [name for name, _ in target_fields]:
            return False
        return all(_match(subst, pattern_type, target_type) for (_, pattern_type), (_, target_type) in zip(pattern_fields, target_fields))
    if isinstance(pattern, TProj) and isinstance(target, TProj):
        if pattern.trait_name != target.trait_name or pattern.assoc_name != target.assoc_name:
            return False
        return _match(subst, pattern.target, target.target)
    return False


def _unifiable(left: TypeTerm, right: TypeTerm) -> bool:
    """Report whether two terms unify under fresh variables."""
    try:
        _unify({}, _alpha_term(left), _alpha_term(right), "", "")
    except TypeCheckError:
        return False
    return True


def _duplicate_names(names: Sequence[str]) -> bool:
    """Report whether a sequence of names contains a duplicate."""
    return len(set(names)) != len(names)


def _find_duplicate_record(term: TypeTerm) -> bool:
    """Search a term for a record type declaring duplicate field names."""
    if isinstance(term, TRecord):
        names = [name for name, _ in term.fields]
        if _duplicate_names(names):
            return True
        return any(_find_duplicate_record(field_type) for _, field_type in term.fields)
    if isinstance(term, TCon):
        return any(_find_duplicate_record(arg) for arg in term.args)
    if isinstance(term, TFun):
        return _find_duplicate_record(term.param) or _find_duplicate_record(term.ret)
    if isinstance(term, TProj):
        return _find_duplicate_record(term.target)
    return False


def _instantiate(scheme: Scheme, counter: list[int]) -> tuple[TypeTerm, tuple[TraitConstraint, ...]]:
    """Instantiate a scheme with fresh unification variables."""
    mapping: dict[str, str] = {}
    for name in scheme.quantified:
        mapping[name] = _new_var(counter).name
    body = _rename(scheme.body, mapping)
    constraints = tuple(TraitConstraint(constraint.trait_name, _rename(constraint.target, mapping)) for constraint in scheme.constraints)
    return body, constraints


def _supertraits(trait_name: str, traits: dict[str, TraitDef]) -> set[str]:
    """Collect all transitive supertraits of a trait."""
    result: set[str] = set()
    stack = [trait_name]
    while stack:
        current = stack.pop()
        trait = traits.get(current)
        if trait is not None:
            for supertrait in trait.supertraits:
                if supertrait not in result:
                    result.add(supertrait)
                    stack.append(supertrait)
    result.discard(trait_name)
    return result


def _has_supertrait_cycle(trait_name: str, traits: dict[str, TraitDef]) -> bool:
    """Report whether a trait participates in a supertrait cycle."""
    visiting: set[str] = set()

    def visit(name: str) -> bool:
        if name in visiting:
            return True
        trait = traits.get(name)
        if trait is None:
            return False
        visiting.add(name)
        for supertrait in trait.supertraits:
            if visit(supertrait):
                return True
        visiting.discard(name)
        return False

    return visit(trait_name)


def _drop_subsumed(constraints: Sequence[TraitConstraint], traits: dict[str, TraitDef]) -> list[TraitConstraint]:
    """Drop constraints already implied by a more specific constraint on the same target."""
    result: list[TraitConstraint] = []
    for constraint in constraints:
        subsumed = False
        for other in constraints:
            if other is constraint:
                continue
            if _normalize(other.target) == _normalize(constraint.target) and constraint.trait_name in _supertraits(other.trait_name, traits):
                subsumed = True
                break
        if not subsumed:
            result.append(constraint)
    unique: list[TraitConstraint] = []
    for constraint in result:
        if constraint not in unique:
            unique.append(constraint)
    return unique


def _reduce_constraints(
    constraints: Sequence[TraitConstraint],
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, TraitDef],
    module_id: str,
    depth: int,
) -> list[TraitConstraint]:
    """Reduce concrete constraints against visible trait implementations."""
    if depth > 32:
        raise TraitCoherenceError("constraint discharge depth exceeded", module_id, "")
    reduced: list[TraitConstraint] = []
    for constraint in constraints:
        target = constraint.target
        if isinstance(target, TVar):
            reduced.append(constraint)
            continue
        match_subst: dict[str, TypeTerm] = {}
        matched: type_link_old.TraitImpl | None = None
        for impl in impls:
            if impl.trait_name != constraint.trait_name:
                continue
            candidate: dict[str, TypeTerm] = {}
            if _match(candidate, _alpha_term(impl.head), target):
                match_subst = candidate
                matched = impl
                break
        if matched is None:
            raise TraitCoherenceError("no matching trait implementation", module_id, constraint.trait_name)
        propagated = [TraitConstraint(bound.trait_name, _apply(match_subst, bound.target)) for bound in matched.bounds]
        reduced.extend(_reduce_constraints(propagated, impls, traits, module_id, depth + 1))
    return _drop_subsumed(reduced, traits)


def _generalize(
    env_ftv: set[str],
    term: TypeTerm,
    constraints: Sequence[TraitConstraint],
    module_id: str,
    binding_name: str,
    impls: Sequence[type_link_old.TraitImpl],
    traits: dict[str, TraitDef],
) -> Scheme:
    """Generalize a type term over variables absent from the environment."""
    reduced = _reduce_constraints(constraints, impls, traits, module_id, 0)
    term_ftv = _ftv(term)
    quantified = (term_ftv | set().union(*[_ftv(constraint.target) for constraint in reduced])) - env_ftv
    for constraint in reduced:
        ambiguous = (_ftv(constraint.target) & quantified) - term_ftv
        if ambiguous:
            raise TraitCoherenceError("ambiguous trait constraint", module_id, constraint.trait_name)
    ordered = tuple(sorted(quantified))
    canonical = tuple(sorted(reduced, key=lambda item: (item.trait_name, repr(_normalize(item.target)))))
    return Scheme(ordered, _normalize(term), canonical)


def _is_syntactic_value(expr: Expr) -> bool:
    """Report whether an expression is a syntactic value for value-restriction purposes."""
    if isinstance(expr, (Var, Lit, Lam)):
        return True
    if isinstance(expr, Record):
        return all(_is_syntactic_value(field_expr) for _, field_expr in expr.fields)
    if isinstance(expr, Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_vars(expr: Expr) -> set[str]:
    """Collect free local variable references of an expression."""
    if isinstance(expr, Var):
        if "." in expr.name:
            return set()
        return {expr.name}
    if isinstance(expr, Lit):
        return set()
    if isinstance(expr, Lam):
        return _free_vars(expr.body) - {expr.param}
    if isinstance(expr, App):
        return _free_vars(expr.func) | _free_vars(expr.arg)
    if isinstance(expr, Let):
        return _free_vars(expr.value) | (_free_vars(expr.body) - {expr.name})
    if isinstance(expr, Record):
        result: set[str] = set()
        for _, field_expr in expr.fields:
            result |= _free_vars(field_expr)
        return result
    if isinstance(expr, FieldAccess):
        return _free_vars(expr.target)
    if isinstance(expr, TraitMethodCall):
        result = _free_vars(expr.receiver)
        for arg in expr.args:
            result |= _free_vars(arg)
        return result
    raise AssertionError("unknown expression")


def _scc_order(dependencies: dict[str, set[str]]) -> list[list[str]]:
    """Partition bindings into dependency-first strongly connected components."""
    index: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[list[str]] = []
    counter = [0]

    def strongconnect(node: str) -> None:
        index[node] = counter[0]
        lowlink[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for dependency in sorted(dependencies[node]):
            if dependency not in index:
                strongconnect(dependency)
                lowlink[node] = min(lowlink[node], lowlink[dependency])
            elif dependency in on_stack:
                lowlink[node] = min(lowlink[node], index[dependency])
        if lowlink[node] == index[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            components.append(sorted(component))

    for node in sorted(dependencies):
        if node not in index:
            strongconnect(node)
    return components


def _lookup_scheme(
    name: str,
    env: dict[str, Scheme],
    module: ModuleDef,
    snapshots: dict[str, dict[str, Scheme]],
) -> Scheme:
    """Resolve a variable reference against the local environment and module imports."""
    if name in env:
        return env[name]
    if "." in name:
        qualifier, binding = name.split(".", 1)
        snapshot = snapshots.get(qualifier)
        if qualifier in module.imports and snapshot is not None and binding in snapshot:
            return snapshot[binding]
        raise TypeCheckError("unknown binding", module.module_id, name)
    raise TypeCheckError("unknown binding", module.module_id, name)


def _project_field(
    subst: dict[str, TypeTerm],
    term: TypeTerm,
    field_name: str,
    module_id: str,
    binding_name: str,
    counter: list[int],
) -> TypeTerm:
    """Project a record field type out of a resolved type term."""
    resolved = _apply(subst, term)
    if isinstance(resolved, TRecord):
        for name, field_type in resolved.fields:
            if name == field_name:
                return field_type
        raise TypeCheckError("unknown record field", module_id, binding_name)
    if isinstance(resolved, TVar):
        fresh = _new_var(counter)
        subst[resolved.name] = TRecord(((field_name, fresh),))
        return fresh
    raise TypeCheckError("field access on non-record", module_id, binding_name)


def _infer_expr(
    expr: Expr,
    env: dict[str, Scheme],
    subst: dict[str, TypeTerm],
    counter: list[int],
    module: ModuleDef,
    snapshots: dict[str, dict[str, Scheme]],
    traits: dict[str, TraitDef],
    impls: Sequence[type_link_old.TraitImpl],
    binding_name: str,
) -> tuple[TypeTerm, list[TraitConstraint]]:
    """Infer the principal type of an expression under the current environment."""
    module_id = module.module_id
    if isinstance(expr, Var):
        scheme = _lookup_scheme(expr.name, env, module, snapshots)
        body, instantiated = _instantiate(scheme, counter)
        return body, list(instantiated)
    if isinstance(expr, Lit):
        return TCon(expr.kind), []
    if isinstance(expr, Lam):
        parameter = _new_var(counter)
        extended = dict(env)
        extended[expr.param] = Scheme((), parameter)
        body_type, constraints = _infer_expr(expr.body, extended, subst, counter, module, snapshots, traits, impls, binding_name)
        return TFun(parameter, body_type), constraints
    if isinstance(expr, App):
        function_type, function_constraints = _infer_expr(expr.func, env, subst, counter, module, snapshots, traits, impls, binding_name)
        argument_type, argument_constraints = _infer_expr(expr.arg, env, subst, counter, module, snapshots, traits, impls, binding_name)
        result = _new_var(counter)
        _unify(subst, function_type, TFun(argument_type, result), module_id, binding_name)
        return result, function_constraints + argument_constraints
    if isinstance(expr, Let):
        value_type, value_constraints = _infer_expr(expr.value, env, subst, counter, module, snapshots, traits, impls, binding_name)
        env_ftv: set[str] = set()
        for scheme in env.values():
            env_ftv |= _ftv(scheme.body)
        applied_constraints = [TraitConstraint(constraint.trait_name, _apply(subst, constraint.target)) for constraint in value_constraints]
        scheme = _generalize(env_ftv, value_type, applied_constraints, module_id, binding_name, impls, traits)
        extended = dict(env)
        extended[expr.name] = scheme
        body_type, body_constraints = _infer_expr(expr.body, extended, subst, counter, module, snapshots, traits, impls, binding_name)
        return body_type, body_constraints
    if isinstance(expr, Record):
        names = [name for name, _ in expr.fields]
        if _duplicate_names(names):
            raise TypeCheckError("duplicate record field", module_id, binding_name)
        fields: list[tuple[str, TypeTerm]] = []
        constraints: list[TraitConstraint] = []
        for name, field_expr in expr.fields:
            field_type, field_constraints = _infer_expr(field_expr, env, subst, counter, module, snapshots, traits, impls, binding_name)
            fields.append((name, field_type))
            constraints.extend(field_constraints)
        return TRecord(tuple(sorted(fields, key=lambda pair: pair[0]))), constraints
    if isinstance(expr, FieldAccess):
        target_type, constraints = _infer_expr(expr.target, env, subst, counter, module, snapshots, traits, impls, binding_name)
        return _project_field(subst, target_type, expr.field_name, module_id, binding_name, counter), constraints
    if isinstance(expr, TraitMethodCall):
        trait = traits.get(expr.trait_name)
        if trait is None:
            raise TraitCoherenceError("unknown trait", module_id, expr.trait_name)
        method: MethodSig | None = None
        for candidate in trait.methods:
            if candidate.name == expr.method_name:
                method = candidate
                break
        if method is None:
            raise TraitCoherenceError("unknown trait method", module_id, expr.trait_name)
        if len(expr.args) != len(method.params):
            raise TypeCheckError("trait method arity mismatch", module_id, binding_name)
        signature_vars: list[str] = []
        for term in (*method.params, method.ret):
            for name in _ftv(term):
                if name not in signature_vars:
                    signature_vars.append(name)
        mapping = {name: _new_var(counter).name for name in signature_vars}
        parameters = [_rename(term, mapping) for term in method.params]
        result_type = _rename(method.ret, mapping)
        receiver_type, constraints = _infer_expr(expr.receiver, env, subst, counter, module, snapshots, traits, impls, binding_name)
        for argument, parameter in zip(expr.args, parameters):
            argument_type, argument_constraints = _infer_expr(argument, env, subst, counter, module, snapshots, traits, impls, binding_name)
            _unify(subst, argument_type, parameter, module_id, binding_name)
            constraints.extend(argument_constraints)
        constraints.append(TraitConstraint(expr.trait_name, receiver_type))
        return result_type, constraints
    raise AssertionError("unknown expression")


def _env_ftv(env: dict[str, Scheme], excluded: Collection[str]) -> set[str]:
    """Collect the free type variables of the environment excluding some keys."""
    result: set[str] = set()
    for name, scheme in env.items():
        if name not in excluded:
            result |= _ftv(scheme.body)
    return result


def _infer_module(
    module: ModuleDef,
    snapshots: dict[str, dict[str, Scheme]],
    traits: dict[str, TraitDef],
    impls: Sequence[type_link_old.TraitImpl],
) -> dict[str, Scheme]:
    """Infer and generalize all top-level bindings of a module."""
    env: dict[str, Scheme] = {}
    for import_id in module.imports:
        for name, scheme in snapshots.get(import_id, {}).items():
            env.setdefault(name, scheme)
    subst: dict[str, TypeTerm] = {}
    counter = [0]
    results: dict[str, Scheme] = {}
    definitions = {binding.name: binding for binding in module.bindings}
    dependencies = {binding.name: _free_vars(binding.expr) & set(definitions) for binding in module.bindings}
    for component in _scc_order(dependencies):
        monomorphic: dict[str, TypeTerm] = {}
        for name in component:
            monomorphic[name] = _new_var(counter)
            env[name] = Scheme((), monomorphic[name])
        env_ftv = _env_ftv(env, component)
        constraints_by_name: dict[str, list[TraitConstraint]] = {}
        for name in component:
            expression = definitions[name].expr
            inferred, constraints = _infer_expr(expression, env, subst, counter, module, snapshots, traits, impls, name)
            _unify(subst, inferred, monomorphic[name], module.module_id, name)
            constraints_by_name[name] = constraints
        for name in component:
            inferred = _apply(subst, monomorphic[name])
            expression = definitions[name].expr
            if not _is_syntactic_value(expression) and _ftv(inferred) - env_ftv:
                raise TypeCheckError("value restriction violation", module.module_id, name)
            applied = [TraitConstraint(constraint.trait_name, _apply(subst, constraint.target)) for constraint in constraints_by_name[name]]
            scheme = _generalize(env_ftv, inferred, applied, module.module_id, name, impls, traits)
            normalized = _alpha_normalize(scheme)
            results[name] = normalized
            env[name] = normalized
    return results


def _trait_digest(module: ModuleDef) -> tuple[object, ...]:
    """Build a canonical digest of a module's trait definitions and implementations."""
    traits = tuple(
        sorted(
            (
                trait.name,
                len(trait.supertraits),
                tuple(sorted(trait.supertraits)),
                tuple(sorted(trait.assoc_types)),
                tuple(sorted((method.name, tuple(repr(_alpha_term(parameter)) for parameter in method.params), repr(_alpha_term(method.ret))) for method in trait.methods)),
            )
            for trait in module.traits
        )
    )
    impls = tuple(
        sorted(
            (
                impl.trait_name,
                repr(_alpha_term(impl.head)),
                tuple(sorted((bound.trait_name, repr(_alpha_term(bound.target))) for bound in impl.bounds)),
                tuple(sorted((assoc_name, repr(_alpha_term(assoc_type))) for assoc_name, assoc_type in impl.assoc_bindings)),
            )
            for impl in module.impls
        )
    )
    return (traits, impls)


def _signature_digest(module: ModuleDef, schemes: dict[str, Scheme]) -> tuple[object, ...]:
    """Build a canonical exported signature digest for incremental comparison."""
    bindings = tuple(sorted((name, repr(scheme)) for name, scheme in schemes.items()))
    declarations = tuple(sorted(module.type_decls))
    return (bindings, declarations, _trait_digest(module))


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker, InTier[SystemTier]):
    """In-memory incremental Hindley-Milner type checker and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._checked: set[str] = set()
        self._recheck: dict[str, int] = {}
        self._snapshots: dict[str, dict[str, Scheme]] = {}
        self._digests: dict[str, tuple[object, ...]] = {}
        self._trait_digests: dict[str, tuple[object, ...]] = {}
        self._certified_defs: dict[str, ModuleDef] = {}
        self._import_digests: dict[str, dict[str, tuple[object, ...]]] = {}

    def _capture(self) -> tuple[object, ...]:
        """Capture the complete mutable workspace state for rollback."""
        return (
            dict(self._modules),
            set(self._checked),
            dict(self._recheck),
            {key: dict(value) for key, value in self._snapshots.items()},
            dict(self._digests),
            dict(self._trait_digests),
            dict(self._certified_defs),
            {key: dict(value) for key, value in self._import_digests.items()},
        )

    def _restore(self, state: tuple[object, ...]) -> None:
        """Restore a previously captured workspace state."""
        self._modules = cast(dict[str, ModuleDef], state[0])
        self._checked = cast(set[str], state[1])
        self._recheck = cast(dict[str, int], state[2])
        self._snapshots = cast(dict[str, dict[str, Scheme]], state[3])
        self._digests = cast(dict[str, tuple[object, ...]], state[4])
        self._trait_digests = cast(dict[str, tuple[object, ...]], state[5])
        self._certified_defs = cast(dict[str, ModuleDef], state[6])
        self._import_digests = cast(dict[str, dict[str, tuple[object, ...]]], state[7])

    def _closure(self, module_id: str) -> list[str]:
        """Collect the transitive import closure of a module in breadth-first order."""
        order: list[str] = [module_id]
        seen = {module_id}
        position = 0
        while position < len(order):
            current = order[position]
            position += 1
            module = self._modules.get(current)
            if module is not None:
                for import_id in module.imports:
                    if import_id not in seen:
                        seen.add(import_id)
                        order.append(import_id)
        return order

    def _visible_traits(self, module_id: str) -> dict[str, TraitDef]:
        """Collect the trait definitions visible from a module's closure."""
        result: dict[str, TraitDef] = {}
        for current in reversed(self._closure(module_id)):
            module = self._modules.get(current)
            if module is not None:
                for trait in module.traits:
                    result[trait.name] = trait
        return result

    def _visible_impls(self, module_id: str) -> list[type_link_old.TraitImpl]:
        """Collect the trait implementations visible from a module's closure."""
        result: list[type_link_old.TraitImpl] = []
        for current in self._closure(module_id):
            module = self._modules.get(current)
            if module is not None:
                result.extend(module.impls)
        return result

    def _check_declared_records(self, terms: Sequence[TypeTerm], module_id: str, trait_name: str) -> None:
        """Reject declared types containing records with duplicate field names."""
        for term in terms:
            if _find_duplicate_record(term):
                raise TraitCoherenceError("duplicate record fields", module_id, trait_name)

    def _check_trait_def(self, trait: TraitDef, module_id: str, traits: dict[str, TraitDef]) -> None:
        """Validate a locally declared trait definition for structural coherence."""
        if _duplicate_names([method.name for method in trait.methods]):
            raise TraitCoherenceError("duplicate trait method", module_id, trait.name)
        if _duplicate_names(list(trait.assoc_types)):
            raise TraitCoherenceError("duplicate associated type", module_id, trait.name)
        for method in trait.methods:
            self._check_declared_records((*method.params, method.ret), module_id, trait.name)
        if _has_supertrait_cycle(trait.name, traits):
            raise TraitCoherenceError("supertrait cycle", module_id, trait.name)

    def _check_impl(self, impl: type_link_old.TraitImpl, module: ModuleDef, module_id: str) -> None:
        """Validate a locally declared trait implementation for orphan legality."""
        self._check_declared_records(
            (impl.head, *[bound.target for bound in impl.bounds], *[assoc_type for _, assoc_type in impl.assoc_bindings]),
            module_id,
            impl.trait_name,
        )
        local_trait = any(trait.name == impl.trait_name for trait in module.traits)
        local_head = isinstance(impl.head, TCon) and impl.head.name in module.type_decls
        if not (local_trait or local_head):
            raise TraitCoherenceError("orphan implementation", module_id, impl.trait_name)

    def _check_overlap(self, impls: Sequence[type_link_old.TraitImpl], module_id: str) -> None:
        """Reject visible implementations whose heads overlap for the same trait."""
        for left_index in range(len(impls)):
            for right_index in range(left_index + 1, len(impls)):
                left = impls[left_index]
                right = impls[right_index]
                if left.trait_name != right.trait_name:
                    continue
                if _unifiable(left.head, right.head):
                    raise TraitCoherenceError("overlapping implementations", module_id, left.trait_name)

    def _check_entailment(self, impl: type_link_old.TraitImpl, module_id: str, traits: dict[str, TraitDef], impls: Sequence[type_link_old.TraitImpl]) -> None:
        """Verify that every supertrait of an implementation is entailed by a visible implementation."""
        for supertrait in _supertraits(impl.trait_name, traits):
            satisfies = False
            for candidate in impls:
                if candidate.trait_name != supertrait:
                    continue
                if not _match({}, _alpha_term(candidate.head), impl.head):
                    continue
                entailed = True
                for bound in candidate.bounds:
                    if not any(existing.trait_name == bound.trait_name and _normalize(existing.target) == _normalize(bound.target) for existing in impl.bounds):
                        entailed = False
                        break
                if entailed:
                    satisfies = True
                    break
            if not satisfies:
                raise TraitCoherenceError("supertrait not entailed", module_id, impl.trait_name)

    def _check_coherence(self, module_id: str) -> None:
        """Validate trait definitions and implementations visible from a module."""
        module = self._modules[module_id]
        traits = self._visible_traits(module_id)
        impls = self._visible_impls(module_id)
        for trait in module.traits:
            self._check_trait_def(trait, module_id, traits)
        for impl in module.impls:
            self._check_impl(impl, module, module_id)
        self._check_overlap(impls, module_id)
        for impl in impls:
            self._check_entailment(impl, module_id, traits, impls)

    def _check_module(self, module_id: str) -> None:
        """Type-check and verify a single module, recording its certified snapshot."""
        module = self._modules[module_id]
        self._check_coherence(module_id)
        traits = self._visible_traits(module_id)
        impls = self._visible_impls(module_id)
        schemes = _infer_module(module, self._snapshots, traits, impls)
        self._snapshots[module_id] = schemes
        self._digests[module_id] = _signature_digest(module, schemes)
        self._trait_digests[module_id] = _trait_digest(module)
        self._certified_defs[module_id] = module
        self._import_digests[module_id] = {import_id: self._digests[import_id] for import_id in module.imports}
        self._recheck[module_id] = self._recheck.get(module_id, 0) + 1
        self._checked.add(module_id)

    def _topological_order(self) -> list[str]:
        """Order registered modules dependency-first with deterministic tie-breaking."""
        remaining = set(self._modules)
        order: list[str] = []
        while remaining:
            ready = sorted(
                module_id
                for module_id in remaining
                if all(import_id not in remaining for import_id in self._modules[module_id].imports)
            )
            if not ready:
                raise ModuleDependencyCycleError("dependency cycle", tuple(sorted(remaining)))
            for module_id in ready:
                order.append(module_id)
                remaining.discard(module_id)
        return order

    def _invalidate(self, module_id: str) -> None:
        """Mark a module and all of its transitive dependents unchecked."""
        pending = [module_id]
        seen: set[str] = set()
        while pending:
            current = pending.pop()
            seen.add(current)
            self._checked.discard(current)
            for other_id, other in self._modules.items():
                if current in other.imports and other_id not in seen:
                    pending.append(other_id)

    def _check_all(self) -> WorkspaceReport:
        """Incrementally verify every module in dependency-first order."""
        order = self._topological_order()
        checked: list[str] = []
        skipped: list[str] = []
        trait_changed: dict[str, bool] = {}
        for module_id in order:
            module = self._modules[module_id]
            if module_id in self._checked:
                skipped.append(module_id)
                trait_changed[module_id] = False
                continue
            prior_definition = self._certified_defs.get(module_id)
            prior_imports = self._import_digests.get(module_id, {})
            definition_changed = prior_definition != module
            imports_changed = any(prior_imports.get(import_id) != self._digests.get(import_id) for import_id in module.imports)
            ancestor_trait_changed = any(trait_changed.get(import_id, False) for import_id in module.imports)
            if not definition_changed and not imports_changed and not ancestor_trait_changed:
                self._checked.add(module_id)
                skipped.append(module_id)
                trait_changed[module_id] = False
                continue
            prior_trait_digest = self._trait_digests.get(module_id)
            self._check_module(module_id)
            checked.append(module_id)
            trait_changed[module_id] = ancestor_trait_changed or prior_trait_digest != self._trait_digests[module_id]
        total_bindings = sum(len(self._modules[module_id].bindings) for module_id in (*checked, *skipped))
        return WorkspaceReport(tuple(checked), tuple(skipped), total_bindings)

    def _validate_imports(self, module: ModuleDef) -> None:
        """Validate that every declared import is registered."""
        for import_id in module.imports:
            if import_id not in self._modules:
                raise MissingImportError("unregistered import", module.module_id, import_id)

    def _detect_cycle(self) -> None:
        """Reject the registered workspace when its import graph contains a cycle."""
        pending = {module_id: len(set(module.imports)) for module_id, module in self._modules.items()}
        dependents: dict[str, list[str]] = {module_id: [] for module_id in self._modules}
        for module_id, module in self._modules.items():
            for import_id in set(module.imports):
                if import_id in dependents:
                    dependents[import_id].append(module_id)
        ready = sorted([module_id for module_id, count in pending.items() if count == 0])
        visited: set[str] = set()
        while ready:
            current = ready.pop()
            visited.add(current)
            for dependent in dependents[current]:
                pending[dependent] -= 1
                if pending[dependent] == 0:
                    ready.append(dependent)
        if len(visited) != len(self._modules):
            cycle = tuple(sorted(module_id for module_id in self._modules if module_id not in visited))
            raise ModuleDependencyCycleError("dependency cycle", cycle)

    @override
    @operation
    def register_module(self, module: ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise DuplicateModuleError("duplicate module", module.module_id)
        if module.module_id in module.imports:
            raise ModuleDependencyCycleError("self import", (module.module_id,))
        self._validate_imports(module)
        self._modules[module.module_id] = module
        self._checked.discard(module.module_id)
        self._recheck[module.module_id] = 0

    @override
    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate its dependents."""
        if module.module_id not in self._modules:
            raise UnknownModuleError("unknown module", module.module_id)
        previous = self._modules[module.module_id]
        self._modules[module.module_id] = module
        try:
            self._validate_imports(module)
            self._detect_cycle()
        except TypeLinkError:
            self._modules[module.module_id] = previous
            raise
        self._invalidate(module.module_id)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise UnknownModuleError("unknown module", module_id)
        for other_id, other in self._modules.items():
            if module_id in other.imports:
                raise MissingImportError("module still imported", other_id, module_id)
        self._modules.pop(module_id)
        self._checked.discard(module_id)
        self._recheck.pop(module_id, None)
        self._snapshots.pop(module_id, None)
        self._digests.pop(module_id, None)
        self._trait_digests.pop(module_id, None)
        self._certified_defs.pop(module_id, None)
        self._import_digests.pop(module_id, None)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        saved = self._capture()
        try:
            removing = []
            for module_id in removals:
                if module_id not in self._modules:
                    raise UnknownModuleError("unknown module", module_id)
                if module_id not in removing:
                    removing.append(module_id)
            removed = set(removing)
            for module_id, module in self._modules.items():
                if module_id in removed:
                    continue
                for import_id in module.imports:
                    if import_id in removed:
                        raise MissingImportError("module still imported", module_id, import_id)
            for module_id in removing:
                self._modules.pop(module_id)
                self._checked.discard(module_id)
                self._recheck.pop(module_id, None)
                self._snapshots.pop(module_id, None)
                self._digests.pop(module_id, None)
                self._trait_digests.pop(module_id, None)
                self._certified_defs.pop(module_id, None)
                self._import_digests.pop(module_id, None)
            for module in upserts:
                if module.module_id in self._modules:
                    self._modules[module.module_id] = module
                    self._invalidate(module.module_id)
                else:
                    self._modules[module.module_id] = module
                    self._checked.discard(module.module_id)
                    self._recheck[module.module_id] = 0
            for module in self._modules.values():
                self._validate_imports(module)
            self._detect_cycle()
            return self._check_all()
        except Exception:
            self._restore(saved)
            raise

    @override
    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        saved = self._capture()
        try:
            return self._check_all()
        except Exception:
            self._restore(saved)
            raise

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal type scheme for a checked binding."""
        if module_id not in self._modules:
            raise UnknownModuleError("unknown module", module_id)
        if module_id not in self._checked:
            raise TypeCheckError("module not checked", module_id, binding_name)
        snapshot = self._snapshots.get(module_id, {})
        if binding_name not in snapshot:
            raise TypeCheckError("unknown binding", module_id, binding_name)
        return snapshot[binding_name]

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching a target type."""
        if module_id not in self._modules:
            raise UnknownModuleError("unknown module", module_id)
        traits = self._visible_traits(module_id)
        if trait_name not in traits:
            raise TraitCoherenceError("unknown trait", module_id, trait_name)
        matches: list[type_link_old.TraitImpl] = []
        for impl in self._visible_impls(module_id):
            if impl.trait_name != trait_name:
                continue
            if _unifiable(impl.head, target_type):
                matches.append(impl)
        if len(matches) != 1:
            raise TraitCoherenceError("no unique trait implementation", module_id, trait_name)
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules))

    @override
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
        """Return the registered ModuleDef for a module identifier."""
        return self._modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether a module currently holds a certified checked state."""
        return module_id in self._checked

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times a module has been re-checked."""
        return self._recheck.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T17:04:18Z
# LAST_CHANGED: 2026-11-22T17:04:18Z
# CHANGES:
# - [2026-11-22T17:04:18Z] [kind:behavior] [Lines: NEW] Delta: Updated +58 (_new_var, _ftv, _apply, _occurs)
# COVERAGE_AUDIT: 2026-11-22T17:04:18Z
# QA_AUDIT: 2026-11-22T17:04:18Z
# TEST_REQ_AUDIT: 2026-11-22T17:04:18Z
# --- END AUTOFAB METADATA ---

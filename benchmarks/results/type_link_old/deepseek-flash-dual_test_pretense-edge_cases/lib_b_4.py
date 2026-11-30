# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261121_051621_deepseek-flash_type_link_old_dual_test_pretense
# Timestamp: 2026-11-21T05:16:21.253673+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_test_pretense
# Harness: dsh
# Run Index: 4
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 851,069
#   Cached Inbound Tokens:   111,984,892
#   Outbound Tokens:         767,940
#   Total Tokens:            113,603,901
#   Financial Cost ($USD):   $0.9244
#   Wall Clock Duration:     4250.23s
#   Step Latencies (s):      [110.5, 672.4, 129.4, 52.6, 116.3, 1563.3, 161.8, 373.5, 148.6, 85.0, 138.0, 85.2, 208.2, 215.0, 128.3, 261.5, 244.6, 52.7, 52.8, 106.8, 174.2, 129.7, 122.5, 194.2, 53.1, 305.6, 52.8, 66.4, 88.0, 75.1, 64.1, 95.6, 23.4, 20.9]
#   Role Execution Rounds:   cross_qa_tp_a: 5, cross_qa_tp_b: 4, dual_baseline_a: 6, dual_pretense_baseline: 6, dual_pretense_spec_qa: 6, dual_spec_qa_a: 6, edge_cases: 1 (Total: 34)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       103
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Incremental Hindley-Milner type checker, trait coherence verifier, and module linker interface."""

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
    """Raised when a module declares an unregistered import or a required module is still imported."""

    module_id: str = ""
    missing_import: str = ""


@data_type
@dataclass
class TypeCheckError(TypeLinkError):
    """Raised when Hindley-Milner type inference, unification, or binding lookup fails."""

    module_id: str = ""
    binding_name: str = ""


@data_type
@dataclass
class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, orphan rules, supertrait entailment, or overlap checks fail."""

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
        """Return whether module_id currently holds a certified checked state (False if unregistered)."""
        ...

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked (0 if unregistered)."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T06:25:05Z
# LAST_CHANGED: 2026-11-21T06:25:05Z
# CHANGES:
# - [2026-11-21T06:25:05Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T06:25:05Z
# QA_AUDIT: 2026-11-21T06:25:05Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from typing import Collection, Optional, Sequence

from support.lib.framework import unreachable
from support.lib.lifecycle import InTier, SystemTier, singleton, system

from . import type_link_old


Substitution = dict[str, type_link_old.TypeTerm]
Digest = tuple[object, ...]
SchemeMap = dict[str, type_link_old.Scheme]


def _free_vars(term: type_link_old.TypeTerm) -> set[str]:
    """Collect free type variable names in a type term."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        result: set[str] = set()
        for arg in term.args:
            result |= _free_vars(arg)
        return result
    if isinstance(term, type_link_old.TFun):
        return _free_vars(term.param) | _free_vars(term.ret)
    if isinstance(term, type_link_old.TRecord):
        result = set()
        for _, field_type in term.fields:
            result |= _free_vars(field_type)
        return result
    if isinstance(term, type_link_old.TProj):
        return _free_vars(term.target)
    return unreachable("unknown type term")


def _apply(term: type_link_old.TypeTerm, subst: Substitution) -> type_link_old.TypeTerm:
    """Distribute a substitution homomorphically over a type term."""
    if isinstance(term, type_link_old.TVar):
        bound = subst.get(term.name)
        if bound is None or bound == term:
            return term
        return _apply(bound, subst)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_apply(arg, subst) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_apply(term.param, subst), _apply(term.ret, subst))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(tuple((name, _apply(field_type, subst)) for name, field_type in term.fields))
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(_apply(term.target, subst), term.trait_name, term.assoc_name)
    return unreachable("unknown type term")


def _bind(subst: Substitution, name: str, term: type_link_old.TypeTerm) -> Substitution:
    """Extend a substitution with a variable binding."""
    extended = dict(subst)
    extended[name] = term
    return extended


def _unify(left: type_link_old.TypeTerm, right: type_link_old.TypeTerm, subst: Substitution) -> Optional[Substitution]:
    """Structurally unify two type terms, returning an extended substitution or None."""
    left = _apply(left, subst)
    right = _apply(right, subst)
    if left == right:
        return subst
    if isinstance(left, type_link_old.TVar):
        return None if left.name in _free_vars(right) else _bind(subst, left.name, right)
    if isinstance(right, type_link_old.TVar):
        return None if right.name in _free_vars(left) else _bind(subst, right.name, left)
    if isinstance(left, type_link_old.TCon) and isinstance(right, type_link_old.TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            return None
        current = subst
        for left_arg, right_arg in zip(left.args, right.args):
            extended = _unify(left_arg, right_arg, current)
            if extended is None:
                return None
            current = extended
        return current
    if isinstance(left, type_link_old.TFun) and isinstance(right, type_link_old.TFun):
        current = _unify(left.param, right.param, subst)
        if current is None:
            return None
        return _unify(left.ret, right.ret, current)
    if isinstance(left, type_link_old.TRecord) and isinstance(right, type_link_old.TRecord):
        left_fields = dict(left.fields)
        right_fields = dict(right.fields)
        if set(left_fields) != set(right_fields):
            return None
        current = subst
        for name in sorted(left_fields):
            extended = _unify(left_fields[name], right_fields[name], current)
            if extended is None:
                return None
            current = extended
        return current
    if isinstance(left, type_link_old.TProj) and isinstance(right, type_link_old.TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            return None
        return _unify(left.target, right.target, subst)
    return None


def _match(pattern: type_link_old.TypeTerm, actual: type_link_old.TypeTerm, subst: Substitution) -> Optional[Substitution]:
    """One-way pattern matching that binds only variables occurring in the pattern."""
    pattern = _apply(pattern, subst)
    actual = _apply(actual, subst)
    if isinstance(pattern, type_link_old.TVar):
        return None if pattern.name in _free_vars(actual) else _bind(subst, pattern.name, actual)
    if isinstance(pattern, type_link_old.TCon) and isinstance(actual, type_link_old.TCon):
        if pattern.name != actual.name or len(pattern.args) != len(actual.args):
            return None
        current = subst
        for pattern_arg, actual_arg in zip(pattern.args, actual.args):
            extended = _match(pattern_arg, actual_arg, current)
            if extended is None:
                return None
            current = extended
        return current
    if isinstance(pattern, type_link_old.TFun) and isinstance(actual, type_link_old.TFun):
        current = _match(pattern.param, actual.param, subst)
        if current is None:
            return None
        return _match(pattern.ret, actual.ret, current)
    if isinstance(pattern, type_link_old.TRecord) and isinstance(actual, type_link_old.TRecord):
        pattern_fields = dict(pattern.fields)
        actual_fields = dict(actual.fields)
        if set(pattern_fields) != set(actual_fields):
            return None
        current = subst
        for name in sorted(pattern_fields):
            extended = _match(pattern_fields[name], actual_fields[name], current)
            if extended is None:
                return None
            current = extended
        return current
    if isinstance(pattern, type_link_old.TProj) and isinstance(actual, type_link_old.TProj):
        if pattern.trait_name != actual.trait_name or pattern.assoc_name != actual.assoc_name:
            return None
        return _match(pattern.target, actual.target, subst)
    return subst if pattern == actual else None


def _freshen(term: type_link_old.TypeTerm, variable: str, fresh: str) -> type_link_old.TypeTerm:
    """Rename a single type variable throughout a type term."""
    if isinstance(term, type_link_old.TVar):
        return type_link_old.TVar(fresh) if term.name == variable else term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_freshen(arg, variable, fresh) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_freshen(term.param, variable, fresh), _freshen(term.ret, variable, fresh))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _freshen(field_type, variable, fresh)) for name, field_type in term.fields)
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(_freshen(term.target, variable, fresh), term.trait_name, term.assoc_name)
    return unreachable("unknown type term")


def _field_names(fields: tuple[tuple[str, object], ...]) -> set[str]:
    return {name for name, _ in fields}


def _canonical_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Canonicalize a type term by sorting record fields recursively."""
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_canonical_term(arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_canonical_term(term.param), _canonical_term(term.ret))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(sorted(((name, _canonical_term(field_type)) for name, field_type in term.fields), key=lambda pair: pair[0]))
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(_canonical_term(term.target), term.trait_name, term.assoc_name)
    return term


def _appearance_order(body: type_link_old.TypeTerm, constraints: Sequence[type_link_old.TraitConstraint]) -> list[str]:
    """Collect type variable names in first-appearance pre-order over the body and constraints."""
    order: list[str] = []

    def visit(term: type_link_old.TypeTerm) -> None:
        if isinstance(term, type_link_old.TVar):
            if term.name not in order:
                order.append(term.name)
            return
        if isinstance(term, type_link_old.TCon):
            for arg in term.args:
                visit(arg)
            return
        if isinstance(term, type_link_old.TFun):
            visit(term.param)
            visit(term.ret)
            return
        if isinstance(term, type_link_old.TRecord):
            for _, field_type in term.fields:
                visit(field_type)
            return
        if isinstance(term, type_link_old.TProj):
            visit(term.target)
            return

    visit(body)
    for constraint in constraints:
        visit(constraint.target)
    return order


def _canonical_constraint(constraint: type_link_old.TraitConstraint) -> type_link_old.TraitConstraint:
    return type_link_old.TraitConstraint(constraint.trait_name, _canonical_term(constraint.target))


def _alpha_normalize(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    """Canonicalize a scheme with sorted records, canonical constraints, and t0.. quantified renaming."""
    body = _canonical_term(scheme.body)
    constraints = tuple(sorted((_canonical_constraint(constraint) for constraint in scheme.constraints), key=repr))
    order = _appearance_order(body, constraints)
    mapping: dict[str, str] = {}
    for name in order:
        if name in scheme.quantified:
            mapping[name] = f"t{len(mapping)}"
    normalized_body = body
    for name, fresh in mapping.items():
        normalized_body = _freshen(normalized_body, name, fresh)
    normalized_constraints = []
    for constraint in constraints:
        target = constraint.target
        for name, fresh in mapping.items():
            target = _freshen(target, name, fresh)
        normalized_constraints.append(type_link_old.TraitConstraint(constraint.trait_name, target))
    return type_link_old.Scheme(tuple(mapping[name] for name in order), normalized_body, tuple(normalized_constraints))


def _scheme_ftv(scheme: type_link_old.Scheme) -> set[str]:
    result = _free_vars(scheme.body)
    for constraint in scheme.constraints:
        result |= _free_vars(constraint.target)
    return result - set(scheme.quantified)


def _is_value(expr: type_link_old.Expr) -> bool:
    """Whether an expression is a syntactic value eligible for let-generalization."""
    return isinstance(expr, (type_link_old.Lam, type_link_old.Record, type_link_old.Lit, type_link_old.Var))


def _expr_vars(expr: type_link_old.Expr) -> set[str]:
    """Collect free unqualified variable references in an expression."""
    if isinstance(expr, type_link_old.Var):
        return set() if "." in expr.name else {expr.name}
    if isinstance(expr, type_link_old.Lam):
        return _expr_vars(expr.body) - {expr.param}
    if isinstance(expr, type_link_old.App):
        return _expr_vars(expr.func) | _expr_vars(expr.arg)
    if isinstance(expr, type_link_old.Let):
        return (_expr_vars(expr.value) | _expr_vars(expr.body)) - {expr.name}
    if isinstance(expr, type_link_old.Record):
        result: set[str] = set()
        for _, field_expr in expr.fields:
            result |= _expr_vars(field_expr)
        return result
    if isinstance(expr, type_link_old.FieldAccess):
        return _expr_vars(expr.target)
    if isinstance(expr, type_link_old.TraitMethodCall):
        result = _expr_vars(expr.receiver)
        for arg in expr.args:
            result |= _expr_vars(arg)
        return result
    return set()


def _record_exprs(expr: type_link_old.Expr) -> list[tuple[tuple[str, type_link_old.Expr], ...]]:
    """Collect record literal field tuples appearing anywhere in an expression."""
    if isinstance(expr, type_link_old.Lam):
        return _record_exprs(expr.body)
    if isinstance(expr, type_link_old.App):
        return _record_exprs(expr.func) + _record_exprs(expr.arg)
    if isinstance(expr, type_link_old.Let):
        return _record_exprs(expr.value) + _record_exprs(expr.body)
    if isinstance(expr, type_link_old.Record):
        collected = [expr.fields]
        for _, field_expr in expr.fields:
            collected += _record_exprs(field_expr)
        return collected
    if isinstance(expr, type_link_old.FieldAccess):
        return _record_exprs(expr.target)
    if isinstance(expr, type_link_old.TraitMethodCall):
        collected = _record_exprs(expr.receiver)
        for arg in expr.args:
            collected += _record_exprs(arg)
        return collected
    return []


def _terms_in_term(term: type_link_old.TypeTerm) -> list[type_link_old.TypeTerm]:
    """Collect every subterm of a type term."""
    collected = [term]
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            collected += _terms_in_term(arg)
    elif isinstance(term, type_link_old.TFun):
        collected += _terms_in_term(term.param)
        collected += _terms_in_term(term.ret)
    elif isinstance(term, type_link_old.TRecord):
        for _, field_type in term.fields:
            collected += _terms_in_term(field_type)
    elif isinstance(term, type_link_old.TProj):
        collected += _terms_in_term(term.target)
    return collected


def _local_free_vars(local: dict[str, type_link_old.TypeTerm]) -> set[str]:
    result: set[str] = set()
    for term in local.values():
        result |= _free_vars(term)
    return result


def _schemes_free_vars(schemes: SchemeMap) -> set[str]:
    result: set[str] = set()
    for scheme in schemes.values():
        result |= _scheme_ftv(scheme)
    return result


def _sccs(nodes: list[str], edges: dict[str, set[str]]) -> list[list[str]]:
    """Tarjan strongly connected components in dependency-first order."""
    index: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []
    counter = [0]

    def visit(node: str) -> None:
        index[node] = counter[0]
        lowlink[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for target in sorted(edges[node]):
            if target not in index:
                visit(target)
                lowlink[node] = min(lowlink[node], lowlink[target])
            elif target in on_stack:
                lowlink[node] = min(lowlink[node], index[target])
        if lowlink[node] == index[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            components.append(sorted(component))

    for node in nodes:
        if node not in index:
            visit(node)
    return components


def _find_cycle(modules: dict[str, type_link_old.ModuleDef]) -> Optional[tuple[str, ...]]:
    """Find a directed import cycle in the module graph."""
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str, path: tuple[str, ...]) -> Optional[tuple[str, ...]]:
        if node in visiting:
            start = path.index(node)
            return path[start:]
        if node in visited:
            return None
        visiting.add(node)
        for imported in modules[node].imports:
            found = visit(imported, path + (imported,))
            if found is not None:
                return found
        visiting.discard(node)
        visited.add(node)
        return None

    for module_id in sorted(modules):
        cycle = visit(module_id, (module_id,))
        if cycle is not None:
            return cycle
    return None


def _reverse_dependents(modules: dict[str, type_link_old.ModuleDef], seeds: Sequence[str]) -> set[str]:
    """Compute the transitive reverse dependents of a set of modules on a staged graph."""
    result: set[str] = set(seeds)
    frontier = list(seeds)
    while frontier:
        current = frontier.pop()
        for other in sorted(modules):
            if other not in result and current in modules[other].imports:
                result.add(other)
                frontier.append(other)
    return result


def _topo_order(modules: dict[str, type_link_old.ModuleDef]) -> list[str]:
    """Order modules dependency-first with deterministic alphabetical tie-breaking."""
    order: list[str] = []
    seen: set[str] = set()

    def visit(module_id: str) -> None:
        if module_id in seen:
            return
        seen.add(module_id)
        for imported in sorted(modules[module_id].imports):
            visit(imported)
        order.append(module_id)

    for module_id in sorted(modules):
        visit(module_id)
    return order


def _trait_impl_repr(module: type_link_old.ModuleDef) -> str:
    """Build a fingerprint covering every trait and trait implementation in a module."""
    return repr((module.traits, module.impls))


def _module_digest(module: type_link_old.ModuleDef, schemes: SchemeMap) -> Digest:
    """Build the exported signature digest used for early-cutoff comparison."""
    binding_entries = tuple(sorted((name, repr(scheme)) for name, scheme in schemes.items()))
    trait_entries = tuple(sorted(repr(trait) for trait in module.traits))
    impl_entries = tuple(sorted((impl.trait_name, repr(_canonical_term(impl.head))) for impl in module.impls))
    return (tuple(sorted(module.type_decls)), binding_entries, trait_entries, impl_entries)


def _expr_label(expr: type_link_old.Expr) -> str:
    """Derive a stable diagnostic label for an expression node."""
    if isinstance(expr, type_link_old.Var):
        return expr.name
    if isinstance(expr, type_link_old.Lit):
        return expr.kind
    return "expression"


def _unify_or_fail(
    left: type_link_old.TypeTerm,
    right: type_link_old.TypeTerm,
    substitution: Substitution,
    module_id: str,
    binding_name: str,
) -> None:
    """Unify two terms or raise the contracted type check error."""
    result = _unify(left, right, substitution)
    if result is None:
        raise type_link_old.TypeCheckError(
            f"type mismatch between {left!r} and {right!r}", module_id, binding_name
        )
    if result is not substitution:
        substitution.clear()
        substitution.update(result)


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker, InTier[SystemTier]):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = system

    def __init__(self) -> None:
        self._modules: dict[str, type_link_old.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._counts: dict[str, int] = {}
        self._snapshots: dict[str, SchemeMap] = {}
        self._digests: dict[str, Digest] = {}
        self._tokens: dict[str, tuple[str, str]] = {}
        self._fresh = 0

    def _fresh_var(self) -> type_link_old.TVar:
        self._fresh += 1
        return type_link_old.TVar(f"${self._fresh}")

    def _require_registered(self, module_id: str) -> None:
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(f"module {module_id} is not registered", module_id)

    def _require_imports(
        self, modules: dict[str, type_link_old.ModuleDef], module_id: str, imports: Sequence[str]
    ) -> None:
        for imported in imports:
            if imported not in modules:
                raise type_link_old.MissingImportError(
                    f"module {module_id} imports unregistered module {imported}", module_id, imported
                )

    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link_old.DuplicateModuleError(
                f"module {module.module_id} is already registered", module.module_id
            )
        if module.module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                f"module {module.module_id} imports itself", (module.module_id,)
            )
        self._require_imports(self._modules, module.module_id, module.imports)
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._counts[module.module_id] = 0

    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        self._require_registered(module.module_id)
        self._require_imports(self._modules, module.module_id, module.imports)
        staged = dict(self._modules)
        staged[module.module_id] = module
        cycle = _find_cycle(staged)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                f"updating module {module.module_id} introduces a dependency cycle", cycle
            )
        self._modules[module.module_id] = module
        for invalidated in self._dependents(module.module_id) | {module.module_id}:
            self._checked[invalidated] = False

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        self._require_registered(module_id)
        for other in sorted(self._modules):
            if module_id in self._modules[other].imports:
                raise type_link_old.MissingImportError(
                    f"module {module_id} is still imported by {other}", module_id, other
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._counts[module_id]
        self._snapshots.pop(module_id, None)
        self._digests.pop(module_id, None)
        self._tokens.pop(module_id, None)

    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        modules = dict(self._modules)
        checked = dict(self._checked)
        counts = dict(self._counts)
        snapshots = dict(self._snapshots)
        digests = dict(self._digests)
        tokens = dict(self._tokens)
        for removal in removals:
            if removal not in modules:
                raise type_link_old.UnknownModuleError(f"module {removal} is not registered", removal)
            del modules[removal]
            del checked[removal]
            del counts[removal]
            snapshots.pop(removal, None)
            digests.pop(removal, None)
            tokens.pop(removal, None)
        for upsert in upserts:
            if upsert.module_id not in modules:
                counts[upsert.module_id] = 0
            modules[upsert.module_id] = upsert
            checked[upsert.module_id] = False
        for invalidated in _reverse_dependents(modules, [upsert.module_id for upsert in upserts]):
            checked[invalidated] = False
        for module_id in sorted(modules):
            self._require_imports(modules, module_id, modules[module_id].imports)
        cycle = _find_cycle(modules)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError("batch introduces a module dependency cycle", cycle)
        report = self._check_staged(modules, checked, counts, snapshots, digests, tokens)
        self._modules = modules
        self._checked = checked
        self._counts = counts
        self._snapshots = snapshots
        self._digests = digests
        self._tokens = tokens
        return report

    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        modules = dict(self._modules)
        checked = dict(self._checked)
        counts = dict(self._counts)
        snapshots = dict(self._snapshots)
        digests = dict(self._digests)
        tokens = dict(self._tokens)
        report = self._check_staged(modules, checked, counts, snapshots, digests, tokens)
        self._checked = checked
        self._counts = counts
        self._snapshots = snapshots
        self._digests = digests
        self._tokens = tokens
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        self._require_registered(module_id)
        if not self._checked[module_id] or binding_name not in self._snapshots.get(module_id, {}):
            raise type_link_old.TypeCheckError(
                f"binding {binding_name} is unavailable in module {module_id}", module_id, binding_name
            )
        return self._snapshots[module_id][binding_name]

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        self._require_registered(module_id)
        visible = self._visible_traits_from(self._modules, module_id)
        if trait_name not in visible:
            raise type_link_old.TraitCoherenceError(
                f"trait {trait_name} is not visible from module {module_id}", module_id, trait_name
            )
        matches: list[type_link_old.TraitImpl] = []
        for impl in self._visible_impls_from(self._modules, module_id):
            if impl.trait_name != trait_name:
                continue
            subst: Substitution = {}
            if _unify(impl.head, target_type, subst) is not None:
                matches.append(impl)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                f"trait {trait_name} resolves to {len(matches)} implementations from module {module_id}",
                module_id,
                trait_name,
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
        return self._checked.get(module_id, False)

    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._counts.get(module_id, 0)

    def _dependents(self, module_id: str) -> set[str]:
        """Compute the transitive reverse dependents of a registered module."""
        result: set[str] = set()
        frontier = [module_id]
        while frontier:
            current = frontier.pop()
            for other in sorted(self._modules):
                if other not in result and current in self._modules[other].imports:
                    result.add(other)
                    frontier.append(other)
        return result

    def _check_staged(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        checked: dict[str, bool],
        counts: dict[str, int],
        snapshots: dict[str, SchemeMap],
        digests: dict[str, Digest],
        tokens: dict[str, tuple[str, str]],
    ) -> type_link_old.WorkspaceReport:
        """Incrementally check staged workspace state in dependency-first order with early cutoff."""
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        changed: set[str] = set()
        for module_id in _topo_order(modules):
            module = modules[module_id]
            if checked.get(module_id, False):
                skipped_modules.append(module_id)
                continue
            token = (repr(module), _trait_impl_repr(module))
            prior_token = tokens.get(module_id)
            imported_changed = any(imported in changed for imported in module.imports)
            if prior_token == token and not imported_changed:
                checked[module_id] = True
                skipped_modules.append(module_id)
                continue
            schemes = self._infer_module(modules, module_id, snapshots)
            digest = _module_digest(module, schemes)
            checked[module_id] = True
            counts[module_id] = counts.get(module_id, 0) + 1
            checked_modules.append(module_id)
            if prior_token is None or prior_token[1] != token[1] or digests.get(module_id) != digest or imported_changed:
                changed.add(module_id)
            snapshots[module_id] = schemes
            digests[module_id] = digest
            tokens[module_id] = token
        total_bindings = sum(
            len(modules[module_id].bindings) for module_id in sorted(modules) if checked.get(module_id, False)
        )
        return type_link_old.WorkspaceReport(tuple(checked_modules), tuple(skipped_modules), total_bindings)

    def _closure(self, modules: dict[str, type_link_old.ModuleDef], module_id: str) -> list[str]:
        """Collect module_id and its transitive imports in deterministic order."""
        seen: set[str] = set()
        result: list[str] = []

        def visit(current: str) -> None:
            if current in seen:
                return
            seen.add(current)
            result.append(current)
            for imported in sorted(modules[current].imports):
                visit(imported)

        visit(module_id)
        return result

    def _visible_traits_from(
        self, modules: dict[str, type_link_old.ModuleDef], module_id: str
    ) -> dict[str, type_link_old.TraitDef]:
        """Collect trait definitions visible from a module's import closure."""
        traits: dict[str, type_link_old.TraitDef] = {}
        for owner in self._closure(modules, module_id):
            for trait in modules[owner].traits:
                traits.setdefault(trait.name, trait)
        return traits

    def _visible_impls_from(self, modules: dict[str, type_link_old.ModuleDef], module_id: str) -> list[type_link_old.TraitImpl]:
        """Collect trait implementations visible from a module's import closure."""
        impls: list[type_link_old.TraitImpl] = []
        for owner in self._closure(modules, module_id):
            impls.extend(modules[owner].impls)
        return impls

    def _supertraits(self, traits: dict[str, type_link_old.TraitDef]) -> dict[str, set[str]]:
        """Compute the transitive supertrait closure of visible traits."""
        closure: dict[str, set[str]] = {}

        def collect(name: str) -> set[str]:
            if name in closure:
                return closure[name]
            closure[name] = set()
            trait = traits.get(name)
            if trait is None:
                return set()
            result: set[str] = set()
            for parent in trait.supertraits:
                result.add(parent)
                result |= collect(parent)
            closure[name] = result
            return result

        for name in sorted(traits):
            collect(name)
        return closure

    def _normalize_term(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
        term: type_link_old.TypeTerm,
        seen: tuple[str, ...] = (),
    ) -> type_link_old.TypeTerm:
        """Reduce associated type projections against visible trait implementations."""
        if isinstance(term, type_link_old.TCon):
            return type_link_old.TCon(
                term.name, tuple(self._normalize_term(modules, module_id, arg, seen) for arg in term.args)
            )
        if isinstance(term, type_link_old.TFun):
            return type_link_old.TFun(
                self._normalize_term(modules, module_id, term.param, seen),
                self._normalize_term(modules, module_id, term.ret, seen),
            )
        if isinstance(term, type_link_old.TRecord):
            return type_link_old.TRecord(
                tuple(
                    (name, self._normalize_term(modules, module_id, field_type, seen))
                    for name, field_type in term.fields
                )
            )
        if isinstance(term, type_link_old.TProj):
            target = self._normalize_term(modules, module_id, term.target, seen)
            key = f"{term.trait_name}.{term.assoc_name}:{target!r}"
            if key in seen:
                return type_link_old.TProj(target, term.trait_name, term.assoc_name)
            for impl in self._visible_impls_from(modules, module_id):
                if impl.trait_name != term.trait_name:
                    continue
                bindings = dict(impl.assoc_bindings)
                if term.assoc_name not in bindings:
                    continue
                matched = _match(impl.head, target, {})
                if matched is None:
                    continue
                reduced = _apply(bindings[term.assoc_name], matched)
                return self._normalize_term(modules, module_id, reduced, seen + (key,))
            return type_link_old.TProj(target, term.trait_name, term.assoc_name)
        return term

    def _check_module_records(self, module: type_link_old.ModuleDef) -> None:
        """Reject duplicate record field names throughout a module definition."""
        for binding in module.bindings:
            for fields in _record_exprs(binding.expr):
                if len(_field_names(fields)) != len(fields):
                    raise type_link_old.TypeCheckError(
                        f"binding {binding.name} declares duplicate record fields",
                        module.module_id,
                        binding.name,
                    )
        for trait in module.traits:
            method_names = [method.name for method in trait.methods]
            if len(set(method_names)) != len(method_names) or len(set(trait.assoc_types)) != len(trait.assoc_types):
                raise type_link_old.TraitCoherenceError(
                    f"trait {trait.name} declares duplicate methods or associated types",
                    module.module_id,
                    trait.name,
                )
            for method in trait.methods:
                for term in list(method.params) + [method.ret]:
                    for subterm in _terms_in_term(term):
                        if isinstance(subterm, type_link_old.TRecord) and len(_field_names(subterm.fields)) != len(subterm.fields):
                            raise type_link_old.TraitCoherenceError(
                                f"trait {trait.name} declares duplicate record fields",
                                module.module_id,
                                trait.name,
                            )
        for impl in module.impls:
            assoc_names = [name for name, _ in impl.assoc_bindings]
            if len(set(assoc_names)) != len(assoc_names):
                raise type_link_old.TraitCoherenceError(
                    f"implementation of {impl.trait_name} declares duplicate associated type bindings",
                    module.module_id,
                    impl.trait_name,
                )
            impl_terms = _terms_in_term(impl.head)
            for constraint in impl.bounds:
                impl_terms += _terms_in_term(constraint.target)
            for _, assoc in impl.assoc_bindings:
                impl_terms += _terms_in_term(assoc)
            for subterm in impl_terms:
                if isinstance(subterm, type_link_old.TRecord) and len(_field_names(subterm.fields)) != len(subterm.fields):
                    raise type_link_old.TraitCoherenceError(
                        f"implementation of {impl.trait_name} declares duplicate record fields",
                        module.module_id,
                        impl.trait_name,
                    )

    def _check_coherence(self, modules: dict[str, type_link_old.ModuleDef], module_id: str) -> None:
        """Validate trait coherence, orphan rules, and supertrait entailment over the visible closure."""
        traits: dict[str, type_link_old.TraitDef] = {}
        impls: list[type_link_old.TraitImpl] = []
        for owner in self._closure(modules, module_id):
            for trait in modules[owner].traits:
                traits.setdefault(trait.name, trait)
            impls.extend(modules[owner].impls)
        supertraits = self._supertraits(traits)
        for name in sorted(traits):
            if name in supertraits[name]:
                raise type_link_old.TraitCoherenceError(
                    f"trait {name} participates in a supertrait cycle", module_id, name
                )
        local_traits = {trait.name for trait in modules[module_id].traits}
        local_types = set(modules[module_id].type_decls)
        for impl in modules[module_id].impls:
            head_local = isinstance(impl.head, type_link_old.TCon) and impl.head.name in local_types
            if impl.trait_name not in local_traits and not head_local:
                raise type_link_old.TraitCoherenceError(
                    f"implementation of {impl.trait_name} violates the orphan rule in module {module_id}",
                    module_id,
                    impl.trait_name,
                )
        by_trait: dict[str, list[type_link_old.TraitImpl]] = {}
        for impl in impls:
            by_trait.setdefault(impl.trait_name, []).append(impl)
        for trait_name in sorted(by_trait):
            group = by_trait[trait_name]
            for left_index in range(len(group)):
                for right_index in range(left_index + 1, len(group)):
                    left_head = self._freshened(group[left_index].head)
                    right_head = self._freshened(group[right_index].head)
                    if _unify(left_head, right_head, {}) is not None:
                        raise type_link_old.TraitCoherenceError(
                            f"overlapping implementations of trait {trait_name} are visible",
                            module_id,
                            trait_name,
                        )
        for impl in impls:
            self._check_concrete_bounds(modules, module_id, impl)
            for required in sorted(supertraits.get(impl.trait_name, set())):
                if required not in traits:
                    raise type_link_old.TraitCoherenceError(
                        f"supertrait {required} of {impl.trait_name} is not declared",
                        module_id,
                        impl.trait_name,
                    )
                if not self._entailed(
                    modules,
                    impl,
                    type_link_old.TraitConstraint(required, impl.head),
                    supertraits,
                    impl.bounds,
                ):
                    raise type_link_old.TraitCoherenceError(
                        f"supertrait {required} of {impl.trait_name} is not entailed by the implementation",
                        module_id,
                        impl.trait_name,
                    )

    def _check_concrete_bounds(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
        impl: type_link_old.TraitImpl,
    ) -> None:
        """Recursively discharge concrete implementation bounds through unique visible impls."""

        def discharge(constraint: type_link_old.TraitConstraint, depth: int, path: tuple[str, ...]) -> None:
            target = constraint.target
            if _free_vars(target):
                return
            if depth > 32:
                raise type_link_old.TraitCoherenceError(
                    f"bound discharge for {constraint.trait_name} exceeds the depth limit",
                    module_id,
                    constraint.trait_name,
                )
            key = f"{constraint.trait_name}:{target!r}"
            if key in path:
                raise type_link_old.TraitCoherenceError(
                    f"bound discharge for {constraint.trait_name} cycles", module_id, constraint.trait_name
                )
            match = self._match_impl(modules, module_id, constraint.trait_name, target)
            if match is None:
                raise type_link_old.TraitCoherenceError(
                    f"no implementation of trait {constraint.trait_name} satisfies the bound {target!r}",
                    module_id,
                    constraint.trait_name,
                )
            substitution = _match(match.head, target, {})
            assert substitution is not None
            for bound in match.bounds:
                discharge(
                    type_link_old.TraitConstraint(bound.trait_name, _apply(bound.target, substitution)),
                    depth + 1,
                    path + (key,),
                )

        for bound in impl.bounds:
            discharge(bound, 0, ())

    def _freshened(self, term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        """Rename all type variables in a term to fresh names."""
        result = term
        for name in sorted(_free_vars(term)):
            result = _freshen(result, name, f"${self._next_name()}")
        return result

    def _next_name(self) -> str:
        self._fresh += 1
        return f"{self._fresh}"

    def _entailed(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        impl: type_link_old.TraitImpl,
        bound: type_link_old.TraitConstraint,
        supertraits: dict[str, set[str]],
        assumptions: Sequence[type_link_old.TraitConstraint] = (),
        seen: tuple[str, ...] = (),
    ) -> bool:
        """Whether bounds and visible implementations entail a trait constraint over a type term."""
        key = f"{bound.trait_name}:{bound.target!r}"
        if key in seen:
            return False
        for assumption in assumptions:
            subsumes = assumption.trait_name == bound.trait_name or bound.trait_name in supertraits.get(
                assumption.trait_name, set()
            )
            if subsumes and _unify(self._freshened(assumption.target), bound.target, {}) is not None:
                return True
        for candidate in self._visible_impls_for(modules, impl):
            if candidate is impl and _free_vars(impl.head):
                continue
            trait_matches = candidate.trait_name == bound.trait_name
            subsumed = bound.trait_name in supertraits.get(candidate.trait_name, set())
            if not trait_matches and not subsumed:
                continue
            substitution = _unify(self._freshened(candidate.head), bound.target, {})
            if substitution is None:
                continue
            if all(
                self._entailed(modules, candidate, inner_bound, supertraits, (), seen + (key,))
                for inner_bound in candidate.bounds
            ):
                return True
        return False

    def _visible_impls_for(
        self, modules: dict[str, type_link_old.ModuleDef], impl: type_link_old.TraitImpl
    ) -> list[type_link_old.TraitImpl]:
        """Collect all implementations visible alongside an implementation's declaring module."""
        for module_id in sorted(modules):
            if impl in modules[module_id].impls:
                return self._visible_impls_from(modules, module_id)
        return unreachable("implementation is not visible in any module")

    def _infer_module(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
        snapshots: dict[str, SchemeMap],
    ) -> SchemeMap:
        """Infer and alpha-normalize all exported binding schemes for a module."""
        module = modules[module_id]
        self._check_module_records(module)
        self._check_coherence(modules, module_id)
        schemes: SchemeMap = {}
        qualified: dict[str, SchemeMap] = {}
        for imported in module.imports:
            imported_schemes = snapshots.get(imported, {})
            qualified[imported] = imported_schemes
            for name, scheme in imported_schemes.items():
                schemes.setdefault(name, scheme)
        exprs = {binding.name: binding.expr for binding in module.bindings}
        edges = {name: _expr_vars(expr) & set(exprs) for name, expr in exprs.items()}
        for component in _sccs(sorted(exprs), edges):
            local: dict[str, type_link_old.TypeTerm] = {name: self._fresh_var() for name in component}
            substitution: Substitution = {}
            own_constraints: dict[str, list[type_link_old.TraitConstraint]] = {name: [] for name in component}
            inferred: dict[str, type_link_old.TypeTerm] = {}
            for name in component:
                term = self._infer_expr(
                    exprs[name], modules, module, local, schemes, qualified, substitution, own_constraints[name]
                )
                _unify_or_fail(term, local[name], substitution, module_id, name)
                inferred[name] = _apply(local[name], substitution)
            env_ftv: set[str] = set()
            for scheme in schemes.values():
                env_ftv |= _scheme_ftv(scheme)
            recursive = len(component) > 1 or component[0] in edges[component[0]]
            for name in component:
                discharged = self._discharge(modules, module_id, own_constraints[name], substitution)
                body = self._normalize_term(modules, module_id, inferred[name])
                restrictive = not recursive and not _is_value(exprs[name])
                if restrictive and _free_vars(body) - env_ftv:
                    raise type_link_old.TypeCheckError(
                        f"binding {name} is expansive and retains free type variables", module_id, name
                    )
                quantified = tuple(sorted(_free_vars(body) - env_ftv)) if not restrictive else ()
                constraints = tuple(discharged)
                for constraint in constraints:
                    for variable in sorted(_free_vars(constraint.target) - env_ftv):
                        if variable not in _free_vars(body):
                            raise type_link_old.TraitCoherenceError(
                                f"binding {name} leaves the ambiguous trait constraint {constraint.trait_name}",
                                module_id,
                                constraint.trait_name,
                            )
                schemes[name] = _alpha_normalize(type_link_old.Scheme(quantified, body, constraints))
        return schemes

    def _discharge(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
        constraints: Sequence[type_link_old.TraitConstraint],
        substitution: Substitution,
    ) -> list[type_link_old.TraitConstraint]:
        """Reduce concrete trait constraints and drop supertrait-subsumed constraints."""
        reduced: list[type_link_old.TraitConstraint] = []
        visited: set[str] = set()
        for constraint in constraints:
            target = _apply(constraint.target, substitution)
            if _free_vars(target):
                reduced.append(type_link_old.TraitConstraint(constraint.trait_name, target))
                continue
            key = f"{constraint.trait_name}:{target!r}"
            if key in visited:
                continue
            visited.add(key)
            impl = self._match_impl(modules, module_id, constraint.trait_name, target)
            if impl is None:
                raise type_link_old.TraitCoherenceError(
                    f"no implementation of trait {constraint.trait_name} satisfies {target!r}",
                    module_id,
                    constraint.trait_name,
                )
        supertraits = self._supertraits(self._visible_traits_from(modules, module_id))
        kept: list[type_link_old.TraitConstraint] = []
        for constraint in reduced:
            subsumed = any(
                other is not constraint
                and other.target == constraint.target
                and constraint.trait_name in supertraits.get(other.trait_name, set())
                for other in reduced
            )
            if not subsumed:
                kept.append(constraint)
        return kept

    def _match_impl(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        module_id: str,
        trait_name: str,
        target: type_link_old.TypeTerm,
    ) -> Optional[type_link_old.TraitImpl]:
        """Find the unique visible implementation matching a concrete target."""
        matches = [
            impl
            for impl in self._visible_impls_from(modules, module_id)
            if impl.trait_name == trait_name and _unify(self._freshened(impl.head), target, {}) is not None
        ]
        if len(matches) == 1:
            return matches[0]
        return None

    def _infer_expr(
        self,
        expr: type_link_old.Expr,
        modules: dict[str, type_link_old.ModuleDef],
        module: type_link_old.ModuleDef,
        local: dict[str, type_link_old.TypeTerm],
        schemes: SchemeMap,
        qualified: dict[str, SchemeMap],
        substitution: Substitution,
        constraints: list[type_link_old.TraitConstraint],
    ) -> type_link_old.TypeTerm:
        """Infer the principal type of an expression under the local environment."""
        if isinstance(expr, type_link_old.Var):
            if expr.name in local:
                return local[expr.name]
            if "." in expr.name:
                owner, binding_name = expr.name.split(".", 1)
                if owner in qualified and binding_name in qualified[owner]:
                    return self._instantiate(qualified[owner][binding_name], substitution, constraints)
            elif expr.name in schemes:
                return self._instantiate(schemes[expr.name], substitution, constraints)
            raise type_link_old.TypeCheckError(f"unbound variable {expr.name}", module.module_id, expr.name)
        if isinstance(expr, type_link_old.Lit):
            return type_link_old.TCon(expr.kind)
        if isinstance(expr, type_link_old.Lam):
            parameter = self._fresh_var()
            extended = dict(local)
            extended[expr.param] = parameter
            body = self._infer_expr(
                expr.body, modules, module, extended, schemes, qualified, substitution, constraints
            )
            return type_link_old.TFun(_apply(parameter, substitution), body)
        if isinstance(expr, type_link_old.App):
            function = self._infer_expr(
                expr.func, modules, module, local, schemes, qualified, substitution, constraints
            )
            argument = self._infer_expr(
                expr.arg, modules, module, local, schemes, qualified, substitution, constraints
            )
            result = self._fresh_var()
            _unify_or_fail(
                function, type_link_old.TFun(argument, result), substitution, module.module_id, _expr_label(expr.func)
            )
            return _apply(result, substitution)
        if isinstance(expr, type_link_old.Let):
            value = self._infer_expr(
                expr.value, modules, module, local, schemes, qualified, substitution, constraints
            )
            extended_local = dict(local)
            extended_schemes = schemes
            if _is_value(expr.value):
                env_ftv = _local_free_vars(extended_local) | _schemes_free_vars(extended_schemes)
                quantified = tuple(sorted(_free_vars(value) - env_ftv))
                extended_schemes = dict(schemes)
                extended_schemes[expr.name] = _alpha_normalize(type_link_old.Scheme(quantified, value))
            else:
                extended_local[expr.name] = value
            return self._infer_expr(
                expr.body, modules, module, extended_local, extended_schemes, qualified, substitution, constraints
            )
        if isinstance(expr, type_link_old.Record):
            fields = tuple(
                (
                    name,
                    self._infer_expr(
                        field_expr, modules, module, local, schemes, qualified, substitution, constraints
                    ),
                )
                for name, field_expr in expr.fields
            )
            return type_link_old.TRecord(fields)
        if isinstance(expr, type_link_old.FieldAccess):
            target = self._infer_expr(
                expr.target, modules, module, local, schemes, qualified, substitution, constraints
            )
            applied = _apply(target, substitution)
            if isinstance(applied, type_link_old.TRecord):
                fields = dict(applied.fields)
                if expr.field_name in fields:
                    return fields[expr.field_name]
                raise type_link_old.TypeCheckError(
                    f"record has no field {expr.field_name}", module.module_id, expr.field_name
                )
            field = self._fresh_var()
            _unify_or_fail(
                applied,
                type_link_old.TRecord(((expr.field_name, field),)),
                substitution,
                module.module_id,
                expr.field_name,
            )
            return _apply(field, substitution)
        if isinstance(expr, type_link_old.TraitMethodCall):
            visible = self._visible_traits_from(modules, module.module_id)
            return self._infer_trait_call(
                expr, modules, module, local, schemes, qualified, substitution, constraints, visible
            )
        return unreachable("unsupported expression")

    def _infer_trait_call(
        self,
        expr: type_link_old.TraitMethodCall,
        modules: dict[str, type_link_old.ModuleDef],
        module: type_link_old.ModuleDef,
        local: dict[str, type_link_old.TypeTerm],
        schemes: SchemeMap,
        qualified: dict[str, SchemeMap],
        substitution: Substitution,
        constraints: list[type_link_old.TraitConstraint],
        visible: dict[str, type_link_old.TraitDef],
    ) -> type_link_old.TypeTerm:
        """Infer a trait method dispatch expression."""
        trait = visible.get(expr.trait_name)
        if trait is None:
            raise type_link_old.TraitCoherenceError(
                f"trait {expr.trait_name} is not visible in module {module.module_id}",
                module.module_id,
                expr.trait_name,
            )
        method = next((candidate for candidate in trait.methods if candidate.name == expr.method_name), None)
        if method is None:
            raise type_link_old.TraitCoherenceError(
                f"trait {expr.trait_name} declares no method {expr.method_name}",
                module.module_id,
                expr.trait_name,
            )
        receiver_type = self._infer_expr(
            expr.receiver, modules, module, local, schemes, qualified, substitution, constraints
        )
        parameter = self._fresh_var()
        params = tuple(_freshen(param, trait.type_param, parameter.name) for param in method.params)
        ret = _freshen(method.ret, trait.type_param, parameter.name)
        _unify_or_fail(receiver_type, parameter, substitution, module.module_id, expr.method_name)
        argument_types = [
            self._infer_expr(argument, modules, module, local, schemes, qualified, substitution, constraints)
            for argument in expr.args
        ]
        if len(argument_types) != len(params):
            raise type_link_old.TypeCheckError(
                f"trait method {expr.method_name} expects {len(params)} arguments",
                module.module_id,
                expr.method_name,
            )
        for argument_type, param_type in zip(argument_types, params):
            _unify_or_fail(argument_type, param_type, substitution, module.module_id, expr.method_name)
        constraints.append(type_link_old.TraitConstraint(expr.trait_name, _apply(receiver_type, substitution)))
        return self._normalize_term(modules, module.module_id, _apply(ret, substitution))

    def _instantiate(
        self,
        scheme: type_link_old.Scheme,
        substitution: Substitution,
        constraints: list[type_link_old.TraitConstraint],
    ) -> type_link_old.TypeTerm:
        """Instantiate a quantified scheme with fresh unification variables."""
        mapping: dict[str, type_link_old.TVar] = {name: self._fresh_var() for name in scheme.quantified}
        body = scheme.body
        for name, fresh in mapping.items():
            body = _freshen(body, name, fresh.name)
        for constraint in scheme.constraints:
            target = constraint.target
            for name, fresh in mapping.items():
                target = _freshen(target, name, fresh.name)
            constraints.append(type_link_old.TraitConstraint(constraint.trait_name, target))
        return body

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T06:26:56Z
# LAST_CHANGED: 2026-11-21T06:25:05Z
# CHANGES:
# - [2026-11-21T06:25:05Z] [kind:behavior] [Lines: NEW] Delta: Updated ~3 (TypeLinkerImpl._check_staged, TypeLinkerImpl._check_coherence, TypeLinkerImpl._entailed)
# COVERAGE_AUDIT: 2026-11-21T06:25:05Z
# CROSS_QA_A_AUDIT: 2026-11-21T06:26:54Z
# CROSS_QA_B_AUDIT: 2026-11-21T06:26:56Z
# PRE_REQ_AUDIT: 2026-11-21T06:25:11Z
# QA_AUDIT: 2026-11-21T06:25:05Z
# --- END AUTOFAB METADATA ---

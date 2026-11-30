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
    """Raised when a module declares an unregistered import or a module is still imported."""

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
# LAST_CLEANED: 2026-11-22T17:31:01Z
# LAST_CHANGED: 2026-11-22T17:31:01Z
# CHANGES:
# - [2026-11-22T17:31:01Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-22T17:31:01Z
# QA_AUDIT: 2026-11-22T17:31:01Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Collection, Mapping, Optional, Sequence, cast

from support.lib.framework import operation, override
from support.lib.lifecycle import singleton

from type_link_old.lib_b import type_link_old


def _resolve(subst: dict[str, type_link_old.TypeTerm], term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    current = term
    while isinstance(current, type_link_old.TVar) and current.name in subst:
        current = subst[current.name]
    return current


def _substitute(mapping: Mapping[str, type_link_old.TypeTerm], term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    if isinstance(term, type_link_old.TVar):
        return mapping.get(term.name, term)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_substitute(mapping, arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_substitute(mapping, term.param), _substitute(mapping, term.ret))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(tuple((name, _substitute(mapping, field)) for name, field in term.fields))
    projection = cast(type_link_old.TProj, term)
    return type_link_old.TProj(_substitute(mapping, projection.target), projection.trait_name, projection.assoc_name)


def _ftv(term: type_link_old.TypeTerm) -> set[str]:
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        free: set[str] = set()
        for arg in term.args:
            free |= _ftv(arg)
        return free
    if isinstance(term, type_link_old.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link_old.TRecord):
        free = set()
        for _, field in term.fields:
            free |= _ftv(field)
        return free
    return _ftv(cast(type_link_old.TProj, term).target)


def _term_text(term: type_link_old.TypeTerm) -> str:
    if isinstance(term, type_link_old.TVar):
        return f"v:{term.name!r}"
    if isinstance(term, type_link_old.TCon):
        return f"c:{term.name!r}({','.join(_term_text(arg) for arg in term.args)})"
    if isinstance(term, type_link_old.TFun):
        return f"f({_term_text(term.param)};{_term_text(term.ret)})"
    if isinstance(term, type_link_old.TRecord):
        return f"r{{{','.join(f'{name!r}:{_term_text(field)}' for name, field in sorted(term.fields))}}}"
    projection = cast(type_link_old.TProj, term)
    return f"p({_term_text(projection.target)};{projection.trait_name!r};{projection.assoc_name!r})"


def _constraint_text(constraint: type_link_old.TraitConstraint) -> str:
    return f"{constraint.trait_name!r}:{_term_text(constraint.target)}"


def _renamed(
    term: type_link_old.TypeTerm,
    mapping: dict[str, str],
    prefix: str,
) -> type_link_old.TypeTerm:
    if isinstance(term, type_link_old.TVar):
        if term.name not in mapping:
            mapping[term.name] = f"{prefix}{len(mapping)}"
        return type_link_old.TVar(mapping[term.name])
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_renamed(arg, mapping, prefix) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _renamed(term.param, mapping, prefix),
            _renamed(term.ret, mapping, prefix),
        )
    if isinstance(term, type_link_old.TRecord):
        fields = tuple(
            (name, _renamed(field, mapping, prefix)) for name, field in term.fields
        )
        return type_link_old.TRecord(tuple(sorted(fields)))
    projection = cast(type_link_old.TProj, term)
    return type_link_old.TProj(
        _renamed(projection.target, mapping, prefix),
        projection.trait_name,
        projection.assoc_name,
    )


def _freshen(term: type_link_old.TypeTerm, prefix: str) -> type_link_old.TypeTerm:
    return _renamed(term, {}, prefix)


def _normalize_scheme(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    mapping: dict[str, str] = {}
    body = _renamed(scheme.body, mapping, "t")
    constraints = tuple(
        sorted(
            (
                type_link_old.TraitConstraint(
                    constraint.trait_name,
                    _renamed(constraint.target, mapping, "t"),
                )
                for constraint in scheme.constraints
            ),
            key=_constraint_text,
        )
    )
    quantified = tuple(
        renamed for original, renamed in mapping.items() if original in scheme.quantified
    )
    return type_link_old.Scheme(quantified, body, constraints)


def _normalize_impl(impl: type_link_old.TraitImpl) -> type_link_old.TraitImpl:
    mapping: dict[str, str] = {}
    head = _renamed(impl.head, mapping, "t")
    bounds = tuple(
        sorted(
            (
                type_link_old.TraitConstraint(
                    bound.trait_name, _renamed(bound.target, mapping, "t")
                )
                for bound in impl.bounds
            ),
            key=_constraint_text,
        )
    )
    assoc = tuple(sorted((name, _renamed(value, mapping, "t")) for name, value in impl.assoc_bindings))
    return type_link_old.TraitImpl(impl.trait_name, head, bounds, assoc)


def _impl_text(impl: type_link_old.TraitImpl) -> str:
    normalized = _normalize_impl(impl)
    return (
        f"{normalized.trait_name!r}:{_term_text(normalized.head)}:"
        f"{','.join(_constraint_text(bound) for bound in normalized.bounds)}:"
        f"{','.join(f'{name!r}:{_term_text(value)}' for name, value in normalized.assoc_bindings)}"
    )


def _scheme_text(scheme: type_link_old.Scheme) -> str:
    normalized = _normalize_scheme(scheme)
    return (
        f"{normalized.quantified!r}:{_term_text(normalized.body)}:"
        f"{','.join(_constraint_text(constraint) for constraint in normalized.constraints)}"
    )


def _trait_def_text(trait: type_link_old.TraitDef) -> str:
    methods = tuple(
        sorted(
            f"{method.name!r}({','.join(_term_text(param) for param in method.params)})->{_term_text(method.ret)}"
            for method in trait.methods
        )
    )
    return (
        f"{trait.name!r}:{trait.type_param!r}:{trait.supertraits!r}:"
        f"{trait.assoc_types!r}:{methods!r}"
    )


def _unifiable(a: type_link_old.TypeTerm, b: type_link_old.TypeTerm, subst: dict[str, type_link_old.TypeTerm]) -> bool:
    left = _resolve(subst, a)
    right = _resolve(subst, b)
    if isinstance(right, type_link_old.TVar) and not isinstance(left, type_link_old.TVar):
        left, right = right, left
    if isinstance(left, type_link_old.TVar):
        if isinstance(right, type_link_old.TVar) and right.name == left.name:
            return True
        if left.name in _ftv(right):
            return False
        subst[left.name] = right
        return True
    if isinstance(left, type_link_old.TCon) and isinstance(right, type_link_old.TCon):
        return (
            left.name == right.name
            and len(left.args) == len(right.args)
            and all(_unifiable(x, y, subst) for x, y in zip(left.args, right.args))
        )
    if isinstance(left, type_link_old.TFun) and isinstance(right, type_link_old.TFun):
        return _unifiable(left.param, right.param, subst) and _unifiable(left.ret, right.ret, subst)
    if isinstance(left, type_link_old.TRecord) and isinstance(right, type_link_old.TRecord):
        left_fields = dict(left.fields)
        right_fields = dict(right.fields)
        if set(left_fields) != set(right_fields):
            return False
        return all(_unifiable(left_fields[name], right_fields[name], subst) for name in left_fields)
    if isinstance(left, type_link_old.TProj) and isinstance(right, type_link_old.TProj):
        return (
            left.trait_name == right.trait_name
            and left.assoc_name == right.assoc_name
            and _unifiable(left.target, right.target, subst)
        )
    return False


def _match(
    pattern: type_link_old.TypeTerm,
    term: type_link_old.TypeTerm,
    bindings: dict[str, type_link_old.TypeTerm],
) -> bool:
    if isinstance(pattern, type_link_old.TVar):
        if pattern.name in bindings:
            return _term_text(bindings[pattern.name]) == _term_text(term)
        bindings[pattern.name] = term
        return True
    if isinstance(pattern, type_link_old.TCon):
        if not (isinstance(term, type_link_old.TCon) and term.name == pattern.name and len(term.args) == len(pattern.args)):
            return False
        return all(_match(x, y, bindings) for x, y in zip(pattern.args, term.args))
    if isinstance(pattern, type_link_old.TFun):
        if not isinstance(term, type_link_old.TFun):
            return False
        return _match(pattern.param, term.param, bindings) and _match(pattern.ret, term.ret, bindings)
    if isinstance(pattern, type_link_old.TRecord):
        if not isinstance(term, type_link_old.TRecord):
            return False
        pattern_fields = dict(pattern.fields)
        term_fields = dict(term.fields)
        if set(pattern_fields) != set(term_fields):
            return False
        return all(_match(pattern_fields[name], term_fields[name], bindings) for name in pattern_fields)
    if isinstance(pattern, type_link_old.TProj):
        if not isinstance(term, type_link_old.TProj):
            return False
        return (
            pattern.trait_name == term.trait_name
            and pattern.assoc_name == term.assoc_name
            and _match(pattern.target, term.target, bindings)
        )
    raise AssertionError("unknown type term")


def _topological_modules(modules: dict[str, type_link_old.ModuleDef]) -> list[str]:
    present = set(modules)
    pending: dict[str, set[str]] = {
        module_id: set(module.imports) & present for module_id, module in modules.items()
    }
    order: list[str] = []
    while pending:
        ready = sorted(module_id for module_id, deps in pending.items() if not deps)
        if not ready:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports form a dependency cycle", tuple(sorted(pending))
            )
        for module_id in ready:
            order.append(module_id)
            del pending[module_id]
        for deps in pending.values():
            deps.difference_update(ready)
    return order


def _scan_dependencies(
    expr: type_link_old.Expr,
    bound: frozenset[str],
    found: set[str],
) -> None:
    if isinstance(expr, type_link_old.Var):
        if "." not in expr.name and expr.name not in bound:
            found.add(expr.name)
        return
    if isinstance(expr, type_link_old.Lit):
        return
    if isinstance(expr, type_link_old.Lam):
        _scan_dependencies(expr.body, bound | {expr.param}, found)
        return
    if isinstance(expr, type_link_old.App):
        _scan_dependencies(expr.func, bound, found)
        _scan_dependencies(expr.arg, bound, found)
        return
    if isinstance(expr, type_link_old.Let):
        _scan_dependencies(expr.value, bound, found)
        _scan_dependencies(expr.body, bound | {expr.name}, found)
        return
    if isinstance(expr, type_link_old.Record):
        for _, field in expr.fields:
            _scan_dependencies(field, bound, found)
        return
    if isinstance(expr, type_link_old.FieldAccess):
        _scan_dependencies(expr.target, bound, found)
        return
    call = cast(type_link_old.TraitMethodCall, expr)
    _scan_dependencies(call.receiver, bound, found)
    for arg in call.args:
        _scan_dependencies(arg, bound, found)


def _strongly_connected(nodes: list[str], deps: dict[str, set[str]]) -> list[list[str]]:
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[list[str]] = []

    def visit(node: str) -> None:
        index[node] = len(index)
        low[node] = index[node]
        stack.append(node)
        on_stack.add(node)
        for dependency in sorted(deps[node]):
            if dependency not in index:
                visit(dependency)
                low[node] = min(low[node], low[dependency])
            elif dependency in on_stack:
                low[node] = min(low[node], index[dependency])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            components.append(component)

    for node in nodes:
        if node not in index:
            visit(node)
    return components


def _is_syntactic_value(expr: type_link_old.Expr) -> bool:
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_syntactic_value(field) for _, field in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


@dataclass
class _Snapshot:
    schemes: dict[str, type_link_old.Scheme]
    digest: tuple[str, ...]
    import_digests: tuple[tuple[str, tuple[str, ...]], ...]
    visible_impls: tuple[str, ...]


@dataclass
class _WorkspaceState:
    modules: dict[str, type_link_old.ModuleDef]
    checked: dict[str, bool]
    snapshots: dict[str, _Snapshot]
    counts: dict[str, int]
    dirty: set[str]


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """Concrete incremental type linker backed by in-memory module state."""

    tier = "system"

    def __init__(self) -> None:
        self._state = _WorkspaceState({}, {}, {}, {}, set())
        self._subst: dict[str, type_link_old.TypeTerm] = {}
        self._fresh_counter = 0
        self._module_id = ""
        self._binding_name = ""
        self._import_schemes: dict[str, dict[str, type_link_old.Scheme]] = {}
        self._import_order: list[str] = []
        self._traits: dict[str, type_link_old.TraitDef] = {}
        self._visible_impls: list[type_link_old.TraitImpl] = []
        self._pending: list[type_link_old.TraitConstraint] = []

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        state = self._state
        module_id = module.module_id
        if module_id in state.modules:
            raise type_link_old.DuplicateModuleError("module is already registered", module_id)
        if module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError("module imports itself", (module_id, module_id))
        for imported in module.imports:
            if imported not in state.modules:
                raise type_link_old.MissingImportError("module has an unregistered import", module_id, imported)
        state.modules[module_id] = module
        state.checked[module_id] = False
        state.counts[module_id] = 0
        state.dirty.add(module_id)

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        state = self._state
        module_id = module.module_id
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError("module is not registered", module_id)
        for imported in module.imports:
            if imported not in state.modules:
                raise type_link_old.MissingImportError("module has an unregistered import", module_id, imported)
        staged = dict(state.modules)
        staged[module_id] = module
        _topological_modules(staged)
        state.modules[module_id] = module
        state.dirty.add(module_id)
        self._invalidate_dependents(state, module_id)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError("module is not registered", module_id)
        for owner, other in state.modules.items():
            if owner != module_id and module_id in other.imports:
                raise type_link_old.MissingImportError(
                    "module is still imported by a registered module", owner, module_id
                )
        self._discard(state, module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        staged = copy.deepcopy(self._state)
        for module_id in removals:
            if module_id not in staged.modules:
                raise type_link_old.UnknownModuleError("module is not registered", module_id)
        for module_id in removals:
            self._discard(staged, module_id)
        for module in upserts:
            module_id = module.module_id
            if module_id in staged.modules:
                staged.modules[module_id] = module
            else:
                staged.modules[module_id] = module
                staged.counts[module_id] = 0
            staged.dirty.add(module_id)
            self._invalidate_dependents(staged, module_id)
        for module_id, module in staged.modules.items():
            for imported in module.imports:
                if imported not in staged.modules:
                    raise type_link_old.MissingImportError(
                        "module has an unregistered import", module_id, imported
                    )
        _topological_modules(staged.modules)
        report = self._run_check(staged)
        self._state = staged
        return report

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged = copy.deepcopy(self._state)
        report = self._run_check(staged)
        self._state = staged
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError("module is not registered", module_id)
        snapshot = state.snapshots.get(module_id)
        if snapshot is None or not state.checked.get(module_id, False):
            raise type_link_old.TypeCheckError(
                "module is not checked", module_id, binding_name
            )
        scheme = snapshot.schemes.get(binding_name)
        if scheme is None:
            raise type_link_old.TypeCheckError("binding is not exported", module_id, binding_name)
        return scheme

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError("module is not registered", module_id)
        module = state.modules[module_id]
        visible_traits: list[type_link_old.TraitDef] = list(module.traits)
        for imported in module.imports:
            visible_traits.extend(state.modules[imported].traits)
        if not any(trait.name == trait_name for trait in visible_traits):
            raise type_link_old.TraitCoherenceError("trait is not visible", module_id, trait_name)
        entries = self._impl_entries(state, module_id)
        self._visible_impls = [impl for _, _, impl in entries]
        matches = [
            impl
            for _, _, impl in entries
            if impl.trait_name == trait_name
            and _unifiable(_freshen(impl.head, "a"), target_type, {})
        ]
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                "no unique visible implementation matches the target type", module_id, trait_name
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._state.modules))

    @override
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._state.modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._state.checked.get(module_id, False)

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._state.counts.get(module_id, 0)

    def _discard(self, state: _WorkspaceState, module_id: str) -> None:
        state.modules.pop(module_id, None)
        state.checked.pop(module_id, None)
        state.snapshots.pop(module_id, None)
        state.counts.pop(module_id, None)
        state.dirty.discard(module_id)

    def _invalidate_dependents(self, state: _WorkspaceState, module_id: str) -> None:
        dirty = {module_id}
        frontier = [module_id]
        while frontier:
            current = frontier.pop()
            for owner, module in state.modules.items():
                if current in module.imports and owner not in dirty:
                    dirty.add(owner)
                    frontier.append(owner)
        for dependent in dirty:
            state.checked[dependent] = False

    def _impl_entries(
        self, state: _WorkspaceState, module_id: str
    ) -> list[tuple[str, int, type_link_old.TraitImpl]]:
        closure: set[str] = set()
        frontier = [module_id]
        while frontier:
            current = frontier.pop()
            if current in closure:
                continue
            closure.add(current)
            for imported in state.modules[current].imports:
                frontier.append(imported)
        entries: list[tuple[str, int, type_link_old.TraitImpl]] = []
        for owner in sorted(closure):
            for position, impl in enumerate(state.modules[owner].impls):
                entries.append((owner, position, impl))
        return entries

    def _run_check(self, state: _WorkspaceState) -> type_link_old.WorkspaceReport:
        order = _topological_modules(state.modules)
        checked: list[str] = []
        for module_id in order:
            if state.checked.get(module_id, False):
                continue
            prior = state.snapshots.get(module_id)
            if (
                prior is not None
                and module_id not in state.dirty
                and self._can_skip(state, module_id, prior)
            ):
                state.checked[module_id] = True
                continue
            self._check_module(state, module_id)
            state.checked[module_id] = True
            state.counts[module_id] = state.counts.get(module_id, 0) + 1
            checked.append(module_id)
        state.dirty.clear()
        checked_set = set(checked)
        skipped = [module_id for module_id in order if module_id not in checked_set]
        total = sum(len(state.snapshots[module_id].schemes) for module_id in order)
        return type_link_old.WorkspaceReport(tuple(checked), tuple(skipped), total)

    def _can_skip(
        self, state: _WorkspaceState, module_id: str, prior: _Snapshot
    ) -> bool:
        module = state.modules[module_id]
        import_digests = tuple(
            (imported, state.snapshots[imported].digest) for imported in module.imports
        )
        if import_digests != prior.import_digests:
            return False
        entries = self._impl_entries(state, module_id)
        visible = tuple(f"{owner}:{_impl_text(impl)}" for owner, _, impl in entries)
        return visible == prior.visible_impls

    def _check_module(self, state: _WorkspaceState, module_id: str) -> None:
        module = state.modules[module_id]
        self._module_id = module_id
        self._binding_name = ""
        self._subst = {}
        self._fresh_counter = 0
        self._pending = []
        self._import_schemes = {}
        self._import_order = []
        for imported in module.imports:
            scheme = state.snapshots[imported].schemes
            self._import_schemes[imported] = scheme
            if imported not in self._import_order:
                self._import_order.append(imported)
        entries = self._impl_entries(state, module_id)
        self._visible_impls = [impl for _, _, impl in entries]
        traits: dict[str, type_link_old.TraitDef] = {}
        for imported in self._import_order:
            for trait in state.modules[imported].traits:
                traits[trait.name] = trait
        for trait in module.traits:
            traits[trait.name] = trait
        self._traits = traits
        self._check_coherence(module, entries, traits)
        raw = self._infer_bindings(module)
        schemes = {name: _normalize_scheme(scheme) for name, scheme in raw.items()}
        digest = self._digest(module, schemes)
        visible = tuple(f"{owner}:{_impl_text(impl)}" for owner, _, impl in entries)
        import_digests = tuple(
            (imported, state.snapshots[imported].digest) for imported in module.imports
        )
        state.snapshots[module_id] = _Snapshot(
            schemes,
            digest,
            import_digests,
            visible,
        )

    def _digest(
        self, module: type_link_old.ModuleDef, schemes: dict[str, type_link_old.Scheme]
    ) -> tuple[str, ...]:
        bindings = tuple(sorted(f"{name}:{_scheme_text(scheme)}" for name, scheme in schemes.items()))
        types = tuple(sorted(module.type_decls))
        traits = tuple(sorted(_trait_def_text(trait) for trait in module.traits))
        impls = tuple(sorted(_impl_text(impl) for impl in module.impls))
        return (
            f"bindings={bindings!r}",
            f"types={types!r}",
            f"traits={traits!r}",
            f"impls={impls!r}",
        )

    def _check_coherence(
        self,
        module: type_link_old.ModuleDef,
        entries: list[tuple[str, int, type_link_old.TraitImpl]],
        traits: dict[str, type_link_old.TraitDef],
    ) -> None:
        for trait in traits.values():
            method_names = {method.name for method in trait.methods}
            if len(method_names) != len(trait.methods) or len(set(trait.assoc_types)) != len(
                trait.assoc_types
            ):
                raise type_link_old.TraitCoherenceError(
                    "trait declares duplicate members", self._module_id, trait.name
                )
            for method in trait.methods:
                for param in method.params:
                    self._validate_records(param)
                self._validate_records(method.ret)
            self._check_supertrait_cycle(trait, traits)
        for _, _, impl in entries:
            self._validate_records(impl.head)
            for bound in impl.bounds:
                self._validate_records(bound.target)
            for _, value in impl.assoc_bindings:
                self._validate_records(value)
        local_traits = {trait.name for trait in module.traits}
        local_types = set(module.type_decls)
        for impl in module.impls:
            has_local_trait = impl.trait_name in local_traits
            has_local_head = isinstance(impl.head, type_link_old.TCon) and impl.head.name in local_types
            if not has_local_trait and not has_local_head:
                raise type_link_old.TraitCoherenceError(
                    "implementation violates the orphan rule", self._module_id, impl.trait_name
                )
        for first in range(len(entries)):
            for second in range(first + 1, len(entries)):
                left = entries[first][2]
                right = entries[second][2]
                if left.trait_name != right.trait_name:
                    continue
                if _unifiable(_freshen(left.head, "a"), _freshen(right.head, "b"), {}):
                    raise type_link_old.TraitCoherenceError(
                        "implementation heads overlap", self._module_id, left.trait_name
                    )
        for _, _, impl in entries:
            trait = traits.get(impl.trait_name)
            if trait is None:
                continue
            for supertrait in trait.supertraits:
                if not self._supertrait_entailed(entries, impl, supertrait, traits):
                    raise type_link_old.TraitCoherenceError(
                        "supertrait is not entailed by bounded implementations",
                        self._module_id,
                        impl.trait_name,
                    )

    def _check_supertrait_cycle(
        self, trait: type_link_old.TraitDef, traits: dict[str, type_link_old.TraitDef]
    ) -> None:
        visiting: set[str] = set()
        done: set[str] = set()

        def visit(name: str) -> None:
            if name in visiting:
                raise type_link_old.TraitCoherenceError(
                    "supertraits form a cycle", self._module_id, trait.name
                )
            if name in done:
                return
            current = traits.get(name)
            if current is None:
                return
            visiting.add(name)
            for parent in current.supertraits:
                visit(parent)
            visiting.discard(name)
            done.add(name)

        visit(trait.name)

    def _supertrait_entailed(
        self,
        entries: list[tuple[str, int, type_link_old.TraitImpl]],
        impl: type_link_old.TraitImpl,
        supertrait: str,
        traits: dict[str, type_link_old.TraitDef],
    ) -> bool:
        for _, _, candidate in entries:
            if candidate.trait_name != supertrait:
                continue
            bindings: dict[str, type_link_old.TypeTerm] = {}
            if not _match(candidate.head, impl.head, bindings):
                continue
            if all(
                self._bound_entailed(
                    impl.bounds,
                    type_link_old.TraitConstraint(bound.trait_name, _substitute(bindings, bound.target)),
                    traits,
                )
                for bound in candidate.bounds
            ):
                return True
        return False

    def _bound_entailed(
        self,
        bounds: tuple[type_link_old.TraitConstraint, ...],
        wanted: type_link_old.TraitConstraint,
        traits: dict[str, type_link_old.TraitDef],
    ) -> bool:
        for bound in bounds:
            if _term_text(bound.target) != _term_text(wanted.target):
                continue
            if bound.trait_name == wanted.trait_name:
                return True
            if wanted.trait_name in self._supertrait_names(traits, bound.trait_name):
                return True
        return False

    def _supertrait_names(
        self, traits: dict[str, type_link_old.TraitDef], trait_name: str
    ) -> set[str]:
        names: set[str] = set()
        frontier = [trait_name]
        while frontier:
            current = frontier.pop()
            trait = traits.get(current)
            if trait is None:
                continue
            for parent in trait.supertraits:
                if parent not in names:
                    names.add(parent)
                    frontier.append(parent)
        return names

    def _infer_bindings(self, module: type_link_old.ModuleDef) -> dict[str, type_link_old.Scheme]:
        names = [binding.name for binding in module.bindings]
        by_name = {binding.name: binding for binding in module.bindings}
        deps = {
            name: _local_dependencies(by_name[name].expr, set(names)) for name in names
        }
        env: dict[str, type_link_old.Scheme] = {}
        schemes: dict[str, type_link_old.Scheme] = {}
        for component in _strongly_connected(names, deps):
            placeholders = {name: self._fresh_var() for name in component}
            local = dict(env)
            for name, placeholder in placeholders.items():
                local[name] = type_link_old.Scheme((), placeholder)
            start = len(self._pending)
            for name in component:
                self._binding_name = name
                inferred = self._infer(by_name[name].expr, local)
                self._unify(placeholders[name], inferred)
            residual = self._solve_pending(start)
            self._binding_name = component[0]
            component_ftv: set[str] = set()
            bodies: dict[str, type_link_old.TypeTerm] = {}
            for name in component:
                body = self._deep(placeholders[name])
                bodies[name] = body
                component_ftv |= _ftv(body)
            for constraint in residual:
                if _ftv(constraint.target) - component_ftv:
                    raise type_link_old.TraitCoherenceError(
                        "residual constraint is not determined by the binding type",
                        self._module_id,
                        constraint.trait_name,
                    )
            env_ftv: set[str] = set()
            for scheme in env.values():
                env_ftv |= _ftv(scheme.body)
            component_schemes: dict[str, type_link_old.Scheme] = {}
            for name in component:
                body = bodies[name]
                constraints = tuple(
                    constraint for constraint in residual if _ftv(constraint.target) & _ftv(body)
                )
                quantified = (tuple(sorted(_ftv(body))) if body else ())
                component_schemes[name] = type_link_old.Scheme(quantified, body, constraints)
                if not _is_syntactic_value(by_name[name].expr) and (_ftv(body) - env_ftv):
                    raise type_link_old.TypeCheckError(
                        "expansive binding retains ungeneralized type variables",
                        self._module_id,
                        name,
                    )
            for name, scheme in component_schemes.items():
                env[name] = scheme
                schemes[name] = scheme
        return schemes

    def _fresh_var(self) -> type_link_old.TVar:
        self._fresh_counter += 1
        return type_link_old.TVar(f"_v{self._fresh_counter}")

    def _instantiate(self, scheme: type_link_old.Scheme) -> type_link_old.TypeTerm:
        mapping = {name: self._fresh_var() for name in scheme.quantified}
        return _substitute(mapping, scheme.body)

    def _type_error(self, message: str) -> type_link_old.TypeCheckError:
        return type_link_old.TypeCheckError(message, self._module_id, self._binding_name)

    def _coherence_error(self, message: str, trait_name: str) -> type_link_old.TraitCoherenceError:
        return type_link_old.TraitCoherenceError(message, self._module_id, trait_name)

    def _lookup(self, name: str, env: dict[str, type_link_old.Scheme]) -> type_link_old.TypeTerm:
        if name in env:
            return self._instantiate(env[name])
        if "." in name:
            module_id, binding_name = name.split(".", 1)
            schemes = self._import_schemes.get(module_id)
            if schemes is not None:
                scheme = schemes.get(binding_name)
                if scheme is not None:
                    return self._instantiate(scheme)
            raise self._type_error("qualified binding is not visible")
        for module_id in self._import_order:
            scheme = self._import_schemes[module_id].get(name)
            if scheme is not None:
                return self._instantiate(scheme)
        raise self._type_error("binding is not visible")

    def _infer(
        self, expr: type_link_old.Expr, env: dict[str, type_link_old.Scheme]
    ) -> type_link_old.TypeTerm:
        if isinstance(expr, type_link_old.Var):
            return self._lookup(expr.name, env)
        if isinstance(expr, type_link_old.Lit):
            return type_link_old.TCon(expr.kind)
        if isinstance(expr, type_link_old.Lam):
            param = self._fresh_var()
            local = dict(env)
            local[expr.param] = type_link_old.Scheme((), param)
            return type_link_old.TFun(param, self._infer(expr.body, local))
        if isinstance(expr, type_link_old.App):
            function_type = self._infer(expr.func, env)
            argument_type = self._infer(expr.arg, env)
            result = self._fresh_var()
            self._unify(function_type, type_link_old.TFun(argument_type, result))
            return result
        if isinstance(expr, type_link_old.Let):
            start = len(self._pending)
            value_type = self._deep(self._infer(expr.value, env))
            residual = self._solve_pending(start)
            value_type = self._deep(value_type)
            scheme = self._generalize(value_type, env, tuple(residual))
            local = dict(env)
            local[expr.name] = scheme
            return self._infer(expr.body, local)
        if isinstance(expr, type_link_old.Record):
            names = [name for name, _ in expr.fields]
            if len(set(names)) != len(names):
                raise self._type_error("record has duplicate field names")
            return type_link_old.TRecord(
                tuple((name, self._infer(field, env)) for name, field in expr.fields)
            )
        if isinstance(expr, type_link_old.FieldAccess):
            target_type = self._deep(self._infer(expr.target, env))
            if isinstance(target_type, type_link_old.TVar):
                field_type = self._fresh_var()
                self._unify(
                    target_type, type_link_old.TRecord(((expr.field_name, field_type),))
                )
                return field_type
            if isinstance(target_type, type_link_old.TRecord):
                for name, field_type in target_type.fields:
                    if name == expr.field_name:
                        return field_type
            raise self._type_error("field is not present on the record type")
        return self._infer_trait_method_call(cast(type_link_old.TraitMethodCall, expr), env)

    def _infer_trait_method_call(
        self, expr: type_link_old.TraitMethodCall, env: dict[str, type_link_old.Scheme]
    ) -> type_link_old.TypeTerm:
        trait = self._traits.get(expr.trait_name)
        if trait is None:
            raise self._coherence_error("trait is not visible", expr.trait_name)
        method = next(
            (candidate for candidate in trait.methods if candidate.name == expr.method_name),
            None,
        )
        if method is None:
            raise self._coherence_error("trait method is not declared", expr.trait_name)
        receiver_var = self._fresh_var()
        mapping = {trait.type_param: receiver_var}
        params = tuple(_substitute(mapping, param) for param in method.params)
        receiver_type = self._infer(expr.receiver, env)
        self._unify(receiver_type, receiver_var)
        for argument, param in zip(expr.args, params):
            self._unify(self._infer(argument, env), param)
        self._pending.append(type_link_old.TraitConstraint(trait.name, receiver_var))
        return self._deep(_substitute(mapping, method.ret))

    def _solve_pending(self, start: int) -> list[type_link_old.TraitConstraint]:
        constraints = self._pending[start:]
        del self._pending[start:]
        residual: list[type_link_old.TraitConstraint] = []
        for constraint in constraints:
            residual.extend(self._discharge(constraint, 0, frozenset()))
        return self._drop_subsumed(residual)

    def _drop_subsumed(
        self, constraints: list[type_link_old.TraitConstraint]
    ) -> list[type_link_old.TraitConstraint]:
        kept: list[type_link_old.TraitConstraint] = []
        for constraint in constraints:
            subsumed = False
            for other in constraints:
                if other is constraint:
                    continue
                if _term_text(other.target) != _term_text(constraint.target):
                    continue
                if constraint.trait_name in self._supertrait_names(self._traits, other.trait_name):
                    subsumed = True
            if not subsumed:
                kept.append(constraint)
        return kept

    def _generalize(
        self,
        body: type_link_old.TypeTerm,
        env: dict[str, type_link_old.Scheme],
        constraints: tuple[type_link_old.TraitConstraint, ...] = (),
    ) -> type_link_old.Scheme:
        env_ftv: set[str] = set()
        for scheme in env.values():
            env_ftv |= _ftv(scheme.body)
        quantified = tuple(sorted(_ftv(body) - env_ftv))
        return type_link_old.Scheme(quantified, body, constraints)

    def _unify(self, a: type_link_old.TypeTerm, b: type_link_old.TypeTerm) -> None:
        left = self._prune(a)
        right = self._prune(b)
        self._validate_records(left)
        self._validate_records(right)
        trial = dict(self._subst)
        if not _unifiable(left, right, trial):
            raise self._type_error("type terms do not unify")
        self._subst = trial

    def _validate_records(self, term: type_link_old.TypeTerm) -> None:
        if isinstance(term, type_link_old.TVar):
            return
        if isinstance(term, type_link_old.TCon):
            for arg in term.args:
                self._validate_records(arg)
            return
        if isinstance(term, type_link_old.TFun):
            self._validate_records(term.param)
            self._validate_records(term.ret)
            return
        if isinstance(term, type_link_old.TRecord):
            names = [name for name, _ in term.fields]
            if len(set(names)) != len(names):
                raise self._type_error("record has duplicate field names")
            for _, field in term.fields:
                self._validate_records(field)
            return
        self._validate_records(cast(type_link_old.TProj, term).target)

    def _prune(
        self, term: type_link_old.TypeTerm, seen: frozenset[str] = frozenset()
    ) -> type_link_old.TypeTerm:
        if isinstance(term, type_link_old.TVar):
            bound = self._subst.get(term.name)
            if bound is None:
                return term
            return self._prune(bound, seen)
        if isinstance(term, type_link_old.TProj):
            target = self._prune(term.target, seen)
            key = f"p:{term.trait_name!r}:{term.assoc_name!r}:{_term_text(target)}"
            if key in seen:
                return type_link_old.TProj(target, term.trait_name, term.assoc_name)
            for impl in self._visible_impls:
                if impl.trait_name != term.trait_name:
                    continue
                bindings: dict[str, type_link_old.TypeTerm] = {}
                if _match(impl.head, target, bindings):
                    for name, value in impl.assoc_bindings:
                        if name == term.assoc_name:
                            return self._prune(_substitute(bindings, value), seen | {key})
            return type_link_old.TProj(target, term.trait_name, term.assoc_name)
        return term

    def _deep(self, term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        pruned = self._prune(term)
        if isinstance(pruned, type_link_old.TVar):
            return pruned
        if isinstance(pruned, type_link_old.TCon):
            return type_link_old.TCon(pruned.name, tuple(self._deep(arg) for arg in pruned.args))
        if isinstance(pruned, type_link_old.TFun):
            return type_link_old.TFun(self._deep(pruned.param), self._deep(pruned.ret))
        if isinstance(pruned, type_link_old.TRecord):
            return type_link_old.TRecord(
                tuple((name, self._deep(field)) for name, field in pruned.fields)
            )
        return pruned

    def _discharge(
        self,
        constraint: type_link_old.TraitConstraint,
        depth: int,
        seen: frozenset[str],
    ) -> list[type_link_old.TraitConstraint]:
        target = self._deep(constraint.target)
        if isinstance(target, type_link_old.TVar):
            return [type_link_old.TraitConstraint(constraint.trait_name, target)]
        key = f"{constraint.trait_name!r}:{_term_text(target)}"
        if key in seen or depth > 32:
            raise self._coherence_error(
                "concrete constraint discharge is cyclic or too deep", constraint.trait_name
            )
        for impl in self._visible_impls:
            if impl.trait_name != constraint.trait_name:
                continue
            bindings: dict[str, type_link_old.TypeTerm] = {}
            if _match(impl.head, target, bindings):
                residual: list[type_link_old.TraitConstraint] = []
                for bound in impl.bounds:
                    nested = type_link_old.TraitConstraint(
                        bound.trait_name, _substitute(bindings, bound.target)
                    )
                    residual.extend(self._discharge(nested, depth + 1, seen | {key}))
                return residual
        raise self._coherence_error(
            "concrete constraint matches no visible implementation", constraint.trait_name
        )


def _local_dependencies(expr: type_link_old.Expr, names: set[str]) -> set[str]:
    found: set[str] = set()
    _scan_dependencies(expr, frozenset(), found)
    return found & names

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T17:34:24Z
# LAST_CHANGED: 2026-11-22T17:31:01Z
# CHANGES:
# - [2026-11-22T17:31:01Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-22T17:31:01Z
# CROSS_QA_A_AUDIT: 2026-11-22T17:34:21Z
# CROSS_QA_B_AUDIT: 2026-11-22T17:34:24Z
# QA_AUDIT: 2026-11-22T17:31:01Z
# TEST_REQ_AUDIT: 2026-11-22T17:31:06Z
# --- END AUTOFAB METADATA ---

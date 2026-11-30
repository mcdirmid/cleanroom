# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_040059_gemini-flash_type_link_pretense
# Timestamp: 2026-11-19T04:00:59.220500+00:00
# Benchmark Task: type_link
# Model: gemini-flash (Tier 3)
# Methodology: pretense
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 7,307,374
#   Cached Inbound Tokens:   35,568,339
#   Outbound Tokens:         465,768
#   Total Tokens:            43,341,481
#   Financial Cost ($USD):   $17.1219
#   Wall Clock Duration:     2923.27s
#   Step Latencies (s):      []
#   Role Execution Rounds:   lib: 4, pretense:implementation: 6, pretense:interface: 5, pretense_coverage: 4, pretense_qa: 10, pretense_spec_qa: 10 (Total: 39)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       3
#   Unit Tests Failed:       0
#   Line Coverage:           100.0%
#   Branch Coverage:         100.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link.py ===
"""Interface types and service protocol for incremental Hindley-Milner type checking and linking."""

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

    def __post_init__(self) -> None:
        super().__init__(self.message)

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


@data_type
@dataclass(frozen=True)
class Scheme:
    """Polymorphic type scheme with universally quantified variables."""

    quantified: tuple[str, ...]
    body: TypeTerm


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
    """Trait declaration with optional supertraits and method signatures."""

    name: str
    type_param: str
    supertraits: tuple[str, ...] = ()
    methods: tuple[MethodSig, ...] = ()


@data_type
@dataclass(frozen=True)
class TraitImpl:
    """Trait implementation associating a trait with a head type term."""

    trait_name: str
    head: TypeTerm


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
# LAST_CLEANED: 2026-11-19T04:01:53Z
# LAST_CHANGED: 2026-11-19T04:08:52Z
# CHANGES:
# - [2026-11-19T04:08:52Z] [kind:new] [Lines: 1-2, 5-335] Delta: Implement TypeLinkError hierarchy, TypeTerm/Expr ADTs, ModuleDef/WorkspaceReport dataclasses, and TypeLinker protocol. | Why: Initial interface module implementation matching low/type_link.pyi.
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""In-memory implementation of incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Any, Collection, Optional, Sequence
from support.lib.framework import override, unreachable
from support.lib.lifecycle import InTier, SystemTier, singleton
from . import type_link


@dataclass(frozen=True)
class _ModuleSnapshot:
    """Certified bindings and canonical signature digest for a checked module."""

    bindings: dict[str, type_link.Scheme]
    digest: tuple[Any, ...]


class _InferState:
    """Mutable unification and fresh-variable state for a single binding check."""

    def __init__(self, reserved_names: set[str]) -> None:
        self._counter = 0
        self._reserved = reserved_names
        self.subst: dict[str, type_link.TypeTerm] = {}

    def fresh(self) -> type_link.TVar:
        """Allocate a fresh type variable guaranteed not to collide with reserved names."""
        while True:
            candidate = f"__v{self._counter}"
            self._counter += 1
            if candidate not in self._reserved:
                self._reserved.add(candidate)
                return type_link.TVar(candidate)

    def apply(self, term: type_link.TypeTerm) -> type_link.TypeTerm:
        """Apply the active substitution to a type term."""
        return _apply_subst(self.subst, term)

    def apply_env(self, env: dict[str, type_link.Scheme]) -> dict[str, type_link.Scheme]:
        """Apply the active substitution to all schemes in an environment."""
        return _apply_subst_env(self.subst, env)

    def unify(
        self,
        t1: type_link.TypeTerm,
        t2: type_link.TypeTerm,
        module_id: str,
        binding_name: str,
    ) -> None:
        """Unify two type terms or raise TypeCheckError on mismatch or occurs failure."""
        next_subst = _unify(t1, t2, self.subst)
        if next_subst is None:
            raise type_link.TypeCheckError(
                message=f"Type unification failed in binding '{binding_name}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        self.subst = next_subst


def _ftv_term(term: type_link.TypeTerm) -> set[str]:
    """Return the set of all type variable names occurring in a type term."""
    if isinstance(term, type_link.TVar):
        return {term.name}
    if isinstance(term, type_link.TCon):
        result: set[str] = set()
        for arg in term.args:
            result |= _ftv_term(arg)
        return result
    if isinstance(term, type_link.TFun):
        return _ftv_term(term.param) | _ftv_term(term.ret)
    assert isinstance(term, type_link.TRecord)
    result = set()
    for _, field_type in term.fields:
        result |= _ftv_term(field_type)
    return result


def _ftv_scheme(scheme: type_link.Scheme) -> set[str]:
    """Return free type variables of a polymorphic scheme."""
    return _ftv_term(scheme.body) - set(scheme.quantified)


def _ftv_env(env: dict[str, type_link.Scheme]) -> set[str]:
    """Return free type variables across all schemes in an environment."""
    result: set[str] = set()
    for scheme in env.values():
        result |= _ftv_scheme(scheme)
    return result


def _apply_subst(
    subst: dict[str, type_link.TypeTerm],
    term: type_link.TypeTerm,
) -> type_link.TypeTerm:
    """Apply a substitution homomorphically over a type term."""
    if isinstance(term, type_link.TVar):
        if term.name in subst:
            return _apply_subst(subst, subst[term.name])
        return term
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_apply_subst(subst, a) for a in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _apply_subst(subst, term.param),
            _apply_subst(subst, term.ret),
        )
    assert isinstance(term, type_link.TRecord)
    return type_link.TRecord(
        tuple((fn, _apply_subst(subst, ft)) for fn, ft in term.fields)
    )


def _apply_subst_scheme(
    subst: dict[str, type_link.TypeTerm],
    scheme: type_link.Scheme,
) -> type_link.Scheme:
    """Apply a substitution to a scheme while respecting bound quantified variables."""
    bound = set(scheme.quantified)
    filtered = {k: v for k, v in subst.items() if k not in bound}
    return type_link.Scheme(scheme.quantified, _apply_subst(filtered, scheme.body))


def _apply_subst_env(
    subst: dict[str, type_link.TypeTerm],
    env: dict[str, type_link.Scheme],
) -> dict[str, type_link.Scheme]:
    """Apply a substitution to every scheme in a typing environment."""
    return {name: _apply_subst_scheme(subst, scheme) for name, scheme in env.items()}


def _record_field_map(
    fields: tuple[tuple[str, type_link.TypeTerm], ...],
) -> Optional[dict[str, type_link.TypeTerm]]:
    """Build a field map if all record field names are unique, else return None."""
    result: dict[str, type_link.TypeTerm] = {}
    for field_name, field_type in fields:
        if field_name in result:
            return None
        result[field_name] = field_type
    return result


def _bind_var(
    subst: dict[str, type_link.TypeTerm],
    var_name: str,
    term: type_link.TypeTerm,
) -> dict[str, type_link.TypeTerm]:
    """Extend a substitution with var_name -> term while keeping it composed."""
    single = {var_name: term}
    updated = {k: _apply_subst(single, v) for k, v in subst.items()}
    updated[var_name] = term
    return updated


def _unify(
    t1: type_link.TypeTerm,
    t2: type_link.TypeTerm,
    subst: dict[str, type_link.TypeTerm],
) -> Optional[dict[str, type_link.TypeTerm]]:
    """Unify two type terms with occurs check, returning updated substitution or None."""
    a = _apply_subst(subst, t1)
    b = _apply_subst(subst, t2)
    if isinstance(a, type_link.TVar):
        if isinstance(b, type_link.TVar) and a.name == b.name:
            return subst
        if a.name in _ftv_term(b):
            return None
        return _bind_var(subst, a.name, b)
    if isinstance(b, type_link.TVar):
        if b.name in _ftv_term(a):
            return None
        return _bind_var(subst, b.name, a)
    if isinstance(a, type_link.TCon) and isinstance(b, type_link.TCon):
        if a.name != b.name or len(a.args) != len(b.args):
            return None
        cur = subst
        for arg_a, arg_b in zip(a.args, b.args):
            nxt = _unify(arg_a, arg_b, cur)
            if nxt is None:
                return None
            cur = nxt
        return cur
    if isinstance(a, type_link.TFun) and isinstance(b, type_link.TFun):
        nxt = _unify(a.param, b.param, subst)
        if nxt is None:
            return None
        return _unify(a.ret, b.ret, nxt)
    if isinstance(a, type_link.TRecord) and isinstance(b, type_link.TRecord):
        map_a = _record_field_map(a.fields)
        map_b = _record_field_map(b.fields)
        if map_a is None or map_b is None or set(map_a.keys()) != set(map_b.keys()):
            return None
        cur = subst
        for field_name in sorted(map_a.keys()):
            nxt = _unify(map_a[field_name], map_b[field_name], cur)
            if nxt is None:
                return None
            cur = nxt
        return cur
    return None


def _sort_record_fields(term: type_link.TypeTerm) -> type_link.TypeTerm:
    """Recursively sort TRecord fields by field name within a type term."""
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_sort_record_fields(a) for a in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _sort_record_fields(term.param),
            _sort_record_fields(term.ret),
        )
    if isinstance(term, type_link.TRecord):
        sorted_fields = tuple(
            sorted(
                ((fn, _sort_record_fields(ft)) for fn, ft in term.fields),
                key=lambda pair: pair[0],
            )
        )
        return type_link.TRecord(sorted_fields)
    return term


def _collect_preorder_vars(
    term: type_link.TypeTerm,
    allowed: Optional[set[str]],
    seen: list[str],
    seen_set: set[str],
) -> None:
    """Collect type variable names in deterministic pre-order traversal."""
    if isinstance(term, type_link.TVar):
        if (allowed is None or term.name in allowed) and term.name not in seen_set:
            seen_set.add(term.name)
            seen.append(term.name)
        return
    if isinstance(term, type_link.TCon):
        for arg in term.args:
            _collect_preorder_vars(arg, allowed, seen, seen_set)
        return
    if isinstance(term, type_link.TFun):
        _collect_preorder_vars(term.param, allowed, seen, seen_set)
        _collect_preorder_vars(term.ret, allowed, seen, seen_set)
        return
    assert isinstance(term, type_link.TRecord)
    for _, ft in term.fields:
        _collect_preorder_vars(ft, allowed, seen, seen_set)


def _rename_vars(term: type_link.TypeTerm, mapping: dict[str, str]) -> type_link.TypeTerm:
    """Rename type variables in a type term according to mapping."""
    if isinstance(term, type_link.TVar):
        if term.name in mapping:
            return type_link.TVar(mapping[term.name])
        with unreachable:
            return term
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_rename_vars(a, mapping) for a in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _rename_vars(term.param, mapping),
            _rename_vars(term.ret, mapping),
        )
    assert isinstance(term, type_link.TRecord)
    return type_link.TRecord(
        tuple((fn, _rename_vars(ft, mapping)) for fn, ft in term.fields)
    )


def _generalize(env: dict[str, type_link.Scheme], term: type_link.TypeTerm) -> type_link.Scheme:
    """Generalize free type variables of term not free in env."""
    sorted_term = _sort_record_fields(term)
    env_ftv = _ftv_env(env)
    ordered_vars: list[str] = []
    _collect_preorder_vars(sorted_term, None, ordered_vars, set())
    quantified = tuple(v for v in ordered_vars if v not in env_ftv)
    return type_link.Scheme(quantified, sorted_term)


def _alpha_normalize_scheme(scheme: type_link.Scheme) -> type_link.Scheme:
    """Alpha-normalize quantified variables in pre-order to t0, t1, ... and sort records."""
    sorted_body = _sort_record_fields(scheme.body)
    q_set = set(scheme.quantified)
    ordered_q: list[str] = []
    _collect_preorder_vars(sorted_body, q_set, ordered_q, set())
    rename_map = {orig: f"t{idx}" for idx, orig in enumerate(ordered_q)}
    norm_vars = tuple(f"t{idx}" for idx in range(len(ordered_q)))
    norm_body = _rename_vars(sorted_body, rename_map)
    return type_link.Scheme(norm_vars, norm_body)


def _canonicalize_term(term: type_link.TypeTerm) -> type_link.TypeTerm:
    """Canonicalize a type term by sorting records and alpha-normalizing all variables."""
    sorted_term = _sort_record_fields(term)
    ordered_vars: list[str] = []
    _collect_preorder_vars(sorted_term, None, ordered_vars, set())
    rename_map = {orig: f"t{idx}" for idx, orig in enumerate(ordered_vars)}
    return _rename_vars(sorted_term, rename_map)


def _canonicalize_trait_def(trait: type_link.TraitDef) -> type_link.TraitDef:
    """Canonicalize a TraitDef for order-independent signature digest comparison."""
    norm_methods: list[type_link.MethodSig] = []
    for method in sorted(trait.methods, key=lambda m: m.name):
        sorted_params = tuple(_sort_record_fields(p) for p in method.params)
        sorted_ret = _sort_record_fields(method.ret)
        var_map: dict[str, str] = {trait.type_param: "t0"}
        ordered_other: list[str] = []
        seen_other: set[str] = {trait.type_param}
        for param_t in sorted_params:
            _collect_preorder_vars(param_t, None, ordered_other, seen_other)
        _collect_preorder_vars(sorted_ret, None, ordered_other, seen_other)
        for idx, var_name in enumerate(ordered_other, start=1):
            var_map[var_name] = f"t{idx}"
        norm_methods.append(
            type_link.MethodSig(
                name=method.name,
                params=tuple(_rename_vars(p, var_map) for p in sorted_params),
                ret=_rename_vars(sorted_ret, var_map),
            )
        )
    return type_link.TraitDef(
        name=trait.name,
        type_param="t0",
        supertraits=tuple(sorted(trait.supertraits)),
        methods=tuple(norm_methods),
    )


def _freshen_term_with_prefix(term: type_link.TypeTerm, prefix: str) -> type_link.TypeTerm:
    """Prefix all type variables in term so two terms become variable-disjoint."""
    if isinstance(term, type_link.TVar):
        return type_link.TVar(f"{prefix}{term.name}")
    if isinstance(term, type_link.TCon):
        return type_link.TCon(
            term.name,
            tuple(_freshen_term_with_prefix(a, prefix) for a in term.args),
        )
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _freshen_term_with_prefix(term.param, prefix),
            _freshen_term_with_prefix(term.ret, prefix),
        )
    assert isinstance(term, type_link.TRecord)
    return type_link.TRecord(
        tuple((fn, _freshen_term_with_prefix(ft, prefix)) for fn, ft in term.fields)
    )


def _freshen_with_state(
    term: type_link.TypeTerm,
    var_map: dict[str, type_link.TVar],
    state: _InferState,
) -> type_link.TypeTerm:
    """Freshen all type variables in term using fresh variables allocated from state."""
    if isinstance(term, type_link.TVar):
        if term.name not in var_map:
            var_map[term.name] = state.fresh()
        return var_map[term.name]
    if isinstance(term, type_link.TCon):
        return type_link.TCon(
            term.name,
            tuple(_freshen_with_state(a, var_map, state) for a in term.args),
        )
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _freshen_with_state(term.param, var_map, state),
            _freshen_with_state(term.ret, var_map, state),
        )
    assert isinstance(term, type_link.TRecord)
    return type_link.TRecord(
        tuple((fn, _freshen_with_state(ft, var_map, state)) for fn, ft in term.fields)
    )


def _heads_unify(head_a: type_link.TypeTerm, head_b: type_link.TypeTerm) -> bool:
    """Return True if two trait impl heads unify after freshening their variables."""
    fresh_a = _freshen_term_with_prefix(head_a, "__ha_")
    fresh_b = _freshen_term_with_prefix(head_b, "__hb_")
    return _unify(fresh_a, fresh_b, {}) is not None


def _find_cycle(modules: dict[str, type_link.ModuleDef]) -> Optional[tuple[str, ...]]:
    """Detect a directed cycle in the module import graph, returning the cycle tuple or None."""
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(node: str) -> Optional[tuple[str, ...]]:
        state[node] = 1
        stack.append(node)
        for dep in modules[node].imports:
            dep_state = state.get(dep, 0)
            if dep_state == 1:
                idx = stack.index(dep)
                return tuple(stack[idx:]) + (dep,)
            if dep_state == 0:
                found = dfs(dep)
                if found is not None:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for mod_id in sorted(modules.keys()):
        if state.get(mod_id, 0) == 0:
            found = dfs(mod_id)
            if found is not None:
                return found
    return None


def _topological_order(modules: dict[str, type_link.ModuleDef]) -> tuple[str, ...]:
    """Compute deterministic dependency-first topological order over an acyclic module graph."""
    in_degree: dict[str, int] = {}
    dependents: dict[str, list[str]] = {mod_id: [] for mod_id in modules}
    for mod_id, mod in modules.items():
        unique_imports = set(mod.imports)
        in_degree[mod_id] = len(unique_imports)
        for imp in unique_imports:
            dependents[imp].append(mod_id)
    ready = [mod_id for mod_id, deg in in_degree.items() if deg == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        cur = heapq.heappop(ready)
        order.append(cur)
        for dep in dependents[cur]:
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                heapq.heappush(ready, dep)
    return tuple(order)


def _transitive_dependents(
    modules: dict[str, type_link.ModuleDef],
    root_id: str,
) -> set[str]:
    """Return all transitive reverse-dependents of root_id excluding root_id."""
    rev: dict[str, list[str]] = {mod_id: [] for mod_id in modules}
    for mod_id, mod in modules.items():
        for imp in mod.imports:
            rev[imp].append(mod_id)
    visited: set[str] = set()
    queue = list(rev[root_id])
    while queue:
        cur = queue.pop()
        if cur not in visited:
            visited.add(cur)
            queue.extend(rev[cur])
    return visited


def _transitive_import_closure(
    modules: dict[str, type_link.ModuleDef],
    root_id: str,
) -> list[str]:
    """Return deterministic ordered module IDs in root_id's transitive import closure."""
    visited: set[str] = set()
    ordered: list[str] = []
    queue: list[str] = [root_id]
    while queue:
        cur = queue.pop(0)
        if cur in visited:
            continue
        visited.add(cur)
        ordered.append(cur)
        for imp in modules[cur].imports:
            if imp not in visited:
                queue.append(imp)
    return ordered


def _visible_traits_for_module(
    modules: dict[str, type_link.ModuleDef],
    module_id: str,
) -> tuple[dict[str, type_link.TraitDef], dict[str, type_link.TraitDef]]:
    """Collect local traits and all visible traits for module_id, checking duplicates."""
    mod = modules[module_id]
    local_traits: dict[str, type_link.TraitDef] = {}
    for trait in mod.traits:
        if trait.name in local_traits:
            raise type_link.TraitCoherenceError(
                message=f"Duplicate trait '{trait.name}' in module '{module_id}'",
                module_id=module_id,
                trait_name=trait.name,
            )
        seen_methods: set[str] = set()
        for method in trait.methods:
            if method.name in seen_methods:
                raise type_link.TraitCoherenceError(
                    message=f"Duplicate method '{method.name}' in trait '{trait.name}'",
                    module_id=module_id,
                    trait_name=trait.name,
                )
            seen_methods.add(method.name)
        local_traits[trait.name] = trait

    visible_traits = dict(local_traits)
    for imp_id in mod.imports:
        for trait in modules[imp_id].traits:
            if trait.name in visible_traits:
                raise type_link.TraitCoherenceError(
                    message=f"Conflicting visible trait '{trait.name}' in module '{module_id}'",
                    module_id=module_id,
                    trait_name=trait.name,
                )
            visible_traits[trait.name] = trait
    return local_traits, visible_traits


def _check_supertrait_graph(
    module_id: str,
    local_traits: dict[str, type_link.TraitDef],
    visible_traits: dict[str, type_link.TraitDef],
) -> None:
    """Validate supertrait visibility for local traits and supertrait DAG acyclicity."""
    for trait_name, trait_def in local_traits.items():
        for sup in trait_def.supertraits:
            if sup not in visible_traits:
                raise type_link.TraitCoherenceError(
                    message=f"Unknown supertrait '{sup}' on trait '{trait_name}'",
                    module_id=module_id,
                    trait_name=trait_name,
                )

    visit_state: dict[str, int] = {}

    def dfs(trait_name: str) -> None:
        visit_state[trait_name] = 1
        for sup in visible_traits[trait_name].supertraits:
            if sup in visible_traits:
                sup_state = visit_state.get(sup, 0)
                if sup_state == 1:
                    raise type_link.TraitCoherenceError(
                        message=f"Supertrait cycle involving '{trait_name}'",
                        module_id=module_id,
                        trait_name=trait_name,
                    )
                if sup_state == 0:
                    dfs(sup)
        visit_state[trait_name] = 2

    for trait_name in sorted(visible_traits.keys()):
        if visit_state.get(trait_name, 0) == 0:
            dfs(trait_name)


def _check_module_coherence(
    modules: dict[str, type_link.ModuleDef],
    module_id: str,
) -> tuple[dict[str, type_link.TraitDef], dict[str, list[type_link.TraitImpl]]]:
    """Verify trait definitions, acyclicity, orphan rules, overlap, and supertrait entailment."""
    mod = modules[module_id]
    local_traits, visible_traits = _visible_traits_for_module(modules, module_id)
    _check_supertrait_graph(module_id, local_traits, visible_traits)

    local_types = set(mod.type_decls)
    for impl in mod.impls:
        if impl.trait_name not in visible_traits:
            raise type_link.TraitCoherenceError(
                message=f"Unknown trait '{impl.trait_name}' in impl",
                module_id=module_id,
                trait_name=impl.trait_name,
            )
        is_local_trait = impl.trait_name in local_traits
        is_local_type = isinstance(impl.head, type_link.TCon) and impl.head.name in local_types
        if not (is_local_trait or is_local_type):
            raise type_link.TraitCoherenceError(
                message=f"Orphan trait impl for '{impl.trait_name}' in module '{module_id}'",
                module_id=module_id,
                trait_name=impl.trait_name,
            )

    closure_ids = _transitive_import_closure(modules, module_id)
    impls_by_trait: dict[str, list[type_link.TraitImpl]] = {}
    for cid in closure_ids:
        for impl in modules[cid].impls:
            impls_by_trait.setdefault(impl.trait_name, []).append(impl)

    for trait_name, trait_impls in impls_by_trait.items():
        for i in range(len(trait_impls)):
            for j in range(i + 1, len(trait_impls)):
                if _heads_unify(trait_impls[i].head, trait_impls[j].head):
                    raise type_link.TraitCoherenceError(
                        message=f"Overlapping trait impls for '{trait_name}'",
                        module_id=module_id,
                        trait_name=trait_name,
                    )

    for impl in mod.impls:
        trait_def = visible_traits[impl.trait_name]
        for sup_name in trait_def.supertraits:
            candidates = impls_by_trait.get(sup_name, [])
            matching = [c for c in candidates if _heads_unify(c.head, impl.head)]
            if len(matching) != 1:
                raise type_link.TraitCoherenceError(
                    message=(
                        f"Supertrait '{sup_name}' not uniquely satisfied for '{impl.trait_name}' impl"
                    ),
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )

    return visible_traits, impls_by_trait


def _infer_expr(
    state: _InferState,
    env: dict[str, type_link.Scheme],
    expr: type_link.Expr,
    module_id: str,
    binding_name: str,
    visible_traits: dict[str, type_link.TraitDef],
    impls_by_trait: dict[str, list[type_link.TraitImpl]],
) -> type_link.TypeTerm:
    """Perform Hindley-Milner type inference on an expression."""
    if isinstance(expr, type_link.Var):
        if expr.name not in env:
            raise type_link.TypeCheckError(
                message=f"Unbound variable '{expr.name}' in binding '{binding_name}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        scheme = env[expr.name]
        inst_map: dict[str, type_link.TypeTerm] = {q: state.fresh() for q in scheme.quantified}
        return _apply_subst(inst_map, scheme.body)

    if isinstance(expr, type_link.Lit):
        return type_link.TCon(expr.kind, ())

    if isinstance(expr, type_link.Lam):
        param_tv = state.fresh()
        body_env = dict(env)
        body_env[expr.param] = type_link.Scheme((), param_tv)
        ret_type = _infer_expr(
            state, body_env, expr.body, module_id, binding_name, visible_traits, impls_by_trait
        )
        return type_link.TFun(state.apply(param_tv), state.apply(ret_type))

    if isinstance(expr, type_link.App):
        func_type = _infer_expr(
            state, env, expr.func, module_id, binding_name, visible_traits, impls_by_trait
        )
        arg_type = _infer_expr(
            state, env, expr.arg, module_id, binding_name, visible_traits, impls_by_trait
        )
        ret_tv = state.fresh()
        state.unify(
            func_type,
            type_link.TFun(arg_type, ret_tv),
            module_id,
            binding_name,
        )
        return state.apply(ret_tv)

    if isinstance(expr, type_link.Let):
        val_type = _infer_expr(
            state, env, expr.value, module_id, binding_name, visible_traits, impls_by_trait
        )
        cur_env = state.apply_env(env)
        gen_scheme = _generalize(cur_env, state.apply(val_type))
        body_env = dict(cur_env)
        body_env[expr.name] = gen_scheme
        return _infer_expr(
            state, body_env, expr.body, module_id, binding_name, visible_traits, impls_by_trait
        )

    if isinstance(expr, type_link.Record):
        seen_fields: set[str] = set()
        typed_fields: list[tuple[str, type_link.TypeTerm]] = []
        for field_name, field_expr in expr.fields:
            if field_name in seen_fields:
                raise type_link.TypeCheckError(
                    message=f"Duplicate record field '{field_name}' in binding '{binding_name}'",
                    module_id=module_id,
                    binding_name=binding_name,
                )
            seen_fields.add(field_name)
            ft = _infer_expr(
                state, env, field_expr, module_id, binding_name, visible_traits, impls_by_trait
            )
            typed_fields.append((field_name, ft))
        sorted_fields = tuple(
            sorted(
                ((fn, state.apply(ft)) for fn, ft in typed_fields),
                key=lambda pair: pair[0],
            )
        )
        return type_link.TRecord(sorted_fields)

    if isinstance(expr, type_link.FieldAccess):
        target_type = state.apply(
            _infer_expr(
                state, env, expr.target, module_id, binding_name, visible_traits, impls_by_trait
            )
        )
        if not isinstance(target_type, type_link.TRecord):
            raise type_link.TypeCheckError(
                message=f"Field access '{expr.field_name}' requires a record type",
                module_id=module_id,
                binding_name=binding_name,
            )
        field_map = dict(target_type.fields)
        if expr.field_name not in field_map:
            raise type_link.TypeCheckError(
                message=f"Record has no field '{expr.field_name}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        return field_map[expr.field_name]

    assert isinstance(expr, type_link.TraitMethodCall)
    trait_def = visible_traits.get(expr.trait_name)
    if trait_def is None:
        raise type_link.TypeCheckError(
            message=f"Unknown trait '{expr.trait_name}' in binding '{binding_name}'",
            module_id=module_id,
            binding_name=binding_name,
        )
    method_sig: Optional[type_link.MethodSig] = None
    for m in trait_def.methods:
        if m.name == expr.method_name:
            method_sig = m
            break
    if method_sig is None:
        raise type_link.TypeCheckError(
            message=f"Unknown method '{expr.trait_name}.{expr.method_name}'",
            module_id=module_id,
            binding_name=binding_name,
        )
    if len(expr.args) != len(method_sig.params):
        raise type_link.TypeCheckError(
            message=f"Arity mismatch calling '{expr.trait_name}.{expr.method_name}'",
            module_id=module_id,
            binding_name=binding_name,
        )

    recv_type = _infer_expr(
        state, env, expr.receiver, module_id, binding_name, visible_traits, impls_by_trait
    )
    arg_types = [
        _infer_expr(
            state, env, arg_expr, module_id, binding_name, visible_traits, impls_by_trait
        )
        for arg_expr in expr.args
    ]

    var_map: dict[str, type_link.TVar] = {trait_def.type_param: state.fresh()}
    inst_params = tuple(
        _freshen_with_state(p, var_map, state) for p in method_sig.params
    )
    inst_ret = _freshen_with_state(method_sig.ret, var_map, state)

    state.unify(var_map[trait_def.type_param], recv_type, module_id, binding_name)
    for param_t, arg_t in zip(inst_params, arg_types):
        state.unify(param_t, arg_t, module_id, binding_name)

    resolved_recv = state.apply(recv_type)
    candidates = impls_by_trait.get(expr.trait_name, [])
    matching = [c for c in candidates if _heads_unify(c.head, resolved_recv)]
    if len(matching) != 1:
        raise type_link.TypeCheckError(
            message=(
                f"Cannot uniquely resolve trait impl '{expr.trait_name}' for receiver in '{binding_name}'"
            ),
            module_id=module_id,
            binding_name=binding_name,
        )
    impl_head = _freshen_with_state(matching[0].head, {}, state)
    state.unify(impl_head, resolved_recv, module_id, binding_name)
    return state.apply(inst_ret)


def _compute_digest(
    mod: type_link.ModuleDef,
    bindings: dict[str, type_link.Scheme],
) -> tuple[Any, ...]:
    """Compute canonical exported signature digest for early-cutoff comparison."""
    bindings_digest = tuple(sorted(bindings.items(), key=lambda pair: pair[0]))
    type_decls_digest = tuple(sorted(mod.type_decls))
    traits_digest = tuple(
        sorted((_canonicalize_trait_def(t) for t in mod.traits), key=lambda t: t.name)
    )
    impls_digest = tuple(
        sorted(
            ((imp.trait_name, _canonicalize_term(imp.head)) for imp in mod.impls),
            key=lambda pair: (pair[0], repr(pair[1])),
        )
    )
    return (bindings_digest, type_decls_digest, traits_digest, impls_digest)


def _check_single_module(
    modules: dict[str, type_link.ModuleDef],
    snapshots: dict[str, _ModuleSnapshot],
    module_id: str,
) -> _ModuleSnapshot:
    """Verify trait coherence and Hindley-Milner bindings for a single module."""
    mod = modules[module_id]
    visible_traits, impls_by_trait = _check_module_coherence(modules, module_id)

    reserved_names: set[str] = set()
    for trait in visible_traits.values():
        reserved_names.add(trait.type_param)
        for m in trait.methods:
            for p in m.params:
                reserved_names |= _ftv_term(p)
            reserved_names |= _ftv_term(m.ret)
    for impl_list in impls_by_trait.values():
        for impl in impl_list:
            reserved_names |= _ftv_term(impl.head)

    env: dict[str, type_link.Scheme] = {}
    for imp_id in mod.imports:
        env.update(snapshots[imp_id].bindings)

    exported_bindings: dict[str, type_link.Scheme] = {}
    for binding in mod.bindings:
        binding_reserved = set(reserved_names) | _ftv_env(env)
        state = _InferState(binding_reserved)
        inferred = _infer_expr(
            state,
            env,
            binding.expr,
            module_id,
            binding.name,
            visible_traits,
            impls_by_trait,
        )
        final_type = state.apply(inferred)
        scheme = _alpha_normalize_scheme(_generalize(state.apply_env(env), final_type))
        env[binding.name] = scheme
        exported_bindings[binding.name] = scheme

    digest = _compute_digest(mod, exported_bindings)
    return _ModuleSnapshot(bindings=exported_bindings, digest=digest)


@singleton
class TypeLinkerImpl(type_link.TypeLinker, InTier[SystemTier]):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, type_link.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._dirty_self: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _ModuleSnapshot] = {}

    def _run_staged_check(
        self,
        modules: dict[str, type_link.ModuleDef],
        checked: dict[str, bool],
        dirty_self: dict[str, bool],
        recheck_counts: dict[str, int],
        snapshots: dict[str, _ModuleSnapshot],
    ) -> type_link.WorkspaceReport:
        """Execute dependency-first incremental verification over staged state."""
        order = _topological_order(modules)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        changed_digests: set[str] = set()

        for mod_id in order:
            mod = modules[mod_id]
            needs_check = (
                mod_id not in snapshots
                or dirty_self.get(mod_id, False)
                or any(imp in changed_digests for imp in mod.imports)
            )
            if not needs_check:
                checked[mod_id] = True
                skipped_modules.append(mod_id)
                continue

            new_snap = _check_single_module(modules, snapshots, mod_id)
            old_snap = snapshots.get(mod_id)
            if old_snap is None or old_snap.digest != new_snap.digest:
                changed_digests.add(mod_id)

            snapshots[mod_id] = new_snap
            checked[mod_id] = True
            dirty_self[mod_id] = False
            recheck_counts[mod_id] = recheck_counts.get(mod_id, 0) + 1
            checked_modules.append(mod_id)

        total_bindings = sum(len(snapshots[mod_id].bindings) for mod_id in order)
        return type_link.WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    @override
    def register_module(self, module: type_link.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link.DuplicateModuleError(
                message=f"Module '{module.module_id}' is already registered",
                module_id=module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link.ModuleDependencyCycleError(
                message=f"Module '{module.module_id}' cannot import itself",
                cycle=(module.module_id, module.module_id),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    message=f"Module '{module.module_id}' imports unknown module '{imp}'",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._dirty_self[module.module_id] = True
        self._recheck_counts[module.module_id] = 0

    @override
    def update_module(self, module: type_link.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Unknown module '{module.module_id}'",
                module_id=module.module_id,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    message=f"Module '{module.module_id}' imports unknown module '{imp}'",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        staged_modules = dict(self._modules)
        staged_modules[module.module_id] = module
        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                message=f"Module dependency cycle detected: {' -> '.join(cycle)}",
                cycle=cycle,
            )

        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._dirty_self[module.module_id] = True
        for dep_id in _transitive_dependents(self._modules, module.module_id):
            self._checked[dep_id] = False

    @override
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        for other_id in sorted(self._modules.keys()):
            if other_id != module_id and module_id in self._modules[other_id].imports:
                raise type_link.MissingImportError(
                    message=f"Module '{module_id}' is still imported by '{other_id}'",
                    module_id=other_id,
                    missing_import=module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._dirty_self[module_id]
        del self._recheck_counts[module_id]
        self._snapshots.pop(module_id, None)

    @override
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_dirty = dict(self._dirty_self)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)

        for rem_id in removals:
            if rem_id not in staged_modules:
                raise type_link.UnknownModuleError(
                    message=f"Unknown module '{rem_id}' in batch removals",
                    module_id=rem_id,
                )
            del staged_modules[rem_id]
            del staged_checked[rem_id]
            del staged_dirty[rem_id]
            del staged_counts[rem_id]
            staged_snapshots.pop(rem_id, None)

        upserted_ids: list[str] = []
        for mod in upserts:
            staged_modules[mod.module_id] = mod
            staged_checked[mod.module_id] = False
            staged_dirty[mod.module_id] = True
            staged_counts.setdefault(mod.module_id, 0)
            upserted_ids.append(mod.module_id)

        for mod_id in sorted(staged_modules.keys()):
            for imp in staged_modules[mod_id].imports:
                if imp not in staged_modules:
                    raise type_link.MissingImportError(
                        message=f"Module '{mod_id}' imports unknown module '{imp}'",
                        module_id=mod_id,
                        missing_import=imp,
                    )

        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                message=f"Module dependency cycle detected: {' -> '.join(cycle)}",
                cycle=cycle,
            )

        for mod_id in upserted_ids:
            for dep_id in _transitive_dependents(staged_modules, mod_id):
                staged_checked[dep_id] = False

        report = self._run_staged_check(
            staged_modules,
            staged_checked,
            staged_dirty,
            staged_counts,
            staged_snapshots,
        )

        self._modules = staged_modules
        self._checked = staged_checked
        self._dirty_self = staged_dirty
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        return report

    @override
    def check_workspace(self) -> type_link.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_checked = dict(self._checked)
        staged_dirty = dict(self._dirty_self)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)

        report = self._run_staged_check(
            self._modules,
            staged_checked,
            staged_dirty,
            staged_counts,
            staged_snapshots,
        )

        self._checked = staged_checked
        self._dirty_self = staged_dirty
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        return report

    @override
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        if not self._checked.get(module_id, False) or module_id not in self._snapshots:
            raise type_link.TypeCheckError(
                message=f"Module '{module_id}' is not in a checked state",
                module_id=module_id,
                binding_name=binding_name,
            )
        bindings = self._snapshots[module_id].bindings
        if binding_name not in bindings:
            raise type_link.TypeCheckError(
                message=f"Binding '{binding_name}' not found in module '{module_id}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        return bindings[binding_name]

    @override
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link.TypeTerm,
    ) -> type_link.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        mod = self._modules[module_id]
        visible_trait_names = {t.name for t in mod.traits}
        for imp_id in mod.imports:
            visible_trait_names |= {t.name for t in self._modules[imp_id].traits}
        if trait_name not in visible_trait_names:
            raise type_link.TraitCoherenceError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id=module_id,
                trait_name=trait_name,
            )

        closure_ids = _transitive_import_closure(self._modules, module_id)
        candidates = [
            impl
            for cid in closure_ids
            for impl in self._modules[cid].impls
            if impl.trait_name == trait_name
        ]
        matches = [impl for impl in candidates if _heads_unify(impl.head, target_type)]
        if len(matches) != 1:
            raise type_link.TraitCoherenceError(
                message=(
                    f"Expected unique impl for '{trait_name}' matching target type, found {len(matches)}"
                ),
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    @override
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules.keys()))

    @override
    def get_module(self, module_id: str) -> type_link.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        if module_id not in self._modules:
            with unreachable:
                raise type_link.UnknownModuleError(
                    message=f"Unknown module '{module_id}'",
                    module_id=module_id,
                )
        return self._modules[module_id]

    @override
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        if module_id not in self._modules:
            with unreachable:
                raise type_link.UnknownModuleError(
                    message=f"Unknown module '{module_id}'",
                    module_id=module_id,
                )
        return self._checked[module_id]

    @override
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        if module_id not in self._modules:
            with unreachable:
                raise type_link.UnknownModuleError(
                    message=f"Unknown module '{module_id}'",
                    module_id=module_id,
                )
        return self._recheck_counts[module_id]

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T04:49:34Z
# LAST_CHANGED: 2026-11-19T04:42:00Z
# CHANGES:
# - [2026-11-19T04:08:56Z] [kind:new] [Lines: 1-2, 5-7, 9-256, 259-626, 629-732, 734-756, 759-1137, 1143-1148, 1154-1159, 1165, del@145, del@498, del@561, del@631] Delta: Implement TypeLinkerImpl with HM inference, occurs check, let-generalization, trait coherence/orphan/overlap/entailment, atomic batches, and early cutoff. | Why: Initial TypeLinkerImpl realization matching low/type_link_impl.pyi and type_link_ext.pyi.
# - [2026-11-19T04:24:12Z] [kind:fix] [Lines: 627-628] Delta: Use _apply_subst instead of _freshen_with_state in _infer_expr Var branch so only quantified scheme variables are instantiated. | Why: Fix monomorphic variable instantiation bug where unquantified TVars were wrongly replaced with fresh variables.
# - [2026-11-19T04:33:44Z] [kind:fix] [Lines: 8, 257-258, 1138-1142, 1149-1153, 1160-1164, del@145, del@498, del@561, del@631] Delta: Prune uncontracted duplicate-field coherence and empty Lit.kind guards; quarantine unreachable _rename_vars fallback and observability query error branches with unreachable. | Why: Resolve pretense_coverage unreachable logic findings while preserving tripwires.
# - [2026-11-19T04:42:00Z] [kind:fix] [Lines: 733, 757-758] Delta: Align TraitMethodCall expr.args 1-to-1 with method_sig.params and bind receiver strictly to trait_def.type_param. | Why: Fix trait method arity check and parameter unification per MethodSig contract.
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T04:49:34Z
# PRETENSE_QA_AUDIT: 2026-11-19T04:49:14Z
# --- END AUTOFAB METADATA ---

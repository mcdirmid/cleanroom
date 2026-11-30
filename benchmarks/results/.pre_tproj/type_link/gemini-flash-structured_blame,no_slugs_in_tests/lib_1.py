# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261119_030510_gemini-flash_type_link
# Timestamp: 2026-11-19T03:05:10.914587+00:00
# Benchmark Task: type_link
# Model: gemini-flash (Tier 3)
# Methodology: autofab
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,268,033
#   Cached Inbound Tokens:   15,380,113
#   Outbound Tokens:         247,443
#   Total Tokens:            16,895,589
#   Financial Cost ($USD):   $4.9114
#   Wall Clock Duration:     1444.64s
#   Step Latencies (s):      []
#   Role Execution Rounds:   coverage: 3, lib: 2, qa: 5, test: 6, test_spec_qa: 6 (Total: 22)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       27
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link.py ===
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
# LAST_CLEANED: 2026-11-19T03:05:51Z
# LAST_CHANGED: 2026-11-19T03:12:02Z
# CHANGES:
# - [2026-11-19T03:12:02Z] [kind:new] [Lines: 1-2, 5-333] Delta: Implement type_link errors, AST/type dataclasses, and TypeLinker protocol | Why: Initial interface realization of low/type_link.pyi with non-frozen exception dataclasses
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""Implementation of incremental Hindley-Milner type checking, trait coherence, and linking."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
from typing import Any, Callable, Collection, Mapping, Optional, Sequence
from support.lib.framework import operation, override, singleton_type, test_only, unreachable
from support.lib.lifecycle import InTier, SystemTier, singleton
from . import type_link


@dataclass(frozen=True)
class _ModuleSnapshot:
    """Certified checked state snapshot for a module."""

    module_def: type_link.ModuleDef
    bindings: dict[str, type_link.Scheme]
    digest: tuple[Any, ...]
    impls_digest: tuple[Any, ...]


def _canonicalize_term(term: type_link.TypeTerm) -> type_link.TypeTerm:
    """Return term with all TRecord field tuples sorted by field name."""
    if isinstance(term, type_link.TVar):
        return term
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_canonicalize_term(a) for a in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(_canonicalize_term(term.param), _canonicalize_term(term.ret))
    assert isinstance(term, type_link.TRecord)
    sorted_fields = tuple(
        sorted(((k, _canonicalize_term(v)) for k, v in term.fields), key=lambda kv: kv[0])
    )
    return type_link.TRecord(sorted_fields)


def _has_duplicate_record_fields(term: type_link.TypeTerm) -> bool:
    """Return True if any TRecord inside term contains duplicate field names."""
    if isinstance(term, type_link.TVar):
        return False
    if isinstance(term, type_link.TCon):
        return any(_has_duplicate_record_fields(a) for a in term.args)
    if isinstance(term, type_link.TFun):
        return _has_duplicate_record_fields(term.param) or _has_duplicate_record_fields(term.ret)
    assert isinstance(term, type_link.TRecord)
    names = [k for k, _ in term.fields]
    if len(names) != len(set(names)):
        return True
    return any(_has_duplicate_record_fields(v) for _, v in term.fields)


def _collect_ftv_ordered(term: type_link.TypeTerm, seen: set[str], out: list[str]) -> None:
    """Collect type variable names in first-appearance pre-order over canonicalized term."""
    if isinstance(term, type_link.TVar):
        if term.name not in seen:
            seen.add(term.name)
            out.append(term.name)
        return
    if isinstance(term, type_link.TCon):
        for arg in term.args:
            _collect_ftv_ordered(arg, seen, out)
        return
    if isinstance(term, type_link.TFun):
        _collect_ftv_ordered(term.param, seen, out)
        _collect_ftv_ordered(term.ret, seen, out)
        return
    assert isinstance(term, type_link.TRecord)
    for _, field_type in sorted(term.fields, key=lambda kv: kv[0]):
        _collect_ftv_ordered(field_type, seen, out)


def _ftv_term(term: type_link.TypeTerm) -> set[str]:
    """Return the set of all type variable names in term."""
    seen: set[str] = set()
    _collect_ftv_ordered(term, seen, [])
    return seen


def _ftv_scheme(scheme: type_link.Scheme) -> set[str]:
    """Return free type variable names of a Scheme."""
    return _ftv_term(scheme.body) - set(scheme.quantified)


def _resolve_var(
    subst: Mapping[str, type_link.TypeTerm],
    term: type_link.TypeTerm,
) -> type_link.TypeTerm:
    """Follow variable bindings in subst until a non-bound term is reached."""
    while isinstance(term, type_link.TVar) and term.name in subst:
        term = subst[term.name]
    return term


def _apply_subst(
    subst: Mapping[str, type_link.TypeTerm],
    term: type_link.TypeTerm,
) -> type_link.TypeTerm:
    """Apply substitution homomorphically across term."""
    term = _resolve_var(subst, term)
    if isinstance(term, type_link.TVar):
        return term
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_apply_subst(subst, a) for a in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(_apply_subst(subst, term.param), _apply_subst(subst, term.ret))
    assert isinstance(term, type_link.TRecord)
    return type_link.TRecord(tuple((k, _apply_subst(subst, v)) for k, v in term.fields))


def _occurs_in(
    var_name: str,
    term: type_link.TypeTerm,
    subst: Mapping[str, type_link.TypeTerm],
) -> bool:
    """Return True if var_name occurs inside term after resolving subst."""
    term = _resolve_var(subst, term)
    if isinstance(term, type_link.TVar):
        return term.name == var_name
    if isinstance(term, type_link.TCon):
        return any(_occurs_in(var_name, a, subst) for a in term.args)
    if isinstance(term, type_link.TFun):
        return _occurs_in(var_name, term.param, subst) or _occurs_in(var_name, term.ret, subst)
    assert isinstance(term, type_link.TRecord)
    return any(_occurs_in(var_name, ft, subst) for _, ft in term.fields)


def _unify(
    subst: dict[str, type_link.TypeTerm],
    t1: type_link.TypeTerm,
    t2: type_link.TypeTerm,
) -> bool:
    """Unify t1 and t2 under subst with occurs check, mutating subst on success."""
    t1 = _resolve_var(subst, t1)
    t2 = _resolve_var(subst, t2)
    if isinstance(t1, type_link.TVar):
        if isinstance(t2, type_link.TVar) and t1.name == t2.name:
            return True
        if _occurs_in(t1.name, t2, subst):
            return False
        subst[t1.name] = t2
        return True
    if isinstance(t2, type_link.TVar):
        if _occurs_in(t2.name, t1, subst):
            return False
        subst[t2.name] = t1
        return True
    if isinstance(t1, type_link.TCon) and isinstance(t2, type_link.TCon):
        if t1.name != t2.name or len(t1.args) != len(t2.args):
            return False
        return all(_unify(subst, a, b) for a, b in zip(t1.args, t2.args))
    if isinstance(t1, type_link.TFun) and isinstance(t2, type_link.TFun):
        return _unify(subst, t1.param, t2.param) and _unify(subst, t1.ret, t2.ret)
    if isinstance(t1, type_link.TRecord) and isinstance(t2, type_link.TRecord):
        names1 = [k for k, _ in t1.fields]
        names2 = [k for k, _ in t2.fields]
        if len(names1) != len(set(names1)) or len(names2) != len(set(names2)):
            return False
        map1 = dict(t1.fields)
        map2 = dict(t2.fields)
        if set(map1.keys()) != set(map2.keys()):
            return False
        for fname in sorted(map1.keys()):
            if not _unify(subst, map1[fname], map2[fname]):
                return False
        return True
    return False


def _alpha_normalize(scheme: type_link.Scheme) -> type_link.Scheme:
    """Alpha-normalize quantified variables in pre-order to t0, t1, ... and sort TRecord fields."""
    canonical_body = _canonicalize_term(scheme.body)
    quantified_set = set(scheme.quantified)
    rename: dict[str, str] = {}
    new_quantified: list[str] = []

    def rename_term(term: type_link.TypeTerm) -> type_link.TypeTerm:
        if isinstance(term, type_link.TVar):
            if term.name not in quantified_set:
                with unreachable:
                    return term
            if term.name not in rename:
                canonical = f"t{len(rename)}"
                rename[term.name] = canonical
                new_quantified.append(canonical)
            return type_link.TVar(rename[term.name])
        if isinstance(term, type_link.TCon):
            return type_link.TCon(term.name, tuple(rename_term(a) for a in term.args))
        if isinstance(term, type_link.TFun):
            return type_link.TFun(rename_term(term.param), rename_term(term.ret))
        assert isinstance(term, type_link.TRecord)
        return type_link.TRecord(tuple((k, rename_term(v)) for k, v in term.fields))

    normalized_body = rename_term(canonical_body)
    return type_link.Scheme(quantified=tuple(new_quantified), body=normalized_body)


def _freshen_term(
    term: type_link.TypeTerm,
    mapping: dict[str, type_link.TypeTerm],
    fresh_fn: Callable[[], str],
) -> type_link.TypeTerm:
    """Replace all type variables in term consistently using fresh_fn via mapping."""
    if isinstance(term, type_link.TVar):
        if term.name not in mapping:
            mapping[term.name] = type_link.TVar(fresh_fn())
        return mapping[term.name]
    if isinstance(term, type_link.TCon):
        return type_link.TCon(
            term.name, tuple(_freshen_term(a, mapping, fresh_fn) for a in term.args)
        )
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _freshen_term(term.param, mapping, fresh_fn),
            _freshen_term(term.ret, mapping, fresh_fn),
        )
    assert isinstance(term, type_link.TRecord)
    return type_link.TRecord(
        tuple((k, _freshen_term(v, mapping, fresh_fn)) for k, v in term.fields)
    )


def _term_sort_key(term: type_link.TypeTerm) -> tuple[Any, ...]:
    """Produce a total deterministic sort key for canonicalized TypeTerm instances."""
    if isinstance(term, type_link.TVar):
        return (0, term.name)
    if isinstance(term, type_link.TCon):
        return (1, term.name, tuple(_term_sort_key(a) for a in term.args))
    if isinstance(term, type_link.TFun):
        return (2, _term_sort_key(term.param), _term_sort_key(term.ret))
    assert isinstance(term, type_link.TRecord)
    return (3, tuple((k, _term_sort_key(v)) for k, v in term.fields))


def _canonicalize_trait_def(trait: type_link.TraitDef) -> tuple[Any, ...]:
    """Produce a canonical representation of TraitDef independent of alpha-renaming and ordering."""
    rename: dict[str, str] = {trait.type_param: "self"}

    def norm_type(term: type_link.TypeTerm) -> type_link.TypeTerm:
        canon = _canonicalize_term(term)

        def walk(node: type_link.TypeTerm) -> type_link.TypeTerm:
            if isinstance(node, type_link.TVar):
                if node.name not in rename:
                    rename[node.name] = f"t{len(rename)}"
                return type_link.TVar(rename[node.name])
            if isinstance(node, type_link.TCon):
                return type_link.TCon(node.name, tuple(walk(a) for a in node.args))
            if isinstance(node, type_link.TFun):
                return type_link.TFun(walk(node.param), walk(node.ret))
            assert isinstance(node, type_link.TRecord)
            return type_link.TRecord(tuple((k, walk(v)) for k, v in node.fields))

        return walk(canon)

    canonical_methods = tuple(
        sorted(
            (
                (
                    m.name,
                    tuple(norm_type(p) for p in m.params),
                    norm_type(m.ret),
                )
                for m in trait.methods
            ),
            key=lambda entry: entry[0],
        )
    )
    return (
        trait.name,
        tuple(sorted(trait.supertraits)),
        canonical_methods,
    )


def _canonicalize_impl(impl: type_link.TraitImpl) -> tuple[str, type_link.TypeTerm]:
    """Canonicalize a TraitImpl by alpha-normalizing its head type term."""
    canon_head = _canonicalize_term(impl.head)
    ftvs: list[str] = []
    _collect_ftv_ordered(canon_head, set(), ftvs)
    norm_head = _alpha_normalize(type_link.Scheme(tuple(ftvs), canon_head)).body
    return (impl.trait_name, norm_head)


def _compute_module_digest(
    module: type_link.ModuleDef,
    bindings: Mapping[str, type_link.Scheme],
) -> tuple[tuple[Any, ...], tuple[Any, ...]]:
    """Compute (full_exported_digest, impls_digest) for early-cutoff comparison."""
    binding_entries = tuple(sorted(bindings.items(), key=lambda kv: kv[0]))
    type_decl_entries = tuple(sorted(module.type_decls))
    trait_entries = tuple(sorted((_canonicalize_trait_def(t) for t in module.traits), key=lambda x: x[0]))
    impl_entries = tuple(
        sorted(
            (_canonicalize_impl(imp) for imp in module.impls),
            key=lambda entry: (entry[0], _term_sort_key(entry[1])),
        )
    )
    full_digest = (binding_entries, type_decl_entries, trait_entries, impl_entries)
    return full_digest, impl_entries


def _transitive_imports(
    modules: Mapping[str, type_link.ModuleDef],
    module_id: str,
) -> set[str]:
    """Return module_id and all transitively imported module IDs."""
    visited: set[str] = set()
    stack = [module_id]
    while stack:
        curr = stack.pop()
        if curr in visited:
            continue
        visited.add(curr)
        for imp in modules[curr].imports:
            stack.append(imp)
    return visited


def _transitive_dependents(
    modules: Mapping[str, type_link.ModuleDef],
    root_id: str,
) -> set[str]:
    """Return root_id and all modules that transitively import root_id."""
    reverse: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        for imp in mod.imports:
            reverse[imp].append(mid)
    visited: set[str] = set()
    stack = [root_id]
    while stack:
        curr = stack.pop()
        if curr in visited:
            continue
        visited.add(curr)
        for dep in reverse[curr]:
            stack.append(dep)
    return visited


def _find_cycle(modules: Mapping[str, type_link.ModuleDef]) -> Optional[tuple[str, ...]]:
    """Return an ordered cycle tuple if the module import graph contains a cycle."""
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(node: str) -> Optional[tuple[str, ...]]:
        state[node] = 1
        stack.append(node)
        for imp in modules[node].imports:
            imp_state = state.get(imp, 0)
            if imp_state == 1:
                idx = stack.index(imp)
                return tuple(stack[idx:]) + (imp,)
            if imp_state == 0:
                found = dfs(imp)
                if found is not None:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for mid in sorted(modules.keys()):
        if state.get(mid, 0) == 0:
            found = dfs(mid)
            if found is not None:
                return found
    return None


def _topological_order(modules: Mapping[str, type_link.ModuleDef]) -> list[str]:
    """Return dependency-first topological order with deterministic lexicographical tie-breaking."""
    in_degree: dict[str, int] = {}
    dependents: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        unique_imports = set(mod.imports)
        in_degree[mid] = len(unique_imports)
        for imp in unique_imports:
            dependents[imp].append(mid)
    heap = [mid for mid, deg in in_degree.items() if deg == 0]
    heapq.heapify(heap)
    order: list[str] = []
    while heap:
        curr = heapq.heappop(heap)
        order.append(curr)
        for dep in dependents[curr]:
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                heapq.heappush(heap, dep)
    return order


@singleton
@singleton_type
class TypeLinkerImpl(type_link.TypeLinker, InTier[SystemTier]):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, type_link.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _ModuleSnapshot] = {}
        self._directly_dirty: set[str] = set()

    @override
    @operation
    def register_module(self, module: type_link.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link.DuplicateModuleError(
                message=f"Module '{module.module_id}' is already registered.",
                module_id=module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link.ModuleDependencyCycleError(
                message=f"Module '{module.module_id}' cannot import itself.",
                cycle=(module.module_id, module.module_id),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    message=f"Module '{module.module_id}' references unregistered import '{imp}'.",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._recheck_counts[module.module_id] = 0

    @override
    @operation
    def update_module(self, module: type_link.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Unknown module '{module.module_id}'.",
                module_id=module.module_id,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    message=f"Module '{module.module_id}' references unregistered import '{imp}'.",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        staged_modules = dict(self._modules)
        staged_modules[module.module_id] = module
        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                message=f"Updating '{module.module_id}' introduces a dependency cycle.",
                cycle=cycle,
            )
        self._modules[module.module_id] = module
        self._directly_dirty.add(module.module_id)
        for dep_id in _transitive_dependents(self._modules, module.module_id):
            self._checked[dep_id] = False

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Unknown module '{module_id}'.",
                module_id=module_id,
            )
        for other_id in sorted(self._modules.keys()):
            if other_id != module_id and module_id in self._modules[other_id].imports:
                raise type_link.MissingImportError(
                    message=f"Cannot remove '{module_id}' while imported by '{other_id}'.",
                    module_id=other_id,
                    missing_import=module_id,
                )
        del self._modules[module_id]
        self._checked.pop(module_id, None)
        self._recheck_counts.pop(module_id, None)
        self._snapshots.pop(module_id, None)
        self._directly_dirty.discard(module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_dirty = set(self._directly_dirty)

        for rem_id in removals:
            if rem_id not in staged_modules:
                raise type_link.UnknownModuleError(
                    message=f"Unknown module '{rem_id}' in batch removals.",
                    module_id=rem_id,
                )
            del staged_modules[rem_id]
            staged_checked.pop(rem_id, None)
            staged_counts.pop(rem_id, None)
            staged_snapshots.pop(rem_id, None)
            staged_dirty.discard(rem_id)

        upserted_ids: list[str] = []
        for mod in upserts:
            if mod.module_id not in staged_modules:
                staged_counts[mod.module_id] = 0
            staged_modules[mod.module_id] = mod
            staged_checked[mod.module_id] = False
            staged_dirty.add(mod.module_id)
            upserted_ids.append(mod.module_id)

        for mid in sorted(staged_modules.keys()):
            for imp in staged_modules[mid].imports:
                if imp not in staged_modules:
                    raise type_link.MissingImportError(
                        message=f"Module '{mid}' references missing or removed import '{imp}'.",
                        module_id=mid,
                        missing_import=imp,
                    )

        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                message="Batch update introduces a module dependency cycle.",
                cycle=cycle,
            )

        for uid in upserted_ids:
            for dep_id in _transitive_dependents(staged_modules, uid):
                staged_checked[dep_id] = False

        report = self._run_check(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_dirty,
        )
        self._modules = staged_modules
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._directly_dirty = staged_dirty
        return report

    @override
    @operation
    def check_workspace(self) -> type_link.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_dirty = set(self._directly_dirty)

        report = self._run_check(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_dirty,
        )
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._directly_dirty = staged_dirty
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Unknown module '{module_id}'.",
                module_id=module_id,
            )
        if not self._checked.get(module_id, False) or module_id not in self._snapshots:
            raise type_link.TypeCheckError(
                message=f"Module '{module_id}' is not in a checked state.",
                module_id=module_id,
                binding_name=binding_name,
            )
        bindings = self._snapshots[module_id].bindings
        if binding_name not in bindings:
            raise type_link.TypeCheckError(
                message=f"Binding '{binding_name}' not found in module '{module_id}'.",
                module_id=module_id,
                binding_name=binding_name,
            )
        return bindings[binding_name]

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link.TypeTerm,
    ) -> type_link.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Unknown module '{module_id}'.",
                module_id=module_id,
            )
        visible_traits = self._collect_visible_traits_unvalidated(self._modules, module_id)
        if trait_name not in visible_traits:
            raise type_link.TraitCoherenceError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'.",
                module_id=module_id,
                trait_name=trait_name,
            )
        matches = self._matching_impls_in_closure(
            self._modules, module_id, trait_name, target_type
        )
        if len(matches) != 1:
            raise type_link.TraitCoherenceError(
                message=f"Expected unique implementation for trait '{trait_name}' in '{module_id}', found {len(matches)}.",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    @test_only
    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules.keys()))

    @test_only
    @override
    @operation
    def get_module(self, module_id: str) -> type_link.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    @test_only
    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked.get(module_id, False)

    @test_only
    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts.get(module_id, 0)

    def _collect_visible_traits_unvalidated(
        self,
        modules: Mapping[str, type_link.ModuleDef],
        module_id: str,
    ) -> dict[str, type_link.TraitDef]:
        """Collect traits declared in module_id and its direct imports."""
        visible: dict[str, type_link.TraitDef] = {}
        for imp_id in modules[module_id].imports:
            for trait in modules[imp_id].traits:
                visible[trait.name] = trait
        for trait in modules[module_id].traits:
            visible[trait.name] = trait
        return visible

    def _matching_impls_in_closure(
        self,
        modules: Mapping[str, type_link.ModuleDef],
        module_id: str,
        trait_name: str,
        target_type: type_link.TypeTerm,
    ) -> list[type_link.TraitImpl]:
        """Return all TraitImpls for trait_name in module_id's transitive closure unifying with target_type."""
        closure_ids = sorted(_transitive_imports(modules, module_id))
        matches: list[type_link.TraitImpl] = []
        counter = 0

        def fresh_head_var() -> str:
            nonlocal counter
            counter += 1
            return f"__impl_{counter}"

        for cid in closure_ids:
            for impl in modules[cid].impls:
                if impl.trait_name != trait_name:
                    continue
                head_map: dict[str, type_link.TypeTerm] = {}
                freshened_head = _freshen_term(impl.head, head_map, fresh_head_var)
                probe_subst: dict[str, type_link.TypeTerm] = {}
                if _unify(probe_subst, freshened_head, target_type):
                    matches.append(impl)
        return matches

    def _run_check(
        self,
        modules: Mapping[str, type_link.ModuleDef],
        checked: dict[str, bool],
        counts: dict[str, int],
        snapshots: dict[str, _ModuleSnapshot],
        directly_dirty: set[str],
    ) -> type_link.WorkspaceReport:
        """Verify all unchecked modules in dependency-first topological order with early cutoff."""
        order = _topological_order(modules)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        digest_changed: dict[str, bool] = {}
        impls_changed: dict[str, bool] = {}

        for mid in order:
            mod = modules[mid]
            if checked.get(mid, False):
                skipped_modules.append(mid)
                digest_changed[mid] = False
                impls_changed[mid] = False
                continue

            prior = snapshots.get(mid)
            can_skip = (
                mid not in directly_dirty
                and prior is not None
                and prior.module_def == mod
                and all(not digest_changed.get(imp, True) for imp in mod.imports)
                and all(
                    not impls_changed.get(tid, True)
                    for tid in _transitive_imports(modules, mid)
                    if tid != mid
                )
            )
            if can_skip:
                checked[mid] = True
                skipped_modules.append(mid)
                digest_changed[mid] = False
                impls_changed[mid] = False
                continue

            new_bindings = self._check_single_module(mid, modules, snapshots)
            new_digest, new_impls_digest = _compute_module_digest(mod, new_bindings)
            digest_changed[mid] = prior is None or prior.digest != new_digest
            impls_changed[mid] = prior is None or prior.impls_digest != new_impls_digest
            snapshots[mid] = _ModuleSnapshot(
                module_def=mod,
                bindings=new_bindings,
                digest=new_digest,
                impls_digest=new_impls_digest,
            )
            checked[mid] = True
            directly_dirty.discard(mid)
            counts[mid] = counts.get(mid, 0) + 1
            checked_modules.append(mid)

        total_bindings = sum(len(snapshots[mid].bindings) for mid in order)
        return type_link.WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    def _check_single_module(
        self,
        module_id: str,
        modules: Mapping[str, type_link.ModuleDef],
        snapshots: Mapping[str, _ModuleSnapshot],
    ) -> dict[str, type_link.Scheme]:
        """Validate trait coherence and perform Hindley-Milner type inference for module_id."""
        mod = modules[module_id]
        visible_traits = self._validate_traits_and_impls(module_id, mod, modules)

        closure_ids = sorted(_transitive_imports(modules, module_id))
        impls_by_trait: dict[str, list[type_link.TraitImpl]] = {}
        for cid in closure_ids:
            for impl in modules[cid].impls:
                impls_by_trait.setdefault(impl.trait_name, []).append(impl)

        env: dict[str, type_link.Scheme] = {}
        for imp_id in mod.imports:
            env.update(snapshots[imp_id].bindings)

        exported_bindings: dict[str, type_link.Scheme] = {}
        for binding in mod.bindings:
            scheme = self._infer_binding(
                module_id=module_id,
                binding=binding,
                env=env,
                visible_traits=visible_traits,
                impls_by_trait=impls_by_trait,
            )
            env[binding.name] = scheme
            exported_bindings[binding.name] = scheme
        return exported_bindings

    def _validate_traits_and_impls(
        self,
        module_id: str,
        mod: type_link.ModuleDef,
        modules: Mapping[str, type_link.ModuleDef],
    ) -> dict[str, type_link.TraitDef]:
        """Enforce trait definitions, supertrait acyclicity, orphan rule, entailment, and overlap."""
        local_traits: dict[str, type_link.TraitDef] = {}
        for trait in mod.traits:
            if trait.name in local_traits:
                raise type_link.TraitCoherenceError(
                    message=f"Duplicate trait '{trait.name}' in module '{module_id}'.",
                    module_id=module_id,
                    trait_name=trait.name,
                )
            method_names: set[str] = set()
            for method in trait.methods:
                if method.name in method_names:
                    raise type_link.TraitCoherenceError(
                        message=f"Duplicate method '{method.name}' in trait '{trait.name}'.",
                        module_id=module_id,
                        trait_name=trait.name,
                    )
                method_names.add(method.name)
                if any(_has_duplicate_record_fields(p) for p in method.params) or _has_duplicate_record_fields(
                    method.ret
                ):
                    raise type_link.TraitCoherenceError(
                        message=f"Duplicate record field in method signature '{method.name}' of trait '{trait.name}'.",
                        module_id=module_id,
                        trait_name=trait.name,
                    )
            local_traits[trait.name] = trait

        visible_traits: dict[str, type_link.TraitDef] = dict(local_traits)
        imported_trait_sources: dict[str, str] = {}
        for imp_id in mod.imports:
            for trait in modules[imp_id].traits:
                if trait.name in local_traits:
                    raise type_link.TraitCoherenceError(
                        message=f"Trait '{trait.name}' in '{module_id}' collides with import '{imp_id}'.",
                        module_id=module_id,
                        trait_name=trait.name,
                    )
                if trait.name in imported_trait_sources and imported_trait_sources[trait.name] != imp_id:
                    raise type_link.TraitCoherenceError(
                        message=f"Trait '{trait.name}' imported ambiguously in '{module_id}'.",
                        module_id=module_id,
                        trait_name=trait.name,
                    )
                imported_trait_sources[trait.name] = imp_id
                visible_traits[trait.name] = trait

        for trait in mod.traits:
            for sup in trait.supertraits:
                if sup not in visible_traits:
                    raise type_link.TraitCoherenceError(
                        message=f"Unknown supertrait '{sup}' for trait '{trait.name}' in '{module_id}'.",
                        module_id=module_id,
                        trait_name=trait.name,
                    )

        trait_state: dict[str, int] = {}

        def check_super_cycle(tname: str) -> None:
            trait_state[tname] = 1
            for sup in visible_traits[tname].supertraits:
                if sup not in visible_traits:
                    continue
                sup_state = trait_state.get(sup, 0)
                if sup_state == 1:
                    raise type_link.TraitCoherenceError(
                        message=f"Supertrait cycle involving '{sup}' in '{module_id}'.",
                        module_id=module_id,
                        trait_name=tname,
                    )
                if sup_state == 0:
                    check_super_cycle(sup)
            trait_state[tname] = 2

        for tname in sorted(visible_traits.keys()):
            if trait_state.get(tname, 0) == 0:
                check_super_cycle(tname)

        closure_ids = sorted(_transitive_imports(modules, module_id))
        all_traits_in_closure: dict[str, type_link.TraitDef] = {}
        impls_by_trait: dict[str, list[type_link.TraitImpl]] = {}
        for cid in closure_ids:
            for t in modules[cid].traits:
                all_traits_in_closure[t.name] = t
            for impl in modules[cid].impls:
                impls_by_trait.setdefault(impl.trait_name, []).append(impl)

        for impl in mod.impls:
            if impl.trait_name not in visible_traits:
                raise type_link.TraitCoherenceError(
                    message=f"Trait '{impl.trait_name}' is not visible in '{module_id}'.",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )
            if _has_duplicate_record_fields(impl.head):
                raise type_link.TraitCoherenceError(
                    message=f"Duplicate record field in impl head for '{impl.trait_name}'.",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )
            declared_locally = impl.trait_name in local_traits
            local_head_con = (
                isinstance(impl.head, type_link.TCon) and impl.head.name in mod.type_decls
            )
            if not (declared_locally or local_head_con):
                raise type_link.TraitCoherenceError(
                    message=f"Orphan trait impl for '{impl.trait_name}' in '{module_id}'.",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )

            super_queue = list(visible_traits[impl.trait_name].supertraits)
            seen_supers: set[str] = set()
            while super_queue:
                sup_name = super_queue.pop(0)
                if sup_name in seen_supers:
                    continue
                seen_supers.add(sup_name)
                matches = self._matching_impls_in_closure(modules, module_id, sup_name, impl.head)
                if len(matches) != 1:
                    raise type_link.TraitCoherenceError(
                        message=f"Trait impl '{impl.trait_name}' in '{module_id}' lacks unique supertrait '{sup_name}' impl.",
                        module_id=module_id,
                        trait_name=impl.trait_name,
                    )
                if sup_name in all_traits_in_closure:
                    super_queue.extend(all_traits_in_closure[sup_name].supertraits)

        for tname in sorted(impls_by_trait.keys()):
            group = impls_by_trait[tname]
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    counter = 0

                    def fresh_pair_var() -> str:
                        nonlocal counter
                        counter += 1
                        return f"__ov_{counter}"

                    left_head = _freshen_term(group[i].head, {}, fresh_pair_var)
                    right_head = _freshen_term(group[j].head, {}, fresh_pair_var)
                    if _unify({}, left_head, right_head):
                        raise type_link.TraitCoherenceError(
                            message=f"Overlapping implementations for trait '{tname}' visible in '{module_id}'.",
                            module_id=module_id,
                            trait_name=tname,
                        )

        return visible_traits

    def _infer_binding(
        self,
        module_id: str,
        binding: type_link.BindingDef,
        env: Mapping[str, type_link.Scheme],
        visible_traits: Mapping[str, type_link.TraitDef],
        impls_by_trait: Mapping[str, Sequence[type_link.TraitImpl]],
    ) -> type_link.Scheme:
        """Infer and alpha-normalize the principal Scheme for a single top-level binding."""
        subst: dict[str, type_link.TypeTerm] = {}
        counter = 0

        def fresh_name() -> str:
            nonlocal counter
            counter += 1
            return f"__hm_{counter}"

        def instantiate(scheme: type_link.Scheme) -> type_link.TypeTerm:
            mapping: dict[str, type_link.TypeTerm] = {
                q: type_link.TVar(fresh_name()) for q in scheme.quantified
            }

            def sub_q(term: type_link.TypeTerm) -> type_link.TypeTerm:
                if isinstance(term, type_link.TVar):
                    return mapping.get(term.name, term)
                if isinstance(term, type_link.TCon):
                    return type_link.TCon(term.name, tuple(sub_q(a) for a in term.args))
                if isinstance(term, type_link.TFun):
                    return type_link.TFun(sub_q(term.param), sub_q(term.ret))
                assert isinstance(term, type_link.TRecord)
                return type_link.TRecord(tuple((k, sub_q(v)) for k, v in term.fields))

            return sub_q(scheme.body)

        def generalize(cur_env: Mapping[str, type_link.Scheme], term: type_link.TypeTerm) -> type_link.Scheme:
            resolved = _canonicalize_term(_apply_subst(subst, term))
            env_ftv: set[str] = set()
            for sch in cur_env.values():
                for fv in _ftv_scheme(sch):
                    env_ftv.update(_ftv_term(_apply_subst(subst, type_link.TVar(fv))))
            ordered: list[str] = []
            _collect_ftv_ordered(resolved, set(), ordered)
            quantified = tuple(v for v in ordered if v not in env_ftv)
            return type_link.Scheme(quantified=quantified, body=resolved)

        def infer(expr: type_link.Expr, cur_env: Mapping[str, type_link.Scheme]) -> type_link.TypeTerm:
            if isinstance(expr, type_link.Var):
                if expr.name not in cur_env:
                    raise type_link.TypeCheckError(
                        message=f"Unbound variable '{expr.name}' in binding '{binding.name}'.",
                        module_id=module_id,
                        binding_name=binding.name,
                    )
                return instantiate(cur_env[expr.name])

            if isinstance(expr, type_link.Lit):
                return type_link.TCon(expr.kind)

            if isinstance(expr, type_link.Lam):
                param_tv = type_link.TVar(fresh_name())
                next_env = dict(cur_env)
                next_env[expr.param] = type_link.Scheme(quantified=(), body=param_tv)
                ret_type = infer(expr.body, next_env)
                return type_link.TFun(_apply_subst(subst, param_tv), ret_type)

            if isinstance(expr, type_link.App):
                func_type = infer(expr.func, cur_env)
                arg_type = infer(expr.arg, cur_env)
                ret_tv = type_link.TVar(fresh_name())
                if not _unify(subst, func_type, type_link.TFun(arg_type, ret_tv)):
                    raise type_link.TypeCheckError(
                        message=f"Function application unification failed in '{binding.name}'.",
                        module_id=module_id,
                        binding_name=binding.name,
                    )
                return _apply_subst(subst, ret_tv)

            if isinstance(expr, type_link.Let):
                val_type = infer(expr.value, cur_env)
                val_scheme = generalize(cur_env, val_type)
                next_env = dict(cur_env)
                next_env[expr.name] = val_scheme
                return infer(expr.body, next_env)

            if isinstance(expr, type_link.Record):
                seen_fields: set[str] = set()
                inferred_fields: list[tuple[str, type_link.TypeTerm]] = []
                for fname, fexpr in expr.fields:
                    if fname in seen_fields:
                        raise type_link.TypeCheckError(
                            message=f"Duplicate record field '{fname}' in '{binding.name}'.",
                            module_id=module_id,
                            binding_name=binding.name,
                        )
                    seen_fields.add(fname)
                    inferred_fields.append((fname, infer(fexpr, cur_env)))
                sorted_fields = tuple(sorted(inferred_fields, key=lambda kv: kv[0]))
                return type_link.TRecord(sorted_fields)

            if isinstance(expr, type_link.FieldAccess):
                target_type = _apply_subst(subst, infer(expr.target, cur_env))
                if not isinstance(target_type, type_link.TRecord):
                    raise type_link.TypeCheckError(
                        message=f"Field access '{expr.field_name}' on non-record type in '{binding.name}'.",
                        module_id=module_id,
                        binding_name=binding.name,
                    )
                field_map = dict(target_type.fields)
                if expr.field_name not in field_map:
                    raise type_link.TypeCheckError(
                        message=f"Missing record field '{expr.field_name}' in '{binding.name}'.",
                        module_id=module_id,
                        binding_name=binding.name,
                    )
                return field_map[expr.field_name]

            assert isinstance(expr, type_link.TraitMethodCall)
            if expr.trait_name not in visible_traits:
                raise type_link.TypeCheckError(
                    message=f"Trait '{expr.trait_name}' is not visible in '{binding.name}'.",
                    module_id=module_id,
                    binding_name=binding.name,
                )
            trait_def = visible_traits[expr.trait_name]
            method_sig = next((m for m in trait_def.methods if m.name == expr.method_name), None)
            if method_sig is None:
                raise type_link.TypeCheckError(
                    message=f"Method '{expr.method_name}' not found on trait '{expr.trait_name}'.",
                    module_id=module_id,
                    binding_name=binding.name,
                )
            if len(expr.args) != len(method_sig.params):
                raise type_link.TypeCheckError(
                    message=f"Arity mismatch calling '{expr.trait_name}.{expr.method_name}' in '{binding.name}'.",
                    module_id=module_id,
                    binding_name=binding.name,
                )
            recv_type = infer(expr.receiver, cur_env)
            method_map: dict[str, type_link.TypeTerm] = {trait_def.type_param: recv_type}
            inst_params = tuple(_freshen_term(p, method_map, fresh_name) for p in method_sig.params)
            inst_ret = _freshen_term(method_sig.ret, method_map, fresh_name)
            for arg_expr, param_type in zip(expr.args, inst_params):
                arg_type = infer(arg_expr, cur_env)
                if not _unify(subst, arg_type, param_type):
                    raise type_link.TypeCheckError(
                        message=f"Argument type mismatch calling '{expr.trait_name}.{expr.method_name}' in '{binding.name}'.",
                        module_id=module_id,
                        binding_name=binding.name,
                    )
            resolved_recv = _apply_subst(subst, recv_type)
            matches: list[dict[str, type_link.TypeTerm]] = []
            for impl in impls_by_trait.get(expr.trait_name, ()):
                probe_subst = dict(subst)
                head_map: dict[str, type_link.TypeTerm] = {}
                freshened_head = _freshen_term(impl.head, head_map, fresh_name)
                if _unify(probe_subst, resolved_recv, freshened_head):
                    matches.append(probe_subst)
            if len(matches) != 1:
                raise type_link.TypeCheckError(
                    message=f"Failed to uniquely resolve '{expr.trait_name}' implementation in '{binding.name}'.",
                    module_id=module_id,
                    binding_name=binding.name,
                )
            subst.clear()
            subst.update(matches[0])
            return _apply_subst(subst, inst_ret)

        inferred = infer(binding.expr, env)
        principal = generalize(env, inferred)
        return _alpha_normalize(principal)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T03:29:10Z
# LAST_CHANGED: 2026-11-19T03:23:52Z
# CHANGES:
# - [2026-11-19T03:12:11Z] [kind:new] [Lines: 1-2, 5-7, 9-179, 182-1115] Delta: Implement TypeLinkerImpl with HM inference, trait coherence, and early cutoff | Why: Initial implementation realizing low/type_link_impl.pyi and type_link_ext.pyi laws
# - [2026-11-19T03:23:52Z] [kind:fix] [Lines: 8, 180-181] [Scope: _alpha_normalize] Delta: Quarantine unreachable unquantified TVar branch in _alpha_normalize with unreachable context | Why: Resolve coverage blame on provably unreachable unquantified variable branch
# COVERAGE_AUDIT: 2026-11-19T03:29:10Z
# QA_AUDIT: 2026-11-19T03:28:47Z
# --- END AUTOFAB METADATA ---

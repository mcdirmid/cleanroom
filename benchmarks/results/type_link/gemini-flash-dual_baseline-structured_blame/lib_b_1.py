# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261130_211213_gemini-flash_type_link_dual_baseline
# Timestamp: 2026-11-30T21:12:13.418430+00:00
# Benchmark Task: type_link
# Model: gemini-flash (Tier 3)
# Methodology: dual_baseline
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,713,557
#   Cached Inbound Tokens:   33,518,098
#   Outbound Tokens:         423,101
#   Total Tokens:            35,654,756
#   Financial Cost ($USD):   $8.2575
#   Wall Clock Duration:     1869.11s
#   Step Latencies (s):      []
#   Role Execution Rounds:   cross_qa_a: 5, cross_qa_b: 5, dual_baseline_a: 3, dual_baseline_b: 5, dual_spec_qa_a: 4, dual_spec_qa_b: 5 (Total: 27)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       17
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link.py ===
"""Interface specification for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Optional, Protocol, Sequence

from support.lib.framework import (
    data_type,
    operation,
    singleton_type,
    test_only,
    variant,
)
from support.lib.lifecycle import Singleton, SystemTier


@data_type
@dataclass
class TypeLinkError(Exception):
    """Base contract error for incremental type linking operations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str

    def __post_init__(self) -> None:
        Exception.__init__(self, self.message)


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
        cycle: Non-empty ordered tuple of module identifiers forming a directed cycle.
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
    """Raised when polymorphic type inference, unification, trait coherence, or binding lookup fails.

    Args:
        message: Diagnostic description of the error.
        module_id: Module identifier where the error occurred.
        binding_name: Binding name associated with the error, if any.
        trait_name: Trait name associated with the error, if any.
    """

    module_id: str
    binding_name: str = ""
    trait_name: str = ""


@data_type
@dataclass(frozen=True)
class TypeTerm:
    """Base algebraic type term in the polymorphic type language."""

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
        kind: Built-in scalar type constructor name ("Int", "Bool", or "Str").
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
        checked_modules: Tuple of module identifiers re-checked during this pass in dependency-first order.
        skipped_modules: Tuple of module identifiers skipped via early cutoff or clean state.
        total_bindings: Total number of exported bindings across all post-commit certified modules.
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
# LAST_CLEANED: 2026-11-30T21:42:02Z
# LAST_CHANGED: 2026-11-30T21:42:02Z
# CHANGES:
# - [2026-11-30T21:42:02Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-30T21:42:02Z
# QA_AUDIT: 2026-11-30T21:42:02Z
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""Incremental Hindley-Milner type checker, trait coherence verifier, and module linker implementation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Collection, Mapping, Optional, Sequence

from support.lib.framework import override
from support.lib.lifecycle import singleton, system
from . import type_link


@dataclass(frozen=True)
class _CertifiedSnapshot:
    """Immutable snapshot of a certified module's definition, exported schemes, and digest."""

    module: type_link.ModuleDef
    schemes: dict[str, type_link.Scheme]
    digest: str


def _canonical_sort_type(ty: type_link.TypeTerm) -> type_link.TypeTerm:
    """Return a structurally equivalent TypeTerm with all TRecord fields sorted by name."""
    if isinstance(ty, type_link.TVar):
        return ty
    if isinstance(ty, type_link.TCon):
        return type_link.TCon(ty.name, tuple(_canonical_sort_type(a) for a in ty.args))
    if isinstance(ty, type_link.TFun):
        return type_link.TFun(_canonical_sort_type(ty.param), _canonical_sort_type(ty.ret))
    if isinstance(ty, type_link.TRecord):
        sorted_fields = tuple(
            sorted(
                ((k, _canonical_sort_type(v)) for k, v in ty.fields),
                key=lambda kv: kv[0],
            )
        )
        return type_link.TRecord(sorted_fields)
    assert isinstance(ty, type_link.TProj)
    return type_link.TProj(_canonical_sort_type(ty.target), ty.trait_name, ty.assoc_name)


def _validate_no_dup_record_fields(
    ty: type_link.TypeTerm,
    module_id: str,
    trait_name: str = "",
) -> None:
    """Raise TypeCheckError if any TRecord inside ty contains duplicate field names."""
    if isinstance(ty, type_link.TCon):
        for arg in ty.args:
            _validate_no_dup_record_fields(arg, module_id, trait_name)
    elif isinstance(ty, type_link.TFun):
        _validate_no_dup_record_fields(ty.param, module_id, trait_name)
        _validate_no_dup_record_fields(ty.ret, module_id, trait_name)
    elif isinstance(ty, type_link.TRecord):
        names = [k for k, _ in ty.fields]
        if len(names) != len(set(names)):
            raise type_link.TypeCheckError(
                f"Duplicate record field names in module {module_id}",
                module_id=module_id,
                trait_name=trait_name,
            )
        for _, field_ty in ty.fields:
            _validate_no_dup_record_fields(field_ty, module_id, trait_name)
    elif isinstance(ty, type_link.TProj):
        _validate_no_dup_record_fields(ty.target, module_id, trait_name)


def _ftv(ty: type_link.TypeTerm) -> set[str]:
    """Return the set of free type variable names in ty."""
    if isinstance(ty, type_link.TVar):
        return {ty.name}
    if isinstance(ty, type_link.TCon):
        result: set[str] = set()
        for arg in ty.args:
            result.update(_ftv(arg))
        return result
    if isinstance(ty, type_link.TFun):
        return _ftv(ty.param) | _ftv(ty.ret)
    if isinstance(ty, type_link.TRecord):
        result = set()
        for _, field_ty in ty.fields:
            result.update(_ftv(field_ty))
        return result
    assert isinstance(ty, type_link.TProj)
    return _ftv(ty.target)


def _subst_type(ty: type_link.TypeTerm, env: Mapping[str, type_link.TypeTerm]) -> type_link.TypeTerm:
    """Simultaneously substitute TVars in ty according to env."""
    if isinstance(ty, type_link.TVar):
        return env.get(ty.name, ty)
    if isinstance(ty, type_link.TCon):
        return type_link.TCon(ty.name, tuple(_subst_type(a, env) for a in ty.args))
    if isinstance(ty, type_link.TFun):
        return type_link.TFun(_subst_type(ty.param, env), _subst_type(ty.ret, env))
    if isinstance(ty, type_link.TRecord):
        return type_link.TRecord(tuple((k, _subst_type(v, env)) for k, v in ty.fields))
    assert isinstance(ty, type_link.TProj)
    return type_link.TProj(_subst_type(ty.target, env), ty.trait_name, ty.assoc_name)


def _freshen_type(ty: type_link.TypeTerm, prefix: str) -> type_link.TypeTerm:
    """Rename every TVar in ty by prepending prefix to avoid variable capture."""
    if isinstance(ty, type_link.TVar):
        return type_link.TVar(f"{prefix}{ty.name}")
    if isinstance(ty, type_link.TCon):
        return type_link.TCon(ty.name, tuple(_freshen_type(a, prefix) for a in ty.args))
    if isinstance(ty, type_link.TFun):
        return type_link.TFun(_freshen_type(ty.param, prefix), _freshen_type(ty.ret, prefix))
    if isinstance(ty, type_link.TRecord):
        return type_link.TRecord(tuple((k, _freshen_type(v, prefix)) for k, v in ty.fields))
    assert isinstance(ty, type_link.TProj)
    return type_link.TProj(_freshen_type(ty.target, prefix), ty.trait_name, ty.assoc_name)


def _pattern_match(
    pattern: type_link.TypeTerm,
    target: type_link.TypeTerm,
    env: dict[str, type_link.TypeTerm],
) -> bool:
    """Perform one-way pattern matching of pattern against target, populating env."""
    if isinstance(pattern, type_link.TVar):
        if pattern.name in env:
            return _canonical_sort_type(env[pattern.name]) == _canonical_sort_type(target)
        env[pattern.name] = target
        return True
    if isinstance(pattern, type_link.TCon) and isinstance(target, type_link.TCon):
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(_pattern_match(pa, ta, env) for pa, ta in zip(pattern.args, target.args))
    if isinstance(pattern, type_link.TFun) and isinstance(target, type_link.TFun):
        return _pattern_match(pattern.param, target.param, env) and _pattern_match(
            pattern.ret, target.ret, env
        )
    if isinstance(pattern, type_link.TRecord) and isinstance(target, type_link.TRecord):
        pf = sorted(pattern.fields, key=lambda kv: kv[0])
        tf = sorted(target.fields, key=lambda kv: kv[0])
        if [k for k, _ in pf] != [k for k, _ in tf]:
            return False
        return all(_pattern_match(pv, tv, env) for (_, pv), (_, tv) in zip(pf, tf))
    if isinstance(pattern, type_link.TProj) and isinstance(target, type_link.TProj):
        return (
            pattern.trait_name == target.trait_name
            and pattern.assoc_name == target.assoc_name
            and _pattern_match(pattern.target, target.target, env)
        )
    return False


def _all_supertraits(
    trait_name: str,
    all_traits: Mapping[str, type_link.TraitDef],
) -> set[str]:
    """Return the transitive set of supertrait names for trait_name."""
    visited: set[str] = set()
    stack = list(all_traits[trait_name].supertraits)
    while stack:
        cur = stack.pop()
        if cur not in visited:
            visited.add(cur)
            stack.extend(all_traits[cur].supertraits)
    return visited


def _alpha_normalize_head(head: type_link.TypeTerm) -> type_link.TypeTerm:
    """Normalize a TraitImpl head up to alpha-renaming and sorted record fields."""
    sorted_head = _canonical_sort_type(head)
    ordered: list[str] = []

    def _collect(ty: type_link.TypeTerm) -> None:
        if isinstance(ty, type_link.TVar):
            if ty.name not in ordered:
                ordered.append(ty.name)
        elif isinstance(ty, type_link.TCon):
            for arg in ty.args:
                _collect(arg)
        elif isinstance(ty, type_link.TFun):
            _collect(ty.param)
            _collect(ty.ret)
        elif isinstance(ty, type_link.TRecord):
            for _, field_ty in ty.fields:
                _collect(field_ty)
        else:
            assert isinstance(ty, type_link.TProj)
            _collect(ty.target)

    _collect(sorted_head)
    rename_map = {name: type_link.TVar(f"t{idx}") for idx, name in enumerate(ordered)}
    return _subst_type(sorted_head, rename_map)


def _alpha_normalize_scheme(
    scheme: type_link.Scheme,
    all_traits: Mapping[str, type_link.TraitDef],
) -> type_link.Scheme:
    """Return a canonically alpha-normalized Scheme over (body, constraints)."""
    body = _canonical_sort_type(scheme.body)
    q_set = set(scheme.quantified)
    ordered_q: list[str] = []

    def _collect(ty: type_link.TypeTerm) -> None:
        if isinstance(ty, type_link.TVar):
            if ty.name in q_set and ty.name not in ordered_q:
                ordered_q.append(ty.name)
        elif isinstance(ty, type_link.TCon):
            for arg in ty.args:
                _collect(arg)
        elif isinstance(ty, type_link.TFun):
            _collect(ty.param)
            _collect(ty.ret)
        elif isinstance(ty, type_link.TRecord):
            for _, field_ty in ty.fields:
                _collect(field_ty)
        else:
            assert isinstance(ty, type_link.TProj)
            _collect(ty.target)

    _collect(body)
    rename_map = {name: type_link.TVar(f"t{idx}") for idx, name in enumerate(ordered_q)}
    norm_quantified = tuple(f"t{idx}" for idx in range(len(ordered_q)))
    norm_body = _subst_type(body, rename_map)

    norm_constraints = tuple(
        sorted(
            (
                type_link.TraitConstraint(
                    c.trait_name,
                    _subst_type(_canonical_sort_type(c.target), rename_map),
                )
                for c in scheme.constraints
            ),
            key=lambda c: (c.trait_name, repr(c.target)),
        )
    )
    return type_link.Scheme(norm_quantified, norm_body, norm_constraints)


def _is_syntactic_value(expr: type_link.Expr) -> bool:
    """Return whether expr is a non-expansive syntactic value eligible for generalization."""
    if isinstance(expr, (type_link.Var, type_link.Lit, type_link.Lam)):
        return True
    if isinstance(expr, type_link.Record):
        return all(_is_syntactic_value(field_expr) for _, field_expr in expr.fields)
    if isinstance(expr, type_link.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_expr_vars(expr: type_link.Expr, bound: frozenset[str]) -> set[str]:
    """Extract free unqualified Var references from expr outside bound."""
    if isinstance(expr, type_link.Var):
        if "." in expr.name or expr.name in bound:
            return set()
        return {expr.name}
    if isinstance(expr, type_link.Lit):
        return set()
    if isinstance(expr, type_link.Lam):
        return _free_expr_vars(expr.body, bound | {expr.param})
    if isinstance(expr, type_link.App):
        return _free_expr_vars(expr.func, bound) | _free_expr_vars(expr.arg, bound)
    if isinstance(expr, type_link.Let):
        return _free_expr_vars(expr.value, bound) | _free_expr_vars(
            expr.body, bound | {expr.name}
        )
    if isinstance(expr, type_link.Record):
        result: set[str] = set()
        for _, field_expr in expr.fields:
            result.update(_free_expr_vars(field_expr, bound))
        return result
    if isinstance(expr, type_link.FieldAccess):
        return _free_expr_vars(expr.target, bound)
    assert isinstance(expr, type_link.TraitMethodCall)
    result = _free_expr_vars(expr.receiver, bound)
    for arg in expr.args:
        result.update(_free_expr_vars(arg, bound))
    return result


def _tarjan_sccs(nodes: Sequence[str], deps: Mapping[str, set[str]]) -> list[list[str]]:
    """Compute dependency-first strongly connected components using Tarjan's algorithm."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)

        for dep in sorted(deps.get(node, set())):
            if dep not in indices:
                strongconnect(dep)
                lowlink[node] = min(lowlink[node], lowlink[dep])
            elif dep in on_stack:
                lowlink[node] = min(lowlink[node], indices[dep])

        if lowlink[node] == indices[node]:
            scc: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                scc.append(w)
                if w == node:
                    break
            sccs.append(scc)

    for n in nodes:
        if n not in indices:
            strongconnect(n)
    return sccs


class _TypeEnv:
    """Mutable unification substitution and projection normalization state for inference."""

    def __init__(
        self,
        visible_impls: Mapping[str, list[type_link.TraitImpl]],
        all_traits: Mapping[str, type_link.TraitDef],
        module_id: str,
    ) -> None:
        self.subst: dict[str, type_link.TypeTerm] = {}
        self.next_tv = 0
        self.visible_impls = visible_impls
        self.all_traits = all_traits
        self.module_id = module_id

    def fresh_tvar(self) -> type_link.TVar:
        tv = type_link.TVar(f"_v{self.next_tv}")
        self.next_tv += 1
        return tv

    def normalize(
        self,
        ty: type_link.TypeTerm,
        depth: int = 0,
        visited: frozenset[type_link.TProj] = frozenset(),
    ) -> type_link.TypeTerm:
        if isinstance(ty, type_link.TVar):
            if ty.name in self.subst:
                return self.normalize(self.subst[ty.name], depth, visited)
            return ty
        if isinstance(ty, type_link.TCon):
            return type_link.TCon(ty.name, tuple(self.normalize(a, depth, visited) for a in ty.args))
        if isinstance(ty, type_link.TFun):
            return type_link.TFun(
                self.normalize(ty.param, depth, visited),
                self.normalize(ty.ret, depth, visited),
            )
        if isinstance(ty, type_link.TRecord):
            sorted_fields = tuple(
                sorted(
                    ((k, self.normalize(v, depth, visited)) for k, v in ty.fields),
                    key=lambda kv: kv[0],
                )
            )
            return type_link.TRecord(sorted_fields)
        assert isinstance(ty, type_link.TProj)
        norm_target = self.normalize(ty.target, depth, visited)
        proj = type_link.TProj(norm_target, ty.trait_name, ty.assoc_name)
        if proj in visited or depth >= 32:
            return proj
        for impl in self.visible_impls.get(ty.trait_name, ()):
            match_env: dict[str, type_link.TypeTerm] = {}
            if _pattern_match(impl.head, norm_target, match_env):
                assoc_map = dict(impl.assoc_bindings)
                if ty.assoc_name not in assoc_map:
                    return proj
                rhs = _subst_type(assoc_map[ty.assoc_name], match_env)
                return self.normalize(rhs, depth + 1, visited | {proj})
        return proj

    def try_unify(self, t1: type_link.TypeTerm, t2: type_link.TypeTerm) -> bool:
        a = self.normalize(t1)
        b = self.normalize(t2)
        if a == b:
            return True
        if isinstance(a, type_link.TVar):
            if a.name in _ftv(b):
                return False
            self.subst[a.name] = b
            return True
        if isinstance(b, type_link.TVar):
            if b.name in _ftv(a):
                return False
            self.subst[b.name] = a
            return True
        if (
            isinstance(a, type_link.TCon)
            and isinstance(b, type_link.TCon)
            and a.name == b.name
            and len(a.args) == len(b.args)
        ):
            return all(self.try_unify(x, y) for x, y in zip(a.args, b.args))
        if isinstance(a, type_link.TFun) and isinstance(b, type_link.TFun):
            return self.try_unify(a.param, b.param) and self.try_unify(a.ret, b.ret)
        if isinstance(a, type_link.TRecord) and isinstance(b, type_link.TRecord):
            if [k for k, _ in a.fields] != [k for k, _ in b.fields]:
                return False
            return all(self.try_unify(x, y) for (_, x), (_, y) in zip(a.fields, b.fields))
        if (
            isinstance(a, type_link.TProj)
            and isinstance(b, type_link.TProj)
            and a.trait_name == b.trait_name
            and a.assoc_name == b.assoc_name
        ):
            return self.try_unify(a.target, b.target)
        return False

    def unify(
        self,
        t1: type_link.TypeTerm,
        t2: type_link.TypeTerm,
        binding_name: str = "",
    ) -> None:
        if not self.try_unify(t1, t2):
            raise type_link.TypeCheckError(
                f"Cannot unify {self.normalize(t1)} with {self.normalize(t2)} in {self.module_id}",
                module_id=self.module_id,
                binding_name=binding_name,
            )


def _discharge_constraint(
    constraint: type_link.TraitConstraint,
    env: _TypeEnv,
    depth: int,
    active: frozenset[type_link.TraitConstraint],
    binding_name: str = "",
) -> list[type_link.TraitConstraint]:
    """Recursively discharge a trait constraint against visible impls up to depth 32."""
    target = env.normalize(constraint.target)
    norm_c = type_link.TraitConstraint(constraint.trait_name, target)
    if norm_c in active or depth > 32:
        raise type_link.TypeCheckError(
            f"Cyclic or overly deep trait bound discharge for {constraint.trait_name} in {env.module_id}",
            module_id=env.module_id,
            binding_name=binding_name,
            trait_name=constraint.trait_name,
        )
    if isinstance(target, type_link.TVar):
        return [norm_c]
    for impl in env.visible_impls.get(constraint.trait_name, ()):
        match_env: dict[str, type_link.TypeTerm] = {}
        if _pattern_match(impl.head, target, match_env):
            residuals: list[type_link.TraitConstraint] = []
            next_active = active | {norm_c}
            for bound in impl.bounds:
                sub_bound = type_link.TraitConstraint(
                    bound.trait_name,
                    _subst_type(bound.target, match_env),
                )
                residuals.extend(
                    _discharge_constraint(sub_bound, env, depth + 1, next_active, binding_name)
                )
            return residuals
    raise type_link.TypeCheckError(
        f"No matching impl for {constraint.trait_name} on {target} in {env.module_id}",
        module_id=env.module_id,
        binding_name=binding_name,
        trait_name=constraint.trait_name,
    )


def _reduce_constraints(
    constraints: Sequence[type_link.TraitConstraint],
    env: _TypeEnv,
    binding_name: str = "",
) -> list[type_link.TraitConstraint]:
    """Discharge concrete constraints, deduplicate, and drop supertrait-subsumed bounds."""
    discharged: list[type_link.TraitConstraint] = []
    for c in constraints:
        discharged.extend(_discharge_constraint(c, env, 0, frozenset(), binding_name))

    unique: list[type_link.TraitConstraint] = []
    seen: set[type_link.TraitConstraint] = set()
    for c in discharged:
        if c not in seen:
            seen.add(c)
            unique.append(c)

    kept: list[type_link.TraitConstraint] = []
    for c in unique:
        subsumed = any(
            other.target == c.target
            and c.trait_name in _all_supertraits(other.trait_name, env.all_traits)
            for other in unique
        )
        if not subsumed:
            kept.append(c)
    return kept


def _compute_signature_digest(
    module: type_link.ModuleDef,
    schemes: Mapping[str, type_link.Scheme],
) -> str:
    """Compute a deterministic SHA-256 digest of a module's normalized exported signature."""
    payload = {
        "bindings": [[name, repr(schemes[name])] for name in sorted(schemes)],
        "type_decls": sorted(set(module.type_decls)),
        "traits": [
            [
                t.name,
                t.type_param,
                sorted(t.supertraits),
                [
                    [
                        m.name,
                        [repr(_canonical_sort_type(p)) for p in m.params],
                        repr(_canonical_sort_type(m.ret)),
                    ]
                    for m in sorted(t.methods, key=lambda ms: ms.name)
                ],
                sorted(t.assoc_types),
            ]
            for t in sorted(module.traits, key=lambda td: td.name)
        ],
        "impls": sorted(
            [imp.trait_name, repr(_alpha_normalize_head(imp.head))] for imp in module.impls
        ),
    }
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _detect_cycle(modules: Mapping[str, type_link.ModuleDef]) -> Optional[tuple[str, ...]]:
    """Return a directed import cycle tuple if one exists in modules, else None."""
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(mod_id: str) -> Optional[tuple[str, ...]]:
        state[mod_id] = 1
        stack.append(mod_id)
        for imp in modules[mod_id].imports:
            st = state.get(imp, 0)
            if st == 1:
                idx = stack.index(imp)
                return tuple(stack[idx:])
            if st == 0:
                cyc = dfs(imp)
                if cyc is not None:
                    return cyc
        stack.pop()
        state[mod_id] = 2
        return None

    for mod_id in sorted(modules):
        if state.get(mod_id, 0) == 0:
            cyc = dfs(mod_id)
            if cyc is not None:
                return cyc
    return None


def _topological_order(modules: Mapping[str, type_link.ModuleDef]) -> list[str]:
    """Return module identifiers in deterministic dependency-first topological order."""
    visited: set[str] = set()
    order: list[str] = []

    def dfs(mod_id: str) -> None:
        visited.add(mod_id)
        for imp in modules[mod_id].imports:
            if imp not in visited:
                dfs(imp)
        order.append(mod_id)

    for mod_id in sorted(modules):
        if mod_id not in visited:
            dfs(mod_id)
    return order


def _collect_transitive_closure(
    module_id: str,
    modules: Mapping[str, type_link.ModuleDef],
) -> list[str]:
    """Return module_id and all transitive dependencies in deterministic order."""
    visited: set[str] = set()
    result: list[str] = []

    def dfs(cur: str) -> None:
        visited.add(cur)
        for imp in modules[cur].imports:
            if imp not in visited:
                dfs(imp)
        result.append(cur)

    dfs(module_id)
    return result


@singleton
class TypeLinkerImpl(type_link.TypeLinker):
    """In-memory incremental polymorphic type checker, trait coherence verifier, and module linker."""

    tier = system

    def __init__(self) -> None:
        self._modules: dict[str, type_link.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _CertifiedSnapshot] = {}
        self._directly_dirty: set[str] = set()

    @override
    def register_module(self, module: type_link.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link.DuplicateModuleError(
                f"Module {module.module_id} is already registered",
                module_id=module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link.ModuleDependencyCycleError(
                f"Module {module.module_id} imports itself",
                cycle=(module.module_id,),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    f"Module {module.module_id} imports unregistered module {imp}",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._recheck_counts[module.module_id] = 0
        self._directly_dirty.add(module.module_id)

    @override
    def update_module(self, module: type_link.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link.UnknownModuleError(
                f"Module {module.module_id} is not registered",
                module_id=module.module_id,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    f"Module {module.module_id} imports unregistered module {imp}",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        staged_modules = dict(self._modules)
        staged_modules[module.module_id] = module
        cycle = _detect_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                f"Updating {module.module_id} introduces dependency cycle {cycle}",
                cycle=cycle,
            )
        self._modules[module.module_id] = module
        self._directly_dirty.add(module.module_id)
        self._invalidate_dependents(module.module_id, self._modules, self._checked)

    @override
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                f"Module {module_id} is not registered",
                module_id=module_id,
            )
        for other_id in sorted(self._modules):
            if other_id != module_id and module_id in self._modules[other_id].imports:
                raise type_link.MissingImportError(
                    f"Module {module_id} is still imported by {other_id}",
                    module_id=other_id,
                    missing_import=module_id,
                )
        del self._modules[module_id]
        self._checked.pop(module_id, None)
        self._recheck_counts.pop(module_id, None)
        self._snapshots.pop(module_id, None)
        self._directly_dirty.discard(module_id)

    @override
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
                    f"Cannot remove unregistered module {rem_id}",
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

        for mod_id in sorted(staged_modules):
            for imp in staged_modules[mod_id].imports:
                if imp not in staged_modules:
                    raise type_link.MissingImportError(
                        f"Module {mod_id} imports unregistered module {imp}",
                        module_id=mod_id,
                        missing_import=imp,
                    )

        cycle = _detect_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                f"Batch introduces dependency cycle {cycle}",
                cycle=cycle,
            )

        for mod_id in upserted_ids:
            self._invalidate_dependents(mod_id, staged_modules, staged_checked)

        report = self._run_check_staged(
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
    def check_workspace(self) -> type_link.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_dirty = set(self._directly_dirty)

        report = self._run_check_staged(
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
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                f"Module {module_id} is not registered",
                module_id=module_id,
            )
        if not self._checked.get(module_id, False):
            raise type_link.TypeCheckError(
                f"Module {module_id} is unchecked",
                module_id=module_id,
                binding_name=binding_name,
            )
        snap = self._snapshots[module_id]
        if binding_name not in snap.schemes:
            raise type_link.TypeCheckError(
                f"Binding {binding_name} not found in module {module_id}",
                module_id=module_id,
                binding_name=binding_name,
            )
        return snap.schemes[binding_name]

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
                f"Module {module_id} is not registered",
                module_id=module_id,
            )
        _validate_no_dup_record_fields(target_type, module_id, trait_name=trait_name)
        mod = self._modules[module_id]
        visible_traits = self._collect_direct_traits(mod, self._modules)
        if trait_name not in visible_traits:
            raise type_link.TypeCheckError(
                f"Trait {trait_name} is not visible in module {module_id}",
                module_id=module_id,
                trait_name=trait_name,
            )
        all_traits = self._collect_closure_traits(module_id, self._modules)
        visible_impls = self._collect_closure_impls(module_id, self._modules)
        env = _TypeEnv(visible_impls, all_traits, module_id)
        norm_target = env.normalize(target_type)
        matches: list[type_link.TraitImpl] = []
        for impl in visible_impls.get(trait_name, ()):
            probe = _TypeEnv(visible_impls, all_traits, module_id)
            if probe.try_unify(
                _freshen_type(impl.head, "__impl_"),
                _freshen_type(norm_target, "__tgt_"),
            ):
                matches.append(impl)
        if len(matches) != 1:
            raise type_link.TypeCheckError(
                f"Expected unique impl for {trait_name} on {target_type} in {module_id}, found {len(matches)}",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    @override
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(self._modules.keys())

    @override
    def get_module(self, module_id: str) -> type_link.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    @override
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked.get(module_id, False)

    @override
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts.get(module_id, 0)

    @override
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        """Return a canonical digest string of module_id's most recent certified exported signature."""
        snap = self._snapshots.get(module_id)
        return None if snap is None else snap.digest

    def _invalidate_dependents(
        self,
        root_id: str,
        modules: Mapping[str, type_link.ModuleDef],
        checked: dict[str, bool],
    ) -> None:
        reverse_deps: dict[str, list[str]] = {mid: [] for mid in modules}
        for mid, mod in modules.items():
            for imp in mod.imports:
                reverse_deps[imp].append(mid)
        queue = [root_id]
        visited: set[str] = set()
        while queue:
            cur = queue.pop()
            if cur in visited:
                continue
            visited.add(cur)
            checked[cur] = False
            queue.extend(reverse_deps.get(cur, ()))

    def _collect_direct_traits(
        self,
        module: type_link.ModuleDef,
        modules: Mapping[str, type_link.ModuleDef],
    ) -> dict[str, type_link.TraitDef]:
        traits: dict[str, type_link.TraitDef] = {}
        seen_imports: set[str] = set()
        for imp in module.imports:
            if imp in seen_imports:
                continue
            seen_imports.add(imp)
            for t in modules[imp].traits:
                traits[t.name] = t
        for t in module.traits:
            traits[t.name] = t
        return traits

    def _collect_closure_traits(
        self,
        module_id: str,
        modules: Mapping[str, type_link.ModuleDef],
    ) -> dict[str, type_link.TraitDef]:
        traits: dict[str, type_link.TraitDef] = {}
        for mid in _collect_transitive_closure(module_id, modules):
            for t in modules[mid].traits:
                traits[t.name] = t
        return traits

    def _collect_closure_impls(
        self,
        module_id: str,
        modules: Mapping[str, type_link.ModuleDef],
    ) -> dict[str, list[type_link.TraitImpl]]:
        impls: dict[str, list[type_link.TraitImpl]] = {}
        for mid in _collect_transitive_closure(module_id, modules):
            for imp in modules[mid].impls:
                impls.setdefault(imp.trait_name, []).append(imp)
        return impls

    def _run_check_staged(
        self,
        modules: dict[str, type_link.ModuleDef],
        checked: dict[str, bool],
        counts: dict[str, int],
        snapshots: dict[str, _CertifiedSnapshot],
        dirty: set[str],
    ) -> type_link.WorkspaceReport:
        topo = _topological_order(modules)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        sig_changed: dict[str, bool] = {}
        trait_changed_here: dict[str, bool] = {}
        trait_changed_ancestors: dict[str, bool] = {}

        for mod_id in topo:
            mod = modules[mod_id]
            anc_trait_changed = any(
                trait_changed_here.get(imp, False) or trait_changed_ancestors.get(imp, False)
                for imp in mod.imports
            )
            trait_changed_ancestors[mod_id] = anc_trait_changed

            if checked.get(mod_id, False):
                sig_changed[mod_id] = False
                trait_changed_here[mod_id] = False
                skipped_modules.append(mod_id)
                continue

            dep_sig_changed = any(sig_changed.get(imp, False) for imp in mod.imports)
            prev_snap = snapshots.get(mod_id)
            must_check = (
                mod_id in dirty
                or prev_snap is None
                or dep_sig_changed
                or anc_trait_changed
            )
            if not must_check:
                checked[mod_id] = True
                sig_changed[mod_id] = False
                trait_changed_here[mod_id] = False
                skipped_modules.append(mod_id)
                continue

            schemes = self._check_single_module(mod, modules, snapshots)
            digest = _compute_signature_digest(mod, schemes)
            sig_changed[mod_id] = prev_snap is None or digest != prev_snap.digest
            trait_changed_here[mod_id] = (
                prev_snap is None
                or mod.traits != prev_snap.module.traits
                or mod.impls != prev_snap.module.impls
            )
            snapshots[mod_id] = _CertifiedSnapshot(mod, schemes, digest)
            checked[mod_id] = True
            counts[mod_id] = counts.get(mod_id, 0) + 1
            dirty.discard(mod_id)
            checked_modules.append(mod_id)

        total_bindings = sum(len(snapshots[mid].schemes) for mid in topo)
        return type_link.WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    def _validate_module_traits_and_impls(
        self,
        module: type_link.ModuleDef,
        modules: Mapping[str, type_link.ModuleDef],
    ) -> tuple[
        dict[str, type_link.TraitDef],
        dict[str, type_link.TraitDef],
        dict[str, list[type_link.TraitImpl]],
    ]:
        visible_traits: dict[str, type_link.TraitDef] = {}
        local_trait_names: set[str] = set()
        seen_imports: set[str] = set()
        for imp in module.imports:
            if imp in seen_imports:
                continue
            seen_imports.add(imp)
            for t in modules[imp].traits:
                if t.name in visible_traits:
                    raise type_link.TypeCheckError(
                        f"Conflicting imported trait {t.name} in {module.module_id}",
                        module_id=module.module_id,
                        trait_name=t.name,
                    )
                visible_traits[t.name] = t

        for t in module.traits:
            if t.name in local_trait_names or t.name in visible_traits:
                raise type_link.TypeCheckError(
                    f"Duplicate trait declaration {t.name} in {module.module_id}",
                    module_id=module.module_id,
                    trait_name=t.name,
                )
            local_trait_names.add(t.name)
            visible_traits[t.name] = t

            method_names = [m.name for m in t.methods]
            if len(method_names) != len(set(method_names)):
                raise type_link.TypeCheckError(
                    f"Duplicate method names in trait {t.name}",
                    module_id=module.module_id,
                    trait_name=t.name,
                )
            if len(t.assoc_types) != len(set(t.assoc_types)):
                raise type_link.TypeCheckError(
                    f"Duplicate associated types in trait {t.name}",
                    module_id=module.module_id,
                    trait_name=t.name,
                )
            for m in t.methods:
                for p in m.params:
                    _validate_no_dup_record_fields(p, module.module_id, trait_name=t.name)
                _validate_no_dup_record_fields(m.ret, module.module_id, trait_name=t.name)

        for t in module.traits:
            for st in t.supertraits:
                if st not in visible_traits:
                    raise type_link.TypeCheckError(
                        f"Unknown supertrait {st} on trait {t.name}",
                        module_id=module.module_id,
                        trait_name=t.name,
                    )

        all_traits = self._collect_closure_traits(module.module_id, modules)
        self._check_supertrait_cycles(module, all_traits)

        visible_impls = self._collect_closure_impls(module.module_id, modules)
        local_type_decls = set(module.type_decls)

        for trait_name, impl_list in visible_impls.items():
            for i in range(len(impl_list)):
                for j in range(i + 1, len(impl_list)):
                    probe = _TypeEnv(visible_impls, all_traits, module.module_id)
                    if probe.try_unify(
                        _freshen_type(impl_list[i].head, "__ov1_"),
                        _freshen_type(impl_list[j].head, "__ov2_"),
                    ):
                        raise type_link.TypeCheckError(
                            f"Overlapping implementations for trait {trait_name} in {module.module_id}",
                            module_id=module.module_id,
                            trait_name=trait_name,
                        )

        check_env = _TypeEnv(visible_impls, all_traits, module.module_id)
        for imp in module.impls:
            if imp.trait_name not in visible_traits:
                raise type_link.TypeCheckError(
                    f"Implementation for non-visible trait {imp.trait_name} in {module.module_id}",
                    module_id=module.module_id,
                    trait_name=imp.trait_name,
                )
            _validate_no_dup_record_fields(imp.head, module.module_id, trait_name=imp.trait_name)
            for b in imp.bounds:
                _validate_no_dup_record_fields(b.target, module.module_id, trait_name=imp.trait_name)
                if b.trait_name not in visible_traits:
                    raise type_link.TypeCheckError(
                        f"Unknown bound trait {b.trait_name} on impl {imp.trait_name}",
                        module_id=module.module_id,
                        trait_name=imp.trait_name,
                    )
            for _, assoc_ty in imp.assoc_bindings:
                _validate_no_dup_record_fields(assoc_ty, module.module_id, trait_name=imp.trait_name)

            is_local_trait = imp.trait_name in local_trait_names
            is_local_tcon = (
                isinstance(imp.head, type_link.TCon) and imp.head.name in local_type_decls
            )
            if not (is_local_trait or is_local_tcon):
                raise type_link.TypeCheckError(
                    f"Orphan trait implementation for {imp.trait_name} on {imp.head}",
                    module_id=module.module_id,
                    trait_name=imp.trait_name,
                )

            self._check_supertrait_entailment(imp, visible_traits[imp.trait_name], check_env)

        return visible_traits, all_traits, visible_impls

    def _check_supertrait_cycles(
        self,
        module: type_link.ModuleDef,
        all_traits: Mapping[str, type_link.TraitDef],
    ) -> None:
        state: dict[str, int] = {}

        def dfs(name: str) -> None:
            state[name] = 1
            for st in all_traits[name].supertraits:
                st_state = state.get(st, 0)
                if st_state == 1:
                    raise type_link.TypeCheckError(
                        f"Supertrait cycle involving {st} in {module.module_id}",
                        module_id=module.module_id,
                        trait_name=st,
                    )
                if st_state == 0:
                    dfs(st)
            state[name] = 2

        for t in module.traits:
            if state.get(t.name, 0) == 0:
                dfs(t.name)

    def _check_supertrait_entailment(
        self,
        impl: type_link.TraitImpl,
        trait_def: type_link.TraitDef,
        env: _TypeEnv,
    ) -> None:
        given: set[type_link.TraitConstraint] = set()
        for b in impl.bounds:
            norm_t = _canonical_sort_type(b.target)
            given.add(type_link.TraitConstraint(b.trait_name, norm_t))
            for anc in _all_supertraits(b.trait_name, env.all_traits):
                given.add(type_link.TraitConstraint(anc, norm_t))

        for st in trait_def.supertraits:
            matched_super: Optional[tuple[type_link.TraitImpl, dict[str, type_link.TypeTerm]]] = None
            for super_impl in env.visible_impls.get(st, ()):
                match_env: dict[str, type_link.TypeTerm] = {}
                if _pattern_match(super_impl.head, impl.head, match_env):
                    matched_super = (super_impl, match_env)
                    break
            if matched_super is None:
                raise type_link.TypeCheckError(
                    f"Missing supertrait {st} impl for {impl.trait_name} on {impl.head}",
                    module_id=env.module_id,
                    trait_name=impl.trait_name,
                )
            super_impl, match_env = matched_super
            for sb in super_impl.bounds:
                req = type_link.TraitConstraint(
                    sb.trait_name,
                    _subst_type(sb.target, match_env),
                )
                residuals = _discharge_constraint(req, env, 1, frozenset())
                for r in residuals:
                    norm_r = type_link.TraitConstraint(
                        r.trait_name,
                        _canonical_sort_type(r.target),
                    )
                    if norm_r not in given:
                        raise type_link.TypeCheckError(
                            f"Unsatisfied supertrait bound {norm_r} for {impl.trait_name}",
                            module_id=env.module_id,
                            trait_name=impl.trait_name,
                        )

    def _check_single_module(
        self,
        module: type_link.ModuleDef,
        modules: Mapping[str, type_link.ModuleDef],
        snapshots: Mapping[str, _CertifiedSnapshot],
    ) -> dict[str, type_link.Scheme]:
        visible_traits, all_traits, visible_impls = self._validate_module_traits_and_impls(
            module, modules
        )
        env = _TypeEnv(visible_impls, all_traits, module.module_id)

        binding_map = {b.name: b for b in module.bindings}
        binding_names = list(binding_map.keys())
        binding_set = set(binding_names)
        deps = {
            name: _free_expr_vars(binding_map[name].expr, frozenset()) & binding_set
            for name in binding_names
        }
        sccs = _tarjan_sccs(binding_names, deps)

        local_schemes: dict[str, type_link.Scheme] = {}
        exported_schemes: dict[str, type_link.Scheme] = {}

        for scc in sccs:
            mono_tvs = {name: env.fresh_tvar() for name in scc}
            scc_gamma = dict(local_schemes)
            for name, tv in mono_tvs.items():
                scc_gamma[name] = type_link.Scheme((), tv, ())

            all_cs: list[type_link.TraitConstraint] = []
            for name in scc:
                inferred_ty, cs = self._infer_expr(
                    binding_map[name].expr,
                    scc_gamma,
                    module,
                    snapshots,
                    visible_traits,
                    env,
                    name,
                )
                env.unify(inferred_ty, mono_tvs[name], binding_name=name)
                all_cs.extend(cs)

            ty_map = {name: env.normalize(mono_tvs[name]) for name in scc}
            reduced_all = _reduce_constraints(all_cs, env, binding_name=scc[0])

            if not all(_is_syntactic_value(binding_map[name].expr) for name in scc):
                for name in scc:
                    if _ftv(ty_map[name]):
                        raise type_link.TypeCheckError(
                            f"Value restriction violated for expansive binding {name} in {module.module_id}",
                            module_id=module.module_id,
                            binding_name=name,
                        )
                if reduced_all:
                    raise type_link.TypeCheckError(
                        f"Ungeneralized constraint on expansive binding {scc[0]} in {module.module_id}",
                        module_id=module.module_id,
                        binding_name=scc[0],
                        trait_name=reduced_all[0].trait_name,
                    )
                for name in scc:
                    scheme = _alpha_normalize_scheme(
                        type_link.Scheme((), ty_map[name], ()), all_traits
                    )
                    local_schemes[name] = scheme
                    exported_schemes[name] = scheme
                continue

            for name in scc:
                b_ftvs = _ftv(ty_map[name])
                for c in reduced_all:
                    if not (_ftv(c.target) <= b_ftvs):
                        raise type_link.TypeCheckError(
                            f"Ambiguous trait constraint {c.trait_name} on {name} in {module.module_id}",
                            module_id=module.module_id,
                            binding_name=name,
                            trait_name=c.trait_name,
                        )
                scheme = _alpha_normalize_scheme(
                    type_link.Scheme(tuple(sorted(b_ftvs)), ty_map[name], tuple(reduced_all)),
                    all_traits,
                )
                local_schemes[name] = scheme
                exported_schemes[name] = scheme

        return exported_schemes

    def _instantiate(
        self,
        scheme: type_link.Scheme,
        env: _TypeEnv,
    ) -> tuple[type_link.TypeTerm, list[type_link.TraitConstraint]]:
        mapping = {q: env.fresh_tvar() for q in scheme.quantified}
        body = env.normalize(_subst_type(scheme.body, mapping))
        cs = [
            type_link.TraitConstraint(c.trait_name, env.normalize(_subst_type(c.target, mapping)))
            for c in scheme.constraints
        ]
        return body, cs

    def _resolve_var_scheme(
        self,
        name: str,
        gamma: Mapping[str, type_link.Scheme],
        module: type_link.ModuleDef,
        snapshots: Mapping[str, _CertifiedSnapshot],
        cur_binding: str,
    ) -> type_link.Scheme:
        if "." in name:
            mod_id, b_name = name.split(".", 1)
            if mod_id not in module.imports:
                raise type_link.TypeCheckError(
                    f"Module {mod_id} is not directly imported by {module.module_id}",
                    module_id=module.module_id,
                    binding_name=cur_binding,
                )
            snap = snapshots[mod_id]
            if b_name not in snap.schemes:
                raise type_link.TypeCheckError(
                    f"Unknown binding {name} in {module.module_id}",
                    module_id=module.module_id,
                    binding_name=cur_binding,
                )
            return snap.schemes[b_name]

        if name in gamma:
            return gamma[name]
        for imp in module.imports:
            snap = snapshots[imp]
            if name in snap.schemes:
                return snap.schemes[name]
        raise type_link.TypeCheckError(
            f"Unbound identifier {name} in {module.module_id}",
            module_id=module.module_id,
            binding_name=cur_binding,
        )

    def _infer_expr(
        self,
        expr: type_link.Expr,
        gamma: Mapping[str, type_link.Scheme],
        module: type_link.ModuleDef,
        snapshots: Mapping[str, _CertifiedSnapshot],
        visible_traits: Mapping[str, type_link.TraitDef],
        env: _TypeEnv,
        cur_binding: str,
    ) -> tuple[type_link.TypeTerm, list[type_link.TraitConstraint]]:
        if isinstance(expr, type_link.Var):
            scheme = self._resolve_var_scheme(expr.name, gamma, module, snapshots, cur_binding)
            return self._instantiate(scheme, env)

        if isinstance(expr, type_link.Lit):
            return type_link.TCon(expr.kind, ()), []

        if isinstance(expr, type_link.Lam):
            param_tv = env.fresh_tvar()
            body_gamma = dict(gamma)
            body_gamma[expr.param] = type_link.Scheme((), param_tv, ())
            body_ty, body_cs = self._infer_expr(
                expr.body, body_gamma, module, snapshots, visible_traits, env, cur_binding
            )
            return type_link.TFun(env.normalize(param_tv), env.normalize(body_ty)), body_cs

        if isinstance(expr, type_link.App):
            func_ty, cs1 = self._infer_expr(
                expr.func, gamma, module, snapshots, visible_traits, env, cur_binding
            )
            arg_ty, cs2 = self._infer_expr(
                expr.arg, gamma, module, snapshots, visible_traits, env, cur_binding
            )
            ret_tv = env.fresh_tvar()
            env.unify(func_ty, type_link.TFun(arg_ty, ret_tv), binding_name=cur_binding)
            return env.normalize(ret_tv), cs1 + cs2

        if isinstance(expr, type_link.Let):
            val_ty, cs_val = self._infer_expr(
                expr.value, gamma, module, snapshots, visible_traits, env, cur_binding
            )
            norm_val_ty = env.normalize(val_ty)
            if _is_syntactic_value(expr.value):
                reduced_val_cs = _reduce_constraints(cs_val, env, binding_name=cur_binding)
                env_ftvs: set[str] = set()
                for sc in gamma.values():
                    sc_ftvs = _ftv(env.normalize(sc.body)) - set(sc.quantified)
                    env_ftvs.update(sc_ftvs)
                val_ftvs = _ftv(norm_val_ty)
                local_cs: list[type_link.TraitConstraint] = []
                outer_cs: list[type_link.TraitConstraint] = []
                for c in reduced_val_cs:
                    c_quant = _ftv(c.target) - env_ftvs
                    if c_quant:
                        if not (c_quant <= val_ftvs):
                            raise type_link.TypeCheckError(
                                f"Ambiguous constraint {c.trait_name} in let binding {expr.name}",
                                module_id=module.module_id,
                                binding_name=cur_binding,
                                trait_name=c.trait_name,
                            )
                        local_cs.append(c)
                    else:
                        outer_cs.append(c)
                quant = tuple(sorted(val_ftvs - env_ftvs))
                val_scheme = type_link.Scheme(quant, norm_val_ty, tuple(local_cs))
                body_gamma = dict(gamma)
                body_gamma[expr.name] = val_scheme
                body_ty, cs_body = self._infer_expr(
                    expr.body, body_gamma, module, snapshots, visible_traits, env, cur_binding
                )
                return body_ty, outer_cs + cs_body
            body_gamma = dict(gamma)
            body_gamma[expr.name] = type_link.Scheme((), norm_val_ty, ())
            body_ty, cs_body = self._infer_expr(
                expr.body, body_gamma, module, snapshots, visible_traits, env, cur_binding
            )
            return body_ty, cs_val + cs_body

        if isinstance(expr, type_link.Record):
            names = [k for k, _ in expr.fields]
            if len(names) != len(set(names)):
                raise type_link.TypeCheckError(
                    f"Duplicate record field names in expression in {module.module_id}",
                    module_id=module.module_id,
                    binding_name=cur_binding,
                )
            all_cs: list[type_link.TraitConstraint] = []
            field_tys: list[tuple[str, type_link.TypeTerm]] = []
            for fname, fexpr in expr.fields:
                fty, fcs = self._infer_expr(
                    fexpr, gamma, module, snapshots, visible_traits, env, cur_binding
                )
                field_tys.append((fname, fty))
                all_cs.extend(fcs)
            field_tys.sort(key=lambda kv: kv[0])
            return type_link.TRecord(tuple(field_tys)), all_cs

        if isinstance(expr, type_link.FieldAccess):
            target_ty, cs = self._infer_expr(
                expr.target, gamma, module, snapshots, visible_traits, env, cur_binding
            )
            norm_target = env.normalize(target_ty)
            if not isinstance(norm_target, type_link.TRecord):
                raise type_link.TypeCheckError(
                    f"Field access on non-record type {norm_target} in {module.module_id}",
                    module_id=module.module_id,
                    binding_name=cur_binding,
                )
            field_map = dict(norm_target.fields)
            if expr.field_name not in field_map:
                raise type_link.TypeCheckError(
                    f"Missing record field {expr.field_name} in {module.module_id}",
                    module_id=module.module_id,
                    binding_name=cur_binding,
                )
            return field_map[expr.field_name], cs

        assert isinstance(expr, type_link.TraitMethodCall)
        if expr.trait_name not in visible_traits:
            raise type_link.TypeCheckError(
                f"Trait {expr.trait_name} is not visible in {module.module_id}",
                module_id=module.module_id,
                binding_name=cur_binding,
                trait_name=expr.trait_name,
            )
        trait_def = visible_traits[expr.trait_name]
        method_sig: Optional[type_link.MethodSig] = None
        for ms in trait_def.methods:
            if ms.name == expr.method_name:
                method_sig = ms
                break
        if method_sig is None:
            raise type_link.TypeCheckError(
                f"Unknown method {expr.method_name} on trait {expr.trait_name}",
                module_id=module.module_id,
                binding_name=cur_binding,
                trait_name=expr.trait_name,
            )
        if len(expr.args) != len(method_sig.params):
            raise type_link.TypeCheckError(
                f"Arity mismatch calling {expr.trait_name}.{expr.method_name}",
                module_id=module.module_id,
                binding_name=cur_binding,
                trait_name=expr.trait_name,
            )
        recv_ty, all_cs = self._infer_expr(
            expr.receiver, gamma, module, snapshots, visible_traits, env, cur_binding
        )
        arg_tys: list[type_link.TypeTerm] = []
        for arg_expr in expr.args:
            aty, acs = self._infer_expr(
                arg_expr, gamma, module, snapshots, visible_traits, env, cur_binding
            )
            arg_tys.append(aty)
            all_cs.extend(acs)

        method_ftvs: set[str] = _ftv(method_sig.ret)
        for param_ty in method_sig.params:
            method_ftvs.update(_ftv(param_ty))
        method_ftvs.discard(trait_def.type_param)
        sub: dict[str, type_link.TypeTerm] = {trait_def.type_param: recv_ty}
        for tv_name in sorted(method_ftvs):
            sub[tv_name] = env.fresh_tvar()
        for param_ty, arg_ty in zip(method_sig.params, arg_tys):
            env.unify(_subst_type(param_ty, sub), arg_ty, binding_name=cur_binding)
        ret_ty = env.normalize(_subst_type(method_sig.ret, sub))
        all_cs.append(type_link.TraitConstraint(expr.trait_name, env.normalize(recv_ty)))
        return ret_ty, all_cs

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:43:17Z
# LAST_CHANGED: 2026-11-30T21:42:02Z
# CHANGES:
# - [2026-11-30T21:42:02Z] [kind:behavior] [Lines: NEW] Delta: Updated ~1 (_discharge_constraint)
# COVERAGE_AUDIT: 2026-11-30T21:42:02Z
# CROSS_QA_A_AUDIT: 2026-11-30T21:43:08Z
# CROSS_QA_B_AUDIT: 2026-11-30T21:43:17Z
# QA_AUDIT: 2026-11-30T21:42:02Z
# TEST_REQ_AUDIT: 2026-11-30T21:42:17Z
# --- END AUTOFAB METADATA ---

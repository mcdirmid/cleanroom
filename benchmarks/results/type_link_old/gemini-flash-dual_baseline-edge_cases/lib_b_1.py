# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_085316_gemini-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-22T08:53:16.299219+00:00
# Benchmark Task: type_link_old
# Model: gemini-flash (Tier 3)
# Methodology: dual_baseline
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,425,571
#   Cached Inbound Tokens:   30,764,102
#   Outbound Tokens:         417,088
#   Total Tokens:            32,606,761
#   Financial Cost ($USD):   $7.5738
#   Wall Clock Duration:     3825.24s
#   Step Latencies (s):      []
#   Role Execution Rounds:   cross_qa_a: 3, cross_qa_b: 2, dual_baseline_a: 3, dual_baseline_b: 3, dual_spec_qa_a: 4, dual_spec_qa_b: 4, edge_cases: 2 (Total: 21)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       47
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
    """Base contract error for incremental type linking operations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str

    def __str__(self) -> str:
        return self.message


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
        cycle: Ordered tuple of module identifiers forming the cycle.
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
    """Raised when Hindley-Milner type inference, unification, or binding lookup fails.

    Args:
        message: Diagnostic description of the error.
        module_id: Module identifier where the type error occurred.
        binding_name: Binding name associated with the error.
    """

    module_id: str
    binding_name: str


@data_type
@dataclass
class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, orphan rules, supertrait entailment, or overlap checks fail.

    Args:
        message: Diagnostic description of the error.
        module_id: Module identifier where the coherence error occurred.
        trait_name: Trait name associated with the error.
    """

    module_id: str
    trait_name: str


@data_type
@dataclass(frozen=True)
class TypeTerm:
    """Base algebraic type term in the Hindley-Milner type language."""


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
        checked_modules: Ordered tuple of module identifiers re-checked during this pass.
        skipped_modules: Ordered tuple of module identifiers skipped via early cutoff or clean state.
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

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T09:55:43Z
# LAST_CHANGED: 2026-11-22T09:55:43Z
# CHANGES:
# - [2026-11-22T09:55:43Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-22T09:55:43Z
# QA_AUDIT: 2026-11-22T09:55:43Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
from typing import Callable, Collection, Optional, Sequence
from support.lib.framework import operation, override
from support.lib.lifecycle import singleton, system
from . import type_link_old


_MAX_DISCHARGE_DEPTH = 32


@dataclass(frozen=True)
class _ModuleSnapshot:
    """Certified module state and canonical exported signature digest."""

    module_def: type_link_old.ModuleDef
    bindings: dict[str, type_link_old.Scheme]
    digest: tuple[object, ...]


class _FreshCounter:
    """Monotonic counter for generating fresh unification and freshened type variables."""

    def __init__(self, prefix: str = "_v") -> None:
        self._prefix = prefix
        self._next = 0

    def fresh_name(self) -> str:
        name = f"{self._prefix}{self._next}"
        self._next += 1
        return name

    def fresh_tvar(self) -> type_link_old.TVar:
        return type_link_old.TVar(self.fresh_name())


def _ftv(term: type_link_old.TypeTerm) -> set[str]:
    """Return free type variable names in a TypeTerm."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        result: set[str] = set()
        for arg in term.args:
            result.update(_ftv(arg))
        return result
    if isinstance(term, type_link_old.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link_old.TRecord):
        result = set()
        for _, field_ty in term.fields:
            result.update(_ftv(field_ty))
        return result
    assert isinstance(term, type_link_old.TProj)
    return _ftv(term.target)


def _ftv_constraints(constraints: Sequence[type_link_old.TraitConstraint]) -> set[str]:
    """Return free type variable names across a sequence of trait constraints."""
    result: set[str] = set()
    for constraint in constraints:
        result.update(_ftv(constraint.target))
    return result


def _ftv_scheme(scheme: type_link_old.Scheme) -> set[str]:
    """Return free type variable names in a Scheme."""
    bound = set(scheme.quantified)
    return (_ftv(scheme.body) | _ftv_constraints(scheme.constraints)) - bound


def _apply_subst(
    term: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
    visited: frozenset[str] = frozenset(),
) -> type_link_old.TypeTerm:
    """Apply a variable-to-term substitution homomorphically with self-binding guard."""
    if isinstance(term, type_link_old.TVar):
        replacement = subst.get(term.name)
        if replacement is None or replacement == term or term.name in visited:
            return term
        return _apply_subst(replacement, subst, visited | {term.name})
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_apply_subst(arg, subst, visited) for arg in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _apply_subst(term.param, subst, visited),
            _apply_subst(term.ret, subst, visited),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                (field_name, _apply_subst(field_ty, subst, visited))
                for field_name, field_ty in term.fields
            )
        )
    assert isinstance(term, type_link_old.TProj)
    return type_link_old.TProj(
        _apply_subst(term.target, subst, visited),
        term.trait_name,
        term.assoc_name,
    )


def _apply_subst_scheme(
    scheme: type_link_old.Scheme,
    subst: dict[str, type_link_old.TypeTerm],
) -> type_link_old.Scheme:
    """Apply substitution to a Scheme while respecting bound quantified variables."""
    if not subst:
        return scheme
    filtered = {k: v for k, v in subst.items() if k not in scheme.quantified}
    return type_link_old.Scheme(
        quantified=scheme.quantified,
        body=_apply_subst(scheme.body, filtered),
        constraints=tuple(
            type_link_old.TraitConstraint(c.trait_name, _apply_subst(c.target, filtered))
            for c in scheme.constraints
        ),
    )


def _has_duplicate_record_fields(term: type_link_old.TypeTerm) -> bool:
    """Check recursively whether any TRecord inside term declares duplicate field names."""
    if isinstance(term, type_link_old.TCon):
        return any(_has_duplicate_record_fields(arg) for arg in term.args)
    if isinstance(term, type_link_old.TFun):
        return _has_duplicate_record_fields(term.param) or _has_duplicate_record_fields(term.ret)
    if isinstance(term, type_link_old.TRecord):
        seen_names: set[str] = set()
        for field_name, field_ty in term.fields:
            if field_name in seen_names or _has_duplicate_record_fields(field_ty):
                return True
            seen_names.add(field_name)
        return False
    if isinstance(term, type_link_old.TProj):
        return _has_duplicate_record_fields(term.target)
    return False


def _canonicalize_record_fields(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Return term with all TRecord field tuples sorted by field name."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_canonicalize_record_fields(arg) for arg in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _canonicalize_record_fields(term.param),
            _canonicalize_record_fields(term.ret),
        )
    if isinstance(term, type_link_old.TRecord):
        sorted_fields = sorted(
            ((name, _canonicalize_record_fields(fty)) for name, fty in term.fields),
            key=lambda kv: kv[0],
        )
        return type_link_old.TRecord(tuple(sorted_fields))
    assert isinstance(term, type_link_old.TProj)
    return type_link_old.TProj(
        _canonicalize_record_fields(term.target),
        term.trait_name,
        term.assoc_name,
    )


def _match_pattern(
    pattern: type_link_old.TypeTerm,
    subject: type_link_old.TypeTerm,
    env: dict[str, type_link_old.TypeTerm],
) -> Optional[dict[str, type_link_old.TypeTerm]]:
    """One-way pattern match binding pattern TVars to structural parts of subject."""
    if isinstance(pattern, type_link_old.TVar):
        bound = env.get(pattern.name)
        if bound is not None:
            return env if bound == subject else None
        return {**env, pattern.name: subject}
    if isinstance(pattern, type_link_old.TCon) and isinstance(subject, type_link_old.TCon):
        if pattern.name != subject.name or len(pattern.args) != len(subject.args):
            return None
        cur_env: Optional[dict[str, type_link_old.TypeTerm]] = env
        for p_arg, s_arg in zip(pattern.args, subject.args):
            assert cur_env is not None
            cur_env = _match_pattern(p_arg, s_arg, cur_env)
            if cur_env is None:
                return None
        return cur_env
    if isinstance(pattern, type_link_old.TFun) and isinstance(subject, type_link_old.TFun):
        cur_env = _match_pattern(pattern.param, subject.param, env)
        if cur_env is None:
            return None
        return _match_pattern(pattern.ret, subject.ret, cur_env)
    if isinstance(pattern, type_link_old.TRecord) and isinstance(subject, type_link_old.TRecord):
        p_fields = sorted(pattern.fields, key=lambda kv: kv[0])
        s_fields = sorted(subject.fields, key=lambda kv: kv[0])
        if [k for k, _ in p_fields] != [k for k, _ in s_fields]:
            return None
        cur_env = env
        for (_, p_ty), (_, s_ty) in zip(p_fields, s_fields):
            assert cur_env is not None
            cur_env = _match_pattern(p_ty, s_ty, cur_env)
            if cur_env is None:
                return None
        return cur_env
    if isinstance(pattern, type_link_old.TProj) and isinstance(subject, type_link_old.TProj):
        if pattern.trait_name != subject.trait_name or pattern.assoc_name != subject.assoc_name:
            return None
        return _match_pattern(pattern.target, subject.target, env)
    return None


def _normalize_proj(
    term: type_link_old.TypeTerm,
    impls: Sequence[type_link_old.TraitImpl],
    seen: frozenset[tuple[type_link_old.TypeTerm, str, str]],
) -> type_link_old.TypeTerm:
    """Normalize associated type projections using visible TraitImpl assoc_bindings."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_normalize_proj(arg, impls, seen) for arg in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _normalize_proj(term.param, impls, seen),
            _normalize_proj(term.ret, impls, seen),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _normalize_proj(fty, impls, seen)) for name, fty in term.fields)
        )
    assert isinstance(term, type_link_old.TProj)
    norm_target = _normalize_proj(term.target, impls, seen)
    key = (norm_target, term.trait_name, term.assoc_name)
    if key in seen:
        return type_link_old.TProj(norm_target, term.trait_name, term.assoc_name)
    for impl in impls:
        if impl.trait_name != term.trait_name:
            continue
        matched = _match_pattern(_canonicalize_record_fields(impl.head), _canonicalize_record_fields(norm_target), {})
        if matched is not None:
            assoc_map = dict(impl.assoc_bindings)
            if term.assoc_name in assoc_map:
                substituted = _apply_subst(assoc_map[term.assoc_name], matched)
                return _normalize_proj(substituted, impls, seen | {key})
    return type_link_old.TProj(norm_target, term.trait_name, term.assoc_name)


def _try_unify(
    t1: type_link_old.TypeTerm,
    t2: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
    impls: Sequence[type_link_old.TraitImpl],
) -> Optional[dict[str, type_link_old.TypeTerm]]:
    """Attempt structural unification with occurs check and projection normalization."""
    s1 = _normalize_proj(_apply_subst(t1, subst), impls, frozenset())
    s2 = _normalize_proj(_apply_subst(t2, subst), impls, frozenset())
    if s1 == s2:
        return subst
    if isinstance(s1, type_link_old.TVar):
        if s1.name in _ftv(s2):
            return None
        return {**subst, s1.name: s2}
    if isinstance(s2, type_link_old.TVar):
        if s2.name in _ftv(s1):
            return None
        return {**subst, s2.name: s1}
    if isinstance(s1, type_link_old.TCon) and isinstance(s2, type_link_old.TCon):
        if s1.name != s2.name or len(s1.args) != len(s2.args):
            return None
        cur: Optional[dict[str, type_link_old.TypeTerm]] = subst
        for a1, a2 in zip(s1.args, s2.args):
            assert cur is not None
            cur = _try_unify(a1, a2, cur, impls)
            if cur is None:
                return None
        return cur
    if isinstance(s1, type_link_old.TFun) and isinstance(s2, type_link_old.TFun):
        cur = _try_unify(s1.param, s2.param, subst, impls)
        if cur is None:
            return None
        return _try_unify(s1.ret, s2.ret, cur, impls)
    if isinstance(s1, type_link_old.TRecord) and isinstance(s2, type_link_old.TRecord):
        f1 = sorted(s1.fields, key=lambda kv: kv[0])
        f2 = sorted(s2.fields, key=lambda kv: kv[0])
        if [k for k, _ in f1] != [k for k, _ in f2]:
            return None
        cur = subst
        for (_, v1), (_, v2) in zip(f1, f2):
            assert cur is not None
            cur = _try_unify(v1, v2, cur, impls)
            if cur is None:
                return None
        return cur
    if isinstance(s1, type_link_old.TProj) and isinstance(s2, type_link_old.TProj):
        if s1.trait_name != s2.trait_name or s1.assoc_name != s2.assoc_name:
            return None
        return _try_unify(s1.target, s2.target, subst, impls)
    return None


def _freshen_term(term: type_link_old.TypeTerm, prefix: str) -> type_link_old.TypeTerm:
    """Rename all type variables in term with a distinct prefix."""
    mapping: dict[str, type_link_old.TypeTerm] = {
        name: type_link_old.TVar(f"{prefix}{name}") for name in sorted(_ftv(term))
    }
    return _apply_subst(term, mapping)


def _collect_preorder_tvars(
    term: type_link_old.TypeTerm,
    quantified: set[str],
    renaming: dict[str, str],
) -> None:
    """Assign canonical t0, t1, ... names in first-appearance pre-order."""
    if isinstance(term, type_link_old.TVar):
        if term.name in quantified and term.name not in renaming:
            renaming[term.name] = f"t{len(renaming)}"
        return
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _collect_preorder_tvars(arg, quantified, renaming)
        return
    if isinstance(term, type_link_old.TFun):
        _collect_preorder_tvars(term.param, quantified, renaming)
        _collect_preorder_tvars(term.ret, quantified, renaming)
        return
    if isinstance(term, type_link_old.TRecord):
        for _, field_ty in term.fields:
            _collect_preorder_tvars(field_ty, quantified, renaming)
        return
    assert isinstance(term, type_link_old.TProj)
    _collect_preorder_tvars(term.target, quantified, renaming)


def _term_sort_key(term: type_link_old.TypeTerm) -> tuple[object, ...]:
    """Deterministic structural sort key for canonicalized TypeTerm ordering."""
    if isinstance(term, type_link_old.TVar):
        return (0, term.name)
    if isinstance(term, type_link_old.TCon):
        return (1, term.name, tuple(_term_sort_key(a) for a in term.args))
    if isinstance(term, type_link_old.TFun):
        return (2, _term_sort_key(term.param), _term_sort_key(term.ret))
    if isinstance(term, type_link_old.TRecord):
        return (3, tuple((k, _term_sort_key(v)) for k, v in term.fields))
    assert isinstance(term, type_link_old.TProj)
    return (4, _term_sort_key(term.target), term.trait_name, term.assoc_name)


def _alpha_normalize_scheme(
    quantified_vars: set[str],
    body: type_link_old.TypeTerm,
    constraints: Sequence[type_link_old.TraitConstraint],
) -> type_link_old.Scheme:
    """Canonicalize record fields, sort constraints, and rename quantified vars to t0, t1, ..."""
    canon_body = _canonicalize_record_fields(body)
    canon_constraints = [
        type_link_old.TraitConstraint(c.trait_name, _canonicalize_record_fields(c.target))
        for c in constraints
    ]
    canon_constraints.sort(key=lambda c: (c.trait_name, _term_sort_key(c.target)))

    renaming: dict[str, str] = {}
    _collect_preorder_tvars(canon_body, quantified_vars, renaming)
    for c in canon_constraints:
        _collect_preorder_tvars(c.target, quantified_vars, renaming)

    subst: dict[str, type_link_old.TypeTerm] = {k: type_link_old.TVar(v) for k, v in renaming.items()}
    norm_body = _apply_subst(canon_body, subst)
    norm_constraints = [
        type_link_old.TraitConstraint(c.trait_name, _apply_subst(c.target, subst))
        for c in canon_constraints
    ]
    norm_constraints.sort(key=lambda c: (c.trait_name, _term_sort_key(c.target)))

    ordered_quantified = tuple(f"t{i}" for i in range(len(renaming)))
    return type_link_old.Scheme(
        quantified=ordered_quantified,
        body=norm_body,
        constraints=tuple(norm_constraints),
    )


def _alpha_normalize_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Alpha-normalize all free variables in a standalone TypeTerm (such as TraitImpl.head)."""
    canon = _canonicalize_record_fields(term)
    renaming: dict[str, str] = {}
    _collect_preorder_tvars(canon, _ftv(canon), renaming)
    subst: dict[str, type_link_old.TypeTerm] = {k: type_link_old.TVar(v) for k, v in renaming.items()}
    return _apply_subst(canon, subst)


def _canonicalize_trait_def(tdef: type_link_old.TraitDef) -> tuple[object, ...]:
    """Build a canonical digest representation of a TraitDef."""
    methods = tuple(
        (
            m.name,
            tuple(_alpha_normalize_term(p) for p in m.params),
            _alpha_normalize_term(m.ret),
        )
        for m in sorted(tdef.methods, key=lambda sig: sig.name)
    )
    return (
        tdef.name,
        tdef.type_param,
        tuple(sorted(tdef.supertraits)),
        methods,
        tuple(sorted(tdef.assoc_types)),
    )


def _compute_digest(
    module: type_link_old.ModuleDef,
    exported_bindings: dict[str, type_link_old.Scheme],
) -> tuple[object, ...]:
    """Compute canonical exported signature digest for early-cutoff comparison."""
    binding_entries = tuple(sorted(exported_bindings.items(), key=lambda kv: kv[0]))
    type_decl_entries = tuple(sorted(module.type_decls))
    trait_entries = tuple(
        _canonicalize_trait_def(t) for t in sorted(module.traits, key=lambda tr: tr.name)
    )
    impl_entries = tuple(
        sorted(
            ((imp.trait_name, _alpha_normalize_term(imp.head)) for imp in module.impls),
            key=lambda entry: (entry[0], _term_sort_key(entry[1])),
        )
    )
    return (binding_entries, type_decl_entries, trait_entries, impl_entries)


def _is_syntactic_value(expr: type_link_old.Expr) -> bool:
    """Return whether expr is a syntactic value under the HM value restriction."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_syntactic_value(field_expr) for _, field_expr in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _extract_local_binding_deps(
    expr: type_link_old.Expr,
    bound_vars: frozenset[str],
    module_binding_names: set[str],
    deps: set[str],
) -> None:
    """Collect free unqualified Var references to top-level bindings in the same module."""
    if isinstance(expr, type_link_old.Var):
        if "." not in expr.name and expr.name not in bound_vars and expr.name in module_binding_names:
            deps.add(expr.name)
        return
    if isinstance(expr, type_link_old.Lit):
        return
    if isinstance(expr, type_link_old.Lam):
        _extract_local_binding_deps(expr.body, bound_vars | {expr.param}, module_binding_names, deps)
        return
    if isinstance(expr, type_link_old.App):
        _extract_local_binding_deps(expr.func, bound_vars, module_binding_names, deps)
        _extract_local_binding_deps(expr.arg, bound_vars, module_binding_names, deps)
        return
    if isinstance(expr, type_link_old.Let):
        _extract_local_binding_deps(expr.value, bound_vars, module_binding_names, deps)
        _extract_local_binding_deps(expr.body, bound_vars | {expr.name}, module_binding_names, deps)
        return
    if isinstance(expr, type_link_old.Record):
        for _, field_expr in expr.fields:
            _extract_local_binding_deps(field_expr, bound_vars, module_binding_names, deps)
        return
    if isinstance(expr, type_link_old.FieldAccess):
        _extract_local_binding_deps(expr.target, bound_vars, module_binding_names, deps)
        return
    assert isinstance(expr, type_link_old.TraitMethodCall)
    _extract_local_binding_deps(expr.receiver, bound_vars, module_binding_names, deps)
    for arg in expr.args:
        _extract_local_binding_deps(arg, bound_vars, module_binding_names, deps)


def _tarjan_sccs(bindings: Sequence[type_link_old.BindingDef]) -> list[list[type_link_old.BindingDef]]:
    """Partition module bindings into dependency-first strongly connected components."""
    by_name = {b.name: b for b in bindings}
    ordered_names = [b.name for b in bindings]
    module_binding_names = set(ordered_names)

    adj: dict[str, list[str]] = {}
    for b in bindings:
        dep_set: set[str] = set()
        _extract_local_binding_deps(b.expr, frozenset(), module_binding_names, dep_set)
        adj[b.name] = [n for n in ordered_names if n in dep_set]

    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    sccs: list[list[type_link_old.BindingDef]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)

        for dep in adj[node]:
            if dep not in indices:
                strongconnect(dep)
                lowlink[node] = min(lowlink[node], lowlink[dep])
            elif dep in on_stack:
                lowlink[node] = min(lowlink[node], indices[dep])

        if lowlink[node] == indices[node]:
            scc: list[type_link_old.BindingDef] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                scc.append(by_name[member])
                if member == node:
                    break
            sccs.append(scc)

    for name in ordered_names:
        if name not in indices:
            strongconnect(name)

    return sccs


def _toposort_or_cycle(modules: dict[str, type_link_old.ModuleDef]) -> list[str]:
    """Return dependency-first topological order or raise ModuleDependencyCycleError."""
    in_degree: dict[str, int] = {mid: 0 for mid in modules}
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
        cur = heapq.heappop(heap)
        order.append(cur)
        for dep in sorted(dependents[cur]):
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                heapq.heappush(heap, dep)

    if len(order) == len(modules):
        return order

    # Find an explicit directed dependency cycle among remaining nodes.
    remaining = {mid for mid in modules if mid not in set(order)}
    path: list[str] = []
    pos: dict[str, int] = {}
    cur = min(remaining)
    while cur not in pos:
        pos[cur] = len(path)
        path.append(cur)
        cur = next(imp for imp in modules[cur].imports if imp in remaining)
    cycle = tuple(path[pos[cur]:] + [cur])
    raise type_link_old.ModuleDependencyCycleError(
        message=f"Module dependency cycle detected: {' -> '.join(cycle)}",
        cycle=cycle,
    )


def _mark_transitive_dependents_unchecked(
    root_id: str,
    modules: dict[str, type_link_old.ModuleDef],
    checked: dict[str, bool],
) -> None:
    """Mark root_id and all transitive reverse-dependents unchecked."""
    reverse_deps: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid, mod in modules.items():
        for imp in mod.imports:
            if imp in reverse_deps:
                reverse_deps[imp].append(mid)

    stack = [root_id]
    visited: set[str] = set()
    while stack:
        cur = stack.pop()
        if cur in visited:
            continue
        visited.add(cur)
        checked[cur] = False
        stack.extend(reverse_deps.get(cur, ()))


def _collect_transitive_closure_ids(
    module_id: str,
    modules: dict[str, type_link_old.ModuleDef],
) -> list[str]:
    """Return deduplicated module identifiers in module_id's transitive import closure."""
    visited: set[str] = set()
    ordered: list[str] = []

    def visit(mid: str) -> None:
        if mid in visited:
            return
        visited.add(mid)
        for imp in modules[mid].imports:
            visit(imp)
        ordered.append(mid)

    visit(module_id)
    return ordered


def _collect_visible_traits(
    module: type_link_old.ModuleDef,
    modules: dict[str, type_link_old.ModuleDef],
    check_conflicts: bool = False,
) -> dict[str, type_link_old.TraitDef]:
    """Collect TraitDefs declared locally or in direct imports."""
    traits: dict[str, type_link_old.TraitDef] = {}
    for imp_id in dict.fromkeys(module.imports):
        for tdef in modules[imp_id].traits:
            traits[tdef.name] = tdef
    for tdef in module.traits:
        if check_conflicts and tdef.name in traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Duplicate or conflicting trait definition: {tdef.name}",
                module_id=module.module_id,
                trait_name=tdef.name,
            )
        traits[tdef.name] = tdef
    return traits


def _collect_closure_traits(
    closure_ids: Sequence[str],
    modules: dict[str, type_link_old.ModuleDef],
) -> dict[str, type_link_old.TraitDef]:
    """Collect TraitDefs across transitive closure for supertrait traversal."""
    traits: dict[str, type_link_old.TraitDef] = {}
    for mid in closure_ids:
        for tdef in modules[mid].traits:
            traits[tdef.name] = tdef
    return traits


def _collect_closure_impls(
    closure_ids: Sequence[str],
    modules: dict[str, type_link_old.ModuleDef],
) -> list[type_link_old.TraitImpl]:
    """Collect all TraitImpls across the deduplicated transitive import closure."""
    impls: list[type_link_old.TraitImpl] = []
    for mid in closure_ids:
        impls.extend(modules[mid].impls)
    return impls


def _is_supertrait(
    candidate_super: str,
    trait_name: str,
    all_traits: dict[str, type_link_old.TraitDef],
) -> bool:
    """Return whether candidate_super is a strict transitive supertrait of trait_name."""
    visited: set[str] = set()
    stack = list(all_traits[trait_name].supertraits) if trait_name in all_traits else []
    while stack:
        cur = stack.pop()
        if cur == candidate_super:
            return True
        if cur in visited:
            continue
        visited.add(cur)
        stack.extend(all_traits[cur].supertraits)
    return False


def _entails_bound(
    needed: type_link_old.TraitConstraint,
    assumed_bounds: tuple[type_link_old.TraitConstraint, ...],
    closure_impls: Sequence[type_link_old.TraitImpl],
    all_traits: dict[str, type_link_old.TraitDef],
    depth: int,
    active: frozenset[type_link_old.TraitConstraint],
) -> bool:
    """Verify whether needed is entailed by assumed_bounds or visible TraitImpls."""
    norm_target = _normalize_proj(needed.target, closure_impls, frozenset())
    norm_needed = type_link_old.TraitConstraint(needed.trait_name, norm_target)
    for assumed in assumed_bounds:
        norm_assumed_target = _normalize_proj(assumed.target, closure_impls, frozenset())
        if norm_assumed_target == norm_target:
            if assumed.trait_name == norm_needed.trait_name or _is_supertrait(
                norm_needed.trait_name, assumed.trait_name, all_traits
            ):
                return True

    if norm_needed in active or depth > _MAX_DISCHARGE_DEPTH:
        return False

    for imp in closure_impls:
        if imp.trait_name != norm_needed.trait_name:
            continue
        f_head = _freshen_term(imp.head, "__sup_")
        matched = _match_pattern(
            _canonicalize_record_fields(f_head),
            _canonicalize_record_fields(norm_target),
            {},
        )
        if matched is None:
            continue
        sub_ok = True
        for sub_bound in imp.bounds:
            f_sub = _freshen_term(sub_bound.target, "__sup_")
            sub_target = _apply_subst(f_sub, matched)
            if not _entails_bound(
                type_link_old.TraitConstraint(sub_bound.trait_name, sub_target),
                assumed_bounds,
                closure_impls,
                all_traits,
                depth + 1,
                active | {norm_needed},
            ):
                sub_ok = False
                break
        if sub_ok:
            return True
    return False


def _validate_traits_and_impls(
    module: type_link_old.ModuleDef,
    visible_traits: dict[str, type_link_old.TraitDef],
    closure_traits: dict[str, type_link_old.TraitDef],
    closure_impls: Sequence[type_link_old.TraitImpl],
) -> None:
    """Validate trait definitions, supertrait acyclicity, orphan rules, overlap, and supertrait entailment."""
    local_trait_names = {t.name for t in module.traits}
    local_type_decls = set(module.type_decls)

    for tdef in module.traits:
        method_names: set[str] = set()
        for msig in tdef.methods:
            if msig.name in method_names:
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate method {msig.name} in trait {tdef.name}",
                    module_id=module.module_id,
                    trait_name=tdef.name,
                )
            method_names.add(msig.name)
            for param_ty in msig.params:
                if _has_duplicate_record_fields(param_ty):
                    raise type_link_old.TraitCoherenceError(
                        message=f"Duplicate record fields in method {msig.name} of trait {tdef.name}",
                        module_id=module.module_id,
                        trait_name=tdef.name,
                    )
            if _has_duplicate_record_fields(msig.ret):
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate record fields in return type of {msig.name} in trait {tdef.name}",
                    module_id=module.module_id,
                    trait_name=tdef.name,
                )

        assoc_names: set[str] = set()
        for assoc_name in tdef.assoc_types:
            if assoc_name in assoc_names:
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate associated type {assoc_name} in trait {tdef.name}",
                    module_id=module.module_id,
                    trait_name=tdef.name,
                )
            assoc_names.add(assoc_name)

        for sup_name in tdef.supertraits:
            if sup_name not in visible_traits:
                raise type_link_old.TraitCoherenceError(
                    message=f"Unknown or non-visible supertrait {sup_name} for trait {tdef.name}",
                    module_id=module.module_id,
                    trait_name=tdef.name,
                )

    # Check supertrait acyclicity among locally declared traits.
    visit_state: dict[str, int] = {}

    def check_trait_cycle(tname: str) -> None:
        visit_state[tname] = 1
        for sup in visible_traits[tname].supertraits:
            st = visit_state.get(sup, 0)
            if st == 1:
                raise type_link_old.TraitCoherenceError(
                    message=f"Supertrait cycle involving {sup}",
                    module_id=module.module_id,
                    trait_name=tname,
                )
            if st == 0 and sup in local_trait_names:
                check_trait_cycle(sup)
        visit_state[tname] = 2

    for tname in sorted(local_trait_names):
        if visit_state.get(tname, 0) == 0:
            check_trait_cycle(tname)

    # Validate each local TraitImpl.
    for impl in module.impls:
        if impl.trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Trait {impl.trait_name} is not visible in module {module.module_id}",
                module_id=module.module_id,
                trait_name=impl.trait_name,
            )
        if _has_duplicate_record_fields(impl.head):
            raise type_link_old.TraitCoherenceError(
                message=f"Duplicate record fields in impl head for trait {impl.trait_name}",
                module_id=module.module_id,
                trait_name=impl.trait_name,
            )
        for bound in impl.bounds:
            if bound.trait_name not in visible_traits:
                raise type_link_old.TraitCoherenceError(
                    message=f"Trait bound {bound.trait_name} is not visible in module {module.module_id}",
                    module_id=module.module_id,
                    trait_name=impl.trait_name,
                )
            if _has_duplicate_record_fields(bound.target):
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate record fields in impl bound for trait {impl.trait_name}",
                    module_id=module.module_id,
                    trait_name=impl.trait_name,
                )
        for _, assoc_ty in impl.assoc_bindings:
            if _has_duplicate_record_fields(assoc_ty):
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate record fields in assoc binding for trait {impl.trait_name}",
                    module_id=module.module_id,
                    trait_name=impl.trait_name,
                )

        # Orphan rule: trait must be local OR outermost head constructor must be a local TCon.
        has_local_trait = impl.trait_name in local_trait_names
        has_local_tcon = isinstance(impl.head, type_link_old.TCon) and impl.head.name in local_type_decls
        if not has_local_trait and not has_local_tcon:
            raise type_link_old.TraitCoherenceError(
                message=f"Orphan impl for foreign trait {impl.trait_name} and non-local head",
                module_id=module.module_id,
                trait_name=impl.trait_name,
            )

        # Bounded supertrait entailment.
        trait_def = visible_traits[impl.trait_name]
        for sup_name in trait_def.supertraits:
            entailed_super = False
            for sup_impl in closure_impls:
                if sup_impl.trait_name != sup_name:
                    continue
                f_sup_head = _freshen_term(sup_impl.head, "__m_")
                matched = _match_pattern(
                    _canonicalize_record_fields(f_sup_head),
                    _canonicalize_record_fields(impl.head),
                    {},
                )
                if matched is None:
                    continue
                all_bounds_ok = True
                for req_bound in sup_impl.bounds:
                    f_req = _freshen_term(req_bound.target, "__m_")
                    needed_target = _apply_subst(f_req, matched)
                    needed = type_link_old.TraitConstraint(req_bound.trait_name, needed_target)
                    if not _entails_bound(
                        needed,
                        impl.bounds,
                        closure_impls,
                        closure_traits,
                        0,
                        frozenset(),
                    ):
                        all_bounds_ok = False
                        break
                if all_bounds_ok:
                    entailed_super = True
                    break
            if not entailed_super:
                raise type_link_old.TraitCoherenceError(
                    message=f"Impl for {impl.trait_name} fails supertrait entailment for {sup_name}",
                    module_id=module.module_id,
                    trait_name=impl.trait_name,
                )

    # Non-overlapping head check across the visible transitive closure.
    for i in range(len(closure_impls)):
        imp_i = closure_impls[i]
        for j in range(i + 1, len(closure_impls)):
            imp_j = closure_impls[j]
            if imp_i.trait_name != imp_j.trait_name:
                continue
            head_i = _freshen_term(imp_i.head, "__lhs_")
            head_j = _freshen_term(imp_j.head, "__rhs_")
            if _try_unify(head_i, head_j, {}, closure_impls) is not None:
                raise type_link_old.TraitCoherenceError(
                    message=f"Overlapping trait implementations for {imp_i.trait_name}",
                    module_id=module.module_id,
                    trait_name=imp_i.trait_name,
                )


def _reduce_constraints(
    constraints: Sequence[type_link_old.TraitConstraint],
    subst: dict[str, type_link_old.TypeTerm],
    closure_impls: Sequence[type_link_old.TraitImpl],
    closure_traits: dict[str, type_link_old.TraitDef],
    module_id: str,
) -> list[type_link_old.TraitConstraint]:
    """Discharge concrete constraints recursively and drop supertrait-subsumed bounds."""

    def reduce_one(
        c: type_link_old.TraitConstraint,
        depth: int,
        active: frozenset[type_link_old.TraitConstraint],
    ) -> list[type_link_old.TraitConstraint]:
        norm_target = _normalize_proj(c.target, closure_impls, frozenset())
        norm_c = type_link_old.TraitConstraint(c.trait_name, norm_target)
        if norm_c in active:
            raise type_link_old.TraitCoherenceError(
                message=f"Cyclic trait constraint discharge for {norm_c.trait_name}",
                module_id=module_id,
                trait_name=norm_c.trait_name,
            )
        if depth > _MAX_DISCHARGE_DEPTH:
            raise type_link_old.TraitCoherenceError(
                message=f"Trait constraint discharge exceeded depth {_MAX_DISCHARGE_DEPTH} for {norm_c.trait_name}",
                module_id=module_id,
                trait_name=norm_c.trait_name,
            )
        for imp in closure_impls:
            if imp.trait_name != norm_c.trait_name:
                continue
            f_head = _freshen_term(imp.head, "__red_")
            matched = _match_pattern(
                _canonicalize_record_fields(f_head),
                _canonicalize_record_fields(norm_target),
                {},
            )
            if matched is None:
                continue
            sub_results: list[type_link_old.TraitConstraint] = []
            for bound in imp.bounds:
                f_bound = _freshen_term(bound.target, "__red_")
                sub_target = _apply_subst(f_bound, matched)
                sub_results.extend(
                    reduce_one(
                        type_link_old.TraitConstraint(bound.trait_name, sub_target),
                        depth + 1,
                        active | {norm_c},
                    )
                )
            return sub_results

        if _ftv(norm_target):
            return [norm_c]

        raise type_link_old.TraitCoherenceError(
            message=f"Unsatisfied trait constraint {norm_c.trait_name} for {norm_target}",
            module_id=module_id,
            trait_name=norm_c.trait_name,
        )

    reduced: list[type_link_old.TraitConstraint] = []
    for raw in constraints:
        applied = type_link_old.TraitConstraint(raw.trait_name, _apply_subst(raw.target, subst))
        reduced.extend(reduce_one(applied, 0, frozenset()))

    # Deduplicate and drop supertrait-subsumed constraints on the same target.
    unique: list[type_link_old.TraitConstraint] = []
    for c in reduced:
        canon_c = type_link_old.TraitConstraint(c.trait_name, _canonicalize_record_fields(c.target))
        if canon_c not in unique:
            unique.append(canon_c)

    kept: list[type_link_old.TraitConstraint] = []
    for c in unique:
        subsumed = any(
            other.target == c.target
            and other.trait_name != c.trait_name
            and _is_supertrait(c.trait_name, other.trait_name, closure_traits)
            for other in unique
        )
        if not subsumed:
            kept.append(c)
    return kept


def _instantiate_scheme(
    scheme: type_link_old.Scheme,
    counter: _FreshCounter,
    constraints_out: list[type_link_old.TraitConstraint],
) -> type_link_old.TypeTerm:
    """Instantiate a polymorphic Scheme with fresh unification variables."""
    if not scheme.quantified:
        constraints_out.extend(scheme.constraints)
        return scheme.body
    mapping: dict[str, type_link_old.TypeTerm] = {
        q: counter.fresh_tvar() for q in scheme.quantified
    }
    for c in scheme.constraints:
        constraints_out.append(
            type_link_old.TraitConstraint(c.trait_name, _apply_subst(c.target, mapping))
        )
    return _apply_subst(scheme.body, mapping)


def _env_ftv(
    env: dict[str, type_link_old.Scheme],
    subst: dict[str, type_link_old.TypeTerm],
) -> set[str]:
    """Return free type variables across all schemes in env under current subst."""
    result: set[str] = set()
    for scheme in env.values():
        result.update(_ftv_scheme(_apply_subst_scheme(scheme, subst)))
    return result


def _check_module(
    module: type_link_old.ModuleDef,
    modules: dict[str, type_link_old.ModuleDef],
    snapshots: dict[str, _ModuleSnapshot],
) -> _ModuleSnapshot:
    """Verify trait coherence and Hindley-Milner types for a single module."""
    closure_ids = _collect_transitive_closure_ids(module.module_id, modules)
    visible_traits = _collect_visible_traits(module, modules, check_conflicts=True)
    closure_traits = _collect_closure_traits(closure_ids, modules)
    closure_impls = _collect_closure_impls(closure_ids, modules)

    _validate_traits_and_impls(module, visible_traits, closure_traits, closure_impls)

    imported_bindings: dict[str, dict[str, type_link_old.Scheme]] = {
        imp_id: snapshots[imp_id].bindings for imp_id in module.imports
    }

    counter = _FreshCounter("_t")
    subst: dict[str, type_link_old.TypeTerm] = {}
    module_env: dict[str, type_link_old.Scheme] = {}
    exported_bindings: dict[str, type_link_old.Scheme] = {}

    def unify_or_error(
        t1: type_link_old.TypeTerm,
        t2: type_link_old.TypeTerm,
        binding_name: str,
    ) -> None:
        nonlocal subst
        next_subst = _try_unify(t1, t2, subst, closure_impls)
        if next_subst is None:
            raise type_link_old.TypeCheckError(
                message=f"Cannot unify { _apply_subst(t1, subst) } with { _apply_subst(t2, subst) }",
                module_id=module.module_id,
                binding_name=binding_name,
            )
        subst = next_subst

    def lookup_var(
        var_name: str,
        env: dict[str, type_link_old.Scheme],
        binding_name: str,
    ) -> type_link_old.Scheme:
        if "." in var_name:
            mod_id, target_name = var_name.split(".", 1)
            if mod_id not in imported_bindings or target_name not in imported_bindings[mod_id]:
                raise type_link_old.TypeCheckError(
                    message=f"Unknown qualified binding {var_name}",
                    module_id=module.module_id,
                    binding_name=binding_name,
                )
            return imported_bindings[mod_id][target_name]
        if var_name in env:
            return env[var_name]
        for imp_id in module.imports:
            if var_name in imported_bindings[imp_id]:
                return imported_bindings[imp_id][var_name]
        raise type_link_old.TypeCheckError(
            message=f"Unbound variable {var_name}",
            module_id=module.module_id,
            binding_name=binding_name,
        )

    def infer(
        expr: type_link_old.Expr,
        env: dict[str, type_link_old.Scheme],
        constraints_out: list[type_link_old.TraitConstraint],
        binding_name: str,
    ) -> type_link_old.TypeTerm:
        if isinstance(expr, type_link_old.Lit):
            if expr.kind not in ("Int", "Bool", "Str"):
                raise type_link_old.TypeCheckError(
                    message=f"Unknown literal scalar kind: {expr.kind}",
                    module_id=module.module_id,
                    binding_name=binding_name,
                )
            return type_link_old.TCon(expr.kind, ())
        if isinstance(expr, type_link_old.Var):
            scheme = lookup_var(expr.name, env, binding_name)
            return _instantiate_scheme(scheme, counter, constraints_out)
        if isinstance(expr, type_link_old.Lam):
            param_ty = counter.fresh_tvar()
            inner_env = {**env, expr.param: type_link_old.Scheme((), param_ty, ())}
            ret_ty = infer(expr.body, inner_env, constraints_out, binding_name)
            return type_link_old.TFun(_apply_subst(param_ty, subst), ret_ty)
        if isinstance(expr, type_link_old.App):
            func_ty = infer(expr.func, env, constraints_out, binding_name)
            arg_ty = infer(expr.arg, env, constraints_out, binding_name)
            ret_ty = counter.fresh_tvar()
            unify_or_error(func_ty, type_link_old.TFun(arg_ty, ret_ty), binding_name)
            return _apply_subst(ret_ty, subst)
        if isinstance(expr, type_link_old.Let):
            val_constraints: list[type_link_old.TraitConstraint] = []
            val_ty = infer(expr.value, env, val_constraints, binding_name)
            applied_val_ty = _normalize_proj(_apply_subst(val_ty, subst), closure_impls, frozenset())
            if _is_syntactic_value(expr.value):
                outer_ftv = _env_ftv(env, subst)
                reduced_val = _reduce_constraints(
                    val_constraints, subst, closure_impls, closure_traits, module.module_id
                )
                val_ftv = _ftv(applied_val_ty)
                gen_vars = (val_ftv | _ftv_constraints(reduced_val)) - outer_ftv
                scheme_constraints: list[type_link_old.TraitConstraint] = []
                for c in reduced_val:
                    c_ftv = _ftv(c.target)
                    if c_ftv & gen_vars:
                        for v in c_ftv:
                            if v in gen_vars and v not in val_ftv:
                                raise type_link_old.TraitCoherenceError(
                                    message=f"Ambiguous trait constraint {c.trait_name} on variable {v}",
                                    module_id=module.module_id,
                                    trait_name=c.trait_name,
                                )
                        scheme_constraints.append(c)
                    else:
                        constraints_out.append(c)
                let_scheme = type_link_old.Scheme(
                    quantified=tuple(sorted(gen_vars)),
                    body=applied_val_ty,
                    constraints=tuple(scheme_constraints),
                )
            else:
                constraints_out.extend(val_constraints)
                let_scheme = type_link_old.Scheme((), applied_val_ty, ())
            inner_env = {**env, expr.name: let_scheme}
            return infer(expr.body, inner_env, constraints_out, binding_name)
        if isinstance(expr, type_link_old.Record):
            seen_fields: set[str] = set()
            inferred_fields: list[tuple[str, type_link_old.TypeTerm]] = []
            for field_name, field_expr in expr.fields:
                if field_name in seen_fields:
                    raise type_link_old.TypeCheckError(
                        message=f"Duplicate record field {field_name}",
                        module_id=module.module_id,
                        binding_name=binding_name,
                    )
                seen_fields.add(field_name)
                field_ty = infer(field_expr, env, constraints_out, binding_name)
                inferred_fields.append((field_name, field_ty))
            return type_link_old.TRecord(tuple(inferred_fields))
        if isinstance(expr, type_link_old.FieldAccess):
            target_ty = infer(expr.target, env, constraints_out, binding_name)
            resolved_target = _normalize_proj(_apply_subst(target_ty, subst), closure_impls, frozenset())
            if not isinstance(resolved_target, type_link_old.TRecord):
                raise type_link_old.TypeCheckError(
                    message=f"Field access .{expr.field_name} requires a record type",
                    module_id=module.module_id,
                    binding_name=binding_name,
                )
            field_map = dict(resolved_target.fields)
            if expr.field_name not in field_map:
                raise type_link_old.TypeCheckError(
                    message=f"Missing record field .{expr.field_name}",
                    module_id=module.module_id,
                    binding_name=binding_name,
                )
            return field_map[expr.field_name]

        assert isinstance(expr, type_link_old.TraitMethodCall)
        if expr.trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Unknown or non-visible trait {expr.trait_name} in method call",
                module_id=module.module_id,
                trait_name=expr.trait_name,
            )
        tdef = visible_traits[expr.trait_name]
        method_sig: Optional[type_link_old.MethodSig] = None
        for sig in tdef.methods:
            if sig.name == expr.method_name:
                method_sig = sig
                break
        if method_sig is None:
            raise type_link_old.TypeCheckError(
                message=f"Unknown method {expr.method_name} on trait {expr.trait_name}",
                module_id=module.module_id,
                binding_name=binding_name,
            )
        if len(expr.args) != len(method_sig.params):
            raise type_link_old.TypeCheckError(
                message=f"Arity mismatch calling {expr.trait_name}.{expr.method_name}",
                module_id=module.module_id,
                binding_name=binding_name,
            )

        recv_ty = infer(expr.receiver, env, constraints_out, binding_name)
        arg_tys = [infer(arg, env, constraints_out, binding_name) for arg in expr.args]

        # Instantiate method signature replacing trait type_param with recv_ty and other TVars with fresh vars.
        sig_ftvs = _ftv(method_sig.ret)
        for p in method_sig.params:
            sig_ftvs |= _ftv(p)
        sig_subst: dict[str, type_link_old.TypeTerm] = {tdef.type_param: recv_ty}
        for v in sorted(sig_ftvs):
            if v != tdef.type_param:
                sig_subst[v] = counter.fresh_tvar()

        for arg_ty, param_sig in zip(arg_tys, method_sig.params):
            expected_param = _apply_subst(param_sig, sig_subst)
            unify_or_error(arg_ty, expected_param, binding_name)

        constraints_out.append(
            type_link_old.TraitConstraint(expr.trait_name, _apply_subst(recv_ty, subst))
        )
        ret_ty = _apply_subst(method_sig.ret, sig_subst)
        return _normalize_proj(_apply_subst(ret_ty, subst), closure_impls, frozenset())

    # Process module bindings in dependency-first SCC order.
    sccs = _tarjan_sccs(module.bindings)
    for scc in sccs:
        outer_ftv = _env_ftv(module_env, subst)
        scc_tvars: dict[str, type_link_old.TVar] = {}
        scc_env = dict(module_env)
        for b in scc:
            tv = counter.fresh_tvar()
            scc_tvars[b.name] = tv
            scc_env[b.name] = type_link_old.Scheme((), tv, ())

        scc_constraints: list[type_link_old.TraitConstraint] = []
        raw_types: dict[str, type_link_old.TypeTerm] = {}
        for b in scc:
            inferred = infer(b.expr, scc_env, scc_constraints, b.name)
            unify_or_error(scc_tvars[b.name], inferred, b.name)
            raw_types[b.name] = inferred

        reduced_scc = _reduce_constraints(
            scc_constraints, subst, closure_impls, closure_traits, module.module_id
        )

        # Compute union of free variables across all SCC binding bodies for ambiguity check.
        resolved_bodies: dict[str, type_link_old.TypeTerm] = {}
        scc_body_ftv: set[str] = set()
        for b in scc:
            body = _normalize_proj(_apply_subst(raw_types[b.name], subst), closure_impls, frozenset())
            resolved_bodies[b.name] = body
            scc_body_ftv.update(_ftv(body))

        for c in reduced_scc:
            for v in _ftv(c.target):
                if v not in outer_ftv and v not in scc_body_ftv:
                    raise type_link_old.TraitCoherenceError(
                        message=f"Ambiguous trait constraint {c.trait_name} on variable {v}",
                        module_id=module.module_id,
                        trait_name=c.trait_name,
                    )

        for b in scc:
            body = resolved_bodies[b.name]
            body_ftv = _ftv(body)
            member_constraints: list[type_link_old.TraitConstraint] = []
            for c in reduced_scc:
                c_ftv = _ftv(c.target)
                if c_ftv <= body_ftv and (c_ftv - outer_ftv):
                    member_constraints.append(c)

            free_vars = (body_ftv | _ftv_constraints(member_constraints)) - outer_ftv
            if not _is_syntactic_value(b.expr) and free_vars:
                raise type_link_old.TypeCheckError(
                    message=f"Value restriction violated for expansive binding {b.name}",
                    module_id=module.module_id,
                    binding_name=b.name,
                )

            quantified_vars = free_vars if _is_syntactic_value(b.expr) else set()
            scheme = _alpha_normalize_scheme(quantified_vars, body, member_constraints)
            module_env[b.name] = scheme
            exported_bindings[b.name] = scheme

    digest = _compute_digest(module, exported_bindings)
    return _ModuleSnapshot(
        module_def=module,
        bindings=exported_bindings,
        digest=digest,
    )


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = system

    def __init__(self) -> None:
        self._modules: dict[str, type_link_old.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _ModuleSnapshot] = {}

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link_old.DuplicateModuleError(
                message=f"Module already registered: {module.module_id}",
                module_id=module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                message=f"Module cannot import itself: {module.module_id}",
                cycle=(module.module_id, module.module_id),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link_old.MissingImportError(
                    message=f"Module {module.module_id} imports unregistered module {imp}",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._recheck_counts[module.module_id] = 0

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"Unknown module: {module.module_id}",
                module_id=module.module_id,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link_old.MissingImportError(
                    message=f"Module {module.module_id} imports unregistered module {imp}",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        staged_modules = dict(self._modules)
        staged_modules[module.module_id] = module
        _toposort_or_cycle(staged_modules)

        self._modules[module.module_id] = module
        _mark_transitive_dependents_unchecked(module.module_id, self._modules, self._checked)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"Unknown module: {module_id}",
                module_id=module_id,
            )
        for other_id, other_mod in self._modules.items():
            if other_id != module_id and module_id in other_mod.imports:
                raise type_link_old.MissingImportError(
                    message=f"Cannot remove module {module_id}: still imported by {other_id}",
                    module_id=other_id,
                    missing_import=module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._recheck_counts[module_id]
        self._snapshots.pop(module_id, None)

    def _run_staged_check(
        self,
        modules: dict[str, type_link_old.ModuleDef],
        checked: dict[str, bool],
        recheck_counts: dict[str, int],
        snapshots: dict[str, _ModuleSnapshot],
    ) -> tuple[type_link_old.WorkspaceReport, dict[str, bool], dict[str, int], dict[str, _ModuleSnapshot]]:
        """Execute incremental checking over staged dictionaries without mutating self."""
        topo_order = _toposort_or_cycle(modules)
        staged_checked = dict(checked)
        staged_counts = dict(recheck_counts)
        staged_snapshots = dict(snapshots)

        checked_modules: list[str] = []
        skipped_modules: list[str] = []

        # Track whether a module's exported signature changed or its traits/impls changed.
        signature_changed: dict[str, bool] = {}
        impl_closure_changed: dict[str, bool] = {}

        for mid in topo_order:
            mod = modules[mid]
            any_imp_impl_changed = any(impl_closure_changed.get(imp, False) for imp in mod.imports)

            if staged_checked.get(mid, False):
                skipped_modules.append(mid)
                signature_changed[mid] = False
                impl_closure_changed[mid] = False
                continue

            prior_snap = staged_snapshots.get(mid)
            can_early_cutoff = (
                prior_snap is not None
                and prior_snap.module_def == mod
                and not any_imp_impl_changed
                and all(not signature_changed.get(imp, False) for imp in mod.imports)
            )
            if can_early_cutoff:
                staged_checked[mid] = True
                skipped_modules.append(mid)
                signature_changed[mid] = False
                impl_closure_changed[mid] = False
                continue

            new_snap = _check_module(mod, modules, staged_snapshots)
            staged_checked[mid] = True
            staged_counts[mid] = staged_counts.get(mid, 0) + 1
            checked_modules.append(mid)

            if prior_snap is None:
                signature_changed[mid] = True
                impl_closure_changed[mid] = True
            else:
                traits_or_impls_changed = (
                    prior_snap.module_def.traits != mod.traits
                    or prior_snap.module_def.impls != mod.impls
                )
                digest_changed = prior_snap.digest != new_snap.digest
                signature_changed[mid] = digest_changed or traits_or_impls_changed
                impl_closure_changed[mid] = any_imp_impl_changed or (
                    prior_snap.module_def.impls != mod.impls
                )

            staged_snapshots[mid] = new_snap

        total_bindings = sum(len(staged_snapshots[mid].bindings) for mid in topo_order)
        report = type_link_old.WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )
        return report, staged_checked, staged_counts, staged_snapshots

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)

        for rem_id in removals:
            if rem_id not in staged_modules:
                raise type_link_old.UnknownModuleError(
                    message=f"Unknown module in batch removals: {rem_id}",
                    module_id=rem_id,
                )
            del staged_modules[rem_id]
            del staged_checked[rem_id]
            del staged_counts[rem_id]
            staged_snapshots.pop(rem_id, None)

        for mod in upserts:
            if mod.module_id in staged_modules:
                staged_modules[mod.module_id] = mod
                _mark_transitive_dependents_unchecked(mod.module_id, staged_modules, staged_checked)
            else:
                staged_modules[mod.module_id] = mod
                staged_checked[mod.module_id] = False
                staged_counts[mod.module_id] = 0
                # If a module was removed and re-upserted, mark dependents unchecked because its prior snapshot was discarded.
                _mark_transitive_dependents_unchecked(mod.module_id, staged_modules, staged_checked)

        for mid, mod in staged_modules.items():
            for imp in mod.imports:
                if imp not in staged_modules:
                    raise type_link_old.MissingImportError(
                        message=f"Module {mid} imports unregistered module {imp}",
                        module_id=mid,
                        missing_import=imp,
                    )

        report, next_checked, next_counts, next_snapshots = self._run_staged_check(
            staged_modules, staged_checked, staged_counts, staged_snapshots
        )

        self._modules = staged_modules
        self._checked = next_checked
        self._recheck_counts = next_counts
        self._snapshots = next_snapshots
        return report

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        report, next_checked, next_counts, next_snapshots = self._run_staged_check(
            self._modules, self._checked, self._recheck_counts, self._snapshots
        )
        self._checked = next_checked
        self._recheck_counts = next_counts
        self._snapshots = next_snapshots
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"Unknown module: {module_id}",
                module_id=module_id,
            )
        if not self._checked.get(module_id, False) or module_id not in self._snapshots:
            raise type_link_old.TypeCheckError(
                message=f"Module {module_id} is not checked",
                module_id=module_id,
                binding_name=binding_name,
            )
        bindings = self._snapshots[module_id].bindings
        if binding_name not in bindings:
            raise type_link_old.TypeCheckError(
                message=f"Binding {binding_name} not found in module {module_id}",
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
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"Unknown module: {module_id}",
                module_id=module_id,
            )
        if _has_duplicate_record_fields(target_type):
            raise type_link_old.TraitCoherenceError(
                message="Duplicate record fields in target_type",
                module_id=module_id,
                trait_name=trait_name,
            )
        module = self._modules[module_id]
        visible_traits = _collect_visible_traits(module, self._modules)
        if trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Trait {trait_name} is not visible in module {module_id}",
                module_id=module_id,
                trait_name=trait_name,
            )
        closure_ids = _collect_transitive_closure_ids(module_id, self._modules)
        closure_impls = _collect_closure_impls(closure_ids, self._modules)
        matches: list[type_link_old.TraitImpl] = []
        for imp in closure_impls:
            if imp.trait_name != trait_name:
                continue
            f_head = _freshen_term(imp.head, "__res_")
            if _try_unify(f_head, target_type, {}, closure_impls) is not None:
                matches.append(imp)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                message=f"Expected unique trait impl for {trait_name} on {target_type}, found {len(matches)}",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules.keys()))

    @override
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked.get(module_id, False)

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T09:56:57Z
# LAST_CHANGED: 2026-11-22T09:55:43Z
# CHANGES:
# - [2026-11-22T09:55:43Z] [kind:behavior] [Lines: NEW] Delta: Updated ~2 (_collect_visible_traits, _reduce_constraints)
# COVERAGE_AUDIT: 2026-11-22T09:55:43Z
# CROSS_QA_A_AUDIT: 2026-11-22T09:56:56Z
# CROSS_QA_B_AUDIT: 2026-11-22T09:56:57Z
# QA_AUDIT: 2026-11-22T09:55:43Z
# TEST_REQ_AUDIT: 2026-11-22T09:56:09Z
# --- END AUTOFAB METADATA ---

# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_174955_gemini-flash_type_link_baseline
# Timestamp: 2026-11-22T17:49:55.215907+00:00
# Benchmark Task: type_link
# Model: gemini-flash (Tier 3)
# Methodology: baseline
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 310,533
#   Cached Inbound Tokens:   7,932,900
#   Outbound Tokens:         132,617
#   Total Tokens:            8,376,050
#   Financial Cost ($USD):   $2.0554
#   Wall Clock Duration:     777.81s
#   Step Latencies (s):      []
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       14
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
    """Raised when polymorphic type inference, unification, or binding lookup fails.

    Args:
        message: Diagnostic description of the error.
        module_id: Module identifier where the type error occurred.
        binding_name: Binding name associated with the error.
    """

    module_id: str
    binding_name: str


@data_type
@dataclass
class TypeCheckError(TypeLinkError):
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
        checked_modules: Tuple of module identifiers re-checked during this pass.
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

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:02:52Z
# LAST_CHANGED: 2026-11-22T18:02:52Z
# CHANGES:
# - [2026-11-22T18:02:52Z] [kind:behavior] [Lines: NEW] Delta: Updated +12 (TypeLinkError.__str__, TypeLinker.register_module, TypeLinker.update_module, TypeLinker.remove_module)
# COVERAGE_AUDIT: 2026-11-22T18:02:52Z
# QA_AUDIT: 2026-11-22T18:02:52Z
# TEST_REQ_AUDIT: 2026-11-22T18:02:52Z
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""Concrete implementation of incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Collection, Mapping, Sequence
from support.lib.lifecycle import InTier, SystemTier, singleton
from . import type_link


@dataclass(frozen=True)
class _CertifiedSnapshot:
    """Immutable snapshot of a certified module's exported signature and trait items."""

    bindings: dict[str, type_link.Scheme]
    signature_digest: tuple[object, ...]
    traits: tuple[type_link.TraitDef, ...]
    impls: tuple[type_link.TraitImpl, ...]


@dataclass(frozen=True)
class _PendingField:
    """Deferred record field projection awaiting target resolution."""

    target_ty: type_link.TypeTerm
    field_name: str
    result_ty: type_link.TypeTerm
    binding_name: str


def _dedup_ordered(items: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return tuple(out)


def _find_cycle(modules: dict[str, type_link.ModuleDef]) -> tuple[str, ...] | None:
    state: dict[str, int] = {m_id: 0 for m_id in modules}
    path: list[str] = []

    def visit(node: str) -> tuple[str, ...] | None:
        state[node] = 1
        path.append(node)
        for imp in modules[node].imports:
            if state[imp] == 1:
                idx = path.index(imp)
                return tuple(path[idx:]) + (imp,)
            if state[imp] == 0:
                cyc = visit(imp)
                if cyc is not None:
                    return cyc
        path.pop()
        state[node] = 2
        return None

    for root in sorted(modules.keys()):
        if state[root] == 0:
            cyc = visit(root)
            if cyc is not None:
                return cyc
    return None


def _topological_order(modules: dict[str, type_link.ModuleDef]) -> list[str]:
    visited: set[str] = set()
    order: list[str] = []

    def visit(node: str) -> None:
        if node in visited:
            return
        visited.add(node)
        for imp in modules[node].imports:
            visit(imp)
        order.append(node)

    for root in sorted(modules.keys()):
        visit(root)
    return order


def _ftv(term: type_link.TypeTerm) -> set[str]:
    if isinstance(term, type_link.TVar):
        return {term.name}
    if isinstance(term, type_link.TCon):
        out: set[str] = set()
        for arg in term.args:
            out.update(_ftv(arg))
        return out
    if isinstance(term, type_link.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link.TRecord):
        out = set()
        for _, fty in term.fields:
            out.update(_ftv(fty))
        return out
    assert isinstance(term, type_link.TProj)
    return _ftv(term.target)


def _apply_subst(
    subst: Mapping[str, type_link.TypeTerm],
    term: type_link.TypeTerm,
    chase: bool = True,
) -> type_link.TypeTerm:
    if isinstance(term, type_link.TVar):
        if term.name in subst:
            if chase:
                return _apply_subst(subst, subst[term.name], True)
            return subst[term.name]
        return term
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_apply_subst(subst, a, chase) for a in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _apply_subst(subst, term.param, chase), _apply_subst(subst, term.ret, chase)
        )
    if isinstance(term, type_link.TRecord):
        return type_link.TRecord(
            tuple((k, _apply_subst(subst, v, chase)) for k, v in term.fields)
        )
    assert isinstance(term, type_link.TProj)
    return type_link.TProj(
        _apply_subst(subst, term.target, chase), term.trait_name, term.assoc_name
    )


def _validate_record_fields(
    term: type_link.TypeTerm,
    make_error: Callable[[str], type_link.TypeLinkError],
) -> None:
    if isinstance(term, type_link.TCon):
        for arg in term.args:
            _validate_record_fields(arg, make_error)
    elif isinstance(term, type_link.TFun):
        _validate_record_fields(term.param, make_error)
        _validate_record_fields(term.ret, make_error)
    elif isinstance(term, type_link.TRecord):
        seen: set[str] = set()
        for fname, fty in term.fields:
            if fname in seen:
                raise make_error(f"Duplicate record field '{fname}'")
            seen.add(fname)
            _validate_record_fields(fty, make_error)
    elif isinstance(term, type_link.TProj):
        _validate_record_fields(term.target, make_error)


def _one_way_match(
    pattern: type_link.TypeTerm,
    target: type_link.TypeTerm,
    bindings: dict[str, type_link.TypeTerm],
) -> bool:
    if isinstance(pattern, type_link.TVar):
        if pattern.name in bindings:
            return bindings[pattern.name] == target
        bindings[pattern.name] = target
        return True
    if isinstance(pattern, type_link.TCon) and isinstance(target, type_link.TCon):
        return (
            pattern.name == target.name
            and len(pattern.args) == len(target.args)
            and all(_one_way_match(pa, ta, bindings) for pa, ta in zip(pattern.args, target.args))
        )
    if isinstance(pattern, type_link.TFun) and isinstance(target, type_link.TFun):
        return _one_way_match(pattern.param, target.param, bindings) and _one_way_match(
            pattern.ret, target.ret, bindings
        )
    if isinstance(pattern, type_link.TRecord) and isinstance(target, type_link.TRecord):
        pf = sorted(pattern.fields, key=lambda kv: kv[0])
        tf = sorted(target.fields, key=lambda kv: kv[0])
        if len(pf) != len(tf):
            return False
        return all(
            pk == tk and _one_way_match(pv, tv, bindings) for (pk, pv), (tk, tv) in zip(pf, tf)
        )
    if isinstance(pattern, type_link.TProj) and isinstance(target, type_link.TProj):
        return (
            pattern.trait_name == target.trait_name
            and pattern.assoc_name == target.assoc_name
            and _one_way_match(pattern.target, target.target, bindings)
        )
    return False


def _normalize_type(
    term: type_link.TypeTerm,
    impls_by_trait: dict[str, list[type_link.TraitImpl]],
    seen: frozenset[type_link.TProj] = frozenset(),
    depth: int = 0,
) -> type_link.TypeTerm:
    if isinstance(term, type_link.TVar):
        return term
    if isinstance(term, type_link.TCon):
        return type_link.TCon(
            term.name, tuple(_normalize_type(a, impls_by_trait, seen, depth) for a in term.args)
        )
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _normalize_type(term.param, impls_by_trait, seen, depth),
            _normalize_type(term.ret, impls_by_trait, seen, depth),
        )
    if isinstance(term, type_link.TRecord):
        norm_fields = tuple(
            sorted(
                ((k, _normalize_type(v, impls_by_trait, seen, depth)) for k, v in term.fields),
                key=lambda kv: kv[0],
            )
        )
        return type_link.TRecord(norm_fields)
    assert isinstance(term, type_link.TProj)
    tgt = _normalize_type(term.target, impls_by_trait, seen, depth)
    proj = type_link.TProj(tgt, term.trait_name, term.assoc_name)
    if proj in seen or depth >= 32:
        return proj
    for imp in impls_by_trait.get(term.trait_name, ()):
        head_norm = _normalize_type(imp.head, impls_by_trait, seen, depth)
        bindings: dict[str, type_link.TypeTerm] = {}
        if _one_way_match(head_norm, tgt, bindings):
            for assoc_name, assoc_ty in imp.assoc_bindings:
                if assoc_name == term.assoc_name:
                    substituted = _apply_subst(bindings, assoc_ty, chase=False)
                    return _normalize_type(
                        substituted, impls_by_trait, seen | {proj}, depth + 1
                    )
    return proj


def _try_unify(
    t1: type_link.TypeTerm,
    t2: type_link.TypeTerm,
    subst: dict[str, type_link.TypeTerm],
    impls_by_trait: dict[str, list[type_link.TraitImpl]],
) -> bool:
    a = _normalize_type(_apply_subst(subst, t1), impls_by_trait)
    b = _normalize_type(_apply_subst(subst, t2), impls_by_trait)
    if a == b:
        return True
    if isinstance(a, type_link.TVar):
        if a.name in _ftv(b):
            return False
        subst[a.name] = b
        return True
    if isinstance(b, type_link.TVar):
        if b.name in _ftv(a):
            return False
        subst[b.name] = a
        return True
    if isinstance(a, type_link.TCon) and isinstance(b, type_link.TCon):
        if a.name != b.name or len(a.args) != len(b.args):
            return False
        return all(_try_unify(aa, ba, subst, impls_by_trait) for aa, ba in zip(a.args, b.args))
    if isinstance(a, type_link.TFun) and isinstance(b, type_link.TFun):
        return _try_unify(a.param, b.param, subst, impls_by_trait) and _try_unify(
            a.ret, b.ret, subst, impls_by_trait
        )
    if isinstance(a, type_link.TRecord) and isinstance(b, type_link.TRecord):
        if len(a.fields) != len(b.fields):
            return False
        return all(
            ak == bk and _try_unify(av, bv, subst, impls_by_trait)
            for (ak, av), (bk, bv) in zip(a.fields, b.fields)
        )
    if isinstance(a, type_link.TProj) and isinstance(b, type_link.TProj):
        if a.trait_name != b.trait_name or a.assoc_name != b.assoc_name:
            return False
        return _try_unify(a.target, b.target, subst, impls_by_trait)
    return False


def _freshen_term_with_prefix(term: type_link.TypeTerm, prefix: str) -> type_link.TypeTerm:
    mapping = {name: type_link.TVar(f"{prefix}{name}") for name in _ftv(term)}
    return _apply_subst(mapping, term, chase=False)


def _alpha_normalize_type(term: type_link.TypeTerm) -> type_link.TypeTerm:
    renaming: dict[str, str] = {}

    def walk(t: type_link.TypeTerm) -> type_link.TypeTerm:
        if isinstance(t, type_link.TVar):
            if t.name not in renaming:
                renaming[t.name] = f"t{len(renaming)}"
            return type_link.TVar(renaming[t.name])
        if isinstance(t, type_link.TCon):
            return type_link.TCon(t.name, tuple(walk(a) for a in t.args))
        if isinstance(t, type_link.TFun):
            return type_link.TFun(walk(t.param), walk(t.ret))
        if isinstance(t, type_link.TRecord):
            sorted_fields = sorted(t.fields, key=lambda kv: kv[0])
            return type_link.TRecord(tuple((k, walk(v)) for k, v in sorted_fields))
        assert isinstance(t, type_link.TProj)
        return type_link.TProj(walk(t.target), t.trait_name, t.assoc_name)

    return walk(term)


def _type_sort_key(term: type_link.TypeTerm) -> str:
    if isinstance(term, type_link.TVar):
        return f"V({term.name})"
    if isinstance(term, type_link.TCon):
        args_key = ",".join(_type_sort_key(a) for a in term.args)
        return f"C({term.name}[{args_key}])"
    if isinstance(term, type_link.TFun):
        return f"F({_type_sort_key(term.param)}->{_type_sort_key(term.ret)})"
    if isinstance(term, type_link.TRecord):
        fields_key = ",".join(f"{k}:{_type_sort_key(v)}" for k, v in term.fields)
        return f"R({fields_key})"
    assert isinstance(term, type_link.TProj)
    return f"P({_type_sort_key(term.target)}.{term.trait_name}::{term.assoc_name})"


def _alpha_normalize_scheme(
    body: type_link.TypeTerm,
    constraints: Sequence[type_link.TraitConstraint],
) -> type_link.Scheme:
    renaming: dict[str, str] = {}

    def walk(t: type_link.TypeTerm) -> type_link.TypeTerm:
        if isinstance(t, type_link.TVar):
            if t.name not in renaming:
                renaming[t.name] = f"t{len(renaming)}"
            return type_link.TVar(renaming[t.name])
        if isinstance(t, type_link.TCon):
            return type_link.TCon(t.name, tuple(walk(a) for a in t.args))
        if isinstance(t, type_link.TFun):
            return type_link.TFun(walk(t.param), walk(t.ret))
        if isinstance(t, type_link.TRecord):
            sorted_fields = sorted(t.fields, key=lambda kv: kv[0])
            return type_link.TRecord(tuple((k, walk(v)) for k, v in sorted_fields))
        assert isinstance(t, type_link.TProj)
        return type_link.TProj(walk(t.target), t.trait_name, t.assoc_name)

    norm_body = walk(body)
    norm_constraints = [
        type_link.TraitConstraint(c.trait_name, walk(c.target)) for c in constraints
    ]
    norm_constraints.sort(key=lambda c: (c.trait_name, _type_sort_key(c.target)))
    q_tuple = tuple(f"t{i}" for i in range(len(renaming)))
    return type_link.Scheme(q_tuple, norm_body, tuple(norm_constraints))


def _is_syntactic_value(expr: type_link.Expr) -> bool:
    if isinstance(expr, (type_link.Var, type_link.Lit, type_link.Lam)):
        return True
    if isinstance(expr, type_link.Record):
        return all(_is_syntactic_value(f_expr) for _, f_expr in expr.fields)
    if isinstance(expr, type_link.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_local_vars(expr: type_link.Expr, bound: set[str], local_names: set[str]) -> set[str]:
    if isinstance(expr, type_link.Var):
        if "." not in expr.name and expr.name not in bound and expr.name in local_names:
            return {expr.name}
        return set()
    if isinstance(expr, type_link.Lit):
        return set()
    if isinstance(expr, type_link.Lam):
        return _free_local_vars(expr.body, bound | {expr.param}, local_names)
    if isinstance(expr, type_link.App):
        return _free_local_vars(expr.func, bound, local_names) | _free_local_vars(
            expr.arg, bound, local_names
        )
    if isinstance(expr, type_link.Let):
        return _free_local_vars(expr.value, bound, local_names) | _free_local_vars(
            expr.body, bound | {expr.name}, local_names
        )
    if isinstance(expr, type_link.Record):
        out: set[str] = set()
        for _, f_expr in expr.fields:
            out.update(_free_local_vars(f_expr, bound, local_names))
        return out
    if isinstance(expr, type_link.FieldAccess):
        return _free_local_vars(expr.target, bound, local_names)
    assert isinstance(expr, type_link.TraitMethodCall)
    out = _free_local_vars(expr.receiver, bound, local_names)
    for arg in expr.args:
        out.update(_free_local_vars(arg, bound, local_names))
    return out


def _binding_sccs(bindings: Sequence[type_link.BindingDef]) -> list[list[type_link.BindingDef]]:
    if not bindings:
        return []
    by_name = {b.name: b for b in bindings}
    local_names = set(by_name.keys())
    deps: dict[str, list[str]] = {}
    for b in bindings:
        fvs = _free_local_vars(b.expr, set(), local_names)
        deps[b.name] = [other.name for other in bindings if other.name in fvs]

    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[type_link.BindingDef]] = []

    def strongconnect(v: str) -> None:
        nonlocal index_counter
        indices[v] = index_counter
        lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)

        for w in deps[v]:
            if w not in indices:
                strongconnect(w)
                if lowlink[w] < lowlink[v]:
                    lowlink[v] = lowlink[w]
            elif w in on_stack:
                if indices[w] < lowlink[v]:
                    lowlink[v] = indices[w]

        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            comp_set = set(comp)
            sccs.append([b for b in bindings if b.name in comp_set])

    for b in bindings:
        if b.name not in indices:
            strongconnect(b.name)
    return sccs


def _collect_supertraits(
    trait_name: str,
    all_traits: dict[str, type_link.TraitDef],
) -> set[str]:
    result: set[str] = set()
    stack = list(all_traits[trait_name].supertraits)
    while stack:
        cur = stack.pop()
        if cur not in result:
            result.add(cur)
            if cur in all_traits:
                stack.extend(all_traits[cur].supertraits)
    return result


def _simplify_constraints(
    constraints: Sequence[type_link.TraitConstraint],
    all_traits: dict[str, type_link.TraitDef],
) -> tuple[type_link.TraitConstraint, ...]:
    unique = list(dict.fromkeys(constraints))
    kept: list[type_link.TraitConstraint] = []
    for c in unique:
        subsumed = False
        for other in unique:
            if other != c and other.target == c.target and other.trait_name != c.trait_name:
                if c.trait_name in _collect_supertraits(other.trait_name, all_traits):
                    subsumed = True
                    break
        if not subsumed:
            kept.append(c)
    return tuple(kept)


def _canonicalize_trait_def(td: type_link.TraitDef) -> type_link.TraitDef:
    def norm_rec(t: type_link.TypeTerm) -> type_link.TypeTerm:
        if isinstance(t, type_link.TCon):
            return type_link.TCon(t.name, tuple(norm_rec(a) for a in t.args))
        if isinstance(t, type_link.TFun):
            return type_link.TFun(norm_rec(t.param), norm_rec(t.ret))
        if isinstance(t, type_link.TRecord):
            return type_link.TRecord(
                tuple(sorted(((k, norm_rec(v)) for k, v in t.fields), key=lambda kv: kv[0]))
            )
        if isinstance(t, type_link.TProj):
            return type_link.TProj(norm_rec(t.target), t.trait_name, t.assoc_name)
        return t

    methods = tuple(
        type_link.MethodSig(m.name, tuple(norm_rec(p) for p in m.params), norm_rec(m.ret))
        for m in td.methods
    )
    return type_link.TraitDef(td.name, td.type_param, td.supertraits, methods, td.assoc_types)


@singleton
class TypeLinkerImpl(type_link.TypeLinker, InTier[SystemTier]):
    """In-memory incremental polymorphic type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, type_link.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._recheck_counts: dict[str, int] = {}
        self._snapshots: dict[str, _CertifiedSnapshot] = {}
        self._needs_recheck_self: dict[str, bool] = {}

    def register_module(self, module: type_link.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link.DuplicateModuleError(
                f"Module '{module.module_id}' is already registered",
                module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link.ModuleDependencyCycleError(
                f"Module '{module.module_id}' cannot import itself",
                (module.module_id, module.module_id),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    f"Module '{module.module_id}' references unregistered import '{imp}'",
                    module.module_id,
                    imp,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._recheck_counts[module.module_id] = 0
        self._needs_recheck_self[module.module_id] = True

    def update_module(self, module: type_link.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._modules:
            raise type_link.UnknownModuleError(
                f"Module '{module.module_id}' is not registered",
                module.module_id,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    f"Module '{module.module_id}' references unregistered import '{imp}'",
                    module.module_id,
                    imp,
                )
        staged_modules = dict(self._modules)
        staged_modules[module.module_id] = module
        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                f"Updating '{module.module_id}' introduces a dependency cycle",
                cycle,
            )

        self._modules[module.module_id] = module
        self._needs_recheck_self[module.module_id] = True
        self._invalidate_dependents(module.module_id, self._modules, self._checked)

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                f"Module '{module_id}' is not registered",
                module_id,
            )
        for other_id, other_mod in self._modules.items():
            if other_id != module_id and module_id in other_mod.imports:
                raise type_link.MissingImportError(
                    f"Module '{other_id}' still imports '{module_id}'",
                    other_id,
                    module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._recheck_counts[module_id]
        self._snapshots.pop(module_id, None)
        del self._needs_recheck_self[module_id]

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
        staged_needs_self = dict(self._needs_recheck_self)

        for rem_id in removals:
            if rem_id not in staged_modules:
                raise type_link.UnknownModuleError(
                    f"Module '{rem_id}' is not registered",
                    rem_id,
                )
            del staged_modules[rem_id]
            del staged_checked[rem_id]
            del staged_counts[rem_id]
            staged_snapshots.pop(rem_id, None)
            del staged_needs_self[rem_id]

        upserted_ids: list[str] = []
        for mod in upserts:
            if mod.module_id in staged_modules:
                staged_modules[mod.module_id] = mod
                staged_checked[mod.module_id] = False
                staged_needs_self[mod.module_id] = True
            else:
                staged_modules[mod.module_id] = mod
                staged_checked[mod.module_id] = False
                staged_counts[mod.module_id] = 0
                staged_needs_self[mod.module_id] = True
            upserted_ids.append(mod.module_id)

        for mod_id, mod in staged_modules.items():
            for imp in mod.imports:
                if imp not in staged_modules:
                    raise type_link.MissingImportError(
                        f"Module '{mod_id}' references missing import '{imp}'",
                        mod_id,
                        imp,
                    )

        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                "Workspace batch introduces a module dependency cycle",
                cycle,
            )

        for mod_id in upserted_ids:
            self._invalidate_dependents(mod_id, staged_modules, staged_checked)

        report = self._run_incremental_check(
            staged_modules, staged_checked, staged_counts, staged_snapshots, staged_needs_self
        )

        self._modules = staged_modules
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._needs_recheck_self = staged_needs_self
        return report

    def check_workspace(self) -> type_link.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_needs_self = dict(self._needs_recheck_self)

        report = self._run_incremental_check(
            staged_modules, staged_checked, staged_counts, staged_snapshots, staged_needs_self
        )

        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._needs_recheck_self = staged_needs_self
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> type_link.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                f"Module '{module_id}' is not registered",
                module_id,
            )
        if not self._checked.get(module_id, False):
            raise type_link.TypeCheckError(
                f"Module '{module_id}' is unchecked",
                module_id,
                binding_name,
            )
        snap = self._snapshots[module_id]
        if binding_name not in snap.bindings:
            raise type_link.TypeCheckError(
                f"Binding '{binding_name}' not found in module '{module_id}'",
                module_id,
                binding_name,
            )
        return snap.bindings[binding_name]

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link.TypeTerm,
    ) -> type_link.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                f"Module '{module_id}' is not registered",
                module_id,
            )
        direct_traits, _, impls_by_trait = self._collect_visibility(module_id, self._modules)
        if trait_name not in direct_traits:
            raise type_link.TypeCheckError(
                f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id,
                trait_name,
            )
        _validate_record_fields(
            target_type,
            lambda msg: type_link.TypeCheckError(msg, module_id, trait_name),
        )
        target_norm = _normalize_type(target_type, impls_by_trait)
        matches: list[type_link.TraitImpl] = []
        for imp in impls_by_trait.get(trait_name, ()):
            freshened = _freshen_term_with_prefix(imp.head, "__resolve_")
            head_norm = _normalize_type(freshened, impls_by_trait)
            if _try_unify(head_norm, target_norm, {}, impls_by_trait):
                matches.append(imp)
        if len(matches) != 1:
            raise type_link.TypeCheckError(
                f"Expected unique impl for trait '{trait_name}' matching {target_type}, found {len(matches)}",
                module_id,
                trait_name,
            )
        return matches[0]

    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(self._modules.keys())

    def get_module(self, module_id: str) -> type_link.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked.get(module_id, False)

    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts.get(module_id, 0)

    def _invalidate_dependents(
        self,
        root_id: str,
        modules: dict[str, type_link.ModuleDef],
        checked: dict[str, bool],
    ) -> None:
        reverse_deps: dict[str, list[str]] = {m_id: [] for m_id in modules}
        for m_id, mod in modules.items():
            for imp in _dedup_ordered(mod.imports):
                reverse_deps[imp].append(m_id)
        queue = [root_id]
        seen: set[str] = set()
        while queue:
            cur = queue.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            checked[cur] = False
            for dep in reverse_deps[cur]:
                queue.append(dep)

    def _collect_visibility(
        self,
        module_id: str,
        modules: dict[str, type_link.ModuleDef],
    ) -> tuple[
        dict[str, type_link.TraitDef],
        dict[str, type_link.TraitDef],
        dict[str, list[type_link.TraitImpl]],
    ]:
        mod = modules[module_id]
        direct_imports = _dedup_ordered(mod.imports)
        direct_traits: dict[str, type_link.TraitDef] = {}
        for imp_id in direct_imports:
            for td in modules[imp_id].traits:
                direct_traits[td.name] = td
        for td in mod.traits:
            direct_traits[td.name] = td

        visited: set[str] = set()
        trans_order: list[str] = []

        def dfs(m_id: str) -> None:
            if m_id in visited:
                return
            visited.add(m_id)
            for imp_id in _dedup_ordered(modules[m_id].imports):
                dfs(imp_id)
            trans_order.append(m_id)

        dfs(module_id)

        all_traits: dict[str, type_link.TraitDef] = {}
        impls_by_trait: dict[str, list[type_link.TraitImpl]] = {}
        for m_id in trans_order:
            m = modules[m_id]
            for td in m.traits:
                all_traits[td.name] = td
            for imp in m.impls:
                impls_by_trait.setdefault(imp.trait_name, []).append(imp)

        return direct_traits, all_traits, impls_by_trait

    def _run_incremental_check(
        self,
        modules: dict[str, type_link.ModuleDef],
        checked: dict[str, bool],
        counts: dict[str, int],
        snapshots: dict[str, _CertifiedSnapshot],
        needs_self: dict[str, bool],
    ) -> type_link.WorkspaceReport:
        topo = _topological_order(modules)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        sig_changed: set[str] = set()
        trait_closure_changed: set[str] = set()

        for m_id in topo:
            mod = modules[m_id]
            direct_imps = _dedup_ordered(mod.imports)
            if any(imp in trait_closure_changed for imp in direct_imps):
                trait_closure_changed.add(m_id)

            if checked.get(m_id, False):
                skipped_modules.append(m_id)
                continue

            prior = snapshots.get(m_id)
            can_cutoff = (
                not needs_self.get(m_id, True)
                and prior is not None
                and all(imp not in sig_changed for imp in direct_imps)
                and m_id not in trait_closure_changed
            )
            if can_cutoff:
                checked[m_id] = True
                skipped_modules.append(m_id)
                continue

            new_snap = self._check_single_module(mod, modules, snapshots)
            counts[m_id] = counts.get(m_id, 0) + 1
            checked[m_id] = True
            needs_self[m_id] = False
            snapshots[m_id] = new_snap
            checked_modules.append(m_id)

            if prior is None or new_snap.signature_digest != prior.signature_digest:
                sig_changed.add(m_id)
            if prior is None or new_snap.traits != prior.traits or new_snap.impls != prior.impls:
                trait_closure_changed.add(m_id)

        total_bindings = sum(len(snapshots[m_id].bindings) for m_id in topo)
        return type_link.WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    def _check_single_module(
        self,
        mod: type_link.ModuleDef,
        modules: dict[str, type_link.ModuleDef],
        snapshots: dict[str, _CertifiedSnapshot],
    ) -> _CertifiedSnapshot:
        direct_traits, all_traits, impls_by_trait = self._collect_visibility(mod.module_id, modules)
        self._verify_traits_and_impls(mod, modules, direct_traits, all_traits, impls_by_trait)
        binding_schemes = self._check_module_bindings(
            mod, modules, snapshots, direct_traits, all_traits, impls_by_trait
        )

        norm_traits = tuple(_canonicalize_trait_def(td) for td in mod.traits)
        digest_bindings = tuple(sorted(binding_schemes.items(), key=lambda kv: kv[0]))
        digest_types = tuple(sorted(mod.type_decls))
        digest_traits = tuple(sorted(norm_traits, key=lambda td: td.name))
        digest_impls = tuple(
            sorted(
                ((imp.trait_name, _alpha_normalize_type(imp.head)) for imp in mod.impls),
                key=lambda pair: (pair[0], _type_sort_key(pair[1])),
            )
        )
        signature_digest = (digest_bindings, digest_types, digest_traits, digest_impls)
        return _CertifiedSnapshot(
            bindings=binding_schemes,
            signature_digest=signature_digest,
            traits=norm_traits,
            impls=mod.impls,
        )

    def _verify_traits_and_impls(
        self,
        mod: type_link.ModuleDef,
        modules: dict[str, type_link.ModuleDef],
        direct_traits: dict[str, type_link.TraitDef],
        all_traits: dict[str, type_link.TraitDef],
        impls_by_trait: dict[str, list[type_link.TraitImpl]],
    ) -> None:
        imported_trait_names: set[str] = set()
        for imp_id in _dedup_ordered(mod.imports):
            for td in modules[imp_id].traits:
                imported_trait_names.add(td.name)

        local_trait_names: set[str] = set()
        for td in mod.traits:
            if td.name in local_trait_names or td.name in imported_trait_names:
                raise type_link.TypeCheckError(
                    f"Duplicate trait '{td.name}'", mod.module_id, td.name
                )
            local_trait_names.add(td.name)

            method_names: set[str] = set()
            for ms in td.methods:
                if ms.name in method_names:
                    raise type_link.TypeCheckError(
                        f"Duplicate method '{ms.name}' on trait '{td.name}'",
                        mod.module_id,
                        td.name,
                    )
                method_names.add(ms.name)
                for p in ms.params:
                    _validate_record_fields(
                        p,
                        lambda msg, tn=td.name: type_link.TypeCheckError(
                            msg, mod.module_id, tn
                        ),
                    )
                _validate_record_fields(
                    ms.ret,
                    lambda msg, tn=td.name: type_link.TypeCheckError(
                        msg, mod.module_id, tn
                    ),
                )

            assoc_names: set[str] = set()
            for an in td.assoc_types:
                if an in assoc_names:
                    raise type_link.TypeCheckError(
                        f"Duplicate associated type '{an}' on trait '{td.name}'",
                        mod.module_id,
                        td.name,
                    )
                assoc_names.add(an)

            for sup in td.supertraits:
                if sup not in direct_traits:
                    raise type_link.TypeCheckError(
                        f"Unknown supertrait '{sup}' on trait '{td.name}'",
                        mod.module_id,
                        td.name,
                    )

        # Check supertrait acyclicity among direct visible traits.
        cycle_state: dict[str, int] = {name: 0 for name in direct_traits}

        def visit_trait(name: str) -> None:
            cycle_state[name] = 1
            for sup in direct_traits[name].supertraits:
                if cycle_state[sup] == 1:
                    raise type_link.TypeCheckError(
                        f"Supertrait cycle involving '{sup}'",
                        mod.module_id,
                        name,
                    )
                if cycle_state[sup] == 0:
                    visit_trait(sup)
            cycle_state[name] = 2

        for tname in direct_traits:
            if cycle_state[tname] == 0:
                visit_trait(tname)

        # Validate local TraitImpl declarations.
        local_type_decls = set(mod.type_decls)
        for imp in mod.impls:
            if imp.trait_name not in direct_traits:
                raise type_link.TypeCheckError(
                    f"Trait '{imp.trait_name}' is not visible in module '{mod.module_id}'",
                    mod.module_id,
                    imp.trait_name,
                )
            _validate_record_fields(
                imp.head,
                lambda msg, tn=imp.trait_name: type_link.TypeCheckError(
                    msg, mod.module_id, tn
                ),
            )
            for bnd in imp.bounds:
                if bnd.trait_name not in direct_traits:
                    raise type_link.TypeCheckError(
                        f"Unknown bound trait '{bnd.trait_name}'",
                        mod.module_id,
                        imp.trait_name,
                    )
                _validate_record_fields(
                    bnd.target,
                    lambda msg, tn=imp.trait_name: type_link.TypeCheckError(
                        msg, mod.module_id, tn
                    ),
                )

            td = direct_traits[imp.trait_name]
            seen_assoc: set[str] = set()
            for aname, aty in imp.assoc_bindings:
                if aname in seen_assoc:
                    raise type_link.TypeCheckError(
                        f"Duplicate associated type binding '{aname}'",
                        mod.module_id,
                        imp.trait_name,
                    )
                seen_assoc.add(aname)
                _validate_record_fields(
                    aty,
                    lambda msg, tn=imp.trait_name: type_link.TypeCheckError(
                        msg, mod.module_id, tn
                    ),
                )
            if seen_assoc != set(td.assoc_types):
                raise type_link.TypeCheckError(
                    f"Associated type bindings {seen_assoc} do not match declared {set(td.assoc_types)}",
                    mod.module_id,
                    imp.trait_name,
                )

            is_local_trait = imp.trait_name in local_trait_names
            is_local_head = isinstance(imp.head, type_link.TCon) and imp.head.name in local_type_decls
            if not (is_local_trait or is_local_head):
                raise type_link.TypeCheckError(
                    f"Orphan trait impl for '{imp.trait_name}' on '{imp.head}'",
                    mod.module_id,
                    imp.trait_name,
                )

        # Check pairwise non-overlap across all visible impls.
        for tname, imp_list in impls_by_trait.items():
            for i in range(len(imp_list)):
                h1 = _normalize_type(_freshen_term_with_prefix(imp_list[i].head, "__o1_"), impls_by_trait)
                for j in range(i + 1, len(imp_list)):
                    h2 = _normalize_type(
                        _freshen_term_with_prefix(imp_list[j].head, "__o2_"), impls_by_trait
                    )
                    if _try_unify(h1, h2, {}, impls_by_trait):
                        raise type_link.TypeCheckError(
                            f"Overlapping implementations for trait '{tname}'",
                            mod.module_id,
                            tname,
                        )

        # Check bounded supertrait entailment for local impls.
        for imp in mod.impls:
            td = direct_traits[imp.trait_name]
            if not td.supertraits:
                continue
            assumed: set[type_link.TraitConstraint] = set()
            for bnd in imp.bounds:
                norm_tgt = _normalize_type(bnd.target, impls_by_trait)
                assumed.add(type_link.TraitConstraint(bnd.trait_name, norm_tgt))
                for sup in _collect_supertraits(bnd.trait_name, all_traits):
                    assumed.add(type_link.TraitConstraint(sup, norm_tgt))

            head_norm = _normalize_type(imp.head, impls_by_trait)
            for sup_name in td.supertraits:
                matched_sup: type_link.TraitImpl | None = None
                matched_sigma: dict[str, type_link.TypeTerm] = {}
                for sup_imp in impls_by_trait.get(sup_name, ()):
                    sigma: dict[str, type_link.TypeTerm] = {}
                    sup_head_norm = _normalize_type(sup_imp.head, impls_by_trait)
                    if _one_way_match(sup_head_norm, head_norm, sigma):
                        matched_sup = sup_imp
                        matched_sigma = sigma
                        break
                if matched_sup is None:
                    raise type_link.TypeCheckError(
                        f"Missing supertrait '{sup_name}' impl for '{imp.trait_name}'",
                        mod.module_id,
                        imp.trait_name,
                    )
                for req_bnd in matched_sup.bounds:
                    inst_tgt = _normalize_type(
                        _apply_subst(matched_sigma, req_bnd.target, chase=False), impls_by_trait
                    )
                    req_c = type_link.TraitConstraint(req_bnd.trait_name, inst_tgt)
                    if not self._is_bound_entailed(
                        req_c, assumed, impls_by_trait, mod.module_id, imp.trait_name, 0, frozenset()
                    ):
                        raise type_link.TypeCheckError(
                            f"Supertrait bound {req_c} not entailed for '{imp.trait_name}'",
                            mod.module_id,
                            imp.trait_name,
                        )

    def _is_bound_entailed(
        self,
        constraint: type_link.TraitConstraint,
        assumed: set[type_link.TraitConstraint],
        impls_by_trait: dict[str, list[type_link.TraitImpl]],
        module_id: str,
        trait_name: str,
        depth: int,
        stack: frozenset[type_link.TraitConstraint],
    ) -> bool:
        if constraint in assumed:
            return True
        if constraint in stack or depth > 32:
            raise type_link.TypeCheckError(
                f"Cyclic or deep supertrait bound entailment for '{trait_name}'",
                module_id,
                trait_name,
            )
        for imp in impls_by_trait.get(constraint.trait_name, ()):
            sigma: dict[str, type_link.TypeTerm] = {}
            head_norm = _normalize_type(imp.head, impls_by_trait)
            if _one_way_match(head_norm, constraint.target, sigma):
                next_stack = stack | {constraint}
                for bnd in imp.bounds:
                    inst_tgt = _normalize_type(
                        _apply_subst(sigma, bnd.target, chase=False), impls_by_trait
                    )
                    inst_c = type_link.TraitConstraint(bnd.trait_name, inst_tgt)
                    if not self._is_bound_entailed(
                        inst_c, assumed, impls_by_trait, module_id, trait_name, depth + 1, next_stack
                    ):
                        return False
                return True
        return False

    def _check_module_bindings(
        self,
        mod: type_link.ModuleDef,
        modules: dict[str, type_link.ModuleDef],
        snapshots: dict[str, _CertifiedSnapshot],
        direct_traits: dict[str, type_link.TraitDef],
        all_traits: dict[str, type_link.TraitDef],
        impls_by_trait: dict[str, list[type_link.TraitImpl]],
    ) -> dict[str, type_link.Scheme]:
        direct_imports = _dedup_ordered(mod.imports)
        module_env: dict[str, type_link.Scheme] = {}
        var_counter = [0]

        def fresh_var() -> type_link.TVar:
            idx = var_counter[0]
            var_counter[0] += 1
            return type_link.TVar(f"__tv_{idx}")

        def instantiate_scheme(scheme: type_link.Scheme) -> tuple[type_link.TypeTerm, list[type_link.TraitConstraint]]:
            mapping: dict[str, type_link.TypeTerm] = {q: fresh_var() for q in scheme.quantified}
            body = _apply_subst(mapping, scheme.body, chase=False)
            cs = [
                type_link.TraitConstraint(c.trait_name, _apply_subst(mapping, c.target, chase=False))
                for c in scheme.constraints
            ]
            return body, cs

        def lookup_var(
            name: str, local_env: dict[str, type_link.Scheme], binding_name: str
        ) -> type_link.Scheme:
            if "." in name:
                imp_id, target_name = name.split(".", 1)
                if imp_id not in direct_imports or target_name not in snapshots[imp_id].bindings:
                    raise type_link.TypeCheckError(
                        f"Unknown qualified binding '{name}'", mod.module_id, binding_name
                    )
                return snapshots[imp_id].bindings[target_name]
            if name in local_env:
                return local_env[name]
            for imp_id in direct_imports:
                if name in snapshots[imp_id].bindings:
                    return snapshots[imp_id].bindings[name]
            raise type_link.TypeCheckError(
                f"Unbound variable '{name}'", mod.module_id, binding_name
            )

        def unify(
            t1: type_link.TypeTerm,
            t2: type_link.TypeTerm,
            subst: dict[str, type_link.TypeTerm],
            binding_name: str,
            deferred: list[tuple[type_link.TypeTerm, type_link.TypeTerm]] | None = None,
        ) -> None:
            a = _normalize_type(_apply_subst(subst, t1), impls_by_trait)
            b = _normalize_type(_apply_subst(subst, t2), impls_by_trait)
            if a == b:
                return
            if isinstance(a, type_link.TVar):
                if a.name in _ftv(b):
                    raise type_link.TypeCheckError(
                        f"Infinite type in '{binding_name}'", mod.module_id, binding_name
                    )
                subst[a.name] = b
                return
            if isinstance(b, type_link.TVar):
                if b.name in _ftv(a):
                    raise type_link.TypeCheckError(
                        f"Infinite type in '{binding_name}'", mod.module_id, binding_name
                    )
                subst[b.name] = a
                return
            if isinstance(a, type_link.TCon) and isinstance(b, type_link.TCon):
                if a.name != b.name or len(a.args) != len(b.args):
                    raise type_link.TypeCheckError(
                        f"Type mismatch between {a} and {b}", mod.module_id, binding_name
                    )
                for aa, ba in zip(a.args, b.args):
                    unify(aa, ba, subst, binding_name, deferred)
                return
            if isinstance(a, type_link.TFun) and isinstance(b, type_link.TFun):
                unify(a.param, b.param, subst, binding_name, deferred)
                unify(a.ret, b.ret, subst, binding_name, deferred)
                return
            if isinstance(a, type_link.TRecord) and isinstance(b, type_link.TRecord):
                if [k for k, _ in a.fields] != [k for k, _ in b.fields]:
                    raise type_link.TypeCheckError(
                        f"Record field mismatch between {a} and {b}", mod.module_id, binding_name
                    )
                for (_, av), (_, bv) in zip(a.fields, b.fields):
                    unify(av, bv, subst, binding_name, deferred)
                return
            if isinstance(a, type_link.TProj) and isinstance(b, type_link.TProj):
                if a.trait_name != b.trait_name or a.assoc_name != b.assoc_name:
                    raise type_link.TypeCheckError(
                        f"Projection mismatch between {a} and {b}", mod.module_id, binding_name
                    )
                unify(a.target, b.target, subst, binding_name, deferred)
                return
            if deferred is not None and (
                isinstance(a, type_link.TProj) or isinstance(b, type_link.TProj)
            ):
                deferred.append((a, b))
                return
            raise type_link.TypeCheckError(
                f"Cannot unify {a} with {b}", mod.module_id, binding_name
            )

        def reduce_single_constraint(
            constraint: type_link.TraitConstraint,
            depth: int,
            stack: frozenset[type_link.TraitConstraint],
        ) -> list[type_link.TraitConstraint]:
            norm_tgt = _normalize_type(constraint.target, impls_by_trait)
            norm_c = type_link.TraitConstraint(constraint.trait_name, norm_tgt)
            if norm_c in stack or depth > 32:
                raise type_link.TypeCheckError(
                    f"Cyclic or excessive constraint reduction for '{constraint.trait_name}'",
                    mod.module_id,
                    constraint.trait_name,
                )
            for imp in impls_by_trait.get(norm_c.trait_name, ()):
                sigma: dict[str, type_link.TypeTerm] = {}
                head_norm = _normalize_type(imp.head, impls_by_trait)
                if _one_way_match(head_norm, norm_tgt, sigma):
                    next_stack = stack | {norm_c}
                    out: list[type_link.TraitConstraint] = []
                    for bnd in imp.bounds:
                        inst = type_link.TraitConstraint(
                            bnd.trait_name, _apply_subst(sigma, bnd.target, chase=False)
                        )
                        out.extend(reduce_single_constraint(inst, depth + 1, next_stack))
                    return out
            if isinstance(norm_tgt, type_link.TVar):
                return [norm_c]
            raise type_link.TypeCheckError(
                f"No matching implementation for {norm_c.trait_name} on {norm_tgt}",
                mod.module_id,
                norm_c.trait_name,
            )

        def reduce_all_constraints(
            constraints: Sequence[type_link.TraitConstraint],
            subst: dict[str, type_link.TypeTerm],
        ) -> list[type_link.TraitConstraint]:
            out: list[type_link.TraitConstraint] = []
            for c in constraints:
                resolved_c = type_link.TraitConstraint(
                    c.trait_name, _apply_subst(subst, c.target)
                )
                out.extend(reduce_single_constraint(resolved_c, 0, frozenset()))
            return out

        def drain_pending(
            subst: dict[str, type_link.TypeTerm],
            deferred: list[tuple[type_link.TypeTerm, type_link.TypeTerm]],
            pending_fields: list[_PendingField],
            protected_ftv: set[str],
            binding_name: str,
        ) -> None:
            for a, b in deferred:
                unify(a, b, subst, binding_name, None)
            deferred.clear()
            while pending_fields:
                progress = False
                remaining: list[_PendingField] = []
                for pf in pending_fields:
                    tgt = _normalize_type(_apply_subst(subst, pf.target_ty), impls_by_trait)
                    if isinstance(tgt, type_link.TRecord):
                        matched_ty: type_link.TypeTerm | None = None
                        for fname, fty in tgt.fields:
                            if fname == pf.field_name:
                                matched_ty = fty
                                break
                        if matched_ty is None:
                            raise type_link.TypeCheckError(
                                f"Missing record field '{pf.field_name}'",
                                mod.module_id,
                                pf.binding_name,
                            )
                        unify(pf.result_ty, matched_ty, subst, pf.binding_name, None)
                        progress = True
                    elif isinstance(tgt, type_link.TVar) and tgt.name in protected_ftv:
                        remaining.append(pf)
                    else:
                        raise type_link.TypeCheckError(
                            f"Cannot project field '{pf.field_name}' from non-record type {tgt}",
                            mod.module_id,
                            pf.binding_name,
                        )
                pending_fields[:] = remaining
                if not progress:
                    break

        def env_ftv(
            env: dict[str, type_link.Scheme], subst: dict[str, type_link.TypeTerm]
        ) -> set[str]:
            out: set[str] = set()
            for sch in env.values():
                q_set = set(sch.quantified)
                b_ftv = _ftv(_apply_subst(subst, sch.body))
                for c in sch.constraints:
                    b_ftv.update(_ftv(_apply_subst(subst, c.target)))
                out.update(b_ftv - q_set)
            return out

        def infer(
            expr: type_link.Expr,
            env: dict[str, type_link.Scheme],
            subst: dict[str, type_link.TypeTerm],
            binding_name: str,
            deferred: list[tuple[type_link.TypeTerm, type_link.TypeTerm]],
            pending_fields: list[_PendingField],
        ) -> tuple[type_link.TypeTerm, list[type_link.TraitConstraint]]:
            if isinstance(expr, type_link.Var):
                sch = lookup_var(expr.name, env, binding_name)
                return instantiate_scheme(sch)
            if isinstance(expr, type_link.Lit):
                return type_link.TCon(expr.kind, ()), []
            if isinstance(expr, type_link.Lam):
                param_ty = fresh_var()
                body_env = dict(env)
                body_env[expr.param] = type_link.Scheme((), param_ty, ())
                ret_ty, cs = infer(expr.body, body_env, subst, binding_name, deferred, pending_fields)
                return type_link.TFun(param_ty, ret_ty), cs
            if isinstance(expr, type_link.App):
                func_ty, f_cs = infer(expr.func, env, subst, binding_name, deferred, pending_fields)
                arg_ty, a_cs = infer(expr.arg, env, subst, binding_name, deferred, pending_fields)
                ret_ty = fresh_var()
                unify(func_ty, type_link.TFun(arg_ty, ret_ty), subst, binding_name, deferred)
                return ret_ty, f_cs + a_cs
            if isinstance(expr, type_link.Record):
                seen_names: set[str] = set()
                field_types: list[tuple[str, type_link.TypeTerm]] = []
                cs: list[type_link.TraitConstraint] = []
                for fname, fexpr in expr.fields:
                    if fname in seen_names:
                        raise type_link.TypeCheckError(
                            f"Duplicate record field '{fname}'", mod.module_id, binding_name
                        )
                    seen_names.add(fname)
                    fty, fcs = infer(fexpr, env, subst, binding_name, deferred, pending_fields)
                    field_types.append((fname, fty))
                    cs.extend(fcs)
                return type_link.TRecord(tuple(field_types)), cs
            if isinstance(expr, type_link.FieldAccess):
                tgt_ty, cs = infer(expr.target, env, subst, binding_name, deferred, pending_fields)
                res_ty = fresh_var()
                pending_fields.append(_PendingField(tgt_ty, expr.field_name, res_ty, binding_name))
                return res_ty, cs
            if isinstance(expr, type_link.TraitMethodCall):
                if expr.trait_name not in direct_traits:
                    raise type_link.TypeCheckError(
                        f"Unknown or non-visible trait '{expr.trait_name}'",
                        mod.module_id,
                        expr.trait_name,
                    )
                td = direct_traits[expr.trait_name]
                msig: type_link.MethodSig | None = None
                for m in td.methods:
                    if m.name == expr.method_name:
                        msig = m
                        break
                if msig is None:
                    raise type_link.TypeCheckError(
                        f"Unknown method '{expr.method_name}' on trait '{expr.trait_name}'",
                        mod.module_id,
                        expr.trait_name,
                    )
                if len(expr.args) != len(msig.params):
                    raise type_link.TypeCheckError(
                        f"Method '{expr.method_name}' arity mismatch",
                        mod.module_id,
                        binding_name,
                    )
                recv_ty, cs = infer(expr.receiver, env, subst, binding_name, deferred, pending_fields)
                arg_tys: list[type_link.TypeTerm] = []
                for arg in expr.args:
                    aty, acs = infer(arg, env, subst, binding_name, deferred, pending_fields)
                    arg_tys.append(aty)
                    cs.extend(acs)

                sig_vars = _ftv(msig.ret)
                for p in msig.params:
                    sig_vars.update(_ftv(p))
                sig_vars.add(td.type_param)
                sig_map: dict[str, type_link.TypeTerm] = {v: fresh_var() for v in sig_vars}
                unify(sig_map[td.type_param], recv_ty, subst, binding_name, deferred)
                for p_sig, arg_ty in zip(msig.params, arg_tys):
                    unify(_apply_subst(sig_map, p_sig, chase=False), arg_ty, subst, binding_name, deferred)
                ret_ty = _apply_subst(sig_map, msig.ret, chase=False)
                cs.append(type_link.TraitConstraint(td.name, recv_ty))
                return ret_ty, cs
            assert isinstance(expr, type_link.Let)
            val_deferred: list[tuple[type_link.TypeTerm, type_link.TypeTerm]] = []
            val_pending: list[_PendingField] = []
            val_ty, val_cs = infer(
                expr.value, env, subst, binding_name, val_deferred, val_pending
            )
            body_env = dict(env)
            if _is_syntactic_value(expr.value):
                outer_ftv = env_ftv(env, subst)
                drain_pending(subst, val_deferred, val_pending, outer_ftv, binding_name)
                pending_fields.extend(val_pending)
                pinned_ftv = set(outer_ftv)
                for pf in val_pending:
                    pinned_ftv.update(_ftv(_apply_subst(subst, pf.result_ty)))
                val_ty = _normalize_type(_apply_subst(subst, val_ty), impls_by_trait)
                val_ftv = _ftv(val_ty)
                reduced = reduce_all_constraints(val_cs, subst)
                outer_cs: list[type_link.TraitConstraint] = []
                local_cs: list[type_link.TraitConstraint] = []
                for c in reduced:
                    c_ftv = _ftv(c.target)
                    if c_ftv <= outer_ftv:
                        outer_cs.append(c)
                    else:
                        for v in c_ftv:
                            if v not in val_ftv and v not in outer_ftv:
                                raise type_link.TypeCheckError(
                                    f"Ambiguous trait constraint {c} in let-binding '{expr.name}'",
                                    mod.module_id,
                                    c.trait_name,
                                )
                        local_cs.append(c)
                simplified = _simplify_constraints(local_cs, all_traits)
                q_vars = val_ftv - pinned_ftv
                body_env[expr.name] = type_link.Scheme(
                    tuple(sorted(q_vars)), val_ty, simplified
                )
                body_ty, body_cs = infer(
                    expr.body, body_env, subst, binding_name, deferred, pending_fields
                )
                return body_ty, outer_cs + body_cs
            deferred.extend(val_deferred)
            pending_fields.extend(val_pending)
            body_env[expr.name] = type_link.Scheme((), val_ty, ())
            body_ty, body_cs = infer(
                expr.body, body_env, subst, binding_name, deferred, pending_fields
            )
            return body_ty, val_cs + body_cs

        sccs = _binding_sccs(mod.bindings)
        for scc in sccs:
            subst: dict[str, type_link.TypeTerm] = {}
            deferred: list[tuple[type_link.TypeTerm, type_link.TypeTerm]] = []
            pending_fields: list[_PendingField] = []
            scc_env = dict(module_env)

            if len(scc) == 1 and scc[0].name not in _free_local_vars(
                scc[0].expr, set(), {scc[0].name}
            ):
                b = scc[0]
                inferred_ty, raw_cs = infer(
                    b.expr, scc_env, subst, b.name, deferred, pending_fields
                )
                drain_pending(subst, deferred, pending_fields, set(), b.name)
                resolved_ty = _normalize_type(_apply_subst(subst, inferred_ty), impls_by_trait)
                ty_ftv = _ftv(resolved_ty)
                if not _is_syntactic_value(b.expr) and ty_ftv:
                    raise type_link.TypeCheckError(
                        f"Value restriction violated for expansive binding '{b.name}'",
                        mod.module_id,
                        b.name,
                    )
                reduced = reduce_all_constraints(raw_cs, subst)
                for c in reduced:
                    for v in _ftv(c.target):
                        if v not in ty_ftv:
                            raise type_link.TypeCheckError(
                                f"Ambiguous trait constraint {c} in binding '{b.name}'",
                                mod.module_id,
                                c.trait_name,
                            )
                simplified = _simplify_constraints(reduced, all_traits)
                module_env[b.name] = _alpha_normalize_scheme(resolved_ty, simplified)
            else:
                mono_vars = {b.name: fresh_var() for b in scc}
                for b in scc:
                    scc_env[b.name] = type_link.Scheme((), mono_vars[b.name], ())
                all_raw_cs: list[type_link.TraitConstraint] = []
                for b in scc:
                    inferred_ty, b_cs = infer(
                        b.expr, scc_env, subst, b.name, deferred, pending_fields
                    )
                    unify(mono_vars[b.name], inferred_ty, subst, b.name, deferred)
                    all_raw_cs.extend(b_cs)
                drain_pending(subst, deferred, pending_fields, set(), scc[0].name)

                resolved_tys: dict[str, type_link.TypeTerm] = {}
                all_body_ftv: set[str] = set()
                for b in scc:
                    rty = _normalize_type(_apply_subst(subst, mono_vars[b.name]), impls_by_trait)
                    b_ftv = _ftv(rty)
                    if not _is_syntactic_value(b.expr) and b_ftv:
                        raise type_link.TypeCheckError(
                            f"Value restriction violated for expansive binding '{b.name}'",
                            mod.module_id,
                            b.name,
                        )
                    resolved_tys[b.name] = rty
                    all_body_ftv.update(b_ftv)

                reduced = reduce_all_constraints(all_raw_cs, subst)
                for c in reduced:
                    for v in _ftv(c.target):
                        if v not in all_body_ftv:
                            raise type_link.TypeCheckError(
                                f"Ambiguous trait constraint {c} in binding group",
                                mod.module_id,
                                c.trait_name,
                            )
                for b in scc:
                    rty = resolved_tys[b.name]
                    b_ftv = _ftv(rty)
                    b_cs = [c for c in reduced if _ftv(c.target) <= b_ftv]
                    simplified = _simplify_constraints(b_cs, all_traits)
                    module_env[b.name] = _alpha_normalize_scheme(rty, simplified)

        return module_env

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:02:52Z
# LAST_CHANGED: 2026-11-22T18:02:52Z
# CHANGES:
# - [2026-11-22T18:02:52Z] [kind:behavior] [Lines: NEW] Delta: Updated +38 (_dedup_ordered, _find_cycle, _topological_order, _ftv)
# COVERAGE_AUDIT: 2026-11-22T18:02:52Z
# QA_AUDIT: 2026-11-22T18:02:52Z
# TEST_REQ_AUDIT: 2026-11-22T18:02:52Z
# --- END AUTOFAB METADATA ---

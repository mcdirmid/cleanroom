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

    def __post_init__(self) -> None:
        super().__init__(self.message)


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

    @test_only
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        """Return a canonical digest string of module_id's most recent certified exported signature."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:34:45Z
# LAST_CHANGED: 2026-11-30T21:34:45Z
# CHANGES:
# - [2026-11-30T21:34:45Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-30T21:34:45Z
# QA_AUDIT: 2026-11-30T21:34:45Z
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""In-memory incremental polymorphic type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Collection, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple
from support.lib.framework import operation, override
from support.lib.lifecycle import InTier, SystemTier, singleton, system
from . import type_link


_MAX_DISCHARGE_DEPTH = 32


@dataclass(frozen=True)
class _CertifiedSnapshot:
    bindings: Dict[str, type_link.Scheme]
    signature_digest: str
    traits_key: Tuple[object, ...]
    impls_key: Tuple[object, ...]


class _FreshVarGen:
    def __init__(self, prefix: str = "_t") -> None:
        self._prefix = prefix
        self._counter = 0

    def fresh(self) -> type_link.TVar:
        name = f"{self._prefix}{self._counter}"
        self._counter += 1
        return type_link.TVar(name)


def _check_record_fields_unique(
    fields: Tuple[Tuple[str, object], ...],
    module_id: str,
) -> None:
    seen: Set[str] = set()
    for fname, _ in fields:
        if fname in seen:
            raise type_link.TypeCheckError(
                message=f"Duplicate record field '{fname}'",
                module_id=module_id,
            )
        seen.add(fname)


def _validate_type_records(term: type_link.TypeTerm, module_id: str) -> None:
    if isinstance(term, type_link.TVar):
        return
    if isinstance(term, type_link.TCon):
        for arg in term.args:
            _validate_type_records(arg, module_id)
        return
    if isinstance(term, type_link.TFun):
        _validate_type_records(term.param, module_id)
        _validate_type_records(term.ret, module_id)
        return
    if isinstance(term, type_link.TRecord):
        _check_record_fields_unique(term.fields, module_id)
        for _, ftype in term.fields:
            _validate_type_records(ftype, module_id)
        return
    assert isinstance(term, type_link.TProj)
    _validate_type_records(term.target, module_id)


def _apply_pure_subst(
    subst: Dict[str, type_link.TypeTerm],
    term: type_link.TypeTerm,
) -> type_link.TypeTerm:
    if isinstance(term, type_link.TVar):
        return subst.get(term.name, term)
    if isinstance(term, type_link.TCon):
        return type_link.TCon(
            term.name,
            tuple(_apply_pure_subst(subst, a) for a in term.args),
        )
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _apply_pure_subst(subst, term.param),
            _apply_pure_subst(subst, term.ret),
        )
    if isinstance(term, type_link.TRecord):
        sorted_fields = sorted(
            ((fn, _apply_pure_subst(subst, ft)) for fn, ft in term.fields),
            key=lambda pair: pair[0],
        )
        return type_link.TRecord(tuple(sorted_fields))
    assert isinstance(term, type_link.TProj)
    return type_link.TProj(
        _apply_pure_subst(subst, term.target),
        term.trait_name,
        term.assoc_name,
    )


def _pattern_match(
    pattern: type_link.TypeTerm,
    target: type_link.TypeTerm,
    bindings: Dict[str, type_link.TypeTerm],
) -> bool:
    if isinstance(pattern, type_link.TVar):
        bound = bindings.get(pattern.name)
        if bound is not None:
            return bound == target
        bindings[pattern.name] = target
        return True
    if isinstance(pattern, type_link.TCon) and isinstance(target, type_link.TCon):
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(
            _pattern_match(pa, ta, bindings)
            for pa, ta in zip(pattern.args, target.args)
        )
    if isinstance(pattern, type_link.TFun) and isinstance(target, type_link.TFun):
        return _pattern_match(pattern.param, target.param, bindings) and _pattern_match(
            pattern.ret, target.ret, bindings
        )
    if isinstance(pattern, type_link.TRecord) and isinstance(target, type_link.TRecord):
        pfields = sorted(pattern.fields, key=lambda pair: pair[0])
        tfields = sorted(target.fields, key=lambda pair: pair[0])
        if len(pfields) != len(tfields):
            return False
        for (pn, pt), (tn, tt) in zip(pfields, tfields):
            if pn != tn or not _pattern_match(pt, tt, bindings):
                return False
        return True
    if isinstance(pattern, type_link.TProj) and isinstance(target, type_link.TProj):
        if pattern.trait_name != target.trait_name or pattern.assoc_name != target.assoc_name:
            return False
        return _pattern_match(pattern.target, target.target, bindings)
    return False


def _normalize_type(
    term: type_link.TypeTerm,
    subst: Dict[str, type_link.TypeTerm],
    visible_impls: Dict[str, List[type_link.TraitImpl]],
    seen: FrozenSet[type_link.TProj] = frozenset(),
    depth: int = 0,
) -> type_link.TypeTerm:
    if isinstance(term, type_link.TVar):
        bound = subst.get(term.name)
        if bound is not None:
            return _normalize_type(bound, subst, visible_impls, seen, depth)
        return term
    if isinstance(term, type_link.TCon):
        return type_link.TCon(
            term.name,
            tuple(_normalize_type(a, subst, visible_impls, seen, depth) for a in term.args),
        )
    if isinstance(term, type_link.TFun):
        return type_link.TFun(
            _normalize_type(term.param, subst, visible_impls, seen, depth),
            _normalize_type(term.ret, subst, visible_impls, seen, depth),
        )
    if isinstance(term, type_link.TRecord):
        sorted_fields = sorted(
            (
                (fn, _normalize_type(ft, subst, visible_impls, seen, depth))
                for fn, ft in term.fields
            ),
            key=lambda pair: pair[0],
        )
        return type_link.TRecord(tuple(sorted_fields))
    assert isinstance(term, type_link.TProj)
    norm_target = _normalize_type(term.target, subst, visible_impls, seen, depth)
    proj = type_link.TProj(norm_target, term.trait_name, term.assoc_name)
    if proj in seen or depth >= _MAX_DISCHARGE_DEPTH:
        return proj
    for impl in visible_impls.get(term.trait_name, ()):
        match_bindings: Dict[str, type_link.TypeTerm] = {}
        norm_head = _normalize_term_records(impl.head)
        if _pattern_match(norm_head, norm_target, match_bindings):
            assoc_map = dict(impl.assoc_bindings)
            rhs = assoc_map.get(term.assoc_name)
            if rhs is None:
                return proj
            inst_rhs = _apply_pure_subst(match_bindings, rhs)
            return _normalize_type(
                inst_rhs,
                subst,
                visible_impls,
                seen | {proj},
                depth + 1,
            )
    return proj


def _normalize_term_records(term: type_link.TypeTerm) -> type_link.TypeTerm:
    return _apply_pure_subst({}, term)


def _ftv(term: type_link.TypeTerm) -> Set[str]:
    if isinstance(term, type_link.TVar):
        return {term.name}
    if isinstance(term, type_link.TCon):
        res: Set[str] = set()
        for a in term.args:
            res |= _ftv(a)
        return res
    if isinstance(term, type_link.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link.TRecord):
        res_rec: Set[str] = set()
        for _, ft in term.fields:
            res_rec |= _ftv(ft)
        return res_rec
    assert isinstance(term, type_link.TProj)
    return _ftv(term.target)


def _ftv_ordered(term: type_link.TypeTerm, seen: Set[str], order: List[str]) -> None:
    if isinstance(term, type_link.TVar):
        if term.name not in seen:
            seen.add(term.name)
            order.append(term.name)
        return
    if isinstance(term, type_link.TCon):
        for a in term.args:
            _ftv_ordered(a, seen, order)
        return
    if isinstance(term, type_link.TFun):
        _ftv_ordered(term.param, seen, order)
        _ftv_ordered(term.ret, seen, order)
        return
    if isinstance(term, type_link.TRecord):
        for _, ft in sorted(term.fields, key=lambda pair: pair[0]):
            _ftv_ordered(ft, seen, order)
        return
    assert isinstance(term, type_link.TProj)
    _ftv_ordered(term.target, seen, order)


def _freshen_term(term: type_link.TypeTerm, gen: _FreshVarGen) -> type_link.TypeTerm:
    order: List[str] = []
    _ftv_ordered(term, set(), order)
    mapping: Dict[str, type_link.TypeTerm] = {v: gen.fresh() for v in order}
    return _apply_pure_subst(mapping, term)


def _type_sort_key(term: type_link.TypeTerm) -> Tuple[object, ...]:
    if isinstance(term, type_link.TVar):
        return (0, term.name)
    if isinstance(term, type_link.TCon):
        return (1, term.name, tuple(_type_sort_key(a) for a in term.args))
    if isinstance(term, type_link.TFun):
        return (2, _type_sort_key(term.param), _type_sort_key(term.ret))
    if isinstance(term, type_link.TRecord):
        return (
            3,
            tuple((fn, _type_sort_key(ft)) for fn, ft in sorted(term.fields, key=lambda p: p[0])),
        )
    assert isinstance(term, type_link.TProj)
    return (4, _type_sort_key(term.target), term.trait_name, term.assoc_name)


def _alpha_normalize_term(term: type_link.TypeTerm) -> type_link.TypeTerm:
    order: List[str] = []
    _ftv_ordered(_normalize_term_records(term), set(), order)
    mapping: Dict[str, type_link.TypeTerm] = {
        v: type_link.TVar(f"t{idx}") for idx, v in enumerate(order)
    }
    return _apply_pure_subst(mapping, term)


def _alpha_normalize_scheme(
    body: type_link.TypeTerm,
    constraints: Sequence[type_link.TraitConstraint],
) -> type_link.Scheme:
    norm_body = _normalize_term_records(body)
    body_order: List[str] = []
    _ftv_ordered(norm_body, set(), body_order)
    mapping: Dict[str, type_link.TypeTerm] = {}
    norm_quantified: List[str] = []
    for name in body_order:
        canon = f"t{len(norm_quantified)}"
        mapping[name] = type_link.TVar(canon)
        norm_quantified.append(canon)
    final_body = _apply_pure_subst(mapping, norm_body)
    mapped_constraints = {
        type_link.TraitConstraint(
            c.trait_name,
            _apply_pure_subst(mapping, _normalize_term_records(c.target)),
        )
        for c in constraints
    }
    sorted_constraints = sorted(
        mapped_constraints,
        key=lambda c: (c.trait_name, _type_sort_key(c.target)),
    )
    return type_link.Scheme(
        quantified=tuple(norm_quantified),
        body=final_body,
        constraints=tuple(sorted_constraints),
    )


def _unify(
    t1: type_link.TypeTerm,
    t2: type_link.TypeTerm,
    subst: Dict[str, type_link.TypeTerm],
    visible_impls: Dict[str, List[type_link.TraitImpl]],
    module_id: str,
) -> None:
    a = _normalize_type(t1, subst, visible_impls)
    b = _normalize_type(t2, subst, visible_impls)
    if a == b:
        return
    if isinstance(a, type_link.TVar):
        if a.name in _ftv(b):
            raise type_link.TypeCheckError(
                message=f"Occurs check failed binding '{a.name}'",
                module_id=module_id,
            )
        subst[a.name] = b
        return
    if isinstance(b, type_link.TVar):
        if b.name in _ftv(a):
            raise type_link.TypeCheckError(
                message=f"Occurs check failed binding '{b.name}'",
                module_id=module_id,
            )
        subst[b.name] = a
        return
    if isinstance(a, type_link.TCon) and isinstance(b, type_link.TCon):
        if a.name != b.name or len(a.args) != len(b.args):
            raise type_link.TypeCheckError(
                message=f"Type constructor mismatch: '{a.name}' vs '{b.name}'",
                module_id=module_id,
            )
        for xa, xb in zip(a.args, b.args):
            _unify(xa, xb, subst, visible_impls, module_id)
        return
    if isinstance(a, type_link.TFun) and isinstance(b, type_link.TFun):
        _unify(a.param, b.param, subst, visible_impls, module_id)
        _unify(a.ret, b.ret, subst, visible_impls, module_id)
        return
    if isinstance(a, type_link.TRecord) and isinstance(b, type_link.TRecord):
        if len(a.fields) != len(b.fields):
            raise type_link.TypeCheckError(
                message="Record field count mismatch",
                module_id=module_id,
            )
        for (fa, ta), (fb, tb) in zip(a.fields, b.fields):
            if fa != fb:
                raise type_link.TypeCheckError(
                    message=f"Record field mismatch: '{fa}' vs '{fb}'",
                    module_id=module_id,
                )
            _unify(ta, tb, subst, visible_impls, module_id)
        return
    if isinstance(a, type_link.TProj) and isinstance(b, type_link.TProj):
        if a.trait_name != b.trait_name or a.assoc_name != b.assoc_name:
            raise type_link.TypeCheckError(
                message=f"Projection mismatch: '{a.trait_name}.{a.assoc_name}' vs '{b.trait_name}.{b.assoc_name}'",
                module_id=module_id,
            )
        _unify(a.target, b.target, subst, visible_impls, module_id)
        return
    raise type_link.TypeCheckError(
        message="Type unification mismatch",
        module_id=module_id,
    )


def _is_syntactic_value(expr: type_link.Expr) -> bool:
    if isinstance(expr, (type_link.Var, type_link.Lit, type_link.Lam)):
        return True
    if isinstance(expr, type_link.Record):
        return all(_is_syntactic_value(fexpr) for _, fexpr in expr.fields)
    if isinstance(expr, type_link.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _free_unqualified_vars(expr: type_link.Expr, bound: FrozenSet[str]) -> Set[str]:
    if isinstance(expr, type_link.Var):
        if "." in expr.name or expr.name in bound:
            return set()
        return {expr.name}
    if isinstance(expr, type_link.Lit):
        return set()
    if isinstance(expr, type_link.Lam):
        return _free_unqualified_vars(expr.body, bound | {expr.param})
    if isinstance(expr, type_link.App):
        return _free_unqualified_vars(expr.func, bound) | _free_unqualified_vars(
            expr.arg, bound
        )
    if isinstance(expr, type_link.Let):
        return _free_unqualified_vars(expr.value, bound) | _free_unqualified_vars(
            expr.body, bound | {expr.name}
        )
    if isinstance(expr, type_link.Record):
        res: Set[str] = set()
        for _, fexpr in expr.fields:
            res |= _free_unqualified_vars(fexpr, bound)
        return res
    if isinstance(expr, type_link.FieldAccess):
        return _free_unqualified_vars(expr.target, bound)
    assert isinstance(expr, type_link.TraitMethodCall)
    res_call = _free_unqualified_vars(expr.receiver, bound)
    for arg in expr.args:
        res_call |= _free_unqualified_vars(arg, bound)
    return res_call


def _topological_order_and_cycle_check(modules: Dict[str, type_link.ModuleDef]) -> List[str]:
    state: Dict[str, int] = {mid: 0 for mid in modules}
    stack: List[str] = []
    order: List[str] = []

    def visit(mid: str) -> None:
        state[mid] = 1
        stack.append(mid)
        for imp in modules[mid].imports:
            st = state[imp]
            if st == 1:
                idx = stack.index(imp)
                cycle = tuple(stack[idx:] + [imp])
                raise type_link.ModuleDependencyCycleError(
                    message=f"Module dependency cycle: {' -> '.join(cycle)}",
                    cycle=cycle,
                )
            if st == 0:
                visit(imp)
        stack.pop()
        state[mid] = 2
        order.append(mid)

    for mid in sorted(modules.keys()):
        if state[mid] == 0:
            visit(mid)
    return order


def _collect_transitive_closure(
    root_id: str,
    modules: Dict[str, type_link.ModuleDef],
) -> List[str]:
    visited: Set[str] = set()
    closure: List[str] = []

    def visit(mid: str) -> None:
        if mid in visited:
            return
        visited.add(mid)
        for imp in modules[mid].imports:
            visit(imp)
        closure.append(mid)

    visit(root_id)
    return closure


def _supertrait_closure(
    trait_name: str,
    supertraits_map: Dict[str, Tuple[str, ...]],
) -> Set[str]:
    closure: Set[str] = set()
    stack = list(supertraits_map.get(trait_name, ()))
    while stack:
        sup = stack.pop()
        if sup not in closure:
            closure.add(sup)
            stack.extend(supertraits_map.get(sup, ()))
    return closure


def _canonical_trait_key(trait: type_link.TraitDef) -> Tuple[object, ...]:
    methods_key = tuple(
        (
            m.name,
            tuple(_type_sort_key(_normalize_term_records(p)) for p in m.params),
            _type_sort_key(_normalize_term_records(m.ret)),
        )
        for m in trait.methods
    )
    return (trait.name, trait.type_param, trait.supertraits, methods_key, trait.assoc_types)


def _canonical_impl_key(impl: type_link.TraitImpl) -> Tuple[object, ...]:
    bounds_key = tuple(
        (b.trait_name, _type_sort_key(_normalize_term_records(b.target)))
        for b in impl.bounds
    )
    assoc_key = tuple(
        (an, _type_sort_key(_normalize_term_records(at)))
        for an, at in impl.assoc_bindings
    )
    return (
        impl.trait_name,
        _type_sort_key(_normalize_term_records(impl.head)),
        bounds_key,
        assoc_key,
    )


def _compute_signature_digest(
    module: type_link.ModuleDef,
    bindings: Dict[str, type_link.Scheme],
) -> str:
    bindings_repr = tuple(
        (
            bname,
            scheme.quantified,
            _type_sort_key(scheme.body),
            tuple((c.trait_name, _type_sort_key(c.target)) for c in scheme.constraints),
        )
        for bname, scheme in sorted(bindings.items())
    )
    type_decls_repr = tuple(sorted(module.type_decls))
    traits_repr = tuple(
        sorted((_canonical_trait_key(t) for t in module.traits), key=lambda k: str(k[0]))
    )
    impls_repr = tuple(
        sorted(
            (
                (impl.trait_name, _type_sort_key(_alpha_normalize_term(impl.head)))
                for impl in module.impls
            ),
            key=lambda item: (item[0], str(item[1])),
        )
    )
    payload = repr((bindings_repr, type_decls_repr, traits_repr, impls_repr)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _binding_sccs(bindings: Tuple[type_link.BindingDef, ...]) -> List[List[type_link.BindingDef]]:
    binding_names = {b.name for b in bindings}
    by_name = {b.name: b for b in bindings}
    deps: Dict[str, List[str]] = {}
    for b in bindings:
        fvs = _free_unqualified_vars(b.expr, frozenset())
        deps[b.name] = [v for v in fvs if v in binding_names]

    index_counter = 0
    indices: Dict[str, int] = {}
    lowlink: Dict[str, int] = {}
    on_stack: Set[str] = set()
    stack: List[str] = []
    sccs: List[List[type_link.BindingDef]] = []

    def strongconnect(name: str) -> None:
        nonlocal index_counter
        indices[name] = index_counter
        lowlink[name] = index_counter
        index_counter += 1
        stack.append(name)
        on_stack.add(name)

        for dep in sorted(deps[name]):
            if dep not in indices:
                strongconnect(dep)
                lowlink[name] = min(lowlink[name], lowlink[dep])
            elif dep in on_stack:
                lowlink[name] = min(lowlink[name], indices[dep])

        if lowlink[name] == indices[name]:
            comp: List[type_link.BindingDef] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(by_name[w])
                if w == name:
                    break
            sccs.append(comp)

    for b in bindings:
        if b.name not in indices:
            strongconnect(b.name)
    return sccs


@singleton
class TypeLinkerImpl(type_link.TypeLinker, InTier[SystemTier]):
    """In-memory incremental polymorphic type checker, trait coherence verifier, and module linker."""

    tier = system

    def __init__(self) -> None:
        self._modules: Dict[str, type_link.ModuleDef] = {}
        self._checked: Dict[str, bool] = {}
        self._recheck_counts: Dict[str, int] = {}
        self._snapshots: Dict[str, _CertifiedSnapshot] = {}
        self._self_modified: Set[str] = set()

    @override
    @operation
    def register_module(self, module: type_link.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        mid = module.module_id
        if mid in self._modules:
            raise type_link.DuplicateModuleError(
                message=f"Module '{mid}' is already registered",
                module_id=mid,
            )
        if mid in module.imports:
            raise type_link.ModuleDependencyCycleError(
                message=f"Module '{mid}' cannot import itself",
                cycle=(mid, mid),
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    message=f"Module '{mid}' references unregistered import '{imp}'",
                    module_id=mid,
                    missing_import=imp,
                )
        self._modules[mid] = module
        self._checked[mid] = False
        self._recheck_counts[mid] = 0
        self._self_modified.add(mid)

    @override
    @operation
    def update_module(self, module: type_link.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        mid = module.module_id
        if mid not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{mid}' is not registered",
                module_id=mid,
            )
        for imp in module.imports:
            if imp not in self._modules:
                raise type_link.MissingImportError(
                    message=f"Module '{mid}' references unregistered import '{imp}'",
                    module_id=mid,
                    missing_import=imp,
                )
        staged_modules = dict(self._modules)
        staged_modules[mid] = module
        _topological_order_and_cycle_check(staged_modules)

        self._modules = staged_modules
        self._self_modified.add(mid)
        self._invalidate_reverse_dependents(mid)

    def _invalidate_reverse_dependents(self, root_id: str) -> None:
        reverse_deps: Dict[str, List[str]] = {mid: [] for mid in self._modules}
        for mid, mod in self._modules.items():
            for imp in mod.imports:
                reverse_deps[imp].append(mid)
        queue = [root_id]
        visited: Set[str] = set()
        while queue:
            cur = queue.pop()
            if cur in visited:
                continue
            visited.add(cur)
            self._checked[cur] = False
            queue.extend(reverse_deps[cur])

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        for other_id in sorted(self._modules.keys()):
            if module_id in self._modules[other_id].imports:
                raise type_link.MissingImportError(
                    message=f"Module '{module_id}' is still imported by '{other_id}'",
                    module_id=other_id,
                    missing_import=module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._recheck_counts[module_id]
        self._snapshots.pop(module_id, None)
        self._self_modified.discard(module_id)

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
        staged_self_mod = set(self._self_modified)

        removed_recheck_targets: Set[str] = set()
        for rem_id in removals:
            if rem_id not in staged_modules:
                raise type_link.UnknownModuleError(
                    message=f"Module '{rem_id}' is not registered",
                    module_id=rem_id,
                )
            del staged_modules[rem_id]
            del staged_checked[rem_id]
            del staged_counts[rem_id]
            staged_snapshots.pop(rem_id, None)
            staged_self_mod.discard(rem_id)
            removed_recheck_targets.add(rem_id)

        for mod in upserts:
            mid = mod.module_id
            was_present = mid in staged_modules
            staged_modules[mid] = mod
            staged_checked[mid] = False
            staged_self_mod.add(mid)
            if not was_present:
                staged_counts[mid] = 0

        for mid, mod in staged_modules.items():
            for imp in mod.imports:
                if imp not in staged_modules:
                    raise type_link.MissingImportError(
                        message=f"Module '{mid}' references missing import '{imp}'",
                        module_id=mid,
                        missing_import=imp,
                    )

        topo_order = _topological_order_and_cycle_check(staged_modules)
        for mid in topo_order:
            mod = staged_modules[mid]
            if any(
                (not staged_checked[imp]) or (imp in removed_recheck_targets)
                for imp in mod.imports
            ):
                staged_checked[mid] = False

        report = self._run_staged_check(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_self_mod,
            topo_order,
        )
        self._modules = staged_modules
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._self_modified = staged_self_mod
        return report

    @override
    @operation
    def check_workspace(self) -> type_link.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_counts = dict(self._recheck_counts)
        staged_snapshots = dict(self._snapshots)
        staged_self_mod = set(self._self_modified)

        topo_order = _topological_order_and_cycle_check(staged_modules)
        report = self._run_staged_check(
            staged_modules,
            staged_checked,
            staged_counts,
            staged_snapshots,
            staged_self_mod,
            topo_order,
        )
        self._checked = staged_checked
        self._recheck_counts = staged_counts
        self._snapshots = staged_snapshots
        self._self_modified = staged_self_mod
        return report

    def _run_staged_check(
        self,
        modules: Dict[str, type_link.ModuleDef],
        checked: Dict[str, bool],
        recheck_counts: Dict[str, int],
        snapshots: Dict[str, _CertifiedSnapshot],
        self_modified: Set[str],
        topo_order: List[str],
    ) -> type_link.WorkspaceReport:
        checked_modules: List[str] = []
        skipped_modules: List[str] = []
        early_cutoff_ok: Dict[str, bool] = {}
        trait_or_impl_changed: Dict[str, bool] = {}

        for mid in topo_order:
            mod = modules[mid]
            if checked.get(mid, False):
                skipped_modules.append(mid)
                early_cutoff_ok[mid] = True
                trait_or_impl_changed[mid] = False
                continue

            prev_snap = snapshots.get(mid)
            can_skip = (
                prev_snap is not None
                and mid not in self_modified
                and all(early_cutoff_ok[imp] for imp in mod.imports)
                and not any(trait_or_impl_changed[imp] for imp in mod.imports)
            )
            if can_skip:
                checked[mid] = True
                skipped_modules.append(mid)
                early_cutoff_ok[mid] = True
                trait_or_impl_changed[mid] = False
                continue

            exported_bindings = self._check_single_module(mod, modules, snapshots)
            sig_digest = _compute_signature_digest(mod, exported_bindings)
            traits_key = tuple(
                sorted((_canonical_trait_key(t) for t in mod.traits), key=lambda k: str(k[0]))
            )
            impls_key = tuple(
                sorted(
                    (_canonical_impl_key(impl) for impl in mod.impls),
                    key=lambda k: repr(k),
                )
            )
            any_imp_trait_changed = any(trait_or_impl_changed[imp] for imp in mod.imports)
            self_trait_changed = (
                prev_snap is None
                or traits_key != prev_snap.traits_key
                or impls_key != prev_snap.impls_key
                or any_imp_trait_changed
            )
            trait_or_impl_changed[mid] = self_trait_changed
            early_cutoff_ok[mid] = (
                prev_snap is not None
                and sig_digest == prev_snap.signature_digest
                and not self_trait_changed
            )

            recheck_counts[mid] = recheck_counts.get(mid, 0) + 1
            checked[mid] = True
            self_modified.discard(mid)
            snapshots[mid] = _CertifiedSnapshot(
                bindings=exported_bindings,
                signature_digest=sig_digest,
                traits_key=traits_key,
                impls_key=impls_key,
            )
            checked_modules.append(mid)

        total_bindings = sum(len(modules[mid].bindings) for mid in topo_order)
        return type_link.WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    def _collect_visible_traits(
        self,
        module: type_link.ModuleDef,
        modules: Dict[str, type_link.ModuleDef],
        *,
        check_local_duplicates: bool,
    ) -> Dict[str, type_link.TraitDef]:
        visible: Dict[str, type_link.TraitDef] = {}
        seen_imports: Set[str] = set()
        for imp_id in module.imports:
            if imp_id in seen_imports:
                continue
            seen_imports.add(imp_id)
            for t in modules[imp_id].traits:
                if check_local_duplicates and t.name in visible:
                    raise type_link.TypeCheckError(
                        message=f"Conflicting imported trait '{t.name}'",
                        module_id=module.module_id,
                        trait_name=t.name,
                    )
                visible[t.name] = t
        for t in module.traits:
            if check_local_duplicates and t.name in visible:
                raise type_link.TypeCheckError(
                    message=f"Duplicate trait definition '{t.name}'",
                    module_id=module.module_id,
                    trait_name=t.name,
                )
            visible[t.name] = t
        return visible

    def _collect_visible_impls(
        self,
        module_id: str,
        modules: Dict[str, type_link.ModuleDef],
    ) -> Dict[str, List[type_link.TraitImpl]]:
        closure_ids = _collect_transitive_closure(module_id, modules)
        impls_by_trait: Dict[str, List[type_link.TraitImpl]] = {}
        for cid in closure_ids:
            for impl in modules[cid].impls:
                impls_by_trait.setdefault(impl.trait_name, []).append(impl)
        return impls_by_trait

    def _collect_all_supertraits(
        self,
        module_id: str,
        modules: Dict[str, type_link.ModuleDef],
    ) -> Dict[str, Tuple[str, ...]]:
        closure_ids = _collect_transitive_closure(module_id, modules)
        supertraits_map: Dict[str, Tuple[str, ...]] = {}
        for cid in closure_ids:
            for t in modules[cid].traits:
                supertraits_map[t.name] = t.supertraits
        return supertraits_map

    def _check_single_module(
        self,
        module: type_link.ModuleDef,
        modules: Dict[str, type_link.ModuleDef],
        snapshots: Dict[str, _CertifiedSnapshot],
    ) -> Dict[str, type_link.Scheme]:
        mid = module.module_id
        visible_traits = self._collect_visible_traits(
            module, modules, check_local_duplicates=True
        )
        local_trait_names = {t.name for t in module.traits}
        local_type_decls = set(module.type_decls)

        # Validate local trait definitions: duplicate methods/assoc_types, record fields, supertraits
        for t in module.traits:
            seen_methods: Set[str] = set()
            for msig in t.methods:
                if msig.name in seen_methods:
                    raise type_link.TypeCheckError(
                        message=f"Duplicate method '{msig.name}' on trait '{t.name}'",
                        module_id=mid,
                        trait_name=t.name,
                    )
                seen_methods.add(msig.name)
                for p in msig.params:
                    _validate_type_records(p, mid)
                _validate_type_records(msig.ret, mid)
            seen_assoc: Set[str] = set()
            for aname in t.assoc_types:
                if aname in seen_assoc:
                    raise type_link.TypeCheckError(
                        message=f"Duplicate associated type '{aname}' on trait '{t.name}'",
                        module_id=mid,
                        trait_name=t.name,
                    )
                seen_assoc.add(aname)
            for sup in t.supertraits:
                if sup not in visible_traits:
                    raise type_link.TypeCheckError(
                        message=f"Unknown supertrait '{sup}' on trait '{t.name}'",
                        module_id=mid,
                        trait_name=t.name,
                    )

        supertraits_map = self._collect_all_supertraits(mid, modules)
        self._check_supertrait_cycles(local_trait_names, supertraits_map, mid)

        visible_impls = self._collect_visible_impls(mid, modules)

        # Validate local impls (existence, duplicate records, orphan rule)
        for impl in module.impls:
            if impl.trait_name not in visible_traits:
                raise type_link.TypeCheckError(
                    message=f"Implementation references unknown trait '{impl.trait_name}'",
                    module_id=mid,
                    trait_name=impl.trait_name,
                )
            _validate_type_records(impl.head, mid)
            for b in impl.bounds:
                if b.trait_name not in visible_traits:
                    raise type_link.TypeCheckError(
                        message=f"Impl bound references unknown trait '{b.trait_name}'",
                        module_id=mid,
                        trait_name=impl.trait_name,
                    )
                _validate_type_records(b.target, mid)
            for _, atype in impl.assoc_bindings:
                _validate_type_records(atype, mid)

            is_local_trait = impl.trait_name in local_trait_names
            is_local_tcon = (
                isinstance(impl.head, type_link.TCon) and impl.head.name in local_type_decls
            )
            if not (is_local_trait or is_local_tcon):
                raise type_link.TypeCheckError(
                    message=f"Orphan impl for trait '{impl.trait_name}'",
                    module_id=mid,
                    trait_name=impl.trait_name,
                )

        # Check impl head overlap across visible closure
        self._check_impl_overlaps(visible_impls, mid)

        # Check bounded supertrait entailment for local impls
        for impl in module.impls:
            self._check_supertrait_entailment(
                impl, visible_traits, visible_impls, supertraits_map, mid
            )

        # Type-check binding SCCs in dependency-first order
        return self._check_module_bindings(
            module, modules, snapshots, visible_traits, visible_impls, supertraits_map
        )

    def _check_supertrait_cycles(
        self,
        local_traits: Set[str],
        supertraits_map: Dict[str, Tuple[str, ...]],
        module_id: str,
    ) -> None:
        state: Dict[str, int] = {}

        def visit(tname: str) -> None:
            st = state.get(tname, 0)
            if st == 1:
                raise type_link.TypeCheckError(
                    message=f"Supertrait cycle involving '{tname}'",
                    module_id=module_id,
                    trait_name=tname,
                )
            if st == 2:
                return
            state[tname] = 1
            for sup in supertraits_map.get(tname, ()):
                visit(sup)
            state[tname] = 2

        for tname in sorted(local_traits):
            visit(tname)

    def _check_impl_overlaps(
        self,
        visible_impls: Dict[str, List[type_link.TraitImpl]],
        module_id: str,
    ) -> None:
        for tname, impl_list in visible_impls.items():
            for i in range(len(impl_list)):
                for j in range(i + 1, len(impl_list)):
                    gen1 = _FreshVarGen("_ov1_")
                    gen2 = _FreshVarGen("_ov2_")
                    h1 = _freshen_term(impl_list[i].head, gen1)
                    h2 = _freshen_term(impl_list[j].head, gen2)
                    if self._heads_unify(h1, h2, visible_impls, module_id):
                        raise type_link.TypeCheckError(
                            message=f"Overlapping trait implementations for '{tname}'",
                            module_id=module_id,
                            trait_name=tname,
                        )

    def _heads_unify(
        self,
        h1: type_link.TypeTerm,
        h2: type_link.TypeTerm,
        visible_impls: Dict[str, List[type_link.TraitImpl]],
        module_id: str,
    ) -> bool:
        try:
            _unify(h1, h2, {}, visible_impls, module_id)
            return True
        except type_link.TypeCheckError:
            return False

    def _check_supertrait_entailment(
        self,
        impl: type_link.TraitImpl,
        visible_traits: Dict[str, type_link.TraitDef],
        visible_impls: Dict[str, List[type_link.TraitImpl]],
        supertraits_map: Dict[str, Tuple[str, ...]],
        module_id: str,
    ) -> None:
        tdef = visible_traits[impl.trait_name]
        assumed: Set[Tuple[str, type_link.TypeTerm]] = set()
        for b in impl.bounds:
            norm_t = _normalize_term_records(b.target)
            assumed.add((b.trait_name, norm_t))
            for sup in _supertrait_closure(b.trait_name, supertraits_map):
                assumed.add((sup, norm_t))

        norm_impl_head = _normalize_term_records(impl.head)

        def is_entailed(
            req: type_link.TraitConstraint,
            depth: int,
            active: FrozenSet[Tuple[str, type_link.TypeTerm]],
        ) -> bool:
            key = (req.trait_name, req.target)
            if key in active or depth > _MAX_DISCHARGE_DEPTH:
                return False
            if key in assumed:
                return True
            for cand in visible_impls.get(req.trait_name, ()):
                match_bindings: Dict[str, type_link.TypeTerm] = {}
                if _pattern_match(_normalize_term_records(cand.head), req.target, match_bindings):
                    next_active = active | {key}
                    return all(
                        is_entailed(
                            type_link.TraitConstraint(
                                cb.trait_name,
                                _normalize_term_records(
                                    _apply_pure_subst(match_bindings, cb.target)
                                ),
                            ),
                            depth + 1,
                            next_active,
                        )
                        for cb in cand.bounds
                    )
            return False

        for sup_name in tdef.supertraits:
            matched_sup: Optional[Tuple[type_link.TraitImpl, Dict[str, type_link.TypeTerm]]] = None
            for cand in visible_impls.get(sup_name, ()):
                mb: Dict[str, type_link.TypeTerm] = {}
                if _pattern_match(_normalize_term_records(cand.head), norm_impl_head, mb):
                    matched_sup = (cand, mb)
                    break
            if matched_sup is None:
                raise type_link.TypeCheckError(
                    message=f"Missing supertrait '{sup_name}' impl for '{impl.trait_name}'",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )
            sup_impl, mb = matched_sup
            for req_bound in sup_impl.bounds:
                inst_req = type_link.TraitConstraint(
                    req_bound.trait_name,
                    _normalize_term_records(_apply_pure_subst(mb, req_bound.target)),
                )
                if not is_entailed(inst_req, 1, frozenset()):
                    raise type_link.TypeCheckError(
                        message=f"Supertrait bound '{inst_req.trait_name}' not entailed by '{impl.trait_name}' impl",
                        module_id=module_id,
                        trait_name=impl.trait_name,
                    )

    def _reduce_constraints(
        self,
        constraints: Sequence[type_link.TraitConstraint],
        subst: Dict[str, type_link.TypeTerm],
        visible_impls: Dict[str, List[type_link.TraitImpl]],
        supertraits_map: Dict[str, Tuple[str, ...]],
        module_id: str,
    ) -> List[type_link.TraitConstraint]:
        residual: List[type_link.TraitConstraint] = []

        def discharge(
            c: type_link.TraitConstraint,
            depth: int,
            active: FrozenSet[Tuple[str, type_link.TypeTerm]],
        ) -> None:
            norm_target = _normalize_type(c.target, subst, visible_impls)
            if isinstance(norm_target, type_link.TVar):
                residual.append(type_link.TraitConstraint(c.trait_name, norm_target))
                return
            key = (c.trait_name, norm_target)
            if key in active or depth > _MAX_DISCHARGE_DEPTH:
                raise type_link.TypeCheckError(
                    message=f"Cyclic or overly deep constraint discharge for '{c.trait_name}'",
                    module_id=module_id,
                    trait_name=c.trait_name,
                )
            for impl in visible_impls.get(c.trait_name, ()):
                mb: Dict[str, type_link.TypeTerm] = {}
                if _pattern_match(_normalize_term_records(impl.head), norm_target, mb):
                    next_active = active | {key}
                    for b in impl.bounds:
                        sub_target = _normalize_type(
                            _apply_pure_subst(mb, b.target), subst, visible_impls
                        )
                        discharge(
                            type_link.TraitConstraint(b.trait_name, sub_target),
                            depth + 1,
                            next_active,
                        )
                    return
            raise type_link.TypeCheckError(
                message=f"No matching impl for '{c.trait_name}'",
                module_id=module_id,
                trait_name=c.trait_name,
            )

        for c in constraints:
            discharge(c, 0, frozenset())

        # Deduplicate and drop supertrait-subsumed constraints on the same target
        unique_residual = list(dict.fromkeys(residual))
        by_target: Dict[type_link.TypeTerm, Set[str]] = {}
        for rc in unique_residual:
            by_target.setdefault(rc.target, set()).add(rc.trait_name)

        kept: List[type_link.TraitConstraint] = []
        for rc in unique_residual:
            other_traits = by_target[rc.target] - {rc.trait_name}
            subsumed = any(
                rc.trait_name in _supertrait_closure(ot, supertraits_map)
                for ot in other_traits
            )
            if not subsumed:
                kept.append(rc)
        return kept

    def _check_module_bindings(
        self,
        module: type_link.ModuleDef,
        modules: Dict[str, type_link.ModuleDef],
        snapshots: Dict[str, _CertifiedSnapshot],
        visible_traits: Dict[str, type_link.TraitDef],
        visible_impls: Dict[str, List[type_link.TraitImpl]],
        supertraits_map: Dict[str, Tuple[str, ...]],
    ) -> Dict[str, type_link.Scheme]:
        mid = module.module_id
        gen = _FreshVarGen("_v")
        subst: Dict[str, type_link.TypeTerm] = {}
        local_schemes: Dict[str, type_link.Scheme] = {}
        import_set = set(module.imports)

        def instantiate_scheme(
            scheme: type_link.Scheme,
        ) -> Tuple[type_link.TypeTerm, List[type_link.TraitConstraint]]:
            mapping: Dict[str, type_link.TypeTerm] = {
                qv: gen.fresh() for qv in scheme.quantified
            }
            inst_body = _normalize_type(
                _apply_pure_subst(mapping, scheme.body), subst, visible_impls
            )
            inst_cs = [
                type_link.TraitConstraint(
                    c.trait_name,
                    _normalize_type(
                        _apply_pure_subst(mapping, c.target), subst, visible_impls
                    ),
                )
                for c in scheme.constraints
            ]
            return inst_body, inst_cs

        def env_ftv(env: Dict[str, type_link.Scheme | type_link.TypeTerm]) -> Set[str]:
            res: Set[str] = set()
            for val in env.values():
                if isinstance(val, type_link.Scheme):
                    qset = set(val.quantified)
                    norm_b = _normalize_type(val.body, subst, visible_impls)
                    res |= _ftv(norm_b) - qset
                else:
                    norm_t = _normalize_type(val, subst, visible_impls)
                    res |= _ftv(norm_t)
            return res

        def infer(
            expr: type_link.Expr,
            env: Dict[str, type_link.Scheme | type_link.TypeTerm],
            binding_name: str,
        ) -> Tuple[type_link.TypeTerm, List[type_link.TraitConstraint]]:
            if isinstance(expr, type_link.Lit):
                return type_link.TCon(expr.kind), []

            if isinstance(expr, type_link.Var):
                if "." in expr.name:
                    mod_ref, b_ref = expr.name.split(".", 1)
                    if mod_ref not in import_set:
                        raise type_link.TypeCheckError(
                            message=f"Module '{mod_ref}' is not imported by '{mid}'",
                            module_id=mid,
                            binding_name=binding_name,
                        )
                    imp_scheme = snapshots[mod_ref].bindings.get(b_ref)
                    if imp_scheme is None:
                        raise type_link.TypeCheckError(
                            message=f"Binding '{expr.name}' not found",
                            module_id=mid,
                            binding_name=binding_name,
                        )
                    return instantiate_scheme(imp_scheme)

                entry = env.get(expr.name)
                if entry is not None:
                    if isinstance(entry, type_link.Scheme):
                        return instantiate_scheme(entry)
                    return _normalize_type(entry, subst, visible_impls), []

                for imp_id in module.imports:
                    imp_scheme = snapshots[imp_id].bindings.get(expr.name)
                    if imp_scheme is not None:
                        return instantiate_scheme(imp_scheme)

                raise type_link.TypeCheckError(
                    message=f"Unbound variable '{expr.name}'",
                    module_id=mid,
                    binding_name=binding_name,
                )

            if isinstance(expr, type_link.Lam):
                param_ty = gen.fresh()
                new_env = dict(env)
                new_env[expr.param] = param_ty
                body_ty, cs = infer(expr.body, new_env, binding_name)
                return type_link.TFun(param_ty, body_ty), cs

            if isinstance(expr, type_link.App):
                func_ty, cs1 = infer(expr.func, env, binding_name)
                arg_ty, cs2 = infer(expr.arg, env, binding_name)
                ret_ty = gen.fresh()
                _unify(func_ty, type_link.TFun(arg_ty, ret_ty), subst, visible_impls, mid)
                return ret_ty, cs1 + cs2

            if isinstance(expr, type_link.Let):
                val_ty, val_cs = infer(expr.value, env, binding_name)
                reduced_val_cs = self._reduce_constraints(
                    val_cs, subst, visible_impls, supertraits_map, mid
                )
                outer_ftv = env_ftv(env)
                norm_val_ty = _normalize_type(val_ty, subst, visible_impls)
                if _is_syntactic_value(expr.value):
                    val_ftv = _ftv(norm_val_ty)
                    qvars = sorted(val_ftv - outer_ftv)
                    outer_cs: List[type_link.TraitConstraint] = []
                    local_cs: List[type_link.TraitConstraint] = []
                    for c in reduced_val_cs:
                        c_ftv = _ftv(c.target)
                        if c_ftv <= outer_ftv:
                            outer_cs.append(c)
                        else:
                            if not (c_ftv <= val_ftv):
                                raise type_link.TypeCheckError(
                                    message=f"Ambiguous constraint on '{c.trait_name}' in let-binding '{expr.name}'",
                                    module_id=mid,
                                    binding_name=binding_name,
                                    trait_name=c.trait_name,
                                )
                            local_cs.append(c)
                    scheme = type_link.Scheme(
                        quantified=tuple(qvars),
                        body=norm_val_ty,
                        constraints=tuple(local_cs),
                    )
                else:
                    outer_cs = reduced_val_cs
                    scheme = type_link.Scheme(quantified=(), body=norm_val_ty, constraints=())

                body_env = dict(env)
                body_env[expr.name] = scheme
                body_ty, body_cs = infer(expr.body, body_env, binding_name)
                return body_ty, outer_cs + body_cs

            if isinstance(expr, type_link.Record):
                _check_record_fields_unique(expr.fields, mid)
                inferred_fields: List[Tuple[str, type_link.TypeTerm]] = []
                all_cs: List[type_link.TraitConstraint] = []
                for fname, fexpr in expr.fields:
                    fty, fcs = infer(fexpr, env, binding_name)
                    inferred_fields.append((fname, fty))
                    all_cs.extend(fcs)
                inferred_fields.sort(key=lambda pair: pair[0])
                return type_link.TRecord(tuple(inferred_fields)), all_cs

            if isinstance(expr, type_link.FieldAccess):
                target_ty, cs = infer(expr.target, env, binding_name)
                norm_target = _normalize_type(target_ty, subst, visible_impls)
                if not isinstance(norm_target, type_link.TRecord):
                    raise type_link.TypeCheckError(
                        message=f"Field access '.{expr.field_name}' on non-record type",
                        module_id=mid,
                        binding_name=binding_name,
                    )
                for fname, ftype in norm_target.fields:
                    if fname == expr.field_name:
                        return ftype, cs
                raise type_link.TypeCheckError(
                    message=f"Record has no field '{expr.field_name}'",
                    module_id=mid,
                    binding_name=binding_name,
                )

            assert isinstance(expr, type_link.TraitMethodCall)
            tdef = visible_traits.get(expr.trait_name)
            if tdef is None:
                raise type_link.TypeCheckError(
                    message=f"Unknown trait '{expr.trait_name}' in method call",
                    module_id=mid,
                    binding_name=binding_name,
                    trait_name=expr.trait_name,
                )
            msig: Optional[type_link.MethodSig] = None
            for m in tdef.methods:
                if m.name == expr.method_name:
                    msig = m
                    break
            if msig is None:
                raise type_link.TypeCheckError(
                    message=f"Unknown method '{expr.method_name}' on trait '{expr.trait_name}'",
                    module_id=mid,
                    binding_name=binding_name,
                    trait_name=expr.trait_name,
                )
            if len(expr.args) != len(msig.params):
                raise type_link.TypeCheckError(
                    message=f"Arity mismatch calling '{expr.trait_name}.{expr.method_name}'",
                    module_id=mid,
                    binding_name=binding_name,
                    trait_name=expr.trait_name,
                )

            recv_ty, recv_cs = infer(expr.receiver, env, binding_name)
            arg_tys: List[type_link.TypeTerm] = []
            all_arg_cs: List[type_link.TraitConstraint] = list(recv_cs)
            for arg in expr.args:
                aty, acs = infer(arg, env, binding_name)
                arg_tys.append(aty)
                all_arg_cs.extend(acs)

            sig_vars: Set[str] = set()
            for p in msig.params:
                sig_vars |= _ftv(p)
            sig_vars |= _ftv(msig.ret)
            sig_mapping: Dict[str, type_link.TypeTerm] = {tdef.type_param: recv_ty}
            for sv in sorted(sig_vars):
                if sv not in sig_mapping:
                    sig_mapping[sv] = gen.fresh()

            for aty, pty in zip(arg_tys, msig.params):
                inst_param = _apply_pure_subst(sig_mapping, pty)
                _unify(aty, inst_param, subst, visible_impls, mid)

            inst_ret = _apply_pure_subst(sig_mapping, msig.ret)
            norm_ret = _normalize_type(inst_ret, subst, visible_impls)
            norm_recv = _normalize_type(recv_ty, subst, visible_impls)
            all_arg_cs.append(type_link.TraitConstraint(expr.trait_name, norm_recv))
            return norm_ret, all_arg_cs

        sccs = _binding_sccs(module.bindings)
        for scc in sccs:
            scc_env: Dict[str, type_link.Scheme | type_link.TypeTerm] = dict(local_schemes)
            mono_vars: Dict[str, type_link.TVar] = {}
            for b in scc:
                mv = gen.fresh()
                mono_vars[b.name] = mv
                scc_env[b.name] = mv

            scc_constraints: List[type_link.TraitConstraint] = []
            for b in scc:
                inferred_ty, b_cs = infer(b.expr, scc_env, b.name)
                _unify(mono_vars[b.name], inferred_ty, subst, visible_impls, mid)
                scc_constraints.extend(b_cs)

            reduced_cs = self._reduce_constraints(
                scc_constraints, subst, visible_impls, supertraits_map, mid
            )

            resolved_bodies: Dict[str, type_link.TypeTerm] = {}
            for b in scc:
                norm_body = _normalize_type(mono_vars[b.name], subst, visible_impls)
                resolved_bodies[b.name] = norm_body
                b_ftv = _ftv(norm_body)
                if not _is_syntactic_value(b.expr) and b_ftv:
                    raise type_link.TypeCheckError(
                        message=f"Value restriction violated by expansive binding '{b.name}'",
                        module_id=mid,
                        binding_name=b.name,
                    )

            for b in scc:
                b_ftv = _ftv(resolved_bodies[b.name])
                for c in reduced_cs:
                    if not (_ftv(c.target) <= b_ftv):
                        raise type_link.TypeCheckError(
                            message=f"Ambiguous trait constraint '{c.trait_name}' in binding group",
                            module_id=mid,
                            binding_name=b.name,
                            trait_name=c.trait_name,
                        )

            for b in scc:
                norm_body = resolved_bodies[b.name]
                local_schemes[b.name] = _alpha_normalize_scheme(norm_body, reduced_cs)

        return local_schemes

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        if not self._checked.get(module_id, False):
            raise type_link.TypeCheckError(
                message=f"Module '{module_id}' is not checked",
                module_id=module_id,
                binding_name=binding_name,
            )
        scheme = self._snapshots[module_id].bindings.get(binding_name)
        if scheme is None:
            raise type_link.TypeCheckError(
                message=f"Binding '{binding_name}' not found in module '{module_id}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        return scheme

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
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        mod = self._modules[module_id]
        visible_traits = self._collect_visible_traits(
            mod, self._modules, check_local_duplicates=False
        )
        if trait_name not in visible_traits:
            raise type_link.TypeCheckError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id=module_id,
                trait_name=trait_name,
            )
        _validate_type_records(target_type, module_id)
        visible_impls = self._collect_visible_impls(module_id, self._modules)
        matches: List[type_link.TraitImpl] = []
        for impl in visible_impls.get(trait_name, ()):
            gen = _FreshVarGen("_res_")
            freshened_head = _freshen_term(impl.head, gen)
            if self._heads_unify(freshened_head, target_type, visible_impls, module_id):
                matches.append(impl)
        if len(matches) != 1:
            raise type_link.TypeCheckError(
                message=f"Expected unique impl for '{trait_name}', found {len(matches)}",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(self._modules.keys())

    @override
    @operation
    def get_module(self, module_id: str) -> type_link.ModuleDef:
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

    @override
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        """Return a canonical digest string of module_id's most recent certified exported signature."""
        snap = self._snapshots.get(module_id)
        return snap.signature_digest if snap is not None else None

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:43:17Z
# LAST_CHANGED: 2026-11-30T21:34:45Z
# CHANGES:
# - [2026-11-30T21:34:45Z] [kind:behavior] [Lines: NEW] Delta: Updated ~2 (TypeLinkerImpl._check_supertrait_entailment, TypeLinkerImpl._check_module_bindings)
# COVERAGE_AUDIT: 2026-11-30T21:34:45Z
# CROSS_QA_A_AUDIT: 2026-11-30T21:43:08Z
# CROSS_QA_B_AUDIT: 2026-11-30T21:43:17Z
# QA_AUDIT: 2026-11-30T21:34:45Z
# TEST_REQ_AUDIT: 2026-11-30T21:34:56Z
# --- END AUTOFAB METADATA ---

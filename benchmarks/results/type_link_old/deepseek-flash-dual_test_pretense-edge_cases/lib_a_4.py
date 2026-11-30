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
    """Raised when a module declares an unregistered import or blocks a removal."""

    module_id: str
    missing_import: str


@data_type
@dataclass
class TypeCheckError(TypeLinkError):
    """Raised when type inference, unification, or binding lookup fails."""

    module_id: str
    binding_name: str


@data_type
@dataclass
class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, coherence rules, or entailment fail."""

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
    """Trait declaration with supertraits, associated types, and methods."""

    name: str
    type_param: str
    supertraits: tuple[str, ...] = ()
    methods: tuple[MethodSig, ...] = ()
    assoc_types: tuple[str, ...] = ()


@data_type
@dataclass(frozen=True)
class TraitImpl:
    """Trait implementation associating a trait with a head type term."""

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
    """Incremental Hindley-Milner type checker, trait coherence verifier, and linker."""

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
        """Atomically apply module upserts and removals and verify the workspace."""
        ...

    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules."""
        ...

    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal type scheme for a binding."""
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
# LAST_CLEANED: 2026-11-21T06:21:20Z
# LAST_CHANGED: 2026-11-21T06:21:20Z
# CHANGES:
# - [2026-11-21T06:21:20Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T06:21:20Z
# QA_AUDIT: 2026-11-21T06:21:20Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker and trait linker."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Collection, Sequence

from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import InTier, SystemTier, singleton

from . import type_link_old

Substitution = dict[str, type_link_old.TypeTerm]

_fresh_counter = itertools.count()


class _UnificationFailure(Exception):
    """Internal signal that two type terms cannot be unified."""


@dataclass
class _Certificate:
    """Certified state produced by a successful module check."""

    digest: str
    schemes: dict[str, type_link_old.Scheme]
    module_digest: str
    closure_digest: str
    import_digests: dict[str, str]


class _State:
    """Mutable workspace state supporting isolated staging and rollback."""

    def __init__(self) -> None:
        self.modules: dict[str, type_link_old.ModuleDef] = {}
        self.certificates: dict[str, _Certificate] = {}
        self.checked: set[str] = set()
        self.counts: dict[str, int] = {}

    def clone(self) -> _State:
        staged = _State()
        staged.modules = dict(self.modules)
        staged.certificates = dict(self.certificates)
        staged.checked = set(self.checked)
        staged.counts = dict(self.counts)
        return staged


def _fresh(prefix: str) -> str:
    return f"{prefix}{next(_fresh_counter)}"


def _walk(term: type_link_old.TypeTerm, subst: Substitution) -> type_link_old.TypeTerm:
    while isinstance(term, type_link_old.TVar) and term.name in subst:
        term = subst[term.name]
    return term


def _occurs(name: str, term: type_link_old.TypeTerm, subst: Substitution) -> bool:
    resolved = _walk(term, subst)
    if isinstance(resolved, type_link_old.TVar):
        return resolved.name == name
    if isinstance(resolved, type_link_old.TCon):
        return any(_occurs(name, arg, subst) for arg in resolved.args)
    if isinstance(resolved, type_link_old.TFun):
        return _occurs(name, resolved.param, subst) or _occurs(name, resolved.ret, subst)
    if isinstance(resolved, type_link_old.TRecord):
        return any(_occurs(name, field_type, subst) for _, field_type in resolved.fields)
    if isinstance(resolved, type_link_old.TProj):
        return _occurs(name, resolved.target, subst)
    return unreachable()


def _unify(left: type_link_old.TypeTerm, right: type_link_old.TypeTerm, subst: Substitution) -> None:
    left = _walk(left, subst)
    right = _walk(right, subst)
    if isinstance(left, type_link_old.TVar) and isinstance(right, type_link_old.TVar):
        if left.name == right.name:
            return
        subst[left.name] = right
        return
    if isinstance(left, type_link_old.TVar):
        if _occurs(left.name, right, subst):
            raise _UnificationFailure("recursive type")
        subst[left.name] = right
        return
    if isinstance(right, type_link_old.TVar):
        if _occurs(right.name, left, subst):
            raise _UnificationFailure("recursive type")
        subst[right.name] = left
        return
    if isinstance(left, type_link_old.TCon) and isinstance(right, type_link_old.TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise _UnificationFailure("constructor mismatch")
        for left_arg, right_arg in zip(left.args, right.args):
            _unify(left_arg, right_arg, subst)
        return
    if isinstance(left, type_link_old.TFun) and isinstance(right, type_link_old.TFun):
        _unify(left.param, right.param, subst)
        _unify(left.ret, right.ret, subst)
        return
    if isinstance(left, type_link_old.TRecord) and isinstance(right, type_link_old.TRecord):
        left_fields = dict(left.fields)
        right_fields = dict(right.fields)
        if set(left_fields) != set(right_fields):
            raise _UnificationFailure("record mismatch")
        for field_name in left_fields:
            _unify(left_fields[field_name], right_fields[field_name], subst)
        return
    if isinstance(left, type_link_old.TProj) and isinstance(right, type_link_old.TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            raise _UnificationFailure("projection mismatch")
        _unify(left.target, right.target, subst)
        return
    raise _UnificationFailure("type mismatch")


def _unifiable(left: type_link_old.TypeTerm, right: type_link_old.TypeTerm) -> bool:
    try:
        _unify(left, right, {})
    except _UnificationFailure:
        return False
    return True


def _apply(term: type_link_old.TypeTerm, subst: Substitution) -> type_link_old.TypeTerm:
    resolved = _walk(term, subst)
    if isinstance(resolved, type_link_old.TVar):
        return resolved
    if isinstance(resolved, type_link_old.TCon):
        return type_link_old.TCon(resolved.name, tuple(_apply(arg, subst) for arg in resolved.args))
    if isinstance(resolved, type_link_old.TFun):
        return type_link_old.TFun(_apply(resolved.param, subst), _apply(resolved.ret, subst))
    if isinstance(resolved, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _apply(field_type, subst)) for name, field_type in resolved.fields)
        )
    if isinstance(resolved, type_link_old.TProj):
        return type_link_old.TProj(
            _apply(resolved.target, subst), resolved.trait_name, resolved.assoc_name
        )
    return unreachable()


def _ftv(term: type_link_old.TypeTerm) -> set[str]:
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        result: set[str] = set()
        for arg in term.args:
            result |= _ftv(arg)
        return result
    if isinstance(term, type_link_old.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link_old.TRecord):
        result = set()
        for _, field_type in term.fields:
            result |= _ftv(field_type)
        return result
    if isinstance(term, type_link_old.TProj):
        return _ftv(term.target)
    return unreachable()


def _freshen(term: type_link_old.TypeTerm, mapping: dict[str, str]) -> type_link_old.TypeTerm:
    if isinstance(term, type_link_old.TVar):
        if term.name not in mapping:
            mapping[term.name] = _fresh("v")
        return type_link_old.TVar(mapping[term.name])
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_freshen(arg, mapping) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_freshen(term.param, mapping), _freshen(term.ret, mapping))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _freshen(field_type, mapping)) for name, field_type in term.fields)
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _freshen(term.target, mapping), term.trait_name, term.assoc_name
        )
    return unreachable()


def _normalize_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_normalize_term(arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_normalize_term(term.param), _normalize_term(term.ret))
    if isinstance(term, type_link_old.TRecord):
        fields = tuple(
            sorted(
                ((name, _normalize_term(field_type)) for name, field_type in term.fields),
                key=lambda item: item[0],
            )
        )
        return type_link_old.TRecord(fields)
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _normalize_term(term.target), term.trait_name, term.assoc_name
        )
    return term


def _term_signature(term: type_link_old.TypeTerm) -> str:
    if isinstance(term, type_link_old.TVar):
        return f"${term.name}"
    if isinstance(term, type_link_old.TCon):
        return f"{term.name}({','.join(_term_signature(arg) for arg in term.args)})"
    if isinstance(term, type_link_old.TFun):
        return f"({_term_signature(term.param)}->{_term_signature(term.ret)})"
    if isinstance(term, type_link_old.TRecord):
        fields = sorted(term.fields, key=lambda item: item[0])
        return "{" + ",".join(f"{name}:{_term_signature(ft)}" for name, ft in fields) + "}"
    if isinstance(term, type_link_old.TProj):
        return f"<{_term_signature(term.target)}.{term.trait_name}!{term.assoc_name}>"
    return unreachable()


def _expr_signature(expr: type_link_old.Expr) -> str:
    if isinstance(expr, type_link_old.Var):
        return f"var:{expr.name}"
    if isinstance(expr, type_link_old.Lit):
        return f"lit:{expr.kind}"
    if isinstance(expr, type_link_old.Lam):
        return f"lam:{expr.param}.{_expr_signature(expr.body)}"
    if isinstance(expr, type_link_old.App):
        return f"app:{_expr_signature(expr.func)}@{_expr_signature(expr.arg)}"
    if isinstance(expr, type_link_old.Let):
        return (
            f"let:{expr.name}={_expr_signature(expr.value)};{_expr_signature(expr.body)}"
        )
    if isinstance(expr, type_link_old.Record):
        fields = ",".join(f"{name}={_expr_signature(value)}" for name, value in expr.fields)
        return f"rec:{{{fields}}}"
    if isinstance(expr, type_link_old.FieldAccess):
        return f"get:{_expr_signature(expr.target)}.{expr.field_name}"
    if isinstance(expr, type_link_old.TraitMethodCall):
        args = ",".join(_expr_signature(arg) for arg in expr.args)
        return (
            f"call:{expr.trait_name}.{expr.method_name}("
            f"{_expr_signature(expr.receiver)};{args})"
        )
    return unreachable()


def _scheme_signature(scheme: type_link_old.Scheme) -> str:
    constraints = "&".join(
        f"{constraint.trait_name}:{_term_signature(constraint.target)}"
        for constraint in scheme.constraints
    )
    return (
        f"[{','.join(scheme.quantified)}]"
        f"{_term_signature(scheme.body)}"
        f"|{constraints}"
    )


def _trait_signature(trait: type_link_old.TraitDef) -> str:
    methods = ";".join(
        sorted(
            f"{method.name}("
            + ",".join(_term_signature(param) for param in method.params)
            + f")->{_term_signature(method.ret)}"
            for method in trait.methods
        )
    )
    return (
        f"{trait.name}<{trait.type_param}>"
        f"sup[{','.join(sorted(trait.supertraits))}]"
        f"assoc[{','.join(sorted(trait.assoc_types))}]"
        f"methods[{methods}]"
    )


def _impl_signature(impl: type_link_old.TraitImpl) -> str:
    bounds = ",".join(
        sorted(
            f"{bound.trait_name}:{_term_signature(bound.target)}" for bound in impl.bounds
        )
    )
    assoc = ",".join(
        sorted(f"{name}:{_term_signature(value)}" for name, value in impl.assoc_bindings)
    )
    return f"{impl.trait_name}:{_term_signature(impl.head)}|{bounds}|{assoc}"


def _module_signature(module: type_link_old.ModuleDef) -> str:
    traits = ",".join(_trait_signature(trait) for trait in module.traits)
    impls = ",".join(_impl_signature(impl) for impl in module.impls)
    bindings = ",".join(
        f"{binding.name}={_expr_signature(binding.expr)}" for binding in module.bindings
    )
    return (
        f"{module.module_id}|imports[{','.join(module.imports)}]"
        f"|decls[{','.join(module.type_decls)}]"
        f"|traits[{traits}]|impls[{impls}]|bindings[{bindings}]"
    )


def _export_digest(module: type_link_old.ModuleDef, schemes: dict[str, type_link_old.Scheme]) -> str:
    parts = [f"B:{name}={_scheme_signature(schemes[name])}" for name in sorted(schemes)]
    parts.extend(f"T:{name}" for name in sorted(module.type_decls))
    parts.extend(f"D:{_trait_signature(trait)}" for trait in module.traits)
    parts.extend(f"I:{_impl_signature(impl)}" for impl in module.impls)
    return "|".join(parts)


def _type_has_duplicate_record(term: type_link_old.TypeTerm) -> bool:
    if isinstance(term, type_link_old.TCon):
        return any(_type_has_duplicate_record(arg) for arg in term.args)
    if isinstance(term, type_link_old.TFun):
        return _type_has_duplicate_record(term.param) or _type_has_duplicate_record(term.ret)
    if isinstance(term, type_link_old.TRecord):
        names = [name for name, _ in term.fields]
        if len(set(names)) != len(names):
            return True
        return any(_type_has_duplicate_record(field_type) for _, field_type in term.fields)
    if isinstance(term, type_link_old.TProj):
        return _type_has_duplicate_record(term.target)
    return False


def _expr_has_duplicate_record(expr: type_link_old.Expr) -> bool:
    if isinstance(expr, type_link_old.Lam):
        return _expr_has_duplicate_record(expr.body)
    if isinstance(expr, type_link_old.App):
        return _expr_has_duplicate_record(expr.func) or _expr_has_duplicate_record(expr.arg)
    if isinstance(expr, type_link_old.Let):
        return _expr_has_duplicate_record(expr.value) or _expr_has_duplicate_record(expr.body)
    if isinstance(expr, type_link_old.Record):
        names = [name for name, _ in expr.fields]
        if len(set(names)) != len(names):
            return True
        return any(_expr_has_duplicate_record(value) for _, value in expr.fields)
    if isinstance(expr, type_link_old.FieldAccess):
        return _expr_has_duplicate_record(expr.target)
    if isinstance(expr, type_link_old.TraitMethodCall):
        return _expr_has_duplicate_record(expr.receiver) or any(
            _expr_has_duplicate_record(arg) for arg in expr.args
        )
    return False


def _all_supertraits(name: str, traits: dict[str, type_link_old.TraitDef]) -> set[str]:
    result: set[str] = set()
    pending = list(traits[name].supertraits) if name in traits else []
    while pending:
        current = pending.pop()
        if current in result:
            continue
        result.add(current)
        parent = traits.get(current)
        if parent is not None:
            pending.extend(parent.supertraits)
    return result


def _trait_subsumes(sub_name: str, super_name: str, traits: dict[str, type_link_old.TraitDef]) -> bool:
    return sub_name == super_name or (
        super_name in traits and super_name in _all_supertraits(sub_name, traits)
    )


def _supertrait_cycle(
    name: str,
    traits: dict[str, type_link_old.TraitDef],
    visiting: set[str],
    done: set[str],
) -> bool:
    if name in done:
        return False
    if name in visiting:
        return True
    visiting.add(name)
    trait = traits.get(name)
    if trait is not None:
        for parent in trait.supertraits:
            if _supertrait_cycle(parent, traits, visiting, done):
                return True
    visiting.discard(name)
    done.add(name)
    return False


def _impl_matches(
    impl: type_link_old.TraitImpl, target: type_link_old.TypeTerm
) -> Substitution | None:
    mapping = {name: _fresh("h") for name in _ftv(impl.head)}
    fresh_head = _rename(impl.head, mapping)
    raw: Substitution = {}
    try:
        _unify(fresh_head, target, raw)
    except _UnificationFailure:
        return None
    return {
        original: _apply(type_link_old.TVar(fresh), raw)
        for original, fresh in mapping.items()
    }


def _heads_overlap(left: type_link_old.TraitImpl, right: type_link_old.TraitImpl) -> bool:
    left_head = _freshen(left.head, {})
    right_head = _freshen(right.head, {})
    return _unifiable(left_head, right_head)


def _reduce_projection(
    term: type_link_old.TypeTerm,
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
    seen: set[str],
) -> type_link_old.TypeTerm:
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name, tuple(_reduce_projection(arg, traits, impls, seen) for arg in term.args)
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _reduce_projection(term.param, traits, impls, seen),
            _reduce_projection(term.ret, traits, impls, seen),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                (name, _reduce_projection(field_type, traits, impls, seen))
                for name, field_type in term.fields
            )
        )
    if not isinstance(term, type_link_old.TProj):
        return term
    signature = _term_signature(term)
    if signature in seen:
        return term
    seen.add(signature)
    target = _reduce_projection(term.target, traits, impls, seen)
    if _ftv(target):
        return type_link_old.TProj(target, term.trait_name, term.assoc_name)
    for _, impl in impls:
        if impl.trait_name != term.trait_name:
            continue
        matched = _impl_matches(impl, target)
        if matched is None:
            continue
        associated: type_link_old.TypeTerm | None = None
        for name, value in impl.assoc_bindings:
            if name == term.assoc_name:
                associated = value
                break
        if associated is None:
            continue
        return _reduce_projection(
            _apply(associated, matched), traits, impls, seen
        )
    return type_link_old.TProj(target, term.trait_name, term.assoc_name)


def _visible_closure(
    state: _State, module_id: str
) -> tuple[dict[str, type_link_old.TraitDef], list[tuple[str, type_link_old.TraitImpl]]]:
    traits: dict[str, type_link_old.TraitDef] = {}
    impls: list[tuple[str, type_link_old.TraitImpl]] = []
    seen: set[str] = set()
    pending = [module_id]
    while pending:
        current = pending.pop(0)
        if current in seen:
            continue
        seen.add(current)
        module = state.modules[current]
        for trait in module.traits:
            traits[trait.name] = trait
        for impl in module.impls:
            impls.append((current, impl))
        for imported in module.imports:
            pending.append(imported)
    return traits, impls


def _closure_digest(
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
) -> str:
    parts = [f"D:{_trait_signature(traits[name])}" for name in sorted(traits)]
    parts.extend(
        sorted(f"I:{_impl_signature(impl)}" for _, impl in impls)
    )
    return "|".join(parts)


def _check_duplicate_records(
    module: type_link_old.ModuleDef,
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
) -> None:
    for binding in module.bindings:
        if _expr_has_duplicate_record(binding.expr):
            raise type_link_old.TypeCheckError(
                "duplicate record fields", module.module_id, binding.name
            )
    for trait in traits.values():
        for method in trait.methods:
            if any(_type_has_duplicate_record(param) for param in method.params) or (
                _type_has_duplicate_record(method.ret)
            ):
                raise type_link_old.TraitCoherenceError(
                    "duplicate record fields", module.module_id, trait.name
                )
    for _, impl in impls:
        if _type_has_duplicate_record(impl.head):
            raise type_link_old.TraitCoherenceError(
                "duplicate record fields", module.module_id, impl.trait_name
            )
        for bound in impl.bounds:
            if _type_has_duplicate_record(bound.target):
                raise type_link_old.TraitCoherenceError(
                    "duplicate record fields", module.module_id, impl.trait_name
                )
        for _, value in impl.assoc_bindings:
            if _type_has_duplicate_record(value):
                raise type_link_old.TraitCoherenceError(
                    "duplicate record fields", module.module_id, impl.trait_name
                )


def _check_trait_definitions(
    module: type_link_old.ModuleDef, traits: dict[str, type_link_old.TraitDef]
) -> None:
    for trait in traits.values():
        method_names = [method.name for method in trait.methods]
        if len(set(method_names)) != len(method_names):
            raise type_link_old.TraitCoherenceError(
                "duplicate trait methods", module.module_id, trait.name
            )
        if len(set(trait.assoc_types)) != len(trait.assoc_types):
            raise type_link_old.TraitCoherenceError(
                "duplicate associated types", module.module_id, trait.name
            )
        if _supertrait_cycle(trait.name, traits, set(), set()):
            raise type_link_old.TraitCoherenceError(
                "cyclic supertraits", module.module_id, trait.name
            )


def _orphan_satisfied(declaring: type_link_old.ModuleDef, impl: type_link_old.TraitImpl) -> bool:
    if any(trait.name == impl.trait_name for trait in declaring.traits):
        return True
    head = impl.head
    return isinstance(head, type_link_old.TCon) and head.name in declaring.type_decls


def _entailed(
    trait_name: str,
    impl: type_link_old.TraitImpl,
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
) -> bool:
    head = impl.head
    if isinstance(head, type_link_old.TVar):
        for bound in impl.bounds:
            if isinstance(bound.target, type_link_old.TVar) and bound.target.name == head.name:
                if _trait_subsumes(bound.trait_name, trait_name, traits):
                    return True
        return False
    for _, candidate in impls:
        if not _trait_subsumes(candidate.trait_name, trait_name, traits):
            continue
        if _impl_matches(candidate, head) is not None:
            return True
    return False


def _check_impls(
    module: type_link_old.ModuleDef,
    state: _State,
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
) -> None:
    for declaring_id, impl in impls:
        assoc_names = [name for name, _ in impl.assoc_bindings]
        if len(set(assoc_names)) != len(assoc_names):
            raise type_link_old.TraitCoherenceError(
                "duplicate associated type bindings", module.module_id, impl.trait_name
            )
        declaring = state.modules[declaring_id]
        if not _orphan_satisfied(declaring, impl):
            raise type_link_old.TraitCoherenceError(
                "orphan implementation", module.module_id, impl.trait_name
            )
    for index, (_, left) in enumerate(impls):
        for _, right in impls[index + 1 :]:
            if left.trait_name != right.trait_name:
                continue
            if _heads_overlap(left, right):
                raise type_link_old.TraitCoherenceError(
                    "overlapping implementations", module.module_id, left.trait_name
                )
    for _, impl in impls:
        for parent in _all_supertraits(impl.trait_name, traits):
            if not _entailed(parent, impl, traits, impls):
                raise type_link_old.TraitCoherenceError(
                    "unsatisfied supertrait", module.module_id, impl.trait_name
                )
    for _, impl in impls:
        for bound in impl.bounds:
            if not isinstance(bound.target, type_link_old.TVar):
                _discharge(bound, traits, impls, module.module_id, 0, set())


def _check_coherence(
    module: type_link_old.ModuleDef,
    state: _State,
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
) -> None:
    _check_duplicate_records(module, traits, impls)
    _check_trait_definitions(module, traits)
    _check_impls(module, state, traits, impls)


def _discharge(
    constraint: type_link_old.TraitConstraint,
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
    module_id: str,
    depth: int,
    seen: set[str],
) -> None:
    if depth > 32:
        raise type_link_old.TraitCoherenceError(
            "constraint discharge depth exceeded", module_id, constraint.trait_name
        )
    key = f"{constraint.trait_name}:{_term_signature(constraint.target)}"
    if key in seen:
        raise type_link_old.TraitCoherenceError(
            "cyclic constraint discharge", module_id, constraint.trait_name
        )
    matches: list[tuple[type_link_old.TraitImpl, Substitution]] = []
    for _, impl in impls:
        if impl.trait_name != constraint.trait_name:
            continue
        matched = _impl_matches(impl, constraint.target)
        if matched is not None:
            matches.append((impl, matched))
    if len(matches) != 1:
        raise type_link_old.TraitCoherenceError(
            "no unique implementation", module_id, constraint.trait_name
        )
    impl, matched = matches[0]
    seen.add(key)
    for bound in impl.bounds:
        _discharge(
            type_link_old.TraitConstraint(bound.trait_name, _apply(bound.target, matched)),
            traits,
            impls,
            module_id,
            depth + 1,
            seen,
        )
    seen.discard(key)


def _reduce_constraints(
    constraints: list[type_link_old.TraitConstraint],
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
    module_id: str,
) -> list[type_link_old.TraitConstraint]:
    unique: dict[str, type_link_old.TraitConstraint] = {}
    for constraint in constraints:
        key = f"{constraint.trait_name}:{_term_signature(constraint.target)}"
        unique[key] = constraint
    ordered = [unique[key] for key in sorted(unique)]
    result: list[type_link_old.TraitConstraint] = []
    for constraint in ordered:
        resolved = constraint.target
        if not isinstance(resolved, type_link_old.TVar):
            _discharge(constraint, traits, impls, module_id, 0, set())
            continue
        subsumed = False
        for other in ordered:
            if other is constraint:
                continue
            if _term_signature(other.target) != _term_signature(constraint.target):
                continue
            if _trait_subsumes(other.trait_name, constraint.trait_name, traits):
                subsumed = True
                break
        if not subsumed:
            result.append(constraint)
    return result


def _var_order(term: type_link_old.TypeTerm, seen: list[str]) -> None:
    if isinstance(term, type_link_old.TVar):
        if term.name not in seen:
            seen.append(term.name)
        return
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _var_order(arg, seen)
        return
    if isinstance(term, type_link_old.TFun):
        _var_order(term.param, seen)
        _var_order(term.ret, seen)
        return
    if isinstance(term, type_link_old.TRecord):
        for _, field_type in sorted(term.fields, key=lambda item: item[0]):
            _var_order(field_type, seen)
        return
    if isinstance(term, type_link_old.TProj):
        _var_order(term.target, seen)
        return
    unreachable()


def _rename(term: type_link_old.TypeTerm, mapping: dict[str, str]) -> type_link_old.TypeTerm:
    if isinstance(term, type_link_old.TVar):
        return type_link_old.TVar(mapping.get(term.name, term.name))
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_rename(arg, mapping) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_rename(term.param, mapping), _rename(term.ret, mapping))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _rename(field_type, mapping)) for name, field_type in term.fields)
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _rename(term.target, mapping), term.trait_name, term.assoc_name
        )
    return unreachable()


def _normalize_scheme(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    body = _normalize_term(scheme.body)
    constraints = [
        type_link_old.TraitConstraint(constraint.trait_name, _normalize_term(constraint.target))
        for constraint in scheme.constraints
    ]
    constraints.sort(key=lambda item: (item.trait_name, _term_signature(item.target)))
    order: list[str] = []
    _var_order(body, order)
    for constraint in constraints:
        _var_order(constraint.target, order)
    quantified = set(scheme.quantified)
    mapping = {name: f"t{index}" for index, name in enumerate(order)}
    bound = [name for name in order if name in quantified]
    return type_link_old.Scheme(
        tuple(mapping[name] for name in bound),
        _rename(body, mapping),
        tuple(
            type_link_old.TraitConstraint(
                constraint.trait_name, _rename(constraint.target, mapping)
            )
            for constraint in constraints
        ),
    )


def _instantiate(scheme: type_link_old.Scheme) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
    mapping = {name: _fresh("i") for name in scheme.quantified}
    body = _rename(scheme.body, mapping)
    constraints = [
        type_link_old.TraitConstraint(
            constraint.trait_name, _rename(constraint.target, mapping)
        )
        for constraint in scheme.constraints
    ]
    return body, constraints


def _env_ftv(env: dict[str, type_link_old.Scheme]) -> set[str]:
    result: set[str] = set()
    for scheme in env.values():
        result |= _ftv(scheme.body) - set(scheme.quantified)
    return result


def _is_value(expr: type_link_old.Expr) -> bool:
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_value(value) for _, value in expr.fields)
    return False


def _local_dependencies(
    expr: type_link_old.Expr, local_names: set[str], bound: frozenset[str]
) -> list[str]:
    if isinstance(expr, type_link_old.Var):
        if "." not in expr.name and expr.name in local_names and expr.name not in bound:
            return [expr.name]
        return []
    if isinstance(expr, type_link_old.Lit):
        return []
    if isinstance(expr, type_link_old.Lam):
        return _local_dependencies(expr.body, local_names, bound | {expr.param})
    if isinstance(expr, type_link_old.App):
        return _local_dependencies(expr.func, local_names, bound) + _local_dependencies(
            expr.arg, local_names, bound
        )
    if isinstance(expr, type_link_old.Let):
        return _local_dependencies(expr.value, local_names, bound) + _local_dependencies(
            expr.body, local_names, bound | {expr.name}
        )
    if isinstance(expr, type_link_old.Record):
        result: list[str] = []
        for _, value in expr.fields:
            result.extend(_local_dependencies(value, local_names, bound))
        return result
    if isinstance(expr, type_link_old.FieldAccess):
        return _local_dependencies(expr.target, local_names, bound)
    if isinstance(expr, type_link_old.TraitMethodCall):
        result = _local_dependencies(expr.receiver, local_names, bound)
        for arg in expr.args:
            result.extend(_local_dependencies(arg, local_names, bound))
        return result
    return unreachable()


def _scc_order(module: type_link_old.ModuleDef) -> list[list[str]]:
    names = [binding.name for binding in module.bindings]
    declaration = {name: index for index, name in enumerate(names)}
    local_names = set(names)
    expressions = {binding.name: binding.expr for binding in module.bindings}
    edges: dict[str, list[str]] = {}
    for name in names:
        deps: list[str] = []
        for dependency in _local_dependencies(expressions[name], local_names, frozenset()):
            if dependency != name and dependency not in deps:
                deps.append(dependency)
        edges[name] = deps
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    result: list[list[str]] = []
    counter = [0]

    def strong(node: str) -> None:
        index[node] = counter[0]
        low[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for dependency in edges[node]:
            if dependency not in index:
                strong(dependency)
                low[node] = min(low[node], low[dependency])
            elif dependency in on_stack:
                low[node] = min(low[node], index[dependency])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                current = stack.pop()
                on_stack.discard(current)
                component.append(current)
                if current == node:
                    break
            component.sort(key=lambda item: declaration[item])
            result.append(component)

    for name in names:
        if name not in index:
            strong(name)
    return result


def _find_trait(module_id: str, name: str, traits: dict[str, type_link_old.TraitDef]) -> type_link_old.TraitDef:
    trait = traits.get(name)
    if trait is None:
        raise type_link_old.TraitCoherenceError("unknown trait", module_id, name)
    return trait


def _infer_expr(
    expr: type_link_old.Expr,
    env: dict[str, type_link_old.Scheme],
    state: _State,
    module: type_link_old.ModuleDef,
    traits: dict[str, type_link_old.TraitDef],
    impls: list[tuple[str, type_link_old.TraitImpl]],
    subst: Substitution,
) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
    if isinstance(expr, type_link_old.Var):
        return _infer_var(expr.name, env, state, module, subst)
    if isinstance(expr, type_link_old.Lit):
        return type_link_old.TCon(expr.kind), []
    if isinstance(expr, type_link_old.Lam):
        parameter = type_link_old.TVar(_fresh("p"))
        extended = dict(env)
        extended[expr.param] = type_link_old.Scheme((), parameter)
        body, constraints = _infer_expr(
            expr.body, extended, state, module, traits, impls, subst
        )
        return type_link_old.TFun(parameter, body), constraints
    if isinstance(expr, type_link_old.App):
        function, function_constraints = _infer_expr(
            expr.func, env, state, module, traits, impls, subst
        )
        argument, argument_constraints = _infer_expr(
            expr.arg, env, state, module, traits, impls, subst
        )
        result = type_link_old.TVar(_fresh("r"))
        _unify(function, type_link_old.TFun(argument, result), subst)
        return result, function_constraints + argument_constraints
    if isinstance(expr, type_link_old.Let):
        value, value_constraints = _infer_expr(
            expr.value, env, state, module, traits, impls, subst
        )
        outer: list[type_link_old.TraitConstraint] = []
        if _is_value(expr.value):
            scheme = _generalize(
                value,
                env,
                _reduce_constraints(value_constraints, traits, impls, module.module_id),
                module.module_id,
                expr.name,
            )
        else:
            scheme = type_link_old.Scheme((), value)
            outer.extend(value_constraints)
        extended = dict(env)
        extended[expr.name] = scheme
        body, body_constraints = _infer_expr(
            expr.body, extended, state, module, traits, impls, subst
        )
        return body, outer + body_constraints
    if isinstance(expr, type_link_old.Record):
        fields: list[tuple[str, type_link_old.TypeTerm]] = []
        constraints: list[type_link_old.TraitConstraint] = []
        for name, value in expr.fields:
            field_type, field_constraints = _infer_expr(
                value, env, state, module, traits, impls, subst
            )
            fields.append((name, field_type))
            constraints.extend(field_constraints)
        return type_link_old.TRecord(tuple(fields)), constraints
    if isinstance(expr, type_link_old.FieldAccess):
        target, constraints = _infer_expr(
            expr.target, env, state, module, traits, impls, subst
        )
        resolved = _walk(target, subst)
        if isinstance(resolved, type_link_old.TRecord):
            for name, field_type in resolved.fields:
                if name == expr.field_name:
                    return field_type, constraints
            raise _UnificationFailure("missing record field")
        if isinstance(resolved, type_link_old.TVar):
            field_type = type_link_old.TVar(_fresh("f"))
            _unify(resolved, type_link_old.TRecord(((expr.field_name, field_type),)), subst)
            return field_type, constraints
        raise _UnificationFailure("record access on non-record")
    if isinstance(expr, type_link_old.TraitMethodCall):
        trait = _find_trait(module.module_id, expr.trait_name, traits)
        signature: type_link_old.MethodSig | None = None
        for method in trait.methods:
            if method.name == expr.method_name:
                signature = method
                break
        if signature is None:
            raise type_link_old.TraitCoherenceError(
                "unknown trait method", module.module_id, expr.trait_name
            )
        fresh: dict[str, str] = {}
        _freshen(type_link_old.TVar(trait.type_param), fresh)
        parameters = tuple(_freshen(param, fresh) for param in signature.params)
        result = _freshen(signature.ret, fresh)
        receiver, receiver_constraints = _infer_expr(
            expr.receiver, env, state, module, traits, impls, subst
        )
        _unify(type_link_old.TVar(fresh[trait.type_param]), receiver, subst)
        constraints = receiver_constraints + [
            type_link_old.TraitConstraint(expr.trait_name, receiver)
        ]
        if len(expr.args) != len(parameters):
            raise _UnificationFailure("trait method arity mismatch")
        for argument_expr, parameter in zip(expr.args, parameters):
            argument, argument_constraints = _infer_expr(
                argument_expr, env, state, module, traits, impls, subst
            )
            _unify(parameter, argument, subst)
            constraints.extend(argument_constraints)
        reduced = _reduce_projection(_apply(result, subst), traits, impls, set())
        return reduced, constraints
    return unreachable()


def _infer_var(
    name: str,
    env: dict[str, type_link_old.Scheme],
    state: _State,
    module: type_link_old.ModuleDef,
    subst: Substitution,
) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
    if "." in name:
        parts = name.split(".", 1)
        module_id, binding_name = parts[0], parts[1]
        if module_id not in module.imports:
            raise type_link_old.TypeCheckError(
                "module binding not imported", module.module_id, name
            )
        certificate = state.certificates[module_id]
        scheme = certificate.schemes.get(binding_name)
        if scheme is None:
            raise type_link_old.TypeCheckError(
                "unknown imported binding", module.module_id, name
            )
        return _instantiate(scheme)
    if name in env:
        return _instantiate(env[name])
    for imported in module.imports:
        certificate = state.certificates[imported]
        scheme = certificate.schemes.get(name)
        if scheme is not None:
            return _instantiate(scheme)
    raise type_link_old.TypeCheckError("unknown binding", module.module_id, name)


def _generalize(
    body: type_link_old.TypeTerm,
    env: dict[str, type_link_old.Scheme],
    constraints: list[type_link_old.TraitConstraint],
    module_id: str,
    binding_name: str,
) -> type_link_old.Scheme:
    environment_vars = _env_ftv(env)
    body_vars = _ftv(body)
    constraint_vars: set[str] = set()
    for constraint in constraints:
        constraint_vars |= _ftv(constraint.target)
    candidate = (body_vars | constraint_vars) - environment_vars
    ambiguous = (constraint_vars - body_vars) - environment_vars
    if ambiguous:
        raise type_link_old.TraitCoherenceError(
            "ambiguous trait constraint", module_id, binding_name
        )
    order: list[str] = []
    _var_order(body, order)
    for constraint in constraints:
        _var_order(constraint.target, order)
    quantified = [name for name in order if name in candidate]
    kept = [
        constraint
        for constraint in constraints
        if _ftv(constraint.target) <= candidate
    ]
    return type_link_old.Scheme(tuple(quantified), body, tuple(kept))


def _infer_module(state: _State, module: type_link_old.ModuleDef) -> dict[str, type_link_old.Scheme]:
    traits, impls = _visible_closure(state, module.module_id)
    env: dict[str, type_link_old.Scheme] = {}
    schemes: dict[str, type_link_old.Scheme] = {}
    for component in _scc_order(module):
        subst: Substitution = {}
        constraints: list[type_link_old.TraitConstraint] = []
        placeholders: dict[str, type_link_old.TypeTerm] = {}
        local_env = dict(env)
        for name in component:
            placeholder = type_link_old.TVar(_fresh("b"))
            placeholders[name] = placeholder
            local_env[name] = type_link_old.Scheme((), placeholder)
        for name in component:
            binding = next(item for item in module.bindings if item.name == name)
            try:
                term, term_constraints = _infer_expr(
                    binding.expr, local_env, state, module, traits, impls, subst
                )
                _unify(placeholders[name], term, subst)
            except _UnificationFailure as error:
                raise type_link_old.TypeCheckError(
                    str(error), module.module_id, name
                ) from None
            constraints.extend(term_constraints)
        reduced = _reduce_constraints(
            [
                type_link_old.TraitConstraint(
                    constraint.trait_name, _apply(constraint.target, subst)
                )
                for constraint in constraints
            ],
            traits,
            impls,
            module.module_id,
        )
        for name in component:
            binding = next(item for item in module.bindings if item.name == name)
            body = _reduce_projection(_apply(placeholders[name], subst), traits, impls, set())
            if _is_value(binding.expr):
                scheme = _generalize(body, env, reduced, module.module_id, name)
            else:
                residual = _ftv(body) - _env_ftv(env)
                if residual:
                    raise type_link_old.TypeCheckError(
                        f"value restriction on {name}", module.module_id, name
                    )
                scheme = type_link_old.Scheme((), body, tuple(reduced))
            normalized = _normalize_scheme(scheme)
            schemes[name] = normalized
            env[name] = normalized
    return schemes


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker, InTier[SystemTier]):
    """In-memory incremental type linker maintaining registered modules and snapshots."""

    tier = "system"

    def __init__(self) -> None:
        self._state = _State()

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        state = self._state
        module_id = module.module_id
        if module_id in state.modules:
            raise type_link_old.DuplicateModuleError(
                "module already registered", module_id
            )
        if module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports itself", (module_id,)
            )
        for imported in module.imports:
            if imported not in state.modules:
                raise type_link_old.MissingImportError(
                    "module import is not registered", module_id, imported
                )
        state.modules[module_id] = module
        state.certificates.pop(module_id, None)
        state.checked.discard(module_id)
        state.counts[module_id] = 0

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        state = self._state
        module_id = module.module_id
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError("module not registered", module_id)
        for imported in module.imports:
            if imported not in state.modules:
                raise type_link_old.MissingImportError(
                    "module import is not registered", module_id, imported
                )
        staged = dict(state.modules)
        staged[module_id] = module
        cycle = _find_cycle(staged)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports form a cycle", cycle
            )
        state.modules[module_id] = module
        self._invalidate(module_id)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError("module not registered", module_id)
        for other in sorted(state.modules):
            if other != module_id and module_id in state.modules[other].imports:
                raise type_link_old.MissingImportError(
                    "module is still imported", other, module_id
                )
        del state.modules[module_id]
        state.certificates.pop(module_id, None)
        state.checked.discard(module_id)
        state.counts.pop(module_id, None)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        staged = self._state.clone()
        removal_set = set(removals)
        for module_id in removals:
            if module_id not in staged.modules:
                raise type_link_old.UnknownModuleError("module not registered", module_id)
        for module_id in removals:
            for other in sorted(staged.modules):
                if other in removal_set:
                    continue
                if module_id in staged.modules[other].imports:
                    raise type_link_old.MissingImportError(
                        "module is still imported", other, module_id
                    )
        for module_id in removals:
            del staged.modules[module_id]
            staged.certificates.pop(module_id, None)
            staged.checked.discard(module_id)
            staged.counts.pop(module_id, None)
        for module in upserts:
            module_id = module.module_id
            existed = module_id in staged.modules
            staged.modules[module_id] = module
            if not existed:
                staged.certificates.pop(module_id, None)
                staged.checked.discard(module_id)
                staged.counts[module_id] = 0
            self._invalidate_into(staged, module_id)
        for module_id in sorted(staged.modules):
            for imported in staged.modules[module_id].imports:
                if imported not in staged.modules:
                    raise type_link_old.MissingImportError(
                        "module import is not registered", module_id, imported
                    )
        cycle = _find_cycle(staged.modules)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports form a cycle", cycle
            )
        report = self._check_state(staged)
        self._state = staged
        return report

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        staged = self._state.clone()
        report = self._check_state(staged)
        self._state = staged
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError("module not registered", module_id)
        if module_id not in state.checked:
            raise type_link_old.TypeCheckError(
                "module is not checked", module_id, binding_name
            )
        certificate = state.certificates[module_id]
        scheme = certificate.schemes.get(binding_name)
        if scheme is None:
            raise type_link_old.TypeCheckError(
                "binding not found", module_id, binding_name
            )
        return scheme

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        state = self._state
        if module_id not in state.modules:
            raise type_link_old.UnknownModuleError("module not registered", module_id)
        traits, impls = _visible_closure(state, module_id)
        _find_trait(module_id, trait_name, traits)
        matches: list[type_link_old.TraitImpl] = []
        for _, impl in impls:
            if impl.trait_name != trait_name:
                continue
            if _impl_matches(impl, target_type) is not None:
                matches.append(impl)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                "no unique trait implementation", module_id, trait_name
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        return tuple(sorted(self._state.modules))

    @override
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        return self._state.modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        return module_id in self._state.checked

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        return self._state.counts.get(module_id, 0)

    def _invalidate(self, module_id: str) -> None:
        self._invalidate_into(self._state, module_id)

    def _invalidate_into(self, state: _State, module_id: str) -> None:
        state.checked.discard(module_id)
        pending = [module_id]
        while pending:
            current = pending.pop()
            for other in sorted(state.modules):
                if other == current:
                    continue
                if current in state.modules[other].imports and other in state.checked:
                    state.checked.discard(other)
                    pending.append(other)

    def _can_restore(self, state: _State, module_id: str) -> bool:
        certificate = state.certificates.get(module_id)
        if certificate is None:
            return False
        module = state.modules[module_id]
        if _module_signature(module) != certificate.module_digest:
            return False
        traits, impls = _visible_closure(state, module_id)
        if _closure_digest(traits, impls) != certificate.closure_digest:
            return False
        for imported, digest in certificate.import_digests.items():
            current = state.certificates.get(imported)
            if current is None or current.digest != digest:
                return False
        return True

    def _certify(self, state: _State, module_id: str) -> _Certificate:
        module = state.modules[module_id]
        traits, impls = _visible_closure(state, module_id)
        _check_coherence(module, state, traits, impls)
        schemes = _infer_module(state, module)
        import_digests = {
            imported: state.certificates[imported].digest
            for imported in sorted(set(module.imports))
            if imported in state.certificates
        }
        return _Certificate(
            digest=_export_digest(module, schemes),
            schemes=schemes,
            module_digest=_module_signature(module),
            closure_digest=_closure_digest(traits, impls),
            import_digests=import_digests,
        )

    def _check_state(self, state: _State) -> type_link_old.WorkspaceReport:
        checked: list[str] = []
        skipped: list[str] = []
        for module_id in _topological_order(state):
            if module_id in state.checked:
                skipped.append(module_id)
                continue
            if self._can_restore(state, module_id):
                state.checked.add(module_id)
                skipped.append(module_id)
                continue
            certificate = self._certify(state, module_id)
            state.certificates[module_id] = certificate
            state.checked.add(module_id)
            state.counts[module_id] = state.counts.get(module_id, 0) + 1
            checked.append(module_id)
        total = sum(
            len(state.modules[module_id].bindings) for module_id in state.checked
        )
        return type_link_old.WorkspaceReport(tuple(checked), tuple(skipped), total)


def _topological_order(state: _State) -> list[str]:
    order: list[str] = []
    seen: set[str] = set()

    def visit(module_id: str) -> None:
        if module_id in seen:
            return
        seen.add(module_id)
        for imported in state.modules[module_id].imports:
            visit(imported)
        order.append(module_id)

    for module_id in sorted(state.modules):
        visit(module_id)
    return order


def _find_cycle(modules: dict[str, type_link_old.ModuleDef]) -> tuple[str, ...] | None:
    color: dict[str, int] = {}
    path: list[str] = []
    positions: dict[str, int] = {}

    def visit(module_id: str) -> tuple[str, ...] | None:
        color[module_id] = 1
        positions[module_id] = len(path)
        path.append(module_id)
        for imported in modules[module_id].imports:
            status = color.get(imported, 0)
            if status == 0:
                found = visit(imported)
                if found is not None:
                    return found
            elif status == 1:
                return tuple(path[positions[imported] :])
        path.pop()
        positions.pop(module_id)
        color[module_id] = 2
        return None

    for module_id in sorted(modules):
        if color.get(module_id, 0) == 0:
            found = visit(module_id)
            if found is not None:
                return found
    return None

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T06:26:56Z
# LAST_CHANGED: 2026-11-21T06:21:20Z
# CHANGES:
# - [2026-11-21T06:21:20Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T06:21:20Z
# CROSS_QA_A_AUDIT: 2026-11-21T06:26:54Z
# CROSS_QA_B_AUDIT: 2026-11-21T06:26:56Z
# QA_AUDIT: 2026-11-21T06:21:20Z
# TEST_REQ_AUDIT: 2026-11-21T06:21:27Z
# --- END AUTOFAB METADATA ---

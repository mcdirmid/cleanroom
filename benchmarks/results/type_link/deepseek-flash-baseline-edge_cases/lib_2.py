# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261122_184640_deepseek-flash_type_link_baseline
# Timestamp: 2026-11-22T18:46:40.361921+00:00
# Benchmark Task: type_link
# Model: deepseek-flash (Tier 2)
# Methodology: baseline
# Harness: dsh
# Run Index: 2
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 80,897
#   Cached Inbound Tokens:   14,634,752
#   Outbound Tokens:         145,004
#   Total Tokens:            14,860,653
#   Financial Cost ($USD):   $0.1430
#   Wall Clock Duration:     918.35s
#   Step Latencies (s):      [903.3]
#   Role Execution Rounds:   baseline: 1 (Total: 1)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       84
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
        cycle: Ordered tuple of module identifiers forming a directed cycle.
    """

    cycle: tuple[str, ...]


@data_type
@dataclass
class MissingImportError(TypeLinkError):
    """Raised when a module declares an unregistered import or blocks a removal.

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
    """Raised when polymorphic inference, unification, or trait coherence fails.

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
    """Trait declaration with supertraits, associated types, and methods.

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
    """Trait implementation associating a trait with a head type term.

    Args:
        trait_name: Implemented trait identifier.
        head: Head type term for the implementation.
        bounds: Required trait constraints over head type variables.
        assoc_bindings: Associated type bindings naming an associated type term.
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
        type_decls: Nominal type constructor names declared locally.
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
        checked_modules: Modules re-checked during this pass.
        skipped_modules: Modules skipped via early cutoff or clean state.
        total_bindings: Total exported bindings across post-commit certified modules.
    """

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
        """Return the alpha-normalized principal type scheme for a checked binding."""
        ...

    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        """Resolve the unique visible trait implementation matching a target type."""
        ...

    @test_only
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        ...

    @test_only
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
        """Return the registered module definition for a module identifier."""
        ...

    @test_only
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether the module currently holds a certified checked state."""
        ...

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times the module has been re-checked."""
        ...

    @test_only
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        """Return a canonical digest string of module_id's most recent certified exported signature."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T19:01:58Z
# LAST_CHANGED: 2026-11-22T19:01:58Z
# CHANGES:
# - [2026-11-22T19:01:58Z] [kind:behavior] [Lines: NEW] Delta: Updated +12 (TypeLinkError.__str__, TypeLinker.register_module, TypeLinker.update_module, TypeLinker.remove_module)
# COVERAGE_AUDIT: 2026-11-22T19:01:58Z
# QA_AUDIT: 2026-11-22T19:01:58Z
# TEST_REQ_AUDIT: 2026-11-22T19:01:58Z
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""Incremental Hindley-Milner type checker, trait coherence verifier, and linker."""

from __future__ import annotations

import itertools
from typing import Any, Collection, Dict, List, Mapping, Sequence, Set, Tuple, cast

from support.lib.framework import operation, override
from support.lib.lifecycle import InTier, SystemTier, singleton

from . import type_link


_FRESH_NAMES = itertools.count()


def _fresh_var() -> type_link.TVar:
    return type_link.TVar(f"?{next(_FRESH_NAMES)}")


def _ftv(term: type_link.TypeTerm) -> Set[str]:
    if isinstance(term, type_link.TVar):
        return {term.name}
    if isinstance(term, type_link.TCon):
        result: Set[str] = set()
        for arg in term.args:
            result |= _ftv(arg)
        return result
    if isinstance(term, type_link.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link.TRecord):
        result = set()
        for _, field_type in term.fields:
            result |= _ftv(field_type)
        return result
    return _ftv(cast(type_link.TProj, term).target)


def _subst_term(term: type_link.TypeTerm, mapping: Mapping[str, type_link.TypeTerm]) -> type_link.TypeTerm:
    if isinstance(term, type_link.TVar):
        return mapping.get(term.name, term)
    if isinstance(term, type_link.TCon):
        return type_link.TCon(term.name, tuple(_subst_term(arg, mapping) for arg in term.args))
    if isinstance(term, type_link.TFun):
        return type_link.TFun(_subst_term(term.param, mapping), _subst_term(term.ret, mapping))
    if isinstance(term, type_link.TRecord):
        return type_link.TRecord(
            tuple(
                sorted(
                    ((name, _subst_term(field, mapping)) for name, field in term.fields),
                    key=lambda pair: pair[0],
                )
            )
        )
    projection = cast(type_link.TProj, term)
    return type_link.TProj(
        _subst_term(projection.target, mapping),
        projection.trait_name,
        projection.assoc_name,
    )


def _term_key(term: type_link.TypeTerm) -> str:
    return repr(term)


def _structurally_equal(left: type_link.TypeTerm, right: type_link.TypeTerm) -> bool:
    canonical = _subst_term(left, {}) == _subst_term(right, {})
    return canonical


def _one_way_match(
    pattern: type_link.TypeTerm,
    target: type_link.TypeTerm,
    bindings: Dict[str, type_link.TypeTerm],
) -> bool:
    if isinstance(pattern, type_link.TVar):
        previous = bindings.get(pattern.name)
        if previous is None:
            bindings[pattern.name] = target
            return True
        return _structurally_equal(previous, target)
    if isinstance(pattern, type_link.TCon) and isinstance(target, type_link.TCon):
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(
            _one_way_match(pattern_arg, target_arg, bindings)
            for pattern_arg, target_arg in zip(pattern.args, target.args)
        )
    if isinstance(pattern, type_link.TFun) and isinstance(target, type_link.TFun):
        return _one_way_match(pattern.param, target.param, bindings) and _one_way_match(
            pattern.ret, target.ret, bindings
        )
    if isinstance(pattern, type_link.TRecord) and isinstance(target, type_link.TRecord):
        pattern_fields = dict(pattern.fields)
        target_fields = dict(target.fields)
        if set(pattern_fields) != set(target_fields):
            return False
        return all(
            _one_way_match(pattern_fields[name], target_fields[name], bindings) for name in pattern_fields
        )
    if isinstance(pattern, type_link.TProj) and isinstance(target, type_link.TProj):
        return (
            pattern.trait_name == target.trait_name
            and pattern.assoc_name == target.assoc_name
            and _one_way_match(pattern.target, target.target, bindings)
        )
    return False


def _occurs(name: str, term: type_link.TypeTerm, subst: "_Substitution") -> bool:
    term = subst.resolve(term)
    if isinstance(term, type_link.TVar):
        return term.name == name
    if isinstance(term, type_link.TCon):
        return any(_occurs(name, arg, subst) for arg in term.args)
    if isinstance(term, type_link.TFun):
        return _occurs(name, term.param, subst) or _occurs(name, term.ret, subst)
    if isinstance(term, type_link.TRecord):
        return any(_occurs(name, field, subst) for _, field in term.fields)
    return _occurs(name, cast(type_link.TProj, term).target, subst)


def _freshen(term: type_link.TypeTerm) -> type_link.TypeTerm:
    mapping: Dict[str, type_link.TypeTerm] = {}

    def walk(current: type_link.TypeTerm) -> type_link.TypeTerm:
        if isinstance(current, type_link.TVar):
            if current.name not in mapping:
                mapping[current.name] = _fresh_var()
            return mapping[current.name]
        if isinstance(current, type_link.TCon):
            return type_link.TCon(current.name, tuple(walk(arg) for arg in current.args))
        if isinstance(current, type_link.TFun):
            return type_link.TFun(walk(current.param), walk(current.ret))
        if isinstance(current, type_link.TRecord):
            return type_link.TRecord(tuple((name, walk(field)) for name, field in current.fields))
        projection = cast(type_link.TProj, current)
        return type_link.TProj(walk(projection.target), projection.trait_name, projection.assoc_name)

    return walk(term)


def _alpha_term(term: type_link.TypeTerm) -> type_link.TypeTerm:
    mapping: Dict[str, type_link.TypeTerm] = {}

    def walk(current: type_link.TypeTerm) -> type_link.TypeTerm:
        if isinstance(current, type_link.TVar):
            if current.name not in mapping:
                mapping[current.name] = type_link.TVar(f"a{len(mapping)}")
            return mapping[current.name]
        if isinstance(current, type_link.TCon):
            return type_link.TCon(current.name, tuple(walk(arg) for arg in current.args))
        if isinstance(current, type_link.TFun):
            return type_link.TFun(walk(current.param), walk(current.ret))
        if isinstance(current, type_link.TRecord):
            return type_link.TRecord(
                tuple(sorted(((name, walk(field)) for name, field in current.fields), key=lambda pair: pair[0]))
            )
        projection = cast(type_link.TProj, current)
        return type_link.TProj(walk(projection.target), projection.trait_name, projection.assoc_name)

    return walk(term)


def _free_bare_names(expr: type_link.Expr, bound: Set[str]) -> Set[str]:
    if isinstance(expr, type_link.Var):
        if "." in expr.name or expr.name in bound:
            return set()
        return {expr.name}
    if isinstance(expr, type_link.Lit):
        return set()
    if isinstance(expr, type_link.Lam):
        return _free_bare_names(expr.body, bound | {expr.param})
    if isinstance(expr, type_link.App):
        return _free_bare_names(expr.func, bound) | _free_bare_names(expr.arg, bound)
    if isinstance(expr, type_link.Let):
        return _free_bare_names(expr.value, bound) | _free_bare_names(expr.body, bound | {expr.name})
    if isinstance(expr, type_link.Record):
        result: Set[str] = set()
        for _, field in expr.fields:
            result |= _free_bare_names(field, bound)
        return result
    if isinstance(expr, type_link.FieldAccess):
        return _free_bare_names(expr.target, bound)
    call = cast(type_link.TraitMethodCall, expr)
    result = set()
    result |= _free_bare_names(call.receiver, bound)
    for arg in call.args:
        result |= _free_bare_names(arg, bound)
    return result


def _syntactic_value(expr: type_link.Expr) -> bool:
    if isinstance(expr, (type_link.Var, type_link.Lit, type_link.Lam)):
        return True
    if isinstance(expr, type_link.Record):
        return all(_syntactic_value(field) for _, field in expr.fields)
    if isinstance(expr, type_link.Let):
        return _syntactic_value(expr.value) and _syntactic_value(expr.body)
    return False


class _Substitution:
    def __init__(self) -> None:
        self._bindings: Dict[str, type_link.TypeTerm] = {}

    def resolve(self, term: type_link.TypeTerm) -> type_link.TypeTerm:
        if isinstance(term, type_link.TVar):
            current = term
            while isinstance(current, type_link.TVar) and current.name in self._bindings:
                current = self._bindings[current.name]
            return current
        if isinstance(term, type_link.TCon):
            return type_link.TCon(term.name, tuple(self.resolve(arg) for arg in term.args))
        if isinstance(term, type_link.TFun):
            return type_link.TFun(self.resolve(term.param), self.resolve(term.ret))
        if isinstance(term, type_link.TRecord):
            return type_link.TRecord(
                tuple(sorted(((name, self.resolve(field)) for name, field in term.fields), key=lambda pair: pair[0]))
            )
        projection = cast(type_link.TProj, term)
        return type_link.TProj(self.resolve(projection.target), projection.trait_name, projection.assoc_name)

    def bind(self, name: str, term: type_link.TypeTerm) -> None:
        self._bindings[name] = term


class _Certificate:
    def __init__(
        self,
        bindings: Tuple[Tuple[str, type_link.Scheme], ...],
        type_decls: Tuple[str, ...],
        traits: Tuple[type_link.TraitDef, ...],
        impls: frozenset,
        trait_context: frozenset,
    ) -> None:
        self.bindings = bindings
        self.type_decls = type_decls
        self.traits = traits
        self.impls = impls
        self.trait_context = trait_context

    def binding(self, name: str) -> type_link.Scheme | None:
        for binding_name, scheme in self.bindings:
            if binding_name == name:
                return scheme
        return None

    def signature(self) -> Tuple[Any, ...]:
        return (self.bindings, self.type_decls, self.traits, self.impls, self.trait_context)


def _empty_certificate() -> _Certificate:
    return _Certificate((), (), (), frozenset(), frozenset())


class _ModuleState:
    def __init__(self, definition: type_link.ModuleDef) -> None:
        self.definition = definition
        self.checked = False
        self.recheck_count = 0
        self.certificate = _empty_certificate()

    def clone(self) -> "_ModuleState":
        clone = _ModuleState(self.definition)
        clone.checked = self.checked
        clone.recheck_count = self.recheck_count
        clone.certificate = self.certificate
        return clone


def _find_cycle(definitions: Dict[str, type_link.ModuleDef]) -> Tuple[str, ...] | None:
    visited: Dict[str, int] = {}
    path: List[str] = []

    def visit(module_id: str) -> Tuple[str, ...] | None:
        visited[module_id] = 1
        path.append(module_id)
        for imported in definitions[module_id].imports:
            state = visited.get(imported, 0)
            if state == 1:
                start = path.index(imported)
                return tuple(path[start:]) + (imported,)
            if state == 0:
                found = visit(imported)
                if found is not None:
                    return found
        path.pop()
        visited[module_id] = 2
        return None

    for module_id in sorted(definitions):
        if visited.get(module_id, 0) == 0:
            found = visit(module_id)
            if found is not None:
                return found
    return None


def _dependency_order(states: Dict[str, _ModuleState]) -> List[str]:
    order: List[str] = []
    visited: Set[str] = set()

    def visit(module_id: str) -> None:
        if module_id in visited:
            return
        visited.add(module_id)
        for imported in states[module_id].definition.imports:
            visit(imported)
        order.append(module_id)

    for module_id in sorted(states):
        visit(module_id)
    return order


class _ModuleChecker:
    def __init__(self, module: type_link.ModuleDef, states: Dict[str, _ModuleState]) -> None:
        self._module = module
        self._states = states
        self._subst = _Substitution()
        self._closure = self._collect_closure()
        self._traits: Dict[str, type_link.TraitDef] = {}
        self._impls: Dict[str, List[type_link.TraitImpl]] = {}
        self._build_visibility()

    def _collect_closure(self) -> List[str]:
        seen = {self._module.module_id}
        order: List[str] = []
        queue = [self._module.module_id]
        while queue:
            module_id = queue.pop(0)
            order.append(module_id)
            for imported in self._states[module_id].definition.imports:
                if imported not in seen:
                    seen.add(imported)
                    queue.append(imported)
        return order

    def _build_visibility(self) -> None:
        for module_id in self._closure:
            definition = self._states[module_id].definition
            for trait in definition.traits:
                self._traits.setdefault(trait.name, trait)
            for impl in definition.impls:
                self._impls.setdefault(impl.trait_name, []).append(impl)

    def _type_error(self, message: str, binding_name: str = "", trait_name: str = "") -> type_link.TypeCheckError:
        return type_link.TypeCheckError(message, self._module.module_id, binding_name, trait_name)

    # -- Unification -------------------------------------------------------

    def _unify(self, left: type_link.TypeTerm, right: type_link.TypeTerm) -> None:
        self._unify_in(self._subst, left, right)

    def _unify_in(
        self,
        subst: _Substitution,
        left: type_link.TypeTerm,
        right: type_link.TypeTerm,
    ) -> None:
        left = subst.resolve(left)
        right = subst.resolve(right)
        if isinstance(left, type_link.TVar):
            if isinstance(right, type_link.TVar) and left.name == right.name:
                return
            if _occurs(left.name, right, subst):
                raise self._type_error("recursive type binding")
            subst.bind(left.name, right)
            return
        if isinstance(right, type_link.TVar):
            self._unify_in(subst, right, left)
            return
        if isinstance(left, type_link.TProj):
            normalized = self._normalize_type(left)
            if normalized != left:
                self._unify_in(subst, normalized, right)
                return
        if isinstance(right, type_link.TProj):
            normalized = self._normalize_type(right)
            if normalized != right:
                self._unify_in(subst, left, normalized)
                return
        if isinstance(left, type_link.TCon) and isinstance(right, type_link.TCon):
            if left.name != right.name or len(left.args) != len(right.args):
                raise self._type_error("constructor mismatch")
            for left_arg, right_arg in zip(left.args, right.args):
                self._unify_in(subst, left_arg, right_arg)
            return
        if isinstance(left, type_link.TFun) and isinstance(right, type_link.TFun):
            self._unify_in(subst, left.param, right.param)
            self._unify_in(subst, left.ret, right.ret)
            return
        if isinstance(left, type_link.TRecord) and isinstance(right, type_link.TRecord):
            left_fields = dict(left.fields)
            right_fields = dict(right.fields)
            if set(left_fields) != set(right_fields):
                raise self._type_error("record shape mismatch")
            for name in sorted(left_fields):
                self._unify_in(subst, left_fields[name], right_fields[name])
            return
        if isinstance(left, type_link.TProj) and isinstance(right, type_link.TProj):
            if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
                raise self._type_error("projection mismatch")
            self._unify_in(subst, left.target, right.target)
            return
        raise self._type_error("cannot unify distinct type terms")

    def _normalize_type(
        self,
        term: type_link.TypeTerm,
        seen: tuple[tuple[str, str, str], ...] = (),
    ) -> type_link.TypeTerm:
        term = self._subst.resolve(term)
        if not isinstance(term, type_link.TProj):
            return term
        target = self._normalize_type(term.target, seen)
        key = (term.trait_name, term.assoc_name, repr(target))
        if key in seen or len(seen) >= 16:
            return type_link.TProj(target, term.trait_name, term.assoc_name)
        matched = self._match_visible(term.trait_name, target)
        if matched is not None:
            impl, bindings = matched
            for assoc_name, assoc_term in impl.assoc_bindings:
                if assoc_name == term.assoc_name:
                    return self._normalize_type(_subst_term(assoc_term, bindings), seen + (key,))
        return type_link.TProj(target, term.trait_name, term.assoc_name)

    def _match_visible(
        self,
        trait_name: str,
        target: type_link.TypeTerm,
    ) -> Tuple[type_link.TraitImpl, Dict[str, type_link.TypeTerm]] | None:
        for impl in self._impls.get(trait_name, []):
            bindings: Dict[str, type_link.TypeTerm] = {}
            if _one_way_match(impl.head, target, bindings):
                return (impl, bindings)
        return None

    def _heads_unifiable(self, left: type_link.TypeTerm, right: type_link.TypeTerm) -> bool:
        saved = self._subst
        self._subst = _Substitution()
        try:
            self._unify(_freshen(left), _freshen(right))
            return True
        except type_link.TypeCheckError:
            return False
        finally:
            self._subst = saved

    def _is_supertrait(self, ancestor: str, trait_name: str) -> bool:
        trait = self._traits[trait_name]
        for supertrait in trait.supertraits:
            if supertrait == ancestor or self._is_supertrait(ancestor, supertrait):
                return True
        return False

    # -- Declarations ------------------------------------------------------

    def _check_declarations(self) -> None:
        for trait in self._module.traits:
            self._check_trait(trait)
        for trait_name in sorted(self._traits):
            self._check_supertrait_cycle(trait_name, [], set())
        for impl in self._module.impls:
            self._check_impl(impl)
        all_impls: List[type_link.TraitImpl] = []
        for impls in self._impls.values():
            all_impls.extend(impls)
        for index, impl in enumerate(all_impls):
            for other in all_impls[index + 1 :]:
                if impl.trait_name != other.trait_name:
                    continue
                if self._heads_unifiable(impl.head, other.head):
                    raise self._type_error(
                        "overlapping trait implementations",
                        trait_name=impl.trait_name,
                    )

    def _check_trait(self, trait: type_link.TraitDef) -> None:
        method_names: Set[str] = set()
        for method in trait.methods:
            if method.name in method_names:
                raise self._type_error("duplicate trait method", trait_name=trait.name)
            method_names.add(method.name)
            for term in method.params:
                self._check_duplicate_fields(term, trait.name)
            self._check_duplicate_fields(method.ret, trait.name)
        assoc_names: Set[str] = set()
        for assoc_name in trait.assoc_types:
            if assoc_name in assoc_names:
                raise self._type_error("duplicate associated type", trait_name=trait.name)
            assoc_names.add(assoc_name)

    def _check_supertrait_cycle(self, trait_name: str, path: List[str], done: Set[str]) -> None:
        if trait_name in path:
            raise self._type_error("supertrait cycle", trait_name=trait_name)
        if trait_name in done:
            return
        trait = self._traits.get(trait_name)
        if trait is None:
            return
        path.append(trait_name)
        for supertrait in trait.supertraits:
            self._check_supertrait_cycle(supertrait, path, done)
        path.pop()
        done.add(trait_name)

    def _check_duplicate_fields(self, term: type_link.TypeTerm, trait_name: str) -> None:
        if isinstance(term, type_link.TRecord):
            names: Set[str] = set()
            for name, _ in term.fields:
                if name in names:
                    raise self._type_error("duplicate record fields", trait_name=trait_name)
                names.add(name)
            for _, field in term.fields:
                self._check_duplicate_fields(field, trait_name)
            return
        if isinstance(term, type_link.TCon):
            for arg in term.args:
                self._check_duplicate_fields(arg, trait_name)
            return
        if isinstance(term, type_link.TFun):
            self._check_duplicate_fields(term.param, trait_name)
            self._check_duplicate_fields(term.ret, trait_name)
            return
        if isinstance(term, type_link.TProj):
            self._check_duplicate_fields(term.target, trait_name)

    def _check_impl(self, impl: type_link.TraitImpl) -> None:
        local_traits = {trait.name for trait in self._module.traits}
        local_types = set(self._module.type_decls)
        head_is_local = isinstance(impl.head, type_link.TCon) and impl.head.name in local_types
        if impl.trait_name not in local_traits and not head_is_local:
            raise self._type_error("orphan trait implementation", trait_name=impl.trait_name)
        assoc_names: Set[str] = set()
        for assoc_name, assoc_term in impl.assoc_bindings:
            if assoc_name in assoc_names:
                raise self._type_error("duplicate associated type binding", trait_name=impl.trait_name)
            assoc_names.add(assoc_name)
            self._check_duplicate_fields(assoc_term, impl.trait_name)
        self._check_duplicate_fields(impl.head, impl.trait_name)
        for bound in impl.bounds:
            self._check_duplicate_fields(bound.target, impl.trait_name)
        trait = self._traits.get(impl.trait_name)
        if trait is None:
            raise self._type_error("implementation of unknown trait", trait_name=impl.trait_name)
        for supertrait in trait.supertraits:
            candidates: List[Tuple[type_link.TraitImpl, Dict[str, type_link.TypeTerm]]] = []
            for candidate in self._impls.get(supertrait, []):
                bindings: Dict[str, type_link.TypeTerm] = {}
                if _one_way_match(candidate.head, impl.head, bindings):
                    candidates.append((candidate, bindings))
            if not candidates:
                raise self._type_error("missing supertrait implementation", trait_name=impl.trait_name)
            entailed = any(
                self._bounds_entailed(
                    tuple(
                        type_link.TraitConstraint(bound.trait_name, _subst_term(bound.target, bindings))
                        for bound in candidate.bounds
                    ),
                    impl.bounds,
                )
                for candidate, bindings in candidates
            )
            if not entailed:
                raise self._type_error("supertrait bounds not entailed", trait_name=impl.trait_name)

    def _bounds_entailed(
        self,
        required: Tuple[type_link.TraitConstraint, ...],
        available: Tuple[type_link.TraitConstraint, ...],
    ) -> bool:
        saved = self._subst
        try:
            for requirement in required:
                matched = False
                for candidate in available:
                    if candidate.trait_name != requirement.trait_name:
                        continue
                    self._subst = _Substitution()
                    try:
                        self._unify(candidate.target, requirement.target)
                        matched = True
                        break
                    except type_link.TypeCheckError:
                        self._subst = _Substitution()
                if not matched:
                    return False
            return True
        finally:
            self._subst = saved

    # -- Bindings ----------------------------------------------------------

    def _check_bindings(self) -> Tuple[Tuple[str, type_link.Scheme], ...]:
        bindings = self._module.bindings
        binding_map = {binding.name: binding for binding in bindings}
        names = [binding.name for binding in bindings]
        name_set = set(names)
        dependencies: Dict[str, Set[str]] = {}
        for binding in bindings:
            dependencies[binding.name] = _free_bare_names(binding.expr, set()) & name_set
        components = self._strongly_connected(names, dependencies)
        env: Dict[str, type_link.Scheme] = {}
        schemes: Dict[str, type_link.Scheme] = {}
        for component in components:
            binding_component = [binding_map[name] for name in component]
            if len(component) == 1 and component[0] not in dependencies[component[0]]:
                binding = binding_component[0]
                pending: List[type_link.TraitConstraint] = []
                inferred = self._infer(binding.expr, env, pending)
                expansive = not _syntactic_value(binding.expr)
                scheme, _ = self._generalize(inferred, env, pending, expansive)
                env[binding.name] = scheme
                schemes[binding.name] = scheme
                continue
            group_vars: Dict[str, type_link.TVar] = {name: _fresh_var() for name in component}
            group_env = dict(env)
            for name in component:
                group_env[name] = type_link.Scheme((), group_vars[name])
            pending = []
            for binding in binding_component:
                inferred = self._infer(binding.expr, group_env, pending)
                self._unify(group_vars[binding.name], inferred)
            for binding in binding_component:
                inferred = self._subst.resolve(group_vars[binding.name])
                expansive = not _syntactic_value(binding.expr)
                scheme, _ = self._generalize(inferred, env, pending, expansive)
                env[binding.name] = scheme
                schemes[binding.name] = scheme
        return tuple((binding.name, self._normalize_scheme(schemes[binding.name])) for binding in bindings)

    def _strongly_connected(
        self,
        names: List[str],
        dependencies: Dict[str, Set[str]],
    ) -> List[List[str]]:
        index: Dict[str, int] = {}
        lowlink: Dict[str, int] = {}
        on_stack: Dict[str, bool] = {}
        stack: List[str] = []
        components: List[List[str]] = []
        counter = itertools.count()

        def connect(name: str) -> None:
            index[name] = next(counter)
            lowlink[name] = index[name]
            stack.append(name)
            on_stack[name] = True
            for dependency in sorted(dependencies[name]):
                if dependency not in index:
                    connect(dependency)
                    lowlink[name] = min(lowlink[name], lowlink[dependency])
                elif on_stack.get(dependency, False):
                    lowlink[name] = min(lowlink[name], index[dependency])
            if lowlink[name] == index[name]:
                component: List[str] = []
                while True:
                    current = stack.pop()
                    on_stack[current] = False
                    component.append(current)
                    if current == name:
                        break
                components.append(component)

        for name in names:
            if name not in index:
                connect(name)
        return components

    def _env_free(self, env: Dict[str, type_link.Scheme]) -> Set[str]:
        result: Set[str] = set()
        for scheme in env.values():
            result |= _ftv(scheme.body) - set(scheme.quantified)
        return result

    def _generalize(
        self,
        inferred: type_link.TypeTerm,
        env: Dict[str, type_link.Scheme],
        pending: List[type_link.TraitConstraint],
        expansive: bool,
    ) -> Tuple[type_link.Scheme, List[type_link.TraitConstraint]]:
        inferred = self._subst.resolve(inferred)
        if expansive:
            if _ftv(inferred):
                raise self._type_error("expansive expression retains free type variables")
            _, ambient = self._reduce(pending, set())
            return type_link.Scheme((), inferred), ambient
        quantified = _ftv(inferred) - self._env_free(env)
        residual, ambient = self._reduce(pending, quantified)
        retained: List[type_link.TraitConstraint] = []
        for constraint in residual:
            subsumed = any(
                other is not constraint
                and _structurally_equal(other.target, constraint.target)
                and self._is_supertrait(constraint.trait_name, other.trait_name)
                for other in residual
            )
            if not subsumed:
                retained.append(constraint)
        retained.sort(key=lambda item: (item.trait_name, _term_key(item.target)))
        deduped: List[type_link.TraitConstraint] = []
        for constraint in retained:
            if not any(
                previous.trait_name == constraint.trait_name
                and _structurally_equal(previous.target, constraint.target)
                for previous in deduped
            ):
                deduped.append(constraint)
        return type_link.Scheme(tuple(sorted(quantified)), inferred, tuple(deduped)), ambient

    def _reduce(
        self,
        pending: List[type_link.TraitConstraint],
        quantified: Set[str],
    ) -> Tuple[List[type_link.TraitConstraint], List[type_link.TraitConstraint]]:
        residual: List[type_link.TraitConstraint] = []
        ambient: List[type_link.TraitConstraint] = []
        for constraint in pending:
            target = self._normalize_type(constraint.target)
            if isinstance(target, type_link.TVar):
                rewritten = type_link.TraitConstraint(constraint.trait_name, target)
                if target.name in quantified:
                    residual.append(rewritten)
                else:
                    ambient.append(rewritten)
                continue
            self._discharge(constraint.trait_name, target, 0)
        return residual, ambient

    def _discharge(self, trait_name: str, target: type_link.TypeTerm, depth: int) -> None:
        if depth > 32:
            raise self._type_error("constraint discharge exceeded depth", trait_name=trait_name)
        target = self._normalize_type(target)
        if isinstance(target, type_link.TVar):
            return
        matched = self._match_visible(trait_name, target)
        if matched is None:
            raise self._type_error("no matching trait implementation", trait_name=trait_name)
        impl, bindings = matched
        for bound in impl.bounds:
            self._discharge(bound.trait_name, _subst_term(bound.target, bindings), depth + 1)

    def _normalize_scheme(self, scheme: type_link.Scheme) -> type_link.Scheme:
        mapping = {name: type_link.TVar(f"a{index}") for index, name in enumerate(scheme.quantified)}
        body = _subst_term(scheme.body, mapping)
        constraints = [
            type_link.TraitConstraint(constraint.trait_name, _subst_term(constraint.target, mapping))
            for constraint in scheme.constraints
        ]
        constraints.sort(key=lambda item: (item.trait_name, _term_key(item.target)))
        return type_link.Scheme(
            tuple(f"a{index}" for index in range(len(scheme.quantified))),
            body,
            tuple(constraints),
        )

    # -- Inference ---------------------------------------------------------

    def _infer(
        self,
        expr: type_link.Expr,
        env: Dict[str, type_link.Scheme],
        pending: List[type_link.TraitConstraint],
    ) -> type_link.TypeTerm:
        if isinstance(expr, type_link.Var):
            return self._lookup(expr.name, env, pending)
        if isinstance(expr, type_link.Lit):
            return type_link.TCon(expr.kind)
        if isinstance(expr, type_link.Lam):
            parameter = _fresh_var()
            inner = dict(env)
            inner[expr.param] = type_link.Scheme((), parameter)
            body = self._infer(expr.body, inner, pending)
            return type_link.TFun(parameter, body)
        if isinstance(expr, type_link.App):
            function = self._infer(expr.func, env, pending)
            argument = self._infer(expr.arg, env, pending)
            result = _fresh_var()
            self._unify(function, type_link.TFun(argument, result))
            return result
        if isinstance(expr, type_link.Let):
            let_pending: List[type_link.TraitConstraint] = []
            value = self._infer(expr.value, env, let_pending)
            scheme, ambient = self._generalize(value, env, let_pending, not _syntactic_value(expr.value))
            pending.extend(ambient)
            inner = dict(env)
            inner[expr.name] = scheme
            return self._infer(expr.body, inner, pending)
        if isinstance(expr, type_link.Record):
            seen: Set[str] = set()
            fields: List[Tuple[str, type_link.TypeTerm]] = []
            for field_name, field_expr in expr.fields:
                if field_name in seen:
                    raise self._type_error("duplicate record fields")
                seen.add(field_name)
                fields.append((field_name, self._infer(field_expr, env, pending)))
            fields.sort(key=lambda pair: pair[0])
            return type_link.TRecord(tuple(fields))
        if isinstance(expr, type_link.FieldAccess):
            target = self._normalize_type(self._infer(expr.target, env, pending))
            if isinstance(target, type_link.TRecord):
                for field_name, field_type in target.fields:
                    if field_name == expr.field_name:
                        return field_type
                raise self._type_error("missing record field")
            if isinstance(target, type_link.TVar):
                field_type = _fresh_var()
                self._subst.bind(target.name, type_link.TRecord(((expr.field_name, field_type),)))
                return field_type
            raise self._type_error("field access on non-record type")
        return self._infer_trait_call(cast(type_link.TraitMethodCall, expr), env, pending)

    def _infer_trait_call(
        self,
        expr: type_link.TraitMethodCall,
        env: Dict[str, type_link.Scheme],
        pending: List[type_link.TraitConstraint],
    ) -> type_link.TypeTerm:
        trait = self._traits.get(expr.trait_name)
        if trait is None:
            raise self._type_error("unknown trait", trait_name=expr.trait_name)
        method = None
        for candidate in trait.methods:
            if candidate.name == expr.method_name:
                method = candidate
                break
        if method is None:
            raise self._type_error("unknown trait method", trait_name=expr.trait_name)
        receiver = self._infer(expr.receiver, env, pending)
        mapping: Dict[str, type_link.TypeTerm] = {trait.type_param: receiver}
        parameters = [self._method_term(term, mapping, trait.type_param) for term in method.params]
        result = self._method_term(method.ret, mapping, trait.type_param)
        arguments = [self._infer(arg, env, pending) for arg in expr.args]
        for parameter, argument in zip(parameters, arguments):
            self._unify(parameter, argument)
        pending.append(type_link.TraitConstraint(trait.name, receiver))
        return result

    def _method_term(
        self,
        term: type_link.TypeTerm,
        mapping: Dict[str, type_link.TypeTerm],
        type_param: str,
    ) -> type_link.TypeTerm:
        if isinstance(term, type_link.TVar):
            if term.name == type_param:
                return mapping[type_param]
            if term.name not in mapping:
                mapping[term.name] = _fresh_var()
            return mapping[term.name]
        if isinstance(term, type_link.TCon):
            return type_link.TCon(
                term.name,
                tuple(self._method_term(arg, mapping, type_param) for arg in term.args),
            )
        if isinstance(term, type_link.TFun):
            return type_link.TFun(
                self._method_term(term.param, mapping, type_param),
                self._method_term(term.ret, mapping, type_param),
            )
        if isinstance(term, type_link.TRecord):
            return type_link.TRecord(
                tuple((name, self._method_term(field, mapping, type_param)) for name, field in term.fields)
            )
        projection = cast(type_link.TProj, term)
        return type_link.TProj(
            self._method_term(projection.target, mapping, type_param),
            projection.trait_name,
            projection.assoc_name,
        )

    def _lookup(
        self,
        name: str,
        env: Dict[str, type_link.Scheme],
        pending: List[type_link.TraitConstraint],
    ) -> type_link.TypeTerm:
        if name in env:
            return self._instantiate(env[name], pending)
        if "." in name:
            module_id, _, binding_name = name.partition(".")
            if module_id in self._module.imports:
                scheme = self._states[module_id].certificate.binding(binding_name)
                if scheme is not None:
                    return self._instantiate(scheme, pending)
            raise self._type_error("unknown qualified binding", binding_name=name)
        for imported in self._module.imports:
            scheme = self._states[imported].certificate.binding(name)
            if scheme is not None:
                return self._instantiate(scheme, pending)
        raise self._type_error("unknown binding", binding_name=name)

    def _instantiate(
        self,
        scheme: type_link.Scheme,
        pending: List[type_link.TraitConstraint],
    ) -> type_link.TypeTerm:
        mapping = {name: _fresh_var() for name in scheme.quantified}
        body = self._subst.resolve(_subst_term(scheme.body, mapping))
        for constraint in scheme.constraints:
            pending.append(
                type_link.TraitConstraint(
                    constraint.trait_name,
                    self._subst.resolve(_subst_term(constraint.target, mapping)),
                )
            )
        return body

    # -- Certification -----------------------------------------------------

    def check(self) -> _Certificate:
        self._check_declarations()
        bindings = self._check_bindings()
        impls = frozenset((impl.trait_name, _alpha_term(impl.head)) for impl in self._module.impls)
        context: Set[Any] = set()
        for module_id in self._closure:
            definition = self._states[module_id].definition
            for trait in definition.traits:
                context.add(("trait", trait))
            for impl in definition.impls:
                context.add(("impl", impl.trait_name, _alpha_term(impl.head)))
        return _Certificate(
            bindings,
            tuple(sorted(set(self._module.type_decls))),
            tuple(sorted(self._module.traits, key=lambda trait: trait.name)),
            impls,
            frozenset(context),
        )


@singleton
class TypeLinkerImpl(type_link.TypeLinker, InTier[SystemTier]):
    tier = "system"

    def __init__(self) -> None:
        self._modules: Dict[str, _ModuleState] = {}

    @override
    @operation
    def register_module(self, module: type_link.ModuleDef) -> None:
        if module.module_id in self._modules:
            raise type_link.DuplicateModuleError("duplicate module", module.module_id)
        if module.module_id in module.imports:
            raise type_link.ModuleDependencyCycleError(
                "module imports itself",
                (module.module_id, module.module_id),
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise type_link.MissingImportError("missing import", module.module_id, imported)
        self._modules[module.module_id] = _ModuleState(module)

    @override
    @operation
    def update_module(self, module: type_link.ModuleDef) -> None:
        if module.module_id not in self._modules:
            raise type_link.UnknownModuleError("unknown module", module.module_id)
        for imported in module.imports:
            if imported not in self._modules:
                raise type_link.MissingImportError("missing import", module.module_id, imported)
        staged = {module_id: state.definition for module_id, state in self._modules.items()}
        staged[module.module_id] = module
        cycle = _find_cycle(staged)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError("module dependency cycle", cycle)
        self._modules[module.module_id].definition = module
        self._modules[module.module_id].checked = False
        self._invalidate_dependents(module.module_id)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        if module_id not in self._modules:
            raise type_link.UnknownModuleError("unknown module", module_id)
        for state in self._modules.values():
            if module_id in state.definition.imports:
                raise type_link.MissingImportError(
                    "module remains imported",
                    state.definition.module_id,
                    module_id,
                )
        del self._modules[module_id]

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link.WorkspaceReport:
        staged = {module_id: state.clone() for module_id, state in self._modules.items()}
        upsert_ids = [module.module_id for module in upserts]
        removed = set(removals)
        for module_id in removals:
            if module_id not in staged:
                raise type_link.UnknownModuleError("unknown module", module_id)
        final_ids = (set(staged) - removed) | set(upsert_ids)
        for module_id in removals:
            if module_id in final_ids:
                continue
            for state in staged.values():
                if state.definition.module_id in final_ids and module_id in state.definition.imports:
                    raise type_link.MissingImportError(
                        "module remains imported",
                        state.definition.module_id,
                        module_id,
                    )
        for module_id in removals:
            del staged[module_id]
        for module in upserts:
            if module.module_id in removed:
                staged[module.module_id] = _ModuleState(module)
            elif module.module_id in staged:
                staged[module.module_id].definition = module
                staged[module.module_id].checked = False
            else:
                staged[module.module_id] = _ModuleState(module)
        for module_id in upsert_ids:
            self._invalidate_dependents_in(staged, module_id)
        for state in staged.values():
            for imported in state.definition.imports:
                if imported not in staged:
                    raise type_link.MissingImportError(
                        "missing import",
                        state.definition.module_id,
                        imported,
                    )
        definitions = {module_id: state.definition for module_id, state in staged.items()}
        cycle = _find_cycle(definitions)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError("module dependency cycle", cycle)
        report = self._run_check(staged)
        self._modules = staged
        return report

    @override
    @operation
    def check_workspace(self) -> type_link.WorkspaceReport:
        staged = {module_id: state.clone() for module_id, state in self._modules.items()}
        report = self._run_check(staged)
        self._modules = staged
        return report

    def _run_check(self, states: Dict[str, _ModuleState]) -> type_link.WorkspaceReport:
        order = _dependency_order(states)
        checked: List[str] = []
        checked_set: Set[str] = set()
        skipped: Set[str] = set()
        for module_id in order:
            state = states[module_id]
            if state.checked:
                continue
            if module_id in skipped:
                state.checked = True
                continue
            prior = state.certificate
            prior_count = state.recheck_count
            certificate = _ModuleChecker(state.definition, states).check()
            state.certificate = certificate
            state.checked = True
            state.recheck_count = prior_count + 1
            checked.append(module_id)
            checked_set.add(module_id)
            if prior_count > 0 and prior.signature() == certificate.signature():
                for dependent in self._dependents_in(states, module_id):
                    dependent_state = states[dependent]
                    if not dependent_state.checked and dependent_state.recheck_count > 0:
                        skipped.add(dependent)
        skipped_modules = [
            module_id
            for module_id in order
            if states[module_id].checked and module_id not in checked_set
        ]
        total = sum(
            len(state.definition.bindings) for state in states.values() if state.checked
        )
        return type_link.WorkspaceReport(tuple(checked), tuple(skipped_modules), total)

    def _dependents_in(self, states: Dict[str, _ModuleState], module_id: str) -> Set[str]:
        dependents: Set[str] = set()
        frontier = [module_id]
        while frontier:
            current = frontier.pop(0)
            for candidate, state in states.items():
                if current in state.definition.imports and candidate not in dependents:
                    dependents.add(candidate)
                    frontier.append(candidate)
        return dependents

    def _invalidate_dependents(self, module_id: str) -> None:
        self._invalidate_dependents_in(self._modules, module_id)

    def _invalidate_dependents_in(self, states: Dict[str, _ModuleState], module_id: str) -> None:
        for dependent in self._dependents_in(states, module_id):
            states[dependent].checked = False

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link.Scheme:
        state = self._modules.get(module_id)
        if state is None:
            raise type_link.UnknownModuleError("unknown module", module_id)
        if not state.checked:
            raise type_link.TypeCheckError("module is not checked", module_id, binding_name)
        scheme = state.certificate.binding(binding_name)
        if scheme is None:
            raise type_link.TypeCheckError("unknown binding", module_id, binding_name)
        return scheme

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link.TypeTerm,
    ) -> type_link.TraitImpl:
        state = self._modules.get(module_id)
        if state is None:
            raise type_link.UnknownModuleError("unknown module", module_id)
        checker = _ModuleChecker(state.definition, self._modules)
        visible_trait = checker._traits.get(trait_name)
        if visible_trait is None:
            raise type_link.TypeCheckError("trait is not visible", module_id, trait_name=trait_name)
        matches = [
            impl
            for impl in checker._impls.get(trait_name, [])
            if checker._heads_unifiable(impl.head, target_type)
        ]
        if len(matches) != 1:
            raise type_link.TypeCheckError("no unique trait implementation", module_id, trait_name=trait_name)
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        return sorted(self._modules)

    @override
    @operation
    def get_module(self, module_id: str) -> type_link.ModuleDef:
        return self._modules[module_id].definition

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        state = self._modules.get(module_id)
        return state is not None and state.checked

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        state = self._modules.get(module_id)
        if state is None:
            return 0
        return state.recheck_count

    @override
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        state = self._modules.get(module_id)
        if state is None or state.recheck_count == 0:
            return None
        return repr(state.certificate)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T19:01:58Z
# LAST_CHANGED: 2026-11-22T19:01:58Z
# CHANGES:
# - [2026-11-22T19:01:58Z] [kind:behavior] [Lines: NEW] Delta: Updated +67 (_fresh_var, _ftv, _subst_term, _term_key)
# COVERAGE_AUDIT: 2026-11-22T19:01:58Z
# QA_AUDIT: 2026-11-22T19:01:58Z
# TEST_REQ_AUDIT: 2026-11-22T19:01:58Z
# --- END AUTOFAB METADATA ---

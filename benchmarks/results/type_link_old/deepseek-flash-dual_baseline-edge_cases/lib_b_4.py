# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261121_051614_deepseek-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-21T05:16:14.444056+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_baseline
# Harness: dsh
# Run Index: 4
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 713,067
#   Cached Inbound Tokens:   68,874,112
#   Outbound Tokens:         549,091
#   Total Tokens:            70,136,270
#   Financial Cost ($USD):   $0.6430
#   Wall Clock Duration:     2507.36s
#   Step Latencies (s):      [103.8, 793.4, 116.1, 924.9, 93.2, 84.8, 197.6, 84.5, 63.2, 164.3, 267.2, 224.5, 209.2, 113.0, 118.3, 23.3, 138.2, 42.0, 42.6, 81.2, 166.7, 170.1, 23.3, 22.6]
#   Role Execution Rounds:   cross_qa_a: 3, cross_qa_b: 3, dual_baseline_a: 4, dual_baseline_b: 4, dual_spec_qa_a: 4, dual_spec_qa_b: 4, edge_cases: 2 (Total: 24)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       190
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
        kind: Built-in scalar type constructor name.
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
        total_bindings: Total number of exported bindings across all checked modules.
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
# LAST_CLEANED: 2026-11-21T05:54:39Z
# LAST_CHANGED: 2026-11-21T05:54:39Z
# CHANGES:
# - [2026-11-21T05:54:39Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T05:54:39Z
# QA_AUDIT: 2026-11-21T05:54:39Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Concrete incremental Hindley-Milner type checker, coherence verifier, and module linker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Dict, List, Optional, Sequence, Set, Tuple

from support.lib.framework import operation, override
from support.lib.lifecycle import singleton
from . import type_link_old

_MAX_BOUND_DEPTH = 32


def _is_value(expr: type_link_old.Expr) -> bool:
    """Return whether an expression is a syntactic value for the value restriction."""
    return isinstance(expr, (type_link_old.Var, type_link_old.Lam, type_link_old.Lit))


def _fresh(counter: List[int]) -> str:
    """Allocate a globally unique type variable name for one checking pass."""
    counter[0] += 1
    return f"${counter[0]}"


def _ftv(term: type_link_old.TypeTerm) -> Set[str]:
    """Collect the free type variables of a type term."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        result: Set[str] = set()
        for arg in term.args:
            result |= _ftv(arg)
        return result
    if isinstance(term, type_link_old.TFun):
        return _ftv(term.param) | _ftv(term.ret)
    if isinstance(term, type_link_old.TRecord):
        result = set()
        for _, field in term.fields:
            result |= _ftv(field)
        return result
    if isinstance(term, type_link_old.TProj):
        return _ftv(term.target)
    raise AssertionError("unknown type term")


def _apply(subst: Dict[str, type_link_old.TypeTerm], term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Distribute a type variable substitution homomorphically over a term."""
    if isinstance(term, type_link_old.TVar):
        name = term.name
        seen: Set[str] = set()
        while name in subst and name not in seen:
            seen.add(name)
            target = subst[name]
            if isinstance(target, type_link_old.TVar):
                name = target.name
            else:
                return _apply(subst, target)
        return type_link_old.TVar(name)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_apply(subst, arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_apply(subst, term.param), _apply(subst, term.ret))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(tuple((name, _apply(subst, field)) for name, field in term.fields))
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _apply(subst, term.target), term.trait_name, term.assoc_name
        )
    raise AssertionError("unknown type term")


def _canonical_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Sort record fields recursively to obtain a canonical term representation."""
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_canonical_term(arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_canonical_term(term.param), _canonical_term(term.ret))
    if isinstance(term, type_link_old.TRecord):
        fields = tuple(
            (name, _canonical_term(field)) for name, field in term.fields
        )
        return type_link_old.TRecord(tuple(sorted(fields, key=lambda pair: pair[0])))
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _canonical_term(term.target), term.trait_name, term.assoc_name
        )
    return term


def _has_duplicate_record(term: type_link_old.TypeTerm) -> bool:
    """Return whether a term contains a record with duplicate field names."""
    if isinstance(term, type_link_old.TCon):
        return any(_has_duplicate_record(arg) for arg in term.args)
    if isinstance(term, type_link_old.TFun):
        return _has_duplicate_record(term.param) or _has_duplicate_record(term.ret)
    if isinstance(term, type_link_old.TRecord):
        names = [name for name, _ in term.fields]
        if len(names) != len(set(names)):
            return True
        return any(_has_duplicate_record(field) for _, field in term.fields)
    if isinstance(term, type_link_old.TProj):
        return _has_duplicate_record(term.target)
    return False


def _freshen(term: type_link_old.TypeTerm, counter: List[int]) -> type_link_old.TypeTerm:
    """Replace every type variable in a term with a fresh unification variable."""
    mapping: Dict[str, type_link_old.TypeTerm] = {}

    def walk(subject: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        if isinstance(subject, type_link_old.TVar):
            if subject.name not in mapping:
                mapping[subject.name] = type_link_old.TVar(_fresh(counter))
            return mapping[subject.name]
        if isinstance(subject, type_link_old.TCon):
            return type_link_old.TCon(
                subject.name, tuple(walk(arg) for arg in subject.args)
            )
        if isinstance(subject, type_link_old.TFun):
            return type_link_old.TFun(walk(subject.param), walk(subject.ret))
        if isinstance(subject, type_link_old.TRecord):
            return type_link_old.TRecord(
                tuple((name, walk(field)) for name, field in subject.fields)
            )
        if isinstance(subject, type_link_old.TProj):
            return type_link_old.TProj(
                walk(subject.target), subject.trait_name, subject.assoc_name
            )
        raise AssertionError("unknown type term")

    return walk(term)


def _instantiate(
    scheme: type_link_old.Scheme,
    counter: List[int],
) -> type_link_old.TypeTerm:
    """Instantiate the quantified variables of a scheme with fresh variables."""
    mapping: Dict[str, type_link_old.TypeTerm] = {
        name: type_link_old.TVar(_fresh(counter)) for name in scheme.quantified
    }
    return _apply(mapping, scheme.body)


def _rename_canonically(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    """Rename quantified variables in first-appearance order to t0, t1, ..."""
    canonical_body = _canonical_term(scheme.body)
    canonical_constraints = [
        type_link_old.TraitConstraint(constraint.trait_name, _canonical_term(constraint.target))
        for constraint in scheme.constraints
    ]
    mapping: Dict[str, type_link_old.TypeTerm] = {}

    def walk(term: type_link_old.TypeTerm) -> None:
        if isinstance(term, type_link_old.TVar):
            if term.name in scheme.quantified and term.name not in mapping:
                mapping[term.name] = type_link_old.TVar(f"t{len(mapping)}")
            return
        if isinstance(term, type_link_old.TCon):
            for arg in term.args:
                walk(arg)
            return
        if isinstance(term, type_link_old.TFun):
            walk(term.param)
            walk(term.ret)
            return
        if isinstance(term, type_link_old.TRecord):
            for _, field in term.fields:
                walk(field)
            return
        assert isinstance(term, type_link_old.TProj)
        walk(term.target)

    walk(canonical_body)
    for constraint in canonical_constraints:
        walk(constraint.target)
    body = _apply(mapping, canonical_body)
    constraints = [
        type_link_old.TraitConstraint(
            constraint.trait_name, _apply(mapping, constraint.target)
        )
        for constraint in canonical_constraints
    ]
    unique: Dict[Tuple[str, type_link_old.TypeTerm], type_link_old.TraitConstraint] = {}
    for constraint in constraints:
        unique[(constraint.trait_name, constraint.target)] = constraint
    ordered = tuple(
        unique[key] for key in sorted(unique, key=lambda pair: (pair[0], repr(pair[1])))
    )
    return type_link_old.Scheme(
        tuple(f"t{index}" for index in range(len(mapping))), body, ordered
    )


def _canonical_trait(trait: type_link_old.TraitDef) -> type_link_old.TraitDef:
    """Canonicalize a trait definition for stable digest comparison."""
    methods = tuple(
        type_link_old.MethodSig(
            method.name,
            tuple(_canonical_term(param) for param in method.params),
            _canonical_term(method.ret),
        )
        for method in sorted(trait.methods, key=lambda member: member.name)
    )
    return type_link_old.TraitDef(
        trait.name,
        trait.type_param,
        tuple(sorted(trait.supertraits)),
        methods,
        tuple(sorted(trait.assoc_types)),
    )


def _module_digest(
    module: type_link_old.ModuleDef,
    schemes: Dict[str, type_link_old.Scheme],
) -> Tuple[object, ...]:
    """Build the canonical exported signature digest of a module."""
    exports = tuple(
        sorted(
            ((name, _rename_canonically(scheme)) for name, scheme in schemes.items()),
            key=lambda pair: pair[0],
        )
    )
    traits = tuple(
        sorted(
            (_canonical_trait(trait) for trait in module.traits),
            key=lambda trait: trait.name,
        )
    )
    impls = tuple(
        sorted(
            (
                (impl.trait_name, _canonical_term(impl.head))
                for impl in module.impls
            ),
            key=lambda pair: (pair[0], repr(pair[1])),
        )
    )
    return (exports, tuple(sorted(module.type_decls)), traits, impls)


def _unify_opt(
    subst: Dict[str, type_link_old.TypeTerm],
    left: type_link_old.TypeTerm,
    right: type_link_old.TypeTerm,
) -> bool:
    """Attempt structural unification, returning whether it succeeded."""
    first = _apply(subst, left)
    second = _apply(subst, right)
    if first == second:
        return True
    if isinstance(second, type_link_old.TVar) and not isinstance(first, type_link_old.TVar):
        first, second = second, first
    if isinstance(first, type_link_old.TVar):
        if first.name in _ftv(second):
            return False
        subst[first.name] = second
        return True
    if isinstance(first, type_link_old.TCon) and isinstance(second, type_link_old.TCon):
        if first.name != second.name or len(first.args) != len(second.args):
            return False
        return all(
            _unify_opt(subst, left_arg, right_arg)
            for left_arg, right_arg in zip(first.args, second.args)
        )
    if isinstance(first, type_link_old.TFun) and isinstance(second, type_link_old.TFun):
        return _unify_opt(subst, first.param, second.param) and _unify_opt(
            subst, first.ret, second.ret
        )
    if isinstance(first, type_link_old.TRecord) and isinstance(second, type_link_old.TRecord):
        first_fields = dict(first.fields)
        second_fields = dict(second.fields)
        if first_fields.keys() != second_fields.keys():
            return False
        return all(
            _unify_opt(subst, first_fields[name], second_fields[name])
            for name in first_fields
        )
    if isinstance(first, type_link_old.TProj) and isinstance(second, type_link_old.TProj):
        if (
            first.trait_name != second.trait_name
            or first.assoc_name != second.assoc_name
        ):
            return False
        return _unify_opt(subst, first.target, second.target)
    return False


def _import_closure(
    modules: Dict[str, type_link_old.ModuleDef],
    module_id: str,
) -> List[str]:
    """Collect the module identifier and its transitive import closure."""
    ordered: List[str] = []
    visited: Set[str] = set()
    pending = [module_id]
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        ordered.append(current)
        pending.extend(reversed(modules[current].imports))
    ordered.sort()
    return ordered


def _collect_traits(
    modules: Dict[str, type_link_old.ModuleDef],
    module_id: str,
    transitive: bool = False,
) -> Dict[str, type_link_old.TraitDef]:
    """Collect trait definitions visible to a module from itself and its imports."""
    module = modules[module_id]
    traits: Dict[str, type_link_old.TraitDef] = {}
    if transitive:
        sources = _import_closure(modules, module_id)
    else:
        sources = [module_id]
        sources.extend(module.imports)
    for source in sources:
        for trait in modules[source].traits:
            if trait.name not in traits:
                traits[trait.name] = trait
    return traits


def _collect_impls(
    modules: Dict[str, type_link_old.ModuleDef],
    module_id: str,
) -> List[type_link_old.TraitImpl]:
    """Collect trait implementations across a module's transitive import closure."""
    impls: List[type_link_old.TraitImpl] = []
    for source in _import_closure(modules, module_id):
        impls.extend(modules[source].impls)
    return impls


def _supertrait_names(
    trait_name: str,
    traits: Dict[str, type_link_old.TraitDef],
) -> Set[str]:
    """Collect the transitive supertrait names of a trait."""
    result: Set[str] = set()
    pending = [trait_name]
    while pending:
        current = pending.pop()
        trait = traits.get(current)
        if trait is None:
            continue
        for name in trait.supertraits:
            if name not in result:
                result.add(name)
                pending.append(name)
    return result


def _validate_trait_def(
    trait: type_link_old.TraitDef,
    module_id: str,
) -> None:
    """Validate trait declaration member uniqueness and record field integrity."""
    method_names = [method.name for method in trait.methods]
    if len(method_names) != len(set(method_names)):
        raise type_link_old.TraitCoherenceError(
            "duplicate trait method name", module_id, trait.name
        )
    if len(trait.assoc_types) != len(set(trait.assoc_types)):
        raise type_link_old.TraitCoherenceError(
            "duplicate associated type name", module_id, trait.name
        )
    for method in trait.methods:
        for param in method.params:
            if _has_duplicate_record(param):
                raise type_link_old.TraitCoherenceError(
                    "duplicate record field in method signature", module_id, trait.name
                )
        if _has_duplicate_record(method.ret):
            raise type_link_old.TraitCoherenceError(
                "duplicate record field in method signature", module_id, trait.name
            )


def _validate_supertrait_cycles(
    traits: Dict[str, type_link_old.TraitDef],
    module_id: str,
) -> None:
    """Reject a supertrait hierarchy that contains a directed cycle."""
    visiting: Set[str] = set()
    finished: Set[str] = set()

    def visit(name: str) -> None:
        if name in finished:
            return
        if name in visiting:
            raise type_link_old.TraitCoherenceError(
                "supertrait cycle", module_id, name
            )
        ongoing = traits.get(name)
        if ongoing is None:
            return
        visiting.add(name)
        for parent in ongoing.supertraits:
            visit(parent)
        visiting.discard(name)
        finished.add(name)

    for name in sorted(traits):
        visit(name)


def _entails(
    constraints: Sequence[type_link_old.TraitConstraint],
    trait_name: str,
    target: type_link_old.TypeTerm,
    traits: Dict[str, type_link_old.TraitDef],
) -> bool:
    """Return whether trait bounds entail a required trait on a target."""
    for constraint in constraints:
        if constraint.target != target:
            continue
        if constraint.trait_name == trait_name:
            return True
        if trait_name in _supertrait_names(constraint.trait_name, traits):
            return True
    return False


def _visible_impl_entails(
    impls: Sequence[type_link_old.TraitImpl],
    trait_name: str,
    target: type_link_old.TypeTerm,
) -> bool:
    """Return whether a visible implementation satisfies a required trait on a target."""
    for impl in impls:
        if impl.trait_name != trait_name:
            continue
        counter = [0]
        fresh_head = _freshen(impl.head, counter)
        if _unify_opt({}, fresh_head, target):
            return True
    return False


def _validate_impl(
    module: type_link_old.ModuleDef,
    impl: type_link_old.TraitImpl,
    traits: Dict[str, type_link_old.TraitDef],
    module_id: str,
    visible_impls: Sequence[type_link_old.TraitImpl],
) -> None:
    """Validate orphan legality, associated bindings, and bounded entailment of an impl."""
    local_traits = {trait.name for trait in module.traits}
    local_types = set(module.type_decls)
    head_is_local = isinstance(impl.head, type_link_old.TCon) and impl.head.name in local_types
    if impl.trait_name not in local_traits and not head_is_local:
        raise type_link_old.TraitCoherenceError(
            "orphan trait implementation", module_id, impl.trait_name
        )
    declared = traits.get(impl.trait_name)
    assoc_names = [name for name, _ in impl.assoc_bindings]
    if len(assoc_names) != len(set(assoc_names)):
        raise type_link_old.TraitCoherenceError(
            "duplicate associated type binding", module_id, impl.trait_name
        )
    if declared is not None:
        for name in assoc_names:
            if name not in declared.assoc_types:
                raise type_link_old.TraitCoherenceError(
                    "undeclared associated type binding", module_id, impl.trait_name
                )
    for index, bound in enumerate(impl.bounds):
        if bound.trait_name not in traits:
            continue
        others = impl.bounds[:index] + impl.bounds[index + 1 :]
        for parent in _supertrait_names(bound.trait_name, traits):
            if _entails(others, parent, bound.target, traits):
                continue
            if _visible_impl_entails(visible_impls, parent, bound.target):
                continue
            raise type_link_old.TraitCoherenceError(
                "supertrait entailment failure", module_id, bound.trait_name
            )


def _validate_coherence(
    modules: Dict[str, type_link_old.ModuleDef],
    module_id: str,
) -> None:
    """Validate coherence invariants over a module's visible closure."""
    module = modules[module_id]
    traits = _collect_traits(modules, module_id)
    for trait in traits.values():
        _validate_trait_def(trait, module_id)
    _validate_supertrait_cycles(traits, module_id)
    impls = _collect_impls(modules, module_id)
    for impl in module.impls:
        _validate_impl(module, impl, traits, module_id, impls)
    for impl in impls:
        if _has_duplicate_record(impl.head):
            raise type_link_old.TraitCoherenceError(
                "duplicate record field in impl head", module_id, impl.trait_name
            )
        for bound in impl.bounds:
            if _has_duplicate_record(bound.target):
                raise type_link_old.TraitCoherenceError(
                    "duplicate record field in impl bound", module_id, impl.trait_name
                )
        for _, binding in impl.assoc_bindings:
            if _has_duplicate_record(binding):
                raise type_link_old.TraitCoherenceError(
                    "duplicate record field in associated type", module_id, impl.trait_name
                )
    for index, first in enumerate(impls):
        for second in impls[index + 1 :]:
            if first.trait_name != second.trait_name:
                continue
            counter = [0]
            left = _freshen(first.head, counter)
            right = _freshen(second.head, counter)
            if _unify_opt({}, left, right):
                raise type_link_old.TraitCoherenceError(
                    "overlapping trait implementations", module_id, first.trait_name
                )


def _matching_impls(
    modules: Dict[str, type_link_old.ModuleDef],
    module_id: str,
    trait_name: str,
    target: type_link_old.TypeTerm,
) -> Optional[List[type_link_old.TraitImpl]]:
    """Return visible implementations whose fresh heads unify with a target."""
    traits = _collect_traits(modules, module_id, transitive=True)
    if trait_name not in traits:
        return None
    matches: List[type_link_old.TraitImpl] = []
    for impl in _collect_impls(modules, module_id):
        if impl.trait_name != trait_name:
            continue
        counter = [0]
        fresh_head = _freshen(impl.head, counter)
        if _unify_opt({}, fresh_head, target):
            matches.append(impl)
    return matches


def _resolve_unique(
    modules: Dict[str, type_link_old.ModuleDef],
    module_id: str,
    trait_name: str,
    target: type_link_old.TypeTerm,
) -> type_link_old.TraitImpl:
    """Resolve the unique visible implementation whose head unifies with a target."""
    matches = _matching_impls(modules, module_id, trait_name, target)
    if matches is None or len(matches) != 1:
        raise type_link_old.TraitCoherenceError(
            "trait implementation is not unique", module_id, trait_name
        )
    return matches[0]


def _reduce_projection(
    modules: Dict[str, type_link_old.ModuleDef],
    module_id: str,
    term: type_link_old.TypeTerm,
    seen: Set[type_link_old.TypeTerm],
    depth: int,
) -> type_link_old.TypeTerm:
    """Reduce associated type projections through visible trait implementations."""
    if not isinstance(term, type_link_old.TProj):
        return term
    if depth > _MAX_BOUND_DEPTH:
        raise type_link_old.TraitCoherenceError(
            "projection reduction depth exceeded", module_id, term.trait_name
        )
    target = _reduce_projection(modules, module_id, term.target, seen, depth + 1)
    key: type_link_old.TypeTerm = type_link_old.TProj(
        target, term.trait_name, term.assoc_name
    )
    if key in seen:
        raise type_link_old.TraitCoherenceError(
            "projection reduction cycle", module_id, term.trait_name
        )
    impl = _resolve_unique(modules, module_id, term.trait_name, target)
    bindings = dict(impl.assoc_bindings)
    if term.assoc_name not in bindings:
        raise type_link_old.TraitCoherenceError(
            "associated type is not bound", module_id, term.trait_name
        )
    counter = [0]
    fresh_head = _freshen(impl.head, counter)
    subst: Dict[str, type_link_old.TypeTerm] = {}
    _unify_opt(subst, fresh_head, target)
    reduced = _apply(subst, bindings[term.assoc_name])
    return _reduce_projection(
        modules, module_id, reduced, seen | {key}, depth + 1
    )


def _topological_order(
    modules: Dict[str, type_link_old.ModuleDef],
) -> List[str]:
    """Order modules dependency-first with deterministic alphabetical tie-breaking."""
    ordered: List[str] = []
    visited: Set[str] = set()

    def visit(module_id: str) -> None:
        if module_id in visited:
            return
        visited.add(module_id)
        for import_id in modules[module_id].imports:
            visit(import_id)
        ordered.append(module_id)

    for module_id in sorted(modules):
        visit(module_id)
    return ordered


def _find_cycle(
    modules: Dict[str, type_link_old.ModuleDef],
) -> Optional[Tuple[str, ...]]:
    """Return an ordered import cycle if the module graph contains one."""
    state: Dict[str, int] = {}
    stack: List[str] = []

    def visit(module_id: str) -> Optional[Tuple[str, ...]]:
        state[module_id] = 1
        stack.append(module_id)
        for import_id in modules[module_id].imports:
            if state.get(import_id, 0) == 1:
                start = stack.index(import_id)
                return tuple(stack[start:]) + (import_id,)
            if state.get(import_id, 0) == 0:
                found = visit(import_id)
                if found is not None:
                    return found
        stack.pop()
        state[module_id] = 2
        return None

    for module_id in sorted(modules):
        if state.get(module_id, 0) == 0:
            found = visit(module_id)
            if found is not None:
                return found
    return None


def _dep_state(
    module: type_link_old.ModuleDef,
    digests: Dict[str, Tuple[object, ...]],
) -> Tuple[Tuple[str, Tuple[object, ...]], ...]:
    """Capture the certified digests of a module's direct imports."""
    return tuple(sorted((import_id, digests[import_id]) for import_id in module.imports))


def _impl_closure(
    modules: Dict[str, type_link_old.ModuleDef],
    module_id: str,
) -> Set[Tuple[str, type_link_old.TypeTerm]]:
    """Capture the visible trait implementation closure of a module."""
    return {
        (impl.trait_name, _canonical_term(impl.head))
        for impl in _collect_impls(modules, module_id)
    }


@dataclass
class _Workspace:
    """Mutable staging container for the registered workspace state."""

    modules: Dict[str, type_link_old.ModuleDef]
    checked: Dict[str, bool]
    recheck: Dict[str, int]
    snapshots: Dict[str, Dict[str, type_link_old.Scheme]]
    digests: Dict[str, Tuple[object, ...]]
    fingerprints: Dict[str, type_link_old.ModuleDef]
    dep_states: Dict[str, Tuple[Tuple[str, Tuple[object, ...]], ...]]
    impl_closures: Dict[str, Set[Tuple[str, type_link_old.TypeTerm]]]
    forced: Set[str]

    def clone(self) -> "_Workspace":
        """Copy the workspace so failures cannot leak a partial mutation."""
        return _Workspace(
            dict(self.modules),
            dict(self.checked),
            dict(self.recheck),
            {module_id: dict(schemes) for module_id, schemes in self.snapshots.items()},
            dict(self.digests),
            dict(self.fingerprints),
            dict(self.dep_states),
            {module_id: set(impls) for module_id, impls in self.impl_closures.items()},
            set(self.forced),
        )


class _Inference:
    """Per-module Hindley-Milner inference state and environment resolution."""

    def __init__(
        self,
        modules: Dict[str, type_link_old.ModuleDef],
        snapshots: Dict[str, Dict[str, type_link_old.Scheme]],
        module_id: str,
    ) -> None:
        self.modules = modules
        self.module_id = module_id
        self.module = modules[module_id]
        self.imported: Dict[str, Dict[str, type_link_old.Scheme]] = {
            import_id: snapshots[import_id] for import_id in self.module.imports
        }
        self.traits = _collect_traits(modules, module_id)
        self.schemes: Dict[str, type_link_old.Scheme] = {}
        self.pending: Dict[str, type_link_old.Scheme] = {}
        self.subst: Dict[str, type_link_old.TypeTerm] = {}
        self.constraints: List[type_link_old.TraitConstraint] = []
        self.counter: List[int] = [0]

    def infer_module(self) -> Dict[str, type_link_old.Scheme]:
        """Infer and generalizing every module binding in dependency-first order."""
        local_names = [binding.name for binding in self.module.bindings]
        local_set = set(local_names)
        expressions = {binding.name: binding.expr for binding in self.module.bindings}
        edges = {
            name: {
                referenced
                for referenced in _expression_names(expressions[name])
                if referenced in local_set and referenced != name
            }
            for name in local_names
        }
        for component in _strongly_connected_components(local_names, edges):
            self._infer_component(component, expressions)
        return dict(self.schemes)

    def _infer_component(
        self,
        component: List[str],
        expressions: Dict[str, type_link_old.Expr],
    ) -> None:
        start = len(self.constraints)
        mono: Dict[str, type_link_old.TypeTerm] = {
            name: type_link_old.TVar(_fresh(self.counter)) for name in component
        }
        self.pending = {
            name: type_link_old.Scheme((), mono[name]) for name in component
        }
        for name in component:
            inferred = self._infer(expressions[name], {}, name)
            self._unify(mono[name], inferred, name)
        self.pending = {}
        captured = self.constraints[start:]
        for name in component:
            body = _apply(self.subst, mono[name])
            self.schemes[name] = self._generalize(
                body,
                captured,
                self._env_vars(),
                _is_value(expressions[name]),
                name,
            )
        del self.constraints[start:]

    def _env_vars(self) -> Set[str]:
        result: Set[str] = set()
        for scheme in self.schemes.values():
            result |= _ftv(_apply(self.subst, scheme.body)) - set(scheme.quantified)
        return result

    def _generalize(
        self,
        body: type_link_old.TypeTerm,
        constraints: List[type_link_old.TraitConstraint],
        env_vars: Set[str],
        value_restricted: bool,
        binding_name: str,
    ) -> type_link_old.Scheme:
        body_vars = _ftv(body)
        applied = [
            type_link_old.TraitConstraint(constraint.trait_name, _apply(self.subst, constraint.target))
            for constraint in constraints
        ]
        if value_restricted:
            quantified = body_vars - env_vars
        else:
            if body_vars - env_vars:
                raise type_link_old.TypeCheckError(
                    "value restriction leaves free type variables",
                    self.module_id,
                    binding_name,
                )
            quantified = set()
        for constraint in applied:
            for var in _ftv(constraint.target):
                if var not in body_vars and var not in env_vars:
                    raise type_link_old.TraitCoherenceError(
                        "ambiguous trait constraint", self.module_id, constraint.trait_name
                    )
        reduced = self._reduce_constraints(applied)
        scheme = type_link_old.Scheme(tuple(sorted(quantified)), body, tuple(reduced))
        return _rename_canonically(scheme)

    def _reduce_constraints(
        self,
        constraints: List[type_link_old.TraitConstraint],
    ) -> List[type_link_old.TraitConstraint]:
        kept: List[type_link_old.TraitConstraint] = []
        for constraint in constraints:
            if not _ftv(constraint.target):
                self._discharge(constraint)
                continue
            kept.append(constraint)
        result: List[type_link_old.TraitConstraint] = []
        for constraint in kept:
            subsumed = False
            for other in kept:
                if other is constraint or other.target != constraint.target:
                    continue
                if constraint.trait_name in _supertrait_names(
                    other.trait_name, self.traits
                ):
                    subsumed = True
                    break
            if not subsumed:
                result.append(constraint)
        return result

    def _discharge(
        self,
        constraint: type_link_old.TraitConstraint,
        depth: int = 0,
        seen: Optional[Set[TypeTermKey]] = None,
    ) -> None:
        visited: Set[TypeTermKey] = set() if seen is None else seen
        key = (constraint.trait_name, constraint.target)
        if key in visited:
            raise type_link_old.TraitCoherenceError(
                "cyclic trait constraint discharge",
                self.module_id,
                constraint.trait_name,
            )
        if depth > _MAX_BOUND_DEPTH:
            raise type_link_old.TraitCoherenceError(
                "trait constraint discharge depth exceeded",
                self.module_id,
                constraint.trait_name,
            )
        impl = _resolve_unique(
            self.modules, self.module_id, constraint.trait_name, constraint.target
        )
        counter = [0]
        fresh_head = _freshen(impl.head, counter)
        subst: Dict[str, type_link_old.TypeTerm] = {}
        _unify_opt(subst, fresh_head, constraint.target)
        for bound in impl.bounds:
            self._discharge(
                type_link_old.TraitConstraint(bound.trait_name, _apply(subst, bound.target)),
                depth + 1,
                visited | {key},
            )

    def _infer(
        self,
        expression: type_link_old.Expr,
        scope: Dict[str, type_link_old.Scheme],
        binding_name: str,
    ) -> type_link_old.TypeTerm:
        if isinstance(expression, type_link_old.Var):
            return _instantiate(
                self._lookup(expression.name, scope, binding_name), self.counter
            )
        if isinstance(expression, type_link_old.Lit):
            return type_link_old.TCon(expression.kind)
        if isinstance(expression, type_link_old.Lam):
            variable = type_link_old.TVar(_fresh(self.counter))
            extended = dict(scope)
            extended[expression.param] = type_link_old.Scheme((), variable)
            body = self._infer(expression.body, extended, binding_name)
            return type_link_old.TFun(variable, body)
        if isinstance(expression, type_link_old.App):
            function = self._infer(expression.func, scope, binding_name)
            argument = self._infer(expression.arg, scope, binding_name)
            result = type_link_old.TVar(_fresh(self.counter))
            self._unify(function, type_link_old.TFun(argument, result), binding_name)
            return result
        if isinstance(expression, type_link_old.Let):
            start = len(self.constraints)
            value_type = self._infer(expression.value, scope, binding_name)
            if _is_value(expression.value):
                env_vars = self._env_vars() | _scope_vars(scope, self.subst)
                scheme = self._generalize(
                    value_type,
                    self.constraints[start:],
                    env_vars,
                    True,
                    binding_name,
                )
                del self.constraints[start:]
            else:
                scheme = type_link_old.Scheme((), value_type)
            extended = dict(scope)
            extended[expression.name] = scheme
            return self._infer(expression.body, extended, binding_name)
        if isinstance(expression, type_link_old.Record):
            names = [name for name, _ in expression.fields]
            if len(names) != len(set(names)):
                raise type_link_old.TypeCheckError(
                    "duplicate record field", self.module_id, binding_name
                )
            fields = tuple(
                sorted(
                    (
                        (name, self._infer(field, scope, binding_name))
                        for name, field in expression.fields
                    ),
                    key=lambda pair: pair[0],
                )
            )
            return type_link_old.TRecord(fields)
        if isinstance(expression, type_link_old.FieldAccess):
            target = _apply(self.subst, self._infer(expression.target, scope, binding_name))
            if isinstance(target, type_link_old.TRecord):
                for name, field_type in target.fields:
                    if name == expression.field_name:
                        return field_type
                raise type_link_old.TypeCheckError(
                    "record field is absent", self.module_id, binding_name
                )
            field_type = type_link_old.TVar(_fresh(self.counter))
            self._unify(
                target,
                type_link_old.TRecord(((expression.field_name, field_type),)),
                binding_name,
            )
            return field_type
        if isinstance(expression, type_link_old.TraitMethodCall):
            return self._infer_trait_call(expression, scope, binding_name)
        raise AssertionError("unknown expression")

    def _infer_trait_call(
        self,
        expression: type_link_old.TraitMethodCall,
        scope: Dict[str, type_link_old.Scheme],
        binding_name: str,
    ) -> type_link_old.TypeTerm:
        trait = self.traits.get(expression.trait_name)
        if trait is None:
            raise type_link_old.TypeCheckError(
                "unknown trait", self.module_id, binding_name
            )
        method = None
        for candidate in trait.methods:
            if candidate.name == expression.method_name:
                method = candidate
                break
        if method is None:
            raise type_link_old.TypeCheckError(
                "unknown trait method", self.module_id, binding_name
            )
        if len(method.params) != len(expression.args):
            raise type_link_old.TypeCheckError(
                "trait method arity mismatch", self.module_id, binding_name
            )
        mapping: Dict[str, type_link_old.TypeTerm] = {}

        def fresh_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
            if isinstance(term, type_link_old.TVar):
                if term.name not in mapping:
                    mapping[term.name] = type_link_old.TVar(_fresh(self.counter))
                return mapping[term.name]
            if isinstance(term, type_link_old.TCon):
                return type_link_old.TCon(
                    term.name, tuple(fresh_term(arg) for arg in term.args)
                )
            if isinstance(term, type_link_old.TFun):
                return type_link_old.TFun(fresh_term(term.param), fresh_term(term.ret))
            if isinstance(term, type_link_old.TRecord):
                return type_link_old.TRecord(
                    tuple((name, fresh_term(field)) for name, field in term.fields)
                )
            if isinstance(term, type_link_old.TProj):
                return type_link_old.TProj(
                    fresh_term(term.target), term.trait_name, term.assoc_name
                )
            raise AssertionError("unknown type term")

        self_type = fresh_term(type_link_old.TVar(trait.type_param))
        params = [fresh_term(param) for param in method.params]
        result = fresh_term(method.ret)
        receiver = self._infer(expression.receiver, scope, binding_name)
        self._unify(receiver, self_type, binding_name)
        for argument, expected in zip(expression.args, params):
            self._unify(
                self._infer(argument, scope, binding_name), expected, binding_name
            )
        self.constraints.append(
            type_link_old.TraitConstraint(expression.trait_name, receiver)
        )
        return result

    def _lookup(
        self,
        name: str,
        scope: Dict[str, type_link_old.Scheme],
        binding_name: str,
    ) -> type_link_old.Scheme:
        for import_id in self.module.imports:
            prefix = f"{import_id}."
            if name.startswith(prefix):
                exported = self.imported[import_id]
                target = name[len(prefix) :]
                if target in exported:
                    return exported[target]
                raise type_link_old.TypeCheckError(
                    "unknown imported binding", self.module_id, binding_name
                )
        if "." in name:
            raise type_link_old.TypeCheckError(
                "unknown qualified binding", self.module_id, binding_name
            )
        if name in scope:
            return scope[name]
        if name in self.schemes:
            return self.schemes[name]
        if name in self.pending:
            return self.pending[name]
        for import_id in self.module.imports:
            exported = self.imported[import_id]
            if name in exported:
                return exported[name]
        raise type_link_old.TypeCheckError(
            "unknown binding", self.module_id, binding_name
        )

    def _unify(
        self,
        left: type_link_old.TypeTerm,
        right: type_link_old.TypeTerm,
        binding_name: str,
    ) -> None:
        if not _unify_opt(self.subst, left, right):
            raise type_link_old.TypeCheckError(
                "type unification failure", self.module_id, binding_name
            )


TypeTermKey = Tuple[str, type_link_old.TypeTerm]


def _expression_names(expression: type_link_old.Expr) -> Set[str]:
    """Collect bare variable references in an expression, excluding bound names."""
    if isinstance(expression, type_link_old.Var):
        if "." in expression.name:
            return set()
        return {expression.name}
    if isinstance(expression, type_link_old.Lit):
        return set()
    if isinstance(expression, type_link_old.Lam):
        return _expression_names(expression.body) - {expression.param}
    if isinstance(expression, type_link_old.App):
        return _expression_names(expression.func) | _expression_names(expression.arg)
    if isinstance(expression, type_link_old.Let):
        return (_expression_names(expression.value) | _expression_names(expression.body)) - {
            expression.name
        }
    if isinstance(expression, type_link_old.Record):
        names: Set[str] = set()
        for _, field in expression.fields:
            names |= _expression_names(field)
        return names
    if isinstance(expression, type_link_old.FieldAccess):
        return _expression_names(expression.target)
    if isinstance(expression, type_link_old.TraitMethodCall):
        names = _expression_names(expression.receiver)
        for argument in expression.args:
            names |= _expression_names(argument)
        return names
    raise AssertionError("unknown expression")


def _scope_vars(
    scope: Dict[str, type_link_old.Scheme],
    subst: Dict[str, type_link_old.TypeTerm],
) -> Set[str]:
    """Collect the free type variables contributed by a lexical scope."""
    result: Set[str] = set()
    for scheme in scope.values():
        result |= _ftv(_apply(subst, scheme.body)) - set(scheme.quantified)
    return result


def _strongly_connected_components(
    names: List[str],
    edges: Dict[str, Set[str]],
) -> List[List[str]]:
    """Partition bindings into dependency-first strongly connected components."""
    index: Dict[str, int] = {}
    lowlink: Dict[str, int] = {}
    stack: List[str] = []
    on_stack: Set[str] = set()
    components: List[List[str]] = []
    counter = [0]

    def visit(node: str) -> None:
        index[node] = counter[0]
        lowlink[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for dependency in sorted(edges[node]):
            if dependency not in index:
                visit(dependency)
                lowlink[node] = min(lowlink[node], lowlink[dependency])
            elif dependency in on_stack:
                lowlink[node] = min(lowlink[node], index[dependency])
        if lowlink[node] == index[node]:
            component: List[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            components.append(sorted(component))

    for node in sorted(names):
        if node not in index:
            visit(node)
    return components


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental type checker, coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._workspace = _Workspace({}, {}, {}, {}, {}, {}, {}, {}, set())

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        workspace = self._workspace
        module_id = module.module_id
        if module_id in workspace.modules:
            raise type_link_old.DuplicateModuleError(
                "module identifier is already registered", module_id
            )
        if module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports itself", (module_id, module_id)
            )
        for import_id in module.imports:
            if import_id not in workspace.modules:
                raise type_link_old.MissingImportError(
                    "import is not registered", module_id, import_id
                )
        workspace.modules[module_id] = module
        workspace.checked[module_id] = False
        workspace.recheck[module_id] = 0

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate its dependents."""
        workspace = self._workspace
        module_id = module.module_id
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                "module identifier is not registered", module_id
            )
        for import_id in module.imports:
            if import_id not in workspace.modules:
                raise type_link_old.MissingImportError(
                    "import is not registered", module_id, import_id
                )
        staged = dict(workspace.modules)
        staged[module_id] = module
        cycle = _find_cycle(staged)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                "update introduces an import cycle", cycle
            )
        workspace.modules[module_id] = module
        workspace.forced.add(module_id)
        self._invalidate(workspace, module_id)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        workspace = self._workspace
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                "module identifier is not registered", module_id
            )
        for other_id, module in workspace.modules.items():
            if other_id != module_id and module_id in module.imports:
                raise type_link_old.MissingImportError(
                    "module is still imported", other_id, module_id
                )
        self._forget(workspace, module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the workspace."""
        staged = self._workspace.clone()
        removal_order = list(removals)
        removal_set = set(removal_order)
        if len(removal_order) != len(removal_set):
            duplicate = next(
                module_id
                for module_id in removal_order
                if removal_order.count(module_id) > 1
            )
            raise type_link_old.UnknownModuleError(
                "module identifier is not registered", duplicate
            )
        for module_id in removal_order:
            if module_id not in staged.modules:
                raise type_link_old.UnknownModuleError(
                    "module identifier is not registered", module_id
                )
            for other_id, module in staged.modules.items():
                if other_id in removal_set or other_id == module_id:
                    continue
                if module_id in module.imports:
                    raise type_link_old.MissingImportError(
                        "module is still imported", other_id, module_id
                    )
        for module_id in removal_order:
            self._forget(staged, module_id)
        for module in upserts:
            module_id = module.module_id
            if module_id in removal_set:
                self._forget(staged, module_id)
            staged.modules[module_id] = module
            staged.forced.add(module_id)
            if module_id in staged.checked:
                self._invalidate(staged, module_id)
            else:
                staged.checked[module_id] = False
                staged.recheck[module_id] = 0
        for module in staged.modules.values():
            for import_id in module.imports:
                if import_id not in staged.modules:
                    raise type_link_old.MissingImportError(
                        "import is not registered", module.module_id, import_id
                    )
        cycle = _find_cycle(staged.modules)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                "batch introduces an import cycle", cycle
            )
        report = self._check_all(staged)
        self._workspace = staged
        return report

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally check all unchecked modules in dependency-first order."""
        staged = self._workspace.clone()
        report = self._check_all(staged)
        self._workspace = staged
        return report

    @override
    @operation
    def query_binding_type(
        self, module_id: str, binding_name: str
    ) -> type_link_old.Scheme:
        """Return the alpha-normalized principal scheme for a checked binding."""
        workspace = self._workspace
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                "module identifier is not registered", module_id
            )
        if not workspace.checked.get(module_id, False):
            raise type_link_old.TypeCheckError(
                "module is not checked", module_id, binding_name
            )
        snapshot = workspace.snapshots.get(module_id, {})
        if binding_name not in snapshot:
            raise type_link_old.TypeCheckError(
                "binding is not exported", module_id, binding_name
            )
        return snapshot[binding_name]

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible implementation matching a target type."""
        workspace = self._workspace
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                "module identifier is not registered", module_id
            )
        matches = _matching_impls(
            workspace.modules, module_id, trait_name, target_type
        )
        if matches is not None and len(matches) > 1:
            raise type_link_old.TraitCoherenceError(
                "trait implementation is not unique", module_id, trait_name
            )
        if matches is None or len(matches) == 0:
            reduced = _reduce_projection(
                workspace.modules, module_id, target_type, set(), 0
            )
            matches = _matching_impls(
                workspace.modules, module_id, trait_name, reduced
            )
        if matches is None or len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                "trait implementation is not unique", module_id, trait_name
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(self._workspace.modules)

    @override
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered module definition for a module identifier."""
        workspace = self._workspace
        if module_id not in workspace.modules:
            raise type_link_old.UnknownModuleError(
                "module identifier is not registered", module_id
            )
        return workspace.modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether a module currently holds a certified checked state."""
        return bool(self._workspace.checked.get(module_id, False))

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times a module has been re-checked."""
        return int(self._workspace.recheck.get(module_id, 0))

    def _invalidate(self, workspace: _Workspace, module_id: str) -> None:
        """Mark a module and all transitive reverse dependents unchecked."""
        pending = [module_id]
        seen: Set[str] = set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            workspace.checked[current] = False
            for other_id, module in workspace.modules.items():
                if current in module.imports:
                    pending.append(other_id)

    def _forget(self, workspace: _Workspace, module_id: str) -> None:
        """Delete every trace of a module from the workspace state."""
        workspace.modules.pop(module_id, None)
        workspace.checked.pop(module_id, None)
        workspace.recheck.pop(module_id, None)
        workspace.snapshots.pop(module_id, None)
        workspace.digests.pop(module_id, None)
        workspace.fingerprints.pop(module_id, None)
        workspace.dep_states.pop(module_id, None)
        workspace.impl_closures.pop(module_id, None)
        workspace.forced.discard(module_id)

    def _check_all(self, workspace: _Workspace) -> type_link_old.WorkspaceReport:
        """Run a full incremental check pass over a staged workspace."""
        order = _topological_order(workspace.modules)
        checked: List[str] = []
        skipped: List[str] = []
        for module_id in order:
            if workspace.checked.get(module_id, False):
                skipped.append(module_id)
                continue
            if self._can_skip(workspace, module_id):
                workspace.checked[module_id] = True
                skipped.append(module_id)
                continue
            self._certify(workspace, module_id)
            checked.append(module_id)
        if checked:
            total = sum(
                len(workspace.modules[module_id].bindings) for module_id in checked
            )
        else:
            total = sum(len(module.bindings) for module in workspace.modules.values())
        return type_link_old.WorkspaceReport(tuple(checked), tuple(skipped), total)

    def _can_skip(self, workspace: _Workspace, module_id: str) -> bool:
        """Decide whether early cutoff permits skipping an invalidated module."""
        module = workspace.modules[module_id]
        if module_id in workspace.forced:
            return False
        if module_id not in workspace.snapshots:
            return False
        if workspace.dep_states.get(module_id) != _dep_state(module, workspace.digests):
            return False
        if workspace.impl_closures.get(module_id) != _impl_closure(
            workspace.modules, module_id
        ):
            return False
        return True

    def _certify(self, workspace: _Workspace, module_id: str) -> None:
        """Type-check, verify coherence, and certify a single module."""
        module = workspace.modules[module_id]
        _validate_coherence(workspace.modules, module_id)
        inference = _Inference(workspace.modules, workspace.snapshots, module_id)
        schemes = inference.infer_module()
        workspace.snapshots[module_id] = schemes
        workspace.digests[module_id] = _module_digest(module, schemes)
        workspace.checked[module_id] = True
        workspace.recheck[module_id] = workspace.recheck.get(module_id, 0) + 1
        workspace.fingerprints[module_id] = module
        workspace.dep_states[module_id] = _dep_state(module, workspace.digests)
        workspace.impl_closures[module_id] = _impl_closure(
            workspace.modules, module_id
        )
        workspace.forced.discard(module_id)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T05:57:45Z
# LAST_CHANGED: 2026-11-21T05:54:39Z
# CHANGES:
# - [2026-11-21T05:54:39Z] [kind:behavior] [Lines: NEW] Delta: Updated ~3 (_find_cycle, TypeLinkerImpl.register_module, TypeLinkerImpl.resolve_trait_impl)
# COVERAGE_AUDIT: 2026-11-21T05:54:39Z
# CROSS_QA_A_AUDIT: 2026-11-21T05:57:43Z
# CROSS_QA_B_AUDIT: 2026-11-21T05:57:45Z
# QA_AUDIT: 2026-11-21T05:54:39Z
# TEST_REQ_AUDIT: 2026-11-21T05:54:44Z
# --- END AUTOFAB METADATA ---

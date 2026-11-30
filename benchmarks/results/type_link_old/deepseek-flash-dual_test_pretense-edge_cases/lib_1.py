# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261120_210937_deepseek-flash_type_link_old_dual_test_pretense
# Timestamp: 2026-11-20T21:09:37.611453+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_test_pretense
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,144,938
#   Cached Inbound Tokens:   230,987,392
#   Outbound Tokens:         950,509
#   Total Tokens:            233,082,839
#   Financial Cost ($USD):   $1.4350
#   Wall Clock Duration:     5500.59s
#   Step Latencies (s):      [85.7, 303.2, 860.6, 639.0, 147.7, 200.6, 337.9, 163.0, 108.9, 66.3, 74.5, 199.3, 126.7, 275.5, 96.4, 10.2, 123.0, 17.9, 10.3, 10.2, 10.2, 10.2, 10.2, 10.2, 92.3, 20.3, 152.2, 39.4, 127.2, 276.0, 126.8, 158.7, 42.5, 103.3, 62.4, 84.3, 52.5, 63.1, 84.3, 138.0, 52.5, 105.6, 169.7, 73.6, 42.0, 41.8, 84.4, 52.8, 52.5, 84.2, 20.7, 41.7, 31.3, 52.5, 126.8, 115.9, 52.6, 63.3, 41.8, 52.4, 73.8, 63.0, 41.8, 94.8, 62.9, 41.9, 31.4, 41.9, 20.7]
#   Role Execution Rounds:   cross_qa_tp: 17, dual_baseline_a: 13, dual_pretense_baseline: 10, dual_pretense_spec_qa: 14, dual_spec_qa_a: 13, edge_cases: 1, low: 1 (Total: 69)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       150
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Low-level interface for incremental Hindley-Milner type checking and linking."""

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

    def __post_init__(self) -> None:
        """Initialize the exception message used by the standard string form."""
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
# LAST_CLEANED: 2026-11-20T22:40:09Z
# LAST_CHANGED: 2026-11-20T22:40:09Z
# CHANGES:
# - [2026-11-20T22:40:09Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:40:09Z
# QA_AUDIT: 2026-11-20T22:40:09Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""Executable external mechanics helpers for incremental Hindley-Milner type linking.

This module realizes the declarative mathematical laws that dependent components
consume directly. It exposes pure helper functions only; it declares no runtime
services or stateful singletons.

Helper surface:
    ``free_type_vars`` and ``scheme_free_type_vars`` compute free type variables
    over terms and qualified schemes. ``apply_substitution`` applies a variable
    substitution homomorphically over every type-term shape. ``match_head``
    performs one-way trait-head pattern matching. ``normalize_projection``
    normalizes an associated-type projection one-way against a visible matching
    implementation and rejects cyclic projections. ``unify`` structurally
    decomposes terms and enforces occurs-check finiteness. The
    ``canonicalize_record_fields`` and ``record_fields_distinct`` helpers sort
    record fields into canonical order and validate field-name uniqueness.
    ``alpha_normalize_scheme`` renames quantified variables in first-appearance
    pre-order with canonicalized constraints, and ``instantiate`` replaces each
    quantified variable with a distinct fresh unification variable while
    emitting the instantiated constraints. Conventional aliases are provided for
    dependent components and cross-baseline law suites.

Unification and associated types:
    Substitutions map type variables to finite type terms and distribute
    homomorphically over constructor, function, record, and projection terms.
    Associated type projections normalize against visible trait implementations
    by one-way pattern matching, substituting matched variables into the bound
    associated type term, and cyclic projections are rejected. Structural
    decomposition unifies variables by identity or finite binding, unifies
    constructors only with identical names, arities, and pairwise unifiable
    arguments, unifies functions by parameter and result, and unifies records
    only with identical sorted field-name sets and pairwise unifiable fields.
    Unnormalized projections unify only when their trait and associated names
    match and their receiver terms unify; a projection on a variable never
    unifies with a concrete term. Occurs-check finiteness forbids binding a
    variable that occurs free within the term it is bound to.

Generalization, value restriction, and schemes:
    Free type variables of a scheme exclude its quantified variables, and free
    type variables of an environment are the union over its schemes. Duplicate
    binding names within a module are rejected, and top-level bindings are
    partitioned into dependency strongly connected components whose members
    share monomorphic variables and generalize jointly. Only syntactic values
    generalize under the value restriction; expansive top-level expressions
    with remaining free type variables are rejected. Generalization quantifies
    over variables free in the type but not the environment, reduces concrete
    constraints against visible implementations with recursive bound discharge
    and cycle detection, removes redundant supertrait constraints on the same
    variable, and rejects ambiguous generalized constraints or concrete
    constraints without a matching implementation. Instantiation replaces each
    quantified variable with a distinct fresh variable and carries the
    instantiated constraints. Canonical alpha-normalization sorts record
    fields, canonicalizes constraints, and renames quantified variables in
    first-appearance pre-order.

Trait coherence and entailment:
    A module sees its own declarations, its direct imports, and trait
    implementations across its transitive import closure. Supertrait edges
    across visible traits form a strict acyclic graph, and method names and
    associated type names declared on a trait are unique. Implementation bounds
    reference visible traits whose own variables lie within the implementation
    head variables, and associated bindings cover exactly the declared
    associated types without duplicates. Every implementation requires each
    supertrait to admit a visible matching implementation whose instantiated
    bounds are entailed by the implementation bounds. The orphan rule permits
    an implementation only when the trait is declared locally or the head is a
    local nominal constructor. Overlap is detected when freshened implementation
    heads admit a common unifier, and duplicate record field names anywhere in
    trait signatures, heads, bounds, or associated bindings are rejected.

Incremental early cutoff:
    The exported signature digest of a checked module consists of sorted
    binding names paired with alpha-normalized schemes, sorted type declarations
    and canonicalized trait definitions, and sorted canonicalized trait
    implementation entries. Downstream re-checking is skippable exactly when
    the newly computed digest equals the certified prior digest, except that any
    change to declared trait implementations or trait definitions invalidates
    all transitive dependents because trait implementations are visible across
    the transitive import closure.
"""

from __future__ import annotations

from typing import Dict, Mapping, Optional, Sequence, Set, Tuple

from . import type_link_old


def free_type_vars(term: type_link_old.TypeTerm) -> Set[str]:
    """Collect the free type variable names occurring in a type term."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        result: Set[str] = set()
        for argument in term.args:
            result |= free_type_vars(argument)
        return result
    if isinstance(term, type_link_old.TFun):
        return free_type_vars(term.param) | free_type_vars(term.ret)
    if isinstance(term, type_link_old.TRecord):
        result = set()
        for _, field_type in term.fields:
            result |= free_type_vars(field_type)
        return result
    assert isinstance(term, type_link_old.TProj)
    return free_type_vars(term.target)


def scheme_free_type_vars(scheme: type_link_old.Scheme) -> Set[str]:
    """Collect the free type variables of a qualified scheme outside its quantifiers."""
    result = free_type_vars(scheme.body)
    for constraint in scheme.constraints:
        result |= free_type_vars(constraint.target)
    return result - set(scheme.quantified)


def apply_substitution(
    term: type_link_old.TypeTerm,
    substitution: Mapping[str, type_link_old.TypeTerm],
) -> type_link_old.TypeTerm:
    """Apply a substitution homomorphically over a type term."""
    if isinstance(term, type_link_old.TVar):
        return substitution.get(term.name, term)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(apply_substitution(argument, substitution) for argument in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            apply_substitution(term.param, substitution),
            apply_substitution(term.ret, substitution),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                (name, apply_substitution(field_type, substitution))
                for name, field_type in term.fields
            )
        )
    assert isinstance(term, type_link_old.TProj)
    return type_link_old.TProj(
        apply_substitution(term.target, substitution),
        term.trait_name,
        term.assoc_name,
    )


def match_head(
    pattern: type_link_old.TypeTerm,
    target: type_link_old.TypeTerm,
    bindings: Optional[Mapping[str, type_link_old.TypeTerm]] = None,
) -> Optional[Dict[str, type_link_old.TypeTerm]]:
    """One-way pattern match a trait head against a target type term."""
    current = dict(bindings or {})
    if isinstance(pattern, type_link_old.TVar):
        if pattern.name in current:
            if current[pattern.name] == target:
                return current
            return None
        current[pattern.name] = target
        return current
    if isinstance(pattern, type_link_old.TCon):
        if not isinstance(target, type_link_old.TCon):
            return None
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return None
        for pattern_argument, target_argument in zip(pattern.args, target.args):
            matched = match_head(pattern_argument, target_argument, current)
            if matched is None:
                return None
            current = matched
        return current
    if isinstance(pattern, type_link_old.TFun):
        if not isinstance(target, type_link_old.TFun):
            return None
        matched = match_head(pattern.param, target.param, current)
        if matched is None:
            return None
        return match_head(pattern.ret, target.ret, matched)
    if isinstance(pattern, type_link_old.TRecord):
        if not isinstance(target, type_link_old.TRecord):
            return None
        pattern_fields = dict(pattern.fields)
        target_fields = dict(target.fields)
        if set(pattern_fields) != set(target_fields):
            return None
        for name in sorted(pattern_fields):
            matched = match_head(pattern_fields[name], target_fields[name], current)
            if matched is None:
                return None
            current = matched
        return current
    assert isinstance(pattern, type_link_old.TProj)
    if not isinstance(target, type_link_old.TProj):
        return None
    if pattern.trait_name != target.trait_name:
        return None
    if pattern.assoc_name != target.assoc_name:
        return None
    return match_head(pattern.target, target.target, current)


def _term_key(term: type_link_old.TypeTerm) -> Tuple[object, ...]:
    """Build a deterministic structural key for a type term."""
    if isinstance(term, type_link_old.TVar):
        return ("var", term.name)
    if isinstance(term, type_link_old.TCon):
        return ("con", term.name, tuple(_term_key(argument) for argument in term.args))
    if isinstance(term, type_link_old.TFun):
        return ("fun", _term_key(term.param), _term_key(term.ret))
    if isinstance(term, type_link_old.TRecord):
        return (
            "rec",
            tuple(sorted((name, _term_key(field_type)) for name, field_type in term.fields)),
        )
    assert isinstance(term, type_link_old.TProj)
    return ("proj", _term_key(term.target), term.trait_name, term.assoc_name)


_fresh_counter = 0


def _fresh_variable() -> type_link_old.TVar:
    """Allocate a globally distinct fresh unification variable."""
    global _fresh_counter
    _fresh_counter += 1
    return type_link_old.TVar(f"_f{_fresh_counter}")


def _freshen_impl(impl: type_link_old.TraitImpl) -> type_link_old.TraitImpl:
    """Freshen every variable of an implementation with globally distinct variables."""
    variables = free_type_vars(impl.head)
    for bound in impl.bounds:
        variables |= free_type_vars(bound.target)
    for _, value in impl.assoc_bindings:
        variables |= free_type_vars(value)
    mapping: Dict[str, type_link_old.TypeTerm] = {
        name: _fresh_variable() for name in sorted(variables)
    }
    return type_link_old.TraitImpl(
        impl.trait_name,
        apply_substitution(impl.head, mapping),
        tuple(
            type_link_old.TraitConstraint(
                bound.trait_name, apply_substitution(bound.target, mapping)
            )
            for bound in impl.bounds
        ),
        tuple(
            (name, apply_substitution(value, mapping))
            for name, value in impl.assoc_bindings
        ),
    )


def _resolve_term(
    term: type_link_old.TypeTerm,
    substitution: Mapping[str, type_link_old.TypeTerm],
    impls: Sequence[type_link_old.TraitImpl],
    module_id: str,
    active: frozenset[Tuple[object, ...]],
) -> type_link_old.TypeTerm:
    """Apply a substitution and normalize associated type projections."""
    if isinstance(term, type_link_old.TVar):
        if term.name in substitution:
            return _resolve_term(
                substitution[term.name], substitution, impls, module_id, active
            )
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(
                _resolve_term(argument, substitution, impls, module_id, active)
                for argument in term.args
            ),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _resolve_term(term.param, substitution, impls, module_id, active),
            _resolve_term(term.ret, substitution, impls, module_id, active),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                (
                    name,
                    _resolve_term(field_type, substitution, impls, module_id, active),
                )
                for name, field_type in term.fields
            )
        )
    assert isinstance(term, type_link_old.TProj)
    target = _resolve_term(term.target, substitution, impls, module_id, active)
    projection = type_link_old.TProj(target, term.trait_name, term.assoc_name)
    normalized = normalize_projection(projection, impls, module_id, active)
    if normalized is None:
        return projection
    return normalized


def normalize_projection(
    projection: type_link_old.TProj,
    impls: Sequence[type_link_old.TraitImpl],
    module_id: str = "",
    active: frozenset[Tuple[object, ...]] = frozenset(),
) -> Optional[type_link_old.TypeTerm]:
    """Normalize an associated type projection against a visible implementation."""
    key: Tuple[object, ...] = (
        _term_key(projection.target),
        projection.trait_name,
        projection.assoc_name,
    )
    if key in active:
        raise type_link_old.TraitCoherenceError(
            f"cyclic associated type projection {projection.assoc_name}",
            module_id,
            projection.trait_name,
        )
    for impl in impls:
        if impl.trait_name != projection.trait_name:
            continue
        fresh = _freshen_impl(impl)
        bindings = match_head(fresh.head, projection.target)
        if bindings is None:
            continue
        for name, value in fresh.assoc_bindings:
            if name == projection.assoc_name:
                substitute = apply_substitution(value, bindings)
                return _resolve_term(
                    substitute,
                    {},
                    impls,
                    module_id,
                    active | frozenset({key}),
                )
        return None
    return None


def unify(
    left: type_link_old.TypeTerm,
    right: type_link_old.TypeTerm,
    substitution: Optional[Mapping[str, type_link_old.TypeTerm]] = None,
    impls: Sequence[type_link_old.TraitImpl] = (),
    module_id: str = "",
) -> Optional[Dict[str, type_link_old.TypeTerm]]:
    """Unify two type terms, returning the extended substitution on success."""
    current: Dict[str, type_link_old.TypeTerm] = dict(substitution or {})
    resolved_left = _resolve_term(left, current, impls, module_id, frozenset())
    resolved_right = _resolve_term(right, current, impls, module_id, frozenset())
    # Orient the variable to the left so the occurs check has one implementation.
    if isinstance(resolved_right, type_link_old.TVar) and not isinstance(
        resolved_left, type_link_old.TVar
    ):
        return unify(resolved_right, resolved_left, current, impls, module_id)
    if isinstance(resolved_left, type_link_old.TVar):
        if isinstance(resolved_right, type_link_old.TVar) and (
            resolved_right.name == resolved_left.name
        ):
            return current
        if resolved_left.name in free_type_vars(resolved_right):
            return None
        current[resolved_left.name] = resolved_right
        return current
    if isinstance(resolved_left, type_link_old.TCon):
        if not isinstance(resolved_right, type_link_old.TCon):
            return None
        if resolved_left.name != resolved_right.name:
            return None
        if len(resolved_left.args) != len(resolved_right.args):
            return None
        for left_argument, right_argument in zip(
            resolved_left.args, resolved_right.args
        ):
            unified = unify(left_argument, right_argument, current, impls, module_id)
            if unified is None:
                return None
            current = unified
        return current
    if isinstance(resolved_left, type_link_old.TFun):
        if not isinstance(resolved_right, type_link_old.TFun):
            return None
        unified = unify(
            resolved_left.param, resolved_right.param, current, impls, module_id
        )
        if unified is None:
            return None
        return unify(
            resolved_left.ret, resolved_right.ret, unified, impls, module_id
        )
    if isinstance(resolved_left, type_link_old.TRecord):
        if not isinstance(resolved_right, type_link_old.TRecord):
            return None
        left_fields = dict(resolved_left.fields)
        right_fields = dict(resolved_right.fields)
        if set(left_fields) != set(right_fields):
            return None
        for name in sorted(left_fields):
            unified = unify(
                left_fields[name], right_fields[name], current, impls, module_id
            )
            if unified is None:
                return None
            current = unified
        return current
    assert isinstance(resolved_left, type_link_old.TProj)
    if not isinstance(resolved_right, type_link_old.TProj):
        return None
    if resolved_left.trait_name != resolved_right.trait_name:
        return None
    if resolved_left.assoc_name != resolved_right.assoc_name:
        return None
    return unify(
        resolved_left.target, resolved_right.target, current, impls, module_id
    )


def canonicalize_record_fields(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Sort record fields recursively into canonical order."""
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(canonicalize_record_fields(argument) for argument in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            canonicalize_record_fields(term.param),
            canonicalize_record_fields(term.ret),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                sorted(
                    (
                        (name, canonicalize_record_fields(field_type))
                        for name, field_type in term.fields
                    ),
                    key=lambda item: item[0],
                )
            )
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            canonicalize_record_fields(term.target),
            term.trait_name,
            term.assoc_name,
        )
    return term


def record_fields_distinct(term: type_link_old.TypeTerm) -> bool:
    """Report whether every record inside a term has distinct field names."""
    if isinstance(term, type_link_old.TRecord):
        names = [name for name, _ in term.fields]
        if len(names) != len(set(names)):
            return False
        return all(
            record_fields_distinct(field_type) for _, field_type in term.fields
        )
    if isinstance(term, type_link_old.TCon):
        return all(record_fields_distinct(argument) for argument in term.args)
    if isinstance(term, type_link_old.TFun):
        return record_fields_distinct(term.param) and record_fields_distinct(term.ret)
    if isinstance(term, type_link_old.TProj):
        return record_fields_distinct(term.target)
    return True


def _canonical_constraints(
    constraints: Sequence[type_link_old.TraitConstraint],
) -> Tuple[type_link_old.TraitConstraint, ...]:
    """Canonicalize and sort scheme constraints."""
    canonical = [
        type_link_old.TraitConstraint(
            constraint.trait_name, canonicalize_record_fields(constraint.target)
        )
        for constraint in constraints
    ]
    canonical.sort(key=lambda item: (item.trait_name, _term_key(item.target)))
    return tuple(canonical)


def alpha_normalize_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Rename every type variable into canonical first-appearance pre-order."""
    body = canonicalize_record_fields(term)
    order: list[str] = []

    def collect(current: type_link_old.TypeTerm) -> None:
        if isinstance(current, type_link_old.TVar):
            if current.name not in order:
                order.append(current.name)
        elif isinstance(current, type_link_old.TCon):
            for argument in current.args:
                collect(argument)
        elif isinstance(current, type_link_old.TFun):
            collect(current.param)
            collect(current.ret)
        elif isinstance(current, type_link_old.TRecord):
            for _, field_type in current.fields:
                collect(field_type)
        else:
            assert isinstance(current, type_link_old.TProj)
            collect(current.target)

    collect(body)
    mapping: Dict[str, type_link_old.TypeTerm] = {
        name: type_link_old.TVar(f"t{position}")
        for position, name in enumerate(order)
    }
    return apply_substitution(body, mapping)


def alpha_normalize_scheme(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    """Rename quantified variables into canonical first-appearance pre-order."""
    body = canonicalize_record_fields(scheme.body)
    constraints = _canonical_constraints(scheme.constraints)
    order: list[str] = []

    def collect(term: type_link_old.TypeTerm) -> None:
        if isinstance(term, type_link_old.TVar):
            if term.name in scheme.quantified and term.name not in order:
                order.append(term.name)
        elif isinstance(term, type_link_old.TCon):
            for argument in term.args:
                collect(argument)
        elif isinstance(term, type_link_old.TFun):
            collect(term.param)
            collect(term.ret)
        elif isinstance(term, type_link_old.TRecord):
            for _, field_type in term.fields:
                collect(field_type)
        else:
            assert isinstance(term, type_link_old.TProj)
            collect(term.target)

    collect(body)
    for constraint in constraints:
        collect(constraint.target)
    order.extend(
        name for name in scheme.quantified if name not in order
    )
    mapping: Dict[str, type_link_old.TypeTerm] = {
        name: type_link_old.TVar(f"t{position}")
        for position, name in enumerate(order)
    }
    return type_link_old.Scheme(
        tuple(f"t{position}" for position in range(len(order))),
        apply_substitution(body, mapping),
        tuple(
            type_link_old.TraitConstraint(
                constraint.trait_name, apply_substitution(constraint.target, mapping)
            )
            for constraint in constraints
        ),
    )


def instantiate(
    scheme: type_link_old.Scheme,
) -> Tuple[type_link_old.TypeTerm, Tuple[type_link_old.TraitConstraint, ...]]:
    """Instantiate a scheme with distinct fresh variables, emitting its constraints."""
    names = [_fresh_variable().name for _ in scheme.quantified]
    mapping: Dict[str, type_link_old.TypeTerm] = {
        name: type_link_old.TVar(names[position])
        for position, name in enumerate(scheme.quantified)
    }
    constraints = tuple(
        type_link_old.TraitConstraint(
            constraint.trait_name, apply_substitution(constraint.target, mapping)
        )
        for constraint in scheme.constraints
    )
    return apply_substitution(scheme.body, mapping), constraints


# Conventional aliases exposed for dependent components and law suites.
ftv = free_type_vars
free_scheme_type_vars = scheme_free_type_vars
substitute = apply_substitution
apply_subst = apply_substitution
match_trait_head = match_head
normalize_associated_type = normalize_projection
normalize_assoc = normalize_projection
unify_terms = unify
canonicalize_term = canonicalize_record_fields
sort_record_fields = canonicalize_record_fields
instantiate_scheme = instantiate
alpha_normalize = alpha_normalize_scheme
canonicalize_scheme = alpha_normalize_scheme
type_term_key = _term_key
resolve_term = _resolve_term
freshen_impl = _freshen_impl
alpha_normalize_type = alpha_normalize_term

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:40:09Z
# LAST_CHANGED: 2026-11-20T22:40:09Z
# CHANGES:
# - [2026-11-20T22:40:09Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:40:09Z
# QA_AUDIT: 2026-11-20T22:40:09Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Dict, Mapping, Optional, Sequence, Set, Tuple

from support.lib.lifecycle import singleton
from . import type_link_old, type_link_old_ext


_Subst = Dict[str, type_link_old.TypeTerm]


@dataclass
class _InferContext:
    """Mutable inference context carrying the shared substitution and scoped constraints."""

    module_id: str
    binding_name: str
    impls: Tuple[type_link_old.TraitImpl, ...]
    traits: Mapping[str, type_link_old.TraitDef]
    subst: _Subst
    constraints: list[type_link_old.TraitConstraint]


def _free_vars(term: type_link_old.TypeTerm) -> Set[str]:
    """Collect every type variable name occurring inside a type term."""
    return type_link_old_ext.free_type_vars(term)


def _scheme_free_vars(scheme: type_link_old.Scheme) -> Set[str]:
    """Collect the free type variables of a qualified scheme."""
    return type_link_old_ext.scheme_free_type_vars(scheme)


def _term_key(term: type_link_old.TypeTerm) -> tuple[object, ...]:
    """Build a deterministic sortable structural key for a type term."""
    return type_link_old_ext.type_term_key(term)


def _is_syntactic_value(expr: type_link_old.Expr) -> bool:
    """Report whether an expression is a syntactic value under the value restriction."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_syntactic_value(field) for _, field in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _referenced_names(expr: type_link_old.Expr, bound: Set[str]) -> Set[str]:
    """Collect free variable references of an expression ignoring locally bound names."""
    if isinstance(expr, type_link_old.Var):
        return set() if expr.name in bound else {expr.name}
    if isinstance(expr, type_link_old.Lit):
        return set()
    if isinstance(expr, type_link_old.Lam):
        return _referenced_names(expr.body, bound | {expr.param})
    if isinstance(expr, type_link_old.App):
        return _referenced_names(expr.func, bound) | _referenced_names(expr.arg, bound)
    if isinstance(expr, type_link_old.Let):
        return _referenced_names(expr.value, bound) | _referenced_names(
            expr.body, bound | {expr.name}
        )
    if isinstance(expr, type_link_old.Record):
        result: Set[str] = set()
        for _, field in expr.fields:
            result |= _referenced_names(field, bound)
        return result
    if isinstance(expr, type_link_old.FieldAccess):
        return _referenced_names(expr.target, bound)
    assert isinstance(expr, type_link_old.TraitMethodCall)
    result = _referenced_names(expr.receiver, bound)
    for arg in expr.args:
        result |= _referenced_names(arg, bound)
    return result


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: Dict[str, type_link_old.ModuleDef] = {}
        self._checked: Dict[str, bool] = {}
        self._recheck_counts: Dict[str, int] = {}
        self._digests: Dict[str, tuple[object, ...]] = {}
        self._schemes: Dict[str, Dict[str, type_link_old.Scheme]] = {}
        self._self_dirty: Dict[str, bool] = {}
        self._fresh_counter = 0

    # ------------------------------------------------------------------
    # Registry operations
    # ------------------------------------------------------------------

    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        module_id = module.module_id
        # Reject a module identifier that already exists.
        if module_id in self._modules:
            raise type_link_old.DuplicateModuleError(
                f"module {module_id} is already registered", module_id
            )
        # Reject a module that imports itself.
        if module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                f"module {module_id} imports itself", (module_id,)
            )
        # Reject references to unregistered modules.
        for import_id in module.imports:
            if import_id not in self._modules:
                raise type_link_old.MissingImportError(
                    f"module {module_id} imports unregistered module {import_id}",
                    module_id,
                    import_id,
                )
        # Record the module in an unchecked state with a zero re-check count.
        self._modules[module_id] = module
        self._checked[module_id] = False
        self._recheck_counts[module_id] = 0
        self._self_dirty[module_id] = True

    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        module_id = module.module_id
        # Reject updates to unknown modules.
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        # Validate declared imports against the current workspace.
        for import_id in module.imports:
            if import_id not in self._modules:
                raise type_link_old.MissingImportError(
                    f"module {module_id} imports unregistered module {import_id}",
                    module_id,
                    import_id,
                )
        # Stage the replacement and reject any import cycle before committing.
        staged = dict(self._modules)
        staged[module_id] = module
        self._topological_order(staged)
        self._modules[module_id] = module
        self._checked[module_id] = False
        self._self_dirty[module_id] = True
        # Invalidate transitive dependents without discarding their certified snapshots.
        for dependent in self._transitive_dependents(module_id, self._modules):
            if dependent == module_id:
                continue
            self._checked[dependent] = False
            self._self_dirty[dependent] = False

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        # Reject removals of unknown modules.
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        # Reject removals of modules that a remaining module still imports.
        for other_id, other in self._modules.items():
            if other_id != module_id and module_id in other.imports:
                raise type_link_old.MissingImportError(
                    f"module {other_id} still imports {module_id}",
                    other_id,
                    module_id,
                )
        del self._modules[module_id]
        del self._checked[module_id]
        del self._recheck_counts[module_id]
        self._digests.pop(module_id, None)
        self._schemes.pop(module_id, None)
        self._self_dirty.pop(module_id, None)

    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        # An entirely empty batch commits trivially without running a check pass.
        if not upserts and not removals:
            total = sum(len(module.bindings) for module in self._modules.values())
            return type_link_old.WorkspaceReport((), (), total)
        # Stage a workspace copy so failures leave registered state untouched.
        staged = dict(self._modules)
        survivors = set(staged) - set(removals)
        for remove_id in removals:
            if remove_id not in staged:
                raise type_link_old.UnknownModuleError(
                    f"module {remove_id} is not registered", remove_id
                )
            for survivor_id in sorted(survivors):
                if remove_id in staged[survivor_id].imports:
                    raise type_link_old.MissingImportError(
                        f"module {survivor_id} still imports {remove_id}",
                        survivor_id,
                        remove_id,
                    )
            del staged[remove_id]
        # Apply upserts onto the staged workspace, treating identical replacements as
        # no-ops so a re-upserted unchanged module is skipped by early cutoff.
        changed: list[str] = []
        for module in upserts:
            if staged.get(module.module_id) != module:
                changed.append(module.module_id)
            staged[module.module_id] = module
        # Validate imports and acyclicity of the resulting workspace.
        self._validate_imports(staged)
        self._topological_order(staged)
        checked = {key: value for key, value in self._checked.items() if key in staged}
        counts = {key: value for key, value in self._recheck_counts.items() if key in staged}
        digests = {key: value for key, value in self._digests.items() if key in staged}
        schemes = {key: value for key, value in self._schemes.items() if key in staged}
        self_dirty = {key: value for key, value in self._self_dirty.items() if key in staged}
        for module_id in changed:
            checked[module_id] = False
            checked.setdefault(module_id, False)
        # Invalidate dependents of every changed module, then restore self-dirty flags.
        for module_id in changed:
            for dependent in self._transitive_dependents(module_id, staged):
                if dependent == module_id:
                    continue
                checked[dependent] = False
                self_dirty[dependent] = False
        for module_id in changed:
            self_dirty[module_id] = True
        # Run incremental checking over the isolated snapshot; commit only on success.
        result = self._run_check(staged, checked, counts, digests, schemes, self_dirty)
        new_checked, new_counts, new_digests, new_schemes, report = result
        self._modules = staged
        self._checked = new_checked
        self._recheck_counts = new_counts
        self._digests = new_digests
        self._schemes = new_schemes
        self._self_dirty = {
            key: value for key, value in self_dirty.items() if key in staged
        }
        # A batch reports every exported binding still in the resulting workspace,
        # including modules whose certification was skipped by early cutoff.
        total_bindings = sum(len(module.bindings) for module in staged.values())
        return type_link_old.WorkspaceReport(
            report.checked_modules, report.skipped_modules, total_bindings
        )

    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        result = self._run_check(
            dict(self._modules),
            dict(self._checked),
            dict(self._recheck_counts),
            dict(self._digests),
            dict(self._schemes),
            dict(self._self_dirty),
        )
        new_checked, new_counts, new_digests, new_schemes, report = result
        self._checked = new_checked
        self._recheck_counts = new_counts
        self._digests = new_digests
        self._schemes = new_schemes
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        # Reject queries against unknown modules.
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        # Reject queries against modules without a certified state.
        if not self._checked[module_id]:
            raise type_link_old.TypeCheckError(
                f"module {module_id} is not checked", module_id, binding_name
            )
        # Reject queries for bindings absent from the certified snapshot.
        if binding_name not in self._schemes[module_id]:
            raise type_link_old.TypeCheckError(
                f"binding {binding_name} is absent from module {module_id}",
                module_id,
                binding_name,
            )
        return self._schemes[module_id][binding_name]

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        # Reject resolution against unknown modules.
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                f"module {module_id} is not registered", module_id
            )
        closure = self._closure(module_id, self._modules)
        traits = self._visible_traits(closure, self._modules)
        # Reject traits that the querying module cannot see.
        if trait_name not in traits:
            raise type_link_old.TraitCoherenceError(
                f"trait {trait_name} is not visible from module {module_id}",
                module_id,
                trait_name,
            )
        impls = self._visible_impls(closure, self._modules)
        # Normalize associated-type projections through the visible implementations.
        normalized_target = self._resolve(target_type, {}, impls, module_id)
        # A projection that did not normalize through a visible implementation
        # cannot select an implementation by instantiating a head variable.
        if isinstance(normalized_target, type_link_old.TProj):
            raise type_link_old.TraitCoherenceError(
                f"projection on {normalized_target.trait_name} does not normalize",
                module_id,
                normalized_target.trait_name,
            )
        matches: list[type_link_old.TraitImpl] = []
        for impl in impls:
            if impl.trait_name != trait_name:
                continue
            fresh = self._freshen_impl(impl)
            # Normalize each candidate head too, so a projection-headed
            # implementation can match an already normalized target type.
            normalized_head = self._resolve(fresh.head, {}, impls, module_id)
            if isinstance(normalized_head, type_link_old.TProj):
                continue
            if self._match(normalized_head, normalized_target, {}) is not None:
                matches.append(impl)
        # Reject ambiguous or absent implementations.
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                f"trait {trait_name} has {len(matches)} matching implementations",
                module_id,
                trait_name,
            )
        return matches[0]

    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules))

    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked[module_id]

    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._recheck_counts[module_id]

    # ------------------------------------------------------------------
    # Workspace traversal and incremental checking
    # ------------------------------------------------------------------

    def _validate_imports(self, modules: Mapping[str, type_link_old.ModuleDef]) -> None:
        """Raise when a module in the workspace declares an unregistered import."""
        for module_id in sorted(modules):
            for import_id in modules[module_id].imports:
                if import_id not in modules:
                    raise type_link_old.MissingImportError(
                        f"module {module_id} imports unregistered module {import_id}",
                        module_id,
                        import_id,
                    )

    def _topological_order(
        self, modules: Mapping[str, type_link_old.ModuleDef]
    ) -> Tuple[str, ...]:
        """Return modules in dependency-first order, rejecting import cycles."""
        state: Dict[str, int] = {}
        stack: list[str] = []
        order: list[str] = []

        def visit(module_id: str) -> None:
            if state.get(module_id) == 2:
                return
            # A back edge closes a dependency cycle.
            if state.get(module_id) == 1:
                index = stack.index(module_id)
                raise type_link_old.ModuleDependencyCycleError(
                    f"module import cycle through {module_id}",
                    tuple(stack[index:]),
                )
            state[module_id] = 1
            stack.append(module_id)
            for import_id in modules[module_id].imports:
                visit(import_id)
            stack.pop()
            state[module_id] = 2
            order.append(module_id)

        for module_id in sorted(modules):
            visit(module_id)
        return tuple(order)

    def _closure(
        self, module_id: str, modules: Mapping[str, type_link_old.ModuleDef]
    ) -> Tuple[str, ...]:
        """Return the module plus its transitive import closure in sorted order."""
        seen: Set[str] = set()
        pending = [module_id]
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            pending.extend(modules[current].imports)
        return tuple(sorted(seen))

    def _transitive_dependents(
        self, module_id: str, modules: Mapping[str, type_link_old.ModuleDef]
    ) -> Set[str]:
        """Return every module that directly or indirectly imports module_id."""
        result: Set[str] = {module_id}
        frontier = [module_id]
        while frontier:
            current = frontier.pop()
            for other_id in sorted(modules):
                if other_id in result:
                    continue
                if current in modules[other_id].imports:
                    result.add(other_id)
                    frontier.append(other_id)
        return result

    def _run_check(
        self,
        modules: Dict[str, type_link_old.ModuleDef],
        checked: Dict[str, bool],
        counts: Dict[str, int],
        digests: Dict[str, tuple[object, ...]],
        schemes: Dict[str, Dict[str, type_link_old.Scheme]],
        self_dirty: Dict[str, bool],
    ) -> tuple[
        Dict[str, bool],
        Dict[str, int],
        Dict[str, tuple[object, ...]],
        Dict[str, Dict[str, type_link_old.Scheme]],
        type_link_old.WorkspaceReport,
    ]:
        """Check unchecked modules on a staged snapshot and report the pass."""
        new_checked = dict(checked)
        new_counts = dict(counts)
        new_digests = dict(digests)
        new_schemes = dict(schemes)
        order = self._topological_order(modules)
        affected: Set[str] = set()
        forced: Set[str] = set()
        checked_ids: list[str] = []
        skipped_ids: list[str] = []
        total_bindings = 0
        for module_id in order:
            module = modules[module_id]
            # Early cutoff keeps dependents certified when no upstream digest changed.
            needs_check = module_id in forced or (
                not new_checked.get(module_id, False)
                and (
                    self_dirty.get(module_id, False)
                    or module_id not in new_digests
                    or any(import_id in affected for import_id in module.imports)
                )
            )
            if not needs_check:
                new_checked[module_id] = True
                skipped_ids.append(module_id)
                continue
            closure = self._closure(module_id, modules)
            self._check_coherence(module_id, modules, closure)
            imported_schemes: Dict[str, type_link_old.Scheme] = {}
            for import_id in module.imports:
                imported_schemes.update(new_schemes.get(import_id, {}))
            binding_schemes = self._infer_module(module, imported_schemes, modules, closure)
            digest = self._export_digest(module, binding_schemes)
            previous = new_digests.get(module_id)
            new_checked[module_id] = True
            # A pass that reproduces the certified exported digest is not a re-check.
            if previous is None or digest != previous:
                new_counts[module_id] = new_counts.get(module_id, 0) + 1
            new_schemes[module_id] = binding_schemes
            checked_ids.append(module_id)
            total_bindings += len(module.bindings)
            # Trait declarations and implementations are visible transitively, so
            # any change to them forces every transitive dependent to re-check.
            if previous is not None and (
                digest[2] != previous[2] or digest[3] != previous[3]
            ):
                forced |= self._transitive_dependents(module_id, modules)
            # Only a changed exported digest invalidates direct dependents otherwise.
            if digest != previous:
                new_digests[module_id] = digest
                affected.add(module_id)
        report = type_link_old.WorkspaceReport(
            tuple(checked_ids), tuple(skipped_ids), total_bindings
        )
        return new_checked, new_counts, new_digests, new_schemes, report

    def _visible_traits(
        self, closure: Sequence[str], modules: Mapping[str, type_link_old.ModuleDef]
    ) -> Dict[str, type_link_old.TraitDef]:
        """Collect the trait declarations visible across a module closure."""
        traits: Dict[str, type_link_old.TraitDef] = {}
        for module_id in closure:
            for trait in modules[module_id].traits:
                traits[trait.name] = trait
        return traits

    def _visible_impls(
        self, closure: Sequence[str], modules: Mapping[str, type_link_old.ModuleDef]
    ) -> Tuple[type_link_old.TraitImpl, ...]:
        """Collect the trait implementations visible across a module closure."""
        impls: list[type_link_old.TraitImpl] = []
        for module_id in closure:
            impls.extend(modules[module_id].impls)
        return tuple(impls)

    # ------------------------------------------------------------------
    # Fresh variables, substitution, and matching
    # ------------------------------------------------------------------

    def _fresh(self) -> type_link_old.TVar:
        """Allocate a fresh unification variable."""
        self._fresh_counter += 1
        return type_link_old.TVar(f"_v{self._fresh_counter}")

    def _substitute(
        self, term: type_link_old.TypeTerm, mapping: Mapping[str, type_link_old.TypeTerm]
    ) -> type_link_old.TypeTerm:
        """Replace type variables according to a variable mapping."""
        return type_link_old_ext.apply_substitution(term, mapping)

    def _freshen_impl(self, impl: type_link_old.TraitImpl) -> type_link_old.TraitImpl:
        """Freshen every type variable in a trait implementation."""
        return type_link_old_ext.freshen_impl(impl)

    def _match(
        self,
        pattern: type_link_old.TypeTerm,
        term: type_link_old.TypeTerm,
        bindings: Mapping[str, type_link_old.TypeTerm],
    ) -> Optional[Dict[str, type_link_old.TypeTerm]]:
        """One-way pattern match a trait head against a target type term."""
        return type_link_old_ext.match_head(pattern, term, bindings)

    # ------------------------------------------------------------------
    # Substitution resolution and unification
    # ------------------------------------------------------------------

    def _resolve(
        self,
        term: type_link_old.TypeTerm,
        subst: Mapping[str, type_link_old.TypeTerm],
        impls: Sequence[type_link_old.TraitImpl],
        module_id: str,
        active: frozenset[tuple[object, ...]] = frozenset(),
    ) -> type_link_old.TypeTerm:
        """Apply a substitution and normalize associated type projections."""
        return type_link_old_ext.resolve_term(term, subst, impls, module_id, active)

    def _unify(
        self,
        left: type_link_old.TypeTerm,
        right: type_link_old.TypeTerm,
        subst: Mapping[str, type_link_old.TypeTerm],
        impls: Sequence[type_link_old.TraitImpl],
        module_id: str,
    ) -> Optional[Dict[str, type_link_old.TypeTerm]]:
        """Unify two type terms, returning the extended substitution on success."""
        return type_link_old_ext.unify(left, right, subst, impls, module_id)

    # ------------------------------------------------------------------
    # Trait coherence verification
    # ------------------------------------------------------------------

    def _check_record_fields(
        self, term: type_link_old.TypeTerm, module_id: str, trait_name: str
    ) -> None:
        """Reject record terms with duplicate field names anywhere in a trait artifact."""
        if not type_link_old_ext.record_fields_distinct(term):
            raise type_link_old.TraitCoherenceError(
                f"trait {trait_name} contains a record with duplicate fields",
                module_id,
                trait_name,
            )

    def _super_trait_closure(
        self, trait_name: str, traits: Mapping[str, type_link_old.TraitDef]
    ) -> Set[str]:
        """Return every transitive supertrait of a visible trait."""
        result: Set[str] = set()
        pending = list(traits[trait_name].supertraits)
        while pending:
            current = pending.pop()
            if current in result:
                continue
            result.add(current)
            pending.extend(traits[current].supertraits)
        return result

    def _check_coherence(
        self,
        module_id: str,
        modules: Mapping[str, type_link_old.ModuleDef],
        closure: Sequence[str],
    ) -> None:
        """Verify trait coherence, orphan legality, supertrait entailment, and non-overlap."""
        traits = self._visible_traits(closure, modules)
        impls = self._visible_impls(closure, modules)
        # Supertrait edges across visible traits must be strictly acyclic.
        visited: Set[str] = set()
        path: list[str] = []
        on_path: Set[str] = set()

        def visit(trait_name: str) -> None:
            if trait_name in visited:
                return
            if trait_name in on_path:
                raise type_link_old.TraitCoherenceError(
                    f"supertrait cycle through {trait_name}", module_id, trait_name
                )
            if trait_name not in traits:
                raise type_link_old.TraitCoherenceError(
                    f"supertrait {trait_name} is not visible", module_id, trait_name
                )
            on_path.add(trait_name)
            path.append(trait_name)
            for super_name in traits[trait_name].supertraits:
                visit(super_name)
            path.pop()
            on_path.remove(trait_name)
            visited.add(trait_name)

        for trait_name in sorted(traits):
            visit(trait_name)
        # Trait member names must be unique and record signatures well formed.
        for trait in traits.values():
            method_names = [method.name for method in trait.methods]
            if len(method_names) != len(set(method_names)):
                raise type_link_old.TraitCoherenceError(
                    f"trait {trait.name} declares duplicate methods",
                    module_id,
                    trait.name,
                )
            if len(trait.assoc_types) != len(set(trait.assoc_types)):
                raise type_link_old.TraitCoherenceError(
                    f"trait {trait.name} declares duplicate associated types",
                    module_id,
                    trait.name,
                )
            for method in trait.methods:
                for param in method.params:
                    self._check_record_fields(param, module_id, trait.name)
                self._check_record_fields(method.ret, module_id, trait.name)
        # Bounded implementation well-formedness and orphan legality.
        for owner_id in closure:
            owner = modules[owner_id]
            local_traits = {trait.name for trait in owner.traits}
            for impl in owner.impls:
                trait = traits.get(impl.trait_name)
                if trait is None:
                    raise type_link_old.TraitCoherenceError(
                        f"implementation references invisible trait {impl.trait_name}",
                        module_id,
                        impl.trait_name,
                    )
                self._check_record_fields(impl.head, module_id, impl.trait_name)
                assoc_names = [name for name, _ in impl.assoc_bindings]
                if len(assoc_names) != len(set(assoc_names)):
                    raise type_link_old.TraitCoherenceError(
                        f"implementation of {impl.trait_name} repeats associated bindings",
                        module_id,
                        impl.trait_name,
                    )
                if set(assoc_names) != set(trait.assoc_types):
                    raise type_link_old.TraitCoherenceError(
                        f"implementation of {impl.trait_name} binds mismatched associated types",
                        module_id,
                        impl.trait_name,
                    )
                for name, value in impl.assoc_bindings:
                    self._check_record_fields(value, module_id, impl.trait_name)
                for constraint in impl.bounds:
                    if constraint.trait_name not in traits:
                        raise type_link_old.TraitCoherenceError(
                            f"implementation bound references invisible trait {constraint.trait_name}",
                            module_id,
                            impl.trait_name,
                        )
                    self._check_record_fields(
                        constraint.target, module_id, impl.trait_name
                    )
                    if not _free_vars(constraint.target) <= _free_vars(impl.head):
                        raise type_link_old.TraitCoherenceError(
                            f"implementation bound escapes the head of {impl.trait_name}",
                            module_id,
                            impl.trait_name,
                        )
                # Orphan legality: the trait or the head constructor must be local.
                if impl.trait_name not in local_traits:
                    if not (
                        isinstance(impl.head, type_link_old.TCon)
                        and impl.head.name in owner.type_decls
                    ):
                        raise type_link_old.TraitCoherenceError(
                            f"orphan implementation of {impl.trait_name}",
                            module_id,
                            impl.trait_name,
                        )
                # Normalizing every implementation artifact rejects cyclic projections.
                self._resolve(impl.head, {}, impls, module_id)
                for constraint in impl.bounds:
                    self._resolve(constraint.target, {}, impls, module_id)
                for _, value in impl.assoc_bindings:
                    self._resolve(value, {}, impls, module_id)
        # Every implementation's supertraits must admit a visible matching
        # implementation whose instantiated bounds the implementation's own
        # bounds entail.
        for impl in impls:
            for super_name in sorted(
                self._super_trait_closure(impl.trait_name, traits)
            ):
                candidates = [
                    candidate
                    for candidate in impls
                    if candidate.trait_name == super_name
                ]
                entailed = False
                for candidate in candidates:
                    fresh = self._freshen_impl(candidate)
                    bindings = self._match(fresh.head, impl.head, {})
                    if bindings is None:
                        continue
                    if all(
                        self._constraint_entailed(
                            type_link_old.TraitConstraint(
                                bound.trait_name,
                                self._substitute(bound.target, bindings),
                            ),
                            impl.bounds,
                            impls,
                            traits,
                            module_id,
                            frozenset(),
                        )
                        for bound in fresh.bounds
                    ):
                        entailed = True
                        break
                if not entailed:
                    raise type_link_old.TraitCoherenceError(
                        f"missing entailed supertrait implementation of {super_name}",
                        module_id,
                        impl.trait_name,
                    )
        # Distinct implementations of the same trait must not overlap.
        by_trait: Dict[str, list[type_link_old.TraitImpl]] = {}
        for impl in impls:
            by_trait.setdefault(impl.trait_name, []).append(impl)
        for trait_name in sorted(by_trait):
            group = by_trait[trait_name]
            for first in range(len(group)):
                for second in range(first + 1, len(group)):
                    left = self._freshen_impl(group[first])
                    right = self._freshen_impl(group[second])
                    if (
                        self._unify(left.head, right.head, {}, impls, module_id)
                        is not None
                    ):
                        raise type_link_old.TraitCoherenceError(
                            f"overlapping implementations of {trait_name}",
                            module_id,
                            trait_name,
                        )

    def _constraint_entailed(
        self,
        required: type_link_old.TraitConstraint,
        assumed: Sequence[type_link_old.TraitConstraint],
        impls: Sequence[type_link_old.TraitImpl],
        traits: Mapping[str, type_link_old.TraitDef],
        module_id: str,
        active: frozenset[tuple[object, ...]],
    ) -> bool:
        """Report whether a required trait constraint is entailed by bounds or impls."""
        key: tuple[object, ...] = (
            required.trait_name,
            _term_key(required.target),
        )
        # A repeated requirement closes a recursive discharge cycle.
        if key in active:
            return True
        # An assumed bound satisfies the requirement through supertrait closure.
        for bound in assumed:
            if bound.trait_name == required.trait_name or (
                required.trait_name
                in self._super_trait_closure(bound.trait_name, traits)
            ):
                if self._match(bound.target, required.target, {}) is not None:
                    return True
        # A concrete requirement is discharged through a matching visible implementation.
        for impl in impls:
            if impl.trait_name != required.trait_name:
                continue
            fresh = self._freshen_impl(impl)
            bindings = self._match(fresh.head, required.target, {})
            if bindings is None:
                continue
            if all(
                self._constraint_entailed(
                    type_link_old.TraitConstraint(
                        bound.trait_name,
                        self._substitute(bound.target, bindings),
                    ),
                    assumed,
                    impls,
                    traits,
                    module_id,
                    active | frozenset({key}),
                )
                for bound in fresh.bounds
            ):
                return True
        return False

    # ------------------------------------------------------------------
    # Scheme generalization and canonicalization
    # ------------------------------------------------------------------

    def _generalize(
        self,
        body: type_link_old.TypeTerm,
        constraints: Sequence[type_link_old.TraitConstraint],
        environment_vars: Set[str],
        module_id: str,
        binding_name: str,
        impls: Sequence[type_link_old.TraitImpl],
        traits: Mapping[str, type_link_old.TraitDef],
        subst: Mapping[str, type_link_old.TypeTerm],
        generalize: bool = True,
    ) -> type_link_old.Scheme:
        """Reduce constraints and quantify the principal scheme of an inferred type."""
        resolved_body = self._resolve(body, subst, impls, module_id)
        resolved_constraints = [
            type_link_old.TraitConstraint(
                constraint.trait_name,
                self._resolve(constraint.target, subst, impls, module_id),
            )
            for constraint in constraints
        ]
        body_vars = _free_vars(resolved_body)
        constraint_vars: Set[str] = set()
        for constraint in resolved_constraints:
            constraint_vars |= _free_vars(constraint.target)
        candidates = (body_vars | constraint_vars) - environment_vars
        # Expansive top-level bindings may not leave free type variables behind.
        if not generalize:
            if candidates:
                raise type_link_old.TypeCheckError(
                    f"expansive binding {binding_name} leaves free type variables",
                    module_id,
                    binding_name,
                )
            quantified: Set[str] = set()
        else:
            ambiguous = candidates - body_vars
            # Constraints may not quantify variables absent from the generalized body.
            if ambiguous:
                offending = next(
                    constraint.trait_name
                    for constraint in resolved_constraints
                    if _free_vars(constraint.target) & ambiguous
                )
                raise type_link_old.TraitCoherenceError(
                    f"generalized constraint is ambiguous in binding {binding_name}",
                    module_id,
                    offending,
                )
            quantified = candidates
        kept: list[type_link_old.TraitConstraint] = []
        for constraint in resolved_constraints:
            target = constraint.target
            if isinstance(target, type_link_old.TVar):
                # Variable constraints are retained for call sites to discharge.
                kept.append(constraint)
                continue
            # Concrete constraints must reduce against a visible implementation.
            if not self._constraint_entailed(
                constraint, (), impls, traits, module_id, frozenset()
            ):
                raise type_link_old.TraitCoherenceError(
                    f"no implementation satisfies constraint {constraint.trait_name}",
                    module_id,
                    constraint.trait_name,
                )
        kept = self._reduce_constraints(kept, traits)
        return self._normalize_scheme(
            type_link_old.Scheme(tuple(quantified), resolved_body, tuple(kept))
        )

    def _reduce_constraints(
        self,
        constraints: Sequence[type_link_old.TraitConstraint],
        traits: Mapping[str, type_link_old.TraitDef],
    ) -> list[type_link_old.TraitConstraint]:
        """Drop duplicate and redundant supertrait constraints on the same variable."""
        retained: list[type_link_old.TraitConstraint] = []
        for position, constraint in enumerate(constraints):
            assert isinstance(constraint.target, type_link_old.TVar)
            redundant = False
            for other_position, other in enumerate(constraints):
                if other_position == position:
                    continue
                assert isinstance(other.target, type_link_old.TVar)
                if other.target.name != constraint.target.name:
                    continue
                if constraint.trait_name == other.trait_name:
                    # Keep only the first occurrence of an exact duplicate.
                    if other_position < position:
                        redundant = True
                        break
                    continue
                if constraint.trait_name in self._super_trait_closure(
                    other.trait_name, traits
                ):
                    redundant = True
                    break
            if not redundant:
                retained.append(constraint)
        return retained

    def _normalize_scheme(self, scheme: type_link_old.Scheme) -> type_link_old.Scheme:
        """Canonicalize record fields, constraints, and quantified variable names."""
        return type_link_old_ext.alpha_normalize_scheme(scheme)

    def _canonical_term(self, term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        """Sort record fields recursively for canonical comparison."""
        return type_link_old_ext.canonicalize_record_fields(term)

    def _instantiate(
        self, scheme: type_link_old.Scheme, context: _InferContext
    ) -> type_link_old.TypeTerm:
        """Instantiate a scheme with fresh variables and emit its constraints."""
        body, constraints = type_link_old_ext.instantiate(scheme)
        context.constraints.extend(constraints)
        return body

    def _environment_vars(self, environment: Mapping[str, type_link_old.Scheme]) -> Set[str]:
        """Collect the free type variables of an inference environment."""
        result: Set[str] = set()
        for scheme in environment.values():
            result |= _scheme_free_vars(scheme)
        return result

    def _unify_or_raise(
        self,
        left: type_link_old.TypeTerm,
        right: type_link_old.TypeTerm,
        context: _InferContext,
        message: str,
    ) -> None:
        """Unify two terms inside an inference context, reporting type errors."""
        unified = self._unify(
            left, right, context.subst, context.impls, context.module_id
        )
        if unified is None:
            raise type_link_old.TypeCheckError(
                message, context.module_id, context.binding_name
            )
        context.subst = unified

    # ------------------------------------------------------------------
    # Expression inference
    # ------------------------------------------------------------------

    def _infer_expr(
        self,
        expr: type_link_old.Expr,
        environment: Mapping[str, type_link_old.Scheme],
        context: _InferContext,
    ) -> type_link_old.TypeTerm:
        """Infer the type of an expression under an environment and context."""
        if isinstance(expr, type_link_old.Var):
            scheme = environment.get(expr.name)
            if scheme is None:
                raise type_link_old.TypeCheckError(
                    f"unbound variable {expr.name}",
                    context.module_id,
                    context.binding_name,
                )
            return self._instantiate(scheme, context)
        if isinstance(expr, type_link_old.Lit):
            return type_link_old.TCon(expr.kind)
        if isinstance(expr, type_link_old.Lam):
            param_type = self._fresh()
            inner = dict(environment)
            inner[expr.param] = type_link_old.Scheme((), param_type)
            body_type = self._infer_expr(expr.body, inner, context)
            return type_link_old.TFun(param_type, body_type)
        if isinstance(expr, type_link_old.App):
            func_type = self._infer_expr(expr.func, environment, context)
            arg_type = self._infer_expr(expr.arg, environment, context)
            result_type = self._fresh()
            self._unify_or_raise(
                func_type,
                type_link_old.TFun(arg_type, result_type),
                context,
                "function application type mismatch",
            )
            return result_type
        if isinstance(expr, type_link_old.Let):
            mark = len(context.constraints)
            value_type = self._infer_expr(expr.value, environment, context)
            local_constraints = list(context.constraints[mark:])
            del context.constraints[mark:]
            inner = dict(environment)
            if _is_syntactic_value(expr.value):
                inner[expr.name] = self._generalize(
                    value_type,
                    local_constraints,
                    self._environment_vars(environment),
                    context.module_id,
                    context.binding_name,
                    context.impls,
                    context.traits,
                    context.subst,
                )
            else:
                inner[expr.name] = type_link_old.Scheme(
                    (),
                    self._resolve(
                        value_type, context.subst, context.impls, context.module_id
                    ),
                )
            return self._infer_expr(expr.body, inner, context)
        if isinstance(expr, type_link_old.Record):
            names = [name for name, _ in expr.fields]
            if len(names) != len(set(names)):
                raise type_link_old.TypeCheckError(
                    "record literal repeats a field name",
                    context.module_id,
                    context.binding_name,
                )
            fields = tuple(
                (name, self._infer_expr(field, environment, context))
                for name, field in expr.fields
            )
            return type_link_old.TRecord(fields)
        if isinstance(expr, type_link_old.FieldAccess):
            target_type = self._infer_expr(expr.target, environment, context)
            resolved = self._resolve(
                target_type, context.subst, context.impls, context.module_id
            )
            if isinstance(resolved, type_link_old.TRecord):
                for name, field_type in resolved.fields:
                    if name == expr.field_name:
                        return field_type
                raise type_link_old.TypeCheckError(
                    f"record has no field {expr.field_name}",
                    context.module_id,
                    context.binding_name,
                )
            if isinstance(resolved, type_link_old.TVar):
                field_type = self._fresh()
                self._unify_or_raise(
                    target_type,
                    type_link_old.TRecord(((expr.field_name, field_type),)),
                    context,
                    "field access requires a record argument",
                )
                return field_type
            raise type_link_old.TypeCheckError(
                "field access requires a record argument",
                context.module_id,
                context.binding_name,
            )
        assert isinstance(expr, type_link_old.TraitMethodCall)
        return self._infer_trait_call(expr, environment, context)

    def _infer_trait_call(
        self,
        expr: type_link_old.TraitMethodCall,
        environment: Mapping[str, type_link_old.Scheme],
        context: _InferContext,
    ) -> type_link_old.TypeTerm:
        """Infer a trait method dispatch expression."""
        trait = context.traits.get(expr.trait_name)
        if trait is None:
            raise type_link_old.TypeCheckError(
                f"trait {expr.trait_name} is not visible",
                context.module_id,
                context.binding_name,
            )
        method = next(
            (candidate for candidate in trait.methods if candidate.name == expr.method_name),
            None,
        )
        if method is None:
            raise type_link_old.TypeCheckError(
                f"trait {expr.trait_name} has no method {expr.method_name}",
                context.module_id,
                context.binding_name,
            )
        receiver_type = self._infer_expr(expr.receiver, environment, context)
        resolved_receiver = self._resolve(
            receiver_type, context.subst, context.impls, context.module_id
        )
        # A variable receiver defers implementation selection to generalization.
        satisfied = isinstance(resolved_receiver, type_link_old.TVar)
        for impl in context.impls:
            if impl.trait_name != expr.trait_name:
                continue
            fresh = self._freshen_impl(impl)
            if self._match(fresh.head, resolved_receiver, {}) is not None:
                satisfied = True
                break
        if not satisfied:
            raise type_link_old.TypeCheckError(
                f"no visible implementation of {expr.trait_name}",
                context.module_id,
                context.binding_name,
            )
        if len(expr.args) != len(method.params):
            raise type_link_old.TypeCheckError(
                f"trait method {expr.method_name} receives the wrong argument count",
                context.module_id,
                context.binding_name,
            )
        context.constraints.append(
            type_link_old.TraitConstraint(expr.trait_name, receiver_type)
        )
        mapping = {trait.type_param: receiver_type}
        for arg, declared in zip(expr.args, method.params):
            arg_type = self._infer_expr(arg, environment, context)
            self._unify_or_raise(
                arg_type,
                self._substitute(declared, mapping),
                context,
                f"trait method {expr.method_name} argument mismatch",
            )
        return self._substitute(method.ret, mapping)

    # ------------------------------------------------------------------
    # Module inference and signature digests
    # ------------------------------------------------------------------

    def _binding_components(
        self, bindings: Sequence[type_link_old.BindingDef]
    ) -> list[tuple[str, ...]]:
        """Partition bindings into dependency-first strongly connected components."""
        names = {binding.name for binding in bindings}
        graph: Dict[str, list[str]] = {}
        for binding in bindings:
            references = _referenced_names(binding.expr, set())
            graph[binding.name] = sorted(references & names)
        index: Dict[str, int] = {}
        low: Dict[str, int] = {}
        stack: list[str] = []
        on_stack: Set[str] = set()
        components: list[tuple[str, ...]] = []
        counter = 0

        def strongconnect(name: str) -> None:
            nonlocal counter
            index[name] = counter
            low[name] = counter
            counter += 1
            stack.append(name)
            on_stack.add(name)
            for dependency in graph[name]:
                if dependency not in index:
                    strongconnect(dependency)
                    low[name] = min(low[name], low[dependency])
                elif dependency in on_stack:
                    low[name] = min(low[name], index[dependency])
            if low[name] == index[name]:
                members: list[str] = []
                while True:
                    member = stack.pop()
                    on_stack.remove(member)
                    members.append(member)
                    if member == name:
                        break
                components.append(tuple(sorted(members)))

        for name in sorted(names):
            if name not in index:
                strongconnect(name)
        return components

    def _infer_module(
        self,
        module: type_link_old.ModuleDef,
        imported_schemes: Mapping[str, type_link_old.Scheme],
        modules: Mapping[str, type_link_old.ModuleDef],
        closure: Sequence[str],
    ) -> Dict[str, type_link_old.Scheme]:
        """Infer and generalize the principal schemes of a module's bindings."""
        binding_names = [binding.name for binding in module.bindings]
        if len(binding_names) != len(set(binding_names)):
            duplicate = next(
                name
                for name in binding_names
                if binding_names.count(name) > 1
            )
            raise type_link_old.TypeCheckError(
                f"module {module.module_id} repeats binding {duplicate}",
                module.module_id,
                duplicate,
            )
        traits = self._visible_traits(closure, modules)
        impls = self._visible_impls(closure, modules)
        environment: Dict[str, type_link_old.Scheme] = dict(imported_schemes)
        schemes: Dict[str, type_link_old.Scheme] = {}
        subst: _Subst = {}
        for component in self._binding_components(module.bindings):
            environment_vars = self._environment_vars(environment)
            placeholders: Dict[str, type_link_old.TypeTerm] = {}
            component_environment = dict(environment)
            component_bindings = {
                binding.name: binding
                for binding in module.bindings
                if binding.name in component
            }
            for name in component:
                placeholder = self._fresh()
                placeholders[name] = placeholder
                component_environment[name] = type_link_old.Scheme((), placeholder)
            inferred: Dict[str, tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]] = {}
            for name in component:
                binding = component_bindings[name]
                context = _InferContext(
                    module.module_id, name, impls, traits, subst, []
                )
                inferred_type = self._infer_expr(
                    binding.expr, component_environment, context
                )
                self._unify_or_raise(
                    inferred_type,
                    placeholders[name],
                    context,
                    "recursive binding type mismatch",
                )
                subst = context.subst
                inferred[name] = (inferred_type, context.constraints)
            for name in component:
                inferred_type, constraints = inferred[name]
                is_value = _is_syntactic_value(component_bindings[name].expr)
                scheme = self._generalize(
                    inferred_type,
                    constraints,
                    environment_vars,
                    module.module_id,
                    name,
                    impls,
                    traits,
                    subst,
                    generalize=is_value,
                )
                schemes[name] = scheme
                environment[name] = scheme
        return schemes

    def _export_digest(
        self, module: type_link_old.ModuleDef, schemes: Mapping[str, type_link_old.Scheme]
    ) -> tuple[object, ...]:
        """Compute the canonical exported signature digest of a checked module."""
        binding_entries = tuple(
            sorted(
                (
                    (name, self._scheme_key(scheme))
                    for name, scheme in schemes.items()
                ),
                key=lambda item: item[0],
            )
        )
        type_decls = tuple(sorted(set(module.type_decls)))
        trait_entries = tuple(
            sorted(self._trait_key(trait) for trait in module.traits)
        )
        impl_entries = tuple(
            sorted(
                (
                    (impl.trait_name, _term_key(self._alpha_normalize(impl.head)))
                    for impl in module.impls
                ),
                key=lambda item: item[0],
            )
        )
        return (binding_entries, type_decls, trait_entries, impl_entries)

    def _scheme_key(self, scheme: type_link_old.Scheme) -> tuple[object, ...]:
        """Build a structural digest key for a canonical scheme."""
        return (
            scheme.quantified,
            _term_key(scheme.body),
            tuple(
                (constraint.trait_name, _term_key(constraint.target))
                for constraint in scheme.constraints
            ),
        )

    def _trait_key(self, trait: type_link_old.TraitDef) -> tuple[object, ...]:
        """Build a structural digest key for a canonical trait declaration."""
        method_entries = tuple(
            sorted(
                (
                    (
                        method.name,
                        tuple(
                            _term_key(self._canonical_term(param))
                            for param in method.params
                        ),
                        _term_key(self._canonical_term(method.ret)),
                    )
                    for method in trait.methods
                ),
                key=lambda item: item[0],
            )
        )
        return (
            trait.name,
            trait.type_param,
            tuple(sorted(set(trait.supertraits))),
            method_entries,
            tuple(sorted(set(trait.assoc_types))),
        )

    def _alpha_normalize(self, term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        """Rename type variables in first-appearance pre-order for canonical comparison."""
        return type_link_old_ext.alpha_normalize_term(term)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:41:01Z
# LAST_CHANGED: 2026-11-20T22:40:09Z
# CHANGES:
# - [2026-11-20T22:40:09Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:40:09Z
# CROSS_QA_AUDIT: 2026-11-20T22:41:01Z
# QA_AUDIT: 2026-11-20T22:40:09Z
# TEST_REQ_AUDIT: 2026-11-20T22:40:14Z
# --- END AUTOFAB METADATA ---

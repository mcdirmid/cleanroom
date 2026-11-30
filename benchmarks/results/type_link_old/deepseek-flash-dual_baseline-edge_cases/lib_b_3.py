# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261121_031603_deepseek-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-21T03:16:03.920295+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_baseline
# Harness: dsh
# Run Index: 3
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 842,132
#   Cached Inbound Tokens:   104,286,592
#   Outbound Tokens:         667,182
#   Total Tokens:            105,795,906
#   Financial Cost ($USD):   $0.8395
#   Wall Clock Duration:     3236.34s
#   Step Latencies (s):      [127.9, 178.3, 672.9, 944.5, 103.9, 79.2, 76.8, 128.1, 200.4, 95.2, 74.1, 84.6, 84.6, 73.7, 52.6, 52.5, 202.7, 53.4, 279.2, 74.9, 213.1, 159.2, 127.6, 188.2, 76.9, 95.9, 74.6, 68.6, 63.5, 87.4, 44.7, 74.4, 52.9, 42.0, 23.4, 84.8, 42.0, 42.0, 95.5, 63.7, 42.1, 23.3, 22.6]
#   Role Execution Rounds:   cross_qa_a: 5, cross_qa_b: 8, dual_baseline_a: 10, dual_baseline_b: 5, dual_spec_qa_a: 10, dual_spec_qa_b: 4, edge_cases: 1 (Total: 43)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       227
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Runtime library for incremental Hindley-Milner type checking and linking."""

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
# LAST_CLEANED: 2026-11-21T03:58:53Z
# LAST_CHANGED: 2026-11-21T03:58:53Z
# CHANGES:
# - [2026-11-21T03:58:53Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T03:58:53Z
# QA_AUDIT: 2026-11-21T03:58:53Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""External mechanics for incremental Hindley-Milner type checking and linking.

Implements substitution, structural unification with occurs checking, free
variable collection, freshening and instantiation, Tarjan SCC partitioning,
constraint reduction, canonical alpha-normalization, visibility closure
collection, and exported signature digest construction.
"""

from __future__ import annotations

from hashlib import sha256
from typing import Mapping, Sequence

from support.lib.framework import unreachable

from .type_link_old import (
    App,
    BindingDef,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    ModuleDef,
    Record,
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitCoherenceError,
    TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeTerm,
    Var,
)


def free_type_vars(term: TypeTerm) -> frozenset[str]:
    """Collect the names of all free type variables occurring in a term."""

    if isinstance(term, TVar):
        return frozenset((term.name,))
    if isinstance(term, TCon):
        variables: set[str] = set()
        for argument in term.args:
            variables.update(free_type_vars(argument))
        return frozenset(variables)
    if isinstance(term, TFun):
        return free_type_vars(term.param) | free_type_vars(term.ret)
    if isinstance(term, TRecord):
        variables = set()
        for _, field_type in term.fields:
            variables.update(free_type_vars(field_type))
        return frozenset(variables)
    if isinstance(term, TProj):
        return free_type_vars(term.target)
    return unreachable("every type term variant is handled")


def contains_free_var(term: TypeTerm, name: str) -> bool:
    """Return whether a type term mentions the free variable name."""

    return name in free_type_vars(term)


def substitute(term: TypeTerm, substitutions: Mapping[str, TypeTerm]) -> TypeTerm:
    """Distribute a variable-to-term substitution homomorphically over a term."""

    if isinstance(term, TVar):
        replacement = substitutions.get(term.name)
        if replacement is None or replacement == term:
            return term
        return substitute(replacement, substitutions)
    if isinstance(term, TCon):
        if not term.args:
            return term
        return TCon(term.name, tuple(substitute(argument, substitutions) for argument in term.args))
    if isinstance(term, TFun):
        return TFun(
            substitute(term.param, substitutions),
            substitute(term.ret, substitutions),
        )
    if isinstance(term, TRecord):
        return TRecord(tuple((name, substitute(field_type, substitutions)) for name, field_type in term.fields))
    if isinstance(term, TProj):
        return TProj(
            substitute(term.target, substitutions),
            term.trait_name,
            term.assoc_name,
        )
    return unreachable("every type term variant is handled")


def _unify_into(left: TypeTerm, right: TypeTerm, substitutions: dict[str, TypeTerm]) -> bool:
    left = substitute(left, substitutions)
    right = substitute(right, substitutions)
    if left == right:
        return True
    if isinstance(left, TVar):
        if contains_free_var(right, left.name):
            return False
        substitutions[left.name] = right
        return True
    if isinstance(right, TVar):
        return _unify_into(right, left, substitutions)
    if isinstance(left, TCon) and isinstance(right, TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            return False
        return all(
            _unify_into(left_argument, right_argument, substitutions)
            for left_argument, right_argument in zip(left.args, right.args)
        )
    if isinstance(left, TFun) and isinstance(right, TFun):
        return _unify_into(left.param, right.param, substitutions) and _unify_into(
            left.ret, right.ret, substitutions
        )
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        left_fields = dict(left.fields)
        right_fields = dict(right.fields)
        if len(left_fields) != len(left.fields) or len(right_fields) != len(right.fields):
            return False
        if left_fields.keys() != right_fields.keys():
            return False
        return all(
            _unify_into(left_fields[name], right_fields[name], substitutions)
            for name in left_fields
        )
    if isinstance(left, TProj) and isinstance(right, TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            return False
        return _unify_into(left.target, right.target, substitutions)
    return False


def unify(
    left: TypeTerm,
    right: TypeTerm,
    substitutions: Mapping[str, TypeTerm] | None = None,
) -> dict[str, TypeTerm] | None:
    """Unify two terms under composed substitutions, returning None on failure."""

    working = dict(substitutions or {})
    if _unify_into(left, right, working):
        return working
    return None


def rename_variables(term: TypeTerm, tag: str) -> TypeTerm:
    """Rename every type variable in a term with a unique freshening tag."""

    substitutions: dict[str, TypeTerm] = {}
    for name in sorted(free_type_vars(term)):
        substitutions[name] = TVar(f"{name}#{tag}")
    return substitute(term, substitutions)


def freshen_impl(implementation: TraitImpl, tag: str) -> TraitImpl:
    """Freshen all variables inside a trait implementation record."""

    return TraitImpl(
        implementation.trait_name,
        rename_variables(implementation.head, tag),
        tuple(
            TraitConstraint(bound.trait_name, rename_variables(bound.target, tag))
            for bound in implementation.bounds
        ),
        tuple(
            (assoc_name, rename_variables(assoc_type, tag))
            for assoc_name, assoc_type in implementation.assoc_bindings
        ),
    )


def instantiate_scheme(scheme: Scheme, tag: str) -> tuple[TypeTerm, tuple[TraitConstraint, ...]]:
    """Instantiate a quantified scheme with freshly tagged variables."""

    substitutions = {name: TVar(f"{name}#{tag}") for name in scheme.quantified}
    body = substitute(scheme.body, substitutions)
    constraints = tuple(
        TraitConstraint(constraint.trait_name, substitute(constraint.target, substitutions))
        for constraint in scheme.constraints
    )
    return body, constraints


def instantiate_method(
    declaration: TraitDef,
    method_index: int,
    tag: str,
) -> tuple[tuple[TypeTerm, ...], TypeTerm]:
    """Instantiate a declared trait method signature for a dispatch site."""

    method = declaration.methods[method_index]
    substitutions: dict[str, TypeTerm] = {
        declaration.type_param: TVar(f"$receiver_{tag}"),
    }
    variables: set[str] = set()
    for parameter in method.params:
        variables.update(free_type_vars(parameter))
    variables.update(free_type_vars(method.ret))
    for name in sorted(variables - {declaration.type_param}):
        substitutions[name] = TVar(f"{name}#{tag}")
    return (
        tuple(substitute(parameter, substitutions) for parameter in method.params),
        substitute(method.ret, substitutions),
    )


def generalize(
    env_free: frozenset[str],
    body: TypeTerm,
    constraints: Sequence[TraitConstraint],
) -> Scheme:
    """Generalize a body over variables absent from the environment."""

    quantified = tuple(sorted(free_type_vars(body) - env_free))
    return Scheme(quantified, body, canonicalize_constraints(constraints))


def canonicalize_term(term: TypeTerm) -> TypeTerm:
    """Sort record fields recursively and otherwise preserve term structure."""

    if isinstance(term, TCon):
        return TCon(term.name, tuple(canonicalize_term(argument) for argument in term.args))
    if isinstance(term, TFun):
        return TFun(canonicalize_term(term.param), canonicalize_term(term.ret))
    if isinstance(term, TRecord):
        return TRecord(
            tuple(
                sorted(
                    ((name, canonicalize_term(field_type)) for name, field_type in term.fields),
                    key=lambda pair: pair[0],
                )
            )
        )
    if isinstance(term, TProj):
        return TProj(canonicalize_term(term.target), term.trait_name, term.assoc_name)
    return term


def render_term(term: TypeTerm) -> str:
    """Render a canonical type term as a stable textual form."""

    if isinstance(term, TVar):
        return term.name
    if isinstance(term, TCon):
        if not term.args:
            return term.name
        return f"{term.name}({','.join(render_term(argument) for argument in term.args)})"
    if isinstance(term, TFun):
        return f"({render_term(term.param)}->{render_term(term.ret)})"
    if isinstance(term, TRecord):
        return "{" + ",".join(f"{name}:{render_term(field_type)}" for name, field_type in term.fields) + "}"
    if isinstance(term, TProj):
        return f"<{term.trait_name}::{term.assoc_name}@{render_term(term.target)}>"
    return unreachable("every type term variant is handled")


def render_constraint(constraint: TraitConstraint) -> str:
    """Render a trait constraint as a stable textual form."""

    return f"{constraint.trait_name}:{render_term(canonicalize_term(constraint.target))}"


def canonicalize_constraints(
    constraints: Sequence[TraitConstraint],
) -> tuple[TraitConstraint, ...]:
    """Sort and deduplicate constraints in canonical textual order."""

    unique: dict[str, TraitConstraint] = {}
    for constraint in constraints:
        canonical = TraitConstraint(constraint.trait_name, canonicalize_term(constraint.target))
        unique[render_constraint(canonical)] = canonical
    return tuple(unique[key] for key in sorted(unique))


def _preorder_variables(term: TypeTerm) -> list[str]:
    if isinstance(term, TVar):
        return [term.name]
    if isinstance(term, TCon):
        names: list[str] = []
        for argument in term.args:
            names.extend(_preorder_variables(argument))
        return names
    if isinstance(term, TFun):
        return _preorder_variables(term.param) + _preorder_variables(term.ret)
    if isinstance(term, TRecord):
        names = []
        for _, field_type in term.fields:
            names.extend(_preorder_variables(field_type))
        return names
    if isinstance(term, TProj):
        return _preorder_variables(term.target)
    return unreachable("every type term variant is handled")


def alpha_normalize(scheme: Scheme) -> Scheme:
    """Rename quantified variables in first-appearance order to t0, t1, ..."""

    body = canonicalize_term(scheme.body)
    constraints = canonicalize_constraints(scheme.constraints)
    ordered: list[str] = []
    for name in _preorder_variables(body):
        if name not in ordered:
            ordered.append(name)
    substitutions = {name: TVar(f"t{index}") for index, name in enumerate(ordered)}
    normalized_body = substitute(body, substitutions)
    normalized_constraints = tuple(
        TraitConstraint(constraint.trait_name, substitute(constraint.target, substitutions))
        for constraint in constraints
    )
    return Scheme(
        tuple(f"t{index}" for index in range(len(ordered))),
        normalized_body,
        normalized_constraints,
    )


def render_scheme(scheme: Scheme) -> str:
    """Render an alpha-normalized scheme as a stable textual form."""

    normalized = alpha_normalize(scheme)
    constraints = ";".join(render_constraint(constraint) for constraint in normalized.constraints)
    return f"{','.join(normalized.quantified)}|{render_term(normalized.body)}|{constraints}"


def supertraits_of(trait_name: str, traits: Mapping[str, TraitDef]) -> frozenset[str]:
    """Collect all transitive supertraits of a trait through visible declarations."""

    seen: set[str] = set()
    pending = list(traits[trait_name].supertraits) if trait_name in traits else []
    while pending:
        current = pending.pop()
        if current in seen or current not in traits:
            continue
        seen.add(current)
        pending.extend(traits[current].supertraits)
    return frozenset(seen)


def matching_impls(
    trait_name: str,
    target: TypeTerm,
    implementations: Sequence[TraitImpl],
    tag: str = "match",
) -> tuple[TraitImpl, ...]:
    """Find visible implementations whose freshened head unifies with a target."""

    matches: list[TraitImpl] = []
    for index, implementation in enumerate(implementations):
        if implementation.trait_name != trait_name:
            continue
        freshened = freshen_impl(implementation, f"{tag}-{index}")
        if unify(freshened.head, target) is not None:
            matches.append(implementation)
    return tuple(matches)


def has_duplicate_fields(term: TypeTerm) -> bool:
    """Return whether a term contains duplicate record field names."""

    if isinstance(term, TCon):
        return any(has_duplicate_fields(argument) for argument in term.args)
    if isinstance(term, TFun):
        return has_duplicate_fields(term.param) or has_duplicate_fields(term.ret)
    if isinstance(term, TRecord):
        names = [name for name, _ in term.fields]
        if len(names) != len(set(names)):
            return True
        return any(has_duplicate_fields(field_type) for _, field_type in term.fields)
    if isinstance(term, TProj):
        return has_duplicate_fields(term.target)
    return False


def discharge(
    constraint: TraitConstraint,
    implementations: Sequence[TraitImpl],
    traits: Mapping[str, TraitDef],
    module_id: str,
    depth: int = 0,
    seen: frozenset[str] = frozenset(),
) -> None:
    """Recursively discharge a concrete trait constraint through visible implementations."""

    key = render_constraint(constraint)
    if key in seen:
        raise TraitCoherenceError(
            f"cyclic constraint discharge for {constraint.trait_name}",
            module_id,
            constraint.trait_name,
        )
    if depth > 32:
        raise TraitCoherenceError(
            f"constraint discharge exceeds depth 32 for {constraint.trait_name}",
            module_id,
            constraint.trait_name,
        )
    matches = matching_impls(constraint.trait_name, constraint.target, implementations, "discharge")
    if not matches:
        for implementation in implementations:
            if constraint.trait_name in supertraits_of(implementation.trait_name, traits):
                freshened = freshen_impl(implementation, f"super-{depth}")
                if unify(freshened.head, constraint.target) is not None:
                    return
        raise TraitCoherenceError(
            f"constraint {constraint.trait_name} is not discharged by any visible implementation",
            module_id,
            constraint.trait_name,
        )
    nested = seen | frozenset((key,))
    for bound in matches[0].bounds:
        discharge(bound, implementations, traits, module_id, depth + 1, nested)


def reduce_constraints(
    constraints: Sequence[TraitConstraint],
    implementations: Sequence[TraitImpl],
    traits: Mapping[str, TraitDef],
    module_id: str,
) -> tuple[TraitConstraint, ...]:
    """Discharge concrete constraints and drop supertrait-subsumed constraints."""

    remaining: list[TraitConstraint] = []
    for constraint in constraints:
        if not free_type_vars(constraint.target):
            discharge(constraint, implementations, traits, module_id)
            continue
        remaining.append(constraint)
    kept: list[TraitConstraint] = []
    for constraint in remaining:
        subsumed = False
        for other in remaining:
            if other is constraint:
                continue
            if render_term(other.target) != render_term(constraint.target):
                continue
            if constraint.trait_name in supertraits_of(other.trait_name, traits):
                subsumed = True
                break
        if not subsumed:
            kept.append(constraint)
    return canonicalize_constraints(kept)


def expression_references(expression: Expr) -> frozenset[str]:
    """Collect unqualified variable references from an expression tree."""

    names: set[str] = set()
    if isinstance(expression, Var):
        if "." not in expression.name:
            names.add(expression.name)
    elif isinstance(expression, Lam):
        names.update(expression_references(expression.body))
    elif isinstance(expression, App):
        names.update(expression_references(expression.func))
        names.update(expression_references(expression.arg))
    elif isinstance(expression, Let):
        names.update(expression_references(expression.value))
        names.update(expression_references(expression.body))
    elif isinstance(expression, Record):
        for _, field_expression in expression.fields:
            names.update(expression_references(field_expression))
    elif isinstance(expression, FieldAccess):
        names.update(expression_references(expression.target))
    elif isinstance(expression, TraitMethodCall):
        names.update(expression_references(expression.receiver))
        for argument in expression.args:
            names.update(expression_references(argument))
    return frozenset(names)


def is_syntactic_value(expression: Expr) -> bool:
    """Return whether an expression is a value eligible for generalization."""

    if isinstance(expression, (Lit, Var, Lam)):
        return True
    if isinstance(expression, Record):
        return all(is_syntactic_value(field_expression) for _, field_expression in expression.fields)
    if isinstance(expression, FieldAccess):
        return is_syntactic_value(expression.target)
    return False


def scc_groups(bindings: Sequence[BindingDef]) -> tuple[tuple[str, ...], ...]:
    """Partition bindings into dependency-first Tarjan strongly connected components."""

    names = [binding.name for binding in bindings]
    local = set(names)
    dependencies: dict[str, set[str]] = {}
    for binding in bindings:
        dependencies[binding.name] = {
            reference for reference in expression_references(binding.expr) if reference in local
        }
    index_of: dict[str, int] = {}
    low_link: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    groups: list[tuple[str, ...]] = []
    counter = 0

    def visit(node: str) -> None:
        nonlocal counter
        index_of[node] = counter
        low_link[node] = counter
        counter += 1
        stack.append(node)
        on_stack.add(node)
        for dependency in sorted(dependencies[node]):
            if dependency not in index_of:
                visit(dependency)
                low_link[node] = min(low_link[node], low_link[dependency])
            elif dependency in on_stack:
                low_link[node] = min(low_link[node], index_of[dependency])
        if low_link[node] == index_of[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            component.sort(key=lambda name: names.index(name))
            groups.append(tuple(component))

    for name in names:
        if name not in index_of:
            visit(name)
    return tuple(groups)


def import_closure(module_id: str, modules: Mapping[str, ModuleDef]) -> tuple[str, ...]:
    """Collect the transitive import closure rooted at a module identifier."""

    ordered: list[str] = []
    seen: set[str] = set()
    pending = [module_id]
    while pending:
        current = pending.pop()
        if current in seen or current not in modules:
            continue
        seen.add(current)
        ordered.append(current)
        pending.extend(reversed(modules[current].imports))
    return tuple(ordered)


def visible_traits(
    closure: Sequence[str],
    modules: Mapping[str, ModuleDef],
) -> dict[str, TraitDef]:
    """Collect trait declarations across a module closure keyed by trait name."""

    traits: dict[str, TraitDef] = {}
    for module_id in closure:
        for declaration in modules[module_id].traits:
            traits[declaration.name] = declaration
    return traits


def visible_impls(
    closure: Sequence[str],
    modules: Mapping[str, ModuleDef],
) -> tuple[TraitImpl, ...]:
    """Collect trait implementations across a module closure."""

    implementations: list[TraitImpl] = []
    for module_id in closure:
        implementations.extend(modules[module_id].impls)
    return tuple(implementations)


def render_trait(declaration: TraitDef) -> str:
    """Render a trait declaration as a stable textual form."""

    methods = ";".join(
        f"{method.name}("
        f"{','.join(render_term(canonicalize_term(parameter)) for parameter in method.params)}"
        f")->{render_term(canonicalize_term(method.ret))}"
        for method in declaration.methods
    )
    return (
        f"{declaration.name}<{declaration.type_param}>"
        f"sup({','.join(declaration.supertraits)})"
        f"m({methods})"
        f"a({','.join(declaration.assoc_types)})"
    )


def render_impl(implementation: TraitImpl) -> str:
    """Render a canonical trait implementation as a stable textual form."""

    head = alpha_normalize(Scheme((), implementation.head, ())).body
    bounds = ";".join(render_constraint(bound) for bound in implementation.bounds)
    assoc = ";".join(
        f"{name}={render_term(canonicalize_term(assoc_type))}"
        for name, assoc_type in implementation.assoc_bindings
    )
    return f"{implementation.trait_name}:{render_term(head)}|{bounds}|{assoc}"


def signature_digest(module: ModuleDef, schemes: Mapping[str, Scheme]) -> str:
    """Build a module exported signature digest from canonical declarations."""

    entries: list[str] = []
    for name in sorted(schemes):
        entries.append(f"b:{name}:{render_scheme(schemes[name])}")
    for name in sorted(module.type_decls):
        entries.append(f"t:{name}")
    for declaration in module.traits:
        entries.append(f"d:{render_trait(declaration)}")
    for implementation in module.impls:
        entries.append(f"i:{render_impl(implementation)}")
    payload = "\n".join(entries).encode("utf-8")
    return sha256(payload).hexdigest()


def find_cycle(modules: Mapping[str, ModuleDef]) -> tuple[str, ...] | None:
    """Return an ordered dependency cycle in a staged module graph, if any."""

    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> tuple[str, ...] | None:
        state[node] = 1
        stack.append(node)
        for dependency in modules[node].imports:
            if state.get(dependency) == 1:
                start = stack.index(dependency)
                return tuple(stack[start:])
            if state.get(dependency, 0) == 0:
                found = visit(dependency)
                if found is not None:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for module_id in sorted(modules):
        if state.get(module_id, 0) == 0:
            found = visit(module_id)
            if found is not None:
                return found
    return None


def topological_order(modules: Mapping[str, ModuleDef]) -> tuple[str, ...]:
    """Return a deterministic dependency-first ordering of registered modules."""

    ordered: list[str] = []
    seen: set[str] = set()

    def visit(node: str) -> None:
        if node in seen:
            return
        seen.add(node)
        for dependency in modules[node].imports:
            visit(dependency)
        ordered.append(node)

    for module_id in sorted(modules):
        visit(module_id)
    return tuple(ordered)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:04:18Z
# LAST_CHANGED: 2026-11-21T03:58:53Z
# CHANGES:
# - [2026-11-21T03:58:53Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T03:58:53Z
# QA_AUDIT: 2026-11-21T03:58:53Z
# FEEDBACK:
# - [from:cross_qa_b] supertraits_of drops every declared supertrait name that has no local TraitDef ('current not in traits'), so the transitive supertrait closure omits declared-but-undefined supertraits. TraitDef.supertraits is defined as the ordered tuple of required supertrait names with no requirement that each name be declared in the visible closure, and edge.type_link_old.supertrait_chain requires a multi-hop supertrait chain to entail its transitive supertraits and permit discharge, so a declared supertrait relation is entailment evidence regardless of whether a definition exists. Consequently a bound naming such a declared supertrait cannot be discharged even when a visible impl of the subtrait unifies its head with the bound target, and the coherence check reports the constraint as undischargeable although the subtrait declaration itself entails it. The closure must record every declared supertrait name encountered (expanding only those that have definitions, and tolerating unknown/undeclared names without cycles or errors) so that both bounded supertrait entailment and bound discharge use the full declared supertrait relation.
# - [from:cross_qa_b] The previously reported defect in supertraits_of is still present and the failing behavior is unchanged: the loop still skips any declared supertrait name that has no local TraitDef via 'current not in traits', so an undeclared leaf name never enters the transitive supertrait closure. TraitDef.supertraits is contracted as the ordered tuple of required supertrait names; validity of the names is not a precondition, and edge.type_link_old.supertrait_chain requires the declared supertrait relation to entail transitive supertraits and permit discharge, so a declaration such as a trait whose supertraits tuple is ({undeclared},) makes that undeclared name part of the trait's entailment evidence. Because the closure omits it, the discharge fallback that searches visible impls whose trait entails the constrained trait cannot see a visible impl of the subtrait, and coherence reports the bound as not discharged by any visible implementation instead of accepting it. Record every declared supertrait name encountered in the closure (including names with no TraitDef) while expanding only names that have definitions, so declared-but-undefined supertraits participate in entailment and bound discharge without causing cycles or errors.
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from typing import Collection, Sequence

from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import singleton

from . import type_link_old, type_link_old_ext
from .type_link_old import (
    App,
    BindingDef,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    ModuleDef,
    Record,
    Scheme,
    TCon,
    TFun,
    TRecord,
    TVar,
    TraitCoherenceError,
    TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    DuplicateModuleError,
    MissingImportError,
    ModuleDependencyCycleError,
    Var,
    WorkspaceReport,
)


class _Context:
    """Mutable inference context shared by the bindings of one SCC."""

    def __init__(
        self,
        module_id: str,
        binding_name: str,
        traits: dict[str, TraitDef],
        implementations: tuple[TraitImpl, ...],
        substitution: dict[str, TypeTerm],
    ) -> None:
        self.module_id = module_id
        self.binding_name = binding_name
        self.traits = traits
        self.implementations = implementations
        self.substitution = substitution


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental type checker, coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._checked: set[str] = set()
        self._snapshots: dict[str, dict[str, Scheme]] = {}
        self._digests: dict[str, str] = {}
        self._inputs: dict[str, tuple[int, tuple[tuple[str, str], ...]]] = {}
        self._versions: dict[str, int] = {}
        self._counts: dict[str, int] = {}
        self._counter = 0

    # -- deterministic fresh names -------------------------------------------------

    def _next_tag(self) -> str:
        self._counter += 1
        return str(self._counter)

    def _fresh(self, prefix: str) -> TVar:
        return TVar(f"${prefix}#{self._next_tag()}")

    # -- module registration -------------------------------------------------------

    @override
    @operation
    def register_module(self, module: ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""

        module_id = module.module_id
        if module_id in self._modules:
            raise DuplicateModuleError(
                f"module {module_id} is already registered",
                module_id,
            )
        if module_id in module.imports:
            raise ModuleDependencyCycleError(
                f"module {module_id} imports itself",
                (module_id,),
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module {module_id} imports unregistered module {imported}",
                    module_id,
                    imported,
                )
        self._modules[module_id] = module
        self._versions[module_id] = 0
        self._counts[module_id] = 0

    @override
    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module and invalidate it and its transitive dependents."""

        module_id = module.module_id
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module {module_id} imports unregistered module {imported}",
                    module_id,
                    imported,
                )
        staged = dict(self._modules)
        staged[module_id] = module
        cycle = type_link_old_ext.find_cycle(staged)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                f"updating module {module_id} introduces a dependency cycle",
                cycle,
            )
        self._modules = staged
        self._versions[module_id] += 1
        self._invalidate_dependents(module_id)

    def _dependents(
        self,
        modules: dict[str, ModuleDef],
        module_id: str,
    ) -> set[str]:
        reverse: dict[str, set[str]] = {name: set() for name in modules}
        for name, module in modules.items():
            for imported in module.imports:
                if imported in reverse:
                    reverse[imported].add(name)
        pending = [module_id]
        seen = {module_id}
        while pending:
            current = pending.pop()
            for dependent in sorted(reverse.get(current, ())):
                if dependent not in seen:
                    seen.add(dependent)
                    pending.append(dependent)
        return seen

    def _invalidate_dependents(self, module_id: str) -> None:
        for dependent in self._dependents(self._modules, module_id):
            self._checked.discard(dependent)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""

        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        for other_id, other in self._modules.items():
            if other_id != module_id and module_id in other.imports:
                raise MissingImportError(
                    f"module {other_id} still imports {module_id}",
                    other_id,
                    module_id,
                )
        del self._modules[module_id]
        self._checked.discard(module_id)
        self._snapshots.pop(module_id, None)
        self._digests.pop(module_id, None)
        self._inputs.pop(module_id, None)
        self._versions.pop(module_id, None)
        self._counts.pop(module_id, None)

    # -- workspace verification ----------------------------------------------------

    def _evaluate(
        self,
        modules: dict[str, ModuleDef],
        checked: set[str],
        snapshots: dict[str, dict[str, Scheme]],
        digests: dict[str, str],
        inputs: dict[str, tuple[int, tuple[tuple[str, str], ...]]],
        versions: dict[str, int],
        counts: dict[str, int],
    ) -> tuple[
        set[str],
        dict[str, dict[str, Scheme]],
        dict[str, str],
        dict[str, tuple[int, tuple[tuple[str, str], ...]]],
        dict[str, int],
        WorkspaceReport,
    ]:
        """Incrementally evaluate staged modules without mutating live state."""

        order = type_link_old_ext.topological_order(modules)
        new_checked: set[str] = set(checked)
        new_snapshots: dict[str, dict[str, Scheme]] = dict(snapshots)
        new_digests: dict[str, str] = dict(digests)
        new_inputs = dict(inputs)
        new_counts = dict(counts)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        for module_id in order:
            module = modules[module_id]
            if module_id in checked:
                skipped_modules.append(module_id)
                continue
            if module_id in snapshots and module_id in inputs:
                recorded_version, recorded_imports = inputs[module_id]
                current_imports = tuple(
                    (imported, new_digests[imported]) for imported in module.imports
                )
                if recorded_version == versions[module_id] and recorded_imports == current_imports:
                    new_checked.add(module_id)
                    skipped_modules.append(module_id)
                    continue
            imported_schemes = {
                imported: new_snapshots[imported] for imported in module.imports
            }
            schemes = self._check_module(module, modules, imported_schemes)
            digest = type_link_old_ext.signature_digest(module, schemes)
            new_snapshots[module_id] = schemes
            new_digests[module_id] = digest
            new_inputs[module_id] = (
                versions[module_id],
                tuple((imported, new_digests[imported]) for imported in module.imports),
            )
            new_counts[module_id] = new_counts.get(module_id, 0) + 1
            new_checked.add(module_id)
            checked_modules.append(module_id)
        total_bindings = sum(len(modules[module_id].bindings) for module_id in checked_modules)
        return (
            new_checked,
            new_snapshots,
            new_digests,
            new_inputs,
            new_counts,
            WorkspaceReport(tuple(checked_modules), tuple(skipped_modules), total_bindings),
        )

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""

        if not upserts and not removals:
            return WorkspaceReport((), (), 0)
        upsert_map = {module.module_id: module for module in upserts}
        removal_set = set(removals)
        special = removal_set & set(upsert_map)
        staged = dict(self._modules)
        checked = set(self._checked)
        snapshots = dict(self._snapshots)
        digests = dict(self._digests)
        inputs = dict(self._inputs)
        versions = dict(self._versions)
        counts = dict(self._counts)
        for module_id in removals:
            if module_id not in staged:
                raise UnknownModuleError(
                    f"module {module_id} is not registered",
                    module_id,
                )
        for module_id in removals:
            del staged[module_id]
            checked.discard(module_id)
            snapshots.pop(module_id, None)
            digests.pop(module_id, None)
            inputs.pop(module_id, None)
            versions.pop(module_id, None)
            counts.pop(module_id, None)
        for module_id, module in upsert_map.items():
            staged[module_id] = module
            checked.discard(module_id)
            if module_id in special:
                snapshots.pop(module_id, None)
                digests.pop(module_id, None)
                inputs.pop(module_id, None)
                versions[module_id] = 0
                counts[module_id] = 0
                continue
            versions[module_id] = versions.get(module_id, -1) + 1
            counts.setdefault(module_id, 0)
            for dependent in self._dependents(staged, module_id):
                checked.discard(dependent)
        for module in staged.values():
            for imported in module.imports:
                if imported not in staged:
                    raise MissingImportError(
                        f"module {module.module_id} imports unregistered module {imported}",
                        module.module_id,
                        imported,
                    )
        cycle = type_link_old_ext.find_cycle(staged)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                "batch introduces a dependency cycle",
                cycle,
            )
        (
            new_checked,
            new_snapshots,
            new_digests,
            new_inputs,
            new_counts,
            report,
        ) = self._evaluate(
            staged,
            checked,
            snapshots,
            digests,
            inputs,
            versions,
            counts,
        )
        for module_id in special:
            new_checked.discard(module_id)
            new_snapshots.pop(module_id, None)
            new_digests.pop(module_id, None)
            new_inputs.pop(module_id, None)
            new_counts[module_id] = 0
        checked_report = tuple(
            module_id for module_id in report.checked_modules if module_id not in special
        )
        total_bindings = sum(len(staged[module_id].bindings) for module_id in checked_report)
        self._modules = staged
        self._checked = new_checked
        self._snapshots = new_snapshots
        self._digests = new_digests
        self._inputs = new_inputs
        self._versions = versions
        self._counts = new_counts
        return WorkspaceReport(checked_report, report.skipped_modules, total_bindings)

    @override
    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""

        (
            new_checked,
            new_snapshots,
            new_digests,
            new_inputs,
            new_counts,
            report,
        ) = self._evaluate(
            dict(self._modules),
            set(self._checked),
            dict(self._snapshots),
            dict(self._digests),
            dict(self._inputs),
            dict(self._versions),
            dict(self._counts),
        )
        self._checked = new_checked
        self._snapshots = new_snapshots
        self._digests = new_digests
        self._inputs = new_inputs
        self._counts = new_counts
        return report

    def _check_module(
        self,
        module: ModuleDef,
        modules: dict[str, ModuleDef],
        imported_schemes: dict[str, dict[str, Scheme]],
    ) -> dict[str, Scheme]:
        closure = type_link_old_ext.import_closure(module.module_id, modules)
        traits = type_link_old_ext.visible_traits(closure, modules)
        implementations = type_link_old_ext.visible_impls(closure, modules)
        self._check_coherence(module.module_id, modules, closure, traits, implementations)
        return self._infer_module(module, imported_schemes, traits, implementations)

    # -- trait coherence -----------------------------------------------------------

    def _check_coherence(
        self,
        module_id: str,
        modules: dict[str, ModuleDef],
        closure: tuple[str, ...],
        traits: dict[str, TraitDef],
        implementations: tuple[TraitImpl, ...],
    ) -> None:
        for declaration in traits.values():
            method_names = [method.name for method in declaration.methods]
            if len(method_names) != len(set(method_names)):
                raise TraitCoherenceError(
                    f"trait {declaration.name} declares duplicate method names",
                    module_id,
                    declaration.name,
                )
            if len(declaration.assoc_types) != len(set(declaration.assoc_types)):
                raise TraitCoherenceError(
                    f"trait {declaration.name} declares duplicate associated types",
                    module_id,
                    declaration.name,
                )
            for method in declaration.methods:
                for term in method.params + (method.ret,):
                    if type_link_old_ext.has_duplicate_fields(term):
                        raise TraitCoherenceError(
                            f"trait {declaration.name} has a method signature with duplicate fields",
                            module_id,
                            declaration.name,
                        )
        cycle = self._supertrait_cycle(traits)
        if cycle is not None:
            raise TraitCoherenceError(
                f"trait supertrait cycle {cycle}",
                module_id,
                cycle[0],
            )
        for owner_id in closure:
            owner = modules[owner_id]
            local_traits = {declaration.name for declaration in owner.traits}
            local_types = set(owner.type_decls)
            for implementation in owner.impls:
                if type_link_old_ext.has_duplicate_fields(implementation.head):
                    raise TraitCoherenceError(
                        f"impl head for {implementation.trait_name} has duplicate fields",
                        owner_id,
                        implementation.trait_name,
                    )
                for bound in implementation.bounds:
                    if type_link_old_ext.has_duplicate_fields(bound.target):
                        raise TraitCoherenceError(
                            f"impl bound for {implementation.trait_name} has duplicate fields",
                            owner_id,
                            implementation.trait_name,
                        )
                for _, assoc_type in implementation.assoc_bindings:
                    if type_link_old_ext.has_duplicate_fields(assoc_type):
                        raise TraitCoherenceError(
                            f"impl associated type for {implementation.trait_name} has duplicate fields",
                            owner_id,
                            implementation.trait_name,
                        )
                local_head = (
                    isinstance(implementation.head, TCon)
                    and implementation.head.name in local_types
                )
                if implementation.trait_name not in local_traits and not local_head:
                    raise TraitCoherenceError(
                        f"impl for {implementation.trait_name} violates the orphan rule",
                        owner_id,
                        implementation.trait_name,
                    )
                # An impl assumption for a trait already entails every trait in
                # that trait's declared supertrait closure, so only the declared
                # bounds remain as concrete discharge obligations.
                for bound in implementation.bounds:
                    type_link_old_ext.discharge(
                        bound,
                        implementations,
                        traits,
                        owner_id,
                    )
        for left_index, left in enumerate(implementations):
            for right_index in range(left_index + 1, len(implementations)):
                right = implementations[right_index]
                if left.trait_name != right.trait_name:
                    continue
                left_head = type_link_old_ext.freshen_impl(left, f"left-{left_index}")
                right_head = type_link_old_ext.freshen_impl(right, f"right-{right_index}")
                if type_link_old_ext.unify(left_head.head, right_head.head) is not None:
                    raise TraitCoherenceError(
                        f"impl heads for {left.trait_name} overlap",
                        module_id,
                        left.trait_name,
                    )

    def _supertrait_cycle(
        self,
        traits: dict[str, TraitDef],
    ) -> tuple[str, ...] | None:
        found: tuple[str, ...] | None = None

        def visit(name: str, path: list[str]) -> None:
            nonlocal found
            if found is not None:
                return
            if name in path:
                found = tuple(path[path.index(name):])
                return
            declaration = traits.get(name)
            if declaration is None:
                return
            for supertrait in declaration.supertraits:
                visit(supertrait, path + [name])

        for name in traits:
            visit(name, [])
        return found

    # -- inference -----------------------------------------------------------------

    def _infer_module(
        self,
        module: ModuleDef,
        imported_schemes: dict[str, dict[str, Scheme]],
        traits: dict[str, TraitDef],
        implementations: tuple[TraitImpl, ...],
    ) -> dict[str, Scheme]:
        env: dict[str, Scheme] = {}
        for imported in module.imports:
            for name, scheme in imported_schemes[imported].items():
                env.setdefault(name, scheme)
                env[f"{imported}.{name}"] = scheme
        binding_map = {binding.name: binding for binding in module.bindings}
        schemes: dict[str, Scheme] = {}
        for group in type_link_old_ext.scc_groups(module.bindings):
            placeholders = {
                name: self._fresh(f"rec_{module.module_id}_{name}") for name in group
            }
            group_env = dict(env)
            for name in group:
                group_env[name] = Scheme((), placeholders[name])
            shared: dict[str, TypeTerm] = {}
            constraints_by_name: dict[str, tuple[TraitConstraint, ...]] = {}
            for name in group:
                context = _Context(
                    module.module_id,
                    name,
                    traits,
                    implementations,
                    shared,
                )
                inferred_type, constraints = self._infer(
                    binding_map[name].expr,
                    group_env,
                    context,
                )
                self._unify(context, inferred_type, placeholders[name])
                constraints_by_name[name] = constraints
            env_free = self._free_vars_of_env(env)
            for name in group:
                binding = binding_map[name]
                body = type_link_old_ext.substitute(placeholders[name], shared)
                raw_constraints = tuple(
                    TraitConstraint(
                        constraint.trait_name,
                        type_link_old_ext.substitute(constraint.target, shared),
                    )
                    for constraint in constraints_by_name[name]
                )
                reduced = type_link_old_ext.reduce_constraints(
                    raw_constraints,
                    implementations,
                    traits,
                    module.module_id,
                )
                scheme = self._generalize_binding(
                    module.module_id,
                    name,
                    binding,
                    body,
                    reduced,
                    env_free,
                )
                schemes[name] = scheme
                env[name] = scheme
        return schemes

    def _generalize_binding(
        self,
        module_id: str,
        name: str,
        binding: BindingDef,
        body: TypeTerm,
        constraints: tuple[TraitConstraint, ...],
        env_free: frozenset[str],
    ) -> Scheme:
        if type_link_old_ext.is_syntactic_value(binding.expr):
            scheme = type_link_old_ext.generalize(env_free, body, constraints)
        else:
            escaping = type_link_old_ext.free_type_vars(body) - env_free
            if escaping:
                raise TypeCheckError(
                    f"expansive binding {name} retains free type variables",
                    module_id,
                    name,
                )
            scheme = Scheme((), body, constraints)
        quantified = set(scheme.quantified)
        for constraint in scheme.constraints:
            ambiguous = (
                type_link_old_ext.free_type_vars(constraint.target) - quantified - env_free
            )
            if ambiguous:
                raise TraitCoherenceError(
                    f"binding {name} retains an ambiguous {constraint.trait_name} constraint",
                    module_id,
                    constraint.trait_name,
                )
        return type_link_old_ext.alpha_normalize(scheme)

    def _free_vars_of_env(self, env: dict[str, Scheme]) -> frozenset[str]:
        variables: set[str] = set()
        for scheme in env.values():
            variables.update(type_link_old_ext.free_type_vars(scheme.body))
            for constraint in scheme.constraints:
                variables.update(type_link_old_ext.free_type_vars(constraint.target))
        return frozenset(variables)

    def _walk(self, context: _Context, term: TypeTerm) -> TypeTerm:
        return type_link_old_ext.substitute(term, context.substitution)

    def _unify(self, context: _Context, left: TypeTerm, right: TypeTerm) -> None:
        result = type_link_old_ext.unify(left, right, context.substitution)
        if result is None:
            raise TypeCheckError(
                "unification failed",
                context.module_id,
                context.binding_name,
            )
        context.substitution.clear()
        context.substitution.update(result)

    def _infer(
        self,
        expression: Expr,
        env: dict[str, Scheme],
        context: _Context,
    ) -> tuple[TypeTerm, tuple[TraitConstraint, ...]]:
        if isinstance(expression, Var):
            scheme = env.get(expression.name)
            if scheme is None:
                raise TypeCheckError(
                    f"unbound variable {expression.name}",
                    context.module_id,
                    context.binding_name,
                )
            return type_link_old_ext.instantiate_scheme(scheme, self._next_tag())
        if isinstance(expression, Lit):
            return TCon(expression.kind), ()
        if isinstance(expression, Lam):
            parameter_type = self._fresh("parameter")
            extended = dict(env)
            extended[expression.param] = Scheme((), parameter_type)
            body_type, constraints = self._infer(expression.body, extended, context)
            return TFun(parameter_type, body_type), constraints
        if isinstance(expression, App):
            function_type, function_constraints = self._infer(expression.func, env, context)
            argument_type, argument_constraints = self._infer(expression.arg, env, context)
            result_type = self._fresh("result")
            self._unify(context, function_type, TFun(argument_type, result_type))
            return result_type, function_constraints + argument_constraints
        if isinstance(expression, Let):
            value_type, value_constraints = self._infer(expression.value, env, context)
            extended = dict(env)
            if type_link_old_ext.is_syntactic_value(expression.value):
                resolved = self._walk(context, value_type)
                resolved_constraints = tuple(
                    TraitConstraint(
                        constraint.trait_name,
                        self._walk(context, constraint.target),
                    )
                    for constraint in value_constraints
                )
                extended[expression.name] = type_link_old_ext.generalize(
                    self._free_vars_of_env(env),
                    resolved,
                    resolved_constraints,
                )
                body_type, body_constraints = self._infer(expression.body, extended, context)
                return body_type, body_constraints
            extended[expression.name] = Scheme((), value_type)
            body_type, body_constraints = self._infer(expression.body, extended, context)
            return body_type, value_constraints + body_constraints
        if isinstance(expression, Record):
            names = [name for name, _ in expression.fields]
            if len(names) != len(set(names)):
                raise TypeCheckError(
                    "record literal has duplicate fields",
                    context.module_id,
                    context.binding_name,
                )
            fields: list[tuple[str, TypeTerm]] = []
            constraints: tuple[TraitConstraint, ...] = ()
            for name, field_expression in expression.fields:
                field_type, field_constraints = self._infer(field_expression, env, context)
                fields.append((name, field_type))
                constraints = constraints + field_constraints
            return TRecord(tuple(fields)), constraints
        if isinstance(expression, FieldAccess):
            target_type, target_constraints = self._infer(expression.target, env, context)
            resolved = self._walk(context, target_type)
            if isinstance(resolved, TRecord):
                for name, member_type in resolved.fields:
                    if name == expression.field_name:
                        return member_type, target_constraints
                raise TypeCheckError(
                    f"record has no field {expression.field_name}",
                    context.module_id,
                    context.binding_name,
                )
            if isinstance(resolved, TVar):
                field_type = self._fresh("field")
                self._unify(
                    context,
                    target_type,
                    TRecord(((expression.field_name, field_type),)),
                )
                return field_type, target_constraints
            raise TypeCheckError(
                "field access target is not a record",
                context.module_id,
                context.binding_name,
            )
        if isinstance(expression, TraitMethodCall):
            declaration = context.traits.get(expression.trait_name)
            if declaration is None:
                raise TraitCoherenceError(
                    f"trait {expression.trait_name} is not visible",
                    context.module_id,
                    expression.trait_name,
                )
            method_index: int | None = None
            for index, method in enumerate(declaration.methods):
                if method.name == expression.method_name:
                    method_index = index
                    break
            if method_index is None:
                raise TraitCoherenceError(
                    f"trait {expression.trait_name} has no method {expression.method_name}",
                    context.module_id,
                    expression.trait_name,
                )
            tag = self._next_tag()
            parameter_types, return_type = type_link_old_ext.instantiate_method(
                declaration,
                method_index,
                tag,
            )
            receiver_type, receiver_constraints = self._infer(
                expression.receiver,
                env,
                context,
            )
            if len(parameter_types) != len(expression.args):
                raise TypeCheckError(
                    f"trait method {expression.method_name} expects "
                    f"{len(parameter_types)} arguments",
                    context.module_id,
                    context.binding_name,
                )
            self._unify(context, receiver_type, TVar(f"$receiver_{tag}"))
            constraints = receiver_constraints
            for parameter_type, argument in zip(parameter_types, expression.args):
                argument_type, argument_constraints = self._infer(argument, env, context)
                self._unify(context, parameter_type, argument_type)
                constraints = constraints + argument_constraints
            return return_type, constraints + (
                TraitConstraint(expression.trait_name, receiver_type),
            )
        return unreachable("every expression variant is handled")

    # -- queries -------------------------------------------------------------------

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""

        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        if module_id not in self._checked:
            raise TypeCheckError(
                f"module {module_id} is not checked",
                module_id,
                binding_name,
            )
        scheme = self._snapshots.get(module_id, {}).get(binding_name)
        if scheme is None:
            raise TypeCheckError(
                f"binding {binding_name} is absent from module {module_id}",
                module_id,
                binding_name,
            )
        return scheme

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        """Resolve the unique visible trait implementation matching target_type."""

        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        closure = type_link_old_ext.import_closure(module_id, self._modules)
        traits = type_link_old_ext.visible_traits(closure, self._modules)
        if trait_name not in traits:
            raise TraitCoherenceError(
                f"trait {trait_name} is not visible from {module_id}",
                module_id,
                trait_name,
            )
        implementations = type_link_old_ext.visible_impls(closure, self._modules)
        matches = type_link_old_ext.matching_impls(
            trait_name,
            target_type,
            implementations,
            f"resolve-{self._next_tag()}",
        )
        if len(matches) != 1:
            raise TraitCoherenceError(
                f"expected one impl for {trait_name}, found {len(matches)}",
                module_id,
                trait_name,
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""

        return tuple(self._modules.keys())

    @override
    @operation
    def get_module(self, module_id: str) -> ModuleDef:
        """Return the registered ModuleDef for module_id."""

        return self._modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""

        return module_id in self._checked

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""

        return self._counts.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:09:43Z
# LAST_CHANGED: 2026-11-21T03:58:53Z
# CHANGES:
# - [2026-11-21T03:58:53Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T03:58:53Z
# CROSS_QA_A_AUDIT: 2026-11-21T04:09:41Z
# CROSS_QA_B_AUDIT: 2026-11-21T04:09:43Z
# QA_AUDIT: 2026-11-21T03:58:53Z
# TEST_REQ_AUDIT: 2026-11-21T03:59:03Z
# --- END AUTOFAB METADATA ---

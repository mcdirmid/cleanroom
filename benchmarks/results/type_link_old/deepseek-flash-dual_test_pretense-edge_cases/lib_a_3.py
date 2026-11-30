# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261121_031610_deepseek-flash_type_link_old_dual_test_pretense
# Timestamp: 2026-11-21T03:16:10.997443+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_test_pretense
# Harness: dsh
# Run Index: 3
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 834,458
#   Cached Inbound Tokens:   108,785,664
#   Outbound Tokens:         643,083
#   Total Tokens:            110,263,205
#   Financial Cost ($USD):   $0.8374
#   Wall Clock Duration:     3774.18s
#   Step Latencies (s):      [149.1, 773.9, 158.9, 1055.8, 128.6, 326.5, 128.3, 435.0, 84.5, 308.5, 95.4, 116.8, 116.6, 52.8, 74.1, 84.9, 42.0, 95.4, 42.0, 181.8, 229.2, 85.4, 157.5, 54.0, 65.4, 52.9, 52.7, 23.4, 42.2, 42.3, 42.1, 23.4, 53.0, 42.3, 52.8, 42.2, 31.4, 23.4, 20.8]
#   Role Execution Rounds:   cross_qa_tp_a: 4, cross_qa_tp_b: 4, dual_baseline_a: 3, dual_pretense_baseline: 12, dual_pretense_spec_qa: 12, dual_spec_qa_a: 3, edge_cases: 1 (Total: 39)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       113
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Incremental Hindley-Milner type checking and linking interface."""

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
        name: Local, module-local, or imported binding reference (either bare
            `binding_name` searched across direct `imports`, or module-qualified
            `<module_id>.<binding_name>` resolved against a direct import).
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
        """Register a new module definition in an unchecked state.

        Args:
            module: Module definition to register.

        PRECONDITIONS:
            - WHEN module.module_id is already registered, MUST raise DuplicateModuleError.
            - WHEN module.module_id appears in module.imports, MUST raise ModuleDependencyCycleError.
            - WHEN any import in module.imports is not registered (duplicate registered imports are permitted), MUST raise MissingImportError.

        POSTCONDITIONS:
            - MUST record module as registered and unchecked without modifying existing modules or check counts.
        """
        ...

    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents.

        Args:
            module: Replacement module definition.

        PRECONDITIONS:
            - WHEN module.module_id is not registered, MUST raise UnknownModuleError.
            - WHEN any import in module.imports is not registered, MUST raise MissingImportError.
            - WHEN updating module.imports introduces a dependency cycle, MUST raise ModuleDependencyCycleError.

        POSTCONDITIONS:
            - MUST replace the module definition and mark the module and its transitive dependents unchecked.
        """
        ...

    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports.

        Args:
            module_id: Identifier of the module to remove.

        PRECONDITIONS:
            - WHEN module_id is not registered, MUST raise UnknownModuleError.
            - WHEN another registered module imports module_id, MUST raise MissingImportError.

        POSTCONDITIONS:
            - MUST remove module_id from the registered workspace.
        """
        ...

    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace.

        Args:
            upserts: Sequence of module definitions to register or update.
            removals: Sequence of module identifiers to remove.

        Returns:
            WorkspaceReport summarizing checked and skipped modules.

        PRECONDITIONS:
            - WHEN any removal in removals is unregistered or remains imported by a surviving module, MUST raise UnknownModuleError or MissingImportError.
            - WHEN any resulting module has an unregistered import, MUST raise MissingImportError.
            - WHEN the resulting import graph contains a directed cycle, MUST raise ModuleDependencyCycleError.
            - WHEN any trait coherence, orphan, supertrait, or overlap check fails, MUST raise TraitCoherenceError.
            - WHEN any Hindley-Milner type inference or unification check fails, MUST raise TypeCheckError.

        POSTCONDITIONS:
            - MUST commit all upserts and removals atomically, apply early-cutoff memoization, and return the resulting WorkspaceReport.
        """
        ...

    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order.

        Returns:
            WorkspaceReport summarizing checked and skipped modules.

        PRECONDITIONS:
            - WHEN any trait coherence, orphan, supertrait, or overlap check fails, MUST raise TraitCoherenceError.
            - WHEN any Hindley-Milner type inference or unification check fails, MUST raise TypeCheckError.
            - WHEN generalizing an expression or mutually recursive binding SCC leaves a trait constraint mentioning a quantified variable absent from FTV(body), MUST raise TraitCoherenceError.
            - WHEN any TRecord in an expression, unification, trait method signature, impl head/bound, or assoc_bindings has duplicate field names, MUST raise TypeCheckError or TraitCoherenceError.
            - WHEN a top-level expansive expression retains ungeneralized free type variables, MUST raise TypeCheckError.
            - WHEN a TraitImpl violates the orphan rule (requiring local trait_name or local TCon head), overlaps another visible impl head, has duplicate trait methods/assoc_types, has a supertrait cycle, or fails bounded supertrait entailment, MUST raise TraitCoherenceError.
            - WHEN recursive concrete constraint discharge hits a cycle or exceeds depth 32, MUST raise TraitCoherenceError.

        POSTCONDITIONS:
            - MUST verify unchecked modules in dependency-first topological order, skip downstream dependents when an updated module's normalized exported signature matches its prior certified snapshot, and return a WorkspaceReport.
            - MUST skip downstream re-checking iff the updated module's exported signature digest is identical to its prior certified snapshot and no TraitDef or TraitImpl changed.
        """
        ...

    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module.

        Args:
            module_id: Registered module identifier.
            binding_name: Exported binding name.

        Returns:
            Normalized principal Scheme for the binding.

        PRECONDITIONS:
            - WHEN module_id is not registered, MUST raise UnknownModuleError.
            - WHEN module_id is unchecked or binding_name is absent from module_id, MUST raise TypeCheckError.

        POSTCONDITIONS:
            - MUST return the canonical alpha-normalized principal Scheme for binding_name.
        """
        ...

    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure.

        Args:
            module_id: Registered module identifier providing visibility scope.
            trait_name: Trait identifier to resolve.
            target_type: Concrete or parameterized type term to match against impl heads.

        Returns:
            Matching TraitImpl from the visible transitive closure.

        PRECONDITIONS:
            - WHEN module_id is not registered, MUST raise UnknownModuleError.
            - WHEN trait_name is not visible in module_id or zero or multiple visible implementations unify with target_type, MUST raise TraitCoherenceError.
        """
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
# LAST_CLEANED: 2026-11-21T04:08:36Z
# LAST_CHANGED: 2026-11-21T04:08:36Z
# CHANGES:
# - [2026-11-21T04:08:36Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:08:36Z
# QA_AUDIT: 2026-11-21T04:08:36Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""Algorithmic mechanics for incremental Hindley-Milner type linking.

The module supplies the pure equational and graph algorithms consumed by the
type linker: substitution, occurs-checked unification, dependency partitioning,
polymorphic generalization, concrete constraint discharge, coherence checks,
and canonical exported signature digests.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Iterable, Iterator, Mapping, Optional, Sequence

from support.lib.framework import unreachable

from .type_link_old import (
    App,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    MethodSig,
    Record,
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeTerm,
    Var,
)

MAX_DISCHARGE_DEPTH = 32


@dataclass
class MechanicsError(Exception):
    """Internal failure raised by the external mechanics.

    Args:
        message: Diagnostic description of the failure.
    """

    message: str


@dataclass
class UnificationError(MechanicsError):
    """Raised when two type terms cannot be unified."""


@dataclass
class CoherenceError(MechanicsError):
    """Raised when a coherence or discharge invariant is violated."""


@dataclass
class InferenceError(MechanicsError):
    """Raised when an inference invariant is violated."""


def term_children(term: TypeTerm) -> tuple[TypeTerm, ...]:
    """Return the direct subterms of a type term.

    Args:
        term: Type term to decompose.

    Returns:
        Ordered tuple of immediate child terms.
    """
    if isinstance(term, TVar):
        return ()
    if isinstance(term, TCon):
        return term.args
    if isinstance(term, TFun):
        return (term.param, term.ret)
    if isinstance(term, TRecord):
        return tuple(field_type for _, field_type in term.fields)
    if isinstance(term, TProj):
        return (term.target,)
    with unreachable:
        return ()


def free_type_vars(term: TypeTerm) -> set[str]:
    """Collect the free type variable names occurring in a term.

    Args:
        term: Type term to inspect.

    Returns:
        Set of variable names occurring in the term.
    """
    if isinstance(term, TVar):
        return {term.name}
    names: set[str] = set()
    for child in term_children(term):
        names.update(free_type_vars(child))
    return names


def has_duplicate_fields(fields: Sequence[tuple[str, TypeTerm]]) -> bool:
    """Determine whether a record field sequence repeats a field name.

    Args:
        fields: Ordered record field sequence.

    Returns:
        True when a field name appears more than once.
    """
    seen: set[str] = set()
    for name, _ in fields:
        if name in seen:
            return True
        seen.add(name)
    return False


def find_duplicate_record(term: TypeTerm) -> bool:
    """Determine whether any record nested in a term repeats a field name.

    Args:
        term: Type term to inspect.

    Returns:
        True when a nested record has duplicate field names.
    """
    if isinstance(term, TRecord) and has_duplicate_fields(term.fields):
        return True
    return any(find_duplicate_record(child) for child in term_children(term))


def apply_subst(subst: Mapping[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    """Apply a variable substitution homomorphically over a type term.

    Args:
        subst: Variable-to-term substitution mapping.
        term: Type term to rewrite.

    Returns:
        Rewritten type term with all mapped variables replaced.
    """
    if isinstance(term, TVar):
        return subst.get(term.name, term)
    if isinstance(term, TCon):
        return TCon(term.name, tuple(apply_subst(subst, arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(apply_subst(subst, term.param), apply_subst(subst, term.ret))
    if isinstance(term, TRecord):
        return TRecord(tuple((name, apply_subst(subst, field)) for name, field in term.fields))
    if isinstance(term, TProj):
        return TProj(
            apply_subst(subst, term.target),
            term.trait_name,
            term.assoc_name,
        )
    with unreachable:
        return term


def apply_constraint_subst(
    subst: Mapping[str, TypeTerm],
    constraint: TraitConstraint,
) -> TraitConstraint:
    """Apply a substitution to a single trait constraint.

    Args:
        subst: Variable-to-term substitution mapping.
        constraint: Trait constraint to rewrite.

    Returns:
        Rewritten trait constraint.
    """
    return TraitConstraint(constraint.trait_name, apply_subst(subst, constraint.target))


def bind_var(
    name: str,
    term: TypeTerm,
    subst: Mapping[str, TypeTerm],
) -> dict[str, TypeTerm]:
    """Bind a type variable to a term after an occurs check.

    Args:
        name: Variable name being bound.
        term: Term the variable is bound to.
        subst: Existing substitution.

    Returns:
        Extended substitution.

    Raises:
        UnificationError: When the variable occurs inside the bound term.
    """
    if name in free_type_vars(term):
        raise UnificationError(f"occurs check rejected binding {name}")
    extended = dict(subst)
    extended[name] = term
    return extended


def _unify_sequence(
    left: Sequence[TypeTerm],
    right: Sequence[TypeTerm],
    subst: Mapping[str, TypeTerm],
) -> dict[str, TypeTerm]:
    current = dict(subst)
    for left_term, right_term in zip(left, right):
        current = unify(left_term, right_term, current)
    return current


def _unify_records(
    left: TRecord,
    right: TRecord,
    subst: Mapping[str, TypeTerm],
) -> dict[str, TypeTerm]:
    left_fields = {name: field for name, field in left.fields}
    right_fields = {name: field for name, field in right.fields}
    if set(left_fields) != set(right_fields):
        raise UnificationError("record types have different field sets")
    current = dict(subst)
    for name in sorted(left_fields):
        current = unify(left_fields[name], right_fields[name], current)
    return current


def unify(
    left: TypeTerm,
    right: TypeTerm,
    subst: Optional[Mapping[str, TypeTerm]] = None,
) -> dict[str, TypeTerm]:
    """Structurally unify two type terms with an occurs check.

    Args:
        left: First term.
        right: Second term.
        subst: Substitution accumulated so far.

    Returns:
        Most general unifying substitution.

    Raises:
        UnificationError: When the terms cannot be unified.
    """
    current = dict(subst) if subst is not None else {}
    resolved_left = apply_subst(current, left)
    resolved_right = apply_subst(current, right)
    if resolved_left == resolved_right:
        return current
    if isinstance(resolved_left, TVar):
        return bind_var(resolved_left.name, resolved_right, current)
    if isinstance(resolved_right, TVar):
        return bind_var(resolved_right.name, resolved_left, current)
    if isinstance(resolved_left, TCon) and isinstance(resolved_right, TCon):
        if resolved_left.name != resolved_right.name:
            raise UnificationError("type constructors differ")
        if len(resolved_left.args) != len(resolved_right.args):
            raise UnificationError("type constructor arity differs")
        return _unify_sequence(resolved_left.args, resolved_right.args, current)
    if isinstance(resolved_left, TFun) and isinstance(resolved_right, TFun):
        updated = unify(resolved_left.param, resolved_right.param, current)
        return unify(resolved_left.ret, resolved_right.ret, updated)
    if isinstance(resolved_left, TRecord) and isinstance(resolved_right, TRecord):
        return _unify_records(resolved_left, resolved_right, current)
    if isinstance(resolved_left, TProj) and isinstance(resolved_right, TProj):
        if resolved_left.trait_name != resolved_right.trait_name:
            raise UnificationError("distinct associated type projections cannot unify")
        if resolved_left.assoc_name != resolved_right.assoc_name:
            raise UnificationError("distinct associated type projections cannot unify")
        return unify(resolved_left.target, resolved_right.target, current)
    raise UnificationError("incompatible type terms")


def freshen_term(
    term: TypeTerm,
    counter: Optional[list[int]] = None,
) -> tuple[TypeTerm, dict[str, TypeTerm]]:
    """Rename the free variables of a term to fresh variable names.

    Args:
        term: Term whose free variables should be freshened.
        counter: Mutable fresh-name counter shared across calls.

    Returns:
        Tuple of the freshened term and the original-to-fresh rename mapping.
    """
    names = sorted(free_type_vars(term))
    state = counter if counter is not None else [0]
    rename: dict[str, TypeTerm] = {}
    for name in names:
        rename[name] = TVar(f"_fresh{state[0]}")
        state[0] += 1
    return apply_subst(rename, term), rename


def projection_key(projection: TProj) -> str:
    """Build a stable identity key for an associated type projection.

    Args:
        projection: Projection term to identify.

    Returns:
        Stable textual key for cycle detection.
    """
    return f"{projection.trait_name}::{projection.assoc_name}::{projection.target!r}"


def reduce_projection(
    projection: TProj,
    impls: Sequence[TraitImpl],
) -> Optional[TypeTerm]:
    """Reduce a projection against the unique visible implementation head matching it.

    Args:
        projection: Projection term to reduce.
        impls: Visible trait implementations.

    Returns:
        Associated type term bound by the unique matching implementation, or None.

    Raises:
        CoherenceError: When more than one matching implementation binds the name.
    """
    matches: list[TypeTerm] = []
    for impl in impls:
        if impl.trait_name != projection.trait_name:
            continue
        fresh, rename = freshen_term(impl.head)
        try:
            matched = unify(fresh, projection.target, {})
        except UnificationError:
            continue
        for assoc_name, bound_term in impl.assoc_bindings:
            if assoc_name == projection.assoc_name:
                matches.append(apply_subst(matched, apply_subst(rename, bound_term)))
    if not matches:
        return None
    if len(matches) > 1:
        raise CoherenceError("associated type projection is ambiguous")
    return matches[0]


def normalize_type(
    term: TypeTerm,
    impls: Sequence[TraitImpl] = (),
    subst: Optional[Mapping[str, TypeTerm]] = None,
    seen: frozenset[str] = frozenset(),
) -> TypeTerm:
    """Normalize a term by reducing projections and sorting record fields.

    Args:
        term: Type term to normalize.
        impls: Visible trait implementations used for projection reduction.
        subst: Substitution applied before normalization.
        seen: Projection keys already reduced on this path.

    Returns:
        Normalized type term.

    Raises:
        CoherenceError: When projection reduction is ambiguous.
    """
    current = subst if subst is not None else {}
    resolved = apply_subst(current, term)
    if isinstance(resolved, TVar):
        return resolved
    if isinstance(resolved, TCon):
        return TCon(
            resolved.name,
            tuple(normalize_type(arg, impls, current, seen) for arg in resolved.args),
        )
    if isinstance(resolved, TFun):
        return TFun(
            normalize_type(resolved.param, impls, current, seen),
            normalize_type(resolved.ret, impls, current, seen),
        )
    if isinstance(resolved, TRecord):
        fields = tuple(
            sorted(
                (
                    (name, normalize_type(field, impls, current, seen))
                    for name, field in resolved.fields
                ),
                key=lambda pair: pair[0],
            )
        )
        return TRecord(fields)
    if isinstance(resolved, TProj):
        inner = normalize_type(resolved.target, impls, current, seen)
        projection = TProj(inner, resolved.trait_name, resolved.assoc_name)
        key = projection_key(projection)
        if key in seen:
            return projection
        reduced = reduce_projection(projection, impls)
        if reduced is None:
            return projection
        return normalize_type(reduced, impls, current, seen | {key})
    with unreachable:
        return resolved


def strongly_connected_components(
    dependencies: Mapping[str, Sequence[str]],
) -> tuple[tuple[str, ...], ...]:
    """Partition a dependency graph into dependency-first strongly connected components.

    Args:
        dependencies: Mapping from node to the nodes it directly depends on.

    Returns:
        Tuple of components ordered so that dependencies precede dependents.
    """
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[tuple[str, ...]] = []
    counter = [0]

    def visit(node: str) -> None:
        index[node] = counter[0]
        low[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for neighbor in sorted(dependencies[node]):
            if neighbor not in index:
                visit(neighbor)
                low[node] = min(low[node], low[neighbor])
            elif neighbor in on_stack:
                low[node] = min(low[node], index[neighbor])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            components.append(tuple(sorted(component)))

    for node in sorted(dependencies):
        if node not in index:
            visit(node)
    return tuple(components)


def find_cycle(dependencies: Mapping[str, Sequence[str]]) -> Optional[tuple[str, ...]]:
    """Find one directed dependency cycle in a graph.

    Args:
        dependencies: Mapping from node to the nodes it directly depends on.

    Returns:
        Ordered tuple of nodes forming a cycle, or None when the graph is acyclic.
    """
    visiting: set[str] = set()
    visited: set[str] = set()
    path: list[str] = []

    def visit(node: str) -> Optional[tuple[str, ...]]:
        visiting.add(node)
        path.append(node)
        for neighbor in sorted(dependencies[node]):
            if neighbor in visiting:
                start = path.index(neighbor)
                return tuple(path[start:]) + (neighbor,)
            if neighbor not in visited:
                found = visit(neighbor)
                if found is not None:
                    return found
        path.pop()
        visiting.discard(node)
        visited.add(node)
        return None

    for node in sorted(dependencies):
        if node not in visited:
            found = visit(node)
            if found is not None:
                return found
    return None


def topological_order(dependencies: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    """Compute a deterministic dependency-first topological ordering of a graph.

    Args:
        dependencies: Mapping from node to the nodes it directly depends on.

    Returns:
        Tuple of nodes with dependencies before dependents.

    Raises:
        CoherenceError: When the graph contains a cycle.
    """
    ordered: list[str] = []
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visited:
            return
        visited.add(node)
        for neighbor in sorted(dependencies[node]):
            if neighbor not in visited:
                visit(neighbor)
        ordered.append(node)

    for node in sorted(dependencies):
        visit(node)
    return tuple(ordered)


def reverse_dependents(
    module_id: str,
    dependencies: Mapping[str, Sequence[str]],
) -> tuple[str, ...]:
    """Collect the transitive modules that directly or indirectly depend on a module.

    Args:
        module_id: Module whose dependents are collected.
        dependencies: Mapping from node to the nodes it directly depends on.

    Returns:
        Deterministically ordered transitive dependents.
    """
    dependents: list[str] = []
    frontier = [module_id]
    while frontier:
        current = frontier.pop()
        for candidate in sorted(dependencies):
            if candidate in dependents:
                continue
            if candidate != module_id and current in dependencies[candidate]:
                dependents.append(candidate)
                frontier.append(candidate)
    return tuple(sorted(dependents))


def visible_modules(
    module_id: str,
    dependencies: Mapping[str, Sequence[str]],
) -> tuple[str, ...]:
    """Collect the transitive import closure rooted at a module.

    Args:
        module_id: Root module identifier.
        dependencies: Mapping from module to its direct imports.

    Returns:
        Deterministically ordered closure including the root module.
    """
    seen: set[str] = {module_id}
    frontier = [module_id]
    while frontier:
        current = frontier.pop()
        for imported in dependencies[current]:
            if imported not in seen:
                seen.add(imported)
                frontier.append(imported)
    return tuple(sorted(seen))


def visible_traits(
    closure: Sequence[str],
    traits_by_module: Mapping[str, Sequence[TraitDef]],
) -> dict[str, TraitDef]:
    """Collect trait definitions visible across a module closure.

    Args:
        closure: Ordered module identifiers in the visibility closure.
        traits_by_module: Trait declarations keyed by module identifier.

    Returns:
        Trait definitions keyed by trait name.
    """
    collected: dict[str, TraitDef] = {}
    for module_id in closure:
        for trait in traits_by_module.get(module_id, ()):
            collected[trait.name] = trait
    return collected


def visible_impls(
    closure: Sequence[str],
    impls_by_module: Mapping[str, Sequence[TraitImpl]],
) -> tuple[TraitImpl, ...]:
    """Collect trait implementations visible across a module closure.

    Args:
        closure: Ordered module identifiers in the visibility closure.
        impls_by_module: Trait implementations keyed by module identifier.

    Returns:
        Ordered tuple of visible implementations.
    """
    collected: list[TraitImpl] = []
    for module_id in closure:
        collected.extend(impls_by_module.get(module_id, ()))
    return tuple(collected)


def head_constructor(term: TypeTerm) -> Optional[str]:
    """Return the outermost nominal type constructor of a term, if any.

    Args:
        term: Type term to inspect.

    Returns:
        Outer constructor name or None for non-constructor terms.
    """
    if isinstance(term, TCon):
        return term.name
    return None


def check_trait_def(module_id: str, trait: TraitDef) -> None:
    """Validate that a trait declares no duplicate methods or associated types.

    Args:
        module_id: Module declaring the trait.
        trait: Trait definition to validate.

    Raises:
        CoherenceError: When a method or associated type name is duplicated.
    """
    method_names = [method.name for method in trait.methods]
    if len(method_names) != len(set(method_names)):
        raise CoherenceError(f"trait {trait.name} in {module_id} has duplicate methods")
    if len(trait.assoc_types) != len(set(trait.assoc_types)):
        raise CoherenceError(f"trait {trait.name} in {module_id} has duplicate associated types")


def check_supertrait_acyclic(traits: Mapping[str, TraitDef]) -> None:
    """Validate that the visible supertrait relation is acyclic.

    Args:
        traits: Visible trait definitions keyed by trait name.

    Raises:
        CoherenceError: When the supertrait graph contains a cycle.
    """
    graph = {
        name: [super_name for super_name in trait.supertraits if super_name in traits]
        for name, trait in traits.items()
    }
    if find_cycle(graph) is not None:
        raise CoherenceError("visible trait supertraits form a cycle")


def check_impl_orphan(
    module_id: str,
    impl: TraitImpl,
    local_traits: set[str],
    local_decls: set[str],
) -> None:
    """Validate that an implementation is legal under the orphan rule.

    Args:
        module_id: Module declaring the implementation.
        impl: Trait implementation to validate.
        local_traits: Trait names declared by the module.
        local_decls: Type constructors declared by the module.

    Raises:
        CoherenceError: When neither the trait nor the head constructor is local.
    """
    head_name = head_constructor(impl.head)
    if impl.trait_name not in local_traits and (head_name is None or head_name not in local_decls):
        raise CoherenceError(f"impl of {impl.trait_name} in {module_id} violates the orphan rule")


def check_impl_bounds(
    module_id: str,
    impl: TraitImpl,
    impls: Sequence[TraitImpl],
) -> None:
    """Validate that each declared implementation bound is entailed by a visible impl.

    Args:
        module_id: Module declaring the implementation.
        impl: Trait implementation whose bounds are validated.
        impls: Visible trait implementations.

    Raises:
        CoherenceError: When a bound has no entailing visible implementation.
    """
    for bound in impl.bounds:
        entailed = False
        for candidate in impls:
            if candidate.trait_name == bound.trait_name:
                try:
                    unify(candidate.head, bound.target, {})
                except UnificationError:
                    continue
                entailed = True
                break
        if not entailed:
            raise CoherenceError(f"impl of {impl.trait_name} in {module_id} has an unentailed bound")


def check_impl_overlap(
    module_id: str,
    impl: TraitImpl,
    impls: Sequence[TraitImpl],
) -> None:
    """Validate that an implementation head does not overlap a visible head of the same trait.

    Args:
        module_id: Module declaring the implementation.
        impl: Newly declared implementation.
        impls: Visible implementations including the new one.

    Raises:
        CoherenceError: When two same-trait heads unify after freshening.
    """
    for candidate in impls:
        if candidate is impl or candidate.trait_name != impl.trait_name:
            continue
        counter = [0]
        left, _ = freshen_term(impl.head, counter)
        right, _ = freshen_term(candidate.head, counter)
        try:
            unify(left, right, {})
        except UnificationError:
            continue
        raise CoherenceError(f"impl heads for trait {impl.trait_name} in {module_id} overlap")


def check_projection_heads(impl: TraitImpl, traits: Sequence[TraitDef]) -> None:
    """Validate that associated type bindings are unique and declared by the trait.

    Args:
        impl: Trait implementation to validate.
        traits: Trait definitions in the visible closure.

    Raises:
        CoherenceError: When a binding repeats a name or is not declared by the trait.
    """
    names = [name for name, _ in impl.assoc_bindings]
    if len(names) != len(set(names)):
        raise CoherenceError(f"impl of {impl.trait_name} has duplicate associated type bindings")
    declared: set[str] = set()
    for trait in traits:
        if trait.name == impl.trait_name:
            declared.update(trait.assoc_types)
    for name in names:
        if declared and name not in declared:
            raise CoherenceError(f"impl of {impl.trait_name} binds an undeclared associated type")


def check_record_terms(terms: Iterable[TypeTerm], context: str) -> None:
    """Validate that no term contains a record with duplicate field names.

    Args:
        terms: Type terms to inspect.
        context: Diagnostic description of where the terms came from.

    Raises:
        InferenceError: When a nested record repeats a field name.
    """
    for term in terms:
        if find_duplicate_record(term):
            raise InferenceError(f"{context} contains a record with duplicate field names")


def expression_terms(expr: Expr) -> Iterator[TypeTerm]:
    """Collect the type terms mentioned directly by an expression node.

    Args:
        expr: Expression to inspect.

    Yields:
        Type terms syntactically embedded in the expression.
    """
    if isinstance(expr, Var):
        return
    if isinstance(expr, Lit):
        yield TCon(expr.kind)
        return
    if isinstance(expr, Record):
        for _, field_expr in expr.fields:
            yield from expression_terms(field_expr)
        return
    if isinstance(expr, FieldAccess):
        yield from expression_terms(expr.target)
        return
    if isinstance(expr, TraitMethodCall):
        yield TCon(expr.trait_name)
        yield from expression_terms(expr.receiver)
        for argument in expr.args:
            yield from expression_terms(argument)
        return
    if isinstance(expr, Lam):
        yield from expression_terms(expr.body)
        return
    if isinstance(expr, App):
        yield from expression_terms(expr.func)
        yield from expression_terms(expr.arg)
        return
    if isinstance(expr, Let):
        yield from expression_terms(expr.value)
        yield from expression_terms(expr.body)
        return
    with unreachable:
        return


def module_type_terms(records: Sequence[object]) -> Iterator[TypeTerm]:
    """Collect type terms embedded in module trait and implementation declarations.

    Args:
        records: Trait and implementation declarations to inspect.

    Yields:
        Type terms declared by the records.
    """
    for record in records:
        if isinstance(record, TraitDef):
            for method in record.methods:
                yield from method.params
                yield method.ret
        elif isinstance(record, TraitImpl):
            yield record.head
            for bound in record.bounds:
                yield bound.target
            for _, term in record.assoc_bindings:
                yield term
        else:
            with unreachable:
                return


def generalize(
    body: TypeTerm,
    environment_vars: Iterable[str],
    constraints: Sequence[TraitConstraint] = (),
) -> Scheme:
    """Quantify the type variables of a term that are absent from the environment.

    Args:
        body: Type term to generalize.
        environment_vars: Free variables of the typing environment.
        constraints: Trait constraints retained by the scheme.

    Returns:
        Generalized scheme with deterministically ordered quantified variables.
    """
    quantified = tuple(sorted(free_type_vars(body) - set(environment_vars)))
    return Scheme(quantified, body, canonical_constraints(constraints))


def check_constraint_scope(
    scheme: Scheme,
    environment_vars: Iterable[str],
) -> None:
    """Validate that retained constraints only mention in-scope type variables.

    Args:
        scheme: Generalized scheme to validate.
        environment_vars: Free variables of the typing environment.

    Raises:
        CoherenceError: When a constraint mentions a variable that is neither
            quantified in the body nor free in the environment.
    """
    body_vars = free_type_vars(scheme.body)
    environment = set(environment_vars)
    for constraint in scheme.constraints:
        stray = free_type_vars(constraint.target) - body_vars - environment
        if stray:
            raise CoherenceError(f"constraint on trait {constraint.trait_name} is unscoped")


def instantiate(
    scheme: Scheme,
    counter: Optional[list[int]] = None,
) -> tuple[TypeTerm, tuple[TraitConstraint, ...]]:
    """Replace a scheme's quantified variables with fresh unification variables.

    Args:
        scheme: Scheme to instantiate.
        counter: Mutable fresh-name counter shared across calls.

    Returns:
        Tuple of the instantiated body and instantiated constraints.
    """
    state = counter if counter is not None else [0]
    rename: dict[str, TypeTerm] = {}
    for name in scheme.quantified:
        rename[name] = TVar(f"_inst{state[0]}")
        state[0] += 1
    return (
        apply_subst(rename, scheme.body),
        tuple(apply_constraint_subst(rename, constraint) for constraint in scheme.constraints),
    )


def is_concrete(term: TypeTerm) -> bool:
    """Determine whether a term contains no type variables.

    Args:
        term: Type term to inspect.

    Returns:
        True when the term has no free type variables.
    """
    return not free_type_vars(term)


def expand_constraint(
    constraint: TraitConstraint,
    traits: Mapping[str, TraitDef],
) -> tuple[TraitConstraint, ...]:
    """Expand a concrete constraint into its trait's supertrait obligations.

    Args:
        constraint: Concrete constraint to expand.
        traits: Visible trait definitions.

    Returns:
        Tuple consisting of the constraint followed by its supertrait constraints.
    """
    trait = traits.get(constraint.trait_name)
    if trait is None:
        return (constraint,)
    expanded = [constraint]
    for super_name in trait.supertraits:
        expanded.append(TraitConstraint(super_name, constraint.target))
    return tuple(expanded)


def drop_subsumed(
    constraints: Sequence[TraitConstraint],
    traits: Mapping[str, TraitDef],
) -> tuple[TraitConstraint, ...]:
    """Drop constraints subsumed by a supertrait constraint on the same target.

    Args:
        constraints: Canonicalized constraints.
        traits: Visible trait definitions.

    Returns:
        Deterministically ordered constraints with subsumed entries removed.
    """
    kept: list[TraitConstraint] = []
    for constraint in constraints:
        subsumed = False
        for other in constraints:
            if other is constraint or other.target != constraint.target:
                continue
            if constraint.trait_name in traits.get(other.trait_name, TraitDef("", "")).supertraits:
                subsumed = True
                break
        if not subsumed and constraint not in kept:
            kept.append(constraint)
    return tuple(sorted(kept, key=lambda item: (item.trait_name, repr(item.target))))


def reduce_constraints(
    constraints: Sequence[TraitConstraint],
    traits: Mapping[str, TraitDef],
    depth: int = 0,
) -> tuple[TraitConstraint, ...]:
    """Recursively discharge concrete constraints and drop supertrait-subsumed bounds.

    Args:
        constraints: Constraints to reduce.
        traits: Visible trait definitions.
        depth: Current discharge depth.

    Returns:
        Reduced constraints in deterministic order.

    Raises:
        CoherenceError: When discharge exceeds the depth limit.
    """
    if depth > MAX_DISCHARGE_DEPTH:
        raise CoherenceError("constraint discharge exceeded the depth limit")
    reduced: list[TraitConstraint] = []
    for constraint in constraints:
        canon = canonical_constraint(constraint)
        reduced.append(canon)
        if is_concrete(canon.target):
            expanded = expand_constraint(canon, traits)
            reduced.extend(reduce_constraints(expanded[1:], traits, depth + 1))
    return drop_subsumed(reduced, traits)


def canonical_constraint(constraint: TraitConstraint) -> TraitConstraint:
    """Canonicalize a constraint by normalizing and sorting its target record.

    Args:
        constraint: Constraint to canonicalize.

    Returns:
        Canonicalized constraint.
    """
    return TraitConstraint(constraint.trait_name, canonical_term(constraint.target))


def canonical_constraints(constraints: Sequence[TraitConstraint]) -> tuple[TraitConstraint, ...]:
    """Canonicalize and deterministically order a constraint sequence.

    Args:
        constraints: Constraints to canonicalize.

    Returns:
        Ordered tuple of canonical constraints.
    """
    canonical = [canonical_constraint(constraint) for constraint in constraints]
    return tuple(sorted(canonical, key=lambda item: (item.trait_name, repr(item.target))))


def canonical_term(term: TypeTerm) -> TypeTerm:
    """Canonicalize a term by sorting record fields recursively.

    Args:
        term: Type term to canonicalize.

    Returns:
        Canonicalized type term.
    """
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(canonical_term(arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(canonical_term(term.param), canonical_term(term.ret))
    if isinstance(term, TRecord):
        fields = tuple(
            sorted(
                ((name, canonical_term(field)) for name, field in term.fields),
                key=lambda pair: pair[0],
            )
        )
        return TRecord(fields)
    if isinstance(term, TProj):
        return TProj(canonical_term(term.target), term.trait_name, term.assoc_name)
    with unreachable:
        return term


def first_appearance_vars(term: TypeTerm) -> Iterator[str]:
    """Yield the free variable names of a term in first-appearance pre-order.

    Args:
        term: Type term to traverse.

    Yields:
        Variable names in first-appearance order.
    """
    if isinstance(term, TVar):
        yield term.name
        return
    for child in term_children(term):
        yield from first_appearance_vars(child)


def alpha_normalize(scheme: Scheme) -> Scheme:
    """Rename quantified variables in first-appearance order to t0, t1, and so on.

    Args:
        scheme: Scheme to alpha-normalize.

    Returns:
        Canonical alpha-equivalent scheme.
    """
    body = canonical_term(scheme.body)
    constraints = canonical_constraints(scheme.constraints)
    order: list[str] = []
    for name in first_appearance_vars(body):
        if name in scheme.quantified and name not in order:
            order.append(name)
    rename = {name: TVar(f"t{index}") for index, name in enumerate(order)}
    return Scheme(
        tuple(f"t{index}" for index, _ in enumerate(order)),
        apply_subst(rename, body),
        tuple(apply_constraint_subst(rename, constraint) for constraint in constraints),
    )


def canonical_trait(trait: TraitDef) -> TraitDef:
    """Canonicalize a trait definition for digest comparison.

    Args:
        trait: Trait definition to canonicalize.

    Returns:
        Deterministically ordered trait definition.
    """
    methods = tuple(
        sorted(
            (
                MethodSig(
                    method.name,
                    tuple(canonical_term(param) for param in method.params),
                    canonical_term(method.ret),
                )
                for method in trait.methods
            ),
            key=lambda method: method.name,
        )
    )
    return TraitDef(
        trait.name,
        trait.type_param,
        tuple(sorted(trait.supertraits)),
        methods,
        tuple(sorted(trait.assoc_types)),
    )


def canonical_impl_head(impl: TraitImpl) -> tuple[str, TypeTerm]:
    """Canonicalize an implementation into a trait name and normalized head pairing.

    Args:
        impl: Implementation to canonicalize.

    Returns:
        Pairing of trait name and canonical alpha-normalized head.
    """
    fresh, _ = freshen_term(impl.head)
    normalized = alpha_normalize(Scheme(tuple(sorted(free_type_vars(fresh))), fresh))
    return impl.trait_name, normalized.body


def signature_digest(
    bindings: Mapping[str, Scheme],
    type_decls: Sequence[str],
    traits: Sequence[TraitDef],
    impls: Sequence[TraitImpl],
) -> str:
    """Build a stable digest of a module's exported signature.

    Args:
        bindings: Exported binding schemes keyed by binding name.
        type_decls: Locally declared nominal type constructors.
        traits: Trait definitions declared by the module.
        impls: Trait implementations declared by the module.

    Returns:
        Hexadecimal digest that changes exactly when the canonical signature changes.
    """
    parts: list[str] = []
    for name in sorted(bindings):
        normalized = alpha_normalize(bindings[name])
        parts.append(f"binding:{name}:{normalized!r}")
    for decl in sorted(type_decls):
        parts.append(f"type:{decl}")
    for trait in sorted((canonical_trait(trait) for trait in traits), key=lambda item: item.name):
        parts.append(f"trait:{trait!r}")
    for trait_name, head in sorted(
        (canonical_impl_head(impl) for impl in impls),
        key=lambda item: (item[0], repr(item[1])),
    ):
        parts.append(f"impl:{trait_name}:{head!r}")
    payload = "\n".join(parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def predicate_is_syntactic_value(expr: Expr) -> bool:
    """Determine whether an expression is a syntactic value eligible for generalization.

    Args:
        expr: Expression to classify.

    Returns:
        True for variables, lambdas, and literals, which are values.
    """
    return isinstance(expr, (Var, Lam, Lit))


def method_lookup(
    trait: TraitDef,
    method_name: str,
) -> Optional[MethodSig]:
    """Find a method signature declared by a trait.

    Args:
        trait: Trait definition to search.
        method_name: Method identifier.

    Returns:
        Matching method signature, or None when the trait does not declare it.
    """
    for method in trait.methods:
        if method.name == method_name:
            return method
    return None


def dispatch_type(
    trait: TraitDef,
    method: MethodSig,
    receiver_type: TypeTerm,
) -> tuple[TypeTerm, tuple[TypeTerm, ...], tuple[TraitConstraint, ...]]:
    """Compute the instantiated type of a trait method dispatch.

    Args:
        trait: Trait declaring the method.
        method: Method signature being dispatched.
        receiver_type: Inferred receiver type.

    Returns:
        Tuple of the instantiated result type and argument types alongside the
        trait constraint imposed on the receiver.
    """
    rename: dict[str, TypeTerm] = {trait.type_param: receiver_type}
    params = tuple(apply_subst(rename, param) for param in method.params)
    result = apply_subst(rename, method.ret)
    return result, params, (TraitConstraint(trait.name, receiver_type),)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:08:36Z
# LAST_CHANGED: 2026-11-21T04:08:36Z
# CHANGES:
# - [2026-11-21T04:08:36Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:08:36Z
# QA_AUDIT: 2026-11-21T04:08:36Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait verifier, and linker."""

from __future__ import annotations

import hashlib
from typing import Collection, Iterable, Mapping, Optional, Sequence

from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import InTier, SystemTier, singleton

from . import type_link_old
from . import type_link_old_ext
from .type_link_old import (
    App,
    BindingDef,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    MethodSig,
    ModuleDef,
    Record,
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeLinkError,
    TypeTerm,
    UnknownModuleError,
    DuplicateModuleError,
    MissingImportError,
    ModuleDependencyCycleError,
    TraitCoherenceError,
    Var,
    WorkspaceReport,
)


def _typed_error(error: type_link_old_ext.InferenceError) -> TypeCheckError:
    """Translate an internal mechanics inference failure into a contract error.

    Args:
        error: Internal inference failure.

    Returns:
        Contract type checking error carrying the diagnostic.
    """
    return TypeCheckError(str(error), "", "")


class _Inferencer:
    """Per-module Hindley-Milner inference session."""

    def __init__(
        self,
        module: ModuleDef,
        modules: Mapping[str, ModuleDef],
        schemes: Mapping[str, Mapping[str, Scheme]],
        traits: Mapping[str, TraitDef],
        impls: Sequence[TraitImpl],
        local_names: Collection[str],
    ) -> None:
        self._module = module
        self._modules = modules
        self._schemes = schemes
        self._traits = traits
        self._impls = impls
        self._local_names = set(local_names)
        self._subst: dict[str, TypeTerm] = {}
        self._counter = 0
        self._binding_name = ""
        self._schemes_of: dict[str, Scheme] = {}

    def fresh(self) -> TVar:
        """Allocate a fresh unification variable.

        Returns:
            Fresh type variable term.
        """
        self._counter += 1
        return TVar(f"_t{self._counter}")

    def resolve(self, term: TypeTerm) -> TypeTerm:
        """Resolve a term under the accumulated substitution.

        Args:
            term: Term to resolve.

        Returns:
            Resolved term.
        """
        return type_link_old_ext.apply_subst(self._subst, term)

    def unify(self, left: TypeTerm, right: TypeTerm) -> None:
        """Unify two terms and record the resulting substitution.

        Args:
            left: First term.
            right: Second term.

        Raises:
            TypeCheckError: When the terms cannot be unified.
        """
        try:
            self._subst = type_link_old_ext.unify(left, right, self._subst)
        except type_link_old_ext.UnificationError as error:
            raise TypeCheckError(str(error), self._module.module_id, self._binding_name)

    def free_environment_vars(self, environment: Mapping[str, Scheme]) -> set[str]:
        """Collect the free variables of a typing environment.

        Args:
            environment: Typing environment.

        Returns:
            Set of free variable names.
        """
        names: set[str] = set()
        for scheme in environment.values():
            names.update(type_link_old_ext.free_type_vars(self.resolve(scheme.body)))
        return names

    def lookup(self, name: str, environment: Mapping[str, Scheme]) -> Scheme:
        """Resolve a variable reference to a scheme.

        Args:
            name: Local or import-qualified binding reference.
            environment: Typing environment in scope.

        Returns:
            Binding scheme to instantiate.

        Raises:
            TypeCheckError: When the reference is unresolved or ambiguous.
        """
        if "." in name:
            module_id, _, binding_name = name.partition(".")
            if module_id not in self._module.imports:
                raise TypeCheckError(
                    f"module {module_id} is not directly imported",
                    self._module.module_id,
                    self._binding_name,
                )
            schemes = self._schemes.get(module_id)
            if schemes is None or binding_name not in schemes:
                raise TypeCheckError(
                    f"binding {binding_name} is not exported by {module_id}",
                    self._module.module_id,
                    self._binding_name,
                )
            return schemes[binding_name]
        local = environment.get(name)
        if local is not None:
            return local
        matches = [
            imported[name]
            for imported in self._schemes.values()
            if name in imported
        ]
        if len(matches) != 1:
            raise TypeCheckError(
                f"binding {name} is not unambiguously imported",
                self._module.module_id,
                self._binding_name,
            )
        return matches[0]

    def instantiate(self, scheme: Scheme) -> tuple[TypeTerm, list[TraitConstraint]]:
        """Instantiate a scheme with fresh variables.

        Args:
            scheme: Scheme to instantiate.

        Returns:
            Tuple of the instantiated body and constraints.
        """
        counter = [self._counter]
        body, constraints = type_link_old_ext.instantiate(scheme, counter)
        self._counter = counter[0]
        return body, list(constraints)

    def normalize(self, term: TypeTerm) -> TypeTerm:
        """Normalize a term by reducing projections under the accumulated substitution.

        Args:
            term: Term to normalize.

        Returns:
            Normalized term.
        """
        return type_link_old_ext.normalize_type(term, self._impls, self._subst)

    def infer(self, expr: Expr, environment: dict[str, Scheme]) -> tuple[TypeTerm, list[TraitConstraint]]:
        """Infer the type of an expression and the constraints it imposes.

        Args:
            expr: Expression to infer.
            environment: Typing environment.

        Returns:
            Tuple of the inferred type and accumulated constraints.
        """
        if isinstance(expr, Var):
            scheme = self.lookup(expr.name, environment)
            return self.instantiate(scheme)
        if isinstance(expr, Lit):
            return TCon(expr.kind), []
        if isinstance(expr, Lam):
            parameter = self.fresh()
            extended = dict(environment)
            extended[expr.param] = Scheme((), parameter)
            body, constraints = self.infer(expr.body, extended)
            return TFun(parameter, body), constraints
        if isinstance(expr, App):
            function, function_constraints = self.infer(expr.func, environment)
            argument, argument_constraints = self.infer(expr.arg, environment)
            result = self.fresh()
            self.unify(function, TFun(argument, result))
            return result, function_constraints + argument_constraints
        if isinstance(expr, Let):
            return self.infer_let(expr, environment)
        if isinstance(expr, Record):
            names = [name for name, _ in expr.fields]
            if len(names) != len(set(names)):
                raise TypeCheckError(
                    f"record {self._binding_name} repeats a field name",
                    self._module.module_id,
                    self._binding_name,
                )
            fields: list[tuple[str, TypeTerm]] = []
            constraints: list[TraitConstraint] = []
            for name, value in expr.fields:
                value_type, value_constraints = self.infer(value, environment)
                fields.append((name, value_type))
                constraints.extend(value_constraints)
            return TRecord(tuple(fields)), constraints
        if isinstance(expr, FieldAccess):
            return self.infer_field_access(expr, environment)
        if isinstance(expr, TraitMethodCall):
            return self.infer_trait_call(expr, environment)
        with unreachable:
            raise TypeCheckError(
                "unsupported expression form",
                self._module.module_id,
                self._binding_name,
            )

    def infer_let(
        self,
        expr: Let,
        environment: dict[str, Scheme],
    ) -> tuple[TypeTerm, list[TraitConstraint]]:
        """Infer a let expression with value-restricted let-polymorphism.

        Args:
            expr: Let expression.
            environment: Typing environment.

        Returns:
            Tuple of the inferred body type and accumulated constraints.
        """
        value_type, value_constraints = self.infer(expr.value, environment)
        extended = dict(environment)
        if type_link_old_ext.predicate_is_syntactic_value(expr.value):
            scheme = type_link_old_ext.generalize(
                value_type,
                self.free_environment_vars(environment),
                value_constraints,
            )
            self.check_scheme_scope(scheme, self.free_environment_vars(environment))
            extended[expr.name] = scheme
            return self.infer(expr.body, extended)
        extended[expr.name] = Scheme((), value_type)
        body_type, body_constraints = self.infer(expr.body, extended)
        return body_type, value_constraints + body_constraints

    def check_scheme_scope(self, scheme: Scheme, environment_vars: set[str]) -> None:
        """Validate that generalized constraints stay in scope.

        Args:
            scheme: Generalized scheme.
            environment_vars: Free variables of the environment.
        """
        try:
            type_link_old_ext.check_constraint_scope(scheme, environment_vars)
        except type_link_old_ext.CoherenceError as error:
            raise TraitCoherenceError(str(error), self._module.module_id, "")

    def reduce(self, constraints: Sequence[TraitConstraint]) -> list[TraitConstraint]:
        """Discharge concrete constraints recursively and drop subsumed bounds.

        Args:
            constraints: Constraints to reduce.

        Returns:
            Reduced constraints.

        Raises:
            TraitCoherenceError: When discharge is cyclic or exceeds the depth limit.
        """
        try:
            return list(
                type_link_old_ext.reduce_constraints(
                    constraints,
                    self._traits,
                )
            )
        except type_link_old_ext.CoherenceError as error:
            raise TraitCoherenceError(str(error), self._module.module_id, "")

    def infer_field_access(
        self,
        expr: FieldAccess,
        environment: dict[str, Scheme],
    ) -> tuple[TypeTerm, list[TraitConstraint]]:
        """Infer a closed record field projection.

        Args:
            expr: Field access expression.
            environment: Typing environment.

        Returns:
            Tuple of the projected field type and accumulated constraints.
        """
        target_type, constraints = self.infer(expr.target, environment)
        normalized = self.normalize(target_type)
        if isinstance(normalized, TRecord):
            for name, field_type in normalized.fields:
                if name == expr.field_name:
                    return field_type, constraints
            raise TypeCheckError(
                f"record has no field {expr.field_name}",
                self._module.module_id,
                self._binding_name,
            )
        field_type = self.fresh()
        self.unify(
            target_type,
            TRecord(((expr.field_name, field_type),)),
        )
        return field_type, constraints

    def infer_trait_call(
        self,
        expr: TraitMethodCall,
        environment: dict[str, Scheme],
    ) -> tuple[TypeTerm, list[TraitConstraint]]:
        """Infer a trait method dispatch.

        Args:
            expr: Trait method call expression.
            environment: Typing environment.

        Returns:
            Tuple of the dispatched result type and accumulated constraints.
        """
        trait = self._traits.get(expr.trait_name)
        if trait is None:
            raise TraitCoherenceError(
                f"trait {expr.trait_name} is not visible",
                self._module.module_id,
                expr.trait_name,
            )
        method = type_link_old_ext.method_lookup(trait, expr.method_name)
        if method is None:
            raise TraitCoherenceError(
                f"trait {expr.trait_name} has no method {expr.method_name}",
                self._module.module_id,
                expr.trait_name,
            )
        receiver_type, constraints = self.infer(expr.receiver, environment)
        result_type, params, new_constraints = type_link_old_ext.dispatch_type(
            trait,
            method,
            receiver_type,
        )
        constraints.extend(new_constraints)
        if len(params) != len(expr.args):
            raise TypeCheckError(
                f"trait method {expr.method_name} arity mismatch",
                self._module.module_id,
                self._binding_name,
            )
        for parameter, argument in zip(params, expr.args):
            argument_type, argument_constraints = self.infer(argument, environment)
            self.unify(parameter, argument_type)
            constraints.extend(argument_constraints)
        return result_type, constraints


def _expression_dependencies(expr: Expr, local: Collection[str], bound: set[str]) -> set[str]:
    """Collect local binding names a single expression depends on.

    Args:
        expr: Expression to inspect.
        local: Locally declared binding names.
        bound: Names bound by enclosing lambdas and lets.

    Returns:
        Set of referenced local binding names.
    """
    if isinstance(expr, Var):
        if "." in expr.name or expr.name in bound or expr.name not in local:
            return set()
        return {expr.name}
    if isinstance(expr, Lit):
        return set()
    if isinstance(expr, Lam):
        return _expression_dependencies(expr.body, local, bound | {expr.param})
    if isinstance(expr, App):
        return _expression_dependencies(expr.func, local, bound) | _expression_dependencies(
            expr.arg, local, bound
        )
    if isinstance(expr, Let):
        return _expression_dependencies(expr.value, local, bound) | _expression_dependencies(
            expr.body, local, bound | {expr.name}
        )
    if isinstance(expr, Record):
        result: set[str] = set()
        for _, value in expr.fields:
            result |= _expression_dependencies(value, local, bound)
        return result
    if isinstance(expr, FieldAccess):
        return _expression_dependencies(expr.target, local, bound)
    if isinstance(expr, TraitMethodCall):
        result = _expression_dependencies(expr.receiver, local, bound)
        for argument in expr.args:
            result |= _expression_dependencies(argument, local, bound)
        return result
    with unreachable:
        return set()


def _binding_dependencies(bindings: Sequence[BindingDef]) -> dict[str, tuple[str, ...]]:
    """Build the local binding dependency graph.

    Args:
        bindings: Module binding definitions.

    Returns:
        Mapping from each binding name to the local bindings it depends on.
    """
    names = [binding.name for binding in bindings]
    return {
        binding.name: tuple(
            sorted(_expression_dependencies(binding.expr, names, set()))
        )
        for binding in bindings
    }


def _definition_fingerprint(module: ModuleDef) -> str:
    """Build a stable fingerprint of a module's raw definition.

    Args:
        module: Module definition.

    Returns:
        Hexadecimal definition fingerprint.
    """
    return hashlib.sha256(repr(module).encode("utf-8")).hexdigest()


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker, InTier[SystemTier]):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker.

    INVARIANTS:
        - Registered module imports form a strict directed acyclic graph.
        - Certified modules satisfy trait supertrait acyclicity, orphan legality,
          supertrait entailment, and non-overlapping implementation heads across
          their visible transitive closure.
    """

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._rechecks: dict[str, int] = {}
        self._snapshots: dict[str, str] = {}
        self._definitions: dict[str, str] = {}
        self._schemes: dict[str, dict[str, Scheme]] = {}
        self._forced: set[str] = set()

    def _imports(self) -> dict[str, tuple[str, ...]]:
        """Project the registered import graph.

        Returns:
            Mapping from each registered module to its direct imports.
        """
        return {module_id: module.imports for module_id, module in self._modules.items()}

    def _stage(
        self,
    ) -> tuple[
        dict[str, ModuleDef],
        dict[str, bool],
        dict[str, int],
        dict[str, str],
        dict[str, str],
        dict[str, dict[str, Scheme]],
        set[str],
    ]:
        """Copy all registered state for staged mutation.

        Returns:
            Tuple of staged module, checked, recheck, snapshot, definition, scheme,
            and forced re-check sets.
        """
        return (
            dict(self._modules),
            dict(self._checked),
            dict(self._rechecks),
            dict(self._snapshots),
            dict(self._definitions),
            {module_id: dict(schemes) for module_id, schemes in self._schemes.items()},
            set(self._forced),
        )

    def _commit(
        self,
        staged: tuple[
            dict[str, ModuleDef],
            dict[str, bool],
            dict[str, int],
            dict[str, str],
            dict[str, str],
            dict[str, dict[str, Scheme]],
            set[str],
        ],
    ) -> None:
        """Install staged state as the registered state.

        Args:
            staged: Staged state tuple.
        """
        (
            self._modules,
            self._checked,
            self._rechecks,
            self._snapshots,
            self._definitions,
            self._schemes,
            self._forced,
        ) = staged

    def _validate_imports(self, modules: Mapping[str, ModuleDef]) -> tuple[str, str]:
        """Validate that every import of every module is registered.

        Args:
            modules: Candidate module registry.

        Returns:
            Tuple of the offending module and its missing import.

        Raises:
            MissingImportError: When an import is not registered.
        """
        for module_id in sorted(modules):
            for imported in modules[module_id].imports:
                if imported not in modules:
                    raise MissingImportError(
                        f"module {module_id} imports unregistered module {imported}",
                        module_id,
                        imported,
                    )
        return "", ""

    def _validate_cycle(self, modules: Mapping[str, ModuleDef]) -> None:
        """Validate that the registered import graph is acyclic.

        Args:
            modules: Candidate module registry.

        Raises:
            ModuleDependencyCycleError: When a cycle exists.
        """
        graph = {module_id: module.imports for module_id, module in modules.items()}
        cycle = type_link_old_ext.find_cycle(graph)
        if cycle is not None:
            raise ModuleDependencyCycleError(
                f"module imports form a cycle: {' -> '.join(cycle)}",
                cycle,
            )

    def _traits_by_module(self, modules: Mapping[str, ModuleDef]) -> dict[str, tuple[TraitDef, ...]]:
        """Project trait declarations by module.

        Args:
            modules: Candidate module registry.

        Returns:
            Mapping from module to its trait declarations.
        """
        return {module_id: module.traits for module_id, module in modules.items()}

    def _impls_by_module(self, modules: Mapping[str, ModuleDef]) -> dict[str, tuple[TraitImpl, ...]]:
        """Project trait implementations by module.

        Args:
            modules: Candidate module registry.

        Returns:
            Mapping from module to its implementations.
        """
        return {module_id: module.impls for module_id, module in modules.items()}

    def _visible(
        self,
        module_id: str,
        modules: Mapping[str, ModuleDef],
    ) -> tuple[dict[str, TraitDef], tuple[TraitImpl, ...]]:
        """Collect the traits and implementations visible from a module.

        Args:
            module_id: Module whose closure is inspected.
            modules: Candidate module registry.

        Returns:
            Tuple of visible traits keyed by name and visible implementations.
        """
        graph = {key: value.imports for key, value in modules.items()}
        closure = type_link_old_ext.visible_modules(module_id, graph)
        traits = type_link_old_ext.visible_traits(
            closure,
            self._traits_by_module(modules),
        )
        impls = type_link_old_ext.visible_impls(
            closure,
            self._impls_by_module(modules),
        )
        return traits, impls

    def _check_coherence(
        self,
        module: ModuleDef,
        modules: Mapping[str, ModuleDef],
    ) -> tuple[dict[str, TraitDef], tuple[TraitImpl, ...]]:
        """Check a module's trait declarations and implementations against its visibility closure.

        Args:
            module: Module to check.
            modules: Candidate module registry.

        Returns:
            Tuple of visible traits and visible implementations.

        Raises:
            TraitCoherenceError: When a coherence rule is violated.
        """
        traits, impls = self._visible(module.module_id, modules)
        for trait in traits.values():
            try:
                type_link_old_ext.check_trait_def(module.module_id, trait)
            except type_link_old_ext.CoherenceError as error:
                raise TraitCoherenceError(str(error), module.module_id, trait.name)
        try:
            type_link_old_ext.check_supertrait_acyclic(traits)
        except type_link_old_ext.CoherenceError as error:
            raise TraitCoherenceError(str(error), module.module_id, "")
        local_traits = {trait.name for trait in module.traits}
        local_decls = set(module.type_decls)
        for impl in module.impls:
            try:
                type_link_old_ext.check_impl_orphan(
                    module.module_id,
                    impl,
                    local_traits,
                    local_decls,
                )
                type_link_old_ext.check_impl_bounds(module.module_id, impl, impls)
                type_link_old_ext.check_projection_heads(impl, tuple(traits.values()))
            except type_link_old_ext.CoherenceError as error:
                raise TraitCoherenceError(str(error), module.module_id, impl.trait_name)
        for impl in impls:
            try:
                type_link_old_ext.check_impl_overlap(module.module_id, impl, impls)
            except type_link_old_ext.CoherenceError as error:
                raise TraitCoherenceError(str(error), module.module_id, impl.trait_name)
        return traits, impls

    def _check_records(self, module: ModuleDef) -> None:
        """Validate that module declarations contain no duplicate record fields.

        Args:
            module: Module to check.

        Raises:
            TypeCheckError: When a nested record repeats a field name.
        """
        terms: list[TypeTerm] = []
        for binding in module.bindings:
            terms.extend(type_link_old_ext.expression_terms(binding.expr))
        terms.extend(
            type_link_old_ext.module_type_terms(module.traits + module.impls)
        )
        try:
            type_link_old_ext.check_record_terms(terms, f"module {module.module_id}")
        except type_link_old_ext.InferenceError as error:
            raise _typed_error(error)

    def _infer_module(
        self,
        module: ModuleDef,
        modules: Mapping[str, ModuleDef],
        schemes: Mapping[str, Mapping[str, Scheme]],
    ) -> dict[str, Scheme]:
        """Infer and generalize every top-level binding of a module.

        Args:
            module: Module to check.
            modules: Candidate module registry.
            schemes: Certified schemes of already checked modules.

        Returns:
            Certified schemes keyed by binding name.

        Raises:
            TypeCheckError: When inference fails.
            TraitCoherenceError: When generalized constraints escape their scope.
        """
        traits, impls = self._check_coherence(module, modules)
        self._check_records(module)
        local_names = [binding.name for binding in module.bindings]
        if len(local_names) != len(set(local_names)):
            raise TypeCheckError(
                f"module {module.module_id} repeats a binding name",
                module.module_id,
                "",
            )
        inferencer = _Inferencer(
            module,
            modules,
            schemes,
            traits,
            impls,
            local_names,
        )
        environment: dict[str, Scheme] = {}
        dependencies = _binding_dependencies(module.bindings)
        by_name = {binding.name: binding for binding in module.bindings}
        for component in type_link_old_ext.strongly_connected_components(dependencies):
            self._infer_component(
                module,
                inferencer,
                environment,
                by_name,
                component,
            )
        return dict(inferencer._schemes_of)

    def _infer_component(
        self,
        module: ModuleDef,
        inferencer: _Inferencer,
        environment: dict[str, Scheme],
        by_name: Mapping[str, BindingDef],
        component: Sequence[str],
    ) -> None:
        """Infer one binding dependency component and generalize its members.

        Args:
            module: Module being checked.
            inferencer: Active inference session.
            environment: Typing environment for previously checked components.
            by_name: Binding definitions keyed by name.
            component: Binding names in the component.
        """
        environment_vars = inferencer.free_environment_vars(environment)
        placeholders = {name: inferencer.fresh() for name in component}
        extended = dict(environment)
        for name, placeholder in placeholders.items():
            extended[name] = Scheme((), placeholder)
        results: dict[str, tuple[TypeTerm, list[TraitConstraint]]] = {}
        for name in component:
            binding = by_name[name]
            inferencer._binding_name = name
            inferred, constraints = inferencer.infer(binding.expr, extended)
            inferencer.unify(placeholders[name], inferred)
            results[name] = (inferred, list(constraints))
        for name in component:
            inferred, constraints = results[name]
            resolved = inferencer.resolve(placeholders[name])
            resolved_constraints = inferencer.reduce(
                [
                    type_link_old_ext.apply_constraint_subst(inferencer._subst, constraint)
                    for constraint in constraints
                ]
            )
            binding = by_name[name]
            if type_link_old_ext.predicate_is_syntactic_value(binding.expr):
                scheme = type_link_old_ext.generalize(
                    resolved,
                    environment_vars,
                    resolved_constraints,
                )
                inferencer.check_scheme_scope(scheme, environment_vars)
            else:
                scheme = Scheme((), resolved, tuple(resolved_constraints))
                stray = (
                    type_link_old_ext.free_type_vars(resolved)
                    - environment_vars
                )
                if stray:
                    raise TypeCheckError(
                        f"value restriction rejects ungeneralized variables in {name}",
                        module.module_id,
                        name,
                    )
            environment[name] = scheme
            inferencer._schemes_of[name] = scheme

    def _certify(
        self,
        module: ModuleDef,
        modules: Mapping[str, ModuleDef],
        schemes: Mapping[str, Mapping[str, Scheme]],
    ) -> tuple[dict[str, Scheme], str]:
        """Check a module and compute its exported signature digest.

        Args:
            module: Module to check.
            modules: Candidate module registry.
            schemes: Certified schemes of already checked modules.

        Returns:
            Tuple of certified binding schemes and exported signature digest.
        """
        inferred = self._infer_module(module, modules, schemes)
        digest = type_link_old_ext.signature_digest(
            inferred,
            module.type_decls,
            module.traits,
            module.impls,
        )
        return inferred, digest

    def register_module(self, module: ModuleDef) -> None:
        """Register a new module definition in an unchecked state.

        Args:
            module: Module definition to register.

        Raises:
            DuplicateModuleError: When the identifier is already registered.
            ModuleDependencyCycleError: When the module imports itself.
            MissingImportError: When an import is not registered.
        """
        if module.module_id in self._modules:
            raise DuplicateModuleError(
                f"module {module.module_id} is already registered",
                module.module_id,
            )
        if module.module_id in module.imports:
            raise ModuleDependencyCycleError(
                f"module {module.module_id} imports itself",
                (module.module_id, module.module_id),
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module {module.module_id} imports unregistered module {imported}",
                    module.module_id,
                    imported,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._rechecks[module.module_id] = 0

    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate its dependents.

        Args:
            module: Replacement module definition.

        Raises:
            UnknownModuleError: When the module is not registered.
            MissingImportError: When an import is not registered.
            ModuleDependencyCycleError: When the replacement introduces a cycle.
        """
        if module.module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module.module_id} is not registered",
                module.module_id,
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise MissingImportError(
                    f"module {module.module_id} imports unregistered module {imported}",
                    module.module_id,
                    imported,
                )
        staged_modules = dict(self._modules)
        staged_modules[module.module_id] = module
        self._validate_cycle(staged_modules)
        self._modules = staged_modules
        self._checked[module.module_id] = False
        self._forced.add(module.module_id)
        graph = self._imports()
        for dependent in type_link_old_ext.reverse_dependents(module.module_id, graph):
            self._checked[dependent] = False

    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports.

        Args:
            module_id: Identifier of the module to remove.

        Raises:
            UnknownModuleError: When the module is not registered.
            MissingImportError: When another module still imports it.
        """
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        for other_id, other in sorted(self._modules.items()):
            if other_id != module_id and module_id in other.imports:
                raise MissingImportError(
                    f"module {other_id} still imports {module_id}",
                    other_id,
                    module_id,
                )
        del self._modules[module_id]
        self._checked.pop(module_id, None)
        self._rechecks.pop(module_id, None)
        self._snapshots.pop(module_id, None)
        self._definitions.pop(module_id, None)
        self._schemes.pop(module_id, None)
        self._forced.discard(module_id)

    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        """Atomically apply module upserts and removals and verify the workspace.

        Args:
            upserts: Module definitions to register or update.
            removals: Module identifiers to remove.

        Returns:
            WorkspaceReport summarizing the resulting check.

        Raises:
            UnknownModuleError: When a removal is unregistered.
            MissingImportError: When a removal is still imported or an import is unregistered.
            ModuleDependencyCycleError: When the resulting graph contains a cycle.
            TraitCoherenceError: When a coherence check fails.
            TypeCheckError: When a type check fails.
        """
        staged = self._stage()
        modules, checked, rechecks, snapshots, definitions, schemes, forced = staged
        for module_id in removals:
            if module_id not in modules:
                raise UnknownModuleError(
                    f"module {module_id} is not registered",
                    module_id,
                )
        removal_set = set(removals)
        for module_id in removal_set:
            del modules[module_id]
            checked.pop(module_id, None)
            rechecks.pop(module_id, None)
            snapshots.pop(module_id, None)
            definitions.pop(module_id, None)
            schemes.pop(module_id, None)
            forced.discard(module_id)
        for module in upserts:
            existed = module.module_id in modules
            modules[module.module_id] = module
            checked[module.module_id] = False
            forced.add(module.module_id)
            if not existed:
                rechecks[module.module_id] = 0
        self._validate_imports(modules)
        self._validate_cycle(modules)
        report = self._run_check(
            modules,
            checked,
            rechecks,
            snapshots,
            definitions,
            schemes,
            forced,
        )
        self._commit(staged)
        return report

    def check_workspace(self) -> WorkspaceReport:
        """Incrementally check all unchecked modules in dependency-first order.

        Returns:
            WorkspaceReport summarizing checked and skipped modules.

        Raises:
            TraitCoherenceError: When a coherence check fails.
            TypeCheckError: When a type check fails.
        """
        staged = self._stage()
        report = self._run_check(*staged)
        self._commit(staged)
        return report

    def _run_check(
        self,
        modules: dict[str, ModuleDef],
        checked: dict[str, bool],
        rechecks: dict[str, int],
        snapshots: dict[str, str],
        definitions: dict[str, str],
        schemes: dict[str, dict[str, Scheme]],
        forced: set[str],
    ) -> WorkspaceReport:
        """Run incremental checking over staged workspace state.

        Args:
            modules: Staged module registry.
            checked: Staged checked flags.
            rechecks: Staged re-check counters.
            snapshots: Staged certified signature digests.
            definitions: Staged definition fingerprints.
            schemes: Staged certified binding schemes.
            forced: Modules explicitly invalidated by an update or batch upsert.

        Returns:
            WorkspaceReport describing checked and skipped modules.
        """
        graph = {module_id: module.imports for module_id, module in modules.items()}
        order = type_link_old_ext.topological_order(graph)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        changed: set[str] = set()
        total_bindings = 0
        for module_id in order:
            module = modules[module_id]
            if checked.get(module_id, False):
                skipped_modules.append(module_id)
                continue
            fingerprint = _definition_fingerprint(module)
            can_cut = (
                module_id not in forced
                and module_id in snapshots
                and definitions.get(module_id) == fingerprint
                and all(
                    imported not in changed and checked.get(imported, False)
                    for imported in module.imports
                )
            )
            if can_cut:
                checked[module_id] = True
                skipped_modules.append(module_id)
                continue
            inferred, digest = self._certify(module, modules, schemes)
            previous = snapshots.get(module_id)
            rechecks[module_id] = rechecks.get(module_id, 0) + 1
            checked[module_id] = True
            snapshots[module_id] = digest
            definitions[module_id] = fingerprint
            schemes[module_id] = inferred
            forced.discard(module_id)
            checked_modules.append(module_id)
            total_bindings += len(module.bindings)
            if previous != digest:
                changed.add(module_id)
        return WorkspaceReport(
            tuple(checked_modules),
            tuple(skipped_modules),
            total_bindings,
        )

    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        """Return the alpha-normalized principal scheme of a binding.

        Args:
            module_id: Registered module identifier.
            binding_name: Exported binding name.

        Returns:
            Canonical alpha-normalized scheme.

        Raises:
            UnknownModuleError: When the module is not registered.
            TypeCheckError: When the module is unchecked or the binding is absent.
        """
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        if not self._checked.get(module_id, False):
            raise TypeCheckError(
                f"module {module_id} is not checked",
                module_id,
                binding_name,
            )
        schemes = self._schemes.get(module_id, {})
        if binding_name not in schemes:
            raise TypeCheckError(
                f"module {module_id} has no binding {binding_name}",
                module_id,
                binding_name,
            )
        return type_link_old_ext.alpha_normalize(schemes[binding_name])

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        """Resolve the unique visible implementation matching a target type.

        Args:
            module_id: Module providing the visibility scope.
            trait_name: Trait identifier to resolve.
            target_type: Type term matched against implementation heads.

        Returns:
            The unique matching implementation.

        Raises:
            UnknownModuleError: When the module is not registered.
            TraitCoherenceError: When the trait is invisible or matching is not unique.
        """
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        traits, impls = self._visible(module_id, self._modules)
        if trait_name not in traits:
            raise TraitCoherenceError(
                f"trait {trait_name} is not visible from {module_id}",
                module_id,
                trait_name,
            )
        matches: list[TraitImpl] = []
        try:
            normalized_target = type_link_old_ext.normalize_type(target_type, impls)
        except type_link_old_ext.CoherenceError as error:
            raise TraitCoherenceError(str(error), module_id, trait_name)
        for impl in impls:
            if impl.trait_name != trait_name:
                continue
            fresh_head, _ = type_link_old_ext.freshen_term(impl.head)
            try:
                type_link_old_ext.unify(fresh_head, normalized_target, {})
            except type_link_old_ext.UnificationError:
                continue
            matches.append(impl)
        if len(matches) != 1:
            raise TraitCoherenceError(
                f"trait {trait_name} has {len(matches)} matching implementations",
                module_id,
                trait_name,
            )
        return matches[0]

    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers.

        Returns:
            Registered module identifiers.
        """
        return tuple(sorted(self._modules))

    def get_module(self, module_id: str) -> ModuleDef:
        """Return the registered definition of a module.

        Args:
            module_id: Module identifier.

        Returns:
            Registered module definition.

        Raises:
            UnknownModuleError: When the module is not registered.
        """
        if module_id not in self._modules:
            raise UnknownModuleError(
                f"module {module_id} is not registered",
                module_id,
            )
        return self._modules[module_id]

    def is_module_checked(self, module_id: str) -> bool:
        """Return whether a module currently holds a certified checked state.

        Args:
            module_id: Module identifier.

        Returns:
            True when the module is certified as checked.
        """
        return self._checked.get(module_id, False)

    def recheck_count(self, module_id: str) -> int:
        """Return the number of times a module has been re-checked.

        Args:
            module_id: Module identifier.

        Returns:
            Re-check counter for the module.
        """
        return self._rechecks.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:18:50Z
# LAST_CHANGED: 2026-11-21T04:08:36Z
# CHANGES:
# - [2026-11-21T04:08:36Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:08:36Z
# CROSS_QA_A_AUDIT: 2026-11-21T04:18:47Z
# CROSS_QA_B_AUDIT: 2026-11-21T04:18:50Z
# QA_AUDIT: 2026-11-21T04:08:36Z
# TEST_REQ_AUDIT: 2026-11-21T04:08:42Z
# --- END AUTOFAB METADATA ---

# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261120_210925_deepseek-flash_type_link_old_dual_baseline
# Timestamp: 2026-11-20T21:09:25.822882+00:00
# Benchmark Task: type_link_old
# Model: deepseek-flash (Tier 2)
# Methodology: dual_baseline
# Harness: dsh
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 886,466
#   Cached Inbound Tokens:   187,285,504
#   Outbound Tokens:         738,092
#   Total Tokens:            188,910,062
#   Financial Cost ($USD):   $1.1377
#   Wall Clock Duration:     3992.95s
#   Step Latencies (s):      [72.9, 99.4, 837.2, 171.2, 1073.4, 273.8, 121.4, 161.6, 159.1, 73.6, 105.2, 73.5, 105.5, 41.8, 285.7, 94.4, 53.0, 114.1, 82.3, 86.2, 211.2, 41.6, 63.5, 63.7, 156.7, 94.9, 52.7, 73.6, 41.9, 41.8, 126.6, 84.9, 134.9, 81.9, 52.7, 84.4, 105.4, 63.0, 41.9, 73.8, 31.2, 20.6]
#   Role Execution Rounds:   cross_qa: 6, dual_baseline_a: 5, dual_baseline_b: 12, dual_spec_qa_a: 5, dual_spec_qa_b: 11, edge_cases: 3 (Total: 42)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       317
#   Unit Tests Failed:       0
#   Line Coverage:           95.0%
#   Branch Coverage:         90.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link_old.py ===
"""Low-level interface specification for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Protocol, Sequence
from support.lib.framework import data_type, operation, singleton_type, test_only, variant
from support.lib.lifecycle import Singleton, SystemTier


@data_type
@dataclass(frozen=True)
class TypeLinkError(Exception):
    """Base contract error for incremental type linking operations.

    Args:
        message: Diagnostic description of the error.
    """

    message: str


@data_type
@dataclass(frozen=True)
class UnknownModuleError(TypeLinkError):
    """Raised when referencing an unregistered module identifier.

    Args:
        message: Diagnostic description of the error.
        module_id: Missing module identifier.
    """

    module_id: str


@data_type
@dataclass(frozen=True)
class DuplicateModuleError(TypeLinkError):
    """Raised when registering a module identifier that already exists.

    Args:
        message: Diagnostic description of the error.
        module_id: Colliding module identifier.
    """

    module_id: str


@data_type
@dataclass(frozen=True)
class ModuleDependencyCycleError(TypeLinkError):
    """Raised when module imports form a directed dependency cycle.

    Args:
        message: Diagnostic description of the error.
        cycle: Ordered tuple of module identifiers forming the cycle.
    """

    cycle: tuple[str, ...]


@data_type
@dataclass(frozen=True)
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
@dataclass(frozen=True)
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
@dataclass(frozen=True)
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
        """Register a new module definition in an unchecked state.

        Args:
            module: Module definition to register.

        PRECONDITIONS:
            - [slug:type_link_old.register.duplicate]: WHEN module.module_id is already registered, MUST raise DuplicateModuleError.
            - [slug:type_link_old.register.self_cycle]: WHEN module.module_id appears in module.imports, MUST raise ModuleDependencyCycleError.
            - [slug:type_link_old.register.missing_import]: WHEN any import in module.imports is not registered, MUST raise MissingImportError.

        POSTCONDITIONS:
            - [slug:type_link_old.register.ok]: MUST record module as registered and unchecked without modifying existing modules or check counts.
        """
        ...

    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents.

        Args:
            module: Replacement module definition.

        PRECONDITIONS:
            - [slug:type_link_old.update.unknown]: WHEN module.module_id is not registered, MUST raise UnknownModuleError.
            - [slug:type_link_old.update.missing_import]: WHEN any import in module.imports is not registered, MUST raise MissingImportError.
            - [slug:type_link_old.update.cycle_rollback]: WHEN updating module.imports introduces a dependency cycle, MUST raise ModuleDependencyCycleError.

        POSTCONDITIONS:
            - [slug:type_link_old.update.ok]: MUST replace the module definition and mark the module and its transitive dependents unchecked.
        """
        ...

    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports.

        Args:
            module_id: Identifier of the module to remove.

        PRECONDITIONS:
            - [slug:type_link_old.remove.unknown]: WHEN module_id is not registered, MUST raise UnknownModuleError.
            - [slug:type_link_old.remove.imported]: WHEN another registered module imports module_id, MUST raise MissingImportError.

        POSTCONDITIONS:
            - [slug:type_link_old.remove.ok]: MUST remove module_id from the registered workspace.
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
            - [slug:type_link_old.batch.removal_error]: WHEN any removal in removals is unregistered or remains imported by a surviving module, MUST raise UnknownModuleError or MissingImportError.
            - [slug:type_link_old.batch.missing_import]: WHEN any resulting module has an unregistered import, MUST raise MissingImportError.
            - [slug:type_link_old.batch.cycle]: WHEN the resulting import graph contains a directed cycle, MUST raise ModuleDependencyCycleError.
            - [slug:type_link_old.batch.coherence_error]: WHEN any trait coherence, orphan, supertrait, or overlap check fails, MUST raise TraitCoherenceError.
            - [slug:type_link_old.batch.type_error]: WHEN any Hindley-Milner type inference or unification check fails, MUST raise TypeCheckError.

        POSTCONDITIONS:
            - [slug:type_link_old.batch.commit_ok]: MUST commit all upserts and removals atomically, apply early-cutoff memoization, and return the resulting WorkspaceReport.
        """
        ...

    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order.

        Returns:
            WorkspaceReport summarizing checked and skipped modules.

        PRECONDITIONS:
            - [slug:type_link_old.check.coherence_error]: WHEN any trait coherence, orphan, supertrait, or overlap check fails, MUST raise TraitCoherenceError.
            - [slug:type_link_old.check.type_error]: WHEN any Hindley-Milner type inference or unification check fails, MUST raise TypeCheckError.

        POSTCONDITIONS:
            - [slug:type_link_old.check.ok]: MUST verify unchecked modules in dependency-first topological order, skip downstream dependents when an updated module's normalized exported signature matches its prior certified snapshot, and return a WorkspaceReport.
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
            - [slug:type_link_old.query.unknown_module]: WHEN module_id is not registered, MUST raise UnknownModuleError.
            - [slug:type_link_old.query.missing_or_unchecked]: WHEN module_id is unchecked or binding_name is absent from module_id, MUST raise TypeCheckError.

        POSTCONDITIONS:
            - [slug:type_link_old.query.ok]: MUST return the canonical alpha-normalized principal Scheme for binding_name.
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
            - [slug:type_link_old.resolve.unknown_module]: WHEN module_id is not registered, MUST raise UnknownModuleError.
            - [slug:type_link_old.resolve.error]: WHEN trait_name is not visible in module_id or zero or multiple visible implementations unify with target_type, MUST raise TraitCoherenceError.

        POSTCONDITIONS:
            - [slug:type_link_old.resolve.ok]: MUST return the unique TraitImpl in module_id's visible transitive closure whose head unifies with target_type.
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
# LAST_CLEANED: 2026-11-20T22:15:00Z
# LAST_CHANGED: 2026-11-20T22:15:00Z
# CHANGES:
# - [2026-11-20T22:15:00Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:15:00Z
# QA_AUDIT: 2026-11-20T22:15:00Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""External boundary mechanics for incremental Hindley-Milner type checking and linking.

This external component declares the mathematical laws realized directly by the
type linker implementation; it defines no standalone runtime API surface.

Substitution congruence: substitutions map type variable identifiers to finite
type terms and distribute homomorphically over constructors, functions, records,
and associated type projections.

Unification equational axioms: type variables unify by identity or finite
binding, constructor terms unify when names, arities, and arguments match,
function terms unify pointwise under the composed substitution, record terms
unify on identical field-name sets in sorted order, and unnormalized associated
type projections unify only when they share trait and associated-type names and
their target terms unify. Occurs-check finiteness forbids binding a variable to
a term containing that same variable.

Trait coherence: visible supertrait edges are acyclic, trait methods and
associated types are unique, bounded implementations are well-formed, every
supertrait obligation is entailed by the implementation bounds, the orphan rule
requires the trait or head constructor to be declared locally, and overlapping
implementation heads are forbidden.

Incremental early cutoff: a module's exported signature digest comprises sorted
binding schemes, sorted nominal declarations and trait definitions, and sorted
implementation heads; dependents are skippable exactly when the newly computed
digest equals the prior certified snapshot, while any trait definition or
implementation change invalidates the transitive dependent closure.
"""

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:15:00Z
# LAST_CHANGED: 2026-11-20T22:15:00Z
# CHANGES:
# - [2026-11-20T22:15:00Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:15:00Z
# QA_AUDIT: 2026-11-20T22:15:00Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""Concrete incremental Hindley-Milner type checker, trait coherence verifier, and linker."""

from __future__ import annotations

from typing import Any, Collection, Iterable, Sequence

from support.lib.framework import operation, override, unreachable
from support.lib.lifecycle import singleton
from type_link_old.lib_b import type_link_old


class _UnifyError(Exception):
    """Internal signal that two type terms have no unifier."""


def _apply(subst: dict[str, type_link_old.TypeTerm], term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Resolve bound type variables and rebuild the term homomorphically."""
    if isinstance(term, type_link_old.TVar):
        bound = subst.get(term.name)
        if bound is None:
            return term
        return _apply(subst, bound)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_apply(subst, arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(_apply(subst, term.param), _apply(subst, term.ret))
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _apply(subst, field)) for name, field in term.fields)
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _apply(subst, term.target), term.trait_name, term.assoc_name
        )
    return unreachable("unexpected type term")


def _free_vars(term: type_link_old.TypeTerm) -> set[str]:
    """Collect every type variable name occurring in a type term."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        result: set[str] = set()
        for arg in term.args:
            result |= _free_vars(arg)
        return result
    if isinstance(term, type_link_old.TFun):
        return _free_vars(term.param) | _free_vars(term.ret)
    if isinstance(term, type_link_old.TRecord):
        result = set()
        for _, field in term.fields:
            result |= _free_vars(field)
        return result
    if isinstance(term, type_link_old.TProj):
        return _free_vars(term.target)
    return unreachable("unexpected type term")


def _scheme_free_vars(scheme: type_link_old.Scheme) -> set[str]:
    """Compute free type variables of a qualified scheme."""
    result = _free_vars(scheme.body)
    for constraint in scheme.constraints:
        result |= _free_vars(constraint.target)
    return result - set(scheme.quantified)


def _env_free_vars(env: dict[str, type_link_old.Scheme]) -> set[str]:
    """Compute the union of free type variables across an environment."""
    result: set[str] = set()
    for scheme in env.values():
        result |= _scheme_free_vars(scheme)
    return result


def _freshen(
    term: type_link_old.TypeTerm,
    mapping: dict[str, str],
    counter: list[int],
) -> type_link_old.TypeTerm:
    """Rename every type variable in a term to a distinct fresh variable."""
    if isinstance(term, type_link_old.TVar):
        fresh = mapping.get(term.name)
        if fresh is None:
            fresh = f"?{counter[0]}"
            counter[0] += 1
            mapping[term.name] = fresh
        return type_link_old.TVar(fresh)
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name, tuple(_freshen(arg, mapping, counter) for arg in term.args)
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _freshen(term.param, mapping, counter),
            _freshen(term.ret, mapping, counter),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                (name, _freshen(field, mapping, counter))
                for name, field in term.fields
            )
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _freshen(term.target, mapping, counter),
            term.trait_name,
            term.assoc_name,
        )
    return unreachable("unexpected type term")


def _match(
    pattern: type_link_old.TypeTerm,
    value: type_link_old.TypeTerm,
    subst: dict[str, type_link_old.TypeTerm],
) -> bool:
    """One-way pattern match binding only variables occurring in the pattern."""
    if isinstance(pattern, type_link_old.TVar):
        existing = subst.get(pattern.name)
        if existing is None:
            subst[pattern.name] = value
            return True
        return existing == value
    if isinstance(value, type_link_old.TVar):
        return False
    if isinstance(pattern, type_link_old.TCon):
        if not isinstance(value, type_link_old.TCon):
            return False
        if pattern.name != value.name or len(pattern.args) != len(value.args):
            return False
        return all(
            _match(left, right, subst)
            for left, right in zip(pattern.args, value.args)
        )
    if isinstance(pattern, type_link_old.TFun):
        if not isinstance(value, type_link_old.TFun):
            return False
        return _match(pattern.param, value.param, subst) and _match(
            pattern.ret, value.ret, subst
        )
    if isinstance(pattern, type_link_old.TRecord):
        if not isinstance(value, type_link_old.TRecord):
            return False
        if len(pattern.fields) != len(value.fields):
            return False
        left = sorted(pattern.fields, key=lambda item: item[0])
        right = sorted(value.fields, key=lambda item: item[0])
        for (left_name, left_type), (right_name, right_type) in zip(left, right):
            if left_name != right_name:
                return False
            if not _match(left_type, right_type, subst):
                return False
        return True
    if not isinstance(pattern, type_link_old.TProj) or not isinstance(
        value, type_link_old.TProj
    ):
        return False
    if pattern.trait_name != value.trait_name or pattern.assoc_name != value.assoc_name:
        return False
    return _match(pattern.target, value.target, subst)


def _unify(
    subst: dict[str, type_link_old.TypeTerm],
    left: type_link_old.TypeTerm,
    right: type_link_old.TypeTerm,
) -> None:
    """Unify two type terms, extending the mutable substitution in place."""
    left = _apply(subst, left)
    right = _apply(subst, right)
    if left == right:
        return
    if isinstance(left, type_link_old.TVar):
        if left.name in _free_vars(right):
            raise _UnifyError("occurs check failure")
        subst[left.name] = right
        return
    if isinstance(right, type_link_old.TVar):
        _unify(subst, right, left)
        return
    if isinstance(left, type_link_old.TCon) and isinstance(right, type_link_old.TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise _UnifyError("constructor mismatch")
        for left_arg, right_arg in zip(left.args, right.args):
            _unify(subst, left_arg, right_arg)
        return
    if isinstance(left, type_link_old.TFun) and isinstance(right, type_link_old.TFun):
        _unify(subst, left.param, right.param)
        _unify(subst, left.ret, right.ret)
        return
    if isinstance(left, type_link_old.TRecord) and isinstance(right, type_link_old.TRecord):
        left_names = [name for name, _ in left.fields]
        right_names = [name for name, _ in right.fields]
        if set(left_names) != set(right_names):
            raise _UnifyError("record field mismatch")
        left_fields = dict(left.fields)
        right_fields = dict(right.fields)
        for name in sorted(left_names):
            _unify(subst, left_fields[name], right_fields[name])
        return
    if isinstance(left, type_link_old.TProj) and isinstance(right, type_link_old.TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            raise _UnifyError("projection mismatch")
        _unify(subst, left.target, right.target)
        return
    raise _UnifyError("incompatible type terms")


def _term_key(term: type_link_old.TypeTerm) -> Any:
    """Build a structural, order-independent key for a type term."""
    if isinstance(term, type_link_old.TVar):
        return ("v", term.name)
    if isinstance(term, type_link_old.TCon):
        return ("c", term.name, tuple(_term_key(arg) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return ("f", _term_key(term.param), _term_key(term.ret))
    if isinstance(term, type_link_old.TRecord):
        return (
            "r",
            tuple(sorted((name, _term_key(field)) for name, field in term.fields)),
        )
    if isinstance(term, type_link_old.TProj):
        return ("p", _term_key(term.target), term.trait_name, term.assoc_name)
    return unreachable("unexpected type term")


def _rename(term: type_link_old.TypeTerm, mapping: dict[str, str]) -> type_link_old.TypeTerm:
    """Rename variables and canonicalize record field order."""
    if isinstance(term, type_link_old.TVar):
        return type_link_old.TVar(mapping.get(term.name, term.name))
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(term.name, tuple(_rename(arg, mapping) for arg in term.args))
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _rename(term.param, mapping), _rename(term.ret, mapping)
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                sorted(
                    ((name, _rename(field, mapping)) for name, field in term.fields),
                    key=lambda item: item[0],
                )
            )
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            _rename(term.target, mapping), term.trait_name, term.assoc_name
        )
    return unreachable("unexpected type term")


def _canonical(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Alpha-rename variables by first appearance in pre-order."""
    order: list[str] = []

    def _collect(cursor: type_link_old.TypeTerm) -> None:
        if isinstance(cursor, type_link_old.TVar):
            if cursor.name not in order:
                order.append(cursor.name)
            return
        if isinstance(cursor, type_link_old.TCon):
            for arg in cursor.args:
                _collect(arg)
            return
        if isinstance(cursor, type_link_old.TFun):
            _collect(cursor.param)
            _collect(cursor.ret)
            return
        if isinstance(cursor, type_link_old.TRecord):
            for _, field in cursor.fields:
                _collect(field)
            return
        if isinstance(cursor, type_link_old.TProj):
            _collect(cursor.target)
        else:
            return unreachable("unexpected type term")

    _collect(term)
    mapping = {name: f"t{index}" for index, name in enumerate(order)}
    return _rename(term, mapping)


def _alpha_normalize(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    """Canonically rename quantified variables and sort record fields."""
    order: list[str] = []

    def _collect(cursor: type_link_old.TypeTerm) -> None:
        if isinstance(cursor, type_link_old.TVar):
            if cursor.name not in order:
                order.append(cursor.name)
            return
        if isinstance(cursor, type_link_old.TCon):
            for arg in cursor.args:
                _collect(arg)
            return
        if isinstance(cursor, type_link_old.TFun):
            _collect(cursor.param)
            _collect(cursor.ret)
            return
        if isinstance(cursor, type_link_old.TRecord):
            for _, field in cursor.fields:
                _collect(field)
            return
        if isinstance(cursor, type_link_old.TProj):
            _collect(cursor.target)
        else:
            return unreachable("unexpected type term")

    _collect(scheme.body)
    for constraint in scheme.constraints:
        _collect(constraint.target)
    quantified_names = set(scheme.quantified)
    ordered = [name for name in order if name in quantified_names]
    mapping = {name: f"t{index}" for index, name in enumerate(ordered)}
    constraints = tuple(
        sorted(
            (
                type_link_old.TraitConstraint(
                    constraint.trait_name, _rename(constraint.target, mapping)
                )
                for constraint in scheme.constraints
            ),
            key=lambda item: (item.trait_name, _term_key(item.target)),
        )
    )
    quantified = tuple(mapping[name] for name in ordered)
    return type_link_old.Scheme(quantified, _rename(scheme.body, mapping), constraints)


def _scheme_key(scheme: type_link_old.Scheme) -> Any:
    """Build a canonical digest key for a type scheme."""
    normalized = _alpha_normalize(scheme)
    return (
        normalized.quantified,
        _term_key(normalized.body),
        tuple(
            (constraint.trait_name, _term_key(constraint.target))
            for constraint in normalized.constraints
        ),
    )


def _impl_key(impl: type_link_old.TraitImpl) -> Any:
    """Build a canonical digest key covering a full trait implementation."""
    entries: list[tuple[str, type_link_old.TypeTerm]] = [("head", impl.head)]
    for index, bound in enumerate(impl.bounds):
        entries.append((f"bound{index}:{bound.trait_name}", bound.target))
    for index, (name, term) in enumerate(impl.assoc_bindings):
        entries.append((f"assoc{index}:{name}", term))
    combined = type_link_old.TRecord(tuple(entries))
    return (impl.trait_name, _term_key(_canonical(combined)))


def _supertrait_names(
    trait_name: str, traits: dict[str, type_link_old.TraitDef]
) -> set[str]:
    """Compute the transitive visible supertraits of a trait."""
    result: set[str] = set()
    pending = [trait_name]
    while pending:
        current = pending.pop()
        if current in result:
            continue
        result.add(current)
        pending.extend(traits[current].supertraits)
    result.discard(trait_name)
    return result


def _trait_key(trait: type_link_old.TraitDef) -> Any:
    """Build a canonical digest key for a trait declaration."""
    methods = tuple(
        sorted(
            (
                method.name,
                tuple(_term_key(param) for param in method.params),
                _term_key(method.ret),
            )
            for method in trait.methods
        )
    )
    return (
        trait.name,
        trait.type_param,
        tuple(sorted(trait.supertraits)),
        methods,
        tuple(sorted(trait.assoc_types)),
    )


def _is_syntactic_value(expr: type_link_old.Expr) -> bool:
    """Decide whether an expression belongs to the generalizable value class."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_syntactic_value(field) for _, field in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _referenced_names(
    expr: type_link_old.Expr, candidates: set[str]
) -> set[str]:
    """Collect referenced candidate binding names in an expression tree."""
    if isinstance(expr, type_link_old.Var):
        return {expr.name} & candidates
    if isinstance(expr, type_link_old.Lit):
        return set()
    if isinstance(expr, type_link_old.Lam):
        return _referenced_names(expr.body, candidates)
    if isinstance(expr, type_link_old.App):
        return _referenced_names(expr.func, candidates) | _referenced_names(
            expr.arg, candidates
        )
    if isinstance(expr, type_link_old.Let):
        return _referenced_names(expr.value, candidates) | _referenced_names(
            expr.body, candidates
        )
    if isinstance(expr, type_link_old.Record):
        result: set[str] = set()
        for _, field in expr.fields:
            result |= _referenced_names(field, candidates)
        return result
    if isinstance(expr, type_link_old.FieldAccess):
        return _referenced_names(expr.target, candidates)
    if isinstance(expr, type_link_old.TraitMethodCall):
        result = _referenced_names(expr.receiver, candidates)
        for arg in expr.args:
            result |= _referenced_names(arg, candidates)
        return result
    return unreachable("unexpected expression node")


def _strongly_connected_components(
    names: Sequence[str], dependencies: dict[str, set[str]]
) -> list[set[str]]:
    """Partition binding names into dependency SCCs in dependency-first order."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    active: set[str] = set()
    stack: list[str] = []
    result: list[set[str]] = []
    counter = [0]

    def _visit(node: str) -> None:
        index[node] = counter[0]
        low[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        active.add(node)
        for dependency in sorted(dependencies[node]):
            if dependency not in index:
                _visit(dependency)
                low[node] = min(low[node], low[dependency])
            elif dependency in active:
                low[node] = min(low[node], index[dependency])
        if low[node] != index[node]:
            return
        component: set[str] = set()
        while True:
            member = stack.pop()
            active.discard(member)
            component.add(member)
            if member == node:
                break
        result.append(component)

    for name in names:
        if name not in index:
            _visit(name)
    return result


class _Inference:
    """Mutable Hindley-Milner inference session for one binding group."""

    def __init__(
        self,
        module_id: str,
        traits: dict[str, type_link_old.TraitDef],
        impls: list[type_link_old.TraitImpl],
    ) -> None:
        self._module_id = module_id
        self._traits = traits
        self._impls = impls
        self._subst: dict[str, type_link_old.TypeTerm] = {}
        self.constraints: list[type_link_old.TraitConstraint] = []
        self.binding_name = ""
        self._fresh = 0

    def fresh(self) -> type_link_old.TVar:
        """Allocate a fresh unification variable."""
        name = f"?{self._fresh}"
        self._fresh += 1
        return type_link_old.TVar(name)

    def apply(self, term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
        """Apply the current substitution to a type term."""
        return _apply(self._subst, term)

    def monomorphic(self, term: type_link_old.TypeTerm) -> type_link_old.Scheme:
        """Wrap a type term in a closed, unquantified scheme."""
        body = _normalize(
            self.apply(term), self._impls, self._module_id, frozenset()
        )
        return type_link_old.Scheme((), body)

    def unify(self, left: type_link_old.TypeTerm, right: type_link_old.TypeTerm) -> None:
        """Unify two terms, normalizing associated type projections first."""
        normalized_left = _normalize(
            self.apply(left), self._impls, self._module_id, frozenset()
        )
        normalized_right = _normalize(
            self.apply(right), self._impls, self._module_id, frozenset()
        )
        try:
            _unify(self._subst, normalized_left, normalized_right)
        except _UnifyError as error:
            raise type_link_old.TypeCheckError(
                "type unification failed", self._module_id, self.binding_name
            ) from error

    def instantiate(self, scheme: type_link_old.Scheme) -> type_link_old.TypeTerm:
        """Replace quantified variables with fresh variables and emit constraints."""
        substitution: dict[str, type_link_old.TypeTerm] = {}
        for name in scheme.quantified:
            substitution[name] = type_link_old.TVar(f"?{self._fresh}")
            self._fresh += 1
        for constraint in scheme.constraints:
            self.constraints.append(
                type_link_old.TraitConstraint(
                    constraint.trait_name,
                    _apply(substitution, constraint.target),
                )
            )
        return _apply(substitution, scheme.body)

    def matching_impls(
        self, trait_name: str, target: type_link_old.TypeTerm
    ) -> list[tuple[type_link_old.TraitImpl, list[type_link_old.TraitConstraint]]]:
        """Find visible implementations whose freshened head matches a target."""
        result: list[tuple[type_link_old.TraitImpl, list[type_link_old.TraitConstraint]]] = []
        for impl in self._impls:
            if impl.trait_name != trait_name:
                continue
            mapping: dict[str, str] = {}
            counter = [0]
            head = _freshen(impl.head, mapping, counter)
            subst: dict[str, type_link_old.TypeTerm] = {}
            try:
                _unify(subst, head, target)
            except _UnifyError:
                continue
            bounds = [
                type_link_old.TraitConstraint(
                    bound.trait_name,
                    _apply(subst, _freshen(bound.target, mapping, counter)),
                )
                for bound in impl.bounds
            ]
            result.append((impl, bounds))
        return result

    def _supertrait_closure(self, trait_name: str) -> set[str]:
        """Compute transitive supertraits of a visible trait."""
        return _supertrait_names(trait_name, self._traits)

    def _require_impl(
        self,
        trait_name: str,
        target: type_link_old.TypeTerm,
        visiting: frozenset[tuple[str, object]],
        discharged: set[tuple[str, object]] | None = None,
    ) -> None:
        """Discharge a concrete trait obligation against a unique visible impl."""
        key = (trait_name, _term_key(target))
        if key in visiting:
            raise type_link_old.TraitCoherenceError(
                "cyclic trait constraint discharge", self._module_id, trait_name
            )
        if discharged is None:
            discharged = set()
        if key in discharged:
            return
        satisfied = False
        for impl in self._impls:
            if impl.trait_name != trait_name:
                continue
            mapping: dict[str, str] = {}
            counter = [0]
            head = _freshen(impl.head, mapping, counter)
            subst: dict[str, type_link_old.TypeTerm] = {}
            try:
                _unify(subst, head, target)
            except _UnifyError:
                continue
            satisfied = True
            for bound in impl.bounds:
                self._require_impl(
                    bound.trait_name,
                    _apply(subst, _freshen(bound.target, mapping, counter)),
                    visiting | {key},
                    discharged,
                )
            break
        if not satisfied:
            raise type_link_old.TraitCoherenceError(
                "unsatisfied concrete trait constraint", self._module_id, trait_name
            )
        discharged.add(key)

    def _drop_redundant_constraints(
        self, constraints: list[type_link_old.TraitConstraint]
    ) -> list[type_link_old.TraitConstraint]:
        """Drop weaker supertrait constraints implied by a stronger bound."""
        kept: list[type_link_old.TraitConstraint] = []
        for candidate in constraints:
            redundant = False
            for other in constraints:
                if other is candidate:
                    continue
                if _term_key(other.target) != _term_key(candidate.target):
                    continue
                if candidate.trait_name in self._supertrait_closure(other.trait_name):
                    redundant = True
                    break
            if not redundant:
                kept.append(candidate)
        return kept

    def generalize(
        self,
        term: type_link_old.TypeTerm,
        env: dict[str, type_link_old.Scheme],
        constraints: Iterable[type_link_old.TraitConstraint],
        quantify: bool = True,
    ) -> type_link_old.Scheme:
        """Quantify free variables and reduce qualified constraints."""
        body = _normalize(
            self.apply(term), self._impls, self._module_id, frozenset()
        )
        body_vars = _free_vars(body)
        env_vars = _env_free_vars(env)
        quantified = (body_vars - env_vars) if quantify else set()
        kept: list[type_link_old.TraitConstraint] = []
        for constraint in constraints:
            target = _normalize(
                self.apply(constraint.target), self._impls, self._module_id, frozenset()
            )
            target_vars = _free_vars(target)
            if not target_vars:
                self._require_impl(constraint.trait_name, target, frozenset())
                continue
            if not target_vars <= (body_vars | env_vars):
                raise type_link_old.TraitCoherenceError(
                    "ambiguous generalized trait constraint",
                    self._module_id,
                    constraint.trait_name,
                )
            if not target_vars <= quantified:
                continue
            kept.append(type_link_old.TraitConstraint(constraint.trait_name, target))
        reduced = self._drop_redundant_constraints(kept)
        final = tuple(
            sorted(
                reduced,
                key=lambda item: (item.trait_name, _term_key(item.target)),
            )
        )
        return _alpha_normalize(
            type_link_old.Scheme(tuple(sorted(quantified)), body, final)
        )

    def infer(
        self, expr: type_link_old.Expr, env: dict[str, type_link_old.Scheme]
    ) -> type_link_old.TypeTerm:
        """Infer the type of an expression under an environment of schemes."""
        if isinstance(expr, type_link_old.Var):
            scheme = env.get(expr.name)
            if scheme is None:
                raise type_link_old.TypeCheckError(
                    "unbound binding reference", self._module_id, expr.name
                )
            return self.instantiate(scheme)
        if isinstance(expr, type_link_old.Lit):
            return type_link_old.TCon(expr.kind)
        if isinstance(expr, type_link_old.Lam):
            parameter = self.fresh()
            inner = dict(env)
            inner[expr.param] = type_link_old.Scheme((), parameter)
            body = self.infer(expr.body, inner)
            return type_link_old.TFun(parameter, body)
        if isinstance(expr, type_link_old.App):
            function = self.infer(expr.func, env)
            argument = self.infer(expr.arg, env)
            result = self.fresh()
            self.unify(function, type_link_old.TFun(argument, result))
            return result
        if isinstance(expr, type_link_old.Let):
            start = len(self.constraints)
            value = self.infer(expr.value, env)
            value_constraints = self.constraints[start:]
            del self.constraints[start:]
            if _is_syntactic_value(expr.value):
                scheme = self.generalize(value, env, value_constraints)
            else:
                scheme = self.monomorphic(value)
            inner = dict(env)
            inner[expr.name] = scheme
            return self.infer(expr.body, inner)
        if isinstance(expr, type_link_old.Record):
            names: set[str] = set()
            fields: list[tuple[str, type_link_old.TypeTerm]] = []
            for name, field in expr.fields:
                if name in names:
                    raise type_link_old.TypeCheckError(
                        "duplicate record field", self._module_id, name
                    )
                names.add(name)
                fields.append((name, self.infer(field, env)))
            return type_link_old.TRecord(tuple(fields))
        if isinstance(expr, type_link_old.FieldAccess):
            target = _normalize(
                self.apply(self.infer(expr.target, env)),
                self._impls,
                self._module_id,
                frozenset(),
            )
            field_type = self.fresh()
            if isinstance(target, type_link_old.TVar):
                self._subst[target.name] = type_link_old.TRecord(
                    ((expr.field_name, field_type),)
                )
                return field_type
            if isinstance(target, type_link_old.TRecord):
                for name, declared in target.fields:
                    if name == expr.field_name:
                        return declared
                raise type_link_old.TypeCheckError(
                    "missing record field", self._module_id, expr.field_name
                )
            raise type_link_old.TypeCheckError(
                "field access on non-record type",
                self._module_id,
                expr.field_name,
            )
        if isinstance(expr, type_link_old.TraitMethodCall):
            return self._infer_trait_call(expr, env)
        return unreachable("unexpected expression node")

    def _infer_trait_call(
        self, expr: type_link_old.TraitMethodCall, env: dict[str, type_link_old.Scheme]
    ) -> type_link_old.TypeTerm:
        """Infer a trait method dispatch through visible implementations."""
        trait = self._traits.get(expr.trait_name)
        if trait is None:
            raise type_link_old.TraitCoherenceError(
                "trait is not visible", self._module_id, expr.trait_name
            )
        method: type_link_old.MethodSig | None = None
        for declared in trait.methods:
            if declared.name == expr.method_name:
                method = declared
                break
        if method is None:
            raise type_link_old.TypeCheckError(
                "unknown trait method", self._module_id, expr.method_name
            )
        if len(method.params) != len(expr.args):
            raise type_link_old.TypeCheckError(
                "trait method arity mismatch", self._module_id, expr.method_name
            )
        receiver = _normalize(
            self.apply(self.infer(expr.receiver, env)),
            self._impls,
            self._module_id,
            frozenset(),
        )
        arguments = [self.infer(arg, env) for arg in expr.args]
        if _free_vars(receiver):
            self.constraints.append(
                type_link_old.TraitConstraint(expr.trait_name, receiver)
            )
        else:
            matches = self.matching_impls(expr.trait_name, receiver)
            if len(matches) != 1:
                raise type_link_old.TraitCoherenceError(
                    "receiver has no unique trait implementation",
                    self._module_id,
                    expr.trait_name,
                )
            _, obligations = matches[0]
            discharged: set[tuple[str, object]] = set()
            for obligation in obligations:
                self._require_impl(
                    obligation.trait_name,
                    obligation.target,
                    frozenset(),
                    discharged,
                )
        substitution = {trait.type_param: receiver}
        for parameter, argument in zip(method.params, arguments):
            self.unify(_apply(substitution, parameter), argument)
        return _apply(substitution, method.ret)


def _normalize(
    term: type_link_old.TypeTerm,
    impls: list[type_link_old.TraitImpl],
    module_id: str,
    visiting: frozenset[tuple[object, str, str]],
) -> type_link_old.TypeTerm:
    """Normalize associated type projections against visible implementations."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            term.name,
            tuple(_normalize(arg, impls, module_id, visiting) for arg in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            _normalize(term.param, impls, module_id, visiting),
            _normalize(term.ret, impls, module_id, visiting),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple(
                (name, _normalize(field, impls, module_id, visiting))
                for name, field in term.fields
            )
        )
    if isinstance(term, type_link_old.TProj):
        target = _normalize(term.target, impls, module_id, visiting)
        key: tuple[object, str, str] = (
            _term_key(target),
            term.trait_name,
            term.assoc_name,
        )
        if key in visiting:
            raise type_link_old.TraitCoherenceError(
                "cyclic associated type projection", module_id, term.trait_name
            )
        for impl in impls:
            if impl.trait_name != term.trait_name:
                continue
            mapping: dict[str, str] = {}
            counter = [0]
            pattern = _freshen(impl.head, mapping, counter)
            subst: dict[str, type_link_old.TypeTerm] = {}
            if not _match(pattern, target, subst):
                continue
            for name, bound in impl.assoc_bindings:
                if name == term.assoc_name:
                    return _normalize(
                        _apply(subst, bound), impls, module_id, visiting | {key}
                    )
        return type_link_old.TProj(target, term.trait_name, term.assoc_name)
    return unreachable("unexpected type term")


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental type checker and module linker in the system tier."""

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, type_link_old.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._schemes: dict[str, dict[str, type_link_old.Scheme]] = {}
        self._digests: dict[str, object] = {}
        self._visible_digests: dict[str, object] = {}
        self._import_digests: dict[str, tuple[tuple[str, object], ...]] = {}
        self._trait_versions: dict[str, object] = {}
        self._recheck_counts: dict[str, int] = {}

    def _snapshot(self) -> dict[str, object]:
        """Copy mutable registry state so a failed pass can roll back."""
        return {
            "modules": dict(self._modules),
            "checked": dict(self._checked),
            "schemes": {key: dict(value) for key, value in self._schemes.items()},
            "digests": dict(self._digests),
            "visible_digests": dict(self._visible_digests),
            "import_digests": dict(self._import_digests),
            "trait_versions": dict(self._trait_versions),
            "recheck_counts": dict(self._recheck_counts),
        }

    def _restore(self, snapshot: dict[str, object]) -> None:
        """Restore registry state captured before a failed pass."""
        self._modules = dict(snapshot["modules"])  # type: ignore[arg-type]
        self._checked = dict(snapshot["checked"])  # type: ignore[arg-type]
        self._schemes = {
            key: dict(value)
            for key, value in snapshot["schemes"].items()  # type: ignore[union-attr]
        }
        self._digests = dict(snapshot["digests"])  # type: ignore[arg-type]
        self._visible_digests = dict(snapshot["visible_digests"])  # type: ignore[arg-type]
        self._import_digests = dict(snapshot["import_digests"])  # type: ignore[arg-type]
        self._trait_versions = dict(snapshot["trait_versions"])  # type: ignore[arg-type]
        self._recheck_counts = dict(snapshot["recheck_counts"])  # type: ignore[arg-type]

    def _closure(self, module_id: str) -> list[type_link_old.ModuleDef]:
        """Collect the visible transitive import closure of a module."""
        seen: set[str] = set()
        pending = [module_id]
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            for imported in sorted(self._modules[current].imports):
                if imported not in seen:
                    pending.append(imported)
        return [self._modules[name] for name in sorted(seen)]

    def _visible(
        self, module_id: str
    ) -> tuple[dict[str, type_link_old.TraitDef], list[type_link_old.TraitImpl]]:
        """Collect visible traits and implementations for a module closure."""
        traits: dict[str, type_link_old.TraitDef] = {}
        impls: list[type_link_old.TraitImpl] = []
        for module in self._closure(module_id):
            for trait in module.traits:
                traits[trait.name] = trait
            impls.extend(module.impls)
        return traits, impls

    def _assert_acyclic(self, modules: dict[str, type_link_old.ModuleDef]) -> None:
        """Reject module import graphs containing a directed cycle."""
        state: dict[str, int] = {}

        def _visit(node: str, path: list[str]) -> None:
            if state.get(node) == 1:
                start = path.index(node)
                raise type_link_old.ModuleDependencyCycleError(
                    "import cycle detected", tuple(path[start:]) + (node,)
                )
            if state.get(node) == 2:
                return
            state[node] = 1
            path.append(node)
            for imported in sorted(modules[node].imports):
                _visit(imported, path)
            path.pop()
            state[node] = 2

        for name in sorted(modules):
            _visit(name, [])

    def _topological_order(self) -> list[str]:
        """Order modules so imports always precede importers."""
        pending = set(self._modules)
        order: list[str] = []
        while pending:
            ready = sorted(
                name
                for name in pending
                if all(imported not in pending for imported in self._modules[name].imports)
            )
            if not ready:
                with unreachable:
                    raise type_link_old.ModuleDependencyCycleError(
                        "import cycle detected", tuple(sorted(pending))
                )
            order.extend(ready)
            pending.difference_update(ready)
        return order

    def _dependents(self, module_id: str) -> set[str]:
        """Compute transitive reverse dependents of a module."""
        result: set[str] = set()
        pending = [module_id]
        while pending:
            current = pending.pop()
            for name, module in self._modules.items():
                if current in module.imports and name not in result:
                    result.add(name)
                    pending.append(name)
        return result

    def _trait_closure_key(self, module_id: str) -> object:
        """Digest every trait definition and impl visible from a module."""
        traits: list[Any] = []
        impls: list[Any] = []
        for module in self._closure(module_id):
            traits.extend(_trait_key(trait) for trait in module.traits)
            impls.extend(_impl_key(impl) for impl in module.impls)
        return (tuple(sorted(traits)), tuple(sorted(impls)))

    def _invalidate_module(self, module_id: str) -> None:
        """Drop a module's certified state and mark its dependents unchecked."""
        dependents = self._dependents(module_id)
        self._checked[module_id] = False
        self._digests.pop(module_id, None)
        self._visible_digests.pop(module_id, None)
        self._import_digests.pop(module_id, None)
        self._trait_versions.pop(module_id, None)
        self._schemes.pop(module_id, None)
        for dependent in dependents:
            self._checked[dependent] = False

    def _check_records(
        self, term: type_link_old.TypeTerm, module_id: str, trait_name: str
    ) -> None:
        """Reject records with duplicate field names inside trait declarations."""
        if isinstance(term, (type_link_old.TVar,)):
            return
        if isinstance(term, type_link_old.TCon):
            for arg in term.args:
                self._check_records(arg, module_id, trait_name)
            return
        if isinstance(term, type_link_old.TFun):
            self._check_records(term.param, module_id, trait_name)
            self._check_records(term.ret, module_id, trait_name)
            return
        if isinstance(term, type_link_old.TRecord):
            names = [name for name, _ in term.fields]
            if len(names) != len(set(names)):
                raise type_link_old.TraitCoherenceError(
                    "duplicate record field", module_id, trait_name
                )
            for _, field in term.fields:
                self._check_records(field, module_id, trait_name)
            return
        if isinstance(term, type_link_old.TProj):
            self._check_records(term.target, module_id, trait_name)
            return
        return unreachable("unexpected type term")

    def _entails(
        self,
        bounds: tuple[type_link_old.TraitConstraint, ...],
        constraint: type_link_old.TraitConstraint,
        traits: dict[str, type_link_old.TraitDef],
        impls: list[type_link_old.TraitImpl],
        visiting: frozenset[tuple[str, object]],
    ) -> bool:
        """Check whether impl bounds entail a required supertrait constraint."""
        key = (constraint.trait_name, _term_key(constraint.target))
        if key in visiting:
            return False
        for bound in bounds:
            if bound.trait_name != constraint.trait_name and (
                constraint.trait_name
                not in _supertrait_names(bound.trait_name, traits)
            ):
                continue
            subst: dict[str, type_link_old.TypeTerm] = {}
            mapping: dict[str, str] = {}
            pattern = _freshen(bound.target, mapping, [0])
            if _match(pattern, constraint.target, subst):
                return True
        for impl in impls:
            if impl.trait_name != constraint.trait_name:
                continue
            subst = {}
            mapping = {}
            counter = [0]
            pattern = _freshen(impl.head, mapping, counter)
            if not _match(pattern, constraint.target, subst):
                continue
            instantiated = [
                type_link_old.TraitConstraint(
                    bound.trait_name, _freshen(bound.target, mapping, counter)
                )
                for bound in impl.bounds
            ]
            if all(
                self._entails(
                    bounds,
                    type_link_old.TraitConstraint(bound.trait_name, _apply(subst, bound.target)),
                    traits,
                    impls,
                    visiting | {key},
                )
                for bound in instantiated
            ):
                return True
        return False

    def _check_impl(
        self,
        declaring: type_link_old.ModuleDef,
        impl: type_link_old.TraitImpl,
        traits: dict[str, type_link_old.TraitDef],
        impls: list[type_link_old.TraitImpl],
        module_id: str,
    ) -> None:
        """Validate orphan legality, well-formedness, entailment, and records."""
        trait = traits.get(impl.trait_name)
        if trait is None:
            raise type_link_old.TraitCoherenceError(
                "implementation references an invisible trait", module_id, impl.trait_name
            )
        local_traits = {declared.name for declared in declaring.traits}
        head_constructor = impl.head.name if isinstance(impl.head, type_link_old.TCon) else None
        if impl.trait_name not in local_traits and head_constructor not in declaring.type_decls:
            raise type_link_old.TraitCoherenceError(
                "orphan trait implementation", module_id, impl.trait_name
            )
        self._check_records(impl.head, module_id, impl.trait_name)
        for bound in impl.bounds:
            self._check_records(bound.target, module_id, impl.trait_name)
            if bound.trait_name not in traits:
                raise type_link_old.TraitCoherenceError(
                    "implementation bound references an invisible trait",
                    module_id,
                    impl.trait_name,
                )
            if not _free_vars(bound.target) <= _free_vars(impl.head):
                raise type_link_old.TraitCoherenceError(
                    "implementation bound escapes the head",
                    module_id,
                    impl.trait_name,
                )
        for _, bound_term in impl.assoc_bindings:
            self._check_records(bound_term, module_id, impl.trait_name)
        binding_names = [name for name, _ in impl.assoc_bindings]
        if len(binding_names) != len(set(binding_names)) or set(binding_names) != set(
            trait.assoc_types
        ):
            raise type_link_old.TraitCoherenceError(
                "associated type bindings do not match trait declaration",
                module_id,
                impl.trait_name,
            )
        for supertrait in trait.supertraits:
            satisfied = False
            for candidate in impls:
                if candidate.trait_name != supertrait:
                    continue
                mapping: dict[str, str] = {}
                counter = [0]
                head = _freshen(candidate.head, mapping, counter)
                subst: dict[str, type_link_old.TypeTerm] = {}
                try:
                    _unify(subst, head, impl.head)
                except _UnifyError:
                    continue
                if all(
                    self._entails(
                        impl.bounds,
                        type_link_old.TraitConstraint(
                            bound.trait_name,
                            _apply(subst, _freshen(bound.target, mapping, counter)),
                        ),
                        traits,
                        impls,
                        frozenset(),
                    )
                    for bound in candidate.bounds
                ):
                    satisfied = True
                    break
            if not satisfied:
                raise type_link_old.TraitCoherenceError(
                    "supertrait is not entailed", module_id, impl.trait_name
                )

    def _check_coherence(
        self, module_id: str, modules: list[type_link_old.ModuleDef]
    ) -> None:
        """Validate trait acyclicity, declarations, impls, and overlap."""
        traits: dict[str, type_link_old.TraitDef] = {}
        impls: list[type_link_old.TraitImpl] = []
        for module in modules:
            for trait in module.traits:
                traits[trait.name] = trait
            impls.extend(module.impls)
        for module in modules:
            for trait in module.traits:
                method_names = [method.name for method in trait.methods]
                if len(method_names) != len(set(method_names)):
                    raise type_link_old.TraitCoherenceError(
                        "duplicate trait method", module_id, trait.name
                    )
                if len(trait.assoc_types) != len(set(trait.assoc_types)):
                    raise type_link_old.TraitCoherenceError(
                        "duplicate associated type", module_id, trait.name
                    )
                for method in trait.methods:
                    for param in method.params:
                        self._check_records(param, module_id, trait.name)
                    self._check_records(method.ret, module_id, trait.name)
        visiting: set[str] = set()
        complete: set[str] = set()

        def _visit_trait(name: str) -> None:
            if name in complete:
                return
            if name in visiting:
                raise type_link_old.TraitCoherenceError(
                    "supertrait cycle detected", module_id, name
                )
            trait = traits.get(name)
            if trait is None:
                raise type_link_old.TraitCoherenceError(
                    "missing supertrait declaration", module_id, name
                )
            visiting.add(name)
            for supertrait in trait.supertraits:
                _visit_trait(supertrait)
            visiting.discard(name)
            complete.add(name)

        for name in sorted(traits):
            _visit_trait(name)
        for module in modules:
            for impl in module.impls:
                self._check_impl(module, impl, traits, impls, module_id)
        for index, left in enumerate(impls):
            for right in impls[index + 1 :]:
                if left.trait_name != right.trait_name:
                    continue
                counter = [0]
                left_head = _freshen(left.head, {}, counter)
                right_head = _freshen(right.head, {}, counter)
                try:
                    _unify({}, left_head, right_head)
                except _UnifyError:
                    continue
                raise type_link_old.TraitCoherenceError(
                    "overlapping trait implementations", module_id, left.trait_name
                )

    def _check_module(
        self, module_id: str, env: dict[str, type_link_old.Scheme]
    ) -> tuple[dict[str, type_link_old.Scheme], object]:
        """Verify one module's closure and compute its exported digest."""
        modules = self._closure(module_id)
        traits, impls = self._visible(module_id)
        self._check_coherence(module_id, modules)
        module = self._modules[module_id]
        working = dict(env)
        for imported in modules:
            if imported.module_id == module_id:
                continue
            for name, scheme in self._schemes.get(imported.module_id, {}).items():
                working[name] = scheme
        schemes = self._infer_module(module, working, traits, impls)
        digest = (
            tuple(
                sorted(
                    (name, _scheme_key(scheme)) for name, scheme in schemes.items()
                )
            ),
            tuple(sorted(module.type_decls)),
            tuple(sorted(_trait_key(trait) for trait in module.traits)),
            tuple(sorted(_impl_key(impl) for impl in module.impls)),
        )
        return schemes, digest

    def _infer_module(
        self,
        module: type_link_old.ModuleDef,
        env: dict[str, type_link_old.Scheme],
        traits: dict[str, type_link_old.TraitDef],
        impls: list[type_link_old.TraitImpl],
    ) -> dict[str, type_link_old.Scheme]:
        """Infer and generalize every top-level binding of a module."""
        names = [binding.name for binding in module.bindings]
        if len(names) != len(set(names)):
            raise type_link_old.TypeCheckError(
                "duplicate binding name", module.module_id, names[-1]
            )
        name_set = set(names)
        expressions = {binding.name: binding.expr for binding in module.bindings}
        dependencies = {
            name: _referenced_names(expressions[name], name_set) for name in names
        }
        schemes: dict[str, type_link_old.Scheme] = {}
        for component in _strongly_connected_components(names, dependencies):
            group = [name for name in names if name in component]
            current = dict(env)
            current.update(schemes)
            inference = _Inference(module.module_id, traits, impls)
            if len(group) == 1 and group[0] not in dependencies[group[0]]:
                name = group[0]
                inference.binding_name = name
                term = inference.infer(expressions[name], current)
                if _is_syntactic_value(expressions[name]):
                    schemes[name] = inference.generalize(
                        term, current, inference.constraints
                    )
                else:
                    scheme = inference.generalize(
                        term, current, inference.constraints, quantify=False
                    )
                    if _free_vars(scheme.body) - _env_free_vars(current):
                        raise type_link_old.TypeCheckError(
                            "value restriction blocks generalization",
                            module.module_id,
                            name,
                        )
                    schemes[name] = scheme
                continue
            seeds: dict[str, type_link_old.TVar] = {}
            group_env = dict(current)
            for name in group:
                seed = inference.fresh()
                seeds[name] = seed
                group_env[name] = type_link_old.Scheme((), seed)
            for name in group:
                inference.binding_name = name
                term = inference.infer(expressions[name], group_env)
                inference.unify(term, seeds[name])
            for name in group:
                if _is_syntactic_value(expressions[name]):
                    schemes[name] = inference.generalize(
                        seeds[name], current, inference.constraints
                    )
                else:
                    scheme = inference.generalize(
                        seeds[name], current, inference.constraints, quantify=False
                    )
                    if _free_vars(scheme.body) - _env_free_vars(current):
                        raise type_link_old.TypeCheckError(
                            "value restriction blocks generalization",
                            module.module_id,
                            name,
                        )
                    schemes[name] = scheme
        return schemes

    def _should_skip(self, module_id: str) -> bool:
        """Decide whether a previously certified module can skip re-checking."""
        if module_id not in self._digests:
            return False
        if self._trait_versions.get(module_id) != self._trait_closure_key(module_id):
            return False
        recorded = self._import_digests.get(module_id, ())
        current: list[tuple[str, object]] = []
        for imported in self._modules[module_id].imports:
            current.append((imported, self._visible_digests[imported]))
        return recorded == tuple(sorted(current))

    def _run_check(self) -> type_link_old.WorkspaceReport:
        """Re-check all invalidated modules in dependency-first order."""
        checked: list[str] = []
        skipped: list[str] = []
        for module_id in self._topological_order():
            if self._checked.get(module_id):
                skipped.append(module_id)
                continue
            if self._should_skip(module_id):
                self._checked[module_id] = True
                skipped.append(module_id)
                continue
            schemes, digest = self._check_module(module_id, {})
            self._schemes[module_id] = schemes
            self._digests[module_id] = digest
            self._import_digests[module_id] = tuple(
                sorted(
                    (imported, self._visible_digests[imported])
                    for imported in self._modules[module_id].imports
                )
            )
            self._visible_digests[module_id] = (digest, self._import_digests[module_id])
            self._trait_versions[module_id] = self._trait_closure_key(module_id)
            self._checked[module_id] = True
            self._recheck_counts[module_id] = self._recheck_counts.get(module_id, 0) + 1
            checked.append(module_id)
        total = sum(len(self._schemes[name]) for name in checked)
        return type_link_old.WorkspaceReport(tuple(checked), tuple(skipped), total)

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        module_id = module.module_id
        if module_id in self._modules:
            raise type_link_old.DuplicateModuleError(
                "module is already registered", module_id
            )
        if module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                "module imports itself", (module_id, module_id)
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise type_link_old.MissingImportError(
                    "module import is not registered", module_id, imported
                )
        self._modules[module_id] = module
        self._checked[module_id] = False
        self._recheck_counts[module_id] = 0

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace a registered module and invalidate its transitive dependents."""
        module_id = module.module_id
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                "module is not registered", module_id
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise type_link_old.MissingImportError(
                    "module import is not registered", module_id, imported
                )
        staged = dict(self._modules)
        staged[module_id] = module
        self._assert_acyclic(staged)
        self._modules[module_id] = module
        self._invalidate_module(module_id)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no surviving module imports."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                "module is not registered", module_id
            )
        for other in self._modules.values():
            if module_id in other.imports:
                raise type_link_old.MissingImportError(
                    "module is still imported", other.module_id, module_id
                )
        del self._modules[module_id]
        self._checked.pop(module_id, None)
        self._schemes.pop(module_id, None)
        self._digests.pop(module_id, None)
        self._visible_digests.pop(module_id, None)
        self._import_digests.pop(module_id, None)
        self._trait_versions.pop(module_id, None)
        self._recheck_counts.pop(module_id, None)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply removals and upserts, then verify the workspace."""
        snapshot = self._snapshot()
        try:
            removed = set(removals)
            for module_id in removals:
                if module_id not in self._modules:
                    raise type_link_old.UnknownModuleError(
                        "module is not registered", module_id
                    )
            staged = {
                module_id: module
                for module_id, module in self._modules.items()
                if module_id not in removed
            }
            for module in upserts:
                staged[module.module_id] = module
            for module in staged.values():
                for imported in module.imports:
                    if imported not in staged:
                        raise type_link_old.MissingImportError(
                            "module import is not registered",
                            module.module_id,
                            imported,
                        )
            self._assert_acyclic(staged)
            for module_id in removed:
                self._modules.pop(module_id, None)
                self._checked.pop(module_id, None)
                self._schemes.pop(module_id, None)
                self._digests.pop(module_id, None)
                self._visible_digests.pop(module_id, None)
                self._import_digests.pop(module_id, None)
                self._trait_versions.pop(module_id, None)
                self._recheck_counts.pop(module_id, None)
            existing = set(self._modules)
            for module in upserts:
                if module.module_id in existing:
                    self._modules[module.module_id] = module
                    self._invalidate_module(module.module_id)
                else:
                    self._modules[module.module_id] = module
                    self._checked[module.module_id] = False
                    self._recheck_counts.setdefault(module.module_id, 0)
            return self._run_check()
        except Exception:
            self._restore(snapshot)
            raise

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally verify unchecked modules in dependency-first order."""
        snapshot = self._snapshot()
        try:
            return self._run_check()
        except Exception:
            self._restore(snapshot)
            raise

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the certified principal scheme for a binding."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                "module is not registered", module_id
            )
        schemes = self._schemes.get(module_id)
        if not self._checked.get(module_id) or schemes is None or binding_name not in schemes:
            raise type_link_old.TypeCheckError(
                "binding is not certified", module_id, binding_name
            )
        return schemes[binding_name]

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible implementation matching a target type."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                "module is not registered", module_id
            )
        traits, impls = self._visible(module_id)
        if trait_name not in traits:
            raise type_link_old.TraitCoherenceError(
                "trait is not visible", module_id, trait_name
            )
        matches: list[type_link_old.TraitImpl] = []
        for impl in impls:
            if impl.trait_name != trait_name:
                continue
            mapping: dict[str, str] = {}
            counter = [0]
            head = _freshen(impl.head, mapping, counter)
            subst: dict[str, type_link_old.TypeTerm] = {}
            try:
                _unify(subst, head, target_type)
            except _UnifyError:
                continue
            matches.append(impl)
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                "no unique trait implementation", module_id, trait_name
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules))

    @override
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered module definition."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                "module is not registered", module_id
            )
        return self._modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether the module currently holds a certified state."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                "module is not registered", module_id
            )
        return self._checked.get(module_id, False)

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return how many times a registered module has been re-checked."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                "module is not registered", module_id
            )
        return self._recheck_counts.get(module_id, 0)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:15:42Z
# LAST_CHANGED: 2026-11-20T22:15:00Z
# CHANGES:
# - [2026-11-20T22:15:00Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:15:00Z
# CROSS_QA_AUDIT: 2026-11-20T22:15:42Z
# QA_AUDIT: 2026-11-20T22:15:00Z
# TEST_REQ_AUDIT: 2026-11-20T22:15:05Z
# --- END AUTOFAB METADATA ---

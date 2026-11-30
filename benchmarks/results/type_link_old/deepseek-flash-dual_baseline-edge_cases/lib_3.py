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
"""Interface specification for incremental Hindley-Milner type checking and linking."""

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

    def __str__(self) -> str:
        return self.message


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
        name: Local, module-local, or imported binding reference (either bare `binding_name`
            searched across direct `imports`, or module-qualified `<module_id>.<binding_name>`
            resolved against a direct import).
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

        POSTCONDITIONS:
            - MUST return the unique TraitImpl in module_id's visible transitive closure whose head unifies with target_type.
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
# LAST_CLEANED: 2026-11-21T04:08:46Z
# LAST_CHANGED: 2026-11-21T04:08:46Z
# CHANGES:
# - [2026-11-21T04:08:46Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:08:46Z
# QA_AUDIT: 2026-11-21T04:08:46Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_ext.py ===
"""Algorithmic mechanics for incremental Hindley-Milner type checking and linking.

This module realizes the substitution, unification, generalization, alpha-normalization,
trait coherence, visibility closure, and signature digest algorithms that back the
incremental type linker. It operates purely on the algebraic values declared by the
companion interface module and performs no lifecycle or workspace bookkeeping itself.
"""

from __future__ import annotations

from hashlib import sha256
from itertools import count
from typing import Iterable, Mapping, Sequence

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
    TraitCoherenceError,
    TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    Var,
)

MAX_CONSTRAINT_DEPTH = 32

_FRESH_INDEX = count()

Substitution = dict[str, TypeTerm]


def _variables_of(terms: Iterable[TypeTerm]) -> frozenset[str]:
    """Collect the free type variables shared by a sequence of type terms."""
    variables: set[str] = set()
    for term in terms:
        variables.update(free_type_vars(term))
    return frozenset(variables)


def free_type_vars(term: TypeTerm) -> frozenset[str]:
    """Return the free type variable names occurring in a type term."""
    if isinstance(term, TVar):
        return frozenset((term.name,))
    if isinstance(term, TCon):
        return _variables_of(term.args)
    if isinstance(term, TFun):
        return free_type_vars(term.param) | free_type_vars(term.ret)
    if isinstance(term, TRecord):
        return _variables_of(field_type for _, field_type in term.fields)
    if isinstance(term, TProj):
        return free_type_vars(term.target)
    raise AssertionError(f"unknown type term: {term!r}")


def free_constraint_vars(constraints: Iterable[TraitConstraint]) -> frozenset[str]:
    """Return the free type variable names occurring in a sequence of constraints."""
    return _variables_of(constraint.target for constraint in constraints)


def free_scheme_vars(scheme: Scheme) -> frozenset[str]:
    """Return the free (unquantified) type variable names of a scheme."""
    return free_type_vars(scheme.body) - set(scheme.quantified)


def format_term(term: TypeTerm) -> str:
    """Render a type term as a stable canonical string."""
    if isinstance(term, TVar):
        return term.name
    if isinstance(term, TCon):
        if not term.args:
            return term.name
        return f"{term.name}<{', '.join(format_term(arg) for arg in term.args)}>"
    if isinstance(term, TFun):
        return f"({format_term(term.param)}) -> {format_term(term.ret)}"
    if isinstance(term, TRecord):
        fields = sorted(term.fields, key=lambda field: field[0])
        return "{" + ", ".join(f"{name}: {format_term(field_type)}" for name, field_type in fields) + "}"
    if isinstance(term, TProj):
        return f"<{format_term(term.target)} as {term.trait_name}>::{term.assoc_name}"
    raise AssertionError(f"unknown type term: {term!r}")


def substitute(term: TypeTerm, substitution: Mapping[str, TypeTerm]) -> TypeTerm:
    """Apply a variable substitution homomorphically over a type term."""
    if isinstance(term, TVar):
        replacement = substitution.get(term.name)
        if replacement is None:
            return term
        # Preserve the variable when the substitution maps it onto itself.
        if isinstance(replacement, TVar) and replacement.name == term.name:
            return term
        return replacement
    if isinstance(term, TCon):
        return TCon(term.name, tuple(substitute(arg, substitution) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(
            substitute(term.param, substitution),
            substitute(term.ret, substitution),
        )
    if isinstance(term, TRecord):
        return TRecord(
            tuple((name, substitute(field_type, substitution)) for name, field_type in term.fields)
        )
    if isinstance(term, TProj):
        return TProj(
            substitute(term.target, substitution),
            term.trait_name,
            term.assoc_name,
        )
    raise AssertionError(f"unknown type term: {term!r}")


def substitute_constraints(
    constraints: Sequence[TraitConstraint],
    substitution: Mapping[str, TypeTerm],
) -> tuple[TraitConstraint, ...]:
    """Apply a variable substitution to each constraint target."""
    return tuple(
        TraitConstraint(constraint.trait_name, substitute(constraint.target, substitution))
        for constraint in constraints
    )


def occurs_check(variable: str, term: TypeTerm) -> bool:
    """Return whether a variable occurs freely inside a type term."""
    return variable in free_type_vars(term)


def match_head(pattern: TypeTerm, target: TypeTerm) -> Substitution | None:
    """One-way match an implementation head pattern against a target type term."""
    bindings: Substitution = {}
    if _match_term(pattern, target, bindings):
        return bindings
    return None


def _match_term(pattern: TypeTerm, target: TypeTerm, bindings: Substitution) -> bool:
    if isinstance(pattern, TVar):
        bound = bindings.get(pattern.name)
        if bound is None:
            bindings[pattern.name] = target
            return True
        return bound == target
    if isinstance(pattern, TCon):
        if not isinstance(target, TCon):
            return False
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return False
        return all(
            _match_term(pattern_arg, target_arg, bindings)
            for pattern_arg, target_arg in zip(pattern.args, target.args)
        )
    if isinstance(pattern, TFun):
        if not isinstance(target, TFun):
            return False
        return _match_term(pattern.param, target.param, bindings) and _match_term(
            pattern.ret, target.ret, bindings
        )
    if isinstance(pattern, TRecord):
        if not isinstance(target, TRecord):
            return False
        pattern_fields = dict(pattern.fields)
        target_fields = dict(target.fields)
        if set(pattern_fields) != set(target_fields):
            return False
        return all(
            _match_term(field_type, target_fields[name], bindings)
            for name, field_type in pattern_fields.items()
        )
    if isinstance(pattern, TProj):
        if not isinstance(target, TProj):
            return False
        if pattern.trait_name != target.trait_name or pattern.assoc_name != target.assoc_name:
            return False
        return _match_term(pattern.target, target.target, bindings)
    raise AssertionError(f"unknown type term: {pattern!r}")


def unify(
    left: TypeTerm,
    right: TypeTerm,
    *,
    module_id: str = "",
    binding_name: str = "",
    substitution: Mapping[str, TypeTerm] | None = None,
) -> Substitution:
    """Structurally unify two type terms and return the extended substitution."""
    result: Substitution = {} if substitution is None else dict(substitution)
    _unify_into(left, right, result, module_id, binding_name)
    return result


def _resolve(term: TypeTerm, substitution: Mapping[str, TypeTerm]) -> TypeTerm:
    current = term
    visited: set[str] = set()
    while isinstance(current, TVar):
        bound = substitution.get(current.name)
        if bound is None or current.name in visited:
            return current
        visited.add(current.name)
        current = bound
    return current


def _unify_into(
    left: TypeTerm,
    right: TypeTerm,
    substitution: Substitution,
    module_id: str,
    binding_name: str,
) -> None:
    left = _resolve(left, substitution)
    right = _resolve(right, substitution)
    if left == right:
        return
    if isinstance(left, TVar):
        _bind(left.name, right, substitution, module_id, binding_name)
        return
    if isinstance(right, TVar):
        _bind(right.name, left, substitution, module_id, binding_name)
        return
    if isinstance(left, TCon) and isinstance(right, TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            raise _unification_error(left, right, module_id, binding_name)
        for left_arg, right_arg in zip(left.args, right.args):
            _unify_into(left_arg, right_arg, substitution, module_id, binding_name)
        return
    if isinstance(left, TFun) and isinstance(right, TFun):
        _unify_into(left.param, right.param, substitution, module_id, binding_name)
        _unify_into(left.ret, right.ret, substitution, module_id, binding_name)
        return
    if isinstance(left, TRecord) and isinstance(right, TRecord):
        left_fields = _sorted_fields(left)
        right_fields = _sorted_fields(right)
        if [name for name, _ in left_fields] != [name for name, _ in right_fields]:
            raise _unification_error(left, right, module_id, binding_name)
        for (_, left_type), (_, right_type) in zip(left_fields, right_fields):
            _unify_into(left_type, right_type, substitution, module_id, binding_name)
        return
    if isinstance(left, TProj) and isinstance(right, TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            raise _unification_error(left, right, module_id, binding_name)
        _unify_into(left.target, right.target, substitution, module_id, binding_name)
        return
    raise _unification_error(left, right, module_id, binding_name)


def _bind(
    variable: str,
    term: TypeTerm,
    substitution: Substitution,
    module_id: str,
    binding_name: str,
) -> None:
    if occurs_check(variable, term):
        raise TypeCheckError(
            message=f"cannot bind {variable} inside {format_term(term)}: occurs check failed",
            module_id=module_id,
            binding_name=binding_name,
        )
    substitution[variable] = term


def _sorted_fields(term: TRecord) -> tuple[tuple[str, TypeTerm], ...]:
    return tuple(sorted(term.fields, key=lambda field: field[0]))


def _unification_error(
    left: TypeTerm,
    right: TypeTerm,
    module_id: str,
    binding_name: str,
) -> TypeCheckError:
    return TypeCheckError(
        message=f"cannot unify {format_term(left)} with {format_term(right)}",
        module_id=module_id,
        binding_name=binding_name,
    )


def expression_free_variables(expr: Expr, bound: frozenset[str] = frozenset()) -> frozenset[str]:
    """Return the unqualified, unbound variable names referenced by an expression."""
    if isinstance(expr, Var):
        if expr.name in bound or "." in expr.name:
            return frozenset()
        return frozenset((expr.name,))
    if isinstance(expr, Lit):
        return frozenset()
    if isinstance(expr, Lam):
        return expression_free_variables(expr.body, bound | frozenset((expr.param,)))
    if isinstance(expr, App):
        return expression_free_variables(expr.func, bound) | expression_free_variables(expr.arg, bound)
    if isinstance(expr, Let):
        return expression_free_variables(expr.value, bound) | expression_free_variables(
            expr.body, bound | frozenset((expr.name,))
        )
    if isinstance(expr, Record):
        variables: set[str] = set()
        for _, field_expr in expr.fields:
            variables.update(expression_free_variables(field_expr, bound))
        return frozenset(variables)
    if isinstance(expr, FieldAccess):
        return expression_free_variables(expr.target, bound)
    if isinstance(expr, TraitMethodCall):
        variables = set(expression_free_variables(expr.receiver, bound))
        for argument in expr.args:
            variables.update(expression_free_variables(argument, bound))
        return frozenset(variables)
    raise AssertionError(f"unknown expression: {expr!r}")


def binding_dependencies(bindings: Sequence[BindingDef]) -> dict[str, frozenset[str]]:
    """Map each top-level binding to the sibling bindings it references."""
    declared = frozenset(binding.name for binding in bindings)
    return {
        binding.name: frozenset(
            expression_free_variables(binding.expr) & set(declared)
        )
        for binding in bindings
    }


def strongly_connected_components(
    dependencies: Mapping[str, frozenset[str]],
) -> tuple[tuple[str, ...], ...]:
    """Partition bindings into dependency-first strongly connected components."""
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[tuple[str, ...]] = []
    current_index = 0

    def visit(name: str) -> None:
        nonlocal current_index
        indices[name] = current_index
        lowlinks[name] = current_index
        current_index += 1
        stack.append(name)
        on_stack.add(name)
        for dependency in sorted(dependencies[name]):
            if dependency not in indices:
                visit(dependency)
                lowlinks[name] = min(lowlinks[name], lowlinks[dependency])
            elif dependency in on_stack:
                lowlinks[name] = min(lowlinks[name], indices[dependency])
        if lowlinks[name] == indices[name]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == name:
                    break
            components.append(tuple(sorted(component)))

    for name in sorted(dependencies):
        if name not in indices:
            visit(name)
    return tuple(components)


def scc_partition(bindings: Sequence[BindingDef]) -> tuple[tuple[BindingDef, ...], ...]:
    """Partition module bindings into dependency-first binding component tuples."""
    by_name = {binding.name: binding for binding in bindings}
    return tuple(
        tuple(by_name[name] for name in component)
        for component in strongly_connected_components(binding_dependencies(bindings))
    )


def is_syntactic_value(expr: Expr) -> bool:
    """Return whether an expression is a syntactic value for let generalization."""
    if isinstance(expr, (Lam, Var, Lit)):
        return True
    if isinstance(expr, Record):
        return all(is_syntactic_value(field_expr) for _, field_expr in expr.fields)
    if isinstance(expr, FieldAccess):
        return is_syntactic_value(expr.target)
    return False


def environment_free_variables(environment: Mapping[str, Scheme]) -> frozenset[str]:
    """Collect the free type variables of every scheme in a typing environment."""
    variables: set[str] = set()
    for scheme in environment.values():
        variables.update(free_scheme_vars(scheme))
    return frozenset(variables)


def fresh_type_variable(prefix: str = "t") -> TVar:
    """Create a fresh unification variable name."""
    return TVar(f"{prefix}{next(_FRESH_INDEX)}")


def instantiate(scheme: Scheme, prefix: str = "t") -> Scheme:
    """Replace a scheme's quantified variables with fresh unification variables."""
    substitution: Substitution = {
        name: fresh_type_variable(prefix) for name in scheme.quantified
    }
    return Scheme((), substitute(scheme.body, substitution), substitute_constraints(scheme.constraints, substitution))


def supertrait_closure(trait_name: str, traits: Sequence[TraitDef]) -> frozenset[str]:
    """Collect the transitive declared supertrait names of a declared trait."""
    by_name = {trait.name: trait for trait in traits}
    reached: set[str] = set()
    pending = [trait_name]
    while pending:
        current = pending.pop()
        trait = by_name[current]
        # Only declared supertraits participate in entailment.
        for supertrait in trait.supertraits:
            if supertrait in reached or supertrait not in by_name:
                continue
            reached.add(supertrait)
            pending.append(supertrait)
    return frozenset(reached)


def trait_entails(stronger: str, weaker: str, traits: Sequence[TraitDef]) -> bool:
    """Return whether a trait bound entails another trait bound."""
    if stronger == weaker:
        return True
    return weaker in supertrait_closure(stronger, traits)


def reduce_constraints(
    constraints: Sequence[TraitConstraint],
    impls: Sequence[TraitImpl],
    traits: Sequence[TraitDef] = (),
    *,
    module_id: str = "",
    depth: int = 0,
    visited: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[TraitConstraint, ...]:
    """Discharge concrete constraints, dropping supertrait-subsumed duplicates."""
    if depth > MAX_CONSTRAINT_DEPTH:
        raise TraitCoherenceError(
            message=f"constraint discharge exceeded depth {MAX_CONSTRAINT_DEPTH}",
            module_id=module_id,
            trait_name="",
        )
    reduced: list[TraitConstraint] = []
    for constraint in constraints:
        key = (constraint.trait_name, format_term(constraint.target))
        if key in visited:
            raise TraitCoherenceError(
                message=f"cyclic constraint discharge for {constraint.trait_name}",
                module_id=module_id,
                trait_name=constraint.trait_name,
            )
        _discharge_constraint(constraint, impls, traits, module_id, depth, visited | frozenset((key,)))
        # A constraint already implied by a stronger bound on the same target is redundant.
        if any(
            existing.target == constraint.target
            and trait_entails(existing.trait_name, constraint.trait_name, traits)
            for existing in reduced
        ):
            continue
        reduced.append(constraint)
    return tuple(reduced)


def _discharge_constraint(
    constraint: TraitConstraint,
    impls: Sequence[TraitImpl],
    traits: Sequence[TraitDef],
    module_id: str,
    depth: int,
    visited: frozenset[tuple[str, str]],
) -> None:
    # Constraints whose target still mentions free variables stay polymorphic.
    if free_type_vars(constraint.target):
        return
    for impl in impls:
        # An implementation of a subtrait is also evidence for its supertraits.
        if not trait_entails(impl.trait_name, constraint.trait_name, traits):
            continue
        bindings = match_head(impl.head, constraint.target)
        if bindings is None:
            continue
        # Supertrait evidence from a subtrait implementation discharges directly.
        if impl.trait_name != constraint.trait_name:
            return
        # A same-trait impl with no bounds discharges without another recursion level.
        if not impl.bounds:
            return
        bounds = substitute_constraints(impl.bounds, bindings)
        reduce_constraints(
            bounds,
            impls,
            traits,
            module_id=module_id,
            depth=depth + 1,
            visited=visited,
        )
        return
    raise TraitCoherenceError(
        message=(
            f"no implementation discharges {constraint.trait_name}"
            f" for {format_term(constraint.target)}"
        ),
        module_id=module_id,
        trait_name=constraint.trait_name,
    )


def _collect_appearance(term: TypeTerm, targets: frozenset[str], order: list[str]) -> None:
    if isinstance(term, TVar):
        if term.name in targets and term.name not in order:
            order.append(term.name)
        return
    if isinstance(term, TCon):
        for arg in term.args:
            _collect_appearance(arg, targets, order)
        return
    if isinstance(term, TFun):
        _collect_appearance(term.param, targets, order)
        _collect_appearance(term.ret, targets, order)
        return
    if isinstance(term, TRecord):
        for name, field_type in sorted(term.fields, key=lambda field: field[0]):
            _collect_appearance(field_type, targets, order)
        return
    if isinstance(term, TProj):
        _collect_appearance(term.target, targets, order)
        return
    raise AssertionError(f"unknown type term: {term!r}")


def canonicalize_term(term: TypeTerm) -> TypeTerm:
    """Sort record fields and recursively canonicalize a type term."""
    if isinstance(term, TVar):
        return term
    if isinstance(term, TCon):
        return TCon(term.name, tuple(canonicalize_term(arg) for arg in term.args))
    if isinstance(term, TFun):
        return TFun(canonicalize_term(term.param), canonicalize_term(term.ret))
    if isinstance(term, TRecord):
        fields = sorted(
            ((name, canonicalize_term(field_type)) for name, field_type in term.fields),
            key=lambda field: field[0],
        )
        return TRecord(tuple(fields))
    if isinstance(term, TProj):
        return TProj(canonicalize_term(term.target), term.trait_name, term.assoc_name)
    raise AssertionError(f"unknown type term: {term!r}")


def canonicalize_constraints(constraints: Sequence[TraitConstraint]) -> tuple[TraitConstraint, ...]:
    """Canonicalize and deterministically order a sequence of trait constraints."""
    canonical = [
        TraitConstraint(constraint.trait_name, canonicalize_term(constraint.target))
        for constraint in constraints
    ]
    canonical.sort(key=lambda constraint: (constraint.trait_name, format_term(constraint.target)))
    return tuple(canonical)


def alpha_normalize_scheme(scheme: Scheme) -> Scheme:
    """Rename quantified variables to t0, t1, ... in first-appearance pre-order."""
    body = canonicalize_term(scheme.body)
    constraints = canonicalize_constraints(scheme.constraints)
    targets = frozenset(scheme.quantified)
    order: list[str] = []
    _collect_appearance(body, targets, order)
    for constraint in constraints:
        _collect_appearance(constraint.target, targets, order)
    renaming: Substitution = {name: TVar(f"t{position}") for position, name in enumerate(order)}
    return Scheme(
        tuple(f"t{position}" for position in range(len(order))),
        substitute(body, renaming),
        substitute_constraints(constraints, renaming),
    )


def alpha_normalize_term(term: TypeTerm) -> TypeTerm:
    """Rename every free variable of a term to t0, t1, ... in first-appearance order."""
    order: list[str] = []
    _collect_appearance(term, free_type_vars(term), order)
    renaming: Substitution = {name: TVar(f"t{position}") for position, name in enumerate(order)}
    return substitute(term, renaming)


def format_scheme(scheme: Scheme) -> str:
    """Render a scheme as a stable canonical string."""
    body = format_term(scheme.body)
    if scheme.quantified:
        body = f"forall {', '.join(scheme.quantified)}. {body}"
    if scheme.constraints:
        rendered = ", ".join(
            f"{constraint.trait_name} {format_term(constraint.target)}"
            for constraint in scheme.constraints
        )
        body = f"{body} where {rendered}"
    return body


def format_trait_def(trait: TraitDef) -> str:
    """Render a trait declaration as a stable canonical string."""
    supertraits = ", ".join(sorted(trait.supertraits))
    assoc_types = ", ".join(sorted(trait.assoc_types))
    methods = ", ".join(
        _format_method(method) for method in sorted(trait.methods, key=lambda declared: declared.name)
    )
    return (
        f"{trait.name}<{trait.type_param}>"
        f" super=[{supertraits}] assoc=[{assoc_types}] methods=[{methods}]"
    )


def _format_method(method: MethodSig) -> str:
    params = ", ".join(format_term(param) for param in method.params)
    return f"{method.name}({params}) -> {format_term(method.ret)}"


def import_closure(modules: Mapping[str, ModuleDef], module_id: str) -> tuple[str, ...]:
    """Return the dependency-first transitive import closure rooted at a module."""
    visited: set[str] = set()
    order: list[str] = []

    def visit(current: str) -> None:
        if current in visited:
            return
        visited.add(current)
        for imported in modules[current].imports:
            visit(imported)
        order.append(current)

    visit(module_id)
    return tuple(order)


def visible_modules(modules: Mapping[str, ModuleDef], module_id: str) -> tuple[ModuleDef, ...]:
    """Return the registered modules in a module's transitive import closure."""
    return tuple(
        modules[name] for name in import_closure(modules, module_id)
    )


def freshen_term(term: TypeTerm, prefix: str = "f") -> TypeTerm:
    """Rename every free variable of a term to a disjoint fresh namespace."""
    variables = sorted(free_type_vars(term))
    renaming: Substitution = {name: TVar(f"{prefix}{position}") for position, name in enumerate(variables)}
    return substitute(term, renaming)


def heads_overlap(left: TypeTerm, right: TypeTerm) -> bool:
    """Return whether two implementation heads overlap under unification."""
    try:
        unify(freshen_term(left, "l"), freshen_term(right, "r"))
    except TypeCheckError:
        return False
    return True


def signature_digest(
    schemes: Mapping[str, Scheme],
    type_decls: Sequence[str] = (),
    traits: Sequence[TraitDef] = (),
    impls: Sequence[TraitImpl] = (),
) -> str:
    """Compute the canonical exported signature digest of a module."""
    entries: list[str] = []
    for name in sorted(schemes):
        entries.append(f"binding:{name}:{format_scheme(alpha_normalize_scheme(schemes[name]))}")
    for type_decl in sorted(type_decls):
        entries.append(f"type:{type_decl}")
    for trait in sorted(traits, key=lambda declared: declared.name):
        entries.append(f"trait:{format_trait_def(trait)}")
    for impl in sorted(impls, key=lambda declared: (declared.trait_name, format_term(declared.head))):
        bounds = "|".join(
            f"{bound.trait_name}:{format_term(alpha_normalize_term(bound.target))}"
            for bound in impl.bounds
        )
        assoc_bindings = "|".join(
            f"{name}:{format_term(alpha_normalize_term(assoc_type))}"
            for name, assoc_type in impl.assoc_bindings
        )
        entries.append(
            f"impl:{impl.trait_name}:{format_term(alpha_normalize_term(impl.head))}"
            f":bounds=[{bounds}]:assoc=[{assoc_bindings}]"
        )
    return sha256("\n".join(entries).encode("utf-8")).hexdigest()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:08:46Z
# LAST_CHANGED: 2026-11-21T04:08:46Z
# CHANGES:
# - [2026-11-21T04:08:46Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:08:46Z
# QA_AUDIT: 2026-11-21T04:08:46Z
# --- END AUTOFAB METADATA ---


# === File: type_link_old_impl.py ===
"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and linker."""

from __future__ import annotations

from typing import Collection, Mapping, Sequence

from support.lib.framework import operation, override, test_only
from support.lib.lifecycle import InTier, SystemTier, singleton

from . import type_link_old
from . import type_link_old_ext

_Substitution = dict[str, type_link_old.TypeTerm]


def _resolve(term: type_link_old.TypeTerm, substitution: _Substitution) -> type_link_old.TypeTerm:
    """Follow the substitution chain rooted at a type term."""
    current = term
    while isinstance(current, type_link_old.TVar):
        bound = substitution.get(current.name)
        if bound is None:
            return current
        current = bound
    return current


def _zonk(term: type_link_old.TypeTerm, substitution: _Substitution) -> type_link_old.TypeTerm:
    """Apply the accumulated substitution recursively to a type term."""
    resolved = _resolve(term, substitution)
    if isinstance(resolved, type_link_old.TVar):
        return resolved
    if isinstance(resolved, type_link_old.TCon):
        return type_link_old.TCon(
            resolved.name,
            tuple(_zonk(argument, substitution) for argument in resolved.args),
        )
    if isinstance(resolved, type_link_old.TFun):
        return type_link_old.TFun(
            _zonk(resolved.param, substitution),
            _zonk(resolved.ret, substitution),
        )
    if isinstance(resolved, type_link_old.TRecord):
        return type_link_old.TRecord(
            tuple((name, _zonk(field_type, substitution)) for name, field_type in resolved.fields)
        )
    if isinstance(resolved, type_link_old.TProj):
        return type_link_old.TProj(
            _zonk(resolved.target, substitution),
            resolved.trait_name,
            resolved.assoc_name,
        )
    raise AssertionError(f"unknown type term: {resolved!r}")


def _duplicate_field(term: type_link_old.TypeTerm) -> str | None:
    """Return a duplicated record field name found anywhere in a type term."""
    if isinstance(term, type_link_old.TCon):
        for argument in term.args:
            duplicate = _duplicate_field(argument)
            if duplicate is not None:
                return duplicate
        return None
    if isinstance(term, type_link_old.TFun):
        return _duplicate_field(term.param) or _duplicate_field(term.ret)
    if isinstance(term, type_link_old.TRecord):
        names = [name for name, _ in term.fields]
        for name in names:
            if names.count(name) > 1:
                return name
        for _, field_type in term.fields:
            duplicate = _duplicate_field(field_type)
            if duplicate is not None:
                return duplicate
        return None
    if isinstance(term, type_link_old.TProj):
        return _duplicate_field(term.target)
    return None


def _topological_order(modules: Mapping[str, type_link_old.ModuleDef]) -> tuple[str, ...]:
    """Return registered module identifiers in dependency-first order."""
    visited: set[str] = set()
    order: list[str] = []

    def visit(module_id: str) -> None:
        if module_id in visited:
            return
        visited.add(module_id)
        for imported in modules[module_id].imports:
            visit(imported)
        order.append(module_id)

    for module_id in sorted(modules):
        visit(module_id)
    return tuple(order)


def _find_cycle(modules: Mapping[str, type_link_old.ModuleDef]) -> tuple[str, ...] | None:
    """Return a dependency cycle in the module graph, if one exists."""
    status: dict[str, int] = {}
    stack: list[str] = []

    def visit(module_id: str) -> tuple[str, ...] | None:
        state = status.get(module_id)
        if state == 2:
            return None
        if state == 1:
            start = stack.index(module_id)
            if start == len(stack) - 1:
                return (module_id,)
            return tuple(stack[start:] + [module_id])
        status[module_id] = 1
        stack.append(module_id)
        for imported in modules[module_id].imports:
            found = visit(imported)
            if found is not None:
                return found
        stack.pop()
        status[module_id] = 2
        return None

    for module_id in sorted(modules):
        found = visit(module_id)
        if found is not None:
            return found
    return None


def _dependents(modules: Mapping[str, type_link_old.ModuleDef], module_id: str) -> frozenset[str]:
    """Collect every module that transitively imports a given module."""
    found: set[str] = set()
    pending = [module_id]
    while pending:
        current = pending.pop()
        for candidate, module in modules.items():
            if current in module.imports and candidate not in found:
                found.add(candidate)
                pending.append(candidate)
    return frozenset(found)


def _check_trait_structure(traits: Sequence[type_link_old.TraitDef], module_id: str) -> None:
    """Validate duplicate declarations and supertrait acyclicity."""
    by_name = {trait.name: trait for trait in traits}
    for trait in traits:
        method_names = [method.name for method in trait.methods]
        for method_name in method_names:
            if method_names.count(method_name) > 1:
                raise type_link_old.TraitCoherenceError(
                    message=f"duplicate trait method {method_name}",
                    module_id=module_id,
                    trait_name=trait.name,
                )
        for assoc_name in trait.assoc_types:
            if list(trait.assoc_types).count(assoc_name) > 1:
                raise type_link_old.TraitCoherenceError(
                    message=f"duplicate associated type {assoc_name}",
                    module_id=module_id,
                    trait_name=trait.name,
                )
    for trait in traits:
        visiting: set[str] = set()

        def visit(name: str) -> None:
            if name in visiting:
                raise type_link_old.TraitCoherenceError(
                    message=f"supertrait cycle through {name}",
                    module_id=module_id,
                    trait_name=name,
                )
            declared = by_name.get(name)
            if declared is None:
                return
            visiting.add(name)
            for supertrait in declared.supertraits:
                visit(supertrait)
            visiting.discard(name)

        visit(trait.name)


def _check_impl_structure(
    impl: type_link_old.TraitImpl,
    traits: Sequence[type_link_old.TraitDef],
    impls: Sequence[type_link_old.TraitImpl],
    module_id: str,
    local_traits: frozenset[str],
    local_types: frozenset[str],
) -> None:
    """Validate a single trait implementation against its declaration."""
    duplicate = _duplicate_field(impl.head)
    if duplicate is not None:
        raise type_link_old.TraitCoherenceError(
            message=f"duplicate record field {duplicate} in impl head",
            module_id=module_id,
            trait_name=impl.trait_name,
        )
    for bound in impl.bounds:
        duplicate = _duplicate_field(bound.target)
        if duplicate is not None:
            raise type_link_old.TraitCoherenceError(
                message=f"duplicate record field {duplicate} in impl bound",
                module_id=module_id,
                trait_name=impl.trait_name,
            )
    for _, assoc_type in impl.assoc_bindings:
        duplicate = _duplicate_field(assoc_type)
        if duplicate is not None:
            raise type_link_old.TraitCoherenceError(
                message=f"duplicate record field {duplicate} in associated type",
                module_id=module_id,
                trait_name=impl.trait_name,
            )
    declared = next((trait for trait in traits if trait.name == impl.trait_name), None)
    if declared is None:
        raise type_link_old.TraitCoherenceError(
            message=f"trait {impl.trait_name} is not visible",
            module_id=module_id,
            trait_name=impl.trait_name,
        )
    # A foreign trait may only be implemented for a locally declared head constructor.
    if impl.trait_name not in local_traits:
        head_name = impl.head.name if isinstance(impl.head, type_link_old.TCon) else None
        if head_name is None or head_name not in local_types:
            raise type_link_old.TraitCoherenceError(
                message=f"orphan impl for {impl.trait_name}",
                module_id=module_id,
                trait_name=impl.trait_name,
            )
    # Concrete bounds must discharge without revisiting or exceeding the depth limit.
    type_link_old_ext.reduce_constraints(
        impl.bounds,
        impls,
        traits,
        module_id=module_id,
    )


def _check_coherence(
    module: type_link_old.ModuleDef,
    modules: Mapping[str, type_link_old.ModuleDef],
) -> None:
    """Verify trait structure, orphan legality, bound discharge, and overlap."""
    window = type_link_old_ext.visible_modules(modules, module.module_id)
    traits = tuple(trait for visible in window for trait in visible.traits)
    impls = tuple(impl for visible in window for impl in visible.impls)
    _check_trait_structure(traits, module.module_id)
    local_traits = frozenset(trait.name for trait in module.traits)
    local_types = frozenset(module.type_decls)
    for impl in module.impls:
        _check_impl_structure(
            impl, traits, impls, module.module_id, local_traits, local_types
        )
    for position, left in enumerate(impls):
        for right in impls[position + 1 :]:
            if left.trait_name == right.trait_name and type_link_old_ext.heads_overlap(left.head, right.head):
                raise type_link_old.TraitCoherenceError(
                    message=f"overlapping impls for {left.trait_name}",
                    module_id=module.module_id,
                    trait_name=left.trait_name,
                )


def _check_retained_constraints(
    constraints: Sequence[type_link_old.TraitConstraint],
    body_vars: frozenset[str],
    environment_vars: frozenset[str],
    module_id: str,
    binding_name: str,
) -> None:
    """Reject retained constraints whose variables are neither bound nor in the body."""
    for constraint in constraints:
        unresolved = type_link_old_ext.free_type_vars(constraint.target) - body_vars - environment_vars
        if unresolved:
            raise type_link_old.TraitCoherenceError(
                message=f"ambiguous constraint {constraint.trait_name} on {binding_name}",
                module_id=module_id,
                trait_name=constraint.trait_name,
            )


def _generalize(
    environment: Mapping[str, type_link_old.Scheme],
    body: type_link_old.TypeTerm,
    constraints: Sequence[type_link_old.TraitConstraint],
    module_id: str,
    binding_name: str,
) -> type_link_old.Scheme:
    """Quantify a binding type and reject ambiguous retained constraints."""
    body_vars = type_link_old_ext.free_type_vars(body)
    environment_vars = type_link_old_ext.environment_free_variables(environment)
    quantified = (
        body_vars | type_link_old_ext.free_constraint_vars(constraints)
    ) - environment_vars
    scheme = type_link_old.Scheme(tuple(sorted(quantified)), body, tuple(constraints))
    _check_retained_constraints(
        scheme.constraints, body_vars, environment_vars, module_id, binding_name
    )
    return scheme


def _instantiate_scheme(
    scheme: type_link_old.Scheme,
) -> tuple[type_link_old.TypeTerm, tuple[type_link_old.TraitConstraint, ...]]:
    """Instantiate a scheme with fresh unification variables."""
    instantiated = type_link_old_ext.instantiate(scheme)
    return instantiated.body, instantiated.constraints


def _infer_expr(
    expr: type_link_old.Expr,
    environment: Mapping[str, type_link_old.Scheme],
    module: type_link_old.ModuleDef,
    certified: Mapping[str, Mapping[str, type_link_old.Scheme]],
    visible_traits: Sequence[type_link_old.TraitDef],
    substitution: _Substitution,
) -> tuple[type_link_old.TypeTerm, list[type_link_old.TraitConstraint]]:
    """Infer the principal type of an expression under the current environment."""
    if isinstance(expr, type_link_old.Var):
        if "." in expr.name:
            qualifier, _, binding_name = expr.name.partition(".")
            if qualifier not in module.imports:
                raise type_link_old.TypeCheckError(
                    message=f"module {qualifier} is not imported",
                    module_id=module.module_id,
                    binding_name=expr.name,
                )
            scheme = certified.get(qualifier, {}).get(binding_name)
            if scheme is None:
                raise type_link_old.TypeCheckError(
                    message=f"binding {expr.name} is not visible",
                    module_id=module.module_id,
                    binding_name=expr.name,
                )
            body, instantiated_constraints = _instantiate_scheme(scheme)
            return body, list(instantiated_constraints)
        scheme = environment.get(expr.name)
        if scheme is None:
            raise type_link_old.TypeCheckError(
                message=f"binding {expr.name} is not visible",
                module_id=module.module_id,
                binding_name=expr.name,
            )
        body, instantiated_constraints = _instantiate_scheme(scheme)
        return body, list(instantiated_constraints)
    if isinstance(expr, type_link_old.Lit):
        return type_link_old.TCon(expr.kind), []
    if isinstance(expr, type_link_old.Lam):
        parameter_type = type_link_old_ext.fresh_type_variable()
        extended = dict(environment)
        extended[expr.param] = type_link_old.Scheme((), parameter_type)
        body_type, constraints = _infer_expr(
            expr.body, extended, module, certified, visible_traits, substitution
        )
        return type_link_old.TFun(parameter_type, body_type), constraints
    if isinstance(expr, type_link_old.App):
        function_type, function_constraints = _infer_expr(
            expr.func, environment, module, certified, visible_traits, substitution
        )
        argument_type, argument_constraints = _infer_expr(
            expr.arg, environment, module, certified, visible_traits, substitution
        )
        result_type = type_link_old_ext.fresh_type_variable()
        substitution.update(
            type_link_old_ext.unify(
                function_type,
                type_link_old.TFun(argument_type, result_type),
                module_id=module.module_id,
                substitution=substitution,
            )
        )
        return result_type, function_constraints + argument_constraints
    if isinstance(expr, type_link_old.Let):
        value_type, value_constraints = _infer_expr(
            expr.value, environment, module, certified, visible_traits, substitution
        )
        resolved_value = _zonk(value_type, substitution)
        resolved_constraints = [
            type_link_old.TraitConstraint(constraint.trait_name, _zonk(constraint.target, substitution))
            for constraint in value_constraints
        ]
        if type_link_old_ext.is_syntactic_value(expr.value):
            scheme = _generalize(
                environment, resolved_value, resolved_constraints, module.module_id, expr.name
            )
        else:
            scheme = type_link_old.Scheme((), resolved_value, tuple(resolved_constraints))
        extended = dict(environment)
        extended[expr.name] = scheme
        body_type, body_constraints = _infer_expr(
            expr.body, extended, module, certified, visible_traits, substitution
        )
        return body_type, body_constraints
    if isinstance(expr, type_link_old.Record):
        names = [name for name, _ in expr.fields]
        for name in names:
            if names.count(name) > 1:
                raise type_link_old.TypeCheckError(
                    message=f"duplicate record field {name}",
                    module_id=module.module_id,
                    binding_name=name,
                )
        fields: list[tuple[str, type_link_old.TypeTerm]] = []
        constraints: list[type_link_old.TraitConstraint] = []
        for name, field_expr in expr.fields:
            field_type, field_constraints = _infer_expr(
                field_expr, environment, module, certified, visible_traits, substitution
            )
            fields.append((name, field_type))
            constraints.extend(field_constraints)
        return type_link_old.TRecord(tuple(fields)), constraints
    if isinstance(expr, type_link_old.FieldAccess):
        target_type, target_constraints = _infer_expr(
            expr.target, environment, module, certified, visible_traits, substitution
        )
        resolved = _resolve(target_type, substitution)
        if isinstance(resolved, type_link_old.TVar):
            field_type = type_link_old_ext.fresh_type_variable()
            substitution.update(
                type_link_old_ext.unify(
                    resolved,
                    type_link_old.TRecord(((expr.field_name, field_type),)),
                    module_id=module.module_id,
                    substitution=substitution,
                )
            )
            return field_type, target_constraints
        if not isinstance(resolved, type_link_old.TRecord):
            raise type_link_old.TypeCheckError(
                message=f"cannot access field {expr.field_name} on non-record type",
                module_id=module.module_id,
                binding_name=expr.field_name,
            )
        for name, field_type in resolved.fields:
            if name == expr.field_name:
                return field_type, target_constraints
        raise type_link_old.TypeCheckError(
            message=f"field {expr.field_name} is not present",
            module_id=module.module_id,
            binding_name=expr.field_name,
        )
    if isinstance(expr, type_link_old.TraitMethodCall):
        declared = next((trait for trait in visible_traits if trait.name == expr.trait_name), None)
        if declared is None:
            raise type_link_old.TraitCoherenceError(
                message=f"trait {expr.trait_name} is not visible",
                module_id=module.module_id,
                trait_name=expr.trait_name,
            )
        method = next((candidate for candidate in declared.methods if candidate.name == expr.method_name), None)
        if method is None:
            raise type_link_old.TraitCoherenceError(
                message=f"trait {expr.trait_name} has no method {expr.method_name}",
                module_id=module.module_id,
                trait_name=expr.trait_name,
            )
        signature_vars = {declared.type_param}
        for parameter_type in method.params:
            signature_vars |= set(type_link_old_ext.free_type_vars(parameter_type))
        signature_vars |= set(type_link_old_ext.free_type_vars(method.ret))
        renaming: _Substitution = {
            name: type_link_old_ext.fresh_type_variable() for name in signature_vars
        }
        trait_target = renaming[declared.type_param]
        parameters = tuple(
            type_link_old_ext.substitute(parameter_type, renaming) for parameter_type in method.params
        )
        returns = type_link_old_ext.substitute(method.ret, renaming)
        if len(expr.args) != len(parameters):
            raise type_link_old.TypeCheckError(
                message=f"method {expr.method_name} expects {len(parameters)} arguments",
                module_id=module.module_id,
                binding_name=expr.method_name,
            )
        receiver_type, constraints = _infer_expr(
            expr.receiver, environment, module, certified, visible_traits, substitution
        )
        substitution.update(
            type_link_old_ext.unify(
                receiver_type,
                trait_target,
                module_id=module.module_id,
                substitution=substitution,
            )
        )
        constraints.append(type_link_old.TraitConstraint(expr.trait_name, trait_target))
        for argument, parameter in zip(expr.args, parameters):
            argument_type, argument_constraints = _infer_expr(
                argument, environment, module, certified, visible_traits, substitution
            )
            substitution.update(
                type_link_old_ext.unify(
                    argument_type,
                    parameter,
                    module_id=module.module_id,
                    substitution=substitution,
                )
            )
            constraints.extend(argument_constraints)
        return returns, constraints
    raise AssertionError(f"unknown expression: {expr!r}")


def _infer_module(
    module: type_link_old.ModuleDef,
    modules: Mapping[str, type_link_old.ModuleDef],
    certified: Mapping[str, Mapping[str, type_link_old.Scheme]],
) -> dict[str, type_link_old.Scheme]:
    """Infer and generalize every top-level binding of a module."""
    window = type_link_old_ext.visible_modules(modules, module.module_id)
    visible_traits = tuple(trait for visible in window for trait in visible.traits)
    visible_impls = tuple(impl for visible in window for impl in visible.impls)
    for trait in visible_traits:
        for method in trait.methods:
            for term in (*method.params, method.ret):
                duplicate = _duplicate_field(term)
                if duplicate is not None:
                    raise type_link_old.TraitCoherenceError(
                        message=f"duplicate record field {duplicate} in method signature",
                        module_id=module.module_id,
                        trait_name=trait.name,
                    )
    environment: dict[str, type_link_old.Scheme] = {}
    for imported in module.imports:
        environment.update(certified.get(imported, {}))
    substitution: _Substitution = {}
    schemes: dict[str, type_link_old.Scheme] = {}
    for component in type_link_old_ext.scc_partition(module.bindings):
        names = [binding.name for binding in component]
        assigned = {name: type_link_old_ext.fresh_type_variable() for name in names}
        local = dict(environment)
        for name, variable in assigned.items():
            local[name] = type_link_old.Scheme((), variable)
        inferred: dict[str, type_link_old.TypeTerm] = {}
        component_constraints: list[type_link_old.TraitConstraint] = []
        for binding in component:
            binding_type, constraints = _infer_expr(
                binding.expr, local, module, certified, visible_traits, substitution
            )
            substitution.update(
                type_link_old_ext.unify(
                    assigned[binding.name],
                    binding_type,
                    module_id=module.module_id,
                    binding_name=binding.name,
                )
            )
            inferred[binding.name] = binding_type
            component_constraints.extend(constraints)
        for binding in component:
            resolved_type = _zonk(inferred[binding.name], substitution)
            resolved_constraints = [
                type_link_old.TraitConstraint(constraint.trait_name, _zonk(constraint.target, substitution))
                for constraint in component_constraints
            ]
            reduced = type_link_old_ext.reduce_constraints(
                resolved_constraints,
                visible_impls,
                visible_traits,
                module_id=module.module_id,
            )
            if type_link_old_ext.is_syntactic_value(binding.expr):
                scheme = _generalize(
                    environment,
                    resolved_type,
                    reduced,
                    module.module_id,
                    binding.name,
                )
            else:
                if type_link_old_ext.free_type_vars(resolved_type):
                    raise type_link_old.TypeCheckError(
                        message=f"expansive binding {binding.name} retains free variables",
                        module_id=module.module_id,
                        binding_name=binding.name,
                    )
                scheme = type_link_old.Scheme((), resolved_type, tuple(reduced))
                _check_retained_constraints(
                    scheme.constraints,
                    type_link_old_ext.free_type_vars(resolved_type),
                    type_link_old_ext.environment_free_variables(environment),
                    module.module_id,
                    binding.name,
                )
            schemes[binding.name] = scheme
            environment[binding.name] = scheme
    return schemes


def _check_module(
    module: type_link_old.ModuleDef,
    modules: Mapping[str, type_link_old.ModuleDef],
    certified: Mapping[str, Mapping[str, type_link_old.Scheme]],
) -> dict[str, type_link_old.Scheme]:
    """Verify coherence and infer the exported schemes of a module."""
    _check_coherence(module, modules)
    return _infer_module(module, modules, certified)


def _run_check(
    modules: Mapping[str, type_link_old.ModuleDef],
    checked: dict[str, bool],
    schemes: dict[str, dict[str, type_link_old.Scheme]],
    snapshots: dict[str, str],
    counts: dict[str, int],
    forced: frozenset[str],
) -> type_link_old.WorkspaceReport:
    """Re-check dirty modules in dependency-first order with early-cutoff propagation."""
    order = _topological_order(modules)
    changed: set[str] = set()
    rechecked: list[str] = []
    for module_id in order:
        module = modules[module_id]
        if checked.get(module_id, False) and module_id not in forced:
            continue
        if (
            module_id not in forced
            and module_id in snapshots
            and not any(imported in changed for imported in module.imports)
        ):
            # Every upstream signature is unchanged, so the certified snapshot stands.
            checked[module_id] = True
            continue
        module_schemes = _check_module(module, modules, schemes)
        digest = type_link_old_ext.signature_digest(
            module_schemes, module.type_decls, module.traits, module.impls
        )
        prior = snapshots.get(module_id)
        counts[module_id] = counts.get(module_id, 0) + 1
        checked[module_id] = True
        schemes[module_id] = module_schemes
        snapshots[module_id] = digest
        rechecked.append(module_id)
        if digest != prior:
            changed.add(module_id)
    skipped = tuple(module_id for module_id in order if module_id not in rechecked)
    total = sum(len(modules[module_id].bindings) for module_id in rechecked)
    return type_link_old.WorkspaceReport(tuple(rechecked), skipped, total)


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker, InTier[SystemTier]):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker.

    INVARIANTS:
        - Registered module imports form a strict directed acyclic graph.
        - Certified modules satisfy trait supertrait acyclicity, orphan legality, supertrait
          entailment, and non-overlapping implementation heads across their visible closure.
    """

    tier = "system"

    def __init__(self) -> None:
        self._modules: dict[str, type_link_old.ModuleDef] = {}
        self._checked: dict[str, bool] = {}
        self._schemes: dict[str, dict[str, type_link_old.Scheme]] = {}
        self._snapshots: dict[str, str] = {}
        self._counts: dict[str, int] = {}
        self._dirty: set[str] = set()

    @override
    @operation
    def register_module(self, module: type_link_old.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._modules:
            raise type_link_old.DuplicateModuleError(
                message=f"module {module.module_id} is already registered",
                module_id=module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link_old.ModuleDependencyCycleError(
                message=f"module {module.module_id} imports itself",
                cycle=(module.module_id,),
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise type_link_old.MissingImportError(
                    message=f"module {module.module_id} imports unknown module {imported}",
                    module_id=module.module_id,
                    missing_import=imported,
                )
        self._modules[module.module_id] = module
        self._checked[module.module_id] = False
        self._schemes[module.module_id] = {}
        self._counts[module.module_id] = 0
        self._snapshots.pop(module.module_id, None)
        self._dirty.add(module.module_id)

    @override
    @operation
    def update_module(self, module: type_link_old.ModuleDef) -> None:
        """Replace an existing module definition and invalidate dependents."""
        if module.module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"module {module.module_id} is not registered",
                module_id=module.module_id,
            )
        for imported in module.imports:
            if imported not in self._modules:
                raise type_link_old.MissingImportError(
                    message=f"module {module.module_id} imports unknown module {imported}",
                    module_id=module.module_id,
                    missing_import=imported,
                )
        staged = dict(self._modules)
        staged[module.module_id] = module
        cycle = _find_cycle(staged)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                message=f"update introduces cycle {' -> '.join(cycle)}",
                cycle=cycle,
            )
        self._modules[module.module_id] = module
        self._mark_unchecked({module.module_id} | set(_dependents(self._modules, module.module_id)))
        self._dirty.add(module.module_id)

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"module {module_id} is not registered",
                module_id=module_id,
            )
        for candidate, module in self._modules.items():
            if candidate != module_id and module_id in module.imports:
                raise type_link_old.MissingImportError(
                    message=f"module {module_id} is still imported by {candidate}",
                    module_id=module_id,
                    missing_import=candidate,
                )
        self._forget(module_id)
        self._dirty.discard(module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the workspace."""
        if not upserts and not removals:
            return type_link_old.WorkspaceReport((), (), 0)
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_schemes = dict(self._schemes)
        staged_snapshots = dict(self._snapshots)
        staged_counts = dict(self._counts)
        staged_dirty = set(self._dirty)
        for removal in removals:
            if removal not in staged_modules:
                raise type_link_old.UnknownModuleError(
                    message=f"removal {removal} is not registered",
                    module_id=removal,
                )
            del staged_modules[removal]
            staged_checked.pop(removal, None)
            staged_schemes.pop(removal, None)
            staged_snapshots.pop(removal, None)
            staged_counts.pop(removal, None)
            staged_dirty.discard(removal)
        for upsert in upserts:
            staged_modules[upsert.module_id] = upsert
            staged_dirty.add(upsert.module_id)
        for module_id, module in staged_modules.items():
            for imported in module.imports:
                if imported not in staged_modules:
                    raise type_link_old.MissingImportError(
                        message=f"module {module_id} imports unknown module {imported}",
                        module_id=module_id,
                        missing_import=imported,
                    )
        cycle = _find_cycle(staged_modules)
        if cycle is not None:
            raise type_link_old.ModuleDependencyCycleError(
                message=f"batch introduces cycle {' -> '.join(cycle)}",
                cycle=cycle,
            )
        forced = frozenset(staged_dirty)
        report = _run_check(
            staged_modules,
            staged_checked,
            staged_schemes,
            staged_snapshots,
            staged_counts,
            forced,
        )
        # Removing and re-adding an identifier yields a fresh, uncertified registration.
        recycled = set(removals) & {upsert.module_id for upsert in upserts}
        for module_id in recycled:
            staged_checked[module_id] = False
            staged_schemes[module_id] = {}
            staged_snapshots.pop(module_id, None)
            staged_counts[module_id] = 0
        if recycled:
            rechecked = tuple(
                module_id
                for module_id in report.checked_modules
                if module_id not in recycled
            )
            skipped = tuple(
                module_id
                for module_id in report.skipped_modules
                if module_id not in recycled
            )
            report = type_link_old.WorkspaceReport(
                rechecked,
                skipped,
                sum(len(staged_modules[module_id].bindings) for module_id in rechecked),
            )
        self._modules = staged_modules
        self._checked = staged_checked
        self._schemes = staged_schemes
        self._snapshots = staged_snapshots
        self._counts = staged_counts
        self._dirty = set()
        return report

    @override
    @operation
    def check_workspace(self) -> type_link_old.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules."""
        staged_modules = dict(self._modules)
        staged_checked = dict(self._checked)
        staged_schemes = dict(self._schemes)
        staged_snapshots = dict(self._snapshots)
        staged_counts = dict(self._counts)
        forced = frozenset(self._dirty)
        report = _run_check(
            staged_modules,
            staged_checked,
            staged_schemes,
            staged_snapshots,
            staged_counts,
            forced,
        )
        self._checked = staged_checked
        self._schemes = staged_schemes
        self._snapshots = staged_snapshots
        self._counts = staged_counts
        self._dirty = set()
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        """Return the alpha-normalized principal type scheme for a binding."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"module {module_id} is not registered",
                module_id=module_id,
            )
        if not self._checked.get(module_id, False):
            raise type_link_old.TypeCheckError(
                message=f"module {module_id} is not checked",
                module_id=module_id,
                binding_name=binding_name,
            )
        scheme = self._schemes[module_id].get(binding_name)
        if scheme is None:
            raise type_link_old.TypeCheckError(
                message=f"binding {binding_name} is absent from {module_id}",
                module_id=module_id,
                binding_name=binding_name,
            )
        return type_link_old_ext.alpha_normalize_scheme(scheme)

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        """Resolve the unique visible trait implementation matching a target type."""
        if module_id not in self._modules:
            raise type_link_old.UnknownModuleError(
                message=f"module {module_id} is not registered",
                module_id=module_id,
            )
        window = type_link_old_ext.visible_modules(self._modules, module_id)
        visible_traits = tuple(trait for visible in window for trait in visible.traits)
        if not any(trait.name == trait_name for trait in visible_traits):
            raise type_link_old.TraitCoherenceError(
                message=f"trait {trait_name} is not visible",
                module_id=module_id,
                trait_name=trait_name,
            )
        impls = tuple(impl for visible in window for impl in visible.impls)
        matches = tuple(
            impl
            for impl in impls
            if impl.trait_name == trait_name
            and type_link_old_ext.match_head(impl.head, target_type) is not None
        )
        if len(matches) != 1:
            raise type_link_old.TraitCoherenceError(
                message=f"expected one impl for {trait_name}, found {len(matches)}",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    @test_only
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._modules))

    @test_only
    @operation
    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        return self._modules[module_id]

    @test_only
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._checked[module_id]

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._counts[module_id]

    def _mark_unchecked(self, module_ids: Collection[str]) -> None:
        """Mark modules unchecked while retaining their certified snapshots."""
        for module_id in module_ids:
            self._checked[module_id] = False

    def _forget(self, module_id: str) -> None:
        """Drop all recorded state for a removed module."""
        del self._modules[module_id]
        del self._checked[module_id]
        del self._schemes[module_id]
        self._counts.pop(module_id, None)
        self._snapshots.pop(module_id, None)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:09:43Z
# LAST_CHANGED: 2026-11-21T04:08:46Z
# CHANGES:
# - [2026-11-21T04:08:46Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:08:46Z
# CROSS_QA_A_AUDIT: 2026-11-21T04:09:41Z
# CROSS_QA_B_AUDIT: 2026-11-21T04:09:43Z
# QA_AUDIT: 2026-11-21T04:08:46Z
# TEST_REQ_AUDIT: 2026-11-21T04:08:52Z
# --- END AUTOFAB METADATA ---

"""Low-level interface specification for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Protocol, Sequence
from support.lib.framework import data_type, operation, singleton_type, test_only, variant
from support.lib.lifecycle import Singleton, SystemTier


@data_type
@dataclass
class TypeLinkError(Exception):
    """Base contract error for incremental type linking operations (non-frozen so __traceback__ can be attached).

    Args:
        message: Diagnostic description of the error.
    """

    message: str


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
        cycle: Non-empty ordered tuple of module identifiers forming a directed cycle (any valid cycle rotation or open/closed representation).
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
        name: Local, module-local, or imported binding reference (bare `binding_name` searches local scope then `module.imports` in declared order with first match winning; `<module_id>.<binding_name>` resolves directly against `module.imports`).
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
        checked_modules: Tuple of module identifiers re-checked during this pass in any valid dependency-first topological order.
        skipped_modules: Tuple of module identifiers skipped via early cutoff or clean state in any valid dependency-first topological order.
        total_bindings: Total number of exported bindings across all post-commit certified modules (checked_modules and skipped_modules).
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
            - [slug:type_link.register.duplicate]: WHEN module.module_id is already registered, MUST raise DuplicateModuleError.
            - [slug:type_link.register.self_cycle]: WHEN module.module_id appears in module.imports, MUST raise ModuleDependencyCycleError.
            - [slug:type_link.register.missing_import]: WHEN any import in module.imports is not registered (duplicate registered imports are permitted), MUST raise MissingImportError.

        POSTCONDITIONS:
            - [slug:type_link.register.ok]: MUST record module as registered and unchecked without modifying existing modules or check counts.
        """
        ...

    @operation
    def update_module(self, module: ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents.

        Args:
            module: Replacement module definition.

        PRECONDITIONS:
            - [slug:type_link.update.unknown]: WHEN module.module_id is not registered, MUST raise UnknownModuleError.
            - [slug:type_link.update.missing_import]: WHEN any import in module.imports is not registered, MUST raise MissingImportError.
            - [slug:type_link.update.cycle_rollback]: WHEN updating module.imports introduces a dependency cycle, MUST raise ModuleDependencyCycleError.

        POSTCONDITIONS:
            - [slug:type_link.update.ok]: MUST replace the module definition and mark the module and its transitive dependents unchecked.
        """
        ...

    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports.

        Args:
            module_id: Identifier of the module to remove.

        PRECONDITIONS:
            - [slug:type_link.remove.unknown]: WHEN module_id is not registered, MUST raise UnknownModuleError.
            - [slug:type_link.remove.imported]: WHEN another registered module imports module_id, MUST raise MissingImportError.

        POSTCONDITIONS:
            - [slug:type_link.remove.ok]: MUST remove module_id from the registered workspace.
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
            - [slug:type_link.batch.removal_error]: WHEN any removal in removals is unregistered or remains imported by a surviving module, MUST raise UnknownModuleError or MissingImportError.
            - [slug:type_link.batch.missing_import]: WHEN any resulting module has an unregistered import, MUST raise MissingImportError.
            - [slug:type_link.batch.cycle]: WHEN the resulting import graph contains a directed cycle, MUST raise ModuleDependencyCycleError.
            - [slug:type_link.batch.coherence_error]: WHEN any trait coherence, orphan, supertrait, or overlap check fails, MUST raise TypeCheckError.
            - [slug:type_link.batch.type_error]: WHEN any polymorphic type inference or unification check fails, MUST raise TypeCheckError.

        POSTCONDITIONS:
            - [slug:type_link.batch.commit_ok]: MUST commit all upserts and removals atomically, apply early-cutoff memoization (empty batches return checked_modules=() with already-certified modules in skipped_modules; removing and upserting the same module_id in one batch resets it as a fresh registration with recheck_count 1 and discards its prior certified snapshot so dependents are re-checked), and return the resulting WorkspaceReport.
        """
        ...

    @operation
    def check_workspace(self) -> WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order.

        Returns:
            WorkspaceReport summarizing checked and skipped modules.

        PRECONDITIONS:
            - [slug:type_link.check.coherence_error]: WHEN any trait coherence, orphan, supertrait, overlap check, TraitMethodCall referencing an unknown/non-visible trait_name or unknown method_name, or context reduction of a non-TVar constraint target that fails to one-way pattern-match any visible TraitImpl head fails, MUST raise TypeCheckError (only TVar targets may remain residual without matching an impl).
            - [slug:type_link.check.type_error]: WHEN any polymorphic type inference or unification check fails, MUST raise TypeCheckError.
            - [slug:type_link.check.scc_ambiguity]: WHEN generalizing an expression or mutually dependent binding group leaves a trait constraint mentioning a quantified variable absent from FTV(body), MUST raise TypeCheckError.
            - [slug:type_link.check.duplicate_record_fields]: WHEN any TRecord in an expression, unification, trait method signature, impl head/bound, or assoc_bindings has duplicate field names, MUST raise TypeCheckError.
            - [slug:type_link.check.value_restriction]: WHEN a top-level expansive expression (any expression other than Var, Lit, Lam, Record of syntactic values, or Let whose value and body are both syntactic values) retains ungeneralized free type variables, MUST raise TypeCheckError.
            - [slug:type_link.check.orphan_overlap_supertrait]: WHEN a TraitImpl violates the orphan rule (requiring local trait_name or local TCon head), overlaps another visible impl head, has duplicate trait methods/assoc_types, has a supertrait cycle, or fails bounded supertrait entailment (every supertrait must have a visible TraitImpl matching impl.head whose bounds are entailed by impl.bounds), MUST raise TypeCheckError.
            - [slug:type_link.check.cyclic_bound_discharge]: WHEN recursive concrete constraint discharge hits a cycle or exceeds depth 32 (depth > 32, allowing up to 32 recursive steps), MUST raise TypeCheckError.

        POSTCONDITIONS:
            - [slug:type_link.check.ok]: MUST verify unchecked modules in any valid dependency-first topological order, skip downstream dependents when an updated module's normalized exported signature matches its prior certified snapshot, leave TProj unreduced (without raising TypeCheckError) when no visible TraitImpl matches, when assoc_name is omitted from assoc_bindings, or when a cyclic projection or depth bound is hit, and return a WorkspaceReport.
            - [slug:type_link.check.early_cutoff]: MUST skip downstream re-checking iff the updated module's exported signature digest is identical to its prior certified snapshot and no TraitDef or TraitImpl changed in the module or its checked ancestors.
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
            - [slug:type_link.query.unknown_module]: WHEN module_id is not registered, MUST raise UnknownModuleError.
            - [slug:type_link.query.missing_or_unchecked]: WHEN module_id is unchecked or binding_name is absent from module_id, MUST raise TypeCheckError.

        POSTCONDITIONS:
            - [slug:type_link.query.ok]: MUST return the alpha-normalized principal Scheme for binding_name (unique up to quantified variable renaming).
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
            - [slug:type_link.resolve.unknown_module]: WHEN module_id is not registered, MUST raise UnknownModuleError.
            - [slug:type_link.resolve.error]: WHEN trait_name is not visible in module_id or zero or multiple visible implementations unify with target_type, MUST raise TypeCheckError.

        POSTCONDITIONS:
            - [slug:type_link.resolve.ok]: MUST return the unique TraitImpl in module_id's visible transitive closure whose head unifies with target_type.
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
        """Return whether module_id currently holds a certified checked state (False if unregistered)."""
        ...

    @test_only
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked (0 if unregistered)."""
        ...

    @test_only
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        """Return a canonical digest string of module_id's most recent certified exported signature (None if never checked or removed)."""
        ...


# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T18:40:00Z
# LAST_CHANGED: 2026-11-18T18:40:00Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
# --- END AUTOFAB METADATA ---

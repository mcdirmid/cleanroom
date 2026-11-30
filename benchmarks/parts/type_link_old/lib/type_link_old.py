"""Interface definitions for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Protocol, Sequence
from support.lib.lifecycle import Singleton, SystemTier


@dataclass
class TypeLinkError(Exception):
    """Base contract error for incremental type linking operations."""

    message: str

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def __str__(self) -> str:
        return self.message


@dataclass
class UnknownModuleError(TypeLinkError):
    """Raised when referencing an unregistered module identifier."""

    module_id: str


@dataclass
class DuplicateModuleError(TypeLinkError):
    """Raised when registering a module identifier that already exists."""

    module_id: str


@dataclass
class ModuleDependencyCycleError(TypeLinkError):
    """Raised when module imports form a directed dependency cycle."""

    cycle: tuple[str, ...]


@dataclass
class MissingImportError(TypeLinkError):
    """Raised when a module declares an unregistered import or a required module is still imported."""

    module_id: str
    missing_import: str


@dataclass
class TypeCheckError(TypeLinkError):
    """Raised when Hindley-Milner type inference, unification, or binding lookup fails."""

    module_id: str
    binding_name: str


@dataclass
class TraitCoherenceError(TypeLinkError):
    """Raised when trait definitions, orphan rules, supertrait entailment, or overlap checks fail."""

    module_id: str
    trait_name: str


@dataclass(frozen=True)
class TypeTerm:
    """Base algebraic type term in the Hindley-Milner type language."""


@dataclass(frozen=True)
class TVar(TypeTerm):
    """Type variable term."""

    name: str


@dataclass(frozen=True)
class TCon(TypeTerm):
    """Type constructor application term."""

    name: str
    args: tuple[TypeTerm, ...] = ()


@dataclass(frozen=True)
class TFun(TypeTerm):
    """Function arrow type term."""

    param: TypeTerm
    ret: TypeTerm


@dataclass(frozen=True)
class TRecord(TypeTerm):
    """Closed structural record type term."""

    fields: tuple[tuple[str, TypeTerm], ...]


@dataclass(frozen=True)
class TProj(TypeTerm):
    """Associated type projection term."""

    target: TypeTerm
    trait_name: str
    assoc_name: str


@dataclass(frozen=True)
class TraitConstraint:
    """Qualified trait bound over a type term."""

    trait_name: str
    target: TypeTerm


@dataclass(frozen=True)
class Scheme:
    """Qualified polymorphic type scheme with universally quantified variables."""

    quantified: tuple[str, ...]
    body: TypeTerm
    constraints: tuple[TraitConstraint, ...] = ()


@dataclass(frozen=True)
class Expr:
    """Base expression node in the module AST."""


@dataclass(frozen=True)
class Var(Expr):
    """Variable reference expression."""

    name: str


@dataclass(frozen=True)
class Lit(Expr):
    """Built-in scalar literal expression."""

    kind: str


@dataclass(frozen=True)
class Lam(Expr):
    """Lambda abstraction expression."""

    param: str
    body: Expr


@dataclass(frozen=True)
class App(Expr):
    """Function application expression."""

    func: Expr
    arg: Expr


@dataclass(frozen=True)
class Let(Expr):
    """Let-polymorphic local binding expression."""

    name: str
    value: Expr
    body: Expr


@dataclass(frozen=True)
class Record(Expr):
    """Record literal expression."""

    fields: tuple[tuple[str, Expr], ...]


@dataclass(frozen=True)
class FieldAccess(Expr):
    """Record field projection expression."""

    target: Expr
    field_name: str


@dataclass(frozen=True)
class TraitMethodCall(Expr):
    """Trait method dispatch expression."""

    trait_name: str
    method_name: str
    receiver: Expr
    args: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class BindingDef:
    """Top-level binding definition inside a module."""

    name: str
    expr: Expr


@dataclass(frozen=True)
class MethodSig:
    """Method signature declared within a trait definition."""

    name: str
    params: tuple[TypeTerm, ...]
    ret: TypeTerm


@dataclass(frozen=True)
class TraitDef:
    """Trait declaration with optional supertraits, associated types, and method signatures."""

    name: str
    type_param: str
    supertraits: tuple[str, ...] = ()
    methods: tuple[MethodSig, ...] = ()
    assoc_types: tuple[str, ...] = ()


@dataclass(frozen=True)
class TraitImpl:
    """Trait implementation associating a trait with a head type term, bounds, and associated types."""

    trait_name: str
    head: TypeTerm
    bounds: tuple[TraitConstraint, ...] = ()
    assoc_bindings: tuple[tuple[str, TypeTerm], ...] = ()


@dataclass(frozen=True)
class ModuleDef:
    """Complete module unit submitted to the type linker."""

    module_id: str
    imports: tuple[str, ...] = ()
    type_decls: tuple[str, ...] = ()
    traits: tuple[TraitDef, ...] = ()
    impls: tuple[TraitImpl, ...] = ()
    bindings: tuple[BindingDef, ...] = ()


@dataclass(frozen=True)
class WorkspaceReport:
    """Summary of an incremental workspace check or atomic batch."""

    checked_modules: tuple[str, ...]
    skipped_modules: tuple[str, ...]
    total_bindings: int


class TypeLinker(Singleton[SystemTier], Protocol):
    """Incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    def register_module(self, module: ModuleDef) -> None: ...

    def update_module(self, module: ModuleDef) -> None: ...

    def remove_module(self, module_id: str) -> None: ...

    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport: ...

    def check_workspace(self) -> WorkspaceReport: ...

    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme: ...

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl: ...

    def module_ids(self) -> Collection[str]: ...

    def get_module(self, module_id: str) -> ModuleDef: ...

    def is_module_checked(self, module_id: str) -> bool: ...

    def recheck_count(self, module_id: str) -> int: ...

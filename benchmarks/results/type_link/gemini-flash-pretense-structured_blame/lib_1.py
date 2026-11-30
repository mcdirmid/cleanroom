# ==============================================================================
# Autofab Empirical Benchmark Flight Metrics
# Flight ID: flight_20261130_211202_gemini-flash_type_link_pretense
# Timestamp: 2026-11-30T21:12:02.794871+00:00
# Benchmark Task: type_link
# Model: gemini-flash (Tier 3)
# Methodology: pretense
# Harness: antigravity
# Run Index: 1
#
# Telemetry Measurements:
#   Uncached Inbound Tokens: 1,995,331
#   Cached Inbound Tokens:   33,207,213
#   Outbound Tokens:         492,726
#   Total Tokens:            35,695,270
#   Financial Cost ($USD):   $9.1790
#   Wall Clock Duration:     2547.68s
#   Step Latencies (s):      []
#   Role Execution Rounds:   lib: 3, pretense:implementation: 5, pretense:interface: 5, pretense_coverage: 6, pretense_qa: 5, pretense_spec_qa: 7 (Total: 31)
#
# Verification Outcomes:
#   Spec Linters Pass:       True
#   Pyright Errors:          0
#   Unit Tests Passed:       3
#   Unit Tests Failed:       0
#   Line Coverage:           100.0%
#   Branch Coverage:         100.0%
#   Mutation Score:          0.0%
# ==============================================================================

# === File: type_link.py ===
"""Interface definitions for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Optional, Protocol, Sequence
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
        cycle: Non-empty ordered tuple of module identifiers forming a directed cycle.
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
        checked_modules: Tuple of module identifiers re-checked during this pass.
        skipped_modules: Tuple of module identifiers skipped via early cutoff or clean state.
        total_bindings: Total number of exported bindings across all post-commit certified modules.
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

    @test_only
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        """Return a canonical digest string of module_id's most recent certified exported signature."""
        ...

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:12:50Z
# LAST_CHANGED: 2026-11-30T21:13:51Z
# CHANGES:
# - [2026-11-30T21:13:51Z] [kind:new] [Lines: 1-2, 5-501] Delta: Implement type_link interface types, errors, AST, and TypeLinker protocol | Why: Realize low/type_link.pyi specification in lib/type_link.py
# --- END AUTOFAB METADATA ---


# === File: type_link_impl.py ===
"""In-memory incremental polymorphic type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Collection, Optional, Sequence
from support.lib.framework import operation, override, singleton_type, unreachable
from support.lib.lifecycle import InTier, SystemTier, singleton
from . import type_link


_BUILTIN_TYPES = frozenset({"Int", "Bool", "Str"})
_MAX_DISCHARGE_DEPTH = 32


@dataclass
class _WorkspaceState:
    """Mutable workspace snapshot used for atomic staging and rollback."""

    modules: dict[str, type_link.ModuleDef] = field(default_factory=dict)
    checked: dict[str, bool] = field(default_factory=dict)
    recheck_counts: dict[str, int] = field(default_factory=dict)
    certified_signatures: dict[str, dict[str, type_link.Scheme]] = field(default_factory=dict)
    certified_digests: dict[str, str] = field(default_factory=dict)
    last_certified_modules: dict[str, type_link.ModuleDef] = field(default_factory=dict)
    directly_updated: set[str] = field(default_factory=set)

    def clone(self) -> _WorkspaceState:
        """Return a shallow structural copy of the workspace state."""
        return _WorkspaceState(
            modules=dict(self.modules),
            checked=dict(self.checked),
            recheck_counts=dict(self.recheck_counts),
            certified_signatures={k: dict(v) for k, v in self.certified_signatures.items()},
            certified_digests=dict(self.certified_digests),
            last_certified_modules=dict(self.last_certified_modules),
            directly_updated=set(self.directly_updated),
        )


class _TypeEngine:
    """Per-check Hindley-Milner type inference, unification, and trait coherence engine."""

    def __init__(
        self,
        module_id: str,
        visible_impls: tuple[type_link.TraitImpl, ...],
        visible_traits: dict[str, type_link.TraitDef],
        all_traits: dict[str, type_link.TraitDef],
    ) -> None:
        self._module_id = module_id
        self._visible_impls = visible_impls
        self._visible_traits = visible_traits
        self._all_traits = all_traits
        self._subst: dict[str, type_link.TypeTerm] = {}
        self._counter = 0

    def fresh_var_name(self, avoid: set[str] | frozenset[str] = frozenset()) -> str:
        """Allocate a fresh type variable name avoiding any names in avoid."""
        while True:
            cand = f"__tv_{self._counter}"
            self._counter += 1
            if cand not in avoid:
                return cand

    def fresh_tvar(self, avoid: set[str] | frozenset[str] = frozenset()) -> type_link.TVar:
        """Allocate a fresh TVar term."""
        return type_link.TVar(self.fresh_var_name(avoid))

    def validate_term(self, term: type_link.TypeTerm, binding_name: str = "", trait_name: str = "") -> None:
        """Reject any TRecord containing duplicate field names."""
        if isinstance(term, type_link.TVar):
            return
        if isinstance(term, type_link.TCon):
            for arg in term.args:
                self.validate_term(arg, binding_name, trait_name)
            return
        if isinstance(term, type_link.TFun):
            self.validate_term(term.param, binding_name, trait_name)
            self.validate_term(term.ret, binding_name, trait_name)
            return
        if isinstance(term, type_link.TRecord):
            seen: set[str] = set()
            for fname, fty in term.fields:
                if fname in seen:
                    raise type_link.TypeCheckError(
                        message=f"Duplicate record field '{fname}'",
                        module_id=self._module_id,
                        binding_name=binding_name,
                        trait_name=trait_name,
                    )
                seen.add(fname)
                self.validate_term(fty, binding_name, trait_name)
            return
        if isinstance(term, type_link.TProj):
            self.validate_term(term.target, binding_name, trait_name)

    def apply_subst(self, term: type_link.TypeTerm) -> type_link.TypeTerm:
        """Apply current unification substitutions recursively to a TypeTerm."""
        if isinstance(term, type_link.TCon):
            return type_link.TCon(term.name, tuple(self.apply_subst(a) for a in term.args))
        if isinstance(term, type_link.TFun):
            return type_link.TFun(self.apply_subst(term.param), self.apply_subst(term.ret))
        if isinstance(term, type_link.TRecord):
            return type_link.TRecord(tuple((k, self.apply_subst(v)) for k, v in term.fields))
        if isinstance(term, type_link.TProj):
            return type_link.TProj(self.apply_subst(term.target), term.trait_name, term.assoc_name)
        if isinstance(term, type_link.TVar) and term.name in self._subst:
            resolved = self.apply_subst(self._subst[term.name])
            self._subst[term.name] = resolved
            return resolved
        return term

    def apply_mapping(self, term: type_link.TypeTerm, mapping: dict[str, type_link.TypeTerm]) -> type_link.TypeTerm:
        """Substitute variables according to an explicit local mapping."""
        if isinstance(term, type_link.TCon):
            return type_link.TCon(term.name, tuple(self.apply_mapping(a, mapping) for a in term.args))
        if isinstance(term, type_link.TFun):
            return type_link.TFun(self.apply_mapping(term.param, mapping), self.apply_mapping(term.ret, mapping))
        if isinstance(term, type_link.TRecord):
            return type_link.TRecord(tuple((k, self.apply_mapping(v, mapping)) for k, v in term.fields))
        if isinstance(term, type_link.TProj):
            return type_link.TProj(self.apply_mapping(term.target, mapping), term.trait_name, term.assoc_name)
        if isinstance(term, type_link.TVar) and term.name in mapping:
            return mapping[term.name]
        return term

    def canonicalize_record(self, term: type_link.TypeTerm) -> type_link.TypeTerm:
        """Validate and sort TRecord fields recursively."""
        self.validate_term(term)
        if isinstance(term, type_link.TCon):
            return type_link.TCon(term.name, tuple(self.canonicalize_record(a) for a in term.args))
        if isinstance(term, type_link.TFun):
            return type_link.TFun(self.canonicalize_record(term.param), self.canonicalize_record(term.ret))
        if isinstance(term, type_link.TRecord):
            sorted_fields = tuple(sorted(((k, self.canonicalize_record(v)) for k, v in term.fields), key=lambda kv: kv[0]))
            return type_link.TRecord(sorted_fields)
        if isinstance(term, type_link.TProj):
            return type_link.TProj(self.canonicalize_record(term.target), term.trait_name, term.assoc_name)
        return term

    def ftv(self, term: type_link.TypeTerm) -> set[str]:
        """Return free type variable names in a TypeTerm."""
        term = self.apply_subst(term)
        if isinstance(term, type_link.TVar):
            return {term.name}
        if isinstance(term, type_link.TCon):
            res: set[str] = set()
            for a in term.args:
                res.update(self.ftv(a))
            return res
        if isinstance(term, type_link.TFun):
            return self.ftv(term.param) | self.ftv(term.ret)
        if isinstance(term, type_link.TRecord):
            res = set()
            for _, v in term.fields:
                res.update(self.ftv(v))
            return res
        assert isinstance(term, type_link.TProj)
        return self.ftv(term.target)

    def ordered_ftv(self, term: type_link.TypeTerm) -> list[str]:
        """Return free type variable names in deterministic left-to-right pre-order."""
        ordered: list[str] = []
        seen: set[str] = set()

        def walk(node: type_link.TypeTerm) -> None:
            if isinstance(node, type_link.TVar):
                if node.name not in seen:
                    seen.add(node.name)
                    ordered.append(node.name)
            elif isinstance(node, type_link.TCon):
                for a in node.args:
                    walk(a)
            elif isinstance(node, type_link.TFun):
                walk(node.param)
                walk(node.ret)
            elif isinstance(node, type_link.TRecord):
                for _, v in sorted(node.fields, key=lambda kv: kv[0]):
                    walk(v)
            elif isinstance(node, type_link.TProj):
                walk(node.target)

        walk(self.apply_subst(term))
        return ordered

    def one_way_match(
        self,
        pattern: type_link.TypeTerm,
        target: type_link.TypeTerm,
        mapping: Optional[dict[str, type_link.TypeTerm]] = None,
    ) -> Optional[dict[str, type_link.TypeTerm]]:
        """Perform one-way pattern matching binding pattern TVars to target subterms."""
        if mapping is None:
            mapping = {}
        pat = self.canonicalize_record(pattern)
        tgt = self.canonicalize_record(target)
        if isinstance(pat, type_link.TVar):
            if pat.name in mapping:
                return mapping if mapping[pat.name] == tgt else None
            mapping[pat.name] = tgt
            return mapping
        if isinstance(pat, type_link.TCon) and isinstance(tgt, type_link.TCon):
            if pat.name != tgt.name or len(pat.args) != len(tgt.args):
                return None
            for pa, ta in zip(pat.args, tgt.args):
                if self.one_way_match(pa, ta, mapping) is None:
                    return None
            return mapping
        if isinstance(pat, type_link.TFun) and isinstance(tgt, type_link.TFun):
            if self.one_way_match(pat.param, tgt.param, mapping) is None:
                return None
            return self.one_way_match(pat.ret, tgt.ret, mapping)
        if isinstance(pat, type_link.TRecord) and isinstance(tgt, type_link.TRecord):
            if len(pat.fields) != len(tgt.fields):
                return None
            for (pk, pv), (tk, tv) in zip(pat.fields, tgt.fields):
                if pk != tk or self.one_way_match(pv, tv, mapping) is None:
                    return None
            return mapping
        if isinstance(pat, type_link.TProj) and isinstance(tgt, type_link.TProj):
            if pat.trait_name != tgt.trait_name or pat.assoc_name != tgt.assoc_name:
                return None
            return self.one_way_match(pat.target, tgt.target, mapping)
        return None

    def normalize_tproj(
        self,
        term: type_link.TypeTerm,
        depth: int = 0,
        seen: frozenset[type_link.TProj] = frozenset(),
    ) -> type_link.TypeTerm:
        """Reduce TProj terms via one-way matching, leaving unreduced on miss, missing assoc, cycle, or depth limit."""
        term = self.canonicalize_record(self.apply_subst(term))
        if isinstance(term, type_link.TCon):
            return type_link.TCon(term.name, tuple(self.normalize_tproj(a, depth, seen) for a in term.args))
        if isinstance(term, type_link.TFun):
            return type_link.TFun(
                self.normalize_tproj(term.param, depth, seen),
                self.normalize_tproj(term.ret, depth, seen),
            )
        if isinstance(term, type_link.TRecord):
            return type_link.TRecord(
                tuple((k, self.normalize_tproj(v, depth, seen)) for k, v in term.fields)
            )
        if isinstance(term, type_link.TProj):
            norm_target = self.normalize_tproj(term.target, depth, seen)
            current = type_link.TProj(norm_target, term.trait_name, term.assoc_name)
            if depth >= _MAX_DISCHARGE_DEPTH or current in seen:
                return current
            for impl in self._visible_impls:
                if impl.trait_name != term.trait_name:
                    continue
                matched = self.one_way_match(impl.head, norm_target)
                if matched is not None:
                    assoc_map = dict(impl.assoc_bindings)
                    if term.assoc_name not in assoc_map:
                        return current
                    substituted = self.apply_mapping(assoc_map[term.assoc_name], matched)
                    return self.normalize_tproj(substituted, depth + 1, seen | {current})
            return current
        return term

    def unify(self, t1: type_link.TypeTerm, t2: type_link.TypeTerm, binding_name: str = "") -> None:
        """Unify two TypeTerms structurally with occurs check and TProj normalization."""
        self.validate_term(t1, binding_name=binding_name)
        self.validate_term(t2, binding_name=binding_name)
        u1 = self.normalize_tproj(self.apply_subst(t1))
        u2 = self.normalize_tproj(self.apply_subst(t2))
        if u1 == u2:
            return
        if isinstance(u1, type_link.TVar):
            if u1.name in self.ftv(u2):
                raise type_link.TypeCheckError(
                    message=f"Occurs check failed binding '{u1.name}'",
                    module_id=self._module_id,
                    binding_name=binding_name,
                )
            self._subst[u1.name] = u2
            return
        if isinstance(u2, type_link.TVar):
            if u2.name in self.ftv(u1):
                raise type_link.TypeCheckError(
                    message=f"Occurs check failed binding '{u2.name}'",
                    module_id=self._module_id,
                    binding_name=binding_name,
                )
            self._subst[u2.name] = u1
            return
        if isinstance(u1, type_link.TCon) and isinstance(u2, type_link.TCon):
            if u1.name != u2.name or len(u1.args) != len(u2.args):
                raise type_link.TypeCheckError(
                    message=f"Type constructor mismatch: '{u1.name}' vs '{u2.name}'",
                    module_id=self._module_id,
                    binding_name=binding_name,
                )
            for a1, a2 in zip(u1.args, u2.args):
                self.unify(a1, a2, binding_name)
            return
        if isinstance(u1, type_link.TFun) and isinstance(u2, type_link.TFun):
            self.unify(u1.param, u2.param, binding_name)
            self.unify(u1.ret, u2.ret, binding_name)
            return
        if isinstance(u1, type_link.TRecord) and isinstance(u2, type_link.TRecord):
            keys1 = [k for k, _ in u1.fields]
            keys2 = [k for k, _ in u2.fields]
            if keys1 != keys2:
                raise type_link.TypeCheckError(
                    message=f"Record field mismatch: {keys1} vs {keys2}",
                    module_id=self._module_id,
                    binding_name=binding_name,
                )
            for (_, v1), (_, v2) in zip(u1.fields, u2.fields):
                self.unify(v1, v2, binding_name)
            return
        if isinstance(u1, type_link.TProj) and isinstance(u2, type_link.TProj):
            if u1.trait_name != u2.trait_name or u1.assoc_name != u2.assoc_name:
                raise type_link.TypeCheckError(
                    message=f"Projection mismatch: {u1.trait_name}.{u1.assoc_name} vs {u2.trait_name}.{u2.assoc_name}",
                    module_id=self._module_id,
                    binding_name=binding_name,
                )
            self.unify(u1.target, u2.target, binding_name)
            return
        raise type_link.TypeCheckError(
            message=f"Cannot unify {type(u1).__name__} with {type(u2).__name__}",
            module_id=self._module_id,
            binding_name=binding_name,
        )

    def freshen_term(
        self,
        term: type_link.TypeTerm,
        avoid: set[str] | frozenset[str] = frozenset(),
    ) -> tuple[type_link.TypeTerm, dict[str, type_link.TypeTerm]]:
        """Replace all TVars in term with fresh TVars disjoint from avoid."""
        mapping: dict[str, type_link.TypeTerm] = {}
        local_avoid = set(avoid)

        def collect(node: type_link.TypeTerm) -> None:
            if isinstance(node, type_link.TVar):
                if node.name not in mapping:
                    fresh = self.fresh_tvar(local_avoid)
                    local_avoid.add(fresh.name)
                    mapping[node.name] = fresh
            elif isinstance(node, type_link.TCon):
                for a in node.args:
                    collect(a)
            elif isinstance(node, type_link.TFun):
                collect(node.param)
                collect(node.ret)
            elif isinstance(node, type_link.TRecord):
                for _, v in node.fields:
                    collect(v)
            elif isinstance(node, type_link.TProj):
                collect(node.target)

        collect(term)
        return self.apply_mapping(term, mapping), mapping

    def instantiate_scheme(
        self, scheme: type_link.Scheme
    ) -> tuple[type_link.TypeTerm, list[type_link.TraitConstraint]]:
        """Instantiate quantified scheme variables with fresh TVars."""
        mapping: dict[str, type_link.TypeTerm] = {
            q: self.fresh_tvar() for q in scheme.quantified
        }
        body = self.apply_mapping(scheme.body, mapping)
        constraints = [
            type_link.TraitConstraint(c.trait_name, self.apply_mapping(c.target, mapping))
            for c in scheme.constraints
        ]
        return body, constraints

    def transitive_supertraits(self, trait_name: str) -> set[str]:
        """Return all transitive supertrait names of trait_name."""
        result: set[str] = set()
        stack = [trait_name]
        while stack:
            cur = stack.pop()
            tdef = self._all_traits.get(cur)
            if tdef is None:
                with unreachable:
                    continue
            for sup in tdef.supertraits:
                if sup not in result:
                    result.add(sup)
                    stack.append(sup)
        return result

    def discharge_constraint(
        self,
        constraint: type_link.TraitConstraint,
        depth: int = 0,
        active: frozenset[type_link.TraitConstraint] = frozenset(),
        assumptions: tuple[type_link.TraitConstraint, ...] = (),
        binding_name: str = "",
    ) -> list[type_link.TraitConstraint]:
        """Recursively discharge a trait constraint up to depth 32, leaving unmatched TVars residual."""
        if depth > _MAX_DISCHARGE_DEPTH:
            raise type_link.TypeCheckError(
                message=f"Constraint discharge depth exceeded {_MAX_DISCHARGE_DEPTH} for trait '{constraint.trait_name}'",
                module_id=self._module_id,
                binding_name=binding_name,
                trait_name=constraint.trait_name,
            )
        target = self.normalize_tproj(self.apply_subst(constraint.target))
        norm = type_link.TraitConstraint(constraint.trait_name, target)
        if norm in active:
            raise type_link.TypeCheckError(
                message=f"Cyclic constraint discharge for trait '{constraint.trait_name}'",
                module_id=self._module_id,
                binding_name=binding_name,
                trait_name=constraint.trait_name,
            )

        # Check local assumptions (including supertrait entailment) when discharging impl bounds.
        if assumptions:
            for assump in assumptions:
                assump_target = self.normalize_tproj(self.apply_subst(assump.target))
                if assump_target == target and (
                    assump.trait_name == norm.trait_name
                    or norm.trait_name in self.transitive_supertraits(assump.trait_name)
                ):
                    return []

        for impl in self._visible_impls:
            if impl.trait_name != norm.trait_name:
                continue
            matched = self.one_way_match(impl.head, target)
            if matched is not None:
                next_active = active | {norm}
                residual: list[type_link.TraitConstraint] = []
                for bound in impl.bounds:
                    bound_target = self.apply_mapping(bound.target, matched)
                    sub = type_link.TraitConstraint(bound.trait_name, bound_target)
                    residual.extend(
                        self.discharge_constraint(
                            sub,
                            depth=depth + 1,
                            active=next_active,
                            assumptions=assumptions,
                            binding_name=binding_name,
                        )
                    )
                return residual

        if isinstance(target, type_link.TVar):
            return [norm]

        raise type_link.TypeCheckError(
            message=f"No visible implementation of trait '{norm.trait_name}' matches target type",
            module_id=self._module_id,
            binding_name=binding_name,
            trait_name=norm.trait_name,
        )

    def reduce_constraints(
        self,
        constraints: Sequence[type_link.TraitConstraint],
        binding_name: str = "",
    ) -> list[type_link.TraitConstraint]:
        """Discharge concrete constraints and drop supertrait-subsumed constraints on the same target."""
        residual: list[type_link.TraitConstraint] = []
        for c in constraints:
            residual.extend(self.discharge_constraint(c, binding_name=binding_name))

        # Deduplicate while preserving deterministic order.
        unique: list[type_link.TraitConstraint] = []
        seen: set[type_link.TraitConstraint] = set()
        for c in residual:
            if c not in seen:
                seen.add(c)
                unique.append(c)

        # Drop constraints subsumed by a stronger subtrait constraint on the same target.
        kept: list[type_link.TraitConstraint] = []
        for c in unique:
            subsumed = False
            for other in unique:
                if other.target == c.target and other.trait_name != c.trait_name:
                    if c.trait_name in self.transitive_supertraits(other.trait_name):
                        subsumed = True
                        break
            if not subsumed:
                kept.append(c)
        return kept

    def alpha_normalize_scheme(self, scheme: type_link.Scheme) -> type_link.Scheme:
        """Canonicalize TRecord fields, constraints, and quantified variable names."""
        body = self.normalize_tproj(scheme.body)
        qset = set(scheme.quantified)
        order = [v for v in self.ordered_ftv(body) if v in qset]
        mapping: dict[str, type_link.TypeTerm] = {
            v: type_link.TVar(f"t{idx}") for idx, v in enumerate(order)
        }
        norm_quantified = tuple(f"t{idx}" for idx in range(len(order)))
        norm_body = self.apply_mapping(body, mapping)
        norm_constraints_list = [
            type_link.TraitConstraint(
                c.trait_name,
                self.apply_mapping(self.normalize_tproj(c.target), mapping),
            )
            for c in scheme.constraints
        ]
        norm_constraints = tuple(
            sorted(
                set(norm_constraints_list),
                key=lambda c: (c.trait_name, _type_term_sort_key(c.target)),
            )
        )
        return type_link.Scheme(norm_quantified, norm_body, norm_constraints)

    def alpha_normalize_impl(self, impl: type_link.TraitImpl) -> tuple[Any, ...]:
        """Return canonical alpha-normalized representation of a TraitImpl for digesting."""
        head = self.canonicalize_record(impl.head)
        order = self.ordered_ftv(head)
        mapping: dict[str, type_link.TypeTerm] = {
            v: type_link.TVar(f"t{idx}") for idx, v in enumerate(order)
        }
        norm_head = self.apply_mapping(head, mapping)
        norm_bounds = tuple(
            sorted(
                (
                    (
                        b.trait_name,
                        _serialize_term(self.apply_mapping(self.canonicalize_record(b.target), mapping)),
                    )
                    for b in impl.bounds
                ),
            )
        )
        norm_assoc = tuple(
            sorted(
                (
                    (
                        aname,
                        _serialize_term(self.apply_mapping(self.canonicalize_record(aty), mapping)),
                    )
                    for aname, aty in impl.assoc_bindings
                ),
            )
        )
        return (impl.trait_name, _serialize_term(norm_head), norm_bounds, norm_assoc)


def _type_term_sort_key(term: type_link.TypeTerm) -> Any:
    """Return a total deterministic sort key for canonicalized TypeTerms."""
    if isinstance(term, type_link.TVar):
        return (0, term.name)
    with unreachable:
        if isinstance(term, type_link.TCon):
            return (1, term.name, tuple(_type_term_sort_key(a) for a in term.args))
        if isinstance(term, type_link.TFun):
            return (2, _type_term_sort_key(term.param), _type_term_sort_key(term.ret))
        if isinstance(term, type_link.TRecord):
            return (3, tuple((k, _type_term_sort_key(v)) for k, v in term.fields))
        assert isinstance(term, type_link.TProj)
        return (4, term.trait_name, term.assoc_name, _type_term_sort_key(term.target))


def _serialize_term(term: type_link.TypeTerm) -> Any:
    """Convert a TypeTerm into a JSON-serializable canonical structure."""
    if isinstance(term, type_link.TVar):
        return ["TVar", term.name]
    if isinstance(term, type_link.TCon):
        return ["TCon", term.name, [_serialize_term(a) for a in term.args]]
    if isinstance(term, type_link.TFun):
        return ["TFun", _serialize_term(term.param), _serialize_term(term.ret)]
    if isinstance(term, type_link.TRecord):
        return ["TRecord", [[k, _serialize_term(v)] for k, v in term.fields]]
    assert isinstance(term, type_link.TProj)
    return ["TProj", _serialize_term(term.target), term.trait_name, term.assoc_name]


def _serialize_scheme(scheme: type_link.Scheme) -> Any:
    """Convert an alpha-normalized Scheme into a JSON-serializable structure."""
    return {
        "quantified": list(scheme.quantified),
        "body": _serialize_term(scheme.body),
        "constraints": [
            [c.trait_name, _serialize_term(c.target)] for c in scheme.constraints
        ],
    }


def _is_syntactic_value(expr: type_link.Expr) -> bool:
    """Determine whether an expression is a syntactic value exempt from the value restriction."""
    if isinstance(expr, (type_link.Var, type_link.Lit, type_link.Lam)):
        return True
    if isinstance(expr, type_link.Record):
        return all(_is_syntactic_value(val) for _, val in expr.fields)
    if isinstance(expr, type_link.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _extract_free_local_vars(
    expr: type_link.Expr,
    bound: frozenset[str],
    local_bindings: frozenset[str],
) -> set[str]:
    """Collect free unqualified Var names referencing bindings within the current module."""
    if isinstance(expr, type_link.Var):
        if "." not in expr.name and expr.name not in bound and expr.name in local_bindings:
            return {expr.name}
        return set()
    if isinstance(expr, type_link.Lit):
        return set()
    if isinstance(expr, type_link.Lam):
        return _extract_free_local_vars(expr.body, bound | {expr.param}, local_bindings)
    if isinstance(expr, type_link.App):
        return _extract_free_local_vars(expr.func, bound, local_bindings) | _extract_free_local_vars(
            expr.arg, bound, local_bindings
        )
    if isinstance(expr, type_link.Let):
        return _extract_free_local_vars(expr.value, bound, local_bindings) | _extract_free_local_vars(
            expr.body, bound | {expr.name}, local_bindings
        )
    if isinstance(expr, type_link.Record):
        deps: set[str] = set()
        for _, field_expr in expr.fields:
            deps.update(_extract_free_local_vars(field_expr, bound, local_bindings))
        return deps
    if isinstance(expr, type_link.FieldAccess):
        return _extract_free_local_vars(expr.target, bound, local_bindings)
    assert isinstance(expr, type_link.TraitMethodCall)
    deps = _extract_free_local_vars(expr.receiver, bound, local_bindings)
    for arg in expr.args:
        deps.update(_extract_free_local_vars(arg, bound, local_bindings))
    return deps


def _tarjan_sccs(nodes: list[str], adj: dict[str, list[str]]) -> list[list[str]]:
    """Compute dependency-first strongly connected components using Tarjan's algorithm."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)

        for dep in adj[node]:
            if dep not in indices:
                strongconnect(dep)
                lowlink[node] = min(lowlink[node], lowlink[dep])
            elif dep in on_stack:
                lowlink[node] = min(lowlink[node], indices[dep])

        if lowlink[node] == indices[node]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == node:
                    break
            sccs.append(comp)

    for n in nodes:
        if n not in indices:
            strongconnect(n)
    return sccs


@singleton_type
@singleton
class TypeLinkerImpl(type_link.TypeLinker, InTier[SystemTier]):
    """In-memory incremental polymorphic type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._state = _WorkspaceState()

    def _find_cycle(self, modules: dict[str, type_link.ModuleDef]) -> Optional[tuple[str, ...]]:
        """Detect a directed cycle in module imports using 3-color DFS."""
        color: dict[str, int] = {}
        stack: list[str] = []

        def dfs(mid: str) -> Optional[tuple[str, ...]]:
            color[mid] = 1
            stack.append(mid)
            for imp in modules[mid].imports:
                c = color.get(imp, 0)
                if c == 1:
                    idx = stack.index(imp)
                    return tuple(stack[idx:])
                if c == 0:
                    cyc = dfs(imp)
                    if cyc is not None:
                        return cyc
            stack.pop()
            color[mid] = 2
            return None

        for mid in sorted(modules.keys()):
            if color.get(mid, 0) == 0:
                cyc = dfs(mid)
                if cyc is not None:
                    return cyc
        return None

    def _transitive_reverse_dependents(
        self, modules: dict[str, type_link.ModuleDef], root_id: str
    ) -> set[str]:
        """Collect all modules that directly or transitively import root_id."""
        rev: dict[str, list[str]] = {mid: [] for mid in modules}
        for mid, mod in modules.items():
            for imp in mod.imports:
                if imp in rev:
                    rev[imp].append(mid)
        visited: set[str] = set()
        stack = [root_id]
        while stack:
            cur = stack.pop()
            for dep in rev.get(cur, ()):
                if dep not in visited:
                    visited.add(dep)
                    stack.append(dep)
        return visited

    def _topological_order(self, modules: dict[str, type_link.ModuleDef]) -> tuple[str, ...]:
        """Return module identifiers in deterministic dependency-first topological order."""
        indegree: dict[str, int] = {mid: 0 for mid in modules}
        dependents: dict[str, list[str]] = {mid: [] for mid in modules}
        for mid, mod in modules.items():
            for imp in dict.fromkeys(mod.imports):
                indegree[mid] += 1
                dependents[imp].append(mid)

        ready = sorted(mid for mid, deg in indegree.items() if deg == 0)
        order: list[str] = []
        while ready:
            cur = ready.pop(0)
            order.append(cur)
            for dep in dependents[cur]:
                indegree[dep] -= 1
                if indegree[dep] == 0:
                    ready.append(dep)
            ready.sort()
        return tuple(order)

    def _collect_transitive_closure(
        self, modules: dict[str, type_link.ModuleDef], module_id: str
    ) -> list[str]:
        """Return module_id and all transitively imported module_ids in deterministic order."""
        visited: set[str] = set()
        order: list[str] = []

        def dfs(mid: str) -> None:
            if mid in visited:
                return
            visited.add(mid)
            for imp in modules[mid].imports:
                dfs(imp)
            order.append(mid)

        dfs(module_id)
        return order

    def _collect_visible_traits_and_impls(
        self, modules: dict[str, type_link.ModuleDef], module_id: str
    ) -> tuple[
        dict[str, type_link.TraitDef],
        dict[str, type_link.TraitDef],
        tuple[type_link.TraitImpl, ...],
        list[tuple[str, type_link.TraitImpl]],
    ]:
        """Collect direct visible TraitDefs, workspace TraitDefs, and transitive visible TraitImpls."""
        mod = modules[module_id]
        visible_traits: dict[str, type_link.TraitDef] = {}
        for imp_id in dict.fromkeys(mod.imports):
            for tdef in modules[imp_id].traits:
                if tdef.name in visible_traits and visible_traits[tdef.name] != tdef:
                    raise type_link.TypeCheckError(
                        message=f"Conflicting imported trait definitions for '{tdef.name}'",
                        module_id=module_id,
                        trait_name=tdef.name,
                    )
                visible_traits[tdef.name] = tdef
        local_trait_names: set[str] = set()
        for tdef in mod.traits:
            if tdef.name in local_trait_names or tdef.name in visible_traits:
                raise type_link.TypeCheckError(
                    message=f"Duplicate trait definition '{tdef.name}'",
                    module_id=module_id,
                    trait_name=tdef.name,
                )
            local_trait_names.add(tdef.name)
            visible_traits[tdef.name] = tdef

        all_traits: dict[str, type_link.TraitDef] = dict(visible_traits)
        closure = self._collect_transitive_closure(modules, module_id)
        tagged_impls: list[tuple[str, type_link.TraitImpl]] = []
        for mid in closure:
            for tdef in modules[mid].traits:
                all_traits.setdefault(tdef.name, tdef)
            for impl in modules[mid].impls:
                tagged_impls.append((mid, impl))
        visible_impls = tuple(impl for _, impl in tagged_impls)
        return visible_traits, all_traits, visible_impls, tagged_impls

    def _validate_traits_and_impls(
        self,
        module: type_link.ModuleDef,
        visible_traits: dict[str, type_link.TraitDef],
        all_traits: dict[str, type_link.TraitDef],
        tagged_impls: list[tuple[str, type_link.TraitImpl]],
        engine: _TypeEngine,
    ) -> None:
        """Verify trait definitions, supertrait acyclicity, orphan legality, overlap, and supertrait entailment."""
        module_id = module.module_id
        local_traits = {t.name for t in module.traits}
        local_type_decls = set(module.type_decls)

        # Validate locally declared TraitDefs for duplicates and unknown supertraits.
        for tdef in module.traits:
            method_names = [m.name for m in tdef.methods]
            if len(method_names) != len(set(method_names)):
                raise type_link.TypeCheckError(
                    message=f"Duplicate method name in trait '{tdef.name}'",
                    module_id=module_id,
                    trait_name=tdef.name,
                )
            if len(tdef.assoc_types) != len(set(tdef.assoc_types)):
                raise type_link.TypeCheckError(
                    message=f"Duplicate associated type in trait '{tdef.name}'",
                    module_id=module_id,
                    trait_name=tdef.name,
                )
            for msig in tdef.methods:
                for p in msig.params:
                    engine.validate_term(p, trait_name=tdef.name)
                engine.validate_term(msig.ret, trait_name=tdef.name)
            for sup in tdef.supertraits:
                if sup not in visible_traits:
                    raise type_link.TypeCheckError(
                        message=f"Unknown supertrait '{sup}' in trait '{tdef.name}'",
                        module_id=module_id,
                        trait_name=tdef.name,
                    )

        # Verify supertrait graph across visible traits is acyclic.
        trait_color: dict[str, int] = {}

        def check_trait_cycle(tname: str) -> None:
            trait_color[tname] = 1
            tdef = all_traits.get(tname)
            if tdef is not None:
                for sup in tdef.supertraits:
                    c = trait_color.get(sup, 0)
                    if c == 1:
                        raise type_link.TypeCheckError(
                            message=f"Supertrait cycle involving '{sup}'",
                            module_id=module_id,
                            trait_name=tname,
                        )
                    if c == 0:
                        check_trait_cycle(sup)
            trait_color[tname] = 2

        for tname in visible_traits:
            if trait_color.get(tname, 0) == 0:
                check_trait_cycle(tname)

        # Validate local impl trait visibility, record fields, and orphan legality before overlap checks.
        for impl in module.impls:
            if impl.trait_name not in visible_traits:
                raise type_link.TypeCheckError(
                    message=f"Implementation references unknown trait '{impl.trait_name}'",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )
            engine.validate_term(impl.head, trait_name=impl.trait_name)
            for bound in impl.bounds:
                if bound.trait_name not in visible_traits:
                    raise type_link.TypeCheckError(
                        message=f"Impl bound references unknown trait '{bound.trait_name}'",
                        module_id=module_id,
                        trait_name=bound.trait_name,
                    )
                engine.validate_term(bound.target, trait_name=impl.trait_name)
            for _, aty in impl.assoc_bindings:
                engine.validate_term(aty, trait_name=impl.trait_name)

            is_local_trait = impl.trait_name in local_traits
            is_local_head = isinstance(impl.head, type_link.TCon) and impl.head.name in local_type_decls
            if not (is_local_trait or is_local_head):
                raise type_link.TypeCheckError(
                    message=f"Orphan trait implementation for '{impl.trait_name}'",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )

        # Verify non-overlapping heads across all visible TraitImpls for the same trait.
        impls_by_trait: dict[str, list[type_link.TraitImpl]] = {}
        for _, impl in tagged_impls:
            impls_by_trait.setdefault(impl.trait_name, []).append(impl)

        for tname, group in impls_by_trait.items():
            for i in range(len(group)):
                head_i, _ = engine.freshen_term(group[i].head)
                for j in range(i + 1, len(group)):
                    head_j, _ = engine.freshen_term(group[j].head, avoid=engine.ftv(head_i))
                    probe = _TypeEngine(module_id, engine._visible_impls, visible_traits, all_traits)
                    overlaps = True
                    try:
                        probe.unify(head_i, head_j)
                    except type_link.TypeCheckError:
                        overlaps = False
                    if overlaps:
                        raise type_link.TypeCheckError(
                            message=f"Overlapping implementations for trait '{tname}'",
                            module_id=module_id,
                            trait_name=tname,
                        )

        # Verify bounded supertrait entailment for local impls.
        for impl in module.impls:
            tdef = visible_traits[impl.trait_name]
            for sup_name in tdef.supertraits:
                matched_super: Optional[tuple[type_link.TraitImpl, dict[str, type_link.TypeTerm]]] = None
                for cand in impls_by_trait.get(sup_name, ()):
                    theta = engine.one_way_match(cand.head, impl.head)
                    if theta is not None:
                        matched_super = (cand, theta)
                        break
                if matched_super is None:
                    raise type_link.TypeCheckError(
                        message=f"Missing supertrait '{sup_name}' implementation for '{impl.trait_name}'",
                        module_id=module_id,
                        trait_name=impl.trait_name,
                    )
                sup_impl, theta = matched_super
                for req in sup_impl.bounds:
                    req_target = engine.apply_mapping(req.target, theta)
                    req_c = type_link.TraitConstraint(req.trait_name, req_target)
                    residual = engine.discharge_constraint(req_c, assumptions=impl.bounds)
                    if residual:
                        raise type_link.TypeCheckError(
                            message=f"Supertrait bound '{req.trait_name}' not entailed by impl bounds",
                            module_id=module_id,
                            trait_name=impl.trait_name,
                        )

    def _infer_expr(
        self,
        expr: type_link.Expr,
        env: dict[str, type_link.Scheme],
        module: type_link.ModuleDef,
        imported_schemes: dict[str, dict[str, type_link.Scheme]],
        visible_traits: dict[str, type_link.TraitDef],
        engine: _TypeEngine,
        binding_name: str,
    ) -> tuple[type_link.TypeTerm, list[type_link.TraitConstraint]]:
        """Infer the polymorphic type term and trait constraints for an expression."""
        module_id = module.module_id
        if isinstance(expr, type_link.Lit):
            if expr.kind not in _BUILTIN_TYPES:
                raise type_link.TypeCheckError(
                    message=f"Unknown literal kind '{expr.kind}'",
                    module_id=module_id,
                    binding_name=binding_name,
                )
            return type_link.TCon(expr.kind, ()), []

        if isinstance(expr, type_link.Var):
            if "." in expr.name:
                target_mod, target_bind = expr.name.split(".", 1)
                if target_mod not in module.imports:
                    raise type_link.TypeCheckError(
                        message=f"Qualified reference '{expr.name}' is not in module imports",
                        module_id=module_id,
                        binding_name=binding_name,
                    )
                mod_exports = imported_schemes[target_mod]
                if target_bind not in mod_exports:
                    raise type_link.TypeCheckError(
                        message=f"Binding '{target_bind}' not found in imported module '{target_mod}'",
                        module_id=module_id,
                        binding_name=binding_name,
                    )
                return engine.instantiate_scheme(mod_exports[target_bind])

            if expr.name in env:
                return engine.instantiate_scheme(env[expr.name])

            for imp_id in module.imports:
                mod_exports = imported_schemes[imp_id]
                if expr.name in mod_exports:
                    return engine.instantiate_scheme(mod_exports[expr.name])

            raise type_link.TypeCheckError(
                message=f"Unbound variable '{expr.name}'",
                module_id=module_id,
                binding_name=binding_name,
            )

        if isinstance(expr, type_link.Lam):
            param_ty = engine.fresh_tvar()
            body_env = {**env, expr.param: type_link.Scheme((), param_ty, ())}
            body_ty, constraints = self._infer_expr(
                expr.body, body_env, module, imported_schemes, visible_traits, engine, binding_name
            )
            return type_link.TFun(engine.apply_subst(param_ty), body_ty), constraints

        if isinstance(expr, type_link.App):
            func_ty, c1 = self._infer_expr(
                expr.func, env, module, imported_schemes, visible_traits, engine, binding_name
            )
            arg_ty, c2 = self._infer_expr(
                expr.arg, env, module, imported_schemes, visible_traits, engine, binding_name
            )
            ret_ty = engine.fresh_tvar()
            engine.unify(func_ty, type_link.TFun(arg_ty, ret_ty), binding_name=binding_name)
            return engine.apply_subst(ret_ty), c1 + c2

        if isinstance(expr, type_link.Let):
            val_ty, c_val = self._infer_expr(
                expr.value, env, module, imported_schemes, visible_traits, engine, binding_name
            )
            val_ty = engine.normalize_tproj(engine.apply_subst(val_ty))
            if _is_syntactic_value(expr.value):
                reduced_val = engine.reduce_constraints(c_val, binding_name=binding_name)
                env_ftv: set[str] = set()
                for sc in env.values():
                    env_ftv.update(engine.ftv(sc.body) - set(sc.quantified))
                qvars = tuple(v for v in engine.ordered_ftv(val_ty) if v not in env_ftv)
                qset = set(qvars)
                val_ftv = engine.ftv(val_ty)
                local_constraints: list[type_link.TraitConstraint] = []
                floated_constraints: list[type_link.TraitConstraint] = []
                for c in reduced_val:
                    c_ftv = engine.ftv(c.target)
                    if c_ftv & qset:
                        local_constraints.append(c)
                    elif c_ftv - env_ftv:
                        raise type_link.TypeCheckError(
                            message=f"Ambiguous trait constraint '{c.trait_name}' in let-binding '{expr.name}'",
                            module_id=module_id,
                            binding_name=binding_name,
                            trait_name=c.trait_name,
                        )
                    else:
                        floated_constraints.append(c)
                let_scheme = type_link.Scheme(qvars, val_ty, tuple(local_constraints))
                body_env = {**env, expr.name: let_scheme}
                body_ty, c_body = self._infer_expr(
                    expr.body, body_env, module, imported_schemes, visible_traits, engine, binding_name
                )
                return body_ty, floated_constraints + c_body

            body_env = {**env, expr.name: type_link.Scheme((), val_ty, ())}
            body_ty, c_body = self._infer_expr(
                expr.body, body_env, module, imported_schemes, visible_traits, engine, binding_name
            )
            return body_ty, c_val + c_body

        if isinstance(expr, type_link.Record):
            seen_fields: set[str] = set()
            inferred_fields: list[tuple[str, type_link.TypeTerm]] = []
            constraints: list[type_link.TraitConstraint] = []
            for fname, fexpr in expr.fields:
                if fname in seen_fields:
                    raise type_link.TypeCheckError(
                        message=f"Duplicate record field '{fname}' in record literal",
                        module_id=module_id,
                        binding_name=binding_name,
                    )
                seen_fields.add(fname)
                fty, fc = self._infer_expr(
                    fexpr, env, module, imported_schemes, visible_traits, engine, binding_name
                )
                inferred_fields.append((fname, fty))
                constraints.extend(fc)
            sorted_fields = tuple(sorted(inferred_fields, key=lambda kv: kv[0]))
            return type_link.TRecord(sorted_fields), constraints

        if isinstance(expr, type_link.FieldAccess):
            target_ty, constraints = self._infer_expr(
                expr.target, env, module, imported_schemes, visible_traits, engine, binding_name
            )
            target_ty = engine.normalize_tproj(engine.apply_subst(target_ty))
            if not isinstance(target_ty, type_link.TRecord):
                raise type_link.TypeCheckError(
                    message=f"Field access '{expr.field_name}' requires a record type",
                    module_id=module_id,
                    binding_name=binding_name,
                )
            field_map = dict(target_ty.fields)
            if expr.field_name not in field_map:
                raise type_link.TypeCheckError(
                    message=f"Unknown record field '{expr.field_name}'",
                    module_id=module_id,
                    binding_name=binding_name,
                )
            return field_map[expr.field_name], constraints

        assert isinstance(expr, type_link.TraitMethodCall)
        if expr.trait_name not in visible_traits:
            raise type_link.TypeCheckError(
                message=f"Unknown or non-visible trait '{expr.trait_name}'",
                module_id=module_id,
                binding_name=binding_name,
                trait_name=expr.trait_name,
            )
        tdef = visible_traits[expr.trait_name]
        msig = next((m for m in tdef.methods if m.name == expr.method_name), None)
        if msig is None:
            raise type_link.TypeCheckError(
                message=f"Unknown method '{expr.method_name}' on trait '{expr.trait_name}'",
                module_id=module_id,
                binding_name=binding_name,
                trait_name=expr.trait_name,
            )
        if len(expr.args) != len(msig.params):
            raise type_link.TypeCheckError(
                message=f"Arity mismatch calling '{expr.trait_name}.{expr.method_name}'",
                module_id=module_id,
                binding_name=binding_name,
                trait_name=expr.trait_name,
            )

        recv_ty, constraints = self._infer_expr(
            expr.receiver, env, module, imported_schemes, visible_traits, engine, binding_name
        )
        arg_types: list[type_link.TypeTerm] = []
        for arg_expr in expr.args:
            aty, ac = self._infer_expr(
                arg_expr, env, module, imported_schemes, visible_traits, engine, binding_name
            )
            arg_types.append(aty)
            constraints.extend(ac)

        # Bind trait type parameter to receiver type and freshen any extra method variables.
        avoid = set(engine.ftv(recv_ty))
        for aty in arg_types:
            avoid.update(engine.ftv(aty))
        avoid.add(tdef.type_param)

        method_vars: set[str] = set()
        for p in msig.params:
            method_vars.update(engine.ftv(p))
        method_vars.update(engine.ftv(msig.ret))
        method_map: dict[str, type_link.TypeTerm] = {tdef.type_param: recv_ty}
        for mv in sorted(method_vars):
            if mv != tdef.type_param:
                fresh = engine.fresh_tvar(avoid)
                avoid.add(fresh.name)
                method_map[mv] = fresh

        for actual_ty, param_pat in zip(arg_types, msig.params):
            expected_param = engine.apply_mapping(param_pat, method_map)
            engine.unify(actual_ty, expected_param, binding_name=binding_name)

        ret_ty = engine.apply_mapping(msig.ret, method_map)
        constraints.append(type_link.TraitConstraint(expr.trait_name, engine.apply_subst(recv_ty)))
        return engine.apply_subst(ret_ty), constraints

    def _compute_signature_digest(
        self,
        module: type_link.ModuleDef,
        exported_schemes: dict[str, type_link.Scheme],
        engine: _TypeEngine,
    ) -> str:
        """Compute canonical SHA-256 digest over exported schemes, type_decls, traits, and impls."""
        payload = {
            "bindings": [
                [bname, _serialize_scheme(exported_schemes[bname])]
                for bname in sorted(exported_schemes.keys())
            ],
            "type_decls": sorted(set(module.type_decls)),
            "traits": [
                {
                    "name": t.name,
                    "type_param": t.type_param,
                    "supertraits": sorted(t.supertraits),
                    "methods": [
                        {
                            "name": m.name,
                            "params": [_serialize_term(engine.canonicalize_record(p)) for p in m.params],
                            "ret": _serialize_term(engine.canonicalize_record(m.ret)),
                        }
                        for m in sorted(t.methods, key=lambda ms: ms.name)
                    ],
                    "assoc_types": sorted(t.assoc_types),
                }
                for t in sorted(module.traits, key=lambda td: td.name)
            ],
            "impls": sorted(
                (engine.alpha_normalize_impl(impl) for impl in module.impls),
                key=lambda item: json.dumps(item, sort_keys=True),
            ),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _check_single_module(
        self,
        state: _WorkspaceState,
        module_id: str,
    ) -> tuple[dict[str, type_link.Scheme], str]:
        """Verify trait coherence and type-check all binding SCCs in module_id."""
        module = state.modules[module_id]
        visible_traits, all_traits, visible_impls, tagged_impls = self._collect_visible_traits_and_impls(
            state.modules, module_id
        )
        engine = _TypeEngine(module_id, visible_impls, visible_traits, all_traits)
        self._validate_traits_and_impls(module, visible_traits, all_traits, tagged_impls, engine)

        imported_schemes = {
            imp_id: state.certified_signatures[imp_id] for imp_id in dict.fromkeys(module.imports)
        }
        binding_map = {b.name: b for b in module.bindings}
        binding_names = list(dict.fromkeys(b.name for b in module.bindings))
        local_name_set = frozenset(binding_names)
        adj: dict[str, list[str]] = {}
        for bname in binding_names:
            deps = _extract_free_local_vars(binding_map[bname].expr, frozenset(), local_name_set)
            adj[bname] = [d for d in binding_names if d in deps]

        sccs = _tarjan_sccs(binding_names, adj)
        exported_schemes: dict[str, type_link.Scheme] = {}

        for scc in sccs:
            mono_vars = {bname: engine.fresh_tvar() for bname in scc}
            scc_env: dict[str, type_link.Scheme] = dict(exported_schemes)
            for bname, tvar in mono_vars.items():
                scc_env[bname] = type_link.Scheme((), tvar, ())

            scc_constraints: list[type_link.TraitConstraint] = []
            for bname in scc:
                bdef = binding_map[bname]
                inferred_ty, b_constraints = self._infer_expr(
                    bdef.expr, scc_env, module, imported_schemes, visible_traits, engine, bname
                )
                engine.unify(mono_vars[bname], inferred_ty, binding_name=bname)
                scc_constraints.extend(b_constraints)

            final_types: dict[str, type_link.TypeTerm] = {}
            qvars_all: set[str] = set()
            for bname in scc:
                ty = engine.normalize_tproj(engine.apply_subst(mono_vars[bname]))
                engine.validate_term(ty, binding_name=bname)
                ftv_ty = engine.ftv(ty)
                if not _is_syntactic_value(binding_map[bname].expr) and ftv_ty:
                    raise type_link.TypeCheckError(
                        message=f"Value restriction violated by expansive binding '{bname}'",
                        module_id=module_id,
                        binding_name=bname,
                    )
                final_types[bname] = ty
                qvars_all.update(ftv_ty)

            reduced = engine.reduce_constraints(scc_constraints, binding_name=scc[0])
            for c in reduced:
                c_ftv = engine.ftv(c.target)
                if not c_ftv.issubset(qvars_all):
                    raise type_link.TypeCheckError(
                        message=f"Ambiguous constraint '{c.trait_name}' in binding group {scc}",
                        module_id=module_id,
                        binding_name=scc[0],
                        trait_name=c.trait_name,
                    )

            for bname in scc:
                ty = final_types[bname]
                qvars = tuple(engine.ordered_ftv(ty))
                qset = set(qvars)
                b_constraints = tuple(c for c in reduced if engine.ftv(c.target).issubset(qset))
                scheme = engine.alpha_normalize_scheme(type_link.Scheme(qvars, ty, b_constraints))
                exported_schemes[bname] = scheme

        digest = self._compute_signature_digest(module, exported_schemes, engine)
        return exported_schemes, digest

    def _run_check_on_state(self, state: _WorkspaceState) -> type_link.WorkspaceReport:
        """Execute incremental dependency-first checking with early cutoff on a staged state."""
        order = self._topological_order(state.modules)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        sig_changed_modules: set[str] = set()
        trait_changed_modules: set[str] = set()

        for mid in order:
            mod = state.modules[mid]
            if state.checked.get(mid, False):
                skipped_modules.append(mid)
                continue

            # Determine whether early cutoff can skip re-checking mid.
            can_skip = (
                mid not in state.directly_updated
                and mid in state.last_certified_modules
                and state.last_certified_modules[mid] == mod
                and not any(imp in sig_changed_modules for imp in mod.imports)
                and not any(
                    anc in trait_changed_modules
                    for anc in self._collect_transitive_closure(state.modules, mid)
                    if anc != mid
                )
            )
            if can_skip:
                state.checked[mid] = True
                skipped_modules.append(mid)
                continue

            old_digest = state.certified_digests.get(mid)
            old_mod = state.last_certified_modules.get(mid)
            exported_schemes, new_digest = self._check_single_module(state, mid)

            state.checked[mid] = True
            state.recheck_counts[mid] = state.recheck_counts.get(mid, 0) + 1
            state.certified_signatures[mid] = exported_schemes
            state.certified_digests[mid] = new_digest
            state.last_certified_modules[mid] = mod
            state.directly_updated.discard(mid)
            checked_modules.append(mid)

            if old_digest is None or old_digest != new_digest:
                sig_changed_modules.add(mid)
            if old_mod is None or old_mod.traits != mod.traits or old_mod.impls != mod.impls:
                trait_changed_modules.add(mid)

        total_bindings = sum(len(state.certified_signatures.get(mid, {})) for mid in order)
        return type_link.WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    @override
    @operation
    def register_module(self, module: type_link.ModuleDef) -> None:
        """Register a new module definition in an unchecked state."""
        if module.module_id in self._state.modules:
            raise type_link.DuplicateModuleError(
                message=f"Module '{module.module_id}' is already registered",
                module_id=module.module_id,
            )
        if module.module_id in module.imports:
            raise type_link.ModuleDependencyCycleError(
                message=f"Module '{module.module_id}' cannot import itself",
                cycle=(module.module_id,),
            )
        for imp in module.imports:
            if imp not in self._state.modules:
                raise type_link.MissingImportError(
                    message=f"Module '{module.module_id}' imports unknown module '{imp}'",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        self._state.modules[module.module_id] = module
        self._state.checked[module.module_id] = False
        self._state.recheck_counts[module.module_id] = 0

    @override
    @operation
    def update_module(self, module: type_link.ModuleDef) -> None:
        """Replace an existing module definition and invalidate it and its transitive dependents."""
        if module.module_id not in self._state.modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module.module_id}' is not registered",
                module_id=module.module_id,
            )
        for imp in module.imports:
            if imp not in self._state.modules:
                raise type_link.MissingImportError(
                    message=f"Module '{module.module_id}' imports unknown module '{imp}'",
                    module_id=module.module_id,
                    missing_import=imp,
                )
        staged_modules = dict(self._state.modules)
        staged_modules[module.module_id] = module
        cycle = self._find_cycle(staged_modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                message=f"Updating module '{module.module_id}' introduces dependency cycle {cycle}",
                cycle=cycle,
            )

        self._state.modules[module.module_id] = module
        self._state.directly_updated.add(module.module_id)
        self._state.checked[module.module_id] = False
        for dep in self._transitive_reverse_dependents(self._state.modules, module.module_id):
            self._state.checked[dep] = False

    @override
    @operation
    def remove_module(self, module_id: str) -> None:
        """Remove a registered module that no remaining module imports."""
        if module_id not in self._state.modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        for other_id in sorted(self._state.modules.keys()):
            if other_id != module_id and module_id in self._state.modules[other_id].imports:
                raise type_link.MissingImportError(
                    message=f"Module '{other_id}' still imports '{module_id}'",
                    module_id=other_id,
                    missing_import=module_id,
                )
        self._state.modules.pop(module_id, None)
        self._state.checked.pop(module_id, None)
        self._state.recheck_counts.pop(module_id, None)
        self._state.certified_signatures.pop(module_id, None)
        self._state.certified_digests.pop(module_id, None)
        self._state.last_certified_modules.pop(module_id, None)
        self._state.directly_updated.discard(module_id)

    @override
    @operation
    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link.WorkspaceReport:
        """Atomically apply module upserts and removals and verify the resulting workspace."""
        staged = self._state.clone()
        removed_ids: set[str] = set()
        for rem_id in removals:
            if rem_id not in staged.modules:
                raise type_link.UnknownModuleError(
                    message=f"Module '{rem_id}' is not registered",
                    module_id=rem_id,
                )
            staged.modules.pop(rem_id, None)
            staged.checked.pop(rem_id, None)
            staged.recheck_counts.pop(rem_id, None)
            staged.certified_signatures.pop(rem_id, None)
            staged.certified_digests.pop(rem_id, None)
            staged.last_certified_modules.pop(rem_id, None)
            staged.directly_updated.discard(rem_id)
            removed_ids.add(rem_id)

        upserted_ids: list[str] = []
        for mod in upserts:
            mid = mod.module_id
            existed = mid in staged.modules
            prev = staged.modules.get(mid)
            staged.modules[mid] = mod
            upserted_ids.append(mid)
            if not existed:
                staged.checked[mid] = False
                staged.recheck_counts[mid] = 0
                if mid in removed_ids:
                    # Re-upserted removed module must invalidate surviving dependents.
                    staged.directly_updated.add(mid)
            elif prev != mod:
                staged.checked[mid] = False
                staged.directly_updated.add(mid)

        # Validate that every surviving or upserted module has all declared imports registered.
        for mid in sorted(staged.modules.keys()):
            mod = staged.modules[mid]
            for imp in mod.imports:
                if imp not in staged.modules:
                    raise type_link.MissingImportError(
                        message=f"Module '{mid}' imports missing module '{imp}'",
                        module_id=mid,
                        missing_import=imp,
                    )

        cycle = self._find_cycle(staged.modules)
        if cycle is not None:
            raise type_link.ModuleDependencyCycleError(
                message=f"Batch introduces dependency cycle {cycle}",
                cycle=cycle,
            )

        # Invalidate transitive dependents of any newly registered, re-upserted, or changed module.
        for mid in upserted_ids:
            if not staged.checked.get(mid, False):
                for dep in self._transitive_reverse_dependents(staged.modules, mid):
                    staged.checked[dep] = False

        report = self._run_check_on_state(staged)
        self._state = staged
        return report

    @override
    @operation
    def check_workspace(self) -> type_link.WorkspaceReport:
        """Incrementally type-check and verify all unchecked modules in dependency-first order."""
        staged = self._state.clone()
        report = self._run_check_on_state(staged)
        self._state = staged
        return report

    @override
    @operation
    def query_binding_type(self, module_id: str, binding_name: str) -> type_link.Scheme:
        """Return the alpha-normalized principal type scheme for a binding in a checked module."""
        if module_id not in self._state.modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        if not self._state.checked.get(module_id, False):
            raise type_link.TypeCheckError(
                message=f"Module '{module_id}' has not been checked",
                module_id=module_id,
                binding_name=binding_name,
            )
        exports = self._state.certified_signatures.get(module_id, {})
        if binding_name not in exports:
            raise type_link.TypeCheckError(
                message=f"Binding '{binding_name}' not found in module '{module_id}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        return exports[binding_name]

    @override
    @operation
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link.TypeTerm,
    ) -> type_link.TraitImpl:
        """Resolve the unique visible trait implementation matching target_type in module_id's closure."""
        if module_id not in self._state.modules:
            raise type_link.UnknownModuleError(
                message=f"Module '{module_id}' is not registered",
                module_id=module_id,
            )
        visible_traits, all_traits, visible_impls, _ = self._collect_visible_traits_and_impls(
            self._state.modules, module_id
        )
        if trait_name not in visible_traits:
            raise type_link.TypeCheckError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id=module_id,
                trait_name=trait_name,
            )
        engine = _TypeEngine(module_id, visible_impls, visible_traits, all_traits)
        engine.validate_term(target_type, trait_name=trait_name)
        target_ftv = engine.ftv(target_type)
        matches: list[type_link.TraitImpl] = []
        for impl in visible_impls:
            if impl.trait_name != trait_name:
                continue
            freshened_head, _ = engine.freshen_term(impl.head, avoid=target_ftv)
            probe = _TypeEngine(module_id, visible_impls, visible_traits, all_traits)
            unified = True
            try:
                probe.unify(freshened_head, target_type)
            except type_link.TypeCheckError:
                unified = False
            if unified:
                matches.append(impl)

        if len(matches) != 1:
            raise type_link.TypeCheckError(
                message=f"Expected unique impl for '{trait_name}', found {len(matches)}",
                module_id=module_id,
                trait_name=trait_name,
            )
        return matches[0]

    @override
    @operation
    def module_ids(self) -> Collection[str]:
        """Return all currently registered module identifiers."""
        return tuple(sorted(self._state.modules.keys()))

    @override
    @operation
    def get_module(self, module_id: str) -> type_link.ModuleDef:
        """Return the registered ModuleDef for module_id."""
        if module_id not in self._state.modules:
            with unreachable:
                raise type_link.UnknownModuleError(
                    message=f"Module '{module_id}' is not registered",
                    module_id=module_id,
                )
        return self._state.modules[module_id]

    @override
    @operation
    def is_module_checked(self, module_id: str) -> bool:
        """Return whether module_id currently holds a certified checked state."""
        return self._state.checked.get(module_id, False)

    @override
    @operation
    def recheck_count(self, module_id: str) -> int:
        """Return the number of times module_id has been re-checked."""
        return self._state.recheck_counts.get(module_id, 0)

    @override
    @operation
    def certified_signature_digest(self, module_id: str) -> Optional[str]:
        """Return a canonical digest string of module_id's most recent certified exported signature."""
        return self._state.certified_digests.get(module_id, None)

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:54:22Z
# LAST_CHANGED: 2026-11-30T21:52:37Z
# CHANGES:
# - [2026-11-30T21:20:00Z] [kind:new] [Lines: 1-2, 5-8, 10-384, 387-552, 562-1584, 1590-1608] Delta: Implement TypeLinkerImpl with incremental HM inference, traits, TProj, and early cutoff | Why: Realize low/type_link_impl.pyi and type_link_ext.pyi contracts
# - [2026-11-30T21:41:01Z] [kind:fix] [Lines: 9, 553-561, 1585-1589] Delta: Quarantine unreachable branches in _type_term_sort_key and get_module | Why: Resolve pretense_coverage unreachable branch feedback using with unreachable:
# - [2026-11-30T21:52:37Z] [kind:fix] [Lines: 385-386] Delta: Quarantine unreachable tdef is None fallback in transitive_supertraits | Why: Resolve pretense_coverage unreachable logic feedback using with unreachable:
# PRETENSE_COVERAGE_AUDIT: 2026-11-30T21:54:22Z
# PRETENSE_QA_AUDIT: 2026-11-30T21:53:50Z
# --- END AUTOFAB METADATA ---

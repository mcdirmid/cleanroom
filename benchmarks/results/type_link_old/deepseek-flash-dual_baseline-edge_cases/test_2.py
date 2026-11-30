"""Unit tests for the incremental Hindley-Milner type linker implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from type_link_old.lib_a import type_link_old as type_link_old_module
from type_link_old.lib_a import type_link_old_impl as type_link_old_impl_module
from type_link_old.lib_a.type_link_old import (
    App,
    BindingDef,
    DuplicateModuleError,
    FieldAccess,
    Lam,
    Let,
    Lit,
    MethodSig,
    MissingImportError,
    ModuleDef,
    ModuleDependencyCycleError,
    Record,
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitConstraint,
    TraitCoherenceError,
    TraitDef,
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    Var,
)

TraitImplementation = type_link_old_module.TraitImpl
TargetTypeLinker = type_link_old_impl_module.TypeLinkerImpl


INT = TCon("Int", ())
BOOL = TCon("Bool", ())
STRING = TCon("String", ())



def _lit(kind: str = "Int") -> Lit:
    """Build a scalar literal expression of the given type constructor."""
    return Lit(kind)


def _trait(
    name: str,
    type_param: str = "a",
    supertraits: tuple[str, ...] = (),
    methods: tuple[MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
) -> TraitDef:
    """Build a trait declaration with the given members."""
    return TraitDef(name, type_param, supertraits, methods, assoc_types)


def _method(name: str, params: tuple[TypeTerm, ...] = (), ret: TypeTerm = INT) -> MethodSig:
    """Build a method signature."""
    return MethodSig(name, params, ret)


def _impl(
    trait_name: str,
    head: TypeTerm,
    bounds: tuple[TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, TypeTerm], ...] = (),
) -> TraitImplementation:
    """Build a trait implementation."""
    return TraitImplementation(trait_name, head, bounds, assoc_bindings)


def _module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[TraitDef, ...] = (),
    impls: tuple[TraitImplementation, ...] = (),
    bindings: tuple[BindingDef, ...] = (),
) -> ModuleDef:
    """Build a module definition."""
    return ModuleDef(module_id, imports, type_decls, traits, impls, bindings)


def _impl_bound_chain(
    length: int,
) -> tuple[tuple[TraitDef, ...], tuple[TraitImplementation, ...]]:
    """Build a well-founded chain of length trait implementations over ground bounds."""
    traits = (_trait("T0", methods=(_method("m", ret=INT),)),) + tuple(
        _trait(f"T{index}") for index in range(1, length)
    )
    impls: list[TraitImplementation] = [
        _impl("T0", TCon("Box", ()), bounds=(TraitConstraint("T1", TCon("Marker", ())),))
    ]
    impls.extend(
        _impl(
            f"T{index}",
            TCon("Marker", ()),
            bounds=(TraitConstraint(f"T{index + 1}", TCon("Marker", ())),),
        )
        for index in range(1, length - 1)
    )
    impls.append(_impl(f"T{length - 1}", TCon("Marker", ())))
    return traits, tuple(impls)


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit tests for the type linker service."""

    target = TargetTypeLinker

    # [slug:type_link_old_impl.register.init_state]
    def test_register_module_records_unchecked_state(self) -> None:
        """Verify registration records an unchecked module with a zero re-check count."""
        module = _module("a")
        self.sut.register_module(module)
        # [slug:type_link_old.register.ok]
        self.assertEqual(self.sut.module_ids(), ("a",))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)
        self.assertEqual(self.sut.get_module("a"), module)

    # [slug:type_link_old.register.duplicate]
    def test_register_duplicate_module_raises(self) -> None:
        """Verify duplicate module registration is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(_module("a"))

    # [slug:type_link_old.register.self_cycle]
    def test_register_self_import_raises(self) -> None:
        """Verify a self import is rejected as a dependency cycle."""
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.register_module(_module("a", imports=("a",)))

    # [slug:type_link_old.register.missing_import]
    def test_register_missing_import_raises(self) -> None:
        """Verify an import of an unregistered module is rejected."""
        with self.assertRaises(MissingImportError):
            self.sut.register_module(_module("a", imports=("missing",)))

    def test_register_preserves_existing_checked_module(self) -> None:
        """Verify registering a second module does not disturb certified state."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.check_workspace()
        self.sut.register_module(_module("b"))
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.update.unknown]
    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(_module("a"))

    # [slug:type_link_old.update.missing_import]
    def test_update_missing_import_raises(self) -> None:
        """Verify updating with an unregistered import is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(MissingImportError):
            self.sut.update_module(_module("a", imports=("missing",)))

    # [slug:type_link_old_impl.update.preserve_on_error]
    def test_update_cycle_raises(self) -> None:
        """Verify updating imports into a cycle is rejected."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        # [slug:type_link_old.update.cycle_rollback]
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(_module("a", imports=("b",)))

    # [slug:type_link_old.update.ok]
    def test_update_invalidates_direct_and_transitive_dependents(self) -> None:
        """Verify an update invalidates every module importing the updated module."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        self.sut.register_module(
            _module("c", imports=("b",), bindings=(BindingDef("z", Var("b.y")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(BindingDef("x", Lit("Bool")),)))
        # [slug:type_link_old_impl.inv.acyclic_dag]
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("c"))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("c", "z"), Scheme((), BOOL))

    # [slug:type_link_old.remove.unknown]
    def test_remove_unknown_module_raises(self) -> None:
        """Verify removing an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("a")

    # [slug:type_link_old.remove.imported]
    def test_remove_imported_module_raises(self) -> None:
        """Verify removing a module that is still imported is rejected."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(MissingImportError):
            self.sut.remove_module("a")

    # [slug:type_link_old.remove.ok]
    def test_remove_module_clears_registration(self) -> None:
        """Verify removing an unimported module clears it from the workspace."""
        self.sut.register_module(_module("a"))
        self.sut.remove_module("a")
        self.assertEqual(self.sut.module_ids(), ())
        self.assertFalse(self.sut.is_module_checked("a"))

    # [slug:type_link_old.check.ok]
    def test_check_workspace_reports_initial_and_clean_passes(self) -> None:
        """Verify a first pass checks all modules and a second pass skips all clean modules."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", bindings=(BindingDef("y", _lit()),)))
        first = self.sut.check_workspace()
        self.assertEqual(first.checked_modules, ("a", "b"))
        self.assertEqual(first.skipped_modules, ())
        self.assertEqual(first.total_bindings, 2)
        second = self.sut.check_workspace()
        self.assertEqual(second.checked_modules, ())
        self.assertEqual(second.skipped_modules, ("a", "b"))
        self.assertEqual(second.total_bindings, 0)

    # [slug:type_link_old_impl.check.early_cutoff]
    def test_check_workspace_early_cutoff_skips_unchanged_dependents(self) -> None:
        """Verify an alpha-equivalent upstream signature skips downstream dependents."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", Lam("p", Var("p"))),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(BindingDef("x", Lam("q", Var("q"))),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 1)

    def test_check_workspace_rechecks_dependents_when_signature_changes(self) -> None:
        """Verify a changed upstream signature forces downstream dependents to re-check."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(BindingDef("x", _lit("Bool")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(self.sut.recheck_count("b"), 2)

    # [slug:type_link_old.batch.commit_ok]
    def test_batch_registers_and_checks_modules(self) -> None:
        """Verify a batch upsert registers and certifies the resulting workspace."""
        report = self.sut.apply_workspace_batch(
            [
                _module("a", bindings=(BindingDef("x", _lit()),)),
                _module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)),
            ]
        )
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.total_bindings, 2)
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_batch_removes_unimported_module(self) -> None:
        """Verify a batch removal deletes an unimported module."""
        self.sut.apply_workspace_batch([_module("a"), _module("b")])
        report = self.sut.apply_workspace_batch([], removals=("b",))
        self.assertEqual(self.sut.module_ids(), ("a",))
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))

    # [slug:type_link_old.batch.removal_error]
    def test_batch_removal_unknown_raises(self) -> None:
        """Verify a batch removal of an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch([], removals=("missing",))

    # [slug:type_link_old.batch.removal_error]
    def test_batch_removal_imported_raises(self) -> None:
        """Verify a batch removal of an imported module is rejected."""
        self.sut.apply_workspace_batch([_module("a"), _module("b", imports=("a",))])
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch([], removals=("a",))

    # [slug:type_link_old.batch.missing_import]
    def test_batch_missing_import_raises(self) -> None:
        """Verify a batch upsert with an unregistered import is rejected."""
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch([_module("a", imports=("missing",))])

    # [slug:type_link_old_impl.batch.staged_atomicity]
    def test_batch_cycle_raises(self) -> None:
        """Verify a batch upsert introducing a dependency cycle is rejected."""
        # [slug:type_link_old.batch.cycle]
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                [_module("a", imports=("b",)), _module("b", imports=("a",))]
            )

    # [slug:type_link_old_impl.batch.staged_atomicity]
    def test_batch_coherence_error_raises(self) -> None:
        """Verify a batch upsert that breaks trait coherence is rejected."""
        trait = _trait("Eq", methods=(_method("eq"), _method("eq")))
        # [slug:type_link_old.batch.coherence_error]
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch([_module("a", traits=(trait,))])

    # [slug:type_link_old.batch.type_error]
    def test_batch_type_error_raises(self) -> None:
        """Verify a batch upsert containing a type error is rejected."""
        expression = App(_lit(), _lit())
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                [_module("a", bindings=(BindingDef("bad", expression),))]
            )

    # [slug:type_link_old.query.unknown_module]
    def test_query_unknown_module_raises(self) -> None:
        """Verify a query for an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("missing", "x")

    # [slug:type_link_old.query.missing_or_unchecked]
    def test_query_unchecked_module_raises(self) -> None:
        """Verify a query for an unchecked module is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "x")

    def test_query_missing_binding_raises(self) -> None:
        """Verify a query for an absent binding is rejected."""
        self.sut.register_module(_module("a"))
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "missing")

    # [slug:type_link_old.query.ok]
    def test_query_literal_type(self) -> None:
        """Verify a literal binding exports its scalar constructor type."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "x"), Scheme((), INT))

    def test_query_polymorphic_identity(self) -> None:
        """Verify a lambda identity binding is generalized and alpha-normalized."""
        self.sut.register_module(_module("a", bindings=(BindingDef("id", Lam("x", Var("x"))),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "id"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )

    def test_query_record_sorts_fields_and_orders_variables(self) -> None:
        """Verify record fields are sorted and quantified variables are renamed in order."""
        expression = Lam("x", Lam("y", Record((("b", Var("y")), ("a", Var("x"))))))
        self.sut.register_module(_module("a", bindings=(BindingDef("pair", expression),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "pair"),
            Scheme(
                ("t0", "t1"),
                TFun(TVar("t0"), TFun(TVar("t1"), TRecord((("a", TVar("t0")), ("b", TVar("t1")))))),
            ),
        )

    def test_query_field_access_type(self) -> None:
        """Verify field projection infers a single-field closed record parameter."""
        expression = Lam("r", FieldAccess(Var("r"), "f"))
        self.sut.register_module(_module("a", bindings=(BindingDef("get", expression),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "get"),
            Scheme(("t0",), TFun(TRecord((("f", TVar("t0")),)), TVar("t0"))),
        )

    def test_application_of_polymorphic_function(self) -> None:
        """Verify application instantiates a polymorphic function at the argument type."""
        expression = App(Lam("x", Var("x")), _lit())
        self.sut.register_module(_module("a", bindings=(BindingDef("applied", expression),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "applied"), Scheme((), INT))

    # [slug:type_link_old_impl.check.rollback_on_error]
    def test_application_type_mismatch_raises(self) -> None:
        """Verify applying a non-function raises a type check error."""
        self.sut.register_module(_module("a", bindings=(BindingDef("bad", App(_lit(), _lit())),)))
        # [slug:type_link_old.check.type_error]
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_mismatch_raises(self) -> None:
        """Verify projecting a field from a non-record raises a type check error."""
        self.sut.register_module(
            _module("a", bindings=(BindingDef("bad", FieldAccess(_lit(), "f")),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_duplicate_record_fields_fail_unification(self) -> None:
        """Verify a malformed duplicate-field record cannot unify with a field projection."""
        record = Record((("a", _lit()), ("a", _lit())))
        expression = Let("r", record, FieldAccess(Var("r"), "a"))
        self.sut.register_module(_module("a", bindings=(BindingDef("bad", expression),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_unknown_variable_raises(self) -> None:
        """Verify referencing an absent local binding raises a type check error."""
        self.sut.register_module(_module("a", bindings=(BindingDef("bad", Var("missing")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_qualified_variable_resolves_imported_binding(self) -> None:
        """Verify a qualified reference resolves a binding exported by a direct import."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("b", "y"), Scheme((), INT))

    def test_qualified_variable_unknown_module_raises(self) -> None:
        """Verify a qualified reference to a non-imported module raises a type check error."""
        self.sut.register_module(_module("a", bindings=(BindingDef("y", Var("z.x")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_qualified_variable_missing_binding_raises(self) -> None:
        """Verify a qualified reference to an absent imported binding raises a type check error."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_let_polymorphism_instantiates_binding(self) -> None:
        """Verify a syntactic let value generalizes and is instantiated at use."""
        expression = Let("id", Lam("x", Var("x")), App(Var("id"), _lit()))
        self.sut.register_module(_module("a", bindings=(BindingDef("value", expression),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "value"), Scheme((), INT))

    def test_let_expansive_value_stays_monomorphic(self) -> None:
        """Verify an expansive let value is not generalized."""
        expression = Let("n", App(Lam("x", Var("x")), _lit()), Var("n"))
        self.sut.register_module(_module("a", bindings=(BindingDef("value", expression),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "value"), Scheme((), INT))

    def test_let_local_shadows_environment(self) -> None:
        """Verify a let binding shadows an outer module binding."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    BindingDef("x", _lit()),
                    BindingDef("y", Let("x", _lit("Bool"), Var("x"))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "y"), Scheme((), BOOL))

    def test_lambda_parameter_shadows_module_binding(self) -> None:
        """Verify a lambda parameter shadows a module binding of the same name."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    BindingDef("x", _lit("Bool")),
                    BindingDef("y", Lam("x", Var("x"))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "y"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )

    def test_duplicate_top_level_binding_raises(self) -> None:
        """Verify duplicate top-level binding names are rejected."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(BindingDef("x", _lit()), BindingDef("x", _lit("Bool"))),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_mutually_recursive_bindings_share_variables(self) -> None:
        """Verify bindings in one dependency component are inferred jointly."""
        forward = Lam("x", App(Var("g"), Var("x")))
        identity = Lam("x", Var("x"))
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    BindingDef("f", forward),
                    BindingDef("g", identity),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "f"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )

    def test_self_recursive_binding_infers_shared_type(self) -> None:
        """Verify a self-referential binding shares one inferred type variable."""
        expression = Lam("x", App(Var("f"), Var("x")))
        self.sut.register_module(_module("a", bindings=(BindingDef("f", expression),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "f"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TVar("t1"))),
        )

    def test_infinite_type_occurs_check_raises(self) -> None:
        """Verify a cyclic type binding is rejected by the occurs check."""
        self.sut.register_module(
            _module("a", bindings=(BindingDef("f", App(Var("f"), _lit())),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_value_restriction_rejects_expansive_free_variables(self) -> None:
        """Verify an expansive top-level binding with free variables is rejected."""
        expression = App(Lam("x", Var("x")), Lam("a", Var("a")))
        self.sut.register_module(_module("a", bindings=(BindingDef("bad", expression),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_self_application_occurs_check_raises(self) -> None:
        """Verify applying a binding to itself is rejected by the occurs check."""
        expression = App(Var("f"), Var("f"))
        self.sut.register_module(_module("a", bindings=(BindingDef("f", expression),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_call_discharges_concrete_constraint(self) -> None:
        """Verify a concrete trait method call resolves its implementation and returns its type."""
        traits = (_trait("Show", methods=(_method("show", ret=STRING),)),)
        impls = (_impl("Show", INT),)
        expression = TraitMethodCall("Show", "show", _lit())
        self.sut.register_module(
            _module("a", traits=traits, impls=impls, bindings=(BindingDef("s", expression),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "s"), Scheme((), STRING))

    def test_trait_method_call_generalizes_constraint(self) -> None:
        """Verify a generic trait method call retains its reduced trait constraint."""
        traits = (_trait("Show", methods=(_method("show", ret=STRING),)),)
        expression = Lam("x", TraitMethodCall("Show", "show", Var("x")))
        self.sut.register_module(_module("a", traits=traits, bindings=(BindingDef("s", expression),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "s"),
            Scheme(("t0",), TFun(TVar("t0"), STRING), (TraitConstraint("Show", TVar("t0")),)),
        )

    def test_trait_method_call_drops_redundant_supertrait(self) -> None:
        """Verify a supertrait constraint subsumes a redundant supertrait constraint."""
        eq = _trait("Eq", methods=(_method("eq", ret=BOOL),))
        ord_trait = _trait("Ord", supertraits=("Eq",), methods=(_method("ord", ret=BOOL),))
        expression = Lam(
            "x",
            Record(
                (
                    ("a", TraitMethodCall("Eq", "eq", Var("x"))),
                    ("b", TraitMethodCall("Ord", "ord", Var("x"))),
                )
            ),
        )
        self.sut.register_module(
            _module("a", traits=(eq, ord_trait), bindings=(BindingDef("f", expression),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(scheme.constraints, (TraitConstraint("Ord", TVar("t0")),))

    def test_trait_method_unknown_trait_raises(self) -> None:
        """Verify a call to an invisible trait raises a type check error."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(BindingDef("bad", TraitMethodCall("Missing", "m", _lit())),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_unknown_method_raises(self) -> None:
        """Verify a call to an absent trait method raises a type check error."""
        traits = (_trait("Show", methods=(_method("show"),)),)
        self.sut.register_module(
            _module(
                "a",
                traits=traits,
                bindings=(BindingDef("bad", TraitMethodCall("Show", "missing", _lit())),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_arity_mismatch_raises(self) -> None:
        """Verify calling a trait method with the wrong number of arguments is rejected."""
        traits = (_trait("Show", methods=(_method("show", params=(INT,)),)),)
        self.sut.register_module(
            _module(
                "a",
                traits=traits,
                bindings=(BindingDef("bad", TraitMethodCall("Show", "show", _lit())),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_argument_mismatch_raises(self) -> None:
        """Verify calling a trait method with an incompatible argument type is rejected."""
        traits = (_trait("Show", methods=(_method("show", params=(INT,)),)),)
        expression = TraitMethodCall("Show", "show", _lit(), (_lit("Bool"),))
        self.sut.register_module(
            _module("a", traits=traits, bindings=(BindingDef("bad", expression),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_concrete_constraint_without_impl_raises(self) -> None:
        """Verify a concrete trait constraint without a matching implementation is rejected."""
        traits = (_trait("Show", methods=(_method("show", ret=STRING),)),)
        expression = TraitMethodCall("Show", "show", _lit("Bool"))
        self.sut.register_module(
            _module("a", traits=traits, bindings=(BindingDef("bad", expression),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_associated_type_projection_normalizes(self) -> None:
        """Verify an associated type projection normalizes against its implementation."""
        trait = _trait(
            "Wrap",
            methods=(_method("unwrap", ret=TProj(TVar("a"), "Wrap", "Item")),),
            assoc_types=("Item",),
        )
        impl = _impl("Wrap", TCon("Box", ()), assoc_bindings=(("Item", INT),))
        expression = TraitMethodCall("Wrap", "unwrap", _lit("Box"))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(BindingDef("item", expression),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "item"), Scheme((), INT))

    # [slug:type_link_old_impl.inv.coherence]
    def test_trait_trait_duplicate_methods_raise(self) -> None:
        """Verify duplicate trait method names are rejected."""
        trait = _trait("Eq", methods=(_method("eq"), _method("eq")))
        self.sut.register_module(_module("a", traits=(trait,)))
        # [slug:type_link_old.check.coherence_error]
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_duplicate_assoc_types_raise(self) -> None:
        """Verify duplicate trait associated type names are rejected."""
        trait = _trait("Eq", assoc_types=("Item", "Item"))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_missing_supertrait_raises(self) -> None:
        """Verify a supertrait that is not visible is rejected."""
        trait = _trait("Ord", supertraits=("Eq",))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_supertrait_cycle_raises(self) -> None:
        """Verify a supertrait cycle is rejected."""
        first = _trait("A", supertraits=("B",))
        second = _trait("B", supertraits=("A",))
        self.sut.register_module(_module("a", traits=(first, second)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_method_duplicate_record_fields_raise(self) -> None:
        """Verify duplicate record fields in a method signature are rejected."""
        duplicate = TRecord((("x", INT), ("x", INT)))
        trait = _trait("Eq", methods=(_method("eq", params=(duplicate,)),))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_method_return_duplicate_record_fields_raise(self) -> None:
        """Verify duplicate record fields in a method return type are rejected."""
        duplicate = TRecord((("x", INT), ("x", INT)))
        trait = _trait("Eq", methods=(_method("eq", ret=duplicate),))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_invisible_trait_raises(self) -> None:
        """Verify an implementation bound referencing an invisible trait is rejected."""
        trait = _trait("Eq")
        impl = _impl("Eq", TVar("a"), bounds=(TraitConstraint("Missing", TVar("a")),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_escapes_head_raises(self) -> None:
        """Verify an implementation bound on a variable absent from the head is rejected."""
        trait = _trait("Eq")
        impl = _impl("Eq", INT, bounds=(TraitConstraint("Eq", TVar("a")),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_duplicate_record_fields_raise(self) -> None:
        """Verify duplicate record fields in an implementation bound are rejected."""
        duplicate = TRecord((("x", INT), ("x", INT)))
        trait = _trait("Eq")
        impl = _impl("Eq", TVar("a"), bounds=(TraitConstraint("Eq", duplicate),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_head_duplicate_record_fields_raise(self) -> None:
        """Verify duplicate record fields in an implementation head are rejected."""
        duplicate = TRecord((("x", INT), ("x", INT)))
        trait = _trait("Eq")
        impl = _impl("Eq", duplicate)
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_wrong_assoc_bindings_raise(self) -> None:
        """Verify an implementation binding the wrong associated types is rejected."""
        trait = _trait("Wrap", assoc_types=("Item",))
        impl = _impl("Wrap", INT, assoc_bindings=(("Other", INT),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_assoc_duplicate_record_fields_raise(self) -> None:
        """Verify duplicate record fields in an associated type value are rejected."""
        duplicate = TRecord((("x", INT), ("x", INT)))
        trait = _trait("Wrap", assoc_types=("Item",))
        impl = _impl("Wrap", INT, assoc_bindings=(("Item", duplicate),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_missing_supertrait_impl_raises(self) -> None:
        """Verify a bounded implementation whose supertrait cannot be entailed is rejected."""
        eq = _trait("Eq")
        ord_trait = _trait("Ord", supertraits=("Eq",))
        impl = _impl("Ord", INT)
        self.sut.register_module(_module("a", traits=(eq, ord_trait), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.resolve.ok]
    def test_impl_supertrait_entailment_passes(self) -> None:
        """Verify a bounded implementation is certified when its supertrait is implemented."""
        eq = _trait("Eq")
        ord_trait = _trait("Ord", supertraits=("Eq",))
        self.sut.register_module(
            _module("a", traits=(eq, ord_trait), impls=(_impl("Eq", INT), _impl("Ord", INT)))
        )
        self.sut.check_workspace()
        resolved = self.sut.resolve_trait_impl("a", "Ord", INT)
        self.assertEqual(resolved, _impl("Ord", INT))

    def test_impl_orphan_rule_raises(self) -> None:
        """Verify an implementation for a foreign trait and foreign head is rejected."""
        self.sut.register_module(_module("a", traits=(_trait("Eq"),)))
        self.sut.register_module(_module("b", imports=("a",), impls=(_impl("Eq", INT),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_orphan_rule_allows_local_trait(self) -> None:
        """Verify an implementation for a trait declared locally is legal."""
        self.sut.register_module(
            _module("a", traits=(_trait("Eq"),), impls=(_impl("Eq", TCon("Foreign", ())),))
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_impl_orphan_rule_allows_local_type_head(self) -> None:
        """Verify an imported trait implemented for a locally declared head is legal."""
        self.sut.register_module(_module("a", traits=(_trait("Eq"),)))
        self.sut.register_module(
            _module("b", imports=("a",), type_decls=("Local",), impls=(_impl("Eq", TCon("Local", ())),))
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("b"))

    # [slug:type_link_old_impl.inv.coherence]
    def test_overlapping_impl_heads_raise(self) -> None:
        """Verify two implementations with unifiable heads are rejected as overlapping."""
        trait = _trait("Eq")
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(_impl("Eq", INT), _impl("Eq", INT)))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.resolve.unknown_module]
    def test_resolve_trait_impl_unknown_module_raises(self) -> None:
        """Verify resolving in an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("missing", "Eq", INT)

    # [slug:type_link_old.resolve.error]
    def test_resolve_trait_impl_invisible_trait_raises(self) -> None:
        """Verify resolving an invisible trait is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", INT)

    # [slug:type_link_old.resolve.error]
    def test_resolve_trait_impl_no_match_raises(self) -> None:
        """Verify resolving without a matching implementation is rejected."""
        self.sut.register_module(_module("a", traits=(_trait("Eq"),), impls=(_impl("Eq", INT),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", BOOL)

    def test_resolve_trait_impl_ambiguous_raises(self) -> None:
        """Verify resolving against multiple unifiable implementations is rejected."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_trait("Eq"),),
                impls=(_impl("Eq", TCon("Box", (INT,))), _impl("Eq", TCon("Box", (BOOL,)))),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", TCon("Box", (TVar("a"),)))

    def test_resolve_unify_structural_mismatches_raise(self) -> None:
        """Verify constructor, function, record, and projection mismatches fail to resolve."""
        trait = _trait("Eq")
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(
                    _impl("Eq", TCon("Box", (INT,))),
                    _impl("Eq", TFun(INT, INT)),
                    _impl("Eq", TRecord((("f", INT),))),
                    _impl("Eq", TProj(INT, "Eq", "Item")),
                ),
            )
        )
        mismatches: tuple[TypeTerm, ...] = (
            TCon("Box", ()),
            TCon("Other", (INT,)),
            TFun(BOOL, INT),
            TRecord((("g", INT),)),
            TRecord((("f", INT), ("g", INT))),
            TRecord((("f", BOOL),)),
            TProj(INT, "Eq", "Other"),
            INT,
        )
        for target in mismatches:
            with self.assertRaises(TraitCoherenceError):
                self.sut.resolve_trait_impl("a", "Eq", target)

    # [slug:type_link_old.resolve.ok]
    def test_resolve_unify_structural_matches_succeed(self) -> None:
        """Verify constructor arguments, functions, records, and projections unify structurally."""
        trait = _trait("Eq")
        box_impl = _impl("Eq", TCon("Box", (TVar("a"),)))
        function_impl = _impl("Eq", TFun(TVar("a"), INT))
        record_impl = _impl("Eq", TRecord((("f", TVar("a")), ("g", TVar("a")))))
        projection_impl = _impl("Eq", TProj(TVar("a"), "Eq", "Item"))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(box_impl, function_impl, record_impl, projection_impl))
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", TCon("Box", (INT,))),
            box_impl,
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", TFun(BOOL, INT)),
            function_impl,
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", TRecord((("f", BOOL), ("g", BOOL)))),
            record_impl,
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", TProj(BOOL, "Eq", "Item")),
            projection_impl,
        )

    def test_associated_type_projection_cycle_raises(self) -> None:
        """Verify a cyclic associated type projection is rejected."""
        trait = _trait(
            "Wrap",
            methods=(_method("unwrap", ret=TProj(TVar("a"), "Wrap", "Item")),),
            assoc_types=("Item",),
        )
        impl = _impl(
            "Wrap",
            TCon("Box", ()),
            assoc_bindings=(("Item", TProj(TCon("Box", ()), "Wrap", "Item")),),
        )
        expression = TraitMethodCall("Wrap", "unwrap", _lit("Box"))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(BindingDef("item", expression),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_exception_message_renders(self) -> None:
        """Verify a contract error renders its diagnostic message."""
        error = TypeCheckError("boom", "a", "x")
        self.assertEqual(str(error), "boom")

    def test_generic_projection_is_alpha_normalized(self) -> None:
        """Verify a projection on a quantified variable is retained and renamed."""
        trait = _trait(
            "Wrap",
            methods=(_method("unwrap", ret=TProj(TVar("a"), "Wrap", "Item")),),
            assoc_types=("Item",),
        )
        expression = Lam("x", TraitMethodCall("Wrap", "unwrap", Var("x")))
        self.sut.register_module(
            _module("a", traits=(trait,), bindings=(BindingDef("item", expression),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "item")
        self.assertEqual(scheme.body, TFun(TVar("t0"), TProj(TVar("t0"), "Wrap", "Item")))
        self.assertEqual(scheme.constraints, (TraitConstraint("Wrap", TVar("t0")),))

    def test_projection_inside_constructor_normalizes(self) -> None:
        """Verify a projection nested inside a constructor argument normalizes."""
        trait = _trait(
            "Wrap",
            methods=(
                _method(
                    "unwrap",
                    ret=TCon("List", (TProj(TVar("a"), "Wrap", "Item"),)),
                ),
            ),
            assoc_types=("Item",),
        )
        impl = _impl("Wrap", TCon("Box", ()), assoc_bindings=(("Item", INT),))
        expression = TraitMethodCall("Wrap", "unwrap", _lit("Box"))
        self.sut.register_module(
            _module(
                "a",
                traits=(_trait("Eq"), trait),
                impls=(_impl("Eq", INT), impl),
                bindings=(BindingDef("items", expression),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "items"),
            Scheme((), TCon("List", (INT,))),
        )

    def test_projection_without_matching_impl_is_rejected(self) -> None:
        """Verify a concrete projection without a matching implementation is rejected."""
        trait = _trait(
            "Wrap",
            methods=(_method("unwrap", ret=TProj(TVar("a"), "Wrap", "Item")),),
            assoc_types=("Item",),
        )
        impl = _impl("Wrap", TCon("Box", ()), assoc_bindings=(("Item", INT),))
        expression = TraitMethodCall("Wrap", "unwrap", _lit("Other"))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(BindingDef("item", expression),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_projection_with_unknown_assoc_raises(self) -> None:
        """Verify a projection naming an unbound associated type is a coherence violation."""
        trait = _trait(
            "Wrap",
            methods=(_method("unwrap", ret=TProj(TVar("a"), "Wrap", "Missing")),),
            assoc_types=("Item",),
        )
        impl = _impl("Wrap", TCon("Box", ()), assoc_bindings=(("Item", INT),))
        expression = TraitMethodCall("Wrap", "unwrap", _lit("Box"))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(BindingDef("item", expression),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_digest_canonicalizes_compound_impl_heads(self) -> None:
        """Verify function, record, projection, and constructor heads are canonicalized."""
        trait = _trait("Eq")
        impls = (
            _impl("Eq", TFun(TVar("a"), INT)),
            _impl("Eq", TRecord((("f", TVar("a")),))),
            _impl("Eq", TProj(TVar("a"), "Eq", "Item")),
            _impl("Eq", TCon("Box", (TVar("a"),))),
        )
        self.sut.register_module(_module("a", traits=(trait,), impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_environment_constraints_contribute_free_variables(self) -> None:
        """Verify constrained schemes in the environment contribute free variables."""
        trait = _trait("Show", methods=(_method("show", ret=STRING),))
        constrained = Lam("x", TraitMethodCall("Show", "show", Var("x")))
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                bindings=(BindingDef("f", constrained), BindingDef("g", _lit())),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "g"), Scheme((), INT))

    def test_diamond_import_closure_and_duplicate_traits(self) -> None:
        """Verify diamond import closures deduplicate modules and trait declarations."""
        self.sut.register_module(_module("d", traits=(_trait("Eq"),)))
        self.sut.register_module(_module("b", imports=("d",), traits=(_trait("Eq"),)))
        self.sut.register_module(_module("c", imports=("d",), traits=(_trait("Eq"),)))
        self.sut.register_module(_module("a", imports=("b", "c")))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_entailment_uses_bounds_and_supertraits(self) -> None:
        """Verify supertrait entailment discharges through bounds and supertrait closure."""
        base = _trait("Base")
        eq = _trait("Eq", supertraits=("Base",))
        ord_trait = _trait("Ord", supertraits=("Eq",))
        extra = _trait("Extra")
        impls = (
            _impl("Base", TCon("Box", (TVar("a"),))),
            _impl("Base", TCon("Other", ())),
            _impl("Eq", TCon("Other", ())),
            _impl(
                "Eq",
                TCon("Box", (TVar("a"),)),
                bounds=(TraitConstraint("Base", TVar("a")), TraitConstraint("Extra", TVar("a"))),
            ),
            _impl(
                "Ord",
                TCon("Box", (TVar("a"),)),
                bounds=(TraitConstraint("Eq", TVar("a")), TraitConstraint("Extra", TVar("a"))),
            ),
        )
        self.sut.register_module(
            _module("a", traits=(base, eq, ord_trait, extra), impls=impls)
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_cyclic_impl_bounds_reduction_raises(self) -> None:
        """Verify a cyclic implementation bound reduction is rejected."""
        trait = _trait("Eq", methods=(_method("eq", ret=BOOL),))
        impl = _impl("Eq", INT, bounds=(TraitConstraint("Eq", INT),))
        expression = TraitMethodCall("Eq", "eq", _lit())
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(BindingDef("bad", expression),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_forty_link_impl_bound_chain_certifies(self) -> None:
        """Verify a forty-link bound chain stays within the reduction budget and certifies."""
        traits, impls = _impl_bound_chain(40)
        expression = TraitMethodCall("T0", "m", _lit("Box"))
        self.sut.register_module(
            _module(
                "a",
                traits=traits,
                impls=impls,
                bindings=(BindingDef("value", expression),),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.query_binding_type("a", "value"), Scheme((), INT))

    def test_seventy_link_impl_bound_chain_exceeds_budget(self) -> None:
        """Verify a bound chain longer than the reduction budget is rejected."""
        traits, impls = _impl_bound_chain(70)
        expression = TraitMethodCall("T0", "m", _lit("Box"))
        self.sut.register_module(
            _module(
                "a",
                traits=traits,
                impls=impls,
                bindings=(BindingDef("value", expression),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old_impl.inv.coherence]
    def test_impl_invisible_trait_raises(self) -> None:
        """Verify an implementation referencing a trait absent from the closure is rejected."""
        self.sut.register_module(_module("a", impls=(_impl("Eq", INT),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_record_fields_in_function_signature_raise(self) -> None:
        """Verify duplicate record fields nested in a function type are rejected."""
        duplicate = TRecord((("x", INT), ("x", INT)))
        trait = _trait("Eq", methods=(_method("eq", params=(TFun(duplicate, INT),)),))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_nested_duplicate_record_fields_raise(self) -> None:
        """Verify duplicate record fields nested inside a valid record are rejected."""
        duplicate = TRecord((("x", INT), ("x", INT)))
        nested = TRecord((("y", duplicate),))
        trait = _trait("Eq", methods=(_method("eq", params=(nested,)),))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_method_call_with_argument_succeeds(self) -> None:
        """Verify a trait method argument unifies with its declared parameter type."""
        trait = _trait("Show", methods=(_method("show", params=(INT,), ret=STRING),))
        impl = _impl("Show", INT)
        expression = TraitMethodCall("Show", "show", _lit(), (_lit(),))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(BindingDef("s", expression),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "s"), Scheme((), STRING))

    def test_supertrait_names_deduplicates_diamond(self) -> None:
        """Verify redundant supertrait constraints are reduced over a diamond hierarchy."""
        base = _trait("A", methods=(_method("ma"),))
        left = _trait("B", supertraits=("A",), methods=(_method("mb"),))
        right = _trait("C", supertraits=("A",), methods=(_method("mc"),))
        top = _trait("D", supertraits=("B", "C"), methods=(_method("md"),))
        expression = Lam(
            "x",
            Record(
                (
                    ("a", TraitMethodCall("D", "md", Var("x"))),
                    ("b", TraitMethodCall("B", "mb", Var("x"))),
                )
            ),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(base, left, right, top),
                bindings=(BindingDef("f", expression),),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(scheme.constraints, (TraitConstraint("D", TVar("t0")),))

    def test_mutually_recursive_value_cycle_generalizes(self) -> None:
        """Verify a binding cycle sharing one type variable generalizes as a unit."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(BindingDef("f", Var("g")), BindingDef("g", Var("f"))),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "f"),
            Scheme(("t0",), TVar("t0")),
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "g"),
            Scheme(("t0",), TVar("t0")),
        )

    def test_cross_component_binding_reference(self) -> None:
        """Verify a later binding referencing an earlier dependency reuses its type."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(BindingDef("f", _lit()), BindingDef("g", Var("f"))),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "g"), Scheme((), INT))

    # [slug:type_link_old.resolve.error]
    def test_resolve_constructor_argument_mismatch_raises(self) -> None:
        """Verify a constructor argument mismatch prevents implementation resolution."""
        trait = _trait("Eq")
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(_impl("Eq", TCon("Box", (INT,))),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", TCon("Box", (BOOL,)))

    def _workspace_snapshot(self) -> tuple[object, ...]:
        """Capture the externally visible workspace state for atomicity assertions."""
        entries: list[object] = []
        for module_id in self.sut.module_ids():
            module = self.sut.get_module(module_id)
            schemes = tuple(
                (binding.name, self.sut.query_binding_type(module_id, binding.name))
                for binding in module.bindings
                if self.sut.is_module_checked(module_id)
            )
            entries.append(
                (
                    module_id,
                    module,
                    self.sut.is_module_checked(module_id),
                    self.sut.recheck_count(module_id),
                    schemes,
                )
            )
        return tuple(entries)

    def _assert_acyclic(self) -> None:
        """Verify the registered import graph has no directed cycle."""
        modules = {
            module_id: self.sut.get_module(module_id) for module_id in self.sut.module_ids()
        }
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(module_id: str) -> None:
            if module_id in visited:
                return
            self.assertNotIn(module_id, visiting)
            visiting.add(module_id)
            for imported in modules[module_id].imports:
                self.assertIn(imported, modules)
                visit(imported)
            visiting.discard(module_id)
            visited.add(module_id)

        for module_id in sorted(modules):
            visit(module_id)

    # [slug:edge.type_link_old_impl.register_initial_state]
    def test_edge_register_initial_state(self) -> None:
        """Verify registration leaves a new module unchecked without disturbing existing checks."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.check_workspace()
        self.sut.register_module(_module("b"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("b"), 0)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:edge.type_link_old_impl.register_failure_no_partial]
    def test_edge_register_failure_leaves_no_partial_state(self) -> None:
        """Verify every rejected registration leaves the exact prior workspace state."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        before = self._workspace_snapshot()
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(_module("a"))
        self.assertEqual(self._workspace_snapshot(), before)
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.register_module(_module("a", imports=("a",)))
        self.assertEqual(self._workspace_snapshot(), before)
        with self.assertRaises(MissingImportError):
            self.sut.register_module(_module("b", imports=("missing",)))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.register_duplicate_module]
    def test_edge_register_duplicate_preserves_original(self) -> None:
        """Verify a duplicate registration leaves the original definition and state intact."""
        original = _module("a", bindings=(BindingDef("x", _lit()),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        before = self._workspace_snapshot()
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(_module("a", bindings=(BindingDef("y", _lit()),)))
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.register_self_import]
    def test_edge_register_self_import_raises_cycle(self) -> None:
        """Verify a self import raises a cycle error even for a registered identifier."""
        self.sut.register_module(_module("a"))
        before = self._workspace_snapshot()
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.register_module(_module("a", imports=("a",)))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.register_missing_import]
    def test_edge_register_missing_import_reports_first(self) -> None:
        """Verify a missing import error identifies the first absent import without partial state."""
        self.sut.register_module(_module("a"))
        before = self._workspace_snapshot()
        with self.assertRaises(MissingImportError) as captured:
            self.sut.register_module(_module("b", imports=("first", "second")))
        self.assertEqual(captured.exception.module_id, "b")
        self.assertEqual(captured.exception.missing_import, "first")
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.register_empty_module]
    def test_edge_register_empty_module(self) -> None:
        """Verify an empty module registers unchecked and contributes no bindings."""
        self.sut.register_module(_module("empty"))
        self.assertFalse(self.sut.is_module_checked("empty"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("empty",))
        self.assertEqual(report.total_bindings, 0)

    # [slug:edge.type_link_old.update_unknown_module]
    def test_edge_update_unknown_leaves_workspace(self) -> None:
        """Verify updating an unregistered module raises and registers nothing."""
        self.sut.register_module(_module("a"))
        before = self._workspace_snapshot()
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(_module("b"))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old_impl.update_error_preserves_state]
    def test_edge_update_error_preserves_state(self) -> None:
        """Verify failed updates preserve prior definitions, snapshots, flags, and counts."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        before = self._workspace_snapshot()
        with self.assertRaises(MissingImportError):
            self.sut.update_module(_module("a", imports=("missing",)))
        self.assertEqual(self._workspace_snapshot(), before)
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.update_missing_import]
    def test_edge_update_missing_import_preserves_definition(self) -> None:
        """Verify an update with an unregistered import preserves the prior definition and dependents."""
        original = _module("a", bindings=(BindingDef("x", _lit()),))
        self.sut.register_module(original)
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        before = self._workspace_snapshot()
        with self.assertRaises(MissingImportError):
            self.sut.update_module(_module("a", imports=("missing",)))
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.update_cycle_rollback]
    def test_edge_update_cycle_rolls_back_multi_hop(self) -> None:
        """Verify a multi-hop update cycle rolls back the import graph and check states."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.register_module(_module("d", imports=("c",)))
        self.sut.check_workspace()
        before = self._workspace_snapshot()
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(_module("a", imports=("d",)))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.update_transitive_invalidation]
    def test_edge_update_invalidates_transitive_dependents(self) -> None:
        """Verify an update marks modules several import hops away unchecked."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.register_module(_module("d", imports=("c",)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(BindingDef("x", _lit("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("c"))
        self.assertFalse(self.sut.is_module_checked("d"))

    # [slug:edge.type_link_old_impl.update_reverse_dependent_scope]
    def test_edge_update_keeps_unrelated_modules_checked(self) -> None:
        """Verify unrelated modules retain their certified snapshots and counters."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("other", bindings=(BindingDef("y", _lit()),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(BindingDef("x", _lit("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertTrue(self.sut.is_module_checked("other"))
        self.assertEqual(self.sut.recheck_count("other"), 1)

    # [slug:edge.type_link_old.remove_unknown_module]
    def test_edge_remove_unknown_leaves_workspace(self) -> None:
        """Verify removing an unregistered module changes nothing."""
        self.sut.register_module(_module("a"))
        before = self._workspace_snapshot()
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("missing")
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.remove_imported_module]
    def test_edge_remove_imported_preserves_module(self) -> None:
        """Verify removing an imported module preserves its definition and check state."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        before = self._workspace_snapshot()
        with self.assertRaises(MissingImportError):
            self.sut.remove_module("a")
        self.assertEqual(self._workspace_snapshot(), before)
        self.assertEqual(self.sut.query_binding_type("a", "x"), Scheme((), INT))

    # [slug:edge.type_link_old.remove_leaf_then_check]
    def test_edge_remove_leaf_then_check(self) -> None:
        """Verify a removed leaf no longer participates in later checks."""
        self.sut.register_module(_module("leaf"))
        self.sut.check_workspace()
        self.sut.remove_module("leaf")
        report = self.sut.check_workspace()
        self.assertEqual(self.sut.module_ids(), ())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)

    # [slug:edge.type_link_old_impl.remove_then_reregister]
    def test_edge_remove_then_reregister_starts_fresh(self) -> None:
        """Verify removing then re-registering an identifier resets checked state and count."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)

    # [slug:edge.type_link_old.batch_empty]
    def test_edge_batch_empty_report(self) -> None:
        """Verify an empty batch reports no checked or skipped modules and zero bindings."""
        self.sut.register_module(_module("a"))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch([])
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)

    # [slug:edge.type_link_old.batch_removal_error]
    def test_edge_batch_removal_error_commits_nothing(self) -> None:
        """Verify an invalid batch removal commits no upsert or removal."""
        self.sut.apply_workspace_batch([_module("a"), _module("b", imports=("a",))])
        before = self._workspace_snapshot()
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch([_module("c")], removals=("a",))
        self.assertEqual(self._workspace_snapshot(), before)
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch([_module("c")], removals=("missing",))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.batch_missing_import]
    def test_edge_batch_missing_import_commits_nothing(self) -> None:
        """Verify a batch with an unresolved import commits nothing."""
        self.sut.register_module(_module("a"))
        before = self._workspace_snapshot()
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch([_module("b", imports=("missing",))])
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.batch_cycle]
    def test_edge_batch_cycle_reports_ordered_cycle(self) -> None:
        """Verify a batch self-loop raises a cycle error and commits nothing."""
        self.sut.register_module(_module("a"))
        before = self._workspace_snapshot()
        with self.assertRaises(ModuleDependencyCycleError) as captured:
            self.sut.apply_workspace_batch([_module("a", imports=("a",))])
        self.assertEqual(captured.exception.cycle, ("a", "a"))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.batch_coherence_error]
    def test_edge_batch_coherence_error_commits_nothing(self) -> None:
        """Verify a coherence failure in a batch commits nothing."""
        self.sut.register_module(_module("a"))
        before = self._workspace_snapshot()
        duplicate = _trait("Eq", methods=(_method("eq"), _method("eq")))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch([_module("b", traits=(duplicate,))])
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.batch_type_error]
    def test_edge_batch_type_error_commits_nothing(self) -> None:
        """Verify an inference failure in a batch commits nothing."""
        self.sut.register_module(_module("a"))
        before = self._workspace_snapshot()
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                [_module("b", bindings=(BindingDef("bad", App(_lit(), _lit())),))]
            )
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old_impl.batch_stage_atomicity]
    def test_edge_batch_every_stage_is_atomic(self) -> None:
        """Verify failures at every staged batch phase leave state byte-for-byte unchanged."""
        self.sut.apply_workspace_batch([_module("a"), _module("b", imports=("a",))])
        before = self._workspace_snapshot()
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch([_module("c")], removals=("missing",))
        self.assertEqual(self._workspace_snapshot(), before)
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch([_module("c", imports=("missing",))])
        self.assertEqual(self._workspace_snapshot(), before)
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                [_module("c", imports=("d",)), _module("d", imports=("c",))]
            )
        self.assertEqual(self._workspace_snapshot(), before)
        with self.assertRaises(TraitCoherenceError):
            bad_trait = _trait("Eq", methods=(_method("eq"), _method("eq")))
            self.sut.apply_workspace_batch([_module("c", traits=(bad_trait,))])
        self.assertEqual(self._workspace_snapshot(), before)
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                [_module("c", bindings=(BindingDef("bad", App(_lit(), _lit())),))]
            )
        # [slug:edge.type_link_old.batch_atomic_rollback]
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old_impl.batch_remove_upsert_interaction]
    def test_edge_batch_remove_and_reupsert_final_graph(self) -> None:
        """Verify a batch resolves removals and upserts against the final staged graph."""
        self.sut.apply_workspace_batch([_module("a"), _module("b", imports=("a",))])
        report = self.sut.apply_workspace_batch(
            [_module("b"), _module("a", bindings=(BindingDef("x", _lit()),))],
            removals=("a",),
        )
        self.assertEqual(self.sut.module_ids(), ("a", "b"))
        self.assertEqual(self.sut.get_module("b").imports, ())
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(self.sut.query_binding_type("a", "x"), Scheme((), INT))

    # [slug:edge.type_link_old_impl.batch_single_module_report]
    def test_edge_batch_single_module_report(self) -> None:
        """Verify an isolated batch module is reported checked and never skipped."""
        report = self.sut.apply_workspace_batch(
            [_module("solo", bindings=(BindingDef("x", _lit()),))]
        )
        self.assertEqual(report.checked_modules, ("solo",))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 1)

    # [slug:edge.type_link_old.check_empty_workspace]
    def test_edge_check_empty_workspace(self) -> None:
        """Verify checking an empty workspace returns an empty report."""
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)

    # [slug:edge.type_link_old.check_dependency_first]
    def test_edge_check_orders_dependency_first(self) -> None:
        """Verify a diamond graph checks the shared dependency before either branch."""
        self.sut.register_module(_module("d"))
        self.sut.register_module(_module("b", imports=("d",)))
        self.sut.register_module(_module("c", imports=("d",)))
        self.sut.register_module(_module("a", imports=("b", "c")))
        report = self.sut.check_workspace()
        self.assertLess(report.checked_modules.index("d"), report.checked_modules.index("b"))
        self.assertLess(report.checked_modules.index("d"), report.checked_modules.index("c"))
        self.assertLess(report.checked_modules.index("b"), report.checked_modules.index("a"))

    # [slug:edge.type_link_old.check_clean_skip]
    def test_edge_check_clean_modules_skipped(self) -> None:
        """Verify a clean second pass reports every module as skipped."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b"))
        self.sut.check_workspace()
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a", "b"))

    # [slug:edge.type_link_old_impl.check_deterministic_order]
    def test_edge_check_order_is_deterministic(self) -> None:
        """Verify repeated full passes over the same unchecked set report the same order."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b"))
        self.sut.register_module(_module("c"))
        first = self.sut.check_workspace()
        self.sut.update_module(_module("a"))
        self.sut.update_module(_module("b"))
        self.sut.update_module(_module("c"))
        second = self.sut.check_workspace()
        self.assertEqual(second.checked_modules, first.checked_modules)

    # [slug:edge.type_link_old_impl.check_skipped_snapshot_reuse]
    def test_edge_skipped_dependent_reuses_snapshot(self) -> None:
        """Verify a skipped dependent keeps its certified scheme and checked flag."""
        identity = Lam("p", Var("p"))
        self.sut.register_module(_module("a", bindings=(BindingDef("x", identity),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        self.sut.check_workspace()
        original = self.sut.query_binding_type("b", "y")
        self.sut.update_module(_module("a", bindings=(BindingDef("x", Lam("q", Var("q"))),)))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.query_binding_type("b", "y"), original)

    # [slug:edge.type_link_old_impl.check_alpha_equivalent_cutoff]
    def test_edge_alpha_equivalent_cutoff(self) -> None:
        """Verify alpha-renamed upstream syntax still skips dependents via the digest."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", Lam("p", Var("p"))),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(BindingDef("x", Lam("q", Var("q"))),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("b"), 1)

    # [slug:edge.type_link_old_impl.check_trait_change_invalidates_all]
    def test_edge_trait_change_invalidates_transitive_dependents(self) -> None:
        """Verify a trait change invalidates dependents beyond the direct import hop."""
        self.sut.register_module(_module("a", traits=(_trait("Eq", methods=(_method("eq"),)),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module("a", traits=(_trait("Eq", methods=(_method("eq"), _method("neq"))),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(self.sut.recheck_count("c"), 2)

    # [slug:edge.type_link_old_impl.check_digest_normalization]
    def test_edge_digest_normalizes_alpha_and_record_order(self) -> None:
        """Verify alpha-renamed and field-reordered signatures compare equal in the digest."""
        original = Lam("x", Record((("b", Var("x")), ("a", Var("x")))))
        renamed = Lam("y", Record((("a", Var("y")), ("b", Var("y")))))
        self.sut.register_module(_module("a", bindings=(BindingDef("x", original),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(BindingDef("x", renamed),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.sut.update_module(
            _module("a", type_decls=("Local",), bindings=(BindingDef("x", renamed),))
        )
        changed = self.sut.check_workspace()
        self.assertEqual(changed.checked_modules, ("a", "b"))

    # [slug:edge.type_link_old_impl.check_midpass_rollback]
    def test_edge_check_midpass_failure_rolls_back(self) -> None:
        """Verify a failure after an earlier module passed leaves the whole pass uncommitted."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", bindings=(BindingDef("bad", App(_lit(), _lit())),)))
        before = self._workspace_snapshot()
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.check_coherence_error]
    def test_edge_check_coherence_error_preserves_snapshots(self) -> None:
        """Verify a transitive coherence failure preserves previously certified snapshots."""
        trait = _trait("Eq")
        self.sut.register_module(_module("a", traits=(trait,)))
        self.sut.register_module(
            _module("b", imports=("a",), type_decls=("Int",), impls=(_impl("Eq", INT),))
        )
        self.sut.register_module(
            _module("c", imports=("a",), type_decls=("Int",), impls=(_impl("Eq", INT),))
        )
        self.sut.check_workspace()
        self.sut.register_module(_module("d", imports=("b", "c")))
        before = self._workspace_snapshot()
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.check_type_error]
    def test_edge_check_type_error_preserves_snapshots(self) -> None:
        """Verify a type failure preserves earlier certified snapshots and counters."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.check_workspace()
        self.sut.register_module(_module("b", bindings=(BindingDef("bad", App(_lit(), _lit())),)))
        before = self._workspace_snapshot()
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self._workspace_snapshot(), before)

    # [slug:edge.type_link_old.query_missing_or_unchecked]
    def test_edge_query_missing_or_unchecked_raises(self) -> None:
        """Verify queries for unchecked modules or absent bindings raise a type error."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "x")
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "missing")

    # [slug:edge.type_link_old.query_unknown_module]
    def test_edge_query_unknown_module_raises(self) -> None:
        """Verify querying an unregistered module fails even with an empty binding name."""
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("missing", "")
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("missing", "x")

    # [slug:edge.type_link_old.query_alpha_canonical]
    def test_edge_query_alpha_canonical_stability(self) -> None:
        """Verify repeated queries return identical alpha-normalized schemes."""
        expression = Lam("x", Record((("b", Var("x")), ("a", Var("x")))))
        self.sut.register_module(_module("a", bindings=(BindingDef("x", expression),)))
        self.sut.check_workspace()
        first = self.sut.query_binding_type("a", "x")
        second = self.sut.query_binding_type("a", "x")
        self.assertEqual(first, second)
        self.assertEqual(first.quantified, ("t0",))
        self.assertEqual(
            first.body,
            TFun(TVar("t0"), TRecord((("a", TVar("t0")), ("b", TVar("t0"))))),
        )

    # [slug:edge.type_link_old_impl.query_stale_snapshot]
    def test_edge_query_stale_snapshot_raises(self) -> None:
        """Verify an invalidated dependent cannot serve its stale certified scheme."""
        self.sut.register_module(_module("a", bindings=(BindingDef("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(BindingDef("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(BindingDef("x", _lit("Bool")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("b", "y")
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("b", "y"), Scheme((), BOOL))

    # [slug:edge.type_link_old.resolve_unknown_module]
    def test_edge_resolve_unknown_module_raises(self) -> None:
        """Verify resolving in an unregistered module raises without inspecting arguments."""
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("missing", "", INT)
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("missing", "Eq", TFun(INT, INT))

    # [slug:edge.type_link_old.resolve_zero_matches]
    def test_edge_resolve_zero_matches_raises(self) -> None:
        """Verify resolving against a totally unrelated constructor finds no match."""
        self.sut.register_module(_module("a", traits=(_trait("Eq"),), impls=(_impl("Eq", INT),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", TCon("Unrelated", ()))

    # [slug:edge.type_link_old.resolve_overlap_ambiguity]
    def test_edge_resolve_overlap_ambiguity_raises(self) -> None:
        """Verify resolving against two unifiable heads reports ambiguity."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_trait("Eq"),),
                impls=(_impl("Eq", TCon("Box", (INT,))), _impl("Eq", TCon("Box", (BOOL,)))),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", TCon("Box", (TVar("v"),)))

    # [slug:edge.type_link_old.resolve_visibility_scope]
    def test_edge_resolve_visibility_scope(self) -> None:
        """Verify impls are visible transitively while the trait stays direct-only."""
        self.sut.register_module(_module("a", traits=(_trait("T"),)))
        self.sut.register_module(
            _module("b", imports=("a",), type_decls=("Int",), impls=(_impl("T", INT),))
        )
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.register_module(_module("d", imports=("a", "b")))
        self.sut.check_workspace()
        self.assertEqual(self.sut.resolve_trait_impl("d", "T", INT), _impl("T", INT))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("c", "T", INT)

    # [slug:edge.type_link_old_impl.resolve_freshening_stable]
    def test_edge_resolve_freshening_stable(self) -> None:
        """Verify freshening and renaming do not change the chosen implementation."""
        implementation = _impl("Eq", TCon("Box", (TVar("alpha"),)))
        renamed = _impl("Eq", TCon("Box", (TVar("beta"),)))
        self.sut.register_module(_module("a", traits=(_trait("Eq"),), impls=(implementation,)))
        self.sut.register_module(_module("b", traits=(_trait("Eq"),), impls=(renamed,)))
        first = self.sut.resolve_trait_impl("a", "Eq", TCon("Box", (INT,)))
        second = self.sut.resolve_trait_impl("a", "Eq", TCon("Box", (BOOL,)))
        self.assertEqual(first, implementation)
        self.assertEqual(second, implementation)
        self.assertEqual(self.sut.resolve_trait_impl("b", "Eq", TCon("Box", (INT,))), renamed)

    # [slug:edge.type_link_old.occurs_check_proj]
    def test_edge_occurs_check_inside_projection(self) -> None:
        """Verify a variable occurring inside a projection target fails the occurs check."""
        trait = _trait(
            "M",
            methods=(_method("m", params=(TProj(TVar("a"), "M", "Item"),), ret=INT),),
            assoc_types=("Item",),
        )
        expression = Lam("x", TraitMethodCall("M", "m", Var("x"), (Var("x"),)))
        self.sut.register_module(
            _module("a", traits=(trait,), bindings=(BindingDef("bad", expression),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.proj_var_no_match]
    def test_edge_projection_on_variable_never_matches_concrete_terms(self) -> None:
        """Verify an unnormalized projection on a variable matches no constructor, function, or record impl."""
        projection = TProj(TVar("v"), "T", "Item")
        heads: tuple[TypeTerm, ...] = (
            TCon("Box", ()),
            TFun(INT, INT),
            TRecord((("f", INT),)),
        )
        for index, head in enumerate(heads):
            self.sut.register_module(
                _module(f"m{index}", traits=(_trait("T"),), impls=(_impl("T", head),))
            )
            with self.assertRaises(TraitCoherenceError):
                self.sut.resolve_trait_impl(f"m{index}", "T", projection)

    # [slug:edge.type_link_old.record_degenerate_shape]
    def test_edge_record_degenerate_shapes_fail_unification(self) -> None:
        """Verify duplicate fields and differing field sets fail inference unification."""
        duplicate = Record((("f", _lit()), ("f", _lit())))
        duplicated = Let("r", duplicate, FieldAccess(Var("r"), "f"))
        self.sut.register_module(_module("a", bindings=(BindingDef("bad", duplicated),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        trait = _trait(
            "T",
            methods=(_method("m", params=(TRecord((("f", INT),)),), ret=INT),),
        )
        duplicate_argument = Lam(
            "r",
            TraitMethodCall(
                "T",
                "m",
                Var("r"),
                (Record((("f", _lit()), ("f", _lit()))),),
            ),
        )
        self.sut.register_module(
            _module("b", traits=(trait,), bindings=(BindingDef("bad", duplicate_argument),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("b")
        differing_argument = Lam(
            "r",
            TraitMethodCall(
                "T",
                "m",
                Var("r"),
                (Record((("f", _lit()), ("g", _lit()))),),
            ),
        )
        self.sut.register_module(
            _module("c", traits=(trait,), bindings=(BindingDef("bad", differing_argument),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.impl_overlap_bounds_ignored]
    def test_edge_overlap_ignores_bounds(self) -> None:
        """Verify heads that unify are overlapping even when bounds differ."""
        eq = _trait("Eq")
        extra = _trait("Extra")
        impls = (
            _impl("Eq", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Extra", TVar("a")),)),
            _impl("Eq", TCon("Box", (TVar("a"),))),
        )
        self.sut.register_module(_module("a", traits=(eq, extra), impls=impls))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.assoc_binding_mismatch]
    def test_edge_assoc_binding_omission_raises(self) -> None:
        """Verify omitting a declared associated type binding is rejected in isolation."""
        trait = _trait("Wrap", assoc_types=("Item",))
        self.sut.register_module(_module("a", traits=(trait,), impls=(_impl("Wrap", INT),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.assoc_binding_mismatch]
    def test_edge_assoc_binding_repetition_raises(self) -> None:
        """Verify repeating an associated type binding is rejected in isolation."""
        trait = _trait("Wrap", assoc_types=("Item",))
        repeated = _impl("Wrap", INT, assoc_bindings=(("Item", INT), ("Item", BOOL)))
        self.sut.register_module(_module("a", traits=(trait,), impls=(repeated,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.assoc_binding_mismatch]
    def test_edge_assoc_binding_undeclared_raises(self) -> None:
        """Verify binding an undeclared associated type name is rejected in isolation."""
        trait = _trait("Wrap", assoc_types=("Item",))
        undeclared = _impl("Wrap", INT, assoc_bindings=(("Other", INT),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(undeclared,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.orphan_rule_boundary]
    def test_edge_orphan_rule_projection_head_is_legal(self) -> None:
        """Verify a projection head bypasses the orphan rule."""
        self.sut.register_module(_module("a", traits=(_trait("Eq"),)))
        projection_head = TProj(INT, "Other", "Item")
        self.sut.register_module(
            _module("b", imports=("a",), impls=(_impl("Eq", projection_head),))
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("b"))
        self.sut.register_module(
            _module("c", imports=("a",), impls=(_impl("Eq", TCon("Foreign", ())),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.trait_supertrait_cycle]
    def test_edge_trait_cycles_and_duplicates_raise(self) -> None:
        """Verify supertrait cycles and duplicate members are rejected."""
        cycle = (_trait("A", supertraits=("B",)), _trait("B", supertraits=("A",)))
        self.sut.register_module(_module("cycle", traits=cycle))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("cycle")
        self.sut.register_module(
            _module("methods", traits=(_trait("Eq", methods=(_method("eq"), _method("eq"))),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("methods")
        self.sut.register_module(_module("assoc", traits=(_trait("Eq", assoc_types=("I", "I")),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.supertrait_entailment_gap]
    def test_edge_supertrait_entailment_gap_raises(self) -> None:
        """Verify a supertrait candidate whose bounds are not entailed is rejected."""
        base = _trait("Base")
        eq = _trait("Eq", supertraits=("Base",))
        extra = _trait("Extra")
        other = _trait("Other")
        impls = (
            _impl("Base", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Extra", TVar("a")),)),
            _impl("Eq", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Other", TVar("a")),)),
        )
        self.sut.register_module(_module("a", traits=(base, eq, extra, other), impls=impls))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.duplicate_binding_names]
    def test_edge_duplicate_binding_names_raise(self) -> None:
        """Verify duplicate top-level binding names are rejected."""
        self.sut.register_module(
            _module("a", bindings=(BindingDef("x", _lit()), BindingDef("x", _lit("Bool"))))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.scc_joint_generalization]
    def test_edge_scc_joint_generalization(self) -> None:
        """Verify a mutual component generalizes jointly and supports polymorphic use."""
        forward = Lam("x", App(Var("g"), Var("x")))
        backward = Lam("x", App(Var("f"), Var("x")))
        self.sut.register_module(
            _module("a", bindings=(BindingDef("f", forward), BindingDef("g", backward)))
        )
        self.sut.check_workspace()
        expected = Scheme(("t0", "t1"), TFun(TVar("t0"), TVar("t1")))
        self.assertEqual(self.sut.query_binding_type("a", "f"), expected)
        self.assertEqual(self.sut.query_binding_type("a", "g"), expected)
        self.sut.register_module(
            _module(
                "b",
                imports=("a",),
                bindings=(
                    BindingDef("u", Lam("z", App(Var("a.f"), _lit()))),
                    BindingDef("v", Lam("z", App(Var("a.f"), _lit("Bool")))),
                ),
            )
        )
        self.sut.check_workspace()
        instantiated = Scheme(("t0", "t1"), TFun(TVar("t0"), TVar("t1")))
        self.assertEqual(self.sut.query_binding_type("b", "u"), instantiated)
        self.assertEqual(self.sut.query_binding_type("b", "v"), instantiated)
        self.assertEqual(self.sut.query_binding_type("a", "f"), expected)

    # [slug:edge.type_link_old.value_restriction_top_level]
    def test_edge_value_restriction_expansive_forms(self) -> None:
        """Verify expansive field access and trait dispatch with free variables are rejected."""
        record_field = FieldAccess(Record((("f", Lam("x", Var("x"))),)), "f")
        self.sut.register_module(_module("a", bindings=(BindingDef("bad", record_field),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        trait = _trait("Show", methods=(_method("identity", ret=TVar("a")),))
        dispatch = TraitMethodCall("Show", "identity", Lam("x", Var("x")))
        self.sut.register_module(
            _module("b", traits=(trait,), bindings=(BindingDef("bad", dispatch),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.ambiguous_constraint]
    def test_edge_ambiguous_constraint_raises(self) -> None:
        """Verify a constraint variable absent from the generalized body is ambiguous."""
        trait = _trait("Show", methods=(_method("show", ret=STRING),))
        ignored = App(
            Lam("ignored", Lam("x", Var("x"))),
            TraitMethodCall("Show", "show", Lam("q", Var("q"))),
        )
        expression = Lam("z", ignored)
        self.sut.register_module(
            _module("a", traits=(trait,), bindings=(BindingDef("bad", expression),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old_impl.invariant_acyclic_dag]
    def test_edge_invariant_acyclic_dag(self) -> None:
        """Verify the import graph stays acyclic across successful mutations."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self._assert_acyclic()
        self.sut.apply_workspace_batch([_module("d", imports=("c",))])
        self._assert_acyclic()
        self.sut.remove_module("d")
        self._assert_acyclic()

    # [slug:edge.type_link_old_impl.invariant_coherence]
    def test_edge_invariant_coherence(self) -> None:
        """Verify certified modules keep coherent trait impls across their closure."""
        trait = _trait("Eq", methods=(_method("eq", ret=BOOL),))
        implementation = _impl("Eq", INT)
        self.sut.register_module(_module("a", traits=(trait,), impls=(implementation,)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.resolve_trait_impl("b", "Eq", INT), implementation)

    def test_field_access_projects_present_field_from_multi_field_record(self) -> None:
        """Verify field projection yields the declared type of a present multi-field record field."""
        records = Record((("first", _lit()), ("second", _lit("String"))))
        first = Let("r", records, FieldAccess(Var("r"), "first"))
        second = Let("r", records, FieldAccess(Var("r"), "second"))
        self.sut.register_module(
            _module(
                "a",
                bindings=(BindingDef("first", first), BindingDef("second", second)),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "first"), Scheme((), INT))
        self.assertEqual(self.sut.query_binding_type("a", "second"), Scheme((), STRING))

    def test_field_access_absent_field_raises(self) -> None:
        """Verify projecting a genuinely absent record field raises a type check error."""
        record = Record((("f", _lit()),))
        expression = Let("r", record, FieldAccess(Var("r"), "missing"))
        self.sut.register_module(_module("a", bindings=(BindingDef("bad", expression),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_scc_ambiguous_constraint_across_siblings_raises(self) -> None:
        """Verify a sibling constraint variable absent from a member body is ambiguous."""
        trait = _trait("Show", methods=(_method("show", ret=STRING),))
        left = Lam(
            "x",
            Let("discard", Var("g"), Var("x")),
        )
        right = Lam(
            "x",
            Let("discard", Var("f"), TraitMethodCall("Show", "show", Var("x"))),
        )
        self.sut.register_module(
            _module("a", traits=(trait,), bindings=(BindingDef("f", left), BindingDef("g", right)))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_scc_shared_constraint_generalizes(self) -> None:
        """Verify a constraint on a shared SCC variable is accepted when every body mentions it."""
        trait = _trait("Show", methods=(_method("id", ret=TVar("a")),))
        left = Lam("x", App(Var("g"), TraitMethodCall("Show", "id", Var("x"))))
        right = Lam("x", App(Var("f"), Var("x")))
        self.sut.register_module(
            _module("a", traits=(trait,), bindings=(BindingDef("f", left), BindingDef("g", right)))
        )
        self.sut.check_workspace()
        expected = Scheme(
            ("t0", "t1"),
            TFun(TVar("t0"), TVar("t1")),
            (TraitConstraint("Show", TVar("t0")),),
        )
        self.assertEqual(self.sut.query_binding_type("a", "f"), expected)
        self.assertEqual(
            self.sut.query_binding_type("a", "g").body,
            TFun(TVar("t0"), TVar("t1")),
        )

    def test_module_ids_are_sorted(self) -> None:
        """Verify module identifiers are reported in sorted order."""
        self.sut.register_module(_module("b"))
        self.sut.register_module(_module("a"))
        self.assertEqual(self.sut.module_ids(), ("a", "b"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T01:07:41Z
# LAST_CHANGED: 2026-11-21T01:06:27Z
# CHANGES:
# - [2026-11-21T01:06:27Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:06:27Z
# CROSS_QA_A_AUDIT: 2026-11-21T01:07:39Z
# CROSS_QA_B_AUDIT: 2026-11-21T01:07:41Z
# QA_AUDIT: 2026-11-21T01:06:27Z
# TEST_REQ_AUDIT: 2026-11-21T01:06:32Z
# --- END AUTOFAB METADATA ---

"""Unit tests for the incremental Hindley-Milner type linker."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from type_link_old.lib import type_link_old
from type_link_old.lib import type_link_old_impl as target_impl


def _module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[type_link_old.TraitDef, ...] = (),
    impls: tuple[type_link_old.TraitImpl, ...] = (),
    bindings: tuple[type_link_old.BindingDef, ...] = (),
) -> type_link_old.ModuleDef:
    """Build a module definition with the supplied components."""
    return type_link_old.ModuleDef(module_id, imports, type_decls, traits, impls, bindings)


def _bind(name: str, expr: type_link_old.Expr) -> type_link_old.BindingDef:
    """Build a top-level binding definition."""
    return type_link_old.BindingDef(name, expr)


def _lit(kind: str) -> type_link_old.Expr:
    """Build a scalar literal expression."""
    return type_link_old.Lit(kind)


def _method(name: str, params: tuple[type_link_old.TypeTerm, ...], ret: type_link_old.TypeTerm) -> type_link_old.MethodSig:
    """Build a trait method signature."""
    return type_link_old.MethodSig(name, params, ret)


def _trait(
    name: str,
    type_param: str = "Self",
    supertraits: tuple[str, ...] = (),
    methods: tuple[type_link_old.MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
) -> type_link_old.TraitDef:
    """Build a trait definition."""
    return type_link_old.TraitDef(name, type_param, supertraits, methods, assoc_types)


def _impl(
    trait_name: str,
    head: type_link_old.TypeTerm,
    bounds: tuple[type_link_old.TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, type_link_old.TypeTerm], ...] = (),
) -> type_link_old.TraitImpl:
    """Build a trait implementation."""
    return type_link_old.TraitImpl(trait_name, head, bounds, assoc_bindings)


class TypeLinkerRegistrationTest(LifecycleTestCase):
    """Registration contract tests."""

    target = target_impl.TypeLinkerImpl

    def test_register_module_records_unchecked_state(self) -> None:
        """Verify registration records the module in an unchecked state."""
        module = _module("a", bindings=(_bind("x", _lit("Int")),))
        self.sut.register_module(module)  # [slug:type_link_old.register.ok] [slug:type_link_old_impl.inv.acyclic_dag]
        self.assertEqual(tuple(self.sut.module_ids()), ("a",))
        self.assertEqual(self.sut.get_module("a"), module)
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)  # [slug:type_link_old_impl.register.init_state]

    def test_register_duplicate_module_raises(self) -> None:
        """Verify duplicate registration is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.DuplicateModuleError):  # [slug:type_link_old.register.duplicate]
            self.sut.register_module(_module("a"))

    def test_register_self_import_raises(self) -> None:
        """Verify a self-referential import is rejected."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.register.self_cycle]
            self.sut.register_module(_module("a", imports=("a",)))

    def test_register_missing_import_raises(self) -> None:
        """Verify an unregistered import is rejected."""
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.register.missing_import]
            self.sut.register_module(_module("a", imports=("z",)))

    def test_register_permits_duplicate_registered_imports(self) -> None:
        """Verify duplicate registered import entries are accepted."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a", "a")))
        self.assertEqual(tuple(self.sut.module_ids()), ("a", "b"))


class TypeLinkerMutationTest(LifecycleTestCase):
    """Update, removal, batch, and check contract tests."""

    target = target_impl.TypeLinkerImpl

    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.update.unknown]
            self.sut.update_module(_module("a"))

    def test_update_missing_import_preserves_state(self) -> None:
        """Verify a rejected update preserves the prior module and check state."""
        original = _module("a", bindings=(_bind("x", _lit("Int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.update.missing_import]
            self.sut.update_module(_module("a", imports=("z",)))
        self.assertEqual(self.sut.get_module("a"), original)  # [slug:type_link_old_impl.update.preserve_on_error]
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_update_introducing_cycle_rolls_back(self) -> None:
        """Verify an update that introduces a dependency cycle is rolled back."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        original = _module("a")
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.update.cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag]
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a"), original)  # [slug:type_link_old_impl.update.preserve_on_error]

    def test_update_invalidates_module_and_dependents(self) -> None:
        """Verify updating a module marks it and its dependents unchecked."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_bind("y", type_link_old.Var("x")),)))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.sut.update_module(_module("a", bindings=(_bind("x", _lit("Bool")),)))  # [slug:type_link_old.update.ok]
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 2)

    def test_update_early_cutoff_skips_downstream(self) -> None:
        """Verify an alpha-equivalent updated signature skips downstream dependents."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_bind("y", type_link_old.Var("x")),)))
        self.sut.check_workspace()
        equivalent = _bind("x", type_link_old.App(type_link_old.Lam("q", type_link_old.Var("q")), _lit("Int")))
        self.sut.update_module(_module("a", bindings=(equivalent,)))
        report = self.sut.check_workspace()  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 1)

    def test_update_trait_change_forces_dependent_recheck(self) -> None:
        """Verify a changed trait definition re-checks downstream dependents."""
        trait = _trait("T", methods=(_method("m", (), type_link_old.TCon("Int")),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(_impl("T", type_link_old.TCon("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_bind("y", _lit("Bool")),)))
        self.sut.check_workspace()
        changed = _trait("T", methods=(_method("m", (), type_link_old.TCon("Int")), _method("n", (), type_link_old.TCon("Int"))))
        self.sut.update_module(_module("a", traits=(changed,), impls=(_impl("T", type_link_old.TCon("Int")),)))
        report = self.sut.check_workspace()  # [slug:type_link_old.check.early_cutoff]
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.skipped_modules, ())

    def test_remove_unknown_module_raises(self) -> None:
        """Verify removing an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.remove.unknown]
            self.sut.remove_module("a")

    def test_remove_imported_module_raises(self) -> None:
        """Verify removing a still-imported module is rejected."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.remove.imported]
            self.sut.remove_module("a")

    def test_remove_module_clears_state(self) -> None:
        """Verify removing an unimported module clears all bookkeeping."""
        self.sut.register_module(_module("a"))
        self.sut.check_workspace()
        self.sut.remove_module("a")  # [slug:type_link_old.remove.ok]
        self.assertEqual(tuple(self.sut.module_ids()), ())
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)

    def test_empty_batch_reports_all_certified_modules_skipped(self) -> None:
        """Verify an empty batch returns no checked modules and reports certified modules."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_bind("y", _lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(())  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a", "b"))
        self.assertEqual(report.total_bindings, 2)

    def test_batch_unknown_removal_raises(self) -> None:
        """Verify a batch removal of an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch((), ("z",))

    def test_batch_imported_removal_raises(self) -> None:
        """Verify a batch removal of a still-imported module is rejected."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch((), ("a",))

    def test_batch_remove_and_upsert_reinitializes(self) -> None:
        """Verify removing and upserting one module reinitializes it as fresh."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        replacement = _module("a", bindings=(_bind("x", _lit("Bool")),))
        report = self.sut.apply_workspace_batch((replacement,), ("a",))  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    def test_batch_missing_import_raises(self) -> None:
        """Verify a batch upsert declaring an unregistered import is rejected."""
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.batch.missing_import]
            self.sut.apply_workspace_batch((_module("a", imports=("z",)),))

    def test_batch_cycle_raises(self) -> None:
        """Verify a batch upsert that closes a dependency cycle is rejected."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.batch.cycle]
            self.sut.apply_workspace_batch((_module("a", imports=("b",)),))

    def test_batch_coherence_failure_rolls_back(self) -> None:
        """Verify a batch coherence failure leaves the workspace unchanged."""
        self.sut.register_module(_module("a"))
        self.sut.check_workspace()
        orphan = _impl("Foreign", type_link_old.TCon("Int"))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.batch.coherence_error]
            self.sut.apply_workspace_batch((_module("b", impls=(orphan,)),))
        self.assertEqual(tuple(self.sut.module_ids()), ("a",))  # [slug:type_link_old_impl.batch.staged_atomicity]

    def test_batch_type_failure_rolls_back(self) -> None:
        """Verify a batch inference failure leaves the workspace unchanged."""
        self.sut.register_module(_module("a"))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.batch.type_error]
            self.sut.apply_workspace_batch((_module("b", bindings=(_bind("x", type_link_old.App(_lit("Int"), _lit("Int"))),)),))
        self.assertEqual(tuple(self.sut.module_ids()), ("a",))  # [slug:type_link_old_impl.batch.staged_atomicity]

    def test_check_workspace_type_error_rolls_back(self) -> None:
        """Verify a failed workspace check preserves prior certified state."""
        self.sut.register_module(_module("a", bindings=(_bind("x", type_link_old.App(_lit("Int"), _lit("Int"))),)))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("a"))  # [slug:type_link_old_impl.check.rollback_on_error]
        self.assertEqual(self.sut.recheck_count("a"), 0)

    def test_check_workspace_coherence_error_rolls_back(self) -> None:
        """Verify a failed coherence check preserves prior certified state."""
        orphan = _impl("Foreign", type_link_old.TCon("Int"))
        self.sut.register_module(_module("a", impls=(orphan,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("a"))  # [slug:type_link_old_impl.check.rollback_on_error]

    def test_check_workspace_orders_modules_dependency_first(self) -> None:
        """Verify modules are verified in dependency-first order."""
        report = self.sut.apply_workspace_batch((_module("b", imports=("a",)), _module("a")))  # [slug:type_link_old.check.ok]
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.skipped_modules, ())
        report_again = self.sut.check_workspace()
        self.assertEqual(report_again.checked_modules, ())
        self.assertEqual(report_again.skipped_modules, ("a", "b"))


class TypeLinkerQueryTest(LifecycleTestCase):
    """Binding query and trait resolution tests."""

    target = target_impl.TypeLinkerImpl

    def test_query_unknown_module_raises(self) -> None:
        """Verify querying an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.query.unknown_module]
            self.sut.query_binding_type("a", "x")

    def test_query_unchecked_module_raises(self) -> None:
        """Verify querying an unchecked module is rejected."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            self.sut.query_binding_type("a", "x")

    def test_query_missing_binding_raises(self) -> None:
        """Verify querying an absent binding is rejected."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            self.sut.query_binding_type("a", "missing")

    def test_query_returns_alpha_normalized_scheme(self) -> None:
        """Verify a binding query returns the canonical alpha-normalized scheme."""
        identity = type_link_old.Lam("q", type_link_old.Var("q"))
        self.sut.register_module(_module("a", bindings=(_bind("id", identity),)))
        self.sut.check_workspace()
        expected = type_link_old.Scheme(("t0",), type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")))
        self.assertEqual(self.sut.query_binding_type("a", "id"), expected)  # [slug:type_link_old.query.ok]

    def test_resolve_unknown_module_raises(self) -> None:
        """Verify resolving in an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.resolve.unknown_module]
            self.sut.resolve_trait_impl("a", "T", type_link_old.TCon("Int"))

    def test_resolve_unknown_trait_raises(self) -> None:
        """Verify resolving an invisible trait is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("a", "Missing", type_link_old.TCon("Int"))

    def test_resolve_without_matching_impl_raises(self) -> None:
        """Verify resolving with no matching implementation is rejected."""
        trait = _trait("T")
        impl = _impl("T", type_link_old.TCon("Bool"))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("a", "T", type_link_old.TCon("Int"))

    def test_resolve_ambiguous_impl_raises(self) -> None:
        """Verify resolving a variable target unifying several implementations is rejected."""
        trait = _trait("T")
        impls = (_impl("T", type_link_old.TCon("Int")), _impl("T", type_link_old.TCon("Bool")))
        self.sut.register_module(_module("a", traits=(trait,), impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("a", "T", type_link_old.TVar("q"))

    def test_resolve_returns_unique_impl(self) -> None:
        """Verify resolving selects the unique visible implementation."""
        trait = _trait("T")
        impl = _impl("T", type_link_old.TCon("Int"))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        self.assertEqual(self.sut.resolve_trait_impl("a", "T", type_link_old.TCon("Int")), impl)  # [slug:type_link_old.resolve.ok]

    def test_resolve_parameterized_and_structural_heads(self) -> None:
        """Verify structural heads match structurally and reject shape mismatches."""
        box = _trait("Boxed")
        box_impl = _impl("Boxed", type_link_old.TCon("Box", (type_link_old.TVar("a"),)))
        function = _trait("Function")
        function_impl = _impl("Function", type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TCon("Int")))
        record = _trait("Recorded")
        record_impl = _impl("Recorded", type_link_old.TRecord((("x", type_link_old.TVar("a")),)))
        projection = _trait("Projected")
        projection_impl = _impl("Projected", type_link_old.TProj(type_link_old.TVar("a"), "P", "A"))
        self.sut.register_module(
            _module(
                "a",
                traits=(box, function, record, projection),
                impls=(box_impl, function_impl, record_impl, projection_impl),
            )
        )
        self.assertEqual(self.sut.resolve_trait_impl("a", "Boxed", type_link_old.TCon("Box", (type_link_old.TCon("Int"),))), box_impl)
        self.assertEqual(self.sut.resolve_trait_impl("a", "Function", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Int"))), function_impl)
        self.assertEqual(self.sut.resolve_trait_impl("a", "Recorded", type_link_old.TRecord((("x", type_link_old.TCon("Int")),))), record_impl)
        self.assertEqual(self.sut.resolve_trait_impl("a", "Projected", type_link_old.TProj(type_link_old.TCon("Int"), "P", "A")), projection_impl)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Boxed", type_link_old.TCon("Bag", (type_link_old.TCon("Int"),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Boxed", type_link_old.TCon("Box", (type_link_old.TCon("Int"), type_link_old.TCon("Int"))))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Recorded", type_link_old.TRecord((("y", type_link_old.TCon("Int")),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Projected", type_link_old.TProj(type_link_old.TCon("Int"), "P", "B"))

    def test_resolve_identical_variable_target(self) -> None:
        """Verify resolving a bare variable target against a variable head succeeds."""
        trait = _trait("AnyType")
        impl = _impl("AnyType", type_link_old.TVar("a"))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        self.assertEqual(self.sut.resolve_trait_impl("a", "AnyType", type_link_old.TVar("q")), impl)

    def test_resolve_occurs_check_rejects_recursive_targets(self) -> None:
        """Verify recursive unification targets fail the occurs check and match nothing."""
        cases = (
            ("OccursCon", type_link_old.TCon("Box", (type_link_old.TVar("q"),))),
            ("OccursFun", type_link_old.TFun(type_link_old.TVar("q"), type_link_old.TCon("Int"))),
            ("OccursRecord", type_link_old.TRecord((("x", type_link_old.TVar("q")),))),
            ("OccursProjection", type_link_old.TProj(type_link_old.TVar("q"), "P", "A")),
        )
        traits = []
        impls = []
        for trait_name, _ in cases:
            traits.append(_trait(trait_name))
            impls.append(_impl(trait_name, type_link_old.TVar("a")))
        self.sut.register_module(_module("a", traits=tuple(traits), impls=tuple(impls)))
        for trait_name, target in cases:
            with self.assertRaises(type_link_old.TraitCoherenceError):
                self.sut.resolve_trait_impl("a", trait_name, target)


class TypeLinkerInferenceTest(LifecycleTestCase):
    """Type inference contract tests."""

    target = target_impl.TypeLinkerImpl

    def _type_of(self, expression: type_link_old.Expr, module_id: str = "a") -> type_link_old.Scheme:
        """Check a single-binding module and return its inferred scheme."""
        self.sut.register_module(_module(module_id, bindings=(_bind("value", expression),)))
        self.sut.check_workspace()
        return self.sut.query_binding_type(module_id, "value")

    def test_literal_types(self) -> None:
        """Verify scalar literals infer their constructor types."""
        self.assertEqual(self._type_of(_lit("Int"), "a"), type_link_old.Scheme((), type_link_old.TCon("Int")))
        self.assertEqual(self._type_of(_lit("Bool"), "b"), type_link_old.Scheme((), type_link_old.TCon("Bool")))
        self.assertEqual(self._type_of(_lit("Str"), "c"), type_link_old.Scheme((), type_link_old.TCon("Str")))

    def test_identity_lambda_generalizes(self) -> None:
        """Verify an identity lambda generalizes to a quantified function type."""
        identity = type_link_old.Lam("q", type_link_old.Var("q"))
        expected = type_link_old.Scheme(("t0",), type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")))
        self.assertEqual(self._type_of(identity), expected)

    def test_application_instantiates_function(self) -> None:
        """Verify application unifies the callee arrow with the argument."""
        identity = type_link_old.Lam("q", type_link_old.Var("q"))
        application = type_link_old.App(identity, _lit("Str"))
        self.assertEqual(self._type_of(application), type_link_old.Scheme((), type_link_old.TCon("Str")))

    def test_let_is_polymorphic(self) -> None:
        """Verify a let-bound value can be instantiated at distinct types."""
        identity = type_link_old.Lam("q", type_link_old.Var("q"))
        expression = type_link_old.Let(
            "id",
            identity,
            type_link_old.App(type_link_old.Var("id"), type_link_old.App(type_link_old.Var("id"), _lit("Int"))),
        )
        self.assertEqual(self._type_of(expression), type_link_old.Scheme((), type_link_old.TCon("Int")))

    def test_let_value_is_generalized_in_environment(self) -> None:
        """Verify a let-bound lambda remains usable through a variable reference."""
        identity = type_link_old.Lam("q", type_link_old.Var("q"))
        expression = type_link_old.Let("id", identity, type_link_old.App(type_link_old.Var("id"), _lit("Bool")))
        self.assertEqual(self._type_of(expression), type_link_old.Scheme((), type_link_old.TCon("Bool")))

    def test_record_and_field_access(self) -> None:
        """Verify record literals and field projection infer structural types."""
        literal = type_link_old.Record((("y", _lit("Bool")), ("x", _lit("Int"))))
        self.assertEqual(
            self._type_of(literal, "a"),
            type_link_old.Scheme((), type_link_old.TRecord((("x", type_link_old.TCon("Int")), ("y", type_link_old.TCon("Bool"))))),
        )
        access = type_link_old.FieldAccess(type_link_old.Record((("x", _lit("Int")), ("y", _lit("Bool")))), "y")
        self.assertEqual(self._type_of(access, "b"), type_link_old.Scheme((), type_link_old.TCon("Bool")))

    def test_field_access_on_type_variable_constrains_record(self) -> None:
        """Verify projecting a field from an unknown type refines it to a record."""
        expression = type_link_old.Lam("r", type_link_old.FieldAccess(type_link_old.Var("r"), "x"))
        expected = type_link_old.Scheme(
            ("t0",),
            type_link_old.TFun(type_link_old.TRecord((("x", type_link_old.TVar("t0")),)), type_link_old.TVar("t0")),
        )
        self.assertEqual(self._type_of(expression), expected)

    def test_field_access_missing_field_raises(self) -> None:
        """Verify projecting an absent record field is rejected."""
        expression = type_link_old.FieldAccess(type_link_old.Record((("x", _lit("Int")),)), "y")
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self._type_of(expression)

    def test_field_access_on_non_record_raises(self) -> None:
        """Verify projecting a field from a non-record is rejected."""
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self._type_of(type_link_old.FieldAccess(_lit("Int"), "x"))

    def test_duplicate_record_fields_raise(self) -> None:
        """Verify record literals with duplicate field names are rejected."""
        expression = type_link_old.Record((("x", _lit("Int")), ("x", _lit("Bool"))))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.duplicate_record_fields]
            self._type_of(expression)

    def test_unification_failures_raise(self) -> None:
        """Verify incompatible function application and constructor misuse are rejected."""
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self._type_of(type_link_old.App(_lit("Int"), _lit("Int")), "a")
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self._type_of(type_link_old.App(_lit("Int"), _lit("Bool")), "b")

    def test_occurs_check_rejects_recursive_lambda(self) -> None:
        """Verify self-application violates the occurs check."""
        expression = type_link_old.Lam("q", type_link_old.App(type_link_old.Var("q"), type_link_old.Var("q")))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self._type_of(expression)

    def test_unknown_binding_raises(self) -> None:
        """Verify referencing an unknown binding is rejected."""
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self._type_of(type_link_old.Var("missing"))

    def test_value_restriction_rejects_ungeneralized_variables(self) -> None:
        """Verify expansive top-level expressions retaining free variables are rejected."""
        identity = type_link_old.Lam("q", type_link_old.Var("q"))
        expression = type_link_old.App(identity, identity)
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.value_restriction]
            self._type_of(expression)

    def test_import_resolution_prefers_local_then_first_import(self) -> None:
        """Verify bare references search imports in order and qualified references target one."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_module("c", bindings=(_bind("x", _lit("Str")),)))
        self.sut.register_module(
            _module(
                "b",
                imports=("a", "c"),
                bindings=(
                    _bind("y", type_link_old.Var("x")),
                    _bind("z", type_link_old.Var("a.x")),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("b", "y"), type_link_old.Scheme((), type_link_old.TCon("Int")))
        self.assertEqual(self.sut.query_binding_type("b", "z"), type_link_old.Scheme((), type_link_old.TCon("Int")))

    def test_import_resolution_failures_raise(self) -> None:
        """Verify unresolvable bare and qualified references are rejected."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_bind("y", type_link_old.Var("missing")),)))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()
        self.sut.register_module(_module("d", imports=("a",), bindings=(_bind("w", type_link_old.Var("a.nope")),)))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()


class TypeLinkerTraitTest(LifecycleTestCase):
    """Trait coherence, constraint reduction, and dispatch tests."""

    target = target_impl.TypeLinkerImpl

    def _check_bindings(self, traits: tuple[type_link_old.TraitDef, ...], impls: tuple[type_link_old.TraitImpl, ...], expression: type_link_old.Expr, module_id: str = "a") -> type_link_old.Scheme:
        """Check a module with one trait binding and return its scheme."""
        self.sut.register_module(_module(module_id, traits=traits, impls=impls, bindings=(_bind("value", expression),)))
        self.sut.check_workspace()
        return self.sut.query_binding_type(module_id, "value")

    def test_trait_method_dispatch_uses_visible_impl(self) -> None:
        """Verify a trait method call reduces its receiver constraint against an implementation."""
        trait = _trait("Show", methods=(_method("show", (), type_link_old.TCon("Int")),))
        impl = _impl("Show", type_link_old.TCon("Int"))
        expression = type_link_old.TraitMethodCall("Show", "show", _lit("Int"))
        self.assertEqual(self._check_bindings((trait,), (impl,), expression), type_link_old.Scheme((), type_link_old.TCon("Int")))  # [slug:type_link_old_impl.inv.coherence]

    def test_unknown_trait_method_call_raises(self) -> None:
        """Verify dispatching on an invisible trait or unknown method is rejected."""
        trait = _trait("Show", methods=(_method("show", (), type_link_old.TCon("Int")),))
        impl = _impl("Show", type_link_old.TCon("Int"))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self._check_bindings((trait,), (impl,), type_link_old.TraitMethodCall("Other", "show", _lit("Int")), "a")
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self._check_bindings((trait,), (impl,), type_link_old.TraitMethodCall("Show", "missing", _lit("Int")), "b")

    def test_missing_impl_for_concrete_receiver_raises(self) -> None:
        """Verify a concrete receiver without a matching implementation is rejected."""
        trait = _trait("Show", methods=(_method("show", (), type_link_old.TCon("Int")),))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self._check_bindings((trait,), (), type_link_old.TraitMethodCall("Show", "show", _lit("Int")))

    def test_trait_method_arity_mismatch_raises(self) -> None:
        """Verify trait method calls respect the declared arity."""
        trait = _trait("Show", methods=(_method("show", (type_link_old.TCon("Int"),), type_link_old.TCon("Int")),))
        impl = _impl("Show", type_link_old.TCon("Int"))
        with self.assertRaises(type_link_old.TypeCheckError):
            self._check_bindings((trait,), (impl,), type_link_old.TraitMethodCall("Show", "show", _lit("Int")))

    def test_unknown_trait_in_impl_is_orphan(self) -> None:
        """Verify implementing an invisible trait on a foreign head violates the orphan rule."""
        impl = _impl("Foreign", type_link_old.TCon("Int"))
        self.sut.register_module(_module("a", impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_local_head_impl_is_permitted(self) -> None:
        """Verify a foreign trait implemented on a locally declared head is allowed."""
        trait = _trait("Foreign")
        impl = _impl("Foreign", type_link_old.TCon("Local"))
        self.sut.register_module(_module("a", type_decls=("Local",), traits=(trait,), impls=(impl,)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))

    def test_overlapping_impls_raise(self) -> None:
        """Verify two visible implementations with overlapping heads are rejected."""
        trait = _trait("T")
        impls = (_impl("T", type_link_old.TVar("a")), _impl("T", type_link_old.TCon("Int")))
        self.sut.register_module(_module("a", traits=(trait,), impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_duplicate_trait_members_raise(self) -> None:
        """Verify duplicate trait method and associated type names are rejected."""
        duplicate_methods = _trait("T", methods=(_method("m", (), type_link_old.TCon("Int")), _method("m", (), type_link_old.TCon("Int"))))
        self.sut.register_module(_module("a", traits=(duplicate_methods,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()
        duplicate_assoc = _trait("U", assoc_types=("A", "A"))
        self.sut.register_module(_module("b", traits=(duplicate_assoc,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_supertrait_cycle_raises(self) -> None:
        """Verify a supertrait cycle is rejected."""
        traits = (_trait("A", supertraits=("B",)), _trait("B", supertraits=("A",)))
        self.sut.register_module(_module("a", traits=traits))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_supertrait_entailment_requires_matching_impl(self) -> None:
        """Verify an implementation requires a visible matching supertrait implementation."""
        traits = (_trait("Eq"), _trait("Ord", supertraits=("Eq",)))
        impls = (_impl("Ord", type_link_old.TCon("Int")),)
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_supertrait_entailment_succeeds_with_impl(self) -> None:
        """Verify a matching supertrait implementation satisfies entailment."""
        traits = (_trait("Eq"), _trait("Ord", supertraits=("Eq",)))
        impls = (_impl("Ord", type_link_old.TCon("Int")), _impl("Eq", type_link_old.TCon("Int")))
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old_impl.inv.coherence]

    def test_bounded_supertrait_entailment_requires_bounds(self) -> None:
        """Verify supertrait entailment requires the implementing bounds."""
        traits = (_trait("Show"), _trait("Eq"), _trait("Ord", supertraits=("Eq",)))
        bound = type_link_old.TraitConstraint("Show", type_link_old.TVar("a"))
        impls = (
            _impl("Ord", type_link_old.TCon("Int")),
            _impl("Eq", type_link_old.TCon("Int"), bounds=(bound,)),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_supertrait_subsumption_drops_redundant_constraint(self) -> None:
        """Verify a supertrait-subsumed residual constraint is dropped."""
        index = _trait("Index", methods=(_method("at", (), type_link_old.TCon("Int")),))
        ordered = _trait("Ordered", supertraits=("Index",), methods=(_method("compare", (), type_link_old.TCon("Int")),))
        impls = (
            _impl("Index", type_link_old.TVar("a")),
            _impl("Ordered", type_link_old.TVar("a")),
        )
        expression = type_link_old.Lam(
            "r",
            type_link_old.Record(
                (
                    ("first", type_link_old.TraitMethodCall("Index", "at", type_link_old.Var("r"))),
                    ("second", type_link_old.TraitMethodCall("Ordered", "compare", type_link_old.Var("r"))),
                )
            ),
        )
        scheme = self._check_bindings((index, ordered), impls, expression)
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(scheme.constraints, (type_link_old.TraitConstraint("Ordered", type_link_old.TVar("t0")),))

    def test_cyclic_bound_discharge_raises(self) -> None:
        """Verify recursive concrete constraint discharge eventually fails."""
        trait = _trait("Loop", methods=(_method("step", (), type_link_old.TCon("Int")),))
        bound = type_link_old.TraitConstraint("Loop", type_link_old.TCon("Int"))
        impl = _impl("Loop", type_link_old.TCon("Int"), bounds=(bound,))
        expression = type_link_old.TraitMethodCall("Loop", "step", _lit("Int"))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.cyclic_bound_discharge]
            self._check_bindings((trait,), (impl,), expression)

    def test_mutually_recursive_ambiguous_constraint_raises(self) -> None:
        """Verify a constraint on a generalized variable absent from the binding type is rejected."""
        trait = _trait(
            "A",
            methods=(
                _method("fixed", (), type_link_old.TCon("Int")),
                _method("variable", (), type_link_old.TVar("Self")),
            ),
        )
        impl = _impl("A", type_link_old.TCon("Int"))
        bindings = (
            _bind("f", type_link_old.TraitMethodCall("A", "fixed", type_link_old.Var("g"))),
            _bind("g", type_link_old.TraitMethodCall("A", "variable", type_link_old.Var("f"))),
        )
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,), bindings=bindings))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.scc_ambiguity]
            self.sut.check_workspace()

    def test_parameterized_trait_method_result(self) -> None:
        """Verify parameterized constructor types flow through trait method results."""
        trait = _trait("Wrapped", methods=(_method("wrap", (), type_link_old.TCon("Box", (type_link_old.TVar("Self"),))),))
        impl = _impl("Wrapped", type_link_old.TCon("Int"))
        expression = type_link_old.Lam("q", type_link_old.TraitMethodCall("Wrapped", "wrap", _lit("Int")))
        scheme = self._check_bindings((trait,), (impl,), expression)
        expected = type_link_old.Scheme(
            ("t0", "t1"),
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TCon("Box", (type_link_old.TVar("t1"),))),
        )
        self.assertEqual(scheme, expected)

    def test_projection_types_flow_through_methods(self) -> None:
        """Verify associated type projections are retained and unified structurally."""
        container = _trait(
            "Container",
            methods=(
                _method("first", (), type_link_old.TProj(type_link_old.TVar("Self"), "Container", "Item")),
                _method("put", (type_link_old.TProj(type_link_old.TVar("Self"), "Container", "Item"),), type_link_old.TCon("Int")),
            ),
            assoc_types=("Item",),
        )
        impl = _impl("Container", type_link_old.TCon("Int"), assoc_bindings=(("Item", type_link_old.TCon("Int")),))
        expression = type_link_old.TraitMethodCall(
            "Container",
            "put",
            _lit("Int"),
            (type_link_old.TraitMethodCall("Container", "first", _lit("Int")),),
        )
        scheme = self._check_bindings((container,), (impl,), expression)
        self.assertEqual(scheme, type_link_old.Scheme((), type_link_old.TCon("Int")))

    def test_projection_method_result_scheme(self) -> None:
        """Verify a projection-returning method generalizes its target variable."""
        container = _trait(
            "Container",
            methods=(_method("first", (), type_link_old.TProj(type_link_old.TVar("Self"), "Container", "Item")),),
            assoc_types=("Item",),
        )
        impl = _impl("Container", type_link_old.TCon("Int"), assoc_bindings=(("Item", type_link_old.TCon("Int")),))
        expression = type_link_old.Lam("q", type_link_old.TraitMethodCall("Container", "first", _lit("Int")))
        scheme = self._check_bindings((container,), (impl,), expression)
        expected = type_link_old.Scheme(
            ("t0", "t1"),
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TProj(type_link_old.TVar("t1"), "Container", "Item")),
        )
        self.assertEqual(scheme, expected)

    def test_projection_mismatch_raises(self) -> None:
        """Verify unifying projections with different traits is rejected."""
        container = _trait(
            "Container",
            methods=(
                _method("first", (), type_link_old.TProj(type_link_old.TVar("Self"), "Container", "Item")),
                _method("put", (type_link_old.TProj(type_link_old.TVar("Self"), "Container", "Item"),), type_link_old.TCon("Int")),
            ),
            assoc_types=("Item",),
        )
        other = _trait(
            "Other",
            methods=(_method("first", (), type_link_old.TProj(type_link_old.TVar("Self"), "Other", "Item")),),
            assoc_types=("Item",),
        )
        impls = (
            _impl("Container", type_link_old.TCon("Int")),
            _impl("Other", type_link_old.TCon("Int")),
        )
        expression = type_link_old.TraitMethodCall(
            "Container",
            "put",
            _lit("Int"),
            (type_link_old.TraitMethodCall("Other", "first", _lit("Int")),),
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.coherence_error]
            self._check_bindings((container, other), impls, expression)

    def test_duplicate_record_fields_in_declarations_raise(self) -> None:
        """Verify duplicate record fields in trait signatures and impl declarations are rejected."""
        duplicate_record = type_link_old.TRecord((("x", type_link_old.TCon("Int")), ("x", type_link_old.TCon("Bool"))))
        trait = _trait("T", methods=(_method("m", (duplicate_record,), type_link_old.TCon("Int")),))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
            self.sut.check_workspace()
        local_trait = _trait("U")
        impl = _impl("U", duplicate_record)
        self.sut.register_module(_module("b", traits=(local_trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
            self.sut.check_workspace()

    def test_structural_supertrait_matching_shapes(self) -> None:
        """Verify supertrait entailment matches arrow, record, and projection heads."""
        arrow_trait = _trait("ArrowBase")
        arrow_super = _trait("ArrowDerived", supertraits=("ArrowBase",))
        record_trait = _trait("RecordBase")
        record_super = _trait("RecordDerived", supertraits=("RecordBase",))
        projection_trait = _trait("ProjectionBase")
        projection_super = _trait("ProjectionDerived", supertraits=("ProjectionBase",))
        traits = (arrow_trait, arrow_super, record_trait, record_super, projection_trait, projection_super)
        impls = (
            _impl("ArrowBase", type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TCon("Int"))),
            _impl("ArrowDerived", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Int"))),
            _impl("RecordBase", type_link_old.TRecord((("x", type_link_old.TVar("a")),))),
            _impl("RecordDerived", type_link_old.TRecord((("x", type_link_old.TCon("Int")),))),
            _impl("ProjectionBase", type_link_old.TProj(type_link_old.TVar("a"), "P", "A")),
            _impl("ProjectionDerived", type_link_old.TProj(type_link_old.TCon("Int"), "P", "A")),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))

    def test_structural_supertrait_mismatch_raises(self) -> None:
        """Verify supertrait entailment fails when the visible head shape does not match."""
        base = _trait("Base")
        derived = _trait("Derived", supertraits=("Base",))
        impls = (
            _impl("Base", type_link_old.TCon("Box", (type_link_old.TVar("a"),))),
            _impl("Derived", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Int"))),
        )
        self.sut.register_module(_module("a", traits=(base, derived), impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_undeclared_supertrait_is_tolerated(self) -> None:
        """Verify an undeclared supertrait name contributes no entailment obligation."""
        trait = _trait("T", supertraits=("Missing",))
        self.sut.register_module(_module("a", traits=(trait,)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))

    def test_constraint_reduction_scans_impls_of_other_traits(self) -> None:
        """Verify constraint reduction skips implementations of unrelated traits."""
        first = _trait("First", methods=(_method("m", (), type_link_old.TCon("Int")),))
        second = _trait("Second", methods=(_method("m", (), type_link_old.TCon("Int")),))
        impls = (_impl("Second", type_link_old.TCon("Int")), _impl("First", type_link_old.TCon("Int")))
        expression = type_link_old.TraitMethodCall("First", "m", _lit("Int"))
        scheme = self._check_bindings((first, second), impls, expression)
        self.assertEqual(scheme, type_link_old.Scheme((), type_link_old.TCon("Int")))

    def test_constraint_reduction_rejects_constructor_name_mismatch(self) -> None:
        """Verify constraints whose receivers use another constructor are rejected."""
        trait = _trait("MismatchName", methods=(_method("m", (), type_link_old.TCon("Int")),))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_bindings(
                (trait,),
                (_impl("MismatchName", type_link_old.TCon("Bool")),),
                type_link_old.TraitMethodCall("MismatchName", "m", _lit("Int")),
            )

    def test_constraint_reduction_rejects_constructor_arity_mismatch(self) -> None:
        """Verify constraints whose receivers have another constructor arity are rejected."""
        trait = _trait("MismatchArity", methods=(_method("m", (), type_link_old.TCon("Int")),))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_bindings(
                (trait,),
                (_impl("MismatchArity", type_link_old.TCon("Int", (type_link_old.TVar("a"),))),),
                type_link_old.TraitMethodCall("MismatchArity", "m", _lit("Int")),
            )

    def test_constraint_reduction_rejects_record_field_mismatch(self) -> None:
        """Verify constraints on records with another field shape are rejected."""
        trait = _trait("MismatchRecord", methods=(_method("m", (), type_link_old.TCon("Int")),))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_bindings(
                (trait,),
                (_impl("MismatchRecord", type_link_old.TRecord((("x", type_link_old.TVar("a")),))),),
                type_link_old.TraitMethodCall("MismatchRecord", "m", type_link_old.Record((("y", _lit("Int")),))),
            )

    def test_constraint_reduction_rejects_projection_mismatch(self) -> None:
        """Verify constraints on projections of another trait are rejected."""
        container = _trait(
            "Container",
            methods=(_method("first", (), type_link_old.TProj(type_link_old.TVar("Self"), "Container", "Item")),),
            assoc_types=("Item",),
        )
        mismatch = _trait("MismatchProjection", methods=(_method("m", (), type_link_old.TCon("Int")),))
        impls = (
            _impl("Container", type_link_old.TCon("Int")),
            _impl("MismatchProjection", type_link_old.TProj(type_link_old.TVar("a"), "Other", "Item")),
        )
        expression = type_link_old.TraitMethodCall(
            "MismatchProjection",
            "m",
            type_link_old.TraitMethodCall("Container", "first", _lit("Int")),
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_bindings((container, mismatch), impls, expression)

    def test_update_invalidates_diamond_dependents(self) -> None:
        """Verify an update invalidates every transitive dependent across a diamond."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("a",)))
        self.sut.register_module(_module("d", imports=("b", "c")))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_bind("x", _lit("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("c"))
        self.assertFalse(self.sut.is_module_checked("d"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T17:04:18Z
# LAST_CHANGED: 2026-11-22T17:04:18Z
# CHANGES:
# - [2026-11-22T17:04:18Z] [kind:behavior] [Lines: NEW] Delta: Updated +90 (_module, _bind, _lit, _method)
# COVERAGE_AUDIT: 2026-11-22T17:04:18Z
# QA_AUDIT: 2026-11-22T17:04:18Z
# TEST_REQ_AUDIT: 2026-11-22T17:04:18Z
# --- END AUTOFAB METADATA ---

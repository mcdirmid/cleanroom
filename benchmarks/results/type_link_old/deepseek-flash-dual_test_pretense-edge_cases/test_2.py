"""Unit tests for the incremental Hindley-Milner type linker implementation."""

from __future__ import annotations

import unittest
from typing import cast

from support.lib.lifecycle import LifecycleTestCase

from type_link_old.lib_a import type_link_old, type_link_old_impl

INT = type_link_old.TCon("Int")
STR = type_link_old.TCon("Str")
BOOL = type_link_old.TCon("Bool")


def _lit(kind: str) -> type_link_old.Expr:
    return type_link_old.Lit(kind)


def _binding(name: str, expr: type_link_old.Expr) -> type_link_old.BindingDef:
    return type_link_old.BindingDef(name, expr)


def _module(
    module_id: str,
    *,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[type_link_old.TraitDef, ...] = (),
    impls: tuple[type_link_old.TraitImpl, ...] = (),
    bindings: tuple[type_link_old.BindingDef, ...] = (),
) -> type_link_old.ModuleDef:
    return type_link_old.ModuleDef(
        module_id,
        imports=imports,
        type_decls=type_decls,
        traits=traits,
        impls=impls,
        bindings=bindings,
    )


def _show_trait() -> type_link_old.TraitDef:
    return type_link_old.TraitDef(
        "Show",
        "a",
        methods=(type_link_old.MethodSig("show", (), STR),),
    )


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit test for the incremental type linker singleton."""

    target = type_link_old_impl.TypeLinkerImpl

    def _checked(self, module: type_link_old.ModuleDef) -> None:
        self.sut.register_module(module)
        self.sut.check_workspace()

    def test_register_records_unchecked_module(self) -> None:  # [slug:type_link_old.register.ok] [slug:type_link_old_impl.register.init_state] [slug:type_link_old_impl.inv.acyclic_dag]
        """Verify registration stores a module in an unchecked state with a zero re-check count."""
        module = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        self.sut.register_module(module)
        self.assertEqual(set(self.sut.module_ids()), {"alpha"})
        self.assertEqual(self.sut.get_module("alpha"), module)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    def test_register_duplicate_module_raises(self) -> None:  # [slug:type_link_old.register.duplicate]
        """Verify duplicate registration raises the contracted duplicate error."""
        module = _module("alpha")
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.DuplicateModuleError):
            self.sut.register_module(module)

    def test_register_self_import_raises(self) -> None:  # [slug:type_link_old.register.self_cycle]
        """Verify a self import is rejected as a dependency cycle."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.register_module(_module("alpha", imports=("alpha",)))

    def test_register_missing_import_raises(self) -> None:  # [slug:type_link_old.register.missing_import]
        """Verify registration rejects an import that is not registered."""
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.register_module(_module("alpha", imports=("missing",)))

    def test_update_replaces_module_and_invalidates_dependents(self) -> None:  # [slug:type_link_old.update.ok] [slug:type_link_old_impl.inv.acyclic_dag]
        """Verify updating a module defers re-checking to the next workspace pass."""
        first = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        dependent = _module("beta", imports=("alpha",), bindings=(_binding("two", _lit("Str")),))
        self.sut.register_module(first)
        self.sut.register_module(dependent)
        self.sut.check_workspace()
        replacement = _module("alpha", bindings=(_binding("one", _lit("Str")),))
        self.sut.update_module(replacement)
        self.assertEqual(self.sut.get_module("alpha"), replacement)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertFalse(self.sut.is_module_checked("beta"))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertTrue(self.sut.is_module_checked("beta"))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    def test_update_unknown_module_raises(self) -> None:  # [slug:type_link_old.update.unknown]
        """Verify updating an unregistered module raises the unknown module error."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.update_module(_module("ghost"))

    def test_update_missing_import_raises(self) -> None:  # [slug:type_link_old.update.missing_import]
        """Verify updating a module with an unregistered import is rejected."""
        self.sut.register_module(_module("alpha"))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.update_module(_module("alpha", imports=("missing",)))

    def test_update_cycle_preserves_module(self) -> None:  # [slug:type_link_old.update.cycle_rollback] [slug:type_link_old_impl.update.preserve_on_error]
        """Verify an update introducing a cycle preserves the previous module definition."""
        first = _module("alpha")
        dependent = _module("beta", imports=("alpha",))
        self.sut.register_module(first)
        self.sut.register_module(dependent)
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.update_module(_module("alpha", imports=("beta",)))
        self.assertEqual(self.sut.get_module("alpha"), first)

    def test_remove_module(self) -> None:  # [slug:type_link_old.remove.ok]
        """Verify removing an unimported module deletes it from the workspace."""
        self.sut.register_module(_module("alpha"))
        self.sut.remove_module("alpha")
        self.assertEqual(set(self.sut.module_ids()), set())

    def test_remove_unknown_module_raises(self) -> None:  # [slug:type_link_old.remove.unknown]
        """Verify removing an unregistered module raises the unknown module error."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.remove_module("ghost")

    def test_remove_imported_module_raises(self) -> None:  # [slug:type_link_old.remove.imported]
        """Verify removing a still imported module raises the missing import error."""
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(_module("beta", imports=("alpha",)))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.remove_module("alpha")

    def test_batch_applies_upserts_and_removals(self) -> None:  # [slug:type_link_old.batch.commit_ok]
        """Verify a batch commits upserts, checks them, and removes disposable modules."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        beta = _module("beta", imports=("alpha",), bindings=(_binding("two", _lit("Str")),))
        report = self.sut.apply_workspace_batch((alpha, beta))
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(report.total_bindings, 2)
        self.assertEqual(set(self.sut.module_ids()), {"alpha", "beta"})
        removal = self.sut.apply_workspace_batch((), ("beta",))
        self.assertEqual(set(self.sut.module_ids()), {"alpha"})
        self.assertNotIn("beta", removal.checked_modules)

    def test_batch_unknown_removal_raises(self) -> None:  # [slug:type_link_old.batch.removal_error]
        """Verify a batch rejects removal of an unregistered module."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.apply_workspace_batch((), ("ghost",))

    def test_batch_imported_removal_raises(self) -> None:  # [slug:type_link_old.batch.removal_error]
        """Verify a batch rejects removal of a module that survives as an import."""
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(_module("beta", imports=("alpha",)))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch((), ("alpha",))

    def test_batch_missing_import_raises(self) -> None:  # [slug:type_link_old.batch.missing_import]
        """Verify a batch rejects a resulting module with an unregistered import."""
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch((_module("alpha", imports=("missing",)),))

    def test_batch_cycle_raises(self) -> None:  # [slug:type_link_old.batch.cycle]
        """Verify a batch rejects a resulting import cycle."""
        alpha = _module("alpha", imports=("beta",))
        beta = _module("beta", imports=("alpha",))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.apply_workspace_batch((alpha, beta))

    def test_batch_coherence_error_raises(self) -> None:  # [slug:type_link_old.batch.coherence_error] [slug:type_link_old_impl.inv.coherence]
        """Verify a batch rejects duplicated trait method declarations."""
        trait = type_link_old.TraitDef(
            "Show",
            "a",
            methods=(
                type_link_old.MethodSig("show", (), STR),
                type_link_old.MethodSig("show", (), INT),
            ),
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.apply_workspace_batch((_module("alpha", traits=(trait,)),))

    def test_batch_type_error_raises(self) -> None:  # [slug:type_link_old.batch.type_error]
        """Verify a batch rejects a module whose binding references an unbound name."""
        bad = _module("alpha", bindings=(_binding("bad", type_link_old.Var("missing")),))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.apply_workspace_batch((bad,))

    def test_batch_staged_atomicity(self) -> None:  # [slug:type_link_old_impl.batch.staged_atomicity]
        """Verify a failed batch leaves registered modules and re-check counts unchanged."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        self.sut.register_module(alpha)
        self.sut.check_workspace()
        bad = _module("beta", bindings=(_binding("bad", type_link_old.Var("missing")),))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.apply_workspace_batch((bad,))
        self.assertEqual(set(self.sut.module_ids()), {"alpha"})
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_check_workspace_topological_order(self) -> None:  # [slug:type_link_old.check.ok] [slug:type_link_old_impl.inv.acyclic_dag]
        """Verify workspace checking visits modules in dependency-first order."""
        self.sut.register_module(_module("alpha", bindings=(_binding("one", _lit("Int")),)))
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("two", _lit("Str")),))
        )
        self.sut.register_module(
            _module("gamma", imports=("beta",), bindings=(_binding("three", _lit("Bool")),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta", "gamma"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 3)
        self.assertTrue(self.sut.is_module_checked("gamma"))
        self.assertEqual(self.sut.recheck_count("gamma"), 1)

    def test_check_coherence_error_raises(self) -> None:  # [slug:type_link_old.check.coherence_error] [slug:type_link_old_impl.inv.coherence]
        """Verify coherence violations surface during a workspace check."""
        trait = type_link_old.TraitDef(
            "Show",
            "a",
            methods=(
                type_link_old.MethodSig("show", (), STR),
                type_link_old.MethodSig("show", (), INT),
            ),
        )
        self.sut.register_module(_module("alpha", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_check_type_error_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify inference failures surface during a workspace check."""
        self.sut.register_module(
            _module("alpha", bindings=(_binding("bad", type_link_old.Var("missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_check_early_cutoff_skips_dependents(self) -> None:  # [slug:type_link_old_impl.check.early_cutoff]
        """Verify an alpha-equivalent upstream signature skips unchanged dependents."""
        first = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        dependent = _module("beta", imports=("alpha",), bindings=(_binding("two", _lit("Str")),))
        self.sut.register_module(first)
        self.sut.register_module(dependent)
        self.sut.check_workspace()
        rewritten = _module(
            "alpha",
            bindings=(
                _binding(
                    "one",
                    type_link_old.Let("scratch", _lit("Int"), type_link_old.Var("scratch")),
                ),
            ),
        )
        self.sut.update_module(rewritten)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    def test_check_rollback_on_error(self) -> None:  # [slug:type_link_old_impl.check.rollback_on_error]
        """Verify a failed check preserves prior certified re-check counts."""
        self.sut.register_module(_module("alpha", bindings=(_binding("one", _lit("Int")),)))
        self.sut.register_module(
            _module("beta", bindings=(_binding("bad", type_link_old.Var("missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    def test_query_unknown_module_raises(self) -> None:  # [slug:type_link_old.query.unknown_module]
        """Verify querying an unregistered module raises the unknown module error."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("ghost", "one")

    def test_query_unchecked_or_missing_binding_raises(self) -> None:  # [slug:type_link_old.query.missing_or_unchecked]
        """Verify querying before certification raises the type check error."""
        self.sut.register_module(_module("alpha", bindings=(_binding("one", _lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "one")
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "absent")

    def test_query_returns_principal_scheme(self) -> None:  # [slug:type_link_old.query.ok]
        """Verify querying returns the canonical principal scheme for a binding."""
        self._checked(_module("alpha", bindings=(_binding("identity", type_link_old.Lam("x", type_link_old.Var("x"))),)))
        scheme = self.sut.query_binding_type("alpha", "identity")
        self.assertEqual(
            scheme,
            type_link_old.Scheme(
                ("t0",),
                type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
            ),
        )

    def test_resolve_unknown_module_raises(self) -> None:  # [slug:type_link_old.resolve.unknown_module]
        """Verify resolving in an unregistered module raises the unknown module error."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.resolve_trait_impl("ghost", "Show", INT)

    def test_resolve_trait_impl(self) -> None:  # [slug:type_link_old.resolve.ok]
        """Verify resolution returns the unique visible implementation matching a target."""
        impl = type_link_old.TraitImpl("Show", INT)
        self._checked(_module("alpha", traits=(_show_trait(),), impls=(impl,)))
        self.assertEqual(self.sut.resolve_trait_impl("alpha", "Show", INT), impl)

    def test_resolve_missing_impl_raises(self) -> None:  # [slug:type_link_old.resolve.error]
        """Verify resolution fails when no visible implementation matches the target."""
        self._checked(_module("alpha", traits=(_show_trait(),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", INT)

    def test_resolve_invisible_trait_raises(self) -> None:  # [slug:type_link_old.resolve.error]
        """Verify resolution fails when the trait is not visible from the module."""
        self._checked(_module("alpha"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", INT)

    def test_literal_and_application_types(self) -> None:  # [slug:type_link_old.query.ok]
        """Verify literal and application inference produce concrete constructor types."""
        module = _module(
            "alpha",
            bindings=(
                _binding("identity", type_link_old.Lam("x", type_link_old.Var("x"))),
                _binding("applied", type_link_old.App(type_link_old.Var("identity"), _lit("Int"))),
            ),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "applied"), type_link_old.Scheme((), INT))

    def test_let_polymorphism_instantiates_independently(self) -> None:  # [slug:type_link_old.query.ok]
        """Verify let-generalized bindings instantiate independently at each use site."""
        expression = type_link_old.Let(
            "identity",
            type_link_old.Lam("x", type_link_old.Var("x")),
            type_link_old.Record(
                (
                    ("a", type_link_old.App(type_link_old.Var("identity"), _lit("Int"))),
                    ("b", type_link_old.App(type_link_old.Var("identity"), _lit("Str"))),
                )
            ),
        )
        self._checked(_module("alpha", bindings=(_binding("pair", expression),)))
        self.assertEqual(
            self.sut.query_binding_type("alpha", "pair"),
            type_link_old.Scheme(
                (),
                type_link_old.TRecord((("a", INT), ("b", STR))),
            ),
        )

    def test_record_type_and_field_access(self) -> None:  # [slug:type_link_old.query.ok]
        """Verify record construction and closed field projection infer the expected types."""
        module = _module(
            "alpha",
            bindings=(
                _binding(
                    "values",
                    type_link_old.Record((("a", _lit("Int")), ("b", _lit("Str")))),
                ),
                _binding("chosen", type_link_old.FieldAccess(type_link_old.Var("values"), "b")),
            ),
        )
        self._checked(module)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "values"),
            type_link_old.Scheme((), type_link_old.TRecord((("a", INT), ("b", STR)))),
        )
        self.assertEqual(self.sut.query_binding_type("alpha", "chosen"), type_link_old.Scheme((), STR))

    def test_cross_module_binding_lookup(self) -> None:  # [slug:type_link_old.query.ok]
        """Verify bare and module-qualified references resolve against direct imports."""
        self._checked(_module("alpha", bindings=(_binding("value", _lit("Int")),)))
        module = _module(
            "beta",
            imports=("alpha",),
            bindings=(
                _binding("bare", type_link_old.Var("value")),
                _binding("qualified", type_link_old.Var("alpha.value")),
            ),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("beta", "bare"), type_link_old.Scheme((), INT))
        self.assertEqual(self.sut.query_binding_type("beta", "qualified"), type_link_old.Scheme((), INT))

    def test_trait_method_constraint_generalization(self) -> None:  # [slug:type_link_old.query.ok]
        """Verify trait method calls generalize their receiver constraints."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            methods=(type_link_old.MethodSig("eq", (type_link_old.TVar("a"),), BOOL),),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            impls=(type_link_old.TraitImpl("Eq", INT),),
            bindings=(
                _binding(
                    "same",
                    type_link_old.Lam(
                        "x",
                        type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"),)),
                    ),
                ),
            ),
        )
        self._checked(module)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "same"),
            type_link_old.Scheme(
                ("t0",),
                type_link_old.TFun(type_link_old.TVar("t0"), BOOL),
                (type_link_old.TraitConstraint("Eq", type_link_old.TVar("t0")),),
            ),
        )

    def test_supertrait_constraint_reduction(self) -> None:  # [slug:type_link_old.query.ok]
        """Verify redundant supertrait constraints are dropped from generalized schemes."""
        equality = type_link_old.TraitDef(
            "Eq",
            "a",
            methods=(type_link_old.MethodSig("eq", (type_link_old.TVar("a"),), BOOL),),
        )
        ordering = type_link_old.TraitDef(
            "Ord",
            "a",
            supertraits=("Eq",),
            methods=(type_link_old.MethodSig("cmp", (type_link_old.TVar("a"),), BOOL),),
        )
        expression = type_link_old.Lam(
            "x",
            type_link_old.Record(
                (
                    ("same", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"),))),
                    ("order", type_link_old.TraitMethodCall("Ord", "cmp", type_link_old.Var("x"), (type_link_old.Var("x"),))),
                )
            ),
        )
        module = _module(
            "alpha",
            traits=(equality, ordering),
            impls=(type_link_old.TraitImpl("Eq", INT), type_link_old.TraitImpl("Ord", INT)),
            bindings=(_binding("compare", expression),),
        )
        self._checked(module)
        scheme = self.sut.query_binding_type("alpha", "compare")
        self.assertEqual(len(scheme.constraints), 1)
        self.assertEqual(scheme.constraints[0].trait_name, "Ord")

    def test_associated_type_projection_normalization(self) -> None:  # [slug:type_link_old.query.ok]
        """Verify associated type projections normalize against matching implementations."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Other", "Item"))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(type_link_old.MethodSig("make", (), type_link_old.TCon("List", (INT,))),),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "next",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),
                ),
            ),
        )
        expression = type_link_old.Let(
            "list",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("list"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Iter",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                ),
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    assoc_bindings=(("Other", STR), ("Item", type_link_old.TVar("a"))),
                ),
            ),
            bindings=(_binding("head", expression),),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "head"), type_link_old.Scheme((), INT))

    def test_unknown_binding_raises_type_error(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify an unbound reference raises the type check error."""
        self.sut.register_module(
            _module("alpha", bindings=(_binding("bad", type_link_old.Var("missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_occurs_check_rejects_infinite_type(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify self application is rejected by the occurs check."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(
                    _binding(
                        "omega",
                        type_link_old.Lam(
                            "x",
                            type_link_old.App(type_link_old.Var("x"), type_link_old.Var("x")),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_value_restriction_rejects_ungeneralized_top_level(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify expansive top-level bindings with free variables are rejected."""
        expression = type_link_old.App(
            type_link_old.Lam("x", type_link_old.Lam("y", type_link_old.Var("x"))),
            type_link_old.Lam("z", type_link_old.Var("z")),
        )
        self.sut.register_module(_module("alpha", bindings=(_binding("bad", expression),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_duplicate_binding_names_rejected(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify duplicated top-level binding names are rejected."""
        module = _module(
            "alpha",
            bindings=(_binding("one", _lit("Int")), _binding("one", _lit("Str"))),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_duplicate_trait_methods_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify a trait declaring the same method name twice is rejected."""
        trait = type_link_old.TraitDef(
            "Show",
            "a",
            methods=(
                type_link_old.MethodSig("show", (), STR),
                type_link_old.MethodSig("show", (), INT),
            ),
        )
        self.sut.register_module(_module("alpha", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_assoc_types_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify a trait declaring the same associated type twice is rejected."""
        trait = type_link_old.TraitDef("Container", "c", assoc_types=("Item", "Item"))
        self.sut.register_module(_module("alpha", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_unknown_supertrait_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify a supertrait that is not visible is rejected."""
        trait = type_link_old.TraitDef("Ord", "a", supertraits=("Eq",))
        self.sut.register_module(_module("alpha", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_cyclic_supertraits_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify a cyclic supertrait hierarchy is rejected."""
        first = type_link_old.TraitDef("Eq", "a", supertraits=("Ord",))
        second = type_link_old.TraitDef("Ord", "a", supertraits=("Eq",))
        self.sut.register_module(_module("alpha", traits=(first, second)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_record_fields_in_trait_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify duplicate record fields inside trait signatures are rejected."""
        trait = type_link_old.TraitDef(
            "Show",
            "a",
            methods=(
                type_link_old.MethodSig(
                    "show",
                    (type_link_old.TRecord((("field", INT), ("field", STR))),),
                    STR,
                ),
            ),
        )
        self.sut.register_module(_module("alpha", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_orphan_impl_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify an implementation with neither a local trait nor a local head is rejected."""
        self._checked(_module("alpha", traits=(_show_trait(),)))
        orphan = _module(
            "beta",
            imports=("alpha",),
            impls=(type_link_old.TraitImpl("Show", type_link_old.TVar("x")),),
        )
        self.sut.register_module(orphan)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_bound_unknown_trait_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify an implementation bound over an unknown trait is rejected."""
        impl = type_link_old.TraitImpl(
            "Show",
            INT,
            bounds=(type_link_old.TraitConstraint("Missing", INT),),
        )
        self.sut.register_module(_module("alpha", traits=(_show_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_bound_variable_escape_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify a bound variable absent from the implementation head is rejected."""
        impl = type_link_old.TraitImpl(
            "Show",
            type_link_old.TCon("Box", (type_link_old.TVar("a"),)),
            bounds=(type_link_old.TraitConstraint("Show", type_link_old.TCon("Arr", (type_link_old.TVar("b"),))),),
        )
        self.sut.register_module(_module("alpha", traits=(_show_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_assoc_binding_mismatch_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify associated type bindings must match the trait declaration exactly."""
        trait = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        impl = type_link_old.TraitImpl("Container", INT)
        self.sut.register_module(_module("alpha", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_overlapping_impls_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify overlapping implementation heads for one trait are rejected."""
        first = type_link_old.TraitImpl("Show", type_link_old.TVar("x"))
        second = type_link_old.TraitImpl("Show", INT)
        self.sut.register_module(
            _module("alpha", traits=(_show_trait(),), impls=(first, second))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_missing_supertrait_impl_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify an implementation must be backed by visible supertrait implementations."""
        equality = type_link_old.TraitDef("Eq", "a")
        ordering = type_link_old.TraitDef("Ord", "a", supertraits=("Eq",))
        impl = type_link_old.TraitImpl("Ord", INT)
        self.sut.register_module(
            _module("alpha", traits=(equality, ordering), impls=(impl,))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_cyclic_associated_projection_rejected(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify cyclic associated type projections are rejected."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(type_link_old.MethodSig("make", (), type_link_old.TCon("List", (INT,))),),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "next",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),
                ),
            ),
        )
        loop = type_link_old.TraitImpl(
            "Container",
            type_link_old.TCon("List", (type_link_old.TVar("a"),)),
            assoc_bindings=(
                (
                    "Item",
                    type_link_old.TProj(
                        type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                        "Container",
                        "Item",
                    ),
                ),
            ),
        )
        expression = type_link_old.Let(
            "list",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("list"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                loop,
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl("Iter", type_link_old.TCon("List", (type_link_old.TVar("a"),))),
            ),
            bindings=(_binding("head", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_unknown_trait_method_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify dispatching an undeclared trait method raises the type check error."""
        self.sut.register_module(
            _module(
                "alpha",
                traits=(_show_trait(),),
                bindings=(
                    _binding(
                        "bad",
                        type_link_old.TraitMethodCall("Show", "missing", _lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_invisible_trait_reference_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify dispatching through an invisible trait raises the type check error."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(
                    _binding(
                        "bad",
                        type_link_old.TraitMethodCall("Show", "show", _lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_implementation_change_forces_dependents(self) -> None:  # [slug:type_link_old_impl.check.early_cutoff] [slug:type_link_old_impl.inv.coherence]
        """Verify a trait declaration change invalidates transitive dependents."""
        first = _module("alpha", traits=(type_link_old.TraitDef("Eq", "a"),))
        dependent = _module("beta", imports=("alpha",), bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(first)
        self.sut.register_module(dependent)
        self.sut.check_workspace()
        replacement = _module(
            "alpha",
            traits=(type_link_old.TraitDef("Eq", "a"), type_link_old.TraitDef("Extra", "a")),
        )
        self.sut.update_module(replacement)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    def test_update_missing_import_and_clean_module_skipped(self) -> None:  # [slug:type_link_old.check.ok] [slug:type_link_old.update.missing_import]
        """Verify a clean workspace pass skips already certified modules."""
        self._checked(_module("alpha", bindings=(_binding("one", _lit("Int")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("alpha",))


    def test_contract_error_message(self) -> None:
        """Verify contract errors expose their diagnostic message as their string form."""
        self.assertEqual(str(type_link_old.TypeLinkError("boom")), "boom")

    def test_record_unification_success(self) -> None:
        """Verify identical record parameter and argument shapes unify pairwise."""
        trait = type_link_old.TraitDef(
            "Apply",
            "a",
            methods=(
                type_link_old.MethodSig(
                    "use",
                    (type_link_old.TRecord((("x", INT),)),),
                    INT,
                ),
            ),
        )
        impl = type_link_old.TraitImpl("Apply", type_link_old.TRecord((("x", INT),)))
        record = type_link_old.Record((("x", _lit("Int")),))
        module = _module(
            "alpha",
            traits=(trait,),
            impls=(impl,),
            bindings=(
                _binding(
                    "used",
                    type_link_old.TraitMethodCall("Apply", "use", record, (record,)),
                ),
            ),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "used"), type_link_old.Scheme((), INT))

    def test_record_unification_missing_field_raises(self) -> None:
        """Verify record types with differing field-name sets fail to unify."""
        trait = type_link_old.TraitDef(
            "Apply",
            "a",
            methods=(
                type_link_old.MethodSig(
                    "use",
                    (type_link_old.TRecord((("x", INT),)),),
                    INT,
                ),
            ),
        )
        record = type_link_old.Record((("x", _lit("Int")),))
        other = type_link_old.Record((("y", _lit("Int")),))
        module = _module(
            "alpha",
            traits=(trait,),
            bindings=(
                _binding(
                    "used",
                    type_link_old.TraitMethodCall("Apply", "use", record, (other,)),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_record_unification_duplicate_field_raises(self) -> None:
        """Verify record types containing duplicate field names cannot unify."""
        trait = type_link_old.TraitDef(
            "Apply",
            "a",
            methods=(
                type_link_old.MethodSig(
                    "use",
                    (type_link_old.TRecord((("x", INT),)),),
                    INT,
                ),
            ),
        )
        record = type_link_old.Record((("x", _lit("Int")),))
        duplicate = type_link_old.Record((("x", _lit("Int")), ("x", _lit("Str"))))
        module = _module(
            "alpha",
            traits=(trait,),
            bindings=(
                _binding(
                    "used",
                    type_link_old.TraitMethodCall("Apply", "use", record, (duplicate,)),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_record_unification_with_function_raises(self) -> None:
        """Verify a record term cannot unify with a function term."""
        trait = type_link_old.TraitDef(
            "Apply",
            "a",
            methods=(
                type_link_old.MethodSig(
                    "use",
                    (type_link_old.TRecord((("x", INT),)),),
                    INT,
                ),
            ),
        )
        record = type_link_old.Record((("x", _lit("Int")),))
        function = type_link_old.Lam("z", _lit("Int"))
        module = _module(
            "alpha",
            traits=(trait,),
            bindings=(
                _binding(
                    "used",
                    type_link_old.TraitMethodCall("Apply", "use", record, (function,)),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_unknown_assoc_type_raises(self) -> None:
        """Verify normalizing an undeclared associated projection fails to unify with concrete types."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Other", "Item"))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(type_link_old.MethodSig("make", (), type_link_old.TCon("List", (INT,))),),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "take",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Absent"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Let(
            "source",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "take", type_link_old.Var("source"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    assoc_bindings=(("Other", STR), ("Item", type_link_old.TVar("a"))),
                ),
            ),
            bindings=(_binding("taken", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_nonmatching_head_raises(self) -> None:
        """Verify a projection whose receiver does not match any implementation head stays unnormalized."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(type_link_old.MethodSig("make", (), type_link_old.TCon("Maybe", (INT,))),),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "take",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Let(
            "source",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "take", type_link_old.Var("source"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
            ),
            bindings=(_binding("taken", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_terms_unify_structurally(self) -> None:
        """Verify two unnormalized projections with matching traits unify through their targets."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "next",
                    (),
                    type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),
                ),
                type_link_old.MethodSig(
                    "consume",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Lam(
            "x",
            type_link_old.TraitMethodCall(
                "Iter",
                "consume",
                type_link_old.Var("x"),
                (type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("x")),),
            ),
        )
        module = _module(
            "alpha",
            traits=(container, iterator),
            bindings=(_binding("driver", expression),),
        )
        self._checked(module)
        scheme = self.sut.query_binding_type("alpha", "driver")
        self.assertEqual(len(scheme.constraints), 1)
        self.assertEqual(scheme.constraints[0].trait_name, "Iter")

    def test_projection_disagreement_raises(self) -> None:
        """Verify projections over different traits cannot unify."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        other = type_link_old.TraitDef("Other", "o", assoc_types=("Value",))
        producer = type_link_old.TraitDef(
            "Producer",
            "p",
            methods=(
                type_link_old.MethodSig(
                    "give",
                    (),
                    type_link_old.TProj(type_link_old.TVar("p"), "Other", "Value"),
                ),
            ),
        )
        consumer = type_link_old.TraitDef(
            "Consumer",
            "q",
            methods=(
                type_link_old.MethodSig(
                    "take",
                    (type_link_old.TProj(type_link_old.TVar("q"), "Container", "Item"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Lam(
            "x",
            type_link_old.TraitMethodCall(
                "Consumer",
                "take",
                type_link_old.Var("x"),
                (type_link_old.TraitMethodCall("Producer", "give", type_link_old.Var("x")),),
            ),
        )
        module = _module(
            "alpha",
            traits=(container, other, producer, consumer),
            bindings=(_binding("mismatch", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_cyclic_constraint_reduction_raises(self) -> None:
        """Verify self-referential implementation bounds are rejected as cyclic reduction."""
        trait = type_link_old.TraitDef(
            "Wrap",
            "w",
            methods=(
                type_link_old.MethodSig(
                    "wrap",
                    (type_link_old.TVar("w"),),
                    type_link_old.TCon("List", (type_link_old.TVar("w"),)),
                ),
            ),
        )
        impl = type_link_old.TraitImpl(
            "Wrap",
            type_link_old.TVar("a"),
            bounds=(type_link_old.TraitConstraint("Wrap", type_link_old.TVar("a")),),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            impls=(impl,),
            bindings=(
                _binding(
                    "wrapped",
                    type_link_old.TraitMethodCall(
                        "Wrap",
                        "wrap",
                        _lit("Int"),
                        (_lit("Int"),),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_growing_constraint_reduction_raises(self) -> None:
        """Verify unboundedly growing implementation bounds are rejected by depth limits."""
        trait = type_link_old.TraitDef(
            "Wrap",
            "w",
            methods=(
                type_link_old.MethodSig(
                    "wrap",
                    (type_link_old.TVar("w"),),
                    type_link_old.TCon("List", (type_link_old.TVar("w"),)),
                ),
            ),
        )
        impl = type_link_old.TraitImpl(
            "Wrap",
            type_link_old.TVar("a"),
            bounds=(
                type_link_old.TraitConstraint(
                    "Wrap",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                ),
            ),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            impls=(impl,),
            bindings=(
                _binding(
                    "wrapped",
                    type_link_old.TraitMethodCall(
                        "Wrap",
                        "wrap",
                        _lit("Int"),
                        (_lit("Int"),),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_bound_entailment_discharges_implementation_bounds(self) -> None:
        """Verify concrete constraints are discharged through recursive implementation bounds."""
        show = type_link_old.TraitDef(
            "Show",
            "s",
            methods=(type_link_old.MethodSig("show", (type_link_old.TVar("s"),), STR),),
        )
        wrap = type_link_old.TraitDef(
            "Wrap",
            "w",
            methods=(
                type_link_old.MethodSig(
                    "wrap",
                    (type_link_old.TVar("w"),),
                    type_link_old.TCon("List", (type_link_old.TVar("w"),)),
                ),
            ),
        )
        module = _module(
            "alpha",
            traits=(show, wrap),
            impls=(
                type_link_old.TraitImpl(
                    "Wrap",
                    type_link_old.TVar("a"),
                    bounds=(type_link_old.TraitConstraint("Show", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl("Show", STR),
                type_link_old.TraitImpl("Show", INT),
            ),
            bindings=(
                _binding(
                    "wrapped",
                    type_link_old.TraitMethodCall(
                        "Wrap",
                        "wrap",
                        _lit("Int"),
                        (_lit("Int"),),
                    ),
                ),
            ),
        )
        self._checked(module)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "wrapped"),
            type_link_old.Scheme((), type_link_old.TCon("List", (INT,))),
        )

    def test_bound_entailment_failure_raises(self) -> None:
        """Verify unsatisfied implementation bounds raise a coherence error."""
        show = type_link_old.TraitDef(
            "Show",
            "s",
            methods=(type_link_old.MethodSig("show", (type_link_old.TVar("s"),), STR),),
        )
        empty = type_link_old.TraitDef("Empty", "e")
        wrap = type_link_old.TraitDef(
            "Wrap",
            "w",
            methods=(
                type_link_old.MethodSig(
                    "wrap",
                    (type_link_old.TVar("w"),),
                    type_link_old.TCon("List", (type_link_old.TVar("w"),)),
                ),
            ),
        )
        module = _module(
            "alpha",
            traits=(show, empty, wrap),
            impls=(
                type_link_old.TraitImpl(
                    "Wrap",
                    type_link_old.TVar("a"),
                    bounds=(type_link_old.TraitConstraint("Show", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl("Show", STR),
                type_link_old.TraitImpl("Empty", INT),
            ),
            bindings=(
                _binding(
                    "wrapped",
                    type_link_old.TraitMethodCall(
                        "Wrap",
                        "wrap",
                        _lit("Int"),
                        (_lit("Int"),),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_missing_implementation_constraint_raises(self) -> None:
        """Verify a concrete constraint with no matching implementation is rejected."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            methods=(type_link_old.MethodSig("eq", (type_link_old.TVar("a"),), BOOL),),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            bindings=(
                _binding(
                    "equal",
                    type_link_old.TraitMethodCall("Eq", "eq", _lit("Int"), (_lit("Int"),)),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_constraint_with_nonmatching_signature_raises(self) -> None:
        """Verify a trait method argument that contradicts its declared type is rejected."""
        trait = type_link_old.TraitDef(
            "Apply",
            "a",
            methods=(type_link_old.MethodSig("use", (INT,), INT),),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            impls=(type_link_old.TraitImpl("Apply", INT),),
            bindings=(
                _binding(
                    "used",
                    type_link_old.TraitMethodCall("Apply", "use", _lit("Int"), (_lit("Str"),)),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_argument_count_mismatch_raises(self) -> None:
        """Verify dispatching a trait method with the wrong argument count is rejected."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            methods=(type_link_old.MethodSig("eq", (type_link_old.TVar("a"),), BOOL),),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            impls=(type_link_old.TraitImpl("Eq", INT),),
            bindings=(
                _binding(
                    "equal",
                    type_link_old.TraitMethodCall("Eq", "eq", _lit("Int"), ()),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_signature_fresh_variable_instantiation(self) -> None:
        """Verify method signature variables other than the receiver variable are freshened."""
        trait = type_link_old.TraitDef(
            "Convert",
            "c",
            methods=(
                type_link_old.MethodSig(
                    "convert",
                    (type_link_old.TVar("b"),),
                    type_link_old.TVar("b"),
                ),
            ),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            impls=(type_link_old.TraitImpl("Convert", INT),),
            bindings=(
                _binding(
                    "converted",
                    type_link_old.TraitMethodCall(
                        "Convert",
                        "convert",
                        _lit("Int"),
                        (_lit("Str"),),
                    ),
                ),
            ),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "converted"), type_link_old.Scheme((), STR))

    def test_field_access_missing_field_raises(self) -> None:
        """Verify projecting an absent field from a closed record type is rejected."""
        module = _module(
            "alpha",
            bindings=(
                _binding("values", type_link_old.Record((("a", _lit("Int")),))),
                _binding("missing", type_link_old.FieldAccess(type_link_old.Var("values"), "c")),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_on_parameter_infers_record(self) -> None:
        """Verify projecting a field from an unknown parameter type binds a record type."""
        module = _module(
            "alpha",
            bindings=(
                _binding(
                    "getter",
                    type_link_old.Lam("r", type_link_old.FieldAccess(type_link_old.Var("r"), "a")),
                ),
            ),
        )
        self._checked(module)
        scheme = self.sut.query_binding_type("alpha", "getter")
        self.assertEqual(
            scheme,
            type_link_old.Scheme(
                ("t0",),
                type_link_old.TFun(type_link_old.TRecord((("a", type_link_old.TVar("t0")),)), type_link_old.TVar("t0")),
            ),
        )

    def test_qualified_missing_binding_raises(self) -> None:
        """Verify a module-qualified reference to an absent import binding is rejected."""
        self._checked(_module("alpha", bindings=(_binding("value", _lit("Int")),)))
        module = _module(
            "beta",
            imports=("alpha",),
            bindings=(_binding("bad", type_link_old.Var("alpha.absent")),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_qualified_from_non_import_raises(self) -> None:
        """Verify a dotted reference whose prefix is not a direct import is rejected."""
        module = _module("alpha", bindings=(_binding("bad", type_link_old.Var("elsewhere.value")),))
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_recursive_lambda_rejected_by_occurs_check(self) -> None:
        """Verify a self-referential lambda binding is rejected by the occurs check."""
        module = _module(
            "alpha",
            bindings=(_binding("loop", type_link_old.Lam("x", type_link_old.Var("loop"))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_mutually_recursive_bindings_share_component(self) -> None:
        """Verify mutually recursive bindings are inferred within one component and generalize jointly."""
        module = _module(
            "alpha",
            bindings=(
                _binding(
                    "first",
                    type_link_old.Lam(
                        "x",
                        type_link_old.App(type_link_old.Var("second"), type_link_old.Var("x")),
                    ),
                ),
                _binding(
                    "second",
                    type_link_old.Lam(
                        "x",
                        type_link_old.App(type_link_old.Var("first"), type_link_old.Var("x")),
                    ),
                ),
            ),
        )
        self._checked(module)
        first = self.sut.query_binding_type("alpha", "first")
        second = self.sut.query_binding_type("alpha", "second")
        self.assertEqual(len(first.quantified), 2)
        self.assertEqual(first, second)

    def test_constrained_scheme_contributes_free_variables(self) -> None:
        """Verify constrained schemes in the environment contribute only their free variables."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            methods=(type_link_old.MethodSig("eq", (type_link_old.TVar("a"),), BOOL),),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            impls=(type_link_old.TraitImpl("Eq", INT),),
            bindings=(
                _binding(
                    "same",
                    type_link_old.Lam(
                        "x",
                        type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"),)),
                    ),
                ),
                _binding(
                    "applied",
                    type_link_old.App(type_link_old.Var("same"), _lit("Int")),
                ),
            ),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "applied"), type_link_old.Scheme((), BOOL))

    def test_duplicate_constraints_are_deduplicated(self) -> None:
        """Verify repeated identical constraints collapse into one generalized constraint."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            methods=(type_link_old.MethodSig("eq", (type_link_old.TVar("a"),), BOOL),),
        )
        expression = type_link_old.Lam(
            "x",
            type_link_old.Record(
                (
                    ("first", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"),))),
                    ("second", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"),))),
                )
            ),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            bindings=(_binding("paired", expression),),
        )
        self._checked(module)
        scheme = self.sut.query_binding_type("alpha", "paired")
        self.assertEqual(len(scheme.constraints), 1)

    def test_distinct_constraint_targets_are_retained(self) -> None:
        """Verify constraints over distinct variables are all retained."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            methods=(type_link_old.MethodSig("eq", (type_link_old.TVar("a"),), BOOL),),
        )
        expression = type_link_old.Lam(
            "x",
            type_link_old.Lam(
                "y",
                type_link_old.Record(
                    (
                        ("first", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"),))),
                        ("second", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("y"), (type_link_old.Var("y"),))),
                    )
                ),
            ),
        )
        module = _module(
            "alpha",
            traits=(trait,),
            bindings=(_binding("pair", expression),),
        )
        self._checked(module)
        scheme = self.sut.query_binding_type("alpha", "pair")
        self.assertEqual(len(scheme.constraints), 2)

    def test_duplicate_supertraits_cover_redundant_reduction(self) -> None:
        """Verify redundant supertrait constraints reduce to the most specific trait."""
        equality = type_link_old.TraitDef(
            "Eq",
            "a",
            methods=(type_link_old.MethodSig("eq", (type_link_old.TVar("a"),), BOOL),),
        )
        ordering = type_link_old.TraitDef(
            "Ord",
            "a",
            supertraits=("Eq", "Eq"),
            methods=(type_link_old.MethodSig("cmp", (type_link_old.TVar("a"),), BOOL),),
        )
        showing = type_link_old.TraitDef(
            "Show",
            "a",
            methods=(type_link_old.MethodSig("show", (type_link_old.TVar("a"),), STR),),
        )
        expression = type_link_old.Lam(
            "x",
            type_link_old.Record(
                (
                    ("same", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"),))),
                    ("order", type_link_old.TraitMethodCall("Ord", "cmp", type_link_old.Var("x"), (type_link_old.Var("x"),))),
                    ("shown", type_link_old.TraitMethodCall("Show", "show", type_link_old.Var("x"), (type_link_old.Var("x"),))),
                )
            ),
        )
        module = _module(
            "alpha",
            traits=(equality, ordering, showing),
            impls=(type_link_old.TraitImpl("Eq", INT), type_link_old.TraitImpl("Ord", INT)),
            bindings=(_binding("combined", expression),),
        )
        self._checked(module)
        scheme = self.sut.query_binding_type("alpha", "combined")
        self.assertEqual({constraint.trait_name for constraint in scheme.constraints}, {"Ord", "Show"})

    def test_supertrait_entailment_matches_candidate_bounds(self) -> None:
        """Verify supertrait implementations discharge their bounds against the implementation context."""
        equality = type_link_old.TraitDef("Eq", "a")
        ordering = type_link_old.TraitDef("Ord", "a", supertraits=("Eq",))
        module = _module(
            "alpha",
            traits=(equality, ordering),
            impls=(
                type_link_old.TraitImpl(
                    "Eq",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    bounds=(type_link_old.TraitConstraint("Ord", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl(
                    "Ord",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    bounds=(type_link_old.TraitConstraint("Ord", type_link_old.TVar("a")),),
                ),
            ),
        )
        self._checked(module)
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_supertrait_entailment_uses_supertrait_context(self) -> None:
        """Verify a context constraint on a subtrait discharges a supertrait bound."""
        equality = type_link_old.TraitDef("Eq", "a")
        ordering = type_link_old.TraitDef("Ord", "a", supertraits=("Eq",))
        module = _module(
            "alpha",
            traits=(equality, ordering),
            impls=(
                type_link_old.TraitImpl(
                    "Eq",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    bounds=(type_link_old.TraitConstraint("Eq", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl(
                    "Ord",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    bounds=(type_link_old.TraitConstraint("Ord", type_link_old.TVar("a")),),
                ),
            ),
        )
        self._checked(module)
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_supertrait_entailment_rejects_unsatisfied_bounds(self) -> None:
        """Verify supertrait bounds that cannot be discharged raise a coherence error."""
        equality = type_link_old.TraitDef("Eq", "a")
        ordering = type_link_old.TraitDef("Ord", "a", supertraits=("Eq",))
        showing = type_link_old.TraitDef("Show", "a")
        module = _module(
            "alpha",
            traits=(equality, ordering, showing),
            impls=(
                type_link_old.TraitImpl(
                    "Eq",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    bounds=(type_link_old.TraitConstraint("Show", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl("Ord", type_link_old.TCon("List", (type_link_old.TVar("a"),))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_supertrait_entailment_skips_nonmatching_candidates(self) -> None:
        """Verify a nonmatching supertrait candidate does not block a later matching implementation."""
        equality = type_link_old.TraitDef("Eq", "a")
        ordering = type_link_old.TraitDef("Ord", "a", supertraits=("Eq",))
        module = _module(
            "alpha",
            traits=(equality, ordering),
            impls=(
                type_link_old.TraitImpl("Eq", type_link_old.TCon("Maybe", (type_link_old.TVar("a"),))),
                type_link_old.TraitImpl("Eq", INT),
                type_link_old.TraitImpl("Ord", INT),
            ),
        )
        self._checked(module)
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_non_overlapping_impls_are_accepted(self) -> None:
        """Verify distinct implementation heads for one trait do not overlap."""
        module = _module(
            "alpha",
            traits=(_show_trait(),),
            impls=(type_link_old.TraitImpl("Show", INT), type_link_old.TraitImpl("Show", STR)),
        )
        self._checked(module)
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_local_head_foreign_trait_is_accepted(self) -> None:
        """Verify a local type constructor may implement a foreign trait."""
        module = _module(
            "alpha",
            type_decls=("Local",),
            impls=(type_link_old.TraitImpl("Show", type_link_old.TCon("Local")),),
        )
        self._checked(module)
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_trait_with_function_signature_is_well_formed(self) -> None:
        """Verify function type terms inside trait signatures are well-formedness checked."""
        trait = type_link_old.TraitDef(
            "Apply",
            "a",
            methods=(
                type_link_old.MethodSig(
                    "apply",
                    (type_link_old.TFun(INT, INT),),
                    INT,
                ),
            ),
        )
        module = _module("alpha", traits=(trait,))
        self._checked(module)
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_diamond_import_closure_visits_shared_dependency_once(self) -> None:
        """Verify transitive closures deduplicate shared dependencies."""
        self._checked(_module("delta"))
        self._checked(_module("left", imports=("delta",)))
        self._checked(_module("right", imports=("delta",)))
        module = _module("top", imports=("left", "right"))
        self._checked(module)
        self.assertTrue(self.sut.is_module_checked("top"))

    def test_update_with_acyclic_import(self) -> None:
        """Verify an update introducing an acyclic import clears the dependency scan."""
        self.sut.register_module(_module("beta"))
        self.sut.register_module(_module("alpha"))
        self.sut.update_module(_module("alpha", imports=("beta",)))
        self.assertEqual(self.sut.get_module("alpha").imports, ("beta",))

    def test_batch_replaces_existing_module(self) -> None:
        """Verify a batch upsert replaces an already registered module and re-checks it."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        self.sut.register_module(alpha)
        self.sut.check_workspace()
        replacement = _module("alpha", bindings=(_binding("one", _lit("Str")),))
        report = self.sut.apply_workspace_batch((replacement,))
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(self.sut.get_module("alpha"), replacement)
        self.assertEqual(self.sut.recheck_count("alpha"), 2)

    def test_batch_self_import_raises(self) -> None:
        """Verify a batch rejects a module importing itself."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.apply_workspace_batch((_module("alpha", imports=("alpha",)),))

    def test_resolve_nonmatching_target_raises(self) -> None:
        """Verify resolution fails when no implementation head unifies with the target type."""
        self._checked(_module("alpha", traits=(_show_trait(),), impls=(type_link_old.TraitImpl("Show", INT),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", STR)


    def test_projection_scheme_alpha_normalization(self) -> None:
        """Verify schemes whose bodies contain projections normalize their quantified variables."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "next",
                    (),
                    type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),
                ),
            ),
        )
        module = _module(
            "alpha",
            traits=(container, iterator),
            bindings=(
                _binding(
                    "projected",
                    type_link_old.Lam(
                        "x",
                        type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("x")),
                    ),
                ),
            ),
        )
        self._checked(module)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "projected"),
            type_link_old.Scheme(
                ("t0",),
                type_link_old.TFun(
                    type_link_old.TVar("t0"),
                    type_link_old.TProj(type_link_old.TVar("t0"), "Container", "Item"),
                ),
                (type_link_old.TraitConstraint("Iter", type_link_old.TVar("t0")),),
            ),
        )

    def test_sequential_sibling_dependency_component(self) -> None:
        """Verify a binding depending on an earlier completed binding forms its own component."""
        module = _module(
            "alpha",
            bindings=(
                _binding("alpha", _lit("Int")),
                _binding("zeta", type_link_old.Var("alpha")),
            ),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "zeta"), type_link_old.Scheme((), INT))

    def test_supertrait_context_mismatches_raise(self) -> None:
        """Verify supertrait bounds fail when the implementation context cannot discharge them."""
        equality = type_link_old.TraitDef("Eq", "a")
        ordering = type_link_old.TraitDef("Ord", "a", supertraits=("Eq",))
        showing = type_link_old.TraitDef("Show", "a")
        module = _module(
            "alpha",
            traits=(equality, ordering, showing),
            impls=(
                type_link_old.TraitImpl(
                    "Eq",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    bounds=(type_link_old.TraitConstraint("Eq", STR),),
                ),
                type_link_old.TraitImpl(
                    "Ord",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    bounds=(
                        type_link_old.TraitConstraint(
                            "Eq",
                            type_link_old.TCon("List", (INT,)),
                        ),
                        type_link_old.TraitConstraint(
                            "Ord",
                            type_link_old.TCon("List", (INT,)),
                        ),
                        type_link_old.TraitConstraint("Show", INT),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()


    def test_projection_matching_repeated_head_variable(self) -> None:
        """Verify a repeated variable in an implementation head matches equal target arguments."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(
                type_link_old.MethodSig(
                    "make",
                    (),
                    type_link_old.TCon("Pair", (INT, INT)),
                ),
            ),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "take",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Let(
            "source",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "take", type_link_old.Var("source"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("a"))),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl("Iter", type_link_old.TCon("Pair", (INT, INT))),
            ),
            bindings=(_binding("taken", expression),),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "taken"), type_link_old.Scheme((), INT))

    def test_projection_matching_concrete_pattern_against_variable_target(self) -> None:
        """Verify a concrete implementation head does not match an unknown variable target."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "next",
                    (),
                    type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),
                ),
            ),
        )
        expression = type_link_old.Lam(
            "x",
            type_link_old.FieldAccess(
                type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("x")),
                "field",
            ),
        )
        module = _module(
            "alpha",
            traits=(container, iterator),
            impls=(
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TCon("List", (type_link_old.TVar("a"),)),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
            ),
            bindings=(_binding("bad", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_matching_function_pattern_success(self) -> None:
        """Verify a function-shaped implementation head matches a function target."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(
                type_link_old.MethodSig(
                    "make",
                    (),
                    type_link_old.TFun(INT, INT),
                ),
            ),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "take",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Let(
            "source",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "take", type_link_old.Var("source"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TVar("b")),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl("Iter", type_link_old.TFun(INT, INT)),
            ),
            bindings=(_binding("taken", expression),),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "taken"), type_link_old.Scheme((), INT))

    def test_projection_matching_function_pattern_against_other_shape_raises(self) -> None:
        """Verify a function-shaped implementation head does not match a constructor target."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(type_link_old.MethodSig("make", (), type_link_old.TCon("List", (INT,))),),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "take",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Let(
            "source",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "take", type_link_old.Var("source"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TVar("b")),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
            ),
            bindings=(_binding("taken", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_matching_record_pattern_success(self) -> None:
        """Verify a record-shaped implementation head matches a record target."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(
                type_link_old.MethodSig(
                    "make",
                    (),
                    type_link_old.TRecord((("x", INT),)),
                ),
            ),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "take",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Let(
            "source",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "take", type_link_old.Var("source"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TRecord((("x", type_link_old.TVar("a")),)),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl("Iter", type_link_old.TRecord((("x", INT),))),
            ),
            bindings=(_binding("taken", expression),),
        )
        self._checked(module)
        self.assertEqual(self.sut.query_binding_type("alpha", "taken"), type_link_old.Scheme((), INT))

    def test_projection_matching_record_pattern_against_other_shape_raises(self) -> None:
        """Verify a record-shaped implementation head does not match a constructor target."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(type_link_old.MethodSig("make", (), type_link_old.TCon("List", (INT,))),),
        )
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "take",
                    (type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),),
                    INT,
                ),
            ),
        )
        expression = type_link_old.Let(
            "source",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
            type_link_old.TraitMethodCall("Iter", "take", type_link_old.Var("source"), (_lit("Int"),)),
        )
        module = _module(
            "alpha",
            traits=(container, factory, iterator),
            impls=(
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TRecord((("x", type_link_old.TVar("a")),)),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
            ),
            bindings=(_binding("taken", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_matching_record_target_duplicates_raises(self) -> None:
        """Verify a record target with duplicate field names never matches an implementation head."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "next",
                    (),
                    type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),
                ),
            ),
        )
        duplicate = type_link_old.Record((("x", _lit("Int")), ("x", _lit("Str"))))
        expression = type_link_old.FieldAccess(
            type_link_old.TraitMethodCall("Iter", "next", duplicate),
            "field",
        )
        module = _module(
            "alpha",
            traits=(container, iterator),
            impls=(
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TRecord((("x", type_link_old.TVar("a")),)),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
            ),
            bindings=(_binding("bad", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_matching_record_field_mismatch_raises(self) -> None:
        """Verify a record target with differing field names does not match an implementation head."""
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        iterator = type_link_old.TraitDef(
            "Iter",
            "i",
            methods=(
                type_link_old.MethodSig(
                    "next",
                    (),
                    type_link_old.TProj(type_link_old.TVar("i"), "Container", "Item"),
                ),
            ),
        )
        expression = type_link_old.FieldAccess(
            type_link_old.TraitMethodCall(
                "Iter",
                "next",
                type_link_old.Record((("y", _lit("Int")),)),
            ),
            "field",
        )
        module = _module(
            "alpha",
            traits=(container, iterator),
            impls=(
                type_link_old.TraitImpl(
                    "Container",
                    type_link_old.TRecord((("x", type_link_old.TVar("a")),)),
                    assoc_bindings=(("Item", type_link_old.TVar("a")),),
                ),
            ),
            bindings=(_binding("bad", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_matching_nested_projection(self) -> None:
        """Verify a projection-shaped implementation head matches a nested projection target."""
        other = type_link_old.TraitDef("Other", "o", assoc_types=("Value",))
        factory = type_link_old.TraitDef(
            "Factory",
            "f",
            methods=(type_link_old.MethodSig("make", (), type_link_old.TCon("List", (INT,))),),
        )
        giving = type_link_old.TraitDef(
            "Give",
            "g",
            methods=(
                type_link_old.MethodSig(
                    "give",
                    (),
                    type_link_old.TProj(type_link_old.TVar("g"), "Other", "Value"),
                ),
            ),
        )
        nesting = type_link_old.TraitDef(
            "Nest",
            "n",
            methods=(
                type_link_old.MethodSig(
                    "nest",
                    (),
                    type_link_old.TProj(type_link_old.TVar("n"), "Other", "Value"),
                ),
            ),
        )
        given = type_link_old.TraitMethodCall(
            "Give",
            "give",
            type_link_old.TraitMethodCall("Factory", "make", _lit("Int")),
        )
        nested = type_link_old.TraitMethodCall("Nest", "nest", given)
        expression = type_link_old.FieldAccess(nested, "field")
        module = _module(
            "alpha",
            traits=(other, factory, giving, nesting),
            impls=(
                type_link_old.TraitImpl(
                    "Other",
                    type_link_old.TProj(type_link_old.TVar("a"), "Other", "Value"),
                    assoc_bindings=(("Value", type_link_old.TVar("a")),),
                ),
                type_link_old.TraitImpl("Factory", INT),
                type_link_old.TraitImpl(
                    "Give",
                    type_link_old.TCon("List", (type_link_old.TVar("g"),)),
                ),
                type_link_old.TraitImpl("Nest", type_link_old.TVar("n")),
            ),
            bindings=(_binding("bad", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_projection_matching_projection_disagreement_raises(self) -> None:
        """Verify a projection-shaped implementation head rejects a projection with another trait."""
        other = type_link_old.TraitDef(
            "Other",
            "o",
            assoc_types=("Value",),
            methods=(
                type_link_old.MethodSig(
                    "use",
                    (),
                    type_link_old.TProj(type_link_old.TVar("o"), "Other", "Value"),
                ),
            ),
        )
        container = type_link_old.TraitDef("Container", "c", assoc_types=("Item",))
        disagreeing = type_link_old.TraitDef(
            "Disagree",
            "d",
            methods=(
                type_link_old.MethodSig(
                    "val",
                    (),
                    type_link_old.TProj(type_link_old.TVar("d"), "Container", "Item"),
                ),
            ),
        )
        expression = type_link_old.Lam(
            "x",
            type_link_old.FieldAccess(
                type_link_old.TraitMethodCall(
                    "Other",
                    "use",
                    type_link_old.TraitMethodCall("Disagree", "val", type_link_old.Var("x")),
                ),
                "field",
            ),
        )
        module = _module(
            "alpha",
            traits=(other, container, disagreeing),
            impls=(
                type_link_old.TraitImpl(
                    "Other",
                    type_link_old.TProj(type_link_old.TVar("a"), "Elsewhere", "Item"),
                    assoc_bindings=(("Value", type_link_old.TVar("a")),),
                ),
            ),
            bindings=(_binding("bad", expression),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()


    def test_register_duplicate_identical_module(self) -> None:  # [slug:edge.type_link_old.register_duplicate_id] [slug:type_link_old.register.duplicate]
        """Verify byte-identical re-registration raises before any state changes."""
        module = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.DuplicateModuleError):
            self.sut.register_module(_module("alpha", bindings=(_binding("one", _lit("Int")),)))
        self.assertEqual(set(self.sut.module_ids()), {"alpha"})
        self.assertEqual(self.sut.get_module("alpha"), module)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    def test_register_self_import_cycle_tuple(self) -> None:  # [slug:edge.type_link_old.register_self_import] [slug:type_link_old.register.self_cycle]
        """Verify a self import reports a cycle tuple containing the module identifier."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as context:
            self.sut.register_module(_module("alpha", imports=("alpha",)))
        error = cast(type_link_old.ModuleDependencyCycleError, context.exception)
        self.assertIn("alpha", error.cycle)

    def test_register_minimal_empty_module(self) -> None:  # [slug:edge.type_link_old.register_minimal_empty_module] [slug:edge.type_link_old_impl.register_initial_state] [slug:type_link_old.register.ok] [slug:type_link_old_impl.register.init_state]
        """Verify the minimal empty module registers unchecked with a zero re-check count."""
        module = _module("empty")
        self.sut.register_module(module)
        self.assertEqual(set(self.sut.module_ids()), {"empty"})
        self.assertEqual(self.sut.get_module("empty"), module)
        self.assertFalse(self.sut.is_module_checked("empty"))
        self.assertEqual(self.sut.recheck_count("empty"), 0)

    def test_register_missing_import_variants(self) -> None:  # [slug:edge.type_link_old.register_missing_import] [slug:type_link_old.register.missing_import]
        """Verify empty-string and duplicated missing imports raise naming the offending import."""
        with self.assertRaises(type_link_old.MissingImportError) as empty_context:
            self.sut.register_module(_module("alpha", imports=("",)))
        self.assertEqual(cast(type_link_old.MissingImportError, empty_context.exception).missing_import, "")
        with self.assertRaises(type_link_old.MissingImportError) as duplicate_context:
            self.sut.register_module(_module("bravo", imports=("missing", "missing")))
        self.assertEqual(
            cast(type_link_old.MissingImportError, duplicate_context.exception).missing_import,
            "missing",
        )
        self.assertEqual(set(self.sut.module_ids()), set())

    def test_register_preserves_certified_dependency(self) -> None:  # [slug:edge.type_link_old.register_preserves_counts] [slug:edge.type_link_old_impl.register_does_not_invalidate_dependency] [slug:type_link_old.register.ok]
        """Verify registering an importer leaves its certified dependency state untouched."""
        dependency = _module("alpha", bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(dependency)
        self.sut.check_workspace()
        importer = _module("bravo", imports=("alpha",), bindings=(_binding("copy", _lit("Int")),))
        self.sut.register_module(importer)
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertFalse(self.sut.is_module_checked("bravo"))
        self.assertEqual(self.sut.recheck_count("bravo"), 0)

    def test_update_unknown_does_not_register(self) -> None:  # [slug:edge.type_link_old.update_unknown_module] [slug:type_link_old.update.unknown]
        """Verify updating an unregistered module does not implicitly register it."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.update_module(_module("ghost"))
        self.assertEqual(set(self.sut.module_ids()), set())
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.get_module("ghost")

    def test_update_missing_import_preserves_state(self) -> None:  # [slug:edge.type_link_old.update_missing_import] [slug:edge.type_link_old_impl.update_preserve_on_error] [slug:type_link_old.update.missing_import]
        """Verify a failed update preserves definition, checked flag, and re-check count."""
        alpha = _module("alpha", bindings=(_binding("value", _lit("Int")),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("copy", _lit("Str")),))
        self.sut.register_module(alpha)
        self.sut.register_module(bravo)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.update_module(_module("bravo", imports=("missing", "missing")))
        self.assertEqual(self.sut.get_module("bravo"), bravo)
        self.assertTrue(self.sut.is_module_checked("bravo"))
        self.assertEqual(self.sut.recheck_count("bravo"), 1)

    def test_update_staged_cycle_rollback(self) -> None:  # [slug:edge.type_link_old.update_cycle_rollback] [slug:edge.type_link_old_impl.update_staged_cycle_rollback] [slug:type_link_old.update.cycle_rollback]
        """Verify a longer staged cycle rolls the update back entirely."""
        charlie = _module("charlie")
        bravo = _module("bravo", imports=("charlie",))
        alpha = _module("alpha", imports=("bravo",))
        self.sut.register_module(charlie)
        self.sut.register_module(bravo)
        self.sut.register_module(alpha)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.update_module(_module("charlie", imports=("alpha",)))
        self.assertEqual(self.sut.get_module("charlie"), charlie)
        self.assertEqual(self.sut.recheck_count("charlie"), 1)
        self.assertTrue(self.sut.is_module_checked("charlie"))

    def test_update_transitive_invalidation_multi_hop(self) -> None:  # [slug:edge.type_link_old.update_transitive_invalidation] [slug:edge.type_link_old_impl.update_transitive_invalidation] [slug:type_link_old.update.ok]
        """Verify a successful update invalidates every transitive reverse-dependent."""
        alpha = _module("alpha", bindings=(_binding("value", _lit("Int")),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("copy", _lit("Str")),))
        charlie = _module("charlie", imports=("bravo",), bindings=(_binding("last", _lit("Bool")),))
        delta = _module("delta", bindings=(_binding("free", _lit("Int")),))
        for module in (alpha, bravo, charlie, delta):
            self.sut.register_module(module)
        self.sut.check_workspace()
        self.sut.update_module(_module("alpha", bindings=(_binding("value", _lit("Str")),)))
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertFalse(self.sut.is_module_checked("bravo"))
        self.assertFalse(self.sut.is_module_checked("charlie"))
        self.assertTrue(self.sut.is_module_checked("delta"))
        self.assertEqual(self.sut.recheck_count("delta"), 1)
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("bravo"), 2)
        self.assertEqual(self.sut.recheck_count("charlie"), 2)
        self.assertEqual(self.sut.recheck_count("delta"), 1)

    def test_update_to_empty_imports(self) -> None:  # [slug:edge.type_link_old.update_to_empty_imports] [slug:type_link_old.update.ok]
        """Verify clearing a module's imports is legal and still invalidates it."""
        alpha = _module("alpha")
        bravo = _module("bravo", imports=("alpha",))
        self.sut.register_module(alpha)
        self.sut.register_module(bravo)
        self.sut.check_workspace()
        self.sut.update_module(_module("bravo"))
        self.assertFalse(self.sut.is_module_checked("bravo"))
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("bravo"), 2)
        self.assertEqual(self.sut.get_module("bravo").imports, ())

    def test_remove_twice_raises(self) -> None:  # [slug:edge.type_link_old.remove_unknown_module] [slug:type_link_old.remove.unknown]
        """Verify removing an already removed module raises the unknown module error."""
        self.sut.register_module(_module("alpha"))
        self.sut.remove_module("alpha")
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.remove_module("alpha")

    def test_remove_blocked_by_transitive_importer(self) -> None:  # [slug:edge.type_link_old.remove_still_imported] [slug:edge.type_link_old_impl.remove_blocked_by_transitive_importer] [slug:type_link_old.remove.imported]
        """Verify a transitive importer blocks removal and both modules are preserved."""
        base = _module("base")
        middle = _module("middle", imports=("base",))
        top = _module("top", imports=("middle",))
        for module in (base, middle, top):
            self.sut.register_module(module)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.remove_module("base")
        self.assertEqual(set(self.sut.module_ids()), {"base", "middle", "top"})
        self.assertEqual(self.sut.get_module("base"), base)
        self.assertTrue(self.sut.is_module_checked("middle"))
        self.assertEqual(self.sut.recheck_count("middle"), 1)

    def test_remove_last_module_clears_state(self) -> None:  # [slug:edge.type_link_old.remove_last_module] [slug:edge.type_link_old_impl.remove_clears_all_state] [slug:type_link_old.remove.ok]
        """Verify removing the last module deletes its definition, snapshot, and check state."""
        self.sut.register_module(_module("alpha", bindings=(_binding("one", _lit("Int")),)))
        self.sut.check_workspace()
        self.sut.remove_module("alpha")
        self.assertEqual(set(self.sut.module_ids()), set())
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.get_module("alpha")
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    def test_batch_removal_errors(self) -> None:  # [slug:edge.type_link_old.batch_removal_error] [slug:type_link_old.batch.removal_error]
        """Verify batch removals reject unknown and still imported modules."""
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(_module("bravo", imports=("alpha",)))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch((), ("alpha",))
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.apply_workspace_batch((), ("ghost",))
        self.assertEqual(set(self.sut.module_ids()), {"alpha", "bravo"})

    def test_batch_remove_while_imported(self) -> None:  # [slug:edge.type_link_old.batch_remove_while_imported] [slug:type_link_old.batch.removal_error]
        """Verify a removal combined with an upserting importer is rejected."""
        self.sut.register_module(_module("alpha"))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch((_module("bravo", imports=("alpha",)),), ("alpha",))
        self.assertEqual(set(self.sut.module_ids()), {"alpha"})

    def test_batch_cycle_multi_hop(self) -> None:  # [slug:edge.type_link_old.batch_cycle] [slug:type_link_old.batch.cycle]
        """Verify a batch closing a longer import chain into a cycle is rejected atomically."""
        alpha = _module("alpha")
        bravo = _module("bravo")
        charlie = _module("charlie")
        for module in (alpha, bravo, charlie):
            self.sut.register_module(module)
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (
                    _module("alpha", imports=("bravo",)),
                    _module("bravo", imports=("charlie",)),
                    _module("charlie", imports=("bravo",)),
                )
            )
        self.assertEqual(set(self.sut.module_ids()), {"alpha", "bravo", "charlie"})
        self.assertEqual(self.sut.get_module("alpha"), alpha)
        self.assertEqual(self.sut.get_module("bravo"), bravo)
        self.assertEqual(self.sut.get_module("charlie"), charlie)

    def test_batch_missing_import_commits_none(self) -> None:  # [slug:edge.type_link_old.batch_missing_import] [slug:type_link_old.batch.missing_import]
        """Verify a batch leaving an unregistered import commits nothing."""
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch((_module("alpha", imports=("missing",)),))
        self.assertEqual(set(self.sut.module_ids()), set())

    def test_batch_coherence_failure_commits_none(self) -> None:  # [slug:edge.type_link_old.batch_coherence_failure] [slug:type_link_old.batch.coherence_error]
        """Verify a coherence failure commits none of the staged batch."""
        certified = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        self.sut.register_module(certified)
        self.sut.check_workspace()
        trait = type_link_old.TraitDef(
            "Show",
            "a",
            methods=(
                type_link_old.MethodSig("show", (), STR),
                type_link_old.MethodSig("show", (), INT),
            ),
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.apply_workspace_batch((_module("bravo", traits=(trait,)),))
        self.assertEqual(set(self.sut.module_ids()), {"alpha"})
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_batch_type_failure_commits_none(self) -> None:  # [slug:edge.type_link_old.batch_type_failure] [slug:type_link_old.batch.type_error]
        """Verify an inference failure commits none of the staged batch."""
        certified = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        self.sut.register_module(certified)
        self.sut.check_workspace()
        bad = _module("bravo", bindings=(_binding("bad", type_link_old.Var("missing")),))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.apply_workspace_batch((bad,))
        self.assertEqual(set(self.sut.module_ids()), {"alpha"})
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_batch_partial_failure_is_atomic(self) -> None:  # [slug:edge.type_link_old.batch_atomic_rollback] [slug:edge.type_link_old_impl.batch_staged_atomicity] [slug:edge.type_link_old_impl.batch_partial_failure] [slug:type_link_old.batch.commit_ok]
        """Verify a failing upsert prevents a legal removal from being applied."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        bravo = _module("bravo", bindings=(_binding("two", _lit("Str")),))
        self.sut.register_module(alpha)
        self.sut.register_module(bravo)
        self.sut.check_workspace()
        bad = _module("charlie", bindings=(_binding("bad", type_link_old.Var("missing")),))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.apply_workspace_batch((bad,), ("bravo",))
        self.assertEqual(set(self.sut.module_ids()), {"alpha", "bravo"})
        self.assertTrue(self.sut.is_module_checked("bravo"))
        self.assertEqual(self.sut.recheck_count("bravo"), 1)
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_batch_empty_is_noop(self) -> None:  # [slug:edge.type_link_old.batch_empty] [slug:type_link_old.batch.commit_ok]
        """Verify an empty batch returns an empty report without mutating state."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        self.sut.register_module(alpha)
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((), ())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(self.sut.get_module("alpha"), alpha)

    def test_batch_partial_sequences(self) -> None:  # [slug:edge.type_link_old_impl.batch_partial_sequences]
        """Verify only-removal, only-upsert, and empty batches each apply atomically."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("two", _lit("Str")),))
        self.sut.register_module(alpha)
        self.sut.register_module(bravo)
        self.sut.check_workspace()
        removal_report = self.sut.apply_workspace_batch((), ("bravo",))
        self.assertEqual(removal_report.checked_modules, ())
        self.assertEqual(removal_report.skipped_modules, ("alpha",))
        self.assertEqual(set(self.sut.module_ids()), {"alpha"})
        upsert_report = self.sut.apply_workspace_batch(
            (_module("charlie", bindings=(_binding("three", _lit("Bool")),)),)
        )
        self.assertEqual(upsert_report.checked_modules, ("charlie",))
        self.assertEqual(upsert_report.skipped_modules, ("alpha",))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        empty_report = self.sut.apply_workspace_batch((), ())
        self.assertEqual(empty_report.checked_modules, ())
        self.assertEqual(empty_report.skipped_modules, ())

    def test_batch_idempotent_upsert_preserves_state(self) -> None:  # [slug:edge.type_link_old_impl.batch_idempotent_upsert] [slug:edge.type_link_old_impl.batch_staged_atomicity]
        """Verify an equal upsert is applied and re-checked without cascading to dependents."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("two", _lit("Str")),))
        self.sut.register_module(alpha)
        self.sut.register_module(bravo)
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (_module("alpha", bindings=(_binding("one", _lit("Int")),)),)
        )
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("bravo",))
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("bravo"), 1)
        self.assertEqual(self.sut.get_module("alpha"), alpha)

    def test_check_empty_workspace(self) -> None:  # [slug:edge.type_link_old.check_empty_workspace] [slug:type_link_old.check.ok]
        """Verify checking an empty workspace returns an empty zero-binding report."""
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)

    def test_check_dependency_first_deterministic_order(self) -> None:  # [slug:edge.type_link_old.check_dependency_first] [slug:edge.type_link_old_impl.check_deterministic_order] [slug:type_link_old.check.ok]
        """Verify modules are certified in deterministic dependency-first topological order."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("two", _lit("Str")),))
        charlie = _module("charlie", imports=("bravo",), bindings=(_binding("three", _lit("Bool")),))
        for module in (alpha, bravo, charlie):
            self.sut.register_module(module)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "bravo", "charlie"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 3)

    def test_check_early_cutoff_skips_without_counting(self) -> None:  # [slug:edge.type_link_old.check_early_cutoff_skip] [slug:edge.type_link_old_impl.check_early_cutoff_skip_count] [slug:type_link_old.check.ok]
        """Verify an alpha-equivalent upstream digest skips dependents without counting them."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("two", _lit("Str")),))
        self.sut.register_module(alpha)
        self.sut.register_module(bravo)
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "alpha",
                bindings=(
                    _binding("one", type_link_old.Let("scratch", _lit("Int"), type_link_old.Var("scratch"))),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("bravo",))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("bravo"), 1)

    def test_check_trait_change_invalidates_transitive_dependents(self) -> None:  # [slug:edge.type_link_old_impl.check_trait_change_invalidates_dependents] [slug:type_link_old_impl.check.early_cutoff]
        """Verify a trait declaration change forces transitive dependents to be re-checked."""
        alpha = _module("alpha", traits=(type_link_old.TraitDef("Eq", "a"),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("value", _lit("Int")),))
        charlie = _module("charlie", imports=("bravo",), bindings=(_binding("last", _lit("Str")),))
        for module in (alpha, bravo, charlie):
            self.sut.register_module(module)
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "alpha",
                traits=(type_link_old.TraitDef("Eq", "a"), type_link_old.TraitDef("Extra", "a")),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "bravo", "charlie"))
        self.assertEqual(self.sut.recheck_count("bravo"), 2)
        self.assertEqual(self.sut.recheck_count("charlie"), 2)

    def test_check_cutoff_chain_break(self) -> None:  # [slug:edge.type_link_old_impl.check_cutoff_chain_break] [slug:type_link_old_impl.check.early_cutoff]
        """Verify a changed middle digest forces downstream dependents to be re-checked."""
        alpha = _module("alpha", bindings=(_binding("value", _lit("Int")),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("copy", type_link_old.Var("value")),))
        charlie = _module("charlie", imports=("bravo",), bindings=(_binding("last", type_link_old.Var("copy")),))
        for module in (alpha, bravo, charlie):
            self.sut.register_module(module)
        self.sut.check_workspace()
        self.sut.update_module(_module("alpha", bindings=(_binding("value", _lit("Str")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "bravo", "charlie"))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("bravo"), 2)
        self.assertEqual(self.sut.recheck_count("charlie"), 2)

    def test_check_failure_preserves_certified_state(self) -> None:  # [slug:edge.type_link_old.check_failure_preserves_state] [slug:edge.type_link_old_impl.check_rollback_on_error] [slug:type_link_old.check.type_error]
        """Verify a failing pass preserves earlier certified state and reports nothing checked."""
        alpha = _module("alpha", bindings=(_binding("one", _lit("Int")),))
        self.sut.register_module(alpha)
        self.sut.check_workspace()
        bad = _module("bravo", bindings=(_binding("bad", type_link_old.Var("missing")),))
        self.sut.register_module(bad)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertFalse(self.sut.is_module_checked("bravo"))
        self.assertEqual(self.sut.recheck_count("bravo"), 0)

    def test_inv_closure_coherence_leaves_violator_uncertified(self) -> None:  # [slug:edge.type_link_old_impl.inv_closure_coherence] [slug:type_link_old_impl.inv.coherence]
        """Verify a closure-level overlap violates coherence and leaves the importer uncertified."""
        show = _show_trait()
        middle = _module("middle", traits=(show,), impls=(type_link_old.TraitImpl("Show", INT),))
        self.sut.register_module(middle)
        self.sut.check_workspace()
        top = _module("top", imports=("middle",), impls=(type_link_old.TraitImpl("Show", INT),))
        self.sut.register_module(top)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("middle"))
        self.assertEqual(self.sut.recheck_count("middle"), 1)
        self.assertFalse(self.sut.is_module_checked("top"))
        self.assertEqual(self.sut.recheck_count("top"), 0)

    def test_registered_graph_remains_acyclic(self) -> None:  # [slug:edge.type_link_old_impl.inv_acyclic_graph] [slug:type_link_old_impl.inv.acyclic_dag]
        """Verify successful updates leave the registered import graph acyclic and re-checkable."""
        alpha = _module("alpha")
        bravo = _module("bravo", imports=("alpha",))
        self.sut.register_module(alpha)
        self.sut.register_module(bravo)
        self.sut.update_module(_module("bravo", imports=()))
        self.assertEqual(self.sut.get_module("bravo").imports, ())
        self.sut.update_module(_module("bravo", imports=("alpha",)))
        self.assertEqual(self.sut.get_module("bravo").imports, ("alpha",))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "bravo"))

    def test_query_unknown_module_edge(self) -> None:  # [slug:edge.type_link_old.query_unknown_module] [slug:type_link_old.query.unknown_module]
        """Verify querying an unregistered module raises before any binding lookup."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("ghost", "one")

    def test_query_unchecked_and_empty_binding_raise(self) -> None:  # [slug:edge.type_link_old.query_unchecked_or_missing_binding] [slug:type_link_old.query.missing_or_unchecked]
        """Verify unchecked modules and empty binding names raise the type check error."""
        self.sut.register_module(_module("alpha", bindings=(_binding("one", _lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "one")
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "")
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "absent")

    def test_query_alpha_normalized_repeatedly_identical(self) -> None:  # [slug:edge.type_link_old.query_alpha_normalized] [slug:edge.type_link_old_impl.query_canonical_snapshot] [slug:type_link_old.query.ok]
        """Verify repeated queries return the same canonical sorted alpha-normalized scheme."""
        module = _module(
            "alpha",
            bindings=(
                _binding(
                    "values",
                    type_link_old.Record((("b", _lit("Str")), ("a", _lit("Int")))),
                ),
            ),
        )
        self._checked(module)
        first = self.sut.query_binding_type("alpha", "values")
        second = self.sut.query_binding_type("alpha", "values")
        self.assertEqual(first, second)
        self.assertEqual(
            first,
            type_link_old.Scheme((), type_link_old.TRecord((("a", INT), ("b", STR)))),
        )
        self.assertEqual(first.body, type_link_old.TRecord((("a", INT), ("b", STR))))

    def test_query_requires_checked_snapshot(self) -> None:  # [slug:edge.type_link_old_impl.query_requires_checked_snapshot] [slug:type_link_old.query.missing_or_unchecked]
        """Verify a query after an update invalidates the certified snapshot raises."""
        self.sut.register_module(_module("alpha", bindings=(_binding("value", _lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("alpha", bindings=(_binding("value", _lit("Str")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "value")

    def test_resolve_unknown_module_edge(self) -> None:  # [slug:edge.type_link_old.resolve_unknown_module] [slug:type_link_old.resolve.unknown_module]
        """Verify resolving in an unregistered module raises the unknown module error."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.resolve_trait_impl("ghost", "Show", INT)

    def test_resolve_no_match_variants(self) -> None:  # [slug:edge.type_link_old.resolve_no_match] [slug:type_link_old.resolve.error]
        """Verify variable and nullary constructor targets with no impl raise coherence errors."""
        self._checked(_module("alpha", traits=(_show_trait(),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", type_link_old.TVar("x"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", type_link_old.TCon("Nullary"))

    def test_resolve_ambiguous_heads_raise(self) -> None:  # [slug:edge.type_link_old.resolve_ambiguous] [slug:type_link_old.resolve.error]
        """Verify two freshened heads unifying with a variable target are ambiguous."""
        module = _module(
            "alpha",
            traits=(_show_trait(),),
            impls=(type_link_old.TraitImpl("Show", INT), type_link_old.TraitImpl("Show", STR)),
        )
        self._checked(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", type_link_old.TVar("x"))

    def test_resolve_transitive_freshened_impl(self) -> None:  # [slug:edge.type_link_old.resolve_transitive_unique] [slug:edge.type_link_old_impl.resolve_freshened_closure_search] [slug:type_link_old.resolve.ok]
        """Verify resolution searches the transitive closure and freshens head variables."""
        impl = type_link_old.TraitImpl("Show", type_link_old.TCon("Box", (type_link_old.TVar("a"),)))
        base = _module("base", type_decls=("Box",), impls=(impl,))
        middle = _module("middle", imports=("base",), traits=(_show_trait(),))
        top = _module("top", imports=("middle",))
        self.sut.register_module(base)
        self.sut.register_module(middle)
        self.sut.register_module(top)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl("top", "Show", type_link_old.TCon("Box", (INT,))),
            impl,
        )

    def test_resolve_projection_target_does_not_match(self) -> None:  # [slug:edge.type_link_old_impl.resolve_projection_target] [slug:type_link_old.resolve.error]
        """Verify an unnormalized projection over a variable does not match a concrete head."""
        module = _module("alpha", traits=(_show_trait(),), impls=(type_link_old.TraitImpl("Show", INT),))
        self._checked(module)
        target = type_link_old.TProj(type_link_old.TVar("x"), "Show", "Item")
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", target)


    def test_register_duplicate_import_entry_raises(self) -> None:  # [slug:edge.type_link_old.register_missing_import] [slug:type_link_old.register.missing_import]
        """Verify a repeated import entry is rejected naming the offending import."""
        base = _module("base")
        self.sut.register_module(base)
        with self.assertRaises(type_link_old.MissingImportError) as context:
            self.sut.register_module(_module("alpha", imports=("base", "base")))
        self.assertEqual(
            cast(type_link_old.MissingImportError, context.exception).missing_import,
            "base",
        )
        self.assertEqual(set(self.sut.module_ids()), {"base"})

    def test_update_duplicate_import_entry_preserves_state(self) -> None:  # [slug:edge.type_link_old_impl.update_preserve_on_error] [slug:edge.type_link_old.update_missing_import] [slug:type_link_old.update.missing_import]
        """Verify a repeated import entry on update preserves the prior definition and check state."""
        alpha = _module("alpha", bindings=(_binding("value", _lit("Int")),))
        bravo = _module("bravo", imports=("alpha",), bindings=(_binding("copy", _lit("Str")),))
        self.sut.register_module(alpha)
        self.sut.register_module(bravo)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.update_module(_module("bravo", imports=("alpha", "alpha")))
        self.assertEqual(self.sut.get_module("bravo"), bravo)
        self.assertTrue(self.sut.is_module_checked("bravo"))
        self.assertEqual(self.sut.recheck_count("bravo"), 1)


    def test_batch_duplicate_import_entry_rejected(self) -> None:  # [slug:edge.type_link_old_impl.batch_staged_atomicity] [slug:type_link_old.batch.missing_import]
        """Verify a staged upsert with a repeated import entry is rejected atomically."""
        base = _module("base", bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(base)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError) as context:
            self.sut.apply_workspace_batch((_module("alpha", imports=("base", "base")),))
        self.assertEqual(
            cast(type_link_old.MissingImportError, context.exception).missing_import,
            "base",
        )
        self.assertEqual(set(self.sut.module_ids()), {"base"})
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)

    def test_dispatch_invisible_trait_check_workspace_type_error(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify dispatching through an invisible trait fails inference as a type check error."""
        module = _module(
            "alpha",
            bindings=(
                _binding(
                    "bad",
                    type_link_old.TraitMethodCall("Show", "show", _lit("Int")),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError) as context:
            self.sut.check_workspace()
        error = context.exception
        self.assertIs(type(error), type_link_old.TypeCheckError)
        self.assertNotIsInstance(error, type_link_old.TraitCoherenceError)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    def test_dispatch_invisible_trait_batch_type_error_atomic(self) -> None:  # [slug:edge.type_link_old.batch_type_failure] [slug:type_link_old.batch.type_error]
        """Verify a batch staging an invisible-trait dispatch raises a type check error atomically."""
        base = _module("base", bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(base)
        self.sut.check_workspace()
        bad = _module(
            "alpha",
            bindings=(
                _binding(
                    "bad",
                    type_link_old.TraitMethodCall("Show", "show", _lit("Int")),
                ),
            ),
        )
        with self.assertRaises(type_link_old.TypeCheckError) as context:
            self.sut.apply_workspace_batch((bad,))
        error = context.exception
        self.assertIs(type(error), type_link_old.TypeCheckError)
        self.assertNotIsInstance(error, type_link_old.TraitCoherenceError)
        self.assertEqual(set(self.sut.module_ids()), {"base"})
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)

    def test_dispatch_undeclared_method_type_error(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify an undeclared method on a visible trait raises a type check error, not a coherence error."""
        module = _module(
            "alpha",
            traits=(_show_trait(),),
            bindings=(
                _binding(
                    "bad",
                    type_link_old.TraitMethodCall("Show", "missing", _lit("Int")),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError) as context:
            self.sut.check_workspace()
        error = context.exception
        self.assertIs(type(error), type_link_old.TypeCheckError)
        self.assertNotIsInstance(error, type_link_old.TraitCoherenceError)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T02:05:01Z
# LAST_CHANGED: 2026-11-21T01:50:32Z
# CHANGES:
# - [2026-11-21T01:50:32Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:50:32Z
# CROSS_QA_A_AUDIT: 2026-11-21T02:05:01Z
# CROSS_QA_B_AUDIT: 2026-11-21T02:05:03Z
# QA_AUDIT: 2026-11-21T01:50:32Z
# TEST_REQ_AUDIT: 2026-11-21T01:50:40Z
# --- END AUTOFAB METADATA ---

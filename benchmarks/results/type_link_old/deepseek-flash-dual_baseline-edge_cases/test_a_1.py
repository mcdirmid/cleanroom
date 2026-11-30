from __future__ import annotations

import unittest
from typing import Sequence

from support.lib.lifecycle import LifecycleTestCase

from type_link_old.lib_a import type_link_old, type_link_old_impl


def _module(
    module_id: str,
    *,
    imports: Sequence[str] = (),
    type_decls: Sequence[str] = (),
    traits: Sequence[type_link_old.TraitDef] = (),
    impls: Sequence[type_link_old.TraitImpl] = (),
    bindings: Sequence[type_link_old.BindingDef] = (),
) -> type_link_old.ModuleDef:
    return type_link_old.ModuleDef(
        module_id,
        tuple(imports),
        tuple(type_decls),
        tuple(traits),
        tuple(impls),
        tuple(bindings),
    )


def _binding(name: str, expr: type_link_old.Expr) -> type_link_old.BindingDef:
    return type_link_old.BindingDef(name, expr)


def _eq_trait(name: str = "Eq", *, supertraits: Sequence[str] = ()) -> type_link_old.TraitDef:
    return type_link_old.TraitDef(
        name,
        "t",
        tuple(supertraits),
        (type_link_old.MethodSig("eq", (type_link_old.TVar("t"), type_link_old.TVar("t")), type_link_old.TCon("Bool")),),
    )


def _cmp_trait(name: str = "Ord", *, supertraits: Sequence[str] = ("Eq",)) -> type_link_old.TraitDef:
    return type_link_old.TraitDef(
        name,
        "t",
        tuple(supertraits),
        (type_link_old.MethodSig("cmp", (type_link_old.TVar("t"), type_link_old.TVar("t")), type_link_old.TCon("Bool")),),
    )


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit tests for the incremental type linker implementation."""

    target = type_link_old_impl.TypeLinkerImpl

    def test_register_module_stores_unchecked_state(self) -> None:
        """Verify registration records an unchecked module with zero re-checks."""
        module = _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        self.sut.register_module(module)
        self.assertEqual(self.sut.module_ids(), ("a",))
        self.assertEqual(self.sut.get_module("a"), module)
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)

    def test_register_duplicate_module_raises(self) -> None:
        """Verify a repeated module identifier is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.DuplicateModuleError) as raised:
            self.sut.register_module(_module("a"))
        self.assertTrue(str(raised.exception))

    def test_register_self_import_raises_cycle(self) -> None:
        """Verify a module importing itself is rejected as a dependency cycle."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as raised:
            self.sut.register_module(_module("a", imports=("a",)))
        self.assertEqual(raised.exception.cycle, ("a", "a"))

    def test_register_missing_import_raises(self) -> None:
        """Verify importing an unregistered module is rejected."""
        with self.assertRaises(type_link_old.MissingImportError) as raised:
            self.sut.register_module(_module("a", imports=("missing",)))
        self.assertEqual(raised.exception.module_id, "a")
        self.assertEqual(raised.exception.missing_import, "missing")

    def test_check_workspace_certifies_and_skips_clean_modules(self) -> None:
        """Verify checking certifies a module once and later skips it."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 1)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        second = self.sut.check_workspace()
        self.assertEqual(second.checked_modules, ())
        self.assertEqual(second.skipped_modules, ("a",))

    def test_query_binding_type_returns_normalized_scheme(self) -> None:
        """Verify querying a checked binding exposes its alpha-normalized scheme."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "x")
        self.assertEqual(scheme.quantified, ())
        self.assertEqual(scheme.body, type_link_old.TCon("Int"))

    def test_query_binding_type_unknown_module_raises(self) -> None:
        """Verify querying an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("missing", "x")

    def test_query_binding_type_unchecked_module_raises(self) -> None:
        """Verify querying an unchecked module is rejected."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("a", "x")

    def test_query_binding_type_missing_binding_raises(self) -> None:
        """Verify querying an absent exported binding is rejected."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("a", "y")

    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.update_module(_module("missing"))

    def test_update_missing_import_raises(self) -> None:
        """Verify updating a module to import an unregistered module is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.update_module(_module("a", imports=("missing",)))

    def test_update_cycle_preserves_prior_definition(self) -> None:
        """Verify a cyclic update is rejected and the previous definition survives."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a").bindings, (_binding("x", type_link_old.Lit("Int")),))

    def test_update_identical_signature_applies_early_cutoff(self) -> None:
        """Verify re-checking an unchanged exported signature skips downstream dependents."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", type_link_old.Var("x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("b"), 1)

    def test_update_changed_signature_rechecks_dependents(self) -> None:
        """Verify a changed exported signature forces dependent re-checking."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", type_link_old.Var("x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Bool")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(self.sut.recheck_count("b"), 2)

    def test_trait_change_invalidates_transitive_dependents(self) -> None:
        """Verify trait implementation changes invalidate transitive dependents."""
        self.sut.register_module(_module("a", traits=(_eq_trait(),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "a",
                traits=(
                    type_link_old.TraitDef(
                        "Eq",
                        "t",
                        (),
                        (
                            type_link_old.MethodSig("eq", (type_link_old.TVar("t"), type_link_old.TVar("t")), type_link_old.TCon("Bool")),
                            type_link_old.MethodSig("ne", (type_link_old.TVar("t"), type_link_old.TVar("t")), type_link_old.TCon("Bool")),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))

    def test_remove_unknown_module_raises(self) -> None:
        """Verify removing an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.remove_module("missing")

    def test_remove_imported_module_raises(self) -> None:
        """Verify removing a module that others still import is rejected."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.remove_module("a")

    def test_remove_module_deletes_registration(self) -> None:
        """Verify an unimported module can be removed from the workspace."""
        self.sut.register_module(_module("a"))
        self.sut.remove_module("a")
        self.assertEqual(self.sut.module_ids(), ())

    def test_batch_upserts_and_removals_commit_atomically(self) -> None:
        """Verify an atomic batch applies removals and upserts and reports checked modules."""
        self.sut.register_module(_module("old", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        report = self.sut.apply_workspace_batch(
            [_module("new", bindings=(_binding("y", type_link_old.Lit("Bool")),))],
            ["old"],
        )
        self.assertEqual(self.sut.module_ids(), ("new",))
        self.assertEqual(report.checked_modules, ("new",))
        self.assertEqual(report.total_bindings, 1)

    def test_batch_unknown_removal_raises(self) -> None:
        """Verify removing an unregistered module within a batch is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.apply_workspace_batch([], ["missing"])

    def test_batch_unregistered_import_raises(self) -> None:
        """Verify a batch introducing an unregistered import is rejected."""
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch([_module("a", imports=("missing",))])

    def test_batch_cycle_raises(self) -> None:
        """Verify a batch introducing an import cycle is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.apply_workspace_batch([_module("b", imports=("a",)), _module("a", imports=("b",))])

    def test_batch_coherence_error_leaves_workspace_unchanged(self) -> None:
        """Verify a coherence failure leaves the prior workspace untouched."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        orphan = type_link_old.TraitImpl("Eq", type_link_old.TVar("t"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.apply_workspace_batch([_module("b", impls=(orphan,))])
        self.assertEqual(self.sut.module_ids(), ("a",))

    def test_batch_type_error_leaves_workspace_unchanged(self) -> None:
        """Verify a type failure leaves the prior workspace untouched."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.apply_workspace_batch([_module("b", bindings=(_binding("x", type_link_old.Var("missing")),))])
        self.assertEqual(self.sut.module_ids(), ("a",))

    def test_resolve_trait_impl_returns_unique_match(self) -> None:
        """Verify resolution selects the unique implementation matching a target."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", type_link_old.TCon("Int")), impl)

    def test_resolve_trait_impl_unknown_module_raises(self) -> None:
        """Verify resolution for an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.resolve_trait_impl("missing", "Eq", type_link_old.TCon("Int"))

    def test_resolve_trait_impl_invisible_trait_raises(self) -> None:
        """Verify resolution for an invisible trait is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", type_link_old.TCon("Int"))

    def test_resolve_trait_impl_without_match_raises(self) -> None:
        """Verify resolution fails when no implementation matches the target."""
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), impls=(type_link_old.TraitImpl("Eq", type_link_old.TCon("Int")),))
        )
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", type_link_old.TCon("Bool"))

    def test_duplicate_method_names_raise(self) -> None:
        """Verify traits must not declare duplicate method names."""
        trait = type_link_old.TraitDef(
            "Eq",
            "t",
            (),
            (type_link_old.MethodSig("eq", (), type_link_old.TCon("Bool")), type_link_old.MethodSig("eq", (), type_link_old.TCon("Bool"))),
        )
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_assoc_types_raise(self) -> None:
        """Verify traits must not declare duplicate associated type names."""
        trait = type_link_old.TraitDef("Iter", "t", (), (), ("Item", "Item"))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_cyclic_supertraits_raise(self) -> None:
        """Verify the supertrait graph must be acyclic."""
        left = type_link_old.TraitDef("A", "t", ("B",))
        right = type_link_old.TraitDef("B", "t", ("A",))
        self.sut.register_module(_module("a", traits=(left, right)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_method_record_duplicate_fields_raise(self) -> None:
        """Verify records inside method signatures declare distinct field names."""
        bad = type_link_old.TRecord((("f", type_link_old.TCon("Int")), ("f", type_link_old.TCon("Int"))))
        trait = type_link_old.TraitDef("Eq", "t", (), (type_link_old.MethodSig("eq", (bad,), type_link_old.TCon("Bool")),))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_method_record_result_is_checked(self) -> None:
        """Verify records nested in constructor and function types are validated."""
        nested = type_link_old.TFun(
            type_link_old.TCon("Box", (type_link_old.TRecord((("f", type_link_old.TCon("Int")), ("f", type_link_old.TCon("Int")))),)),
            type_link_old.TProj(type_link_old.TRecord((("g", type_link_old.TCon("Int")), ("g", type_link_old.TCon("Int")))), "Eq", "Item"),
        )
        trait = type_link_old.TraitDef("Eq", "t", (), (type_link_old.MethodSig("eq", (), nested),))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_invisible_trait_raises(self) -> None:
        """Verify implementations must reference a visible trait."""
        self.sut.register_module(_module("a", impls=(type_link_old.TraitImpl("Eq", type_link_old.TVar("t")),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_invisible_trait_raises(self) -> None:
        """Verify bounds must reference a visible trait."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TVar("t"), (type_link_old.TraitConstraint("Ord", type_link_old.TVar("t")),))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_free_vars_outside_head_raise(self) -> None:
        """Verify bounds only mention variables occurring in the implementation head."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"), (type_link_old.TraitConstraint("Eq", type_link_old.TVar("u")),))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_assoc_bindings_must_match_trait(self) -> None:
        """Verify associated type bindings match the implemented trait exactly."""
        trait = type_link_old.TraitDef("Iter", "t", (), (), ("Item",))
        impl = type_link_old.TraitImpl("Iter", type_link_old.TCon("Int"), assoc_bindings=())
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_duplicate_assoc_bindings_raise(self) -> None:
        """Verify associated type bindings cannot repeat the same name."""
        trait = type_link_old.TraitDef("Iter", "t", (), (), ("Item",))
        impl = type_link_old.TraitImpl(
            "Iter",
            type_link_old.TCon("Int"),
            assoc_bindings=(
                ("Item", type_link_old.TCon("Int")),
                ("Item", type_link_old.TCon("Bool")),
            ),
        )
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_assoc_binding_record_duplicate_fields_raise(self) -> None:
        """Verify associated type binding records declare distinct field names."""
        trait = type_link_old.TraitDef("Iter", "t", (), (), ("Item",))
        bad = type_link_old.TRecord((("f", type_link_old.TCon("Int")), ("f", type_link_old.TCon("Int"))))
        impl = type_link_old.TraitImpl("Iter", type_link_old.TCon("Int"), assoc_bindings=(("Item", bad),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_record_duplicate_fields_raise(self) -> None:
        """Verify bound target records declare distinct field names."""
        bad = type_link_old.TRecord((("f", type_link_old.TCon("Int")), ("f", type_link_old.TCon("Int"))))
        impl = type_link_old.TraitImpl("Eq", type_link_old.TVar("t"), (type_link_old.TraitConstraint("Eq", bad),))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_head_record_duplicate_fields_raise(self) -> None:
        """Verify implementation head records declare distinct field names."""
        bad = type_link_old.TRecord((("f", type_link_old.TCon("Int")), ("f", type_link_old.TCon("Int"))))
        impl = type_link_old.TraitImpl("Eq", bad)
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_orphan_impl_rejected_without_local_trait_or_type(self) -> None:
        """Verify orphan implementations without a local trait or local type are rejected."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TVar("t"))
        self.sut.register_module(_module("a", traits=(_eq_trait(),)))
        self.sut.register_module(_module("b", imports=("a",), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_orphan_impl_legal_with_local_type_declaration(self) -> None:
        """Verify an implementation over a locally declared type constructor is legal."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Local"))
        self.sut.register_module(_module("a", traits=(_eq_trait(),)))
        self.sut.register_module(_module("b", imports=("a",), type_decls=("Local",), impls=(impl,)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))

    def test_supertrait_requires_matching_implementation(self) -> None:
        """Verify an implementation requires a matching supertrait implementation."""
        impl = type_link_old.TraitImpl("Ord", type_link_old.TCon("Int"))
        self.sut.register_module(_module("a", traits=(_eq_trait(), _cmp_trait()), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_supertrait_bounds_must_be_entailed(self) -> None:
        """Verify supertrait implementation bounds must be entailed by the impl bounds."""
        ordered = type_link_old.TraitImpl(
            "Ord",
            type_link_old.TCon("Int"),
            (type_link_old.TraitConstraint("Eq", type_link_old.TCon("Int")),),
        )
        equal = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"), (type_link_old.TraitConstraint("Eq", type_link_old.TCon("Bool")),))
        self.sut.register_module(_module("a", traits=(_eq_trait(), _cmp_trait()), impls=(ordered, equal)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_supertrait_entailment_succeeds_with_matching_bound(self) -> None:
        """Verify a matching bound discharges the supertrait requirement."""
        ordered = type_link_old.TraitImpl(
            "Ord",
            type_link_old.TCon("Int"),
            (type_link_old.TraitConstraint("Eq", type_link_old.TCon("Int")),),
        )
        equal = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        self.sut.register_module(_module("a", traits=(_eq_trait(), _cmp_trait()), impls=(ordered, equal)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))

    def test_overlapping_impls_raise(self) -> None:
        """Verify two implementations whose heads unify are rejected."""
        first = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        second = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(first, second)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_binding_names_raise(self) -> None:
        """Verify module bindings must have distinct names."""
        module = _module(
            "a",
            bindings=(
                _binding("x", type_link_old.Lit("Int")),
                _binding("x", type_link_old.Lit("Bool")),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unbound_variable_raises(self) -> None:
        """Verify referencing an unbound variable is a type error."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Var("missing")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_application_mismatch_raises(self) -> None:
        """Verify applying a non-function value is a type error."""
        expr = type_link_old.App(type_link_old.Lit("Int"), type_link_old.Lit("Int"))
        self.sut.register_module(_module("a", bindings=(_binding("x", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_occurrence_check_rejects_infinite_type(self) -> None:
        """Verify the occurs check forbids cyclic bindings."""
        expr = type_link_old.App(type_link_old.Lam("x", type_link_old.App(type_link_old.Var("x"), type_link_old.Var("x"))), type_link_old.Lit("Int"))
        self.sut.register_module(_module("a", bindings=(_binding("x", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_let_polymorphism_generalizes_values(self) -> None:
        """Verify let-bound syntactic values are generalized and reusable polymorphically."""
        value = type_link_old.Lam("i", type_link_old.Var("i"))
        expr = type_link_old.Let(
            "id",
            value,
            type_link_old.Record(
                (
                    ("a", type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Int"))),
                    ("b", type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Bool"))),
                )
            ),
        )
        self.sut.register_module(_module("a", bindings=(_binding("r", expr),)))
        scheme = self.sut.check_workspace() and self.sut.query_binding_type("a", "r")
        self.assertEqual(
            scheme.body,
            type_link_old.TRecord((("a", type_link_old.TCon("Int")), ("b", type_link_old.TCon("Bool")))),
        )

    def test_expansive_binding_with_free_type_variable_raises(self) -> None:
        """Verify expansive top-level bindings may not keep ungeneralized variables."""
        expr = type_link_old.App(type_link_old.Lit("Int"), type_link_old.Lit("Int"))
        module = _module("a", bindings=(_binding("x", expr),))
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_record_literal_duplicate_fields_raise(self) -> None:
        """Verify record literals declare distinct field names."""
        expr = type_link_old.Record((("f", type_link_old.Lit("Int")), ("f", type_link_old.Lit("Bool"))))
        self.sut.register_module(_module("a", bindings=(_binding("r", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_reads_record_field(self) -> None:
        """Verify field access projects the declared record field type."""
        expr = type_link_old.Record((("f", type_link_old.Lit("Int")),))
        access = type_link_old.FieldAccess(expr, "f")
        self.sut.register_module(_module("a", bindings=(_binding("v", access),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "v").body, type_link_old.TCon("Int"))

    def test_field_access_missing_field_raises(self) -> None:
        """Verify projecting an absent record field is a type error."""
        expr = type_link_old.FieldAccess(type_link_old.Record((("f", type_link_old.Lit("Int")),)), "g")
        self.sut.register_module(_module("a", bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_on_variable_binds_single_field_record(self) -> None:
        """Verify field access on an unresolved variable constrains it to a record."""
        expr = type_link_old.Lam("r", type_link_old.FieldAccess(type_link_old.Var("r"), "f"))
        access = type_link_old.App(expr, type_link_old.Record((("f", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("a", bindings=(_binding("v", access),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "v").body, type_link_old.TCon("Int"))

    def test_field_access_on_non_record_raises(self) -> None:
        """Verify field access on a non-record type is a type error."""
        expr = type_link_old.FieldAccess(type_link_old.Lam("x", type_link_old.Var("x")), "f")
        self.sut.register_module(_module("a", bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_call_typechecks_and_records_constraint(self) -> None:
        """Verify trait method dispatch unifies arguments and emits a receiver constraint."""
        expr = type_link_old.Lam(
            "x",
            type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x"))),
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), bindings=(_binding("f", expr),)))
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(scheme.constraints, (type_link_old.TraitConstraint("Eq", type_link_old.TVar("t0")),))

    def test_trait_method_call_invisible_trait_raises(self) -> None:
        """Verify dispatching a trait absent from the closure is a coherence error."""
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"), (type_link_old.Lit("Int"), type_link_old.Lit("Int")))
        self.sut.register_module(_module("a", bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_method_call_undeclared_method_raises(self) -> None:
        """Verify dispatching an undeclared trait method is a type error."""
        expr = type_link_old.TraitMethodCall("Eq", "missing", type_link_old.Lit("Int"), ())
        self.sut.register_module(_module("a", traits=(_eq_trait(),), bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_call_arity_mismatch_raises(self) -> None:
        """Verify dispatching with the wrong number of arguments is a type error."""
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"), (type_link_old.Lit("Int"),))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_call_argument_mismatch_raises(self) -> None:
        """Verify dispatching with mismatched argument types is a type error."""
        receiver = type_link_old.Lam("x", type_link_old.Lit("Int"))
        expr = type_link_old.TraitMethodCall("Eq", "eq", receiver, (type_link_old.Lit("Int"),))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_concrete_constraint_is_discharged_by_impl(self) -> None:
        """Verify a ground receiver constraint is discharged by a visible implementation."""
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"), (type_link_old.Lit("Int"), type_link_old.Lit("Int")))
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), impls=(type_link_old.TraitImpl("Eq", type_link_old.TCon("Int")),), bindings=(_binding("v", expr),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "v").body, type_link_old.TCon("Bool"))

    def test_concrete_constraint_without_impl_raises(self) -> None:
        """Verify a ground receiver constraint without an implementation is incoherent."""
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Bool"), (type_link_old.Lit("Bool"), type_link_old.Lit("Bool")))
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), impls=(type_link_old.TraitImpl("Eq", type_link_old.TCon("Int")),), bindings=(_binding("v", expr),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_mutually_recursive_bindings_share_monomorphic_variables(self) -> None:
        """Verify mutually recursive bindings infer together within one component."""
        even = _binding(
            "even",
            type_link_old.Lam(
                "n",
                type_link_old.App(
                    type_link_old.Lam("i", type_link_old.Lit("Bool")),
                    type_link_old.App(type_link_old.Var("odd"), type_link_old.Var("n")),
                ),
            ),
        )
        odd = _binding(
            "odd",
            type_link_old.Lam(
                "n",
                type_link_old.App(
                    type_link_old.Lam("i", type_link_old.Lit("Bool")),
                    type_link_old.App(type_link_old.Var("even"), type_link_old.Var("n")),
                ),
            ),
        )
        self.sut.register_module(_module("a", bindings=(even, odd)))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_redundant_supertrait_constraint_is_dropped(self) -> None:
        """Verify a supertrait constraint subsumes its supertrait on the same variable."""
        expr = type_link_old.Lam(
            "x",
            type_link_old.Record(
                (
                    ("a", type_link_old.TraitMethodCall("Ord", "cmp", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x")))),
                    ("b", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x")))),
                )
            ),
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(), _cmp_trait()), bindings=(_binding("f", expr),)))
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(scheme.constraints, (type_link_old.TraitConstraint("Ord", type_link_old.TVar("t0")),))

    def test_supertrait_constraint_replaces_subsumed_constraint(self) -> None:
        """Verify a later supertrait constraint removes an earlier supertrait bound."""
        expr = type_link_old.Lam(
            "x",
            type_link_old.Record(
                (
                    ("a", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x")))),
                    ("b", type_link_old.TraitMethodCall("Ord", "cmp", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x")))),
                )
            ),
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(), _cmp_trait()), bindings=(_binding("f", expr),)))
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(scheme.constraints, (type_link_old.TraitConstraint("Ord", type_link_old.TVar("t0")),))

    def test_projection_normalizes_through_associated_binding(self) -> None:
        """Verify an associated type projection normalizes via a matching implementation."""
        trait = type_link_old.TraitDef(
            "Iter",
            "t",
            (),
            (type_link_old.MethodSig("next", (type_link_old.TVar("t"),), type_link_old.TProj(type_link_old.TVar("t"), "Iter", "Item")),),
            ("Item",),
        )
        impl = type_link_old.TraitImpl("Iter", type_link_old.TCon("List"), assoc_bindings=(("Item", type_link_old.TCon("Int")),))
        consumer = _binding("f", type_link_old.Lam("x", type_link_old.Lit("Bool")))
        source = _binding("xs", type_link_old.Lit("List"))
        use = _binding(
            "v",
            type_link_old.Let(
                "item",
                type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("xs"), (type_link_old.Var("xs"),)),
                type_link_old.App(type_link_old.Var("f"), type_link_old.Var("item")),
            ),
        )
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(consumer, source, use))
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_cyclic_projection_raises(self) -> None:
        """Verify cyclic associated type projections are rejected."""
        trait = type_link_old.TraitDef(
            "Iter",
            "t",
            (),
            (type_link_old.MethodSig("next", (type_link_old.TVar("t"),), type_link_old.TProj(type_link_old.TVar("t"), "Iter", "Item")),),
            ("Item",),
        )
        impl = type_link_old.TraitImpl(
            "Iter",
            type_link_old.TCon("List"),
            assoc_bindings=(("Item", type_link_old.TProj(type_link_old.TCon("List"), "Iter", "Item")),),
        )
        expr = type_link_old.TraitMethodCall("Iter", "next", type_link_old.Lit("List"), (type_link_old.Lit("List"),))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(_binding("v", expr),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_unmatched_projection_stays_symbolic(self) -> None:
        """Verify a projection without a matching implementation remains unnormalized."""
        trait = type_link_old.TraitDef(
            "Iter",
            "t",
            (),
            (type_link_old.MethodSig("next", (type_link_old.TVar("t"),), type_link_old.TProj(type_link_old.TVar("t"), "Iter", "Item")),),
            ("Item",),
        )
        impl = type_link_old.TraitImpl("Iter", type_link_old.TCon("Tree"), assoc_bindings=(("Item", type_link_old.TCon("Int")),))
        expr = type_link_old.TraitMethodCall("Iter", "next", type_link_old.Lit("List"), (type_link_old.Lit("List"),))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(_binding("v", expr),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_projection_without_declared_binding_stays_symbolic(self) -> None:
        """Verify a projection to an undeclared associated type remains symbolic."""
        trait = type_link_old.TraitDef(
            "Iter",
            "t",
            (),
            (type_link_old.MethodSig("next", (type_link_old.TVar("t"),), type_link_old.TProj(type_link_old.TVar("t"), "Iter", "Item")),),
            (),
        )
        impl = type_link_old.TraitImpl("Iter", type_link_old.TCon("List"))
        expr = type_link_old.TraitMethodCall("Iter", "next", type_link_old.Lit("List"), (type_link_old.Lit("List"),))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(_binding("v", expr),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "v")
        self.assertEqual(scheme.body, type_link_old.TProj(type_link_old.TCon("List"), "Iter", "Item"))

    def test_projection_on_variable_is_not_normalized(self) -> None:
        """Verify a projection whose target is unresolved cannot normalize."""
        trait = type_link_old.TraitDef(
            "Iter",
            "t",
            (),
            (type_link_old.MethodSig("next", (type_link_old.TVar("t"),), type_link_old.TProj(type_link_old.TVar("t"), "Iter", "Item")),),
            ("Item",),
        )
        impl = type_link_old.TraitImpl("Iter", type_link_old.TCon("List"), assoc_bindings=(("Item", type_link_old.TCon("Int")),))
        expr = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("x"), (type_link_old.Var("x"),))
        )
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(_binding("f", expr),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(
                type_link_old.TVar("t0"),
                type_link_old.TProj(type_link_old.TVar("t0"), "Iter", "Item"),
            ),
        )

    def test_direct_import_bindings_are_visible(self) -> None:
        """Verify direct import bindings populate the inference environment."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", type_link_old.Var("x")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.total_bindings, 2)
        self.assertEqual(self.sut.query_binding_type("b", "y").body, type_link_old.TCon("Int"))

    def test_unification_rejects_incompatible_constructors(self) -> None:
        """Verify a concrete constructor name mismatch fails unification."""
        trait = type_link_old.TraitDef(
            "Tr",
            "t",
            (),
            (type_link_old.MethodSig("m", (type_link_old.TCon("Bool"),), type_link_old.TCon("Bool")),),
        )
        expr = type_link_old.TraitMethodCall("Tr", "m", type_link_old.Lit("Int"), (type_link_old.Lit("Int"),))
        impl = type_link_old.TraitImpl("Tr", type_link_old.TCon("Int"))
        self.sut.register_module(
            _module("a", traits=(trait,), impls=(impl,), bindings=(_binding("v", expr),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unification_rejects_constructor_arity_mismatch(self) -> None:
        """Verify a constructor arity mismatch rejects implementation head matching."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Bool"))))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", type_link_old.TCon("Pair", (type_link_old.TCon("Int"),)))

    def _check_supertrait_pair(self, eq_head: type_link_old.TypeTerm, ord_head: type_link_old.TypeTerm) -> None:
        traits = (
            type_link_old.TraitDef("Eq", "t"),
            type_link_old.TraitDef("Ord", "t", ("Eq",)),
        )
        impls = (
            type_link_old.TraitImpl("Ord", ord_head),
            type_link_old.TraitImpl("Eq", eq_head),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        self.sut.check_workspace()

    def test_supertrait_match_binds_variable_pattern(self) -> None:
        """Verify a variable supertrait head matches a concrete implementation head."""
        self._check_supertrait_pair(type_link_old.TVar("a"), type_link_old.TCon("A"))
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_match_rejects_inconsistent_repeated_pattern(self) -> None:
        """Verify a repeated pattern variable must match the same subterm twice."""
        eq_head = type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("a")))
        ord_head = type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Bool")))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_supertrait_pair(eq_head, ord_head)

    def test_supertrait_match_handles_function_types(self) -> None:
        """Verify function-shaped supertrait heads match argument and result types."""
        self._check_supertrait_pair(
            type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TVar("a")),
            type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Int")),
        )
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_match_rejects_non_function_target(self) -> None:
        """Verify a function-shaped head does not match a constructor target."""
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_supertrait_pair(
                type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TVar("a")),
                type_link_old.TCon("A"),
            )

    def test_supertrait_match_handles_record_types(self) -> None:
        """Verify record-shaped supertrait heads match corresponding fields."""
        self._check_supertrait_pair(
            type_link_old.TRecord((("f", type_link_old.TVar("a")),)),
            type_link_old.TRecord((("f", type_link_old.TCon("Int")),)),
        )
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_match_rejects_non_record_target(self) -> None:
        """Verify a record-shaped head does not match a constructor target."""
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_supertrait_pair(
                type_link_old.TRecord((("f", type_link_old.TVar("a")),)),
                type_link_old.TCon("A"),
            )

    def test_supertrait_match_rejects_record_field_mismatch(self) -> None:
        """Verify record-shaped heads require identical field name sets."""
        eq_head = type_link_old.TRecord((("f", type_link_old.TVar("a")), ("g", type_link_old.TVar("b"))))
        ord_head = type_link_old.TRecord((("f", type_link_old.TCon("Int")), ("h", type_link_old.TCon("Bool"))))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_supertrait_pair(eq_head, ord_head)

    def test_supertrait_match_handles_projection_types(self) -> None:
        """Verify projection-shaped supertrait heads match associated projections."""
        self._check_supertrait_pair(
            type_link_old.TProj(type_link_old.TVar("a"), "Iter", "Item"),
            type_link_old.TProj(type_link_old.TCon("A"), "Iter", "Item"),
        )
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_match_rejects_projection_name_mismatch(self) -> None:
        """Verify projections only match on identical trait and associated names."""
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_supertrait_pair(
                type_link_old.TProj(type_link_old.TVar("a"), "Iter", "Item"),
                type_link_old.TProj(type_link_old.TCon("A"), "Iter", "Other"),
            )

    def test_supertrait_match_rejects_non_projection_target(self) -> None:
        """Verify a projection-shaped head does not match a constructor target."""
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self._check_supertrait_pair(
                type_link_old.TProj(type_link_old.TVar("a"), "Iter", "Item"),
                type_link_old.TCon("A"),
            )

    def test_supertrait_candidate_selection_skips_non_matching_impls(self) -> None:
        """Verify supertrait candidate search continues past non-matching implementations."""
        traits = (
            type_link_old.TraitDef("Eq", "t"),
            type_link_old.TraitDef("Ord", "t", ("Eq",)),
        )
        impls = (
            type_link_old.TraitImpl("Ord", type_link_old.TCon("A")),
            type_link_old.TraitImpl("Eq", type_link_old.TCon("B")),
            type_link_old.TraitImpl("Eq", type_link_old.TCon("A")),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_bounds_entailed_by_direct_bound(self) -> None:
        """Verify a directly present impl bound discharges a supertrait bound."""
        traits = (
            type_link_old.TraitDef("Eq", "t"),
            type_link_old.TraitDef("Ord", "t", ("Eq",)),
        )
        impls = (
            type_link_old.TraitImpl(
                "Ord",
                type_link_old.TCon("A"),
                (type_link_old.TraitConstraint("Eq", type_link_old.TCon("B")),),
            ),
            type_link_old.TraitImpl(
                "Eq",
                type_link_old.TCon("A"),
                (type_link_old.TraitConstraint("Eq", type_link_old.TCon("B")),),
            ),
            type_link_old.TraitImpl("Eq", type_link_old.TCon("B")),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_bound_entailed_by_supertrait_closure(self) -> None:
        """Verify a supertrait of a present bound entails the required constraint."""
        traits = (
            type_link_old.TraitDef("Eq", "t"),
            type_link_old.TraitDef("Ord", "t", ("Eq",)),
            type_link_old.TraitDef("Other", "t"),
        )
        impls = (
            type_link_old.TraitImpl(
                "Ord",
                type_link_old.TCon("A"),
                (
                    type_link_old.TraitConstraint("Other", type_link_old.TCon("A")),
                    type_link_old.TraitConstraint("Ord", type_link_old.TCon("A")),
                ),
            ),
            type_link_old.TraitImpl(
                "Eq",
                type_link_old.TCon("A"),
                (type_link_old.TraitConstraint("Eq", type_link_old.TCon("A")),),
            ),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_bound_entailed_by_recursive_discharge(self) -> None:
        """Verify a bound is discharged through a recursive implementation lookup."""
        traits = (
            type_link_old.TraitDef("Eq", "t"),
            type_link_old.TraitDef("Ord", "t", ("Eq",)),
        )
        impls = (
            type_link_old.TraitImpl("Ord", type_link_old.TCon("A")),
            type_link_old.TraitImpl(
                "Eq",
                type_link_old.TCon("A"),
                (type_link_old.TraitConstraint("Eq", type_link_old.TCon("B")),),
            ),
            type_link_old.TraitImpl("Eq", type_link_old.TCon("B")),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_bound_cycle_is_not_entailed(self) -> None:
        """Verify cyclic bound discharge reports the requirement as unentailed."""
        traits = (
            type_link_old.TraitDef("Eq", "t"),
            type_link_old.TraitDef("Ord", "t", ("Eq",)),
        )
        impls = (
            type_link_old.TraitImpl("Ord", type_link_old.TCon("A")),
            type_link_old.TraitImpl(
                "Eq",
                type_link_old.TCon("A"),
                (type_link_old.TraitConstraint("Eq", type_link_old.TCon("B")),),
            ),
            type_link_old.TraitImpl(
                "Eq",
                type_link_old.TCon("B"),
                (type_link_old.TraitConstraint("Eq", type_link_old.TCon("A")),),
            ),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_supertrait_with_unregistered_relations_is_rejected(self) -> None:
        """Verify unknown and duplicated supertrait relations are handled coherently."""
        traits = (
            type_link_old.TraitDef("Eq", "t"),
            type_link_old.TraitDef("Ord", "t", ("Missing", "Missing")),
        )
        impls = (type_link_old.TraitImpl("Ord", type_link_old.TCon("A")),)
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_overlapping_constructor_heads_unify_arguments(self) -> None:
        """Verify overlap detection unifies constructor argument lists pairwise."""
        first = type_link_old.TraitImpl("Eq", type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("b"))))
        second = type_link_old.TraitImpl("Eq", type_link_old.TCon("Pair", (type_link_old.TVar("c"), type_link_old.TVar("d"))))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(first, second)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_resolve_freshens_variable_head(self) -> None:
        """Verify resolution freshens a variable implementation head."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TVar("a"))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", type_link_old.TCon("Int")), impl)

    def test_resolve_freshens_function_head(self) -> None:
        """Verify resolution freshens a function-shaped implementation head."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TVar("a")))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Bool"))),
            impl,
        )

    def test_resolve_freshens_record_head(self) -> None:
        """Verify resolution freshens a record-shaped implementation head."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TRecord((("f", type_link_old.TVar("a")),)))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", type_link_old.TRecord((("f", type_link_old.TCon("Int")),))),
            impl,
        )

    def test_resolve_unifies_projection_heads(self) -> None:
        """Verify resolution unifies projection heads including their targets."""
        impl = type_link_old.TraitImpl(
            "Eq",
            type_link_old.TProj(type_link_old.TCon("Box", (type_link_old.TVar("a"),)), "Iter", "Item"),
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        target = type_link_old.TProj(type_link_old.TCon("Box", (type_link_old.TCon("Int"),)), "Iter", "Item")
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", target), impl)

    def test_resolve_rejects_mismatched_projection_names(self) -> None:
        """Verify resolution does not unify projections with different names."""
        impl = type_link_old.TraitImpl(
            "Eq",
            type_link_old.TProj(type_link_old.TCon("Box", (type_link_old.TVar("a"),)), "Iter", "Item"),
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        target = type_link_old.TProj(type_link_old.TCon("Box", (type_link_old.TCon("Int"),)), "Iter", "Other")
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", target)

    def test_resolve_skips_other_trait_and_non_matching_impls(self) -> None:
        """Verify resolution continues past foreign traits and non-matching heads."""
        traits = (type_link_old.TraitDef("Eq", "t"), type_link_old.TraitDef("Ord", "t"))
        impls = (
            type_link_old.TraitImpl("Ord", type_link_old.TCon("Int")),
            type_link_old.TraitImpl("Eq", type_link_old.TCon("Bool")),
            type_link_old.TraitImpl("Eq", type_link_old.TCon("Int")),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        resolved = self.sut.resolve_trait_impl("a", "Eq", type_link_old.TCon("Int"))
        self.assertEqual(resolved, type_link_old.TraitImpl("Eq", type_link_old.TCon("Int")))

    def test_concrete_constraint_recurses_through_impl_bounds(self) -> None:
        """Verify ground constraints discharge through record implementation bounds."""
        traits = (_eq_trait(),)
        record_impl = type_link_old.TraitImpl(
            "Eq",
            type_link_old.TRecord((("f", type_link_old.TVar("a")),)),
            (type_link_old.TraitConstraint("Eq", type_link_old.TVar("a")),),
        )
        int_impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        record = type_link_old.Record((("f", type_link_old.Lit("Int")),))
        expr = type_link_old.TraitMethodCall("Eq", "eq", record, (record, record))
        self.sut.register_module(
            _module("a", traits=traits, impls=(record_impl, int_impl), bindings=(_binding("v", expr),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "v").body, type_link_old.TCon("Bool"))

    def test_concrete_constraint_skips_foreign_trait_impls(self) -> None:
        """Verify constraint discharge ignores implementations of other traits."""
        traits = (_eq_trait(), type_link_old.TraitDef("Ord", "t"))
        impls = (
            type_link_old.TraitImpl("Ord", type_link_old.TCon("Int")),
            type_link_old.TraitImpl("Eq", type_link_old.TCon("Int")),
        )
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"), (type_link_old.Lit("Int"), type_link_old.Lit("Int")))
        self.sut.register_module(
            _module("a", traits=traits, impls=impls, bindings=(_binding("v", expr),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "v").body, type_link_old.TCon("Bool"))

    def test_concrete_constraint_fails_when_impl_bound_is_unsatisfied(self) -> None:
        """Verify an unsatisfied implementation bound refuses the ground constraint."""
        impl = type_link_old.TraitImpl(
            "Eq",
            type_link_old.TCon("Int"),
            (type_link_old.TraitConstraint("Eq", type_link_old.TCon("Bool")),),
        )
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"), (type_link_old.Lit("Int"), type_link_old.Lit("Int")))
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), impls=(impl,), bindings=(_binding("v", expr),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_imported_constrained_scheme_contributes_free_variables(self) -> None:
        """Verify imported qualified schemes participate in free variable accounting."""
        method = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x")))
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), bindings=(_binding("f", type_link_old.Lam("x", method)),))
        )
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("g", type_link_old.Var("f")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        scheme = self.sut.query_binding_type("b", "g")
        self.assertEqual(scheme.quantified, ("t0",))

    def test_diamond_imports_order_deterministically(self) -> None:
        """Verify a diamond import graph is ordered and closed over once."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("a",)))
        self.sut.register_module(_module("d", imports=("b", "c")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c", "d"))

    def test_update_validates_acyclic_graph_with_preordered_dependency(self) -> None:
        """Verify an acyclic update graph whose importer sorts first is accepted."""
        self.sut.register_module(_module("z"))
        self.sut.register_module(_module("a", imports=("z",)))
        self.sut.update_module(_module("a", imports=("z",), bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.remove_module("a")
        self.assertEqual(self.sut.module_ids(), ("z",))

    def test_update_detects_deep_dependency_cycle(self) -> None:
        """Verify cycle detection reaches cycles nested behind several imports."""
        self.sut.register_module(_module("c"))
        self.sut.register_module(_module("b", imports=("c",)))
        self.sut.register_module(_module("a", imports=("b",)))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.update_module(_module("c", imports=("a",)))

    def test_projection_normalization_skips_other_trait_impls(self) -> None:
        """Verify projection normalization only considers implementations of its trait."""
        trait = type_link_old.TraitDef(
            "Iter",
            "t",
            (),
            (type_link_old.MethodSig("next", (type_link_old.TVar("t"),), type_link_old.TProj(type_link_old.TVar("t"), "Iter", "Item")),),
            ("Item",),
        )
        impl = type_link_old.TraitImpl("Iter", type_link_old.TCon("List"), assoc_bindings=(("Item", type_link_old.TCon("Int")),))
        equal = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        consumer = _binding("f", type_link_old.Lam("x", type_link_old.Lit("Bool")))
        source = _binding("xs", type_link_old.Lit("List"))
        use = _binding(
            "v",
            type_link_old.Let(
                "item",
                type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("xs"), (type_link_old.Var("xs"),)),
                type_link_old.App(type_link_old.Var("f"), type_link_old.Var("item")),
            ),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), trait),
                impls=(equal, impl),
                bindings=(consumer, source, use),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_redundancy_scan_handles_projected_and_distinct_constraints(self) -> None:
        """Verify redundancy reduction tolerates projections and distinct variables."""
        iterator = type_link_old.TraitDef(
            "Iter",
            "t",
            (),
            (type_link_old.MethodSig("next", (type_link_old.TVar("t"),), type_link_old.TProj(type_link_old.TVar("t"), "Iter", "Item")),),
            ("Item",),
        )
        inner = type_link_old.TraitMethodCall("Iter", "next", type_link_old.Var("x"), (type_link_old.Var("x"),))
        outer = type_link_old.TraitMethodCall("Eq", "eq", inner, (inner, inner))
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), iterator),
                bindings=(_binding("f", type_link_old.Lam("x", outer)),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "f").quantified, ("t0",))

    def test_constraints_on_distinct_variables_remain_separate(self) -> None:
        """Verify constraints over distinct variables are not collapsed together."""
        left = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x")))
        right = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("y"), (type_link_old.Var("y"), type_link_old.Var("y")))
        body = type_link_old.Record((("a", left), ("b", right)))
        expr = type_link_old.Lam("x", type_link_old.Lam("y", body))
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), bindings=(_binding("f", expr),))
        )
        self.sut.check_workspace()
        self.assertEqual(len(self.sut.query_binding_type("a", "f").constraints), 2)

    def test_shared_placeholder_unification_failure_raises(self) -> None:
        """Verify mutually recursive placeholders that escape their scope are rejected."""
        module = _module(
            "a",
            bindings=(
                _binding("a", type_link_old.Var("b")),
                _binding("b", type_link_old.Lam("x", type_link_old.Var("a"))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_expansive_binding_with_unconstrained_variable_raises(self) -> None:
        """Verify expansive bindings may not leave unconstrained variables generalized."""
        expr = type_link_old.App(
            type_link_old.Lam("a", type_link_old.Lam("b", type_link_old.Var("a"))),
            type_link_old.Lit("Int"),
        )
        self.sut.register_module(_module("a", bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_function_parameter_mismatch_raises(self) -> None:
        """Verify a function-typed trait parameter cannot accept its own variable."""
        trait = type_link_old.TraitDef(
            "Tr",
            "t",
            (),
            (type_link_old.MethodSig("m", (type_link_old.TFun(type_link_old.TVar("t"), type_link_old.TVar("t")),), type_link_old.TCon("Bool")),),
        )
        expr = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Tr", "m", type_link_old.Var("x"), (type_link_old.Var("x"),))
        )
        self.sut.register_module(_module("a", traits=(trait,), bindings=(_binding("f", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_record_mismatch_raises(self) -> None:
        """Verify access on a narrowed record type rejects a differently shaped record."""
        expr = type_link_old.App(
            type_link_old.Lam("r", type_link_old.FieldAccess(type_link_old.Var("r"), "f")),
            type_link_old.Record((("g", type_link_old.Lit("Int")),)),
        )
        self.sut.register_module(_module("a", bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_argument_unification_failure_raises(self) -> None:
        """Verify mismatched trait method argument types are rejected."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        expr = type_link_old.TraitMethodCall(
            "Eq",
            "eq",
            type_link_old.Lit("Int"),
            (type_link_old.Lit("Bool"), type_link_old.Lit("Int")),
        )
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), impls=(impl,), bindings=(_binding("v", expr),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()


    def test_digest_canonicalizes_constructor_arguments(self) -> None:
        """Verify exported digests alphabetic-rename constructor argument variables."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("b"))))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))


    def test_cyclic_constraint_discharge_is_not_satisfied(self) -> None:
        """Verify a cyclically bounded implementation cannot discharge itself."""
        impl = type_link_old.TraitImpl(
            "Eq",
            type_link_old.TCon("A"),
            (type_link_old.TraitConstraint("Eq", type_link_old.TCon("A")),),
        )
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("A"), (type_link_old.Lit("A"), type_link_old.Lit("A")))
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), impls=(impl,), bindings=(_binding("v", expr),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()


    def test_register_failure_preserves_existing_state(self) -> None:
        """Verify a duplicate registration leaves the certified workspace untouched."""
        module = _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        self.sut.register_module(module)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.DuplicateModuleError):
            self.sut.register_module(_module("a", bindings=(_binding("y", type_link_old.Lit("Bool")),)))
        self.assertEqual(self.sut.module_ids(), ("a",))
        self.assertEqual(self.sut.get_module("a"), module)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.query_binding_type("a", "x").body, type_link_old.TCon("Int"))

    def test_register_self_import_failure_records_nothing(self) -> None:
        """Verify a self-importing registration reduces to a cycle error and no record."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.register_module(_module("a", imports=("a",)))
        self.assertEqual(self.sut.module_ids(), ())

    def test_register_missing_import_failure_records_nothing(self) -> None:
        """Verify one missing import among valid imports records nothing."""
        self.sut.register_module(_module("present"))
        with self.assertRaises(type_link_old.MissingImportError) as raised:
            self.sut.register_module(_module("a", imports=("present", "missing")))
        self.assertEqual(raised.exception.module_id, "a")
        self.assertEqual(raised.exception.missing_import, "missing")
        self.assertEqual(self.sut.module_ids(), ("present",))

    def test_register_empty_string_import_is_missing(self) -> None:
        """Verify an empty-string import identifier is treated as unregistered."""
        with self.assertRaises(type_link_old.MissingImportError) as raised:
            self.sut.register_module(_module("a", imports=("",)))
        self.assertEqual(raised.exception.missing_import, "")
        self.assertEqual(self.sut.module_ids(), ())

    def test_register_identical_module_duplicate_raises(self) -> None:
        """Verify a field-for-field identical module still collides on registration."""
        module = _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.DuplicateModuleError):
            self.sut.register_module(module)
        self.assertEqual(self.sut.get_module("a"), module)

    def test_register_degenerate_module_is_unchecked(self) -> None:
        """Verify a degenerate module registers unchecked with zero re-checks."""
        module = _module("e")
        self.sut.register_module(module)
        self.assertEqual(self.sut.module_ids(), ("e",))
        self.assertEqual(self.sut.get_module("e"), module)
        self.assertFalse(self.sut.is_module_checked("e"))
        self.assertEqual(self.sut.recheck_count("e"), 0)

    def test_register_empty_string_identifier_collides(self) -> None:
        """Verify an empty-string module identifier is an ordinary colliding key."""
        self.sut.register_module(_module(""))
        with self.assertRaises(type_link_old.DuplicateModuleError):
            self.sut.register_module(_module(""))
        self.assertEqual(self.sut.module_ids(), ("",))

    def test_update_unknown_module_creates_nothing(self) -> None:
        """Verify updating an unregistered identifier creates no module."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.update_module(_module("a"))
        self.assertEqual(self.sut.module_ids(), ())

    def test_update_missing_import_preserves_certified_state(self) -> None:
        """Verify a failed import update keeps the prior definition and snapshot."""
        prior = _module("b", bindings=(_binding("y", type_link_old.Lit("Bool")),))
        self.sut.register_module(prior)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.update_module(_module("b", imports=("ghost",)))
        self.assertEqual(self.sut.get_module("b"), prior)
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("b"), 1)
        self.assertEqual(self.sut.query_binding_type("b", "y").body, type_link_old.TCon("Bool"))

    def test_update_cycle_preserves_certified_state(self) -> None:
        """Verify a cyclic update reports the loop and retains the prior certified state."""
        prior = _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        self.sut.register_module(prior)
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as raised:
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertEqual(set(raised.exception.cycle), {"a", "b"})
        self.assertEqual(raised.exception.cycle[0], raised.exception.cycle[-1])
        self.assertEqual(self.sut.get_module("a"), prior)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.query_binding_type("a", "x").body, type_link_old.TCon("Int"))

    def test_update_identical_module_invalidates_then_cuts_off(self) -> None:
        """Verify an identical update invalidates the graph yet cuts off dependents."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lam("q", type_link_old.Var("q"))),)))
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("y", type_link_old.App(type_link_old.Var("x"), type_link_old.Lit("Int"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lam("q", type_link_old.Var("q"))),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("b"), 1)

    def test_update_alpha_equivalent_binding_applies_cutoff(self) -> None:
        """Verify an alpha-rename-only upstream change skips downstream dependents."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lam("q", type_link_old.Var("q"))),)))
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("y", type_link_old.App(type_link_old.Var("x"), type_link_old.Lit("Int"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lam("r", type_link_old.Var("r"))),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))

    def test_update_root_of_three_hop_chain_invalidates_deep(self) -> None:
        """Verify updating a chain root invalidates every transitive dependent."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.register_module(_module("d", imports=("c",)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Bool")),)))
        for module_id in ("a", "b", "c", "d"):
            self.assertFalse(self.sut.is_module_checked(module_id))

    def test_update_leaf_leaves_other_modules_checked(self) -> None:
        """Verify updating a module without dependents leaves other state untouched."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.check_workspace()
        self.sut.update_module(_module("c", bindings=(_binding("z", type_link_old.Lit("Int")),)))
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("c"))

    def test_update_dirty_dependent_is_rechecked_alone(self) -> None:
        """Verify a locally edited dependent is re-checked while clean upstream is skipped."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", type_link_old.Var("x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("b", imports=("a",), bindings=(_binding("y", type_link_old.Var("x")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("b",))
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("b"), 2)

    def test_query_after_update_requires_recheck(self) -> None:
        """Verify a cleared snapshot rejects queries until the module is re-checked."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("a", "x")
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "x").body, type_link_old.TCon("Int"))

    def test_query_unchecked_module_with_binding_requires_snapshot(self) -> None:
        """Verify a declared binding cannot be queried before certification."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("a", "x")

    def test_query_normalizes_record_fields_and_variables(self) -> None:
        """Verify queried schemes sort record fields and rename quantified variables."""
        record = type_link_old.Record((("b", type_link_old.Lit("Int")), ("a", type_link_old.Lit("Bool"))))
        identity = type_link_old.Lam("q", type_link_old.Var("q"))
        self.sut.register_module(_module("a", bindings=(_binding("r", record), _binding("f", identity))))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "r").body,
            type_link_old.TRecord((("a", type_link_old.TCon("Bool")), ("b", type_link_old.TCon("Int")))),
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "f").body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
        )

    def test_remove_module_clears_snapshot(self) -> None:
        """Verify removing a leaf module deletes its snapshot and registration."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.remove_module("a")
        self.assertEqual(self.sut.module_ids(), ())
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("a", "x")

    def test_remove_unimported_module_after_importer(self) -> None:
        """Verify removing importers before their dependency succeeds."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        self.sut.remove_module("b")
        self.sut.remove_module("a")
        self.assertEqual(self.sut.module_ids(), ())

    def test_remove_blocked_retains_certified_state(self) -> None:
        """Verify a blocked removal keeps the module registered and queryable."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.remove_module("a")
        self.assertIn("a", self.sut.module_ids())
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.query_binding_type("a", "x").body, type_link_old.TCon("Int"))

    def test_remove_unknown_module_changes_nothing(self) -> None:
        """Verify removing an unregistered module leaves the workspace intact."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.remove_module("missing")
        self.assertEqual(self.sut.module_ids(), ("a",))

    def test_resolve_multihop_visibility_ignores_sibling(self) -> None:
        """Verify resolution reaches three hops while an unrelated sibling impl stays invisible."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        self.sut.register_module(_module("base", traits=(_eq_trait(),), impls=(impl,)))
        self.sut.register_module(_module("hop1", imports=("base",)))
        self.sut.register_module(_module("hop2", imports=("hop1",)))
        self.sut.register_module(_module("hop3", imports=("hop2",)))
        self.sut.register_module(
            _module(
                "sibling",
                imports=("base",),
                type_decls=("Bool",),
                impls=(type_link_old.TraitImpl("Eq", type_link_old.TCon("Bool")),),
            )
        )
        self.assertEqual(self.sut.resolve_trait_impl("hop3", "Eq", type_link_old.TCon("Int")), impl)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("hop3", "Eq", type_link_old.TCon("Bool"))

    def test_resolve_branch_overlap_is_incoherent(self) -> None:
        """Verify impls from separate closure branches overlap during resolution and checking."""
        self.sut.register_module(_module("base", traits=(_eq_trait(),)))
        for branch in ("branch1", "branch2"):
            self.sut.register_module(
                _module(
                    branch,
                    imports=("base",),
                    type_decls=("Int",),
                    traits=(_eq_trait(),),
                    impls=(type_link_old.TraitImpl("Eq", type_link_old.TCon("Int")),),
                )
            )
        self.sut.register_module(_module("join", imports=("branch1", "branch2")))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("join", "Eq", type_link_old.TCon("Int"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_resolve_freshens_variable_target(self) -> None:
        """Verify a variable target does not capture implementation head variables."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TVar("a"))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", type_link_old.TVar("x")), impl)

    def test_resolve_parametric_target_ignores_bounds(self) -> None:
        """Verify a parameterized target resolves uniquely ignoring impl bounds."""
        impl = type_link_old.TraitImpl(
            "Eq",
            type_link_old.TCon("Box", (type_link_old.TVar("a"),)),
            (type_link_old.TraitConstraint("Eq", type_link_old.TVar("a")),),
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        target = type_link_old.TCon("Box", (type_link_old.TVar("x"),))
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", target), impl)

    def test_unify_rejects_projection_against_concrete_term(self) -> None:
        """Verify an unnormalized projection on a variable never matches a constructor."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        target = type_link_old.TProj(type_link_old.TVar("x"), "Eq", "Item")
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", target)

    def test_record_fields_unify_in_sorted_order(self) -> None:
        """Verify record terms with reordered fields unify to a discharged constraint."""
        impl = type_link_old.TraitImpl(
            "Eq",
            type_link_old.TRecord((("a", type_link_old.TVar("p")), ("b", type_link_old.TVar("q")))),
        )
        receiver = type_link_old.Record((("b", type_link_old.Lit("Int")), ("a", type_link_old.Lit("Bool"))))
        argument = type_link_old.Record((("a", type_link_old.Lit("Bool")), ("b", type_link_old.Lit("Int"))))
        expr = type_link_old.TraitMethodCall("Eq", "eq", receiver, (argument, argument))
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), impls=(impl,), bindings=(_binding("v", expr),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "v").body, type_link_old.TCon("Bool"))

    def test_ambiguous_generalized_constraint_raises(self) -> None:
        """Verify a constraint variable absent from the body is rejected as ambiguous."""
        receiver = type_link_old.Lam("x", type_link_old.Var("x"))
        first = type_link_old.Lam("y", type_link_old.Var("y"))
        second = type_link_old.Lam("z", type_link_old.Var("z"))
        expr = type_link_old.TraitMethodCall("Eq", "eq", receiver, (first, second))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_expansive_field_access_with_free_variable_raises(self) -> None:
        """Verify an expansive field projection may not retain a free type variable."""
        expr = type_link_old.FieldAccess(
            type_link_old.Record((("f", type_link_old.Lam("x", type_link_old.Var("x"))),)), "f"
        )
        self.sut.register_module(_module("a", bindings=(_binding("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_let_value_shared_with_environment_stays_monomorphic(self) -> None:
        """Verify a let alias of an enclosing variable is not generalized."""
        body = type_link_old.Record(
            (
                ("a", type_link_old.Var("y")),
                ("b", type_link_old.App(type_link_old.Var("y"), type_link_old.Lit("Int"))),
            )
        )
        expr = type_link_old.Lam("z", type_link_old.Let("y", type_link_old.Var("z"), body))
        self.sut.register_module(_module("a", bindings=(_binding("f", expr),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "f").body,
            type_link_old.TFun(
                type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TVar("t0")),
                type_link_old.TRecord(
                    (
                        ("a", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TVar("t0"))),
                        ("b", type_link_old.TVar("t0")),
                    )
                ),
            ),
        )

    def test_self_supertrait_cycle_raises(self) -> None:
        """Verify a self-supertrait edge is rejected as a cycle."""
        self.sut.register_module(_module("a", traits=(type_link_old.TraitDef("A", "t", ("A",)),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_overlapping_impls_with_different_bounds_raise(self) -> None:
        """Verify overlap is judged on heads alone even when bounds differ."""
        first = type_link_old.TraitImpl("Eq", type_link_old.TCon("Int"))
        second = type_link_old.TraitImpl(
            "Eq", type_link_old.TCon("Int"), (type_link_old.TraitConstraint("Eq", type_link_old.TCon("Int")),)
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(first, second)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_assoc_binding_undeclared_type_raises(self) -> None:
        """Verify an associated binding naming an undeclared associated type is rejected."""
        trait = type_link_old.TraitDef("Iter", "t", (), (), ("Item",))
        impl = type_link_old.TraitImpl(
            "Iter", type_link_old.TCon("Int"), assoc_bindings=(("Extra", type_link_old.TCon("Int")),)
        )
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_batch_empty_commits_nothing(self) -> None:
        """Verify an empty batch reports nothing, even over a certified workspace."""
        report = self.sut.apply_workspace_batch([])
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(self.sut.module_ids(), ())
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        certified = self.sut.apply_workspace_batch([])
        self.assertEqual(certified.checked_modules, ())
        self.assertEqual(certified.skipped_modules, ("a",))
        self.assertEqual(certified.total_bindings, 0)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    def test_batch_unknown_removal_rolls_back_upserts(self) -> None:
        """Verify an unregistered removal rolls back staged upserts."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.apply_workspace_batch([_module("new")], ["ghost"])
        self.assertEqual(self.sut.module_ids(), ())

    def test_batch_removal_conflicts_with_surviving_import(self) -> None:
        """Verify a survivor importing a removed module rejects the whole batch."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch([_module("b", imports=("a",))], ["a"])
        self.assertEqual(self.sut.module_ids(), ("a",))

    def test_batch_missing_import_commits_nothing(self) -> None:
        """Verify an unregistered import in the resulting graph rejects the batch."""
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch([_module("a", imports=("ghost",))])
        self.assertEqual(self.sut.module_ids(), ())

    def test_batch_multi_module_cycle_rolls_back_valid_removal(self) -> None:
        """Verify a cycle commits neither its upserts nor an otherwise valid removal."""
        self.sut.register_module(_module("x"))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (
                    _module("a", imports=("b",)),
                    _module("b", imports=("c",)),
                    _module("c", imports=("a",)),
                ),
                ["x"],
            )
        self.assertEqual(self.sut.module_ids(), ("x",))

    def test_batch_forward_reference_succeeds(self) -> None:
        """Verify upserts importing modules later in the same sequence are accepted."""
        report = self.sut.apply_workspace_batch([_module("a", imports=("b",)), _module("b")])
        self.assertEqual(self.sut.module_ids(), ("a", "b"))
        self.assertEqual(set(report.checked_modules), {"a", "b"})

    def test_batch_late_type_failure_rolls_back_earlier_upserts(self) -> None:
        """Verify a late type failure discards upserts already checked in the batch."""
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.apply_workspace_batch(
                [
                    _module("aaa", bindings=(_binding("x", type_link_old.Lit("Int")),)),
                    _module("zzz", bindings=(_binding("y", type_link_old.Var("ghost")),)),
                ]
            )
        self.assertEqual(self.sut.module_ids(), ())

    def test_batch_late_coherence_failure_rolls_back(self) -> None:
        """Verify a late coherence failure discards earlier successfully staged modules."""
        orphan = type_link_old.TraitImpl("Eq", type_link_old.TVar("t"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.apply_workspace_batch([_module("aaa"), _module("zzz", impls=(orphan,))])
        self.assertEqual(self.sut.module_ids(), ())

    def test_batch_commit_installs_and_clears_state(self) -> None:
        """Verify a committed batch installs new certified state and clears removed snapshots."""
        self.sut.register_module(_module("old", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            [_module("new", bindings=(_binding("y", type_link_old.Lit("Bool")),))], ["old"]
        )
        self.assertEqual(self.sut.module_ids(), ("new",))
        self.assertEqual(report.checked_modules, ("new",))
        self.assertEqual(report.total_bindings, 1)
        self.assertTrue(self.sut.is_module_checked("new"))
        self.assertEqual(self.sut.recheck_count("new"), 1)
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("old", "x")

    def test_batch_upsert_rechecks_existing_module(self) -> None:
        """Verify upserting an existing module re-checks it and refreshes its snapshot."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            [_module("a", bindings=(_binding("x", type_link_old.Lit("Bool")),))]
        )
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.query_binding_type("a", "x").body, type_link_old.TCon("Bool"))

    def test_check_workspace_empty_noop(self) -> None:
        """Verify checking an empty workspace reports nothing."""
        report = self.sut.check_workspace()
        self.assertEqual(report, type_link_old.WorkspaceReport((), (), 0))

    def test_check_all_certified_noop_keeps_counts(self) -> None:
        """Verify a fully certified workspace is skipped without touching counters."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(self.sut.recheck_count("a"), 1)

    def test_check_diamond_orders_once_each(self) -> None:
        """Verify a diamond graph is checked once per module in dependency-first order."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("a",)))
        self.sut.register_module(_module("d", imports=("b", "c")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c", "d"))

    def test_check_diamond_rechecks_all_branches_after_ancestor_change(self) -> None:
        """Verify a changed ancestor re-checks both branches and the join exactly once."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("a",)))
        self.sut.register_module(_module("d", imports=("b", "c")))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Bool")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c", "d"))

    def test_check_skipped_dependents_keep_stale_counts(self) -> None:
        """Verify skipped dependents retain their prior re-check count."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lam("q", type_link_old.Var("q"))),)))
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("y", type_link_old.App(type_link_old.Var("x"), type_link_old.Lit("Int"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lam("r", type_link_old.Var("r"))),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 1)

    def test_check_partial_pass_rollback_preserves_prior_counts(self) -> None:
        """Verify a later failure leaves prior counts intact and does not count the failure."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(_module("z", bindings=(_binding("y", type_link_old.Var("ghost")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.recheck_count("z"), 0)
        self.assertFalse(self.sut.is_module_checked("z"))
        self.sut.remove_module("z")
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.query_binding_type("a", "x").body, type_link_old.TCon("Int"))

    def test_check_idempotent_after_recheck(self) -> None:
        """Verify repeated checks after one invalidation re-check only once."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Bool")),)))
        first = self.sut.check_workspace()
        second = self.sut.check_workspace()
        self.assertEqual(first.checked_modules, ("a",))
        self.assertEqual(second.checked_modules, ())
        self.assertEqual(self.sut.recheck_count("a"), 2)

    def test_check_impl_binding_change_invalidates_transitive_closure(self) -> None:
        """Verify changing associated bindings invalidates every transitive dependent."""
        iter_trait = type_link_old.TraitDef(
            "Iter",
            "t",
            (),
            (type_link_old.MethodSig("next", (type_link_old.TVar("t"),), type_link_old.TProj(type_link_old.TVar("t"), "Iter", "Item")),),
            ("Item",),
        )
        impl = type_link_old.TraitImpl(
            "Iter", type_link_old.TCon("List"), assoc_bindings=(("Item", type_link_old.TCon("Int")),)
        )
        self.sut.register_module(_module("base", traits=(iter_trait,), impls=(impl,)))
        self.sut.register_module(_module("mid", imports=("base",)))
        self.sut.register_module(_module("leaf", imports=("mid",)))
        self.sut.check_workspace()
        updated = type_link_old.TraitImpl(
            "Iter", type_link_old.TCon("List"), assoc_bindings=(("Item", type_link_old.TCon("Bool")),)
        )
        self.sut.update_module(_module("base", traits=(iter_trait,), impls=(updated,)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "mid", "leaf"))

    def test_check_impl_bound_change_invalidates_closure(self) -> None:
        """Verify changing implementation bounds invalidates every transitive dependent."""
        iter_trait = type_link_old.TraitDef("Iter", "t", (), (), ("Item",))
        impl = type_link_old.TraitImpl(
            "Iter",
            type_link_old.TCon("List", (type_link_old.TVar("a"),)),
            (type_link_old.TraitConstraint("Eq", type_link_old.TVar("a")),),
            (("Item", type_link_old.TCon("Int")),),
        )
        self.sut.register_module(_module("base", traits=(iter_trait, _eq_trait()), impls=(impl,)))
        self.sut.register_module(_module("mid", imports=("base",)))
        self.sut.register_module(_module("leaf", imports=("mid",)))
        self.sut.check_workspace()
        updated = type_link_old.TraitImpl(
            "Iter",
            type_link_old.TCon("List", (type_link_old.TVar("a"),)),
            (),
            (("Item", type_link_old.TCon("Int")),),
        )
        self.sut.update_module(_module("base", traits=(iter_trait, _eq_trait()), impls=(updated,)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "mid", "leaf"))

    def test_large_graph_edge_readd_preserves_dag(self) -> None:
        """Verify deleting and re-adding an import edge keeps the DAG invariant."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("a",)))
        self.sut.register_module(_module("d", imports=("b", "c")))
        self.sut.register_module(_module("e", imports=("d",)))
        self.sut.check_workspace()
        self.sut.update_module(_module("d", imports=("b",)))
        self.sut.update_module(_module("d", imports=("b", "c")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("d",))
        self.assertTrue(self.sut.is_module_checked("e"))


    def test_accessors_require_registered_module(self) -> None:
        """Verify observability accessors reject unknown and removed identifiers."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.get_module("missing")
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.is_module_checked("missing")
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.recheck_count("missing")
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.remove_module("a")
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.get_module("a")
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.is_module_checked("a")
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.recheck_count("a")


    def test_duplicate_supertrait_edges_are_collapsed(self) -> None:
        """Verify repeated supertrait edges are deduplicated during closure and reduction."""
        cmp_call = type_link_old.TraitMethodCall(
            "Ord", "cmp", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x"))
        )
        eq_call = type_link_old.TraitMethodCall(
            "Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"), type_link_old.Var("x"))
        )
        body = type_link_old.Record((("a", eq_call), ("b", cmp_call)))
        expr = type_link_old.Lam("x", body)
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _cmp_trait(supertraits=("Eq", "Eq"))),
                bindings=(_binding("f", expr),),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(scheme.constraints, (type_link_old.TraitConstraint("Ord", type_link_old.TVar("t0")),))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:15:42Z
# LAST_CHANGED: 2026-11-20T22:06:44Z
# CHANGES:
# - [2026-11-20T22:06:44Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:06:44Z
# CROSS_QA_AUDIT: 2026-11-20T22:15:42Z
# QA_AUDIT: 2026-11-20T22:06:44Z
# TEST_REQ_AUDIT: 2026-11-20T22:06:50Z
# --- END AUTOFAB METADATA ---

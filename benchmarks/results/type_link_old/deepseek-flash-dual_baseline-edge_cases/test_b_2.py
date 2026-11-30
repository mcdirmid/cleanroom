"""Unit tests for the incremental Hindley-Milner type linker implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from type_link_old.lib_b import type_link_old
from type_link_old.lib_b import type_link_old_impl


def make_module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[type_link_old.TraitDef, ...] = (),
    impls: tuple[type_link_old.TraitImpl, ...] = (),
    bindings: tuple[type_link_old.BindingDef, ...] = (),
) -> type_link_old.ModuleDef:
    """Build a module definition with explicit defaults."""
    return type_link_old.ModuleDef(
        module_id=module_id,
        imports=imports,
        type_decls=type_decls,
        traits=traits,
        impls=impls,
        bindings=bindings,
    )


def make_binding(
    name: str, expr: type_link_old.Expr
) -> type_link_old.BindingDef:
    """Build a top-level binding definition."""
    return type_link_old.BindingDef(name=name, expr=expr)


def make_trait(
    name: str,
    type_param: str = "Self",
    supertraits: tuple[str, ...] = (),
    methods: tuple[type_link_old.MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
) -> type_link_old.TraitDef:
    """Build a trait declaration."""
    return type_link_old.TraitDef(
        name=name,
        type_param=type_param,
        supertraits=supertraits,
        methods=methods,
        assoc_types=assoc_types,
    )


def make_impl(
    trait_name: str,
    head: type_link_old.TypeTerm,
    bounds: tuple[type_link_old.TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, type_link_old.TypeTerm], ...] = (),
) -> type_link_old.TraitImpl:
    """Build a trait implementation declaration."""
    return type_link_old.TraitImpl(
        trait_name=trait_name,
        head=head,
        bounds=bounds,
        assoc_bindings=assoc_bindings,
    )


class TypeLinkerImplTest(LifecycleTestCase):
    """Verify registration, linking, coherence, inference, and incremental behavior."""

    target = type_link_old_impl.TypeLinkerImpl

    def test_register_module_records_unchecked_state(self) -> None:
        """Verify registration records a module unchecked with a zero re-check count."""
        module = make_module("a")
        self.sut.register_module(module)
        self.assertEqual(self.sut.module_ids(), ("a",))  # [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_empty_module]
        self.assertFalse(self.sut.is_module_checked("a"))  # [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_initial_state]
        self.assertEqual(self.sut.recheck_count("a"), 0)  # [slug:type_link_old_impl.register.init_state]
        self.assertEqual(self.sut.get_module("a"), module)

    def test_register_duplicate_module_rejected(self) -> None:
        """Verify registering a duplicate module identifier fails."""
        self.sut.register_module(make_module("a"))
        with self.assertRaises(type_link_old.DuplicateModuleError):  # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate_module]
            self.sut.register_module(make_module("a"))

    def test_register_self_import_rejected(self) -> None:
        """Verify self-import precedence leaves the prior workspace unchanged."""
        self.sut.register_module(make_module("a"))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_import]
            self.sut.register_module(make_module("b", imports=("b", "missing")))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:edge.type_link_old.register_self_import]
            self.sut.register_module(make_module("a", imports=("a",)))
        self.assertEqual(self.sut.module_ids(), ("a",))  # [slug:edge.type_link_old.register_self_import]
        self.assertFalse(self.sut.is_module_checked("b"))
    def test_register_missing_import_rejected(self) -> None:
        """Verify registering a module with an unregistered import fails."""
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_missing_import]
            self.sut.register_module(make_module("a", imports=("b",)))

    def test_update_unknown_module_rejected(self) -> None:
        """Verify updating an unregistered module fails."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_module]
            self.sut.update_module(make_module("a"))

    def test_update_missing_import_rejected(self) -> None:
        """Verify a failed import update preserves the certified module state."""
        module = make_module(
            "a", bindings=(make_binding("x", type_link_old.Lit("Int")),)
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("a", "x")
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import]
            self.sut.update_module(
                make_module(
                    "a",
                    imports=("b",),
                    bindings=(make_binding("x", type_link_old.Lit("Int")),),
                )
            )
        self.assertEqual(self.sut.get_module("a"), module)  # [slug:edge.type_link_old_impl.update_error_preserves_state]
        self.assertTrue(self.sut.is_module_checked("a"))  # [slug:edge.type_link_old_impl.update_error_preserves_state]
        self.assertEqual(self.sut.recheck_count("a"), 1)  # [slug:edge.type_link_old_impl.update_error_preserves_state]
        self.assertEqual(self.sut.query_binding_type("a", "x"), certified)  # [slug:edge.type_link_old_impl.update_error_preserves_state]
    def test_update_cycle_rollback_preserves_definitions(self) -> None:
        """Verify an introduced cycle preserves definitions, snapshots, flags, and counts."""
        module = make_module(
            "a", bindings=(make_binding("x", type_link_old.Lit("Int")),)
        )
        self.sut.register_module(module)
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("a", "x")
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_cycle_rollback]
            self.sut.update_module(make_module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a"), module)  # [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_error_preserves_state]
        self.assertEqual(self.sut.get_module("b").imports, ("a",))  # [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.invariant_acyclic_dag]
        self.assertTrue(self.sut.is_module_checked("a"))  # [slug:edge.type_link_old_impl.update_error_preserves_state]
        self.assertTrue(self.sut.is_module_checked("b"))  # [slug:edge.type_link_old_impl.update_error_preserves_state]
        self.assertEqual(self.sut.recheck_count("a"), 1)  # [slug:edge.type_link_old_impl.update_error_preserves_state]
        self.assertEqual(self.sut.query_binding_type("a", "x"), certified)  # [slug:edge.type_link_old_impl.update_error_preserves_state]
    def test_update_invalidates_transitive_dependents(self) -> None:
        """Verify updating a module invalidates it and all modules that import it."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))
        self.sut.update_module(make_module("b", imports=("a",)))
        self.assertFalse(self.sut.is_module_checked("b"))  # [slug:type_link_old.update.ok]
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_remove_unknown_module_rejected(self) -> None:
        """Verify removing an unregistered module fails."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown_module]
            self.sut.remove_module("a")

    def test_remove_imported_module_rejected(self) -> None:
        """Verify refusing to remove an imported module preserves its certified state."""
        module = make_module(
            "a", bindings=(make_binding("x", type_link_old.Lit("Int")),)
        )
        self.sut.register_module(module)
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("a", "x")
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported_module]
            self.sut.remove_module("a")
        self.assertEqual(self.sut.get_module("a"), module)  # [slug:edge.type_link_old.remove_imported_module]
        self.assertEqual(self.sut.module_ids(), ("a", "b"))  # [slug:edge.type_link_old.remove_imported_module]
        self.assertTrue(self.sut.is_module_checked("a"))  # [slug:edge.type_link_old.remove_imported_module]
        self.assertEqual(self.sut.recheck_count("a"), 1)  # [slug:edge.type_link_old.remove_imported_module]
        self.assertEqual(self.sut.query_binding_type("a", "x"), certified)  # [slug:edge.type_link_old.remove_imported_module]
    def test_remove_module_succeeds(self) -> None:
        """Verify an unimported module can be removed from the workspace."""
        self.sut.register_module(make_module("a"))
        self.sut.remove_module("a")
        self.assertEqual(self.sut.module_ids(), ())  # [slug:type_link_old.remove.ok]

    def test_check_workspace_orders_dependencies_first(self) -> None:
        """Verify checking certifies modules in dependency-first order."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(make_module("b", imports=("a",)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_dependency_first]
        self.assertEqual(report.skipped_modules, ())  # [slug:type_link_old.check.ok]
        self.assertTrue(self.sut.is_module_checked("b"))  # [slug:type_link_old_impl.inv.acyclic_dag]

    def test_check_workspace_recheck_increments_count(self) -> None:
        """Verify a re-checked module increments its re-check counter."""
        self.sut.register_module(make_module("a"))
        self.sut.check_workspace()
        self.sut.update_module(make_module("a", type_decls=("Int",)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("a"), 2)

    def test_check_workspace_type_error(self) -> None:
        """Verify unknown bindings fail type checking."""
        self.sut.register_module(
            make_module("a", bindings=(make_binding("x", type_link_old.Var("missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.check_type_error]
            self.sut.check_workspace()

    def test_check_workspace_coherence_error(self) -> None:
        """Verify an overlapping implementation fails coherence checking."""
        trait = make_trait("t")
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(
                    make_impl("t", type_link_old.TVar("a")),
                    make_impl("t", type_link_old.TCon("Int")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old.check_coherence_error] [slug:edge.type_link_old_impl.invariant_coherence]
            self.sut.check_workspace()

    def test_check_workspace_rollback_on_error(self) -> None:
        """Verify a failed check preserves prior certified snapshots and counters."""
        self.sut.register_module(make_module("a"))
        self.sut.check_workspace()
        self.sut.register_module(
            make_module("b", bindings=(make_binding("x", type_link_old.Var("missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_midpass_rollback]
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    def test_early_cutoff_skips_stable_dependents(self) -> None:
        """Verify an alpha-equivalent upstream signature skips downstream re-checking."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding("x", type_link_old.Lam("p", type_link_old.Var("p"))),
                ),
            )
        )
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                bindings=(make_binding("y", type_link_old.Var("a.x")),),
            )
        )
        self.sut.check_workspace()
        self.sut.update_module(
            make_module(
                "a",
                bindings=(
                    make_binding("x", type_link_old.Lam("q", type_link_old.Var("q"))),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]
        self.assertIn("b", report.skipped_modules)  # [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_alpha_equivalent_cutoff]
        self.assertEqual(self.sut.recheck_count("b"), 1)  # [slug:type_link_old_impl.check.early_cutoff]

    def test_early_cutoff_rechecks_changed_dependents(self) -> None:
        """Verify a changed upstream signature forces downstream re-checking."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(make_binding("x", type_link_old.Lit("Int")),),
            )
        )
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                bindings=(make_binding("y", type_link_old.Var("a.x")),),
            )
        )
        self.sut.check_workspace()
        self.sut.update_module(
            make_module(
                "a",
                bindings=(make_binding("x", type_link_old.Lit("Bool")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(self.sut.recheck_count("b"), 2)

    def test_query_unknown_module_rejected(self) -> None:
        """Verify querying an unregistered module fails."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_unknown_module]
            self.sut.query_binding_type("a", "x")

    def test_query_unchecked_module_rejected(self) -> None:
        """Verify querying an unchecked module fails."""
        self.sut.register_module(make_module("a"))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_missing_or_unchecked]
            self.sut.query_binding_type("a", "x")

    def test_query_missing_binding_rejected(self) -> None:
        """Verify querying an absent binding fails."""
        self.sut.register_module(make_module("a"))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            self.sut.query_binding_type("a", "x")

    def test_query_returns_alpha_normalized_scheme(self) -> None:
        """Verify queries return canonical alpha-normalized principal schemes."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(make_binding("id", type_link_old.Lam("z", type_link_old.Var("z"))),),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "id")  # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_canonical]
        self.assertEqual(scheme.quantified, ("t0",))  # [slug:type_link_old.query.ok]
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
        )  # [slug:type_link_old.query.ok]

    def test_resolve_unknown_module_rejected(self) -> None:
        """Verify resolving against an unregistered module fails."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_unknown_module]
            self.sut.resolve_trait_impl("a", "t", type_link_old.TCon("Int"))

    def test_resolve_invisible_trait_rejected(self) -> None:
        """Verify resolving an invisible trait fails."""
        self.sut.register_module(make_module("a"))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("a", "t", type_link_old.TCon("Int"))

    def test_resolve_missing_impl_rejected(self) -> None:
        """Verify resolving a target with no matching implementation fails."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_zero_matches]
            self.sut.resolve_trait_impl("a", "t", type_link_old.TCon("Bool"))

    def test_resolve_unique_impl(self) -> None:
        """Verify resolving a unique visible implementation returns it."""
        impl = make_impl("t", type_link_old.TCon("Int"))
        self.sut.register_module(
            make_module("a", traits=(make_trait("t"),), impls=(impl,))
        )
        self.assertEqual(self.sut.resolve_trait_impl("a", "t", type_link_old.TCon("Int")), impl)  # [slug:type_link_old.resolve.ok]

    def test_batch_removal_unknown_rejected(self) -> None:
        """Verify batch removal of an unregistered module fails."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_error]
            self.sut.apply_workspace_batch((), ("missing",))

    def test_batch_removal_still_imported_rejected(self) -> None:
        """Verify batch removal of a still imported module fails."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(make_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch((), ("a",))

    def test_batch_missing_import_rejected(self) -> None:
        """Verify a failing import-validation stage leaves certified state unchanged."""
        keep = make_module(
            "keep", bindings=(make_binding("x", type_link_old.Lit("Int")),)
        )
        self.sut.register_module(keep)
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("keep", "x")
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import] [slug:edge.type_link_old_impl.batch_stage_atomicity]
            self.sut.apply_workspace_batch((make_module("a", imports=("b",)),))
        self.assertEqual(self.sut.module_ids(), ("keep",))  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertEqual(self.sut.get_module("keep"), keep)
        self.assertTrue(self.sut.is_module_checked("keep"))
        self.assertEqual(self.sut.recheck_count("keep"), 1)
        self.assertEqual(self.sut.query_binding_type("keep", "x"), certified)
    def test_batch_cycle_rejected(self) -> None:
        """Verify a failing cycle stage leaves certified state unchanged."""
        module = make_module(
            "a", bindings=(make_binding("x", type_link_old.Lit("Int")),)
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("a", "x")
        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as raised:  # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle] [slug:edge.type_link_old_impl.batch_stage_atomicity]
            self.sut.apply_workspace_batch(
                (make_module("a", imports=("b",)), make_module("b", imports=("a",)))
            )
        self.assertEqual(raised.exception.cycle, ("a", "b", "a"))  # [slug:edge.type_link_old.batch_cycle]
        self.assertEqual(self.sut.get_module("a"), module)  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertEqual(self.sut.module_ids(), ("a",))  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.query_binding_type("a", "x"), certified)
    def test_batch_coherence_error_rejected(self) -> None:
        """Verify a failing coherence stage leaves certified state unchanged."""
        keep = make_module(
            "keep", bindings=(make_binding("x", type_link_old.Lit("Int")),)
        )
        self.sut.register_module(keep)
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("keep", "x")
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.batch_coherence_error] [slug:edge.type_link_old_impl.batch_stage_atomicity]
            self.sut.apply_workspace_batch(
                (
                    make_module(
                        "bad",
                        traits=(make_trait("t", supertraits=("missing",)),),
                    ),
                )
            )
        self.assertEqual(self.sut.module_ids(), ("keep",))  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertEqual(self.sut.get_module("keep"), keep)
        self.assertTrue(self.sut.is_module_checked("keep"))
        self.assertEqual(self.sut.recheck_count("keep"), 1)
        self.assertEqual(self.sut.query_binding_type("keep", "x"), certified)
    def test_batch_type_error_rejected(self) -> None:
        """Verify a failing inference stage leaves certified state unchanged."""
        keep = make_module(
            "keep", bindings=(make_binding("x", type_link_old.Lit("Int")),)
        )
        self.sut.register_module(keep)
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("keep", "x")
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_type_error] [slug:edge.type_link_old_impl.batch_stage_atomicity]
            self.sut.apply_workspace_batch(
                (
                    make_module(
                        "bad",
                        bindings=(make_binding("x", type_link_old.Var("nope")),),
                    ),
                )
            )
        self.assertEqual(self.sut.module_ids(), ("keep",))  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertEqual(self.sut.get_module("keep"), keep)
        self.assertTrue(self.sut.is_module_checked("keep"))
        self.assertEqual(self.sut.recheck_count("keep"), 1)
        self.assertEqual(self.sut.query_binding_type("keep", "x"), certified)
    def test_batch_commits_and_reports(self) -> None:
        """Verify a successful batch commits upserts and removals atomically."""
        self.sut.register_module(make_module("old"))
        report = self.sut.apply_workspace_batch(
            (
                make_module(
                    "a",
                    bindings=(make_binding("x", type_link_old.Lit("Int")),),
                ),
                make_module("b", imports=("a",)),
            ),
            ("old",),
        )
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:type_link_old.batch.commit_ok]
        self.assertNotIn("old", self.sut.module_ids())  # [slug:type_link_old.batch.commit_ok]

    def test_batch_staged_atomicity_preserves_state(self) -> None:
        """Verify a failing removal stage leaves certified state unchanged."""
        keep = make_module(
            "keep", bindings=(make_binding("x", type_link_old.Lit("Int")),)
        )
        self.sut.register_module(keep)
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("keep", "x")
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_atomic_rollback] [slug:edge.type_link_old_impl.batch_stage_atomicity]
            self.sut.apply_workspace_batch((make_module("new"),), ("missing",))
        self.assertEqual(self.sut.module_ids(), ("keep",))  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertEqual(self.sut.get_module("keep"), keep)  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertTrue(self.sut.is_module_checked("keep"))  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertEqual(self.sut.recheck_count("keep"), 1)  # [slug:edge.type_link_old_impl.batch_stage_atomicity]
        self.assertEqual(self.sut.query_binding_type("keep", "x"), certified)
    def test_trait_duplicate_method_rejected(self) -> None:
        """Verify a trait declaring duplicate method names fails coherence."""
        method = type_link_old.MethodSig("m", (), type_link_old.TCon("Int"))
        self.sut.register_module(
            make_module("a", traits=(make_trait("t", methods=(method, method)),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.trait_supertrait_cycle]
            self.sut.check_workspace()

    def test_trait_duplicate_associated_type_rejected(self) -> None:
        """Verify a trait declaring duplicate associated types fails coherence."""
        self.sut.register_module(
            make_module("a", traits=(make_trait("t", assoc_types=("out", "out")),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_supertrait_cycle_rejected(self) -> None:
        """Verify a supertrait cycle fails coherence."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(
                    make_trait("x", supertraits=("y",)),
                    make_trait("y", supertraits=("x",)),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.trait_supertrait_cycle]
            self.sut.check_workspace()

    def test_unknown_supertrait_rejected(self) -> None:
        """Verify an invisible supertrait fails coherence."""
        self.sut.register_module(
            make_module("a", traits=(make_trait("x", supertraits=("missing",)),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_duplicate_method_record_rejected(self) -> None:
        """Verify a duplicate record field inside a method signature fails coherence."""
        method = type_link_old.MethodSig(
            "m",
            (),
            type_link_old.TRecord((("f", type_link_old.TCon("Int")), ("f", type_link_old.TCon("Int")))),
        )
        self.sut.register_module(
            make_module("a", traits=(make_trait("t", methods=(method,)),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_duplicate_impl_head_record_rejected(self) -> None:
        """Verify a duplicate record field inside an implementation head fails coherence."""
        self.sut.register_module(
            make_module(
                "a",
                type_decls=("local",),
                traits=(make_trait("t"),),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TRecord(
                            (("f", type_link_old.TCon("Int")), ("f", type_link_old.TCon("Int")))
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_duplicate_bound_record_rejected(self) -> None:
        """Verify a duplicate record field inside a bound fails coherence."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"), make_trait("u")),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TVar("h"),
                        bounds=(
                            type_link_old.TraitConstraint(
                                "u",
                                type_link_old.TRecord(
                                    (
                                        ("f", type_link_old.TCon("Int")),
                                        ("f", type_link_old.TCon("Int")),
                                    )
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_duplicate_associated_binding_rejected(self) -> None:
        """Verify binding an associated type twice fails coherence."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t", assoc_types=("out",)),),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(
                            ("out", type_link_old.TCon("Int")),
                            ("out", type_link_old.TCon("Int")),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.assoc_binding_mismatch]
            self.sut.check_workspace()

    def test_associated_binding_mismatch_rejected(self) -> None:
        """Verify incomplete associated type bindings fail coherence."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t", assoc_types=("out",)),),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.assoc_binding_mismatch]
            self.sut.check_workspace()

    def test_bound_trait_not_visible_rejected(self) -> None:
        """Verify a bound naming an invisible trait fails coherence."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("local", (type_link_old.TVar("h"),)),
                        bounds=(type_link_old.TraitConstraint("missing", type_link_old.TVar("h")),),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_bound_variable_absent_from_head_rejected(self) -> None:
        """Verify a bound variable absent from the implementation head fails coherence."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"), make_trait("u")),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("u", type_link_old.TVar("h")),),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_orphan_impl_rejected(self) -> None:
        """Verify an implementation with a foreign trait and foreign head fails coherence."""
        self.sut.register_module(make_module("a", traits=(make_trait("t"),)))
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                impls=(make_impl("t", type_link_old.TCon("Foreign")),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.orphan_rule_boundary]
            self.sut.check_workspace()

    def test_supertrait_entailment_succeeds(self) -> None:
        """Verify a matching entailed supertrait implementation is accepted."""
        eq = make_trait("eq")
        ord_trait = make_trait("ord", supertraits=("eq",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, ord_trait),
                impls=(
                    make_impl("eq", type_link_old.TCon("Int")),
                    make_impl("ord", type_link_old.TCon("Int")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_supertrait_entailment_missing_rejected(self) -> None:
        """Verify a supertrait without a matching implementation fails coherence."""
        eq = make_trait("eq")
        ord_trait = make_trait("ord", supertraits=("eq",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, ord_trait),
                impls=(make_impl("ord", type_link_old.TCon("Int")),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.supertrait_entailment_gap]
            self.sut.check_workspace()

    def test_supertrait_entailment_discharges_bounds(self) -> None:
        """Verify supertrait bounds are discharged by declared bounds and impls."""
        eq = make_trait("eq")
        show = make_trait("show")
        ord_trait = make_trait("ord", supertraits=("eq",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, show, ord_trait),
                impls=(
                    make_impl(
                        "eq",
                        type_link_old.TVar("a"),
                        bounds=(type_link_old.TraitConstraint("show", type_link_old.TVar("a")),),
                    ),
                    make_impl("show", type_link_old.TCon("Int")),
                    make_impl(
                        "ord",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("show", type_link_old.TCon("Int")),),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_concrete_constraint_discharged(self) -> None:
        """Verify a concrete trait method call discharges its constraint."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (), type_link_old.TProj(type_link_old.TVar("Self"), "t", "out")),
            ),
            assoc_types=("out",),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(("out", type_link_old.TCon("String")),),
                    ),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "x").body, type_link_old.TCon("String")
        )

    def test_concrete_constraint_without_impl_rejected(self) -> None:
        """Verify a concrete constraint with no implementation fails coherence."""
        trait = make_trait(
            "t",
            methods=(type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("String")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_associated_projection_on_variable_is_preserved(self) -> None:
        """Verify an associated projection on a generalized variable remains qualified."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (), type_link_old.TProj(type_link_old.TVar("Self"), "t", "out")),
            ),
            assoc_types=("out",),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "receiver",
                            type_link_old.TraitMethodCall(
                                "t", "m", type_link_old.Var("receiver")
                            ),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertIsInstance(scheme.body, type_link_old.TFun)

    def test_qualified_import_binding_resolves(self) -> None:
        """Verify module-qualified references resolve against direct imports."""
        self.sut.register_module(
            make_module("a", bindings=(make_binding("x", type_link_old.Lit("Int")),))
        )
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                bindings=(make_binding("y", type_link_old.Var("a.x")),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("b", "y").body, type_link_old.TCon("Int")
        )

    def test_qualified_binding_without_import_rejected(self) -> None:
        """Verify a qualified reference to a non-imported module fails inference."""
        self.sut.register_module(
            make_module("a", bindings=(make_binding("x", type_link_old.Lit("Int")),))
        )
        self.sut.register_module(
            make_module("b", bindings=(make_binding("y", type_link_old.Var("a.x")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_unknown_qualified_binding_rejected(self) -> None:
        """Verify a qualified reference to an absent binding fails inference."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                bindings=(make_binding("y", type_link_old.Var("a.x")),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_lambda_application_inference(self) -> None:
        """Verify lambda application infers the result type."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.App(
                            type_link_old.Lam("p", type_link_old.Var("p")),
                            type_link_old.Lit("Int"),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "x").body, type_link_old.TCon("Int")
        )

    def test_record_field_access_inference(self) -> None:
        """Verify field access unifies the target with a singleton record."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "r",
                        type_link_old.Record((("first", type_link_old.Lit("Int")),)),
                    ),
                    make_binding(
                        "value", type_link_old.FieldAccess(type_link_old.Var("r"), "first")
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "value").body, type_link_old.TCon("Int")
        )  #
    def test_field_access_absent_field_rejected(self) -> None:
        """Verify projecting an absent record field fails inference."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "r", type_link_old.Record((("first", type_link_old.Lit("Int")),))
                    ),
                    make_binding(
                        "value", type_link_old.FieldAccess(type_link_old.Var("r"), "second")
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_field_access_on_variable_binds_record(self) -> None:
        """Verify projecting from a parameter constrains it to a record type."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p", type_link_old.FieldAccess(type_link_old.Var("p"), "first")
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_field_access_on_non_record_rejected(self) -> None:
        """Verify projecting a field from a scalar type fails inference."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "value",
                        type_link_old.FieldAccess(type_link_old.Lit("Int"), "first"),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_let_polymorphism_instantiates_per_use(self) -> None:
        """Verify let-bound syntactic values are instantiated independently."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "r",
                        type_link_old.Let(
                            "id",
                            type_link_old.Lam("p", type_link_old.Var("p")),
                            type_link_old.Record(
                                (
                                    (
                                        "i",
                                        type_link_old.App(
                                            type_link_old.Var("id"), type_link_old.Lit("Int")
                                        ),
                                    ),
                                    (
                                        "s",
                                        type_link_old.App(
                                            type_link_old.Var("id"), type_link_old.Lit("String")
                                        ),
                                    ),
                                )
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "r")
        self.assertEqual(
            scheme.body,
            type_link_old.TRecord(
                (
                    ("i", type_link_old.TCon("Int")),
                    ("s", type_link_old.TCon("String")),
                )
            ),
        )

    def test_expansive_top_level_binding_rejected(self) -> None:
        """Verify an expansive top-level binding with free variables fails inference."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.App(
                            type_link_old.Lam("p", type_link_old.Var("p")),
                            type_link_old.Lam("q", type_link_old.Var("q")),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.value_restriction_top_level]
            self.sut.check_workspace()

    def test_mutually_recursive_bindings_share_variables(self) -> None:
        """Verify mutually recursive bindings infer as one SCC."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p", type_link_old.App(type_link_old.Var("g"), type_link_old.Var("p"))
                        ),
                    ),
                    make_binding(
                        "g",
                        type_link_old.Lam(
                            "p", type_link_old.App(type_link_old.Var("f"), type_link_old.Var("p"))
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_duplicate_binding_rejected(self) -> None:
        """Verify duplicate top-level binding names fail inference."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding("x", type_link_old.Lit("Int")),
                    make_binding("x", type_link_old.Lit("Int")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.duplicate_binding_names]
            self.sut.check_workspace()

    def test_invisible_trait_method_call_rejected(self) -> None:
        """Verify a call to an invisible trait fails inference."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_undeclared_trait_method_rejected(self) -> None:
        """Verify a call to an undeclared trait method fails inference."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_trait_method_arity_mismatch_rejected(self) -> None:
        """Verify a trait method call with the wrong arity fails inference."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (type_link_old.TCon("Int"),), type_link_old.TCon("Bool")),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()


    def test_error_string_representation(self) -> None:
        """Verify contract errors expose their diagnostic message."""
        self.assertEqual(str(type_link_old.TypeLinkError("boom")), "boom")

    def test_batch_removes_unimported_module(self) -> None:
        """Verify batch removal drops a module that no survivor imports."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.register_module(make_module("c"))
        report = self.sut.apply_workspace_batch((), ("c",))
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:type_link_old.batch.commit_ok]
        self.assertNotIn("c", self.sut.module_ids())

    def test_batch_upsert_invalidates_dependents(self) -> None:
        """Verify a batch update marks existing dependents for re-checking."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.check_workspace()
        self.sut.apply_workspace_batch(
            (make_module("a", type_decls=("Int",)),)
        )
        self.assertEqual(self.sut.recheck_count("b"), 2)  # [slug:type_link_old.batch.commit_ok]

    def test_environment_constraints_participate_in_generalization(self) -> None:
        """Verify inherited constrained schemes contribute environment free variables."""
        trait = make_trait(
            "t",
            methods=(type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p", type_link_old.TraitMethodCall("t", "m", type_link_old.Var("p"))
                        ),
                    ),
                    make_binding(
                        "g",
                        type_link_old.Lam(
                            "q",
                            type_link_old.App(type_link_old.Var("f"), type_link_old.Var("q")),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_let_expansive_value_restriction(self) -> None:
        """Verify an expansive let value stays monomorphic and keeps its constraint."""
        trait = make_trait(
            "t",
            methods=(type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p",
                            type_link_old.Let(
                                "v",
                                type_link_old.TraitMethodCall("t", "m", type_link_old.Var("p")),
                                type_link_old.Var("v"),
                            ),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_trait_method_arguments_are_checked(self) -> None:
        """Verify trait method arguments unify against the declared signature."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (type_link_old.TCon("Int"),), type_link_old.TCon("Bool")),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t", "m", type_link_old.Lit("Int"), (type_link_old.Lit("Int"),)
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_duplicate_constraints_are_deduplicated(self) -> None:
        """Verify identical generalized constraints reduce to one occurrence."""
        trait = make_trait(
            "t",
            methods=(type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p",
                            type_link_old.Record(
                                (
                                    (
                                        "a",
                                        type_link_old.TraitMethodCall(
                                            "t", "m", type_link_old.Var("p")
                                        ),
                                    ),
                                    (
                                        "b",
                                        type_link_old.TraitMethodCall(
                                            "t", "m", type_link_old.Var("p")
                                        ),
                                    ),
                                )
                            ),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_redundant_supertrait_constraint_is_dropped(self) -> None:
        """Verify a supertrait constraint is dropped as redundant."""
        eq = make_trait(
            "eq",
            methods=(type_link_old.MethodSig("equal", (), type_link_old.TCon("Bool")),),
        )
        ord_trait = make_trait(
            "ord",
            supertraits=("eq",),
            methods=(type_link_old.MethodSig("compare", (), type_link_old.TCon("Bool")),),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, ord_trait),
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p",
                            type_link_old.Record(
                                (
                                    (
                                        "a",
                                        type_link_old.TraitMethodCall(
                                            "eq", "equal", type_link_old.Var("p")
                                        ),
                                    ),
                                    (
                                        "b",
                                        type_link_old.TraitMethodCall(
                                            "ord", "compare", type_link_old.Var("p")
                                        ),
                                    ),
                                )
                            ),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_occurs_check_rejects_infinite_type(self) -> None:
        """Verify unifying a variable with a term containing it fails."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "x",
                            type_link_old.App(type_link_old.Var("x"), type_link_old.Var("x")),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_trait_record_argument_unifies(self) -> None:
        """Verify record argument types unify field-by-field."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m",
                    (type_link_old.TRecord((("x", type_link_old.TCon("Int")),)),),
                    type_link_old.TCon("Bool"),
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t",
                            "m",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.Record((("x", type_link_old.Lit("Int")),)),
                            ),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_trait_record_argument_mismatch_rejected(self) -> None:
        """Verify record argument types with distinct fields fail unification."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m",
                    (type_link_old.TRecord((("x", type_link_old.TCon("Int")),)),),
                    type_link_old.TCon("Bool"),
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t",
                            "m",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.Record((("y", type_link_old.Lit("Int")),)),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.record_degenerate_shape]
            self.sut.check_workspace()

    def test_trait_constructor_argument_mismatch_rejected(self) -> None:
        """Verify distinct constructor argument types fail unification."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (type_link_old.TCon("Box"),), type_link_old.TCon("Bool")),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t", "m", type_link_old.Lit("Int"), (type_link_old.Lit("Int"),)
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_trait_projection_argument_unifies(self) -> None:
        """Verify associated projection argument types unify structurally."""
        u_trait = make_trait(
            "u",
            methods=(
                type_link_old.MethodSig(
                    "project", (), type_link_old.TProj(type_link_old.TVar("Self"), "u", "out")
                ),
            ),
            assoc_types=("out",),
        )
        t_trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m",
                    (type_link_old.TProj(type_link_old.TCon("Box"), "u", "out"),),
                    type_link_old.TCon("Bool"),
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(u_trait, t_trait),
                impls=(
                    make_impl(
                        "u",
                        type_link_old.TCon("Box"),
                        assoc_bindings=(("out", type_link_old.TCon("Int")),),
                    ),
                    make_impl("t", type_link_old.TCon("Int")),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t",
                            "m",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.TraitMethodCall(
                                    "u", "project", type_link_old.Lit("Box")
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_resolve_impl_head_function(self) -> None:
        """Verify implementation heads that are function terms match by structure."""
        impl = make_impl(
            "t", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Int"))
        )
        self.sut.register_module(make_module("a", traits=(make_trait("t"),), impls=(impl,)))
        self.sut.check_workspace()
        target = type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Int"))
        self.assertEqual(self.sut.resolve_trait_impl("a", "t", target), impl)  # [slug:type_link_old.resolve.ok]
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl(
                "a", "t", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Bool"))
            )

    def test_resolve_impl_head_record(self) -> None:
        """Verify implementation heads that are record terms match by structure."""
        impl = make_impl("t", type_link_old.TRecord((("x", type_link_old.TCon("Int")),)))
        self.sut.register_module(make_module("a", traits=(make_trait("t"),), impls=(impl,)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl(
                "a", "t", type_link_old.TRecord((("x", type_link_old.TCon("Int")),))
            ),
            impl,
        )  # [slug:type_link_old.resolve.ok]
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl(
                "a", "t", type_link_old.TRecord((("y", type_link_old.TCon("Int")),))
            )

    def test_resolve_impl_head_projection(self) -> None:
        """Verify implementation heads that are associated projections match by structure."""
        impl = make_impl("t", type_link_old.TProj(type_link_old.TVar("z"), "u", "out"))
        self.sut.register_module(make_module("a", traits=(make_trait("t"),), impls=(impl,)))
        self.sut.check_workspace()
        target = type_link_old.TProj(type_link_old.TCon("Box"), "u", "out")
        self.assertEqual(self.sut.resolve_trait_impl("a", "t", target), impl)  # [slug:type_link_old.resolve.ok]
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl(
                "a", "t", type_link_old.TProj(type_link_old.TCon("Box"), "u", "other")
            )

    def test_resolve_repeated_variable_pattern(self) -> None:
        """Verify a repeated head variable must match the same actual term."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon(
                            "Pair", (type_link_old.TVar("a"), type_link_old.TVar("a"))
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl(
                "a",
                "t",
                type_link_old.TCon(
                    "Pair", (type_link_old.TCon("Int"), type_link_old.TCon("String"))
                ),
            )

    def test_resolve_distinct_term_kind_rejected(self) -> None:
        """Verify a constructor head does not match a record target."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
            )
        )
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl(
                "a", "t", type_link_old.TRecord((("x", type_link_old.TCon("Int")),))
            )

    def test_orphan_impl_with_local_type_is_legal(self) -> None:
        """Verify implementing a foreign trait for a local type satisfies the orphan rule."""
        self.sut.register_module(make_module("a", traits=(make_trait("t"),)))
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                type_decls=("Local",),
                impls=(make_impl("t", type_link_old.TCon("Local")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:type_link_old.check.ok]

    def test_supertrait_candidate_head_mismatch_is_skipped(self) -> None:
        """Verify non-matching supertrait candidate implementations are skipped."""
        eq = make_trait("eq")
        ord_trait = make_trait("ord", supertraits=("eq",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, ord_trait),
                impls=(
                    make_impl("eq", type_link_old.TCon("Bool")),
                    make_impl("eq", type_link_old.TCon("Int")),
                    make_impl("ord", type_link_old.TCon("Int")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_overlapping_supertrait_candidates_rejected(self) -> None:
        """Verify overlapping supertrait candidates are rejected by the overlap axiom."""
        eq = make_trait("eq")
        show = make_trait("show")
        ord_trait = make_trait("ord", supertraits=("eq",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, show, ord_trait),
                impls=(
                    make_impl(
                        "eq",
                        type_link_old.TVar("a"),
                        bounds=(type_link_old.TraitConstraint("show", type_link_old.TVar("a")),),
                    ),
                    make_impl("eq", type_link_old.TCon("Int")),
                    make_impl("ord", type_link_old.TCon("Int")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_supertrait_bound_implies_required_constraint(self) -> None:
        """Verify a more specific bound entails its supertrait requirement."""
        eq = make_trait("eq")
        ord_trait = make_trait("ord", supertraits=("eq",))
        show = make_trait("show")
        top = make_trait("top", supertraits=("eq",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, ord_trait, show, top),
                impls=(
                    make_impl(
                        "eq",
                        type_link_old.TVar("a"),
                        bounds=(type_link_old.TraitConstraint("eq", type_link_old.TVar("a")),),
                    ),
                    make_impl(
                        "top",
                        type_link_old.TCon("Int"),
                        bounds=(
                            type_link_old.TraitConstraint("ord", type_link_old.TCon("Bool")),
                            type_link_old.TraitConstraint("show", type_link_old.TCon("Int")),
                            type_link_old.TraitConstraint("ord", type_link_old.TCon("Int")),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_supertrait_recursive_impl_discharge(self) -> None:
        """Verify supertrait bounds discharge through a matching implementation."""
        eq = make_trait("eq")
        show = make_trait("show")
        ord_trait = make_trait("ord", supertraits=("eq",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, show, ord_trait),
                impls=(
                    make_impl(
                        "eq",
                        type_link_old.TVar("a"),
                        bounds=(type_link_old.TraitConstraint("show", type_link_old.TVar("a")),),
                    ),
                    make_impl("show", type_link_old.TCon("Bool")),
                    make_impl("show", type_link_old.TCon("Int")),
                    make_impl("ord", type_link_old.TCon("Int")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_cyclic_bound_discharge_rejected(self) -> None:
        """Verify cyclic recursive bound discharge fails coherence."""
        show = make_trait("show")
        top = make_trait("top", supertraits=("show",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(show, top),
                impls=(
                    make_impl(
                        "show",
                        type_link_old.TVar("a"),
                        bounds=(type_link_old.TraitConstraint("show", type_link_old.TVar("a")),),
                    ),
                    make_impl("top", type_link_old.TCon("Int")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_non_overlapping_impls_accepted(self) -> None:
        """Verify implementations with disjoint constructor heads do not overlap."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(
                    make_impl("t", type_link_old.TCon("Int")),
                    make_impl("t", type_link_old.TCon("Bool")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_resolve_skips_other_trait_impls(self) -> None:
        """Verify resolution ignores implementations of other traits."""
        target_impl = make_impl("t", type_link_old.TCon("Int"))
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"), make_trait("u")),
                impls=(make_impl("u", type_link_old.TCon("Int")), target_impl),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.resolve_trait_impl("a", "t", type_link_old.TCon("Int")), target_impl)  # [slug:type_link_old.resolve.ok]

    def test_cyclic_projection_rejected(self) -> None:
        """Verify cyclic associated type projections fail coherence."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (), type_link_old.TProj(type_link_old.TVar("Self"), "t", "out")),
            ),
            assoc_types=("out",),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(
                            ("out", type_link_old.TProj(type_link_old.TCon("Int"), "t", "out")),
                        ),
                    ),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_projection_normalization_skips_other_traits(self) -> None:
        """Verify normalization only consults implementations of the projected trait."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (), type_link_old.TProj(type_link_old.TVar("Self"), "t", "out")),
            ),
            assoc_types=("out",),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait, make_trait("u")),
                impls=(
                    make_impl("u", type_link_old.TCon("Int")),
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(("out", type_link_old.TCon("String")),),
                    ),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "x").body, type_link_old.TCon("String")
        )

    def test_projection_normalization_skips_nonmatching_impls(self) -> None:
        """Verify normalization skips implementations whose head does not match."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (), type_link_old.TProj(type_link_old.TVar("Self"), "t", "out")),
            ),
            assoc_types=("out",),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Bool"),
                        assoc_bindings=(("out", type_link_old.TCon("Int")),),
                    ),
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(("out", type_link_old.TCon("String")),),
                    ),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "x").body, type_link_old.TCon("String")
        )

    def test_projection_without_associated_binding_rejected(self) -> None:
        """Verify a projection onto an unbound associated type fails coherence."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m", (), type_link_old.TProj(type_link_old.TVar("Self"), "t", "ghost")
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_unmatched_projection_remains_unnormalized(self) -> None:
        """Verify a concrete projection with no matching implementation stays unnormalized."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (), type_link_old.TProj(type_link_old.TVar("Self"), "t", "out")),
            ),
            assoc_types=("out",),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(("out", type_link_old.TCon("String")),),
                    ),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("t", "m", type_link_old.Lit("String")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_implemented_trait_must_be_visible(self) -> None:
        """Verify an implementation of an invisible trait fails coherence."""
        self.sut.register_module(
            make_module("a", impls=(make_impl("t", type_link_old.TCon("Int")),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_duplicate_record_in_method_parameter_rejected(self) -> None:
        """Verify duplicate record fields in a method parameter fail coherence."""
        method = type_link_old.MethodSig(
            "m",
            (
                type_link_old.TRecord(
                    (("f", type_link_old.TCon("Int")), ("f", type_link_old.TCon("Int")))
                ),
            ),
            type_link_old.TCon("Int"),
        )
        self.sut.register_module(
            make_module("a", traits=(make_trait("t", methods=(method,)),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_duplicate_record_in_associated_binding_rejected(self) -> None:
        """Verify duplicate record fields in an associated binding fail coherence."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t", assoc_types=("out",)),),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(
                            (
                                "out",
                                type_link_old.TRecord(
                                    (
                                        ("f", type_link_old.TCon("Int")),
                                        ("f", type_link_old.TCon("Int")),
                                    )
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            self.sut.check_workspace()

    def test_visible_impl_closure_deduplicates_diamond(self) -> None:
        """Verify transitive implementation visibility handles a diamond import graph."""
        self.sut.register_module(make_module("d"))
        self.sut.register_module(make_module("b", imports=("d",)))
        self.sut.register_module(make_module("c", imports=("d",)))
        self.sut.register_module(make_module("a", imports=("b", "c")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("d", "b", "c", "a"))  # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_dependency_first]

    def test_update_to_import_existing_module_succeeds(self) -> None:
        """Verify updating a module to import an existing module preserves acyclicity."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(make_module("b"))
        self.sut.update_module(make_module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a").imports, ("b",))  # [slug:type_link_old.update.ok]

    def test_impl_bound_with_constructor_argument(self) -> None:
        """Verify bounded implementations accept constructor argument variables."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"), make_trait("u")),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Box", (type_link_old.TVar("a"),)),
                        bounds=(type_link_old.TraitConstraint("u", type_link_old.TVar("a")),),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_trait_constructor_argument_unifies(self) -> None:
        """Verify parameterized constructor argument types unify pairwise."""
        u_trait = make_trait(
            "u",
            methods=(
                type_link_old.MethodSig(
                    "make", (), type_link_old.TCon("Box", (type_link_old.TCon("Int"),))
                ),
            ),
        )
        t_trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m",
                    (type_link_old.TCon("Box", (type_link_old.TVar("a"),)),),
                    type_link_old.TCon("Bool"),
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(u_trait, t_trait),
                impls=(
                    make_impl("u", type_link_old.TCon("Int")),
                    make_impl("t", type_link_old.TCon("Int")),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t",
                            "m",
                            type_link_old.Lit("Int"),
                            (type_link_old.TraitMethodCall("u", "make", type_link_old.Lit("Int")),),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_trait_record_argument_with_variable_unifies(self) -> None:
        """Verify record argument field terms unify pairwise."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m",
                    (
                        type_link_old.TRecord(
                            (("x", type_link_old.TVar("a")),)
                        ),
                    ),
                    type_link_old.TCon("Bool"),
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t",
                            "m",
                            type_link_old.Lit("Int"),
                            (type_link_old.Record((("x", type_link_old.Lit("Int")),)),),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_trait_projection_argument_mismatch_rejected(self) -> None:
        """Verify projections onto distinct associated types fail unification."""
        u_trait = make_trait(
            "u",
            methods=(
                type_link_old.MethodSig(
                    "project", (), type_link_old.TProj(type_link_old.TVar("Self"), "u", "other")
                ),
            ),
            assoc_types=("other",),
        )
        t_trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m",
                    (type_link_old.TProj(type_link_old.TCon("Box"), "u", "out"),),
                    type_link_old.TCon("Bool"),
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(u_trait, t_trait),
                impls=(
                    make_impl(
                        "u",
                        type_link_old.TCon("Box"),
                        assoc_bindings=(("other", type_link_old.TCon("Int")),),
                    ),
                    make_impl("t", type_link_old.TCon("Int")),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t",
                            "m",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.TraitMethodCall(
                                    "u", "project", type_link_old.Lit("Box")
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_trait_projection_argument_with_variable_unifies(self) -> None:
        """Verify projection argument target terms unify pairwise."""
        u_trait = make_trait(
            "u",
            methods=(
                type_link_old.MethodSig(
                    "project", (), type_link_old.TProj(type_link_old.TVar("Self"), "u", "out")
                ),
            ),
            assoc_types=("out",),
        )
        t_trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m",
                    (type_link_old.TProj(type_link_old.TVar("a"), "u", "out"),),
                    type_link_old.TCon("Bool"),
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(u_trait, t_trait),
                impls=(
                    make_impl(
                        "u",
                        type_link_old.TCon("Box"),
                        assoc_bindings=(("out", type_link_old.TCon("Int")),),
                    ),
                    make_impl("t", type_link_old.TCon("Int")),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t",
                            "m",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.TraitMethodCall(
                                    "u", "project", type_link_old.Lit("Box")
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]


    def test_supertrait_matching_covers_term_shapes(self) -> None:
        """Verify supertrait heads match across function, record, projection, and repeated variables."""
        eq = make_trait("eq")
        ord_trait = make_trait("ord", supertraits=("eq",))
        pair = type_link_old.TCon(
            "Pair", (type_link_old.TVar("a"), type_link_old.TVar("a"))
        )
        record = type_link_old.TRecord((("x", type_link_old.TCon("Int")),))
        other_record = type_link_old.TRecord((("y", type_link_old.TCon("Int")),))
        projection = type_link_old.TProj(type_link_old.TCon("Box"), "u", "out")
        function = type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Int"))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, ord_trait),
                impls=(
                    make_impl("eq", function),
                    make_impl("eq", record),
                    make_impl("eq", other_record),
                    make_impl("eq", projection),
                    make_impl("eq", pair),
                    make_impl("ord", function),
                    make_impl("ord", record),
                    make_impl("ord", other_record),
                    make_impl("ord", projection),
                    make_impl(
                        "ord",
                        type_link_old.TCon(
                            "Pair",
                            (type_link_old.TCon("Int"), type_link_old.TCon("Int")),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]


    def test_batch_empty_report(self) -> None:
        """Verify an empty batch reports an empty checked and skipped set."""
        report = self.sut.apply_workspace_batch((), ())
        self.assertEqual(report.checked_modules, ())  # [slug:edge.type_link_old.batch_empty]
        self.assertEqual(report.skipped_modules, ())  # [slug:edge.type_link_old.batch_empty]
        self.assertEqual(report.total_bindings, 0)  # [slug:edge.type_link_old.batch_empty]

    def test_check_empty_workspace_report(self) -> None:
        """Verify checking an empty workspace returns a zero-binding empty report."""
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())  # [slug:edge.type_link_old.check_empty_workspace]
        self.assertEqual(report.skipped_modules, ())  # [slug:edge.type_link_old.check_empty_workspace]
        self.assertEqual(report.total_bindings, 0)  # [slug:edge.type_link_old.check_empty_workspace]

    def test_update_invalidates_transitive_chain(self) -> None:
        """Verify updating an upstream module invalidates a multi-hop dependent chain."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.register_module(make_module("c", imports=("b",)))
        self.sut.register_module(make_module("d"))
        self.sut.check_workspace()
        self.sut.update_module(make_module("a", type_decls=("Int",)))
        self.assertFalse(self.sut.is_module_checked("b"))  # [slug:edge.type_link_old.update_transitive_invalidation]
        self.assertFalse(self.sut.is_module_checked("c"))  # [slug:edge.type_link_old.update_transitive_invalidation]
        self.assertTrue(self.sut.is_module_checked("d"))  # [slug:edge.type_link_old_impl.update_reverse_dependent_scope]
        self.assertEqual(self.sut.recheck_count("d"), 1)  # [slug:edge.type_link_old_impl.update_reverse_dependent_scope]
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:edge.type_link_old_impl.invariant_acyclic_dag]
        self.assertIn("c", report.skipped_modules)  # [slug:edge.type_link_old.update_transitive_invalidation]
        self.assertEqual(self.sut.recheck_count("b"), 2)

    def test_remove_leaf_then_check(self) -> None:
        """Verify a removed leaf module disappears from every later report field."""
        self.sut.register_module(make_module("a"))
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.register_module(make_module("leaf"))
        self.sut.check_workspace()
        self.sut.remove_module("leaf")
        self.assertEqual(self.sut.module_ids(), ("a", "b"))  # [slug:edge.type_link_old.remove_leaf_then_check]
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())  # [slug:edge.type_link_old.remove_leaf_then_check]
        self.assertEqual(report.skipped_modules, ("a", "b"))  # [slug:edge.type_link_old.remove_leaf_then_check]
        self.assertNotIn("leaf", report.checked_modules)  # [slug:edge.type_link_old.remove_leaf_then_check]
        self.assertNotIn("leaf", report.skipped_modules)  # [slug:edge.type_link_old.remove_leaf_then_check]
        self.assertEqual(report.total_bindings, 0)
    def test_remove_then_reregister_resets_state(self) -> None:
        """Verify re-registering a removed module starts unchecked with a zero count."""
        self.sut.register_module(make_module("a"))
        self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(make_module("a"))
        self.assertFalse(self.sut.is_module_checked("a"))  # [slug:edge.type_link_old_impl.remove_then_reregister]
        self.assertEqual(self.sut.recheck_count("a"), 0)  # [slug:edge.type_link_old_impl.remove_then_reregister]

    def test_batch_remove_and_reupsert_same_module(self) -> None:
        """Verify a batch resolving a removal against a same-call upsert uses the final graph."""
        self.sut.register_module(
            make_module(
                "b",
                type_decls=("Int",),
                bindings=(make_binding("x", type_link_old.Lit("Int")),),
            )
        )
        self.sut.register_module(
            make_module(
                "a",
                imports=("b",),
                bindings=(make_binding("y", type_link_old.Var("b.x")),),
            )
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (
                make_module(
                    "b",
                    type_decls=("Int",),
                    bindings=(make_binding("x", type_link_old.Lit("Bool")),),
                ),
            ),
            ("b",),
        )
        self.assertEqual(report.checked_modules, ("b", "a"))  # [slug:edge.type_link_old_impl.batch_remove_upsert_interaction]
        self.assertIn("b", self.sut.module_ids())  # [slug:edge.type_link_old_impl.batch_remove_upsert_interaction]
        self.assertEqual(self.sut.recheck_count("a"), 2)

    def test_batch_single_module_report(self) -> None:
        """Verify a batch touching only one isolated module checks it alone."""
        report = self.sut.apply_workspace_batch(
            (
                make_module(
                    "solo",
                    bindings=(make_binding("x", type_link_old.Lit("Int")),),
                ),
            )
        )
        self.assertEqual(report.checked_modules, ("solo",))  # [slug:edge.type_link_old_impl.batch_single_module_report]
        self.assertEqual(report.skipped_modules, ())  # [slug:edge.type_link_old_impl.batch_single_module_report]
        self.assertEqual(report.total_bindings, 1)

    def test_check_trait_change_invalidates_all_dependents(self) -> None:
        """Verify a trait declaration change forces every transitive dependent to re-check."""
        self.sut.register_module(make_module("a", traits=(make_trait("t"),)))
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.register_module(make_module("c", imports=("b",)))
        self.sut.check_workspace()
        self.sut.update_module(
            make_module("a", traits=(make_trait("t"), make_trait("u")))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))  # [slug:edge.type_link_old_impl.check_trait_change_invalidates_all]
        self.assertEqual(self.sut.recheck_count("b"), 2)  # [slug:edge.type_link_old_impl.check_trait_change_invalidates_all]
        self.assertEqual(self.sut.recheck_count("c"), 2)

    def test_check_digest_normalization(self) -> None:
        """Verify record reordering compares equal while type declarations change the digest."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "r",
                        type_link_old.Record(
                            (
                                ("x", type_link_old.Lit("Int")),
                                ("y", type_link_old.Lit("String")),
                            )
                        ),
                    ),
                ),
            )
        )
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                bindings=(make_binding("y", type_link_old.Var("a.r")),),
            )
        )
        self.sut.check_workspace()
        self.sut.update_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "r",
                        type_link_old.Record(
                            (
                                ("y", type_link_old.Lit("String")),
                                ("x", type_link_old.Lit("Int")),
                            )
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:edge.type_link_old_impl.check_digest_normalization]
        self.assertEqual(self.sut.recheck_count("b"), 1)  # [slug:edge.type_link_old_impl.check_digest_normalization]
        self.sut.update_module(
            make_module(
                "a",
                type_decls=("Declared",),
                bindings=(
                    make_binding(
                        "r",
                        type_link_old.Record(
                            (
                                ("y", type_link_old.Lit("String")),
                                ("x", type_link_old.Lit("Int")),
                            )
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:edge.type_link_old_impl.check_digest_normalization]

    def test_early_cutoff_reuses_certified_snapshot(self) -> None:
        """Verify skipped dependents keep serving their certified scheme and checked flag."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding("x", type_link_old.Lam("p", type_link_old.Var("p"))),
                ),
            )
        )
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                bindings=(make_binding("y", type_link_old.Var("a.x")),),
            )
        )
        self.sut.check_workspace()
        certified = self.sut.query_binding_type("b", "y")
        self.sut.update_module(
            make_module(
                "a",
                bindings=(
                    make_binding("x", type_link_old.Lam("q", type_link_old.Var("q"))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("b"))  # [slug:edge.type_link_old_impl.check_skipped_snapshot_reuse]
        self.assertEqual(self.sut.query_binding_type("b", "y"), certified)  # [slug:edge.type_link_old_impl.check_skipped_snapshot_reuse]

    def test_check_deterministic_order_and_clean_skip(self) -> None:
        """Verify repeated passes order modules deterministically and skip clean modules."""
        self.sut.register_module(make_module("x"))
        self.sut.register_module(make_module("y"))
        self.sut.register_module(make_module("z"))
        first = self.sut.check_workspace()
        self.assertEqual(first.checked_modules, ("x", "y", "z"))  # [slug:edge.type_link_old_impl.check_deterministic_order]
        for module_id in ("x", "y", "z"):
            self.sut.update_module(make_module(module_id))
        second = self.sut.check_workspace()
        self.assertEqual(second.checked_modules, first.checked_modules)  # [slug:edge.type_link_old_impl.check_deterministic_order]
        clean = self.sut.check_workspace()
        self.assertEqual(clean.checked_modules, ())  # [slug:edge.type_link_old.check_clean_skip]
        self.assertEqual(clean.skipped_modules, ("x", "y", "z"))  # [slug:edge.type_link_old.check_clean_skip]

    def test_query_stale_snapshot_rejected(self) -> None:
        """Verify an invalidated dependent cannot serve its stale certified scheme."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(make_binding("x", type_link_old.Lit("Int")),),
            )
        )
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                bindings=(make_binding("y", type_link_old.Var("a.x")),),
            )
        )
        self.sut.check_workspace()
        self.sut.update_module(
            make_module(
                "a",
                bindings=(make_binding("x", type_link_old.Lit("Bool")),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:edge.type_link_old_impl.query_stale_snapshot]
            self.sut.query_binding_type("b", "y")

    def test_resolve_freshening_stable(self) -> None:
        """Verify renaming impl variables does not change the chosen implementation."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(
                    make_impl("t", type_link_old.TCon("Box", (type_link_old.TVar("a"),))),
                ),
            )
        )
        self.sut.check_workspace()
        target = type_link_old.TCon("Box", (type_link_old.TCon("Int"),))
        first = self.sut.resolve_trait_impl("a", "t", target)
        renamed = make_impl("t", type_link_old.TCon("Box", (type_link_old.TVar("z"),)))
        self.sut.update_module(
            make_module("a", traits=(make_trait("t"),), impls=(renamed,))
        )
        self.assertEqual(self.sut.resolve_trait_impl("a", "t", target), renamed)  # [slug:edge.type_link_old_impl.resolve_freshening_stable]
        self.assertNotEqual(first, renamed)  # [slug:edge.type_link_old_impl.resolve_freshening_stable]

    def test_register_failure_leaves_no_partial_state(self) -> None:
        """Verify failed registrations leave prior modules, snapshots, flags, and counts unchanged."""
        self.sut.register_module(make_module("a"))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.DuplicateModuleError):  # [slug:edge.type_link_old_impl.register_failure_no_partial]
            self.sut.register_module(make_module("a"))
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:edge.type_link_old_impl.register_failure_no_partial]
            self.sut.register_module(make_module("c", imports=("missing",)))
        self.assertEqual(self.sut.module_ids(), ("a",))  # [slug:edge.type_link_old_impl.register_failure_no_partial]
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    def test_occurs_check_through_projection(self) -> None:
        """Verify an occurs check reaches variables nested inside projection targets."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig("m", (), type_link_old.TProj(type_link_old.TVar("Self"), "t", "out")),
            ),
            assoc_types=("out",),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p",
                            type_link_old.App(
                                type_link_old.Var("p"),
                                type_link_old.TraitMethodCall(
                                    "t", "m", type_link_old.Var("p")
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:edge.type_link_old.occurs_check_proj]
            self.sut.check_workspace()

    def test_projection_on_variable_has_no_match(self) -> None:
        """Verify a projection on a variable never unifies with a constructor impl head."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
            )
        )
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.proj_var_no_match]
            self.sut.resolve_trait_impl(
                "a", "t", type_link_old.TProj(type_link_old.TVar("a"), "t", "out")
            )

    def test_record_degenerate_duplicate_fields_rejected(self) -> None:
        """Verify record arguments with duplicate fields fail unification."""
        trait = make_trait(
            "t",
            methods=(
                type_link_old.MethodSig(
                    "m",
                    (type_link_old.TRecord((("x", type_link_old.TCon("Int")),)),),
                    type_link_old.TCon("Bool"),
                ),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall(
                            "t",
                            "m",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.Record(
                                    (
                                        ("x", type_link_old.Lit("Int")),
                                        ("x", type_link_old.Lit("Int")),
                                    )
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:edge.type_link_old.record_degenerate_shape]
            self.sut.check_workspace()

    def test_impl_overlap_ignores_bounds(self) -> None:
        """Verify impl heads that unify only after ignoring bounds are rejected as overlapping."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"), make_trait("u")),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TVar("a"),
                        bounds=(type_link_old.TraitConstraint("u", type_link_old.TVar("a")),),
                    ),
                    make_impl("t", type_link_old.TCon("Int")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.impl_overlap_bounds_ignored]
            self.sut.check_workspace()

    def test_ambiguous_generalized_constraint_rejected(self) -> None:
        """Verify a generalized constraint on a variable absent from one SCC body is ambiguous."""
        trait = make_trait(
            "t",
            methods=(type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p",
                            type_link_old.Let(
                                "u",
                                type_link_old.Var("g"),
                                type_link_old.TraitMethodCall("t", "m", type_link_old.Var("p")),
                            ),
                        ),
                    ),
                    make_binding(
                        "g",
                        type_link_old.Lam(
                            "x",
                            type_link_old.Let(
                                "u", type_link_old.Var("f"), type_link_old.Var("x")
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.ambiguous_constraint]
            self.sut.check_workspace()

    def test_scc_joint_generalization(self) -> None:
        """Verify an SCC member generalizes so later uses instantiate independently."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "p",
                            type_link_old.Let(
                                "u",
                                type_link_old.App(type_link_old.Var("g"), type_link_old.Var("p")),
                                type_link_old.Var("p"),
                            ),
                        ),
                    ),
                    make_binding(
                        "g",
                        type_link_old.Lam(
                            "x",
                            type_link_old.Let(
                                "u",
                                type_link_old.App(type_link_old.Var("f"), type_link_old.Var("x")),
                                type_link_old.Var("x"),
                            ),
                        ),
                    ),
                    make_binding(
                        "h",
                        type_link_old.Record(
                            (
                                (
                                    "i",
                                    type_link_old.App(
                                        type_link_old.Var("f"), type_link_old.Lit("Int")
                                    ),
                                ),
                                (
                                    "s",
                                    type_link_old.App(
                                        type_link_old.Var("f"), type_link_old.Lit("String")
                                    ),
                                ),
                            )
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "h")
        self.assertEqual(
            scheme.body,
            type_link_old.TRecord(
                (
                    ("i", type_link_old.TCon("Int")),
                    ("s", type_link_old.TCon("String")),
                )
            ),
        )  # [slug:edge.type_link_old.scc_joint_generalization]

    def test_resolve_overlap_ambiguity(self) -> None:
        """Verify resolving a target unified by two distinct impl heads is ambiguous."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(
                    make_impl("t", type_link_old.TCon("Int")),
                    make_impl("t", type_link_old.TCon("Bool")),
                ),
            )
        )
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.resolve_overlap_ambiguity]
            self.sut.resolve_trait_impl("a", "t", type_link_old.TVar("a"))

    def test_resolve_visibility_scope(self) -> None:
        """Verify transitive impls stay invisible when their trait is not directly visible."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t"),),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
            )
        )
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.register_module(make_module("c", imports=("b",)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "t", type_link_old.TCon("Int")).trait_name,
            "t",
        )  # [slug:edge.type_link_old.resolve_visibility_scope]
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.resolve_visibility_scope]
            self.sut.resolve_trait_impl("c", "t", type_link_old.TCon("Int"))
    def test_assoc_binding_undeclared_name_rejected(self) -> None:
        """Verify binding an undeclared associated type name fails coherence."""
        self.sut.register_module(
            make_module(
                "a",
                traits=(make_trait("t", assoc_types=("out",)),),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(("ghost", type_link_old.TCon("Int")),),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.assoc_binding_mismatch]
            self.sut.check_workspace()


    def test_query_alpha_normalizes_record_scheme(self) -> None:
        """Verify record fields sort to t0, t1 order and repeated queries are stable."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "r",
                        type_link_old.Record(
                            (
                                ("b", type_link_old.Lam("x", type_link_old.Var("x"))),
                                ("a", type_link_old.Lam("y", type_link_old.Var("y"))),
                            )
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        first = self.sut.query_binding_type("a", "r")
        second = self.sut.query_binding_type("a", "r")
        self.assertEqual(first, second)  # [slug:edge.type_link_old.query_alpha_canonical]
        self.assertEqual(first.quantified, ("t0", "t1"))  # [slug:edge.type_link_old.query_alpha_canonical]
        self.assertEqual(
            first.body,
            type_link_old.TRecord(
                (
                    (
                        "a",
                        type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
                    ),
                    (
                        "b",
                        type_link_old.TFun(type_link_old.TVar("t1"), type_link_old.TVar("t1")),
                    ),
                )
            ),
        )  # [slug:edge.type_link_old.query_alpha_canonical]

    def test_check_coherence_from_transitive_closure(self) -> None:
        """Verify a transitive impl overlap is caught and prior snapshots preserved."""
        self.sut.register_module(make_module("a", traits=(make_trait("t"),)))
        self.sut.register_module(
            make_module(
                "d",
                imports=("a",),
                type_decls=("Int",),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
            )
        )
        self.sut.check_workspace()
        self.sut.register_module(
            make_module(
                "b",
                imports=("a", "d"),
                type_decls=("Int",),
                impls=(make_impl("t", type_link_old.TCon("Int")),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_coherence_error]
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))  # [slug:edge.type_link_old.check_coherence_error]
        self.assertEqual(self.sut.recheck_count("a"), 1)  # [slug:edge.type_link_old.check_coherence_error]
        self.assertTrue(self.sut.is_module_checked("d"))  # [slug:edge.type_link_old.check_coherence_error]
        self.assertFalse(self.sut.is_module_checked("b"))  # [slug:edge.type_link_old.check_coherence_error]

    def test_supertrait_candidate_bounds_unentailed_rejected(self) -> None:
        """Verify an existing supertrait impl whose instantiated bounds are unentailed fails."""
        eq = make_trait("eq")
        show = make_trait("show")
        ord_trait = make_trait("ord", supertraits=("eq",))
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, show, ord_trait),
                impls=(
                    make_impl(
                        "eq",
                        type_link_old.TVar("a"),
                        bounds=(type_link_old.TraitConstraint("show", type_link_old.TVar("a")),),
                    ),
                    make_impl("ord", type_link_old.TCon("Int")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.supertrait_entailment_gap]
            self.sut.check_workspace()


    def test_orphan_impl_with_projection_head_legal(self) -> None:
        """Verify a foreign trait impl with a projection head is not an orphan."""
        self.sut.register_module(make_module("a", traits=(make_trait("t"),)))
        self.sut.register_module(
            make_module(
                "b",
                imports=("a",),
                impls=(
                    make_impl(
                        "t",
                        type_link_old.TProj(
                            type_link_old.TCon("Int"), "Other", "Item"
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:edge.type_link_old.orphan_rule_boundary]

    def test_batch_empty_on_clean_workspace(self) -> None:
        """Verify an empty batch reports nothing even when clean modules exist."""
        self.sut.register_module(make_module("a"))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((), ())
        self.assertEqual(report.checked_modules, ())  # [slug:edge.type_link_old.batch_empty]
        self.assertEqual(report.skipped_modules, ())  # [slug:edge.type_link_old.batch_empty]
        self.assertEqual(report.total_bindings, 0)  # [slug:edge.type_link_old.batch_empty]
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_record_field_access_duplicate_fields_rejected(self) -> None:
        """Verify field access rejects a record with duplicate field names."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "r",
                        type_link_old.Record(
                            (
                                ("f", type_link_old.Lit("Int")),
                                ("f", type_link_old.Lit("Int")),
                            )
                        ),
                    ),
                    make_binding(
                        "value", type_link_old.FieldAccess(type_link_old.Var("r"), "f")
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:edge.type_link_old.record_degenerate_shape]
            self.sut.check_workspace()

    def test_field_access_projection_with_additional_fields(self) -> None:
        """Verify field projection succeeds when the record has additional fields."""
        self.sut.register_module(
            make_module(
                "a",
                bindings=(
                    make_binding(
                        "r",
                        type_link_old.Record(
                            (
                                ("f", type_link_old.Lit("Int")),
                                ("g", type_link_old.Lit("String")),
                            )
                        ),
                    ),
                    make_binding(
                        "value", type_link_old.FieldAccess(type_link_old.Var("r"), "f")
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "value").body,
            type_link_old.TCon("Int"),
        )


    def test_mutually_recursive_scc_with_shared_constraint(self) -> None:
        """Verify a shared generalized constraint does not make an SCC ambiguous."""
        trait = make_trait(
            "Show",
            methods=(
                type_link_old.MethodSig("id", (), type_link_old.TVar("Self")),
            ),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                bindings=(
                    make_binding(
                        "f",
                        type_link_old.Lam(
                            "x",
                            type_link_old.App(
                                type_link_old.Var("g"),
                                type_link_old.TraitMethodCall(
                                    "Show", "id", type_link_old.Var("x")
                                ),
                            ),
                        ),
                    ),
                    make_binding(
                        "g",
                        type_link_old.Lam(
                            "x",
                            type_link_old.App(type_link_old.Var("f"), type_link_old.Var("x")),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:edge.type_link_old.scc_joint_generalization]
        scheme = self.sut.query_binding_type("a", "f")
        self.assertEqual(
            scheme.body, type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t1"))
        )  # [slug:edge.type_link_old.scc_joint_generalization]
        self.assertEqual(
            scheme.constraints,
            (type_link_old.TraitConstraint("Show", type_link_old.TVar("t0")),),
        )  # [slug:edge.type_link_old.scc_joint_generalization]

    def test_concrete_self_bound_impl_rejected(self) -> None:
        """Verify concrete constraint discharge rejects a self-referential impl bound."""
        trait = make_trait(
            "Eq",
            methods=(type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),),
        )
        self.sut.register_module(
            make_module(
                "a",
                traits=(trait,),
                impls=(
                    make_impl(
                        "Eq",
                        type_link_old.TCon("Int"),
                        bounds=(
                            type_link_old.TraitConstraint("Eq", type_link_old.TCon("Int")),
                        ),
                    ),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("Eq", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.check_coherence_error]
            self.sut.check_workspace()

    def test_forty_link_impl_reduction_chain_accepted(self) -> None:
        """Verify a well-founded forty-link constraint reduction chain is certified."""
        traits = tuple(
            make_trait(
                f"T{index}",
                methods=(
                    (type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),)
                    if index == 0
                    else ()
                ),
            )
            for index in range(40)
        )
        impls = tuple(
            make_impl(
                f"T{index}",
                type_link_old.TCon("Int"),
                bounds=(
                    type_link_old.TraitConstraint(f"T{index + 1}", type_link_old.TCon("Int")),
                ),
            )
            for index in range(39)
        ) + (make_impl("T39", type_link_old.TCon("Int")),)
        self.sut.register_module(
            make_module(
                "a",
                traits=traits,
                impls=impls,
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("T0", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link_old.check.ok]

    def test_over_budget_impl_reduction_chain_rejected(self) -> None:
        """Verify a constraint reduction chain beyond the step budget is rejected."""
        traits = tuple(
            make_trait(
                f"T{index}",
                methods=(
                    (type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),)
                    if index == 0
                    else ()
                ),
            )
            for index in range(70)
        )
        impls = tuple(
            make_impl(
                f"T{index}",
                type_link_old.TCon("Int"),
                bounds=(
                    type_link_old.TraitConstraint(f"T{index + 1}", type_link_old.TCon("Int")),
                ),
            )
            for index in range(69)
        ) + (make_impl("T69", type_link_old.TCon("Int")),)
        self.sut.register_module(
            make_module(
                "a",
                traits=traits,
                impls=impls,
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("T0", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.check_coherence_error]
            self.sut.check_workspace()

    def test_nested_bound_without_impl_rejected(self) -> None:
        """Verify a matching impl whose nested bound has no impl is rejected."""
        eq = make_trait(
            "Eq",
            methods=(type_link_old.MethodSig("m", (), type_link_old.TCon("Bool")),),
        )
        show = make_trait("Show")
        self.sut.register_module(
            make_module(
                "a",
                traits=(eq, show),
                impls=(
                    make_impl(
                        "Eq",
                        type_link_old.TCon("Int"),
                        bounds=(
                            type_link_old.TraitConstraint("Show", type_link_old.TCon("Int")),
                        ),
                    ),
                ),
                bindings=(
                    make_binding(
                        "x",
                        type_link_old.TraitMethodCall("Eq", "m", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.check_coherence_error]
            self.sut.check_workspace()


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T01:07:41Z
# LAST_CHANGED: 2026-11-21T01:06:56Z
# CHANGES:
# - [2026-11-21T01:06:56Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T01:06:56Z
# CROSS_QA_A_AUDIT: 2026-11-21T01:07:39Z
# CROSS_QA_B_AUDIT: 2026-11-21T01:07:41Z
# QA_AUDIT: 2026-11-21T01:06:56Z
# TEST_REQ_AUDIT: 2026-11-21T01:07:01Z
# --- END AUTOFAB METADATA ---

"""Unit tests for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from type_link_old.lib_a import type_link_old, type_link_old_impl


Int = type_link_old.TCon("Int")
Bool = type_link_old.TCon("Bool")


def _module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[type_link_old.TraitDef, ...] = (),
    impls: tuple[type_link_old.TraitImpl, ...] = (),
    bindings: tuple[type_link_old.BindingDef, ...] = (),
) -> type_link_old.ModuleDef:
    """Build a module definition from primitive collections."""
    return type_link_old.ModuleDef(
        module_id, imports, type_decls, traits, impls, bindings
    )


def _binding(name: str, expr: type_link_old.Expr) -> type_link_old.BindingDef:
    """Build a top-level binding definition."""
    return type_link_old.BindingDef(name, expr)


def _eq_trait() -> type_link_old.TraitDef:
    """Build a trait declaring one abstractly typed method."""
    return type_link_old.TraitDef(
        "Eq",
        "a",
        (),
        (type_link_old.MethodSig("same", (), type_link_old.TVar("a")),),
        (),
    )


def _ord_trait() -> type_link_old.TraitDef:
    """Build a trait whose sole supertrait is the equality trait."""
    return type_link_old.TraitDef(
        "Ord",
        "a",
        ("Eq",),
        (type_link_old.MethodSig("dual", (), type_link_old.TVar("a")),),
        (),
    )


def _eq_impl(head: type_link_old.TypeTerm = Int) -> type_link_old.TraitImpl:
    """Build an implementation of the equality trait."""
    return type_link_old.TraitImpl("Eq", head)


def _ord_impl(
    head: type_link_old.TypeTerm = Int,
    bounds: tuple[type_link_old.TraitConstraint, ...] = (),
) -> type_link_old.TraitImpl:
    """Build an implementation of the ordering trait."""
    return type_link_old.TraitImpl("Ord", head, bounds)


class TypeLinkerImplTest(LifecycleTestCase):
    """Exercise the incremental type linker against its interface contracts."""

    target = type_link_old_impl.TypeLinkerImpl

    def _state_snapshot(self) -> tuple[object, ...]:
        """Capture registered identifiers, definitions, checked flags, and counts."""
        identifiers = self.sut.module_ids()
        return (
            identifiers,
            tuple(self.sut.get_module(identifier) for identifier in identifiers),
            tuple(self.sut.is_module_checked(identifier) for identifier in identifiers),
            tuple(self.sut.recheck_count(identifier) for identifier in identifiers),
        )

    def test_register_module_records_unchecked_state(self) -> None:
        """Verify registration records a module as unchecked with a zero re-check count."""
        self.sut.register_module(
            _module("prior", bindings=(_binding("p", type_link_old.Lit("Bool")),))
        )
        self.sut.check_workspace()
        prior_count = self.sut.recheck_count("prior")
        module = _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        self.sut.register_module(module)
        self.assertEqual(self.sut.module_ids(), ("a", "prior"))  # [slug:type_link_old.register.ok]
        self.assertFalse(self.sut.is_module_checked("a"))  # [slug:type_link_old_impl.register.init_state]
        self.assertEqual(self.sut.recheck_count("a"), 0)  # [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_initial_counters]
        self.assertEqual(self.sut.get_module("a"), module)
        self.assertTrue(self.sut.is_module_checked("prior"))  # [slug:edge.type_link_old.register_ok_no_side_effects]
        self.assertEqual(self.sut.recheck_count("prior"), prior_count)  # [slug:edge.type_link_old.register_ok_no_side_effects]

    def test_register_duplicate_module_raises(self) -> None:
        """Verify duplicate registration fails without altering the registered module."""
        original = _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        original_count = self.sut.recheck_count("a")
        with self.assertRaises(type_link_old.DuplicateModuleError):  # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old_impl.register_duplicate_keeps_counters]
            self.sut.register_module(_module("a"))
        self.assertEqual(self.sut.module_ids(), ("a",))
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertTrue(self.sut.is_module_checked("a"))  # [slug:edge.type_link_old.register_duplicate_preserves_state]
        self.assertEqual(self.sut.recheck_count("a"), original_count)  # [slug:edge.type_link_old_impl.register_duplicate_keeps_counters]

    def test_register_self_import_raises(self) -> None:
        """Verify a module may not import itself."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_import_rejected]
            self.sut.register_module(_module("a", imports=("a",)))

    def test_register_missing_import_raises(self) -> None:
        """Verify every declared import must already be registered."""
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_missing_import_partial]
            self.sut.register_module(_module("a", imports=("missing",)))
        self.assertEqual(self.sut.module_ids(), ())

    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module fails without registering it."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_no_implicit_register]
            self.sut.update_module(_module("a"))
        self.assertEqual(self.sut.module_ids(), ())

    def test_update_missing_import_raises(self) -> None:
        """Verify an update may not declare an unregistered import."""
        original = _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        original_count = self.sut.recheck_count("a")
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import_preserves_state]
            self.sut.update_module(_module("a", imports=("missing",)))
        self.assertEqual(self.sut.get_module("a"), original)  # [slug:edge.type_link_old_impl.update_error_no_partial_commit]
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), original_count)
        self.assertEqual(self.sut.query_binding_type("a", "x").body, Int)  # [slug:edge.type_link_old.update_missing_import_preserves_state]

    def test_update_cycle_raises_and_preserves_definition(self) -> None:
        """Verify an update introducing an import cycle is rolled back entirely."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        counts = (self.sut.recheck_count("a"), self.sut.recheck_count("b"))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.update.cycle_rollback]
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a"), _module("a"))  # [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_cycle_no_spurious_invalidation]
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual((self.sut.recheck_count("a"), self.sut.recheck_count("b")), counts)

    def test_update_multi_hop_cycle_is_rolled_back(self) -> None:
        """Verify a multi-hop back-edge is rejected while preserving prior state."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.check_workspace()
        before = self._state_snapshot()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:edge.type_link_old.update_multi_hop_cycle_rollback]
            self.sut.update_module(_module("a", imports=("c",)))
        self.assertEqual(self._state_snapshot(), before)

    def test_update_module_invalidates_dependents(self) -> None:
        """Verify an update marks the module and its transitive dependents unchecked."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("y", type_link_old.Var("x")),))
        )
        self.sut.register_module(
            _module("c", imports=("b",), bindings=(_binding("z", type_link_old.Var("y")),))
        )
        self.sut.register_module(_module("outside"))
        self.sut.check_workspace()
        self.sut.update_module(
            _module("a", bindings=(_binding("x", type_link_old.Lit("Bool")),))
        )
        self.assertFalse(self.sut.is_module_checked("a"))  # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_invalidation]
        self.assertFalse(self.sut.is_module_checked("b"))  # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_invalidation]
        self.assertFalse(self.sut.is_module_checked("c"))  # [slug:edge.type_link_old.update_transitive_invalidation]
        self.assertTrue(self.sut.is_module_checked("outside"))  # [slug:edge.type_link_old.update_transitive_invalidation]

    def test_remove_unknown_module_raises(self) -> None:
        """Verify removing an unregistered module fails."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.remove.unknown]
            self.sut.remove_module("a")

    def test_remove_imported_module_raises(self) -> None:
        """Verify a module imported by another module cannot be removed."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_guards_preserve_graph]
            self.sut.remove_module("a")
        self.assertEqual(self.sut.module_ids(), ("a", "b"))

    def test_remove_module_removes_registration(self) -> None:
        """Verify an unimported module can be removed with its snapshot discarded."""
        self.sut.register_module(
            _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "x").body, Int)
        self.sut.remove_module("a")
        self.assertEqual(self.sut.module_ids(), ())  # [slug:type_link_old.remove.ok]
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:edge.type_link_old_impl.remove_drops_snapshot]
            self.sut.query_binding_type("a", "x")

    def test_remove_preserves_unrelated_modules(self) -> None:
        """Verify removal leaves unrelated checked modules and counts untouched."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", bindings=(_binding("y", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        count = self.sut.recheck_count("b")
        self.sut.remove_module("a")
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("b"), count)
        self.assertEqual(self.sut.query_binding_type("b", "y").body, Int)  # [slug:edge.type_link_old_impl.remove_preserves_other_modules]

    def test_batch_removal_of_unknown_module_raises(self) -> None:
        """Verify a batch cannot remove an unregistered module."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch((), ("missing",))

    def test_batch_removal_of_imported_module_raises(self) -> None:
        """Verify a batch cannot remove a module still imported by a survivor."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        before = self._state_snapshot()
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch((), ("a",))
        self.assertEqual(self._state_snapshot(), before)

    def test_batch_removes_importer_and_import_together(self) -> None:
        """Verify a batch may remove a module together with its only importer."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        report = self.sut.apply_workspace_batch((), ("a", "b"))  # [slug:edge.type_link_old.batch_removal_importer_removed_together]
        self.assertEqual(self.sut.module_ids(), ())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.total_bindings, 0)

    def test_batch_missing_import_raises(self) -> None:
        """Verify a batch rejects an upsert importing a module removed in the same batch."""
        self.sut.register_module(_module("a"))
        payload = _module("b", imports=("a",))
        before = self._state_snapshot()
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_upsert_imports_removed]
            self.sut.apply_workspace_batch((payload,), ("a",))
        self.assertEqual(self._state_snapshot(), before)

    def test_batch_cycle_raises(self) -> None:
        """Verify a batch rejects a resulting import cycle including valid upserts."""
        self.sut.register_module(_module("seed"))
        self.sut.check_workspace()
        before = self._state_snapshot()
        first = _module("a", imports=("b",))
        second = _module("b", imports=("a",))
        valid = _module("independent", bindings=(_binding("x", type_link_old.Lit("Int")),))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.batch.cycle] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old.batch_cycle_full_rollback]
            self.sut.apply_workspace_batch((first, second, valid))
        self.assertEqual(self._state_snapshot(), before)
        self.assertNotIn("independent", self.sut.module_ids())

    def test_batch_coherence_error_is_atomic(self) -> None:
        """Verify a coherence failure leaves a legal staged counterpart uncommitted."""
        self.sut.register_module(_module("seed"))
        self.sut.check_workspace()
        before = self._state_snapshot()
        base = _module("base", traits=(_eq_trait(),))
        orphan = _module(
            "a",
            imports=("base",),
            impls=(type_link_old.TraitImpl("Eq", type_link_old.TCon("Foreign")),),
        )
        legal = _module(
            "legal",
            imports=("base",),
            type_decls=("Local",),
            impls=(type_link_old.TraitImpl("Eq", type_link_old.TCon("Local")),),
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.batch_coherence_failure_atomic] [slug:edge.type_link_old_impl.coherence_orphan_rejected_atomically]
            self.sut.apply_workspace_batch((base, orphan, legal))
        self.assertEqual(self._state_snapshot(), before)  # [slug:type_link_old_impl.batch.staged_atomicity]
        self.assertNotIn("legal", self.sut.module_ids())

    def test_batch_type_error_is_atomic(self) -> None:
        """Verify a type failure leaves the staged workspace uncommitted."""
        self.sut.register_module(_module("seed"))
        self.sut.check_workspace()
        before = self._state_snapshot()
        broken = _module("a", bindings=(_binding("x", type_link_old.Var("missing")),))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_type_error_atomic]
            self.sut.apply_workspace_batch((broken,))
        self.assertEqual(self._state_snapshot(), before)  # [slug:type_link_old_impl.batch.staged_atomicity]

    def test_batch_last_failure_rolls_back_earlier_upserts(self) -> None:
        """Verify a failure on the last staged module discards earlier staged checks."""
        self.sut.register_module(_module("seed", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        before = self._state_snapshot()
        valid = _module("aaa", bindings=(_binding("x", type_link_old.Lit("Int")),))
        invalid = _module("zzz", bindings=(_binding("x", type_link_old.Var("missing")),))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:edge.type_link_old_impl.batch_last_failure_rollback]
            self.sut.apply_workspace_batch((valid, invalid))
        self.assertEqual(self._state_snapshot(), before)
        self.assertNotIn("aaa", self.sut.module_ids())

    def test_batch_removal_failure_blocks_staged_upserts(self) -> None:
        """Verify an illegal removal prevents otherwise valid upserts from committing."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        before = self._state_snapshot()
        valid = _module("c", bindings=(_binding("x", type_link_old.Lit("Int")),))
        with self.assertRaises(type_link_old.MissingImportError):  # [slug:edge.type_link_old_impl.batch_removal_failure_blocks_upserts]
            self.sut.apply_workspace_batch((valid,), ("a",))
        self.assertEqual(self._state_snapshot(), before)
        self.assertNotIn("c", self.sut.module_ids())

    def test_batch_upsert_and_removal_commit(self) -> None:
        """Verify a successful batch commits upserts and removals and reports a check."""
        self.sut.register_module(_module("old"))
        fresh = _module("fresh", bindings=(_binding("x", type_link_old.Lit("Int")),))
        report = self.sut.apply_workspace_batch((fresh,), ("old",))  # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old_impl.batch_commit_all_or_nothing]
        self.assertEqual(self.sut.module_ids(), ("fresh",))
        self.assertEqual(self.sut.get_module("fresh"), fresh)
        self.assertEqual(report.checked_modules, ("fresh",))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 1)
        self.assertTrue(self.sut.is_module_checked("fresh"))

    def test_batch_empty_commits_trivially(self) -> None:
        """Verify an empty batch commits without running a check pass."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding("x", type_link_old.Lit("Int")),
                    _binding("y", type_link_old.Lit("Bool")),
                ),
            )
        )
        self.sut.check_workspace()
        before = self._state_snapshot()
        report = self.sut.apply_workspace_batch((), ())  # [slug:edge.type_link_old.batch_empty_trivial]
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 2)
        self.assertEqual(self._state_snapshot(), before)

    def test_batch_noop_upsert_skips_recheck(self) -> None:
        """Verify re-upserting an identical definition does not advance the count."""
        module = _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        self.sut.register_module(module)
        self.sut.check_workspace()
        count = self.sut.recheck_count("a")
        report = self.sut.apply_workspace_batch((module,), ())  # [slug:edge.type_link_old_impl.batch_noop_upsert_skips_recheck] [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 1)
        self.assertEqual(self.sut.recheck_count("a"), count)
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_check_empty_workspace_reports_nothing(self) -> None:
        """Verify checking an empty workspace yields an empty report."""
        report = self.sut.check_workspace()  # [slug:type_link_old.check.ok]
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)

    def test_check_clean_workspace_skips_modules(self) -> None:
        """Verify a clean module is skipped with no extra re-check count."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        count = self.sut.recheck_count("a")
        report = self.sut.check_workspace()  # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_no_unchecked_modules] [slug:edge.type_link_old_impl.check_idempotent_second_pass]
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), count)

    def test_check_type_error_preserves_counts(self) -> None:
        """Verify a failed check preserves prior re-check counts."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module("a", bindings=(_binding("x", type_link_old.Var("missing")),))
        )
        count = self.sut.recheck_count("a")
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("a"), count)  # [slug:type_link_old_impl.check.rollback_on_error]
        self.assertFalse(self.sut.is_module_checked("a"))  # [slug:type_link_old_impl.check.rollback_on_error]

    def test_check_coherence_error_raises(self) -> None:
        """Verify checking reports coherence failures."""
        self.sut.register_module(
            _module(
                "a",
                impls=(type_link_old.TraitImpl("Eq", Int),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:type_link_old_impl.inv.coherence]
            self.sut.check_workspace()

    def test_check_early_cutoff_skips_alpha_equivalent_dependents(self) -> None:
        """Verify an alpha-equivalent updated signature skips downstream dependents."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(_binding("id", type_link_old.Lam("x", type_link_old.Var("x"))),),
            )
        )
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("copy", type_link_old.Var("id")),))
        )
        self.sut.check_workspace()
        dependent_count = self.sut.recheck_count("b")
        self.sut.update_module(
            _module(
                "a",
                bindings=(_binding("id", type_link_old.Lam("y", type_link_old.Var("y"))),),
            )
        )
        report = self.sut.check_workspace()  # [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_alpha_equivalent_digest_cutoff]
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("b"), dependent_count)
        self.assertEqual(
            self.sut.query_binding_type("b", "copy").body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
        )

    def test_check_rechecks_dependents_when_digest_changes(self) -> None:
        """Verify a changed exported signature re-checks downstream dependents."""
        self.sut.register_module(
            _module("a", bindings=(_binding("id", type_link_old.Lit("Int")),))
        )
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("copy", type_link_old.Var("id")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _module("a", bindings=(_binding("id", type_link_old.Lit("Bool")),))
        )
        report = self.sut.check_workspace()  # [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.total_bindings, 2)
        self.assertEqual(self.sut.query_binding_type("b", "copy").body, Bool)

    def test_check_infers_expansive_concrete_binding(self) -> None:
        """Verify an expansive binding without free variables is accepted monomorphically."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "applied",
                        type_link_old.App(
                            type_link_old.Lam("x", type_link_old.Var("x")),
                            type_link_old.Lit("Int"),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "applied").quantified, ())
        self.assertEqual(self.sut.query_binding_type("a", "applied").body, Int)

    def test_check_rejects_expansive_binding_with_free_variables(self) -> None:
        """Verify an expansive binding with free type variables is rejected."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding("id", type_link_old.Lam("x", type_link_old.Var("x"))),
                    _binding(
                        "applied",
                        type_link_old.App(
                            type_link_old.Var("id"),
                            type_link_old.Lam("y", type_link_old.Var("y")),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_recursive_binding_members_generalize_jointly(self) -> None:
        """Verify a self-recursive binding generalizes as one component."""
        recursive = _binding(
            "loop",
            type_link_old.Lam(
                "x",
                type_link_old.App(type_link_old.Var("loop"), type_link_old.Var("x")),
            ),
        )
        self.sut.register_module(_module("a", bindings=(recursive,)))
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "loop")
        self.assertEqual(len(scheme.quantified), 2)

    def test_check_duplicate_binding_names_raise(self) -> None:
        """Verify duplicate top-level binding names are rejected."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding("x", type_link_old.Lit("Int")),
                    _binding("x", type_link_old.Lit("Bool")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_check_application_type_mismatch_raises(self) -> None:
        """Verify applying a non-function raises a type error."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "bad",
                        type_link_old.App(type_link_old.Lit("Int"), type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_check_record_with_duplicate_fields_raises(self) -> None:
        """Verify record literals reject duplicate field names."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "bad",
                        type_link_old.Record(
                            (
                                ("f", type_link_old.Lit("Int")),
                                ("f", type_link_old.Lit("Bool")),
                            )
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_query_unknown_module_raises(self) -> None:
        """Verify queries against unregistered modules fail."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.query.unknown_module]
            self.sut.query_binding_type("a", "x")

    def test_query_unchecked_module_raises(self) -> None:
        """Verify queries require a certified module state."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_unchecked_or_unknown]
            self.sut.query_binding_type("a", "x")

    def test_query_missing_binding_raises(self) -> None:
        """Verify queries require the binding to be exported."""
        self.sut.register_module(_module("a", bindings=(_binding("x", type_link_old.Lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            self.sut.query_binding_type("a", "missing")

    def test_query_returns_normalized_scheme(self) -> None:
        """Verify queries return the canonical alpha-normalized principal scheme."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "id",
                        type_link_old.Record(
                            (
                                ("b", type_link_old.Lit("Int")),
                                ("a", type_link_old.Lit("Bool")),
                            )
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "id")  # [slug:type_link_old.query.ok]
        self.assertEqual(
            scheme.body,
            type_link_old.TRecord(
                (("a", Bool), ("b", Int))
            ),
        )

    def test_resolve_unknown_module_raises(self) -> None:
        """Verify resolution against an unregistered module fails."""
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.resolve.unknown_module]
            self.sut.resolve_trait_impl("a", "Eq", Int)

    def test_resolve_invisible_trait_raises(self) -> None:
        """Verify resolution requires a visible trait."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_missing_trait_scope]
            self.sut.resolve_trait_impl("a", "Eq", Int)

    def test_resolve_no_matching_impl_raises(self) -> None:
        """Verify resolution requires a matching implementation."""
        self.sut.register_module(
            _module("a", traits=(_eq_trait(),), impls=(_eq_impl(Bool),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_zero_and_ambiguous_impls]
            self.sut.resolve_trait_impl("a", "Eq", Int)

    def test_resolve_ambiguous_impl_raises(self) -> None:
        """Verify multiple matching implementations make resolution ambiguous."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                impls=(_eq_impl(Int), _eq_impl(type_link_old.TVar("a"))),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("a", "Eq", Int)

    def test_resolve_returns_unique_impl(self) -> None:
        """Verify resolution returns the unique visible matching implementation."""
        impl = _eq_impl(Int)
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", Int), impl)  # [slug:type_link_old.resolve.ok]

    def test_trait_method_call_discharges_concrete_constraint(self) -> None:
        """Verify a concrete trait dispatch discharges against its implementation."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                impls=(_eq_impl(Int),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "same", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "probe")
        self.assertEqual(scheme.body, Int)
        self.assertEqual(scheme.constraints, ())

    def test_trait_method_call_unknown_trait_raises(self) -> None:
        """Verify dispatch through an invisible trait fails."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "same", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeLinkError):
            self.sut.check_workspace()

    def test_trait_method_call_unknown_method_raises(self) -> None:
        """Verify dispatch through an undeclared method fails."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                impls=(_eq_impl(Int),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "other", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeLinkError):
            self.sut.check_workspace()

    def test_trait_method_call_missing_impl_raises(self) -> None:
        """Verify dispatch without a matching implementation fails."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "same", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeLinkError):
            self.sut.check_workspace()

    def test_trait_method_call_wrong_argument_count_raises(self) -> None:
        """Verify dispatch validates the contracted argument count."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (type_link_old.MethodSig("same", (type_link_old.TVar("a"),), Bool),),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(Int),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq", "same", type_link_old.Lit("Int"), ()
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeLinkError):
            self.sut.check_workspace()

    def test_trait_method_call_argument_mismatch_raises(self) -> None:
        """Verify dispatch unifies argument types against the method signature."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "same", (type_link_old.TVar("a"), type_link_old.TVar("a")), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(Int),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq",
                            "same",
                            type_link_old.Lit("Int"),
                            (type_link_old.Lit("Bool"),),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeLinkError):
            self.sut.check_workspace()

    def test_trait_method_call_infers_arguments(self) -> None:
        """Verify dispatch infers and checks argument expressions."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "same", (Bool, type_link_old.TVar("a")), type_link_old.TVar("a")
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(Int),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq",
                            "same",
                            type_link_old.Lit("Int"),
                            (type_link_old.Lit("Bool"), type_link_old.Lit("Int")),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "probe").body, Int)

    def test_polymorphic_trait_constraint_is_retained_and_reduced(self) -> None:
        """Verify dispatch over a variable retains one reduced supertrait constraint."""
        dual = type_link_old.TraitMethodCall("Ord", "dual", type_link_old.Var("x"))
        same = type_link_old.TraitMethodCall("Eq", "same", type_link_old.Var("x"))
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(_eq_impl(Int), _ord_impl(Int)),
                bindings=(
                    _binding(
                        "both",
                        type_link_old.Lam(
                            "x",
                            type_link_old.Record((("a", dual), ("b", same))),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "both")
        self.assertEqual(len(scheme.constraints), 1)
        self.assertEqual(scheme.constraints[0].trait_name, "Ord")

    def test_let_generalization_instantiates_at_multiple_types(self) -> None:
        """Verify a let-bound syntactic value generalizes for each use."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "use",
                        type_link_old.Let(
                            "id",
                            type_link_old.Lam("x", type_link_old.Var("x")),
                            type_link_old.Record(
                                (
                                    ("i", type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Int"))),
                                    ("b", type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Bool"))),
                                )
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "use").body,
            type_link_old.TRecord((("b", Bool), ("i", Int))),
        )

    def test_let_of_expression_stays_monomorphic(self) -> None:
        """Verify a let-bound expansive expression is consumed monomorphically."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "use",
                        type_link_old.Let(
                            "value",
                            type_link_old.App(
                                type_link_old.Lam("x", type_link_old.Var("x")),
                                type_link_old.Lit("Int"),
                            ),
                            type_link_old.Var("value"),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "use").body, Int)

    def test_field_access_over_record_binding(self) -> None:
        """Verify field access projects a record field."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "field",
                        type_link_old.FieldAccess(
                            type_link_old.Record((("x", type_link_old.Lit("Int")),)), "x"
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "field").body, Int)

    def test_field_access_missing_field_raises(self) -> None:
        """Verify projecting an absent record field fails."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "field",
                        type_link_old.FieldAccess(
                            type_link_old.Record((("x", type_link_old.Lit("Int")),)), "y"
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_non_record_raises(self) -> None:
        """Verify projecting from a non-record fails."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "field",
                        type_link_old.FieldAccess(type_link_old.Lit("Int"), "x"),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_through_variable_binds_record(self) -> None:
        """Verify field access through a variable constrains it to a record."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "project",
                        type_link_old.Lam(
                            "record",
                            type_link_old.FieldAccess(type_link_old.Var("record"), "x"),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "project")
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(
                type_link_old.TRecord((("x", type_link_old.TVar("t0")),)),
                type_link_old.TVar("t0"),
            ),
        )


    def test_batch_removal_of_last_module_has_no_survivors(self) -> None:
        """Verify removing the final module leaves an empty workspace."""
        self.sut.register_module(_module("solo"))
        report = self.sut.apply_workspace_batch((), ("solo",))
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(self.sut.module_ids(), ())

    def test_resolve_skips_impls_declared_for_other_traits(self) -> None:
        """Verify resolution ignores implementations of unrelated traits."""
        other = type_link_old.TraitDef("Other", "a", (), (), ())
        eq = _eq_impl(Int)
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), other),
                impls=(type_link_old.TraitImpl("Other", Int), eq),
            )
        )
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", Int), eq)

    def test_check_diamond_imports_closes_without_duplicates(self) -> None:
        """Verify a diamond import graph is checked once per module."""
        self.sut.register_module(_module("d"))
        self.sut.register_module(_module("b", imports=("d",)))
        self.sut.register_module(_module("c", imports=("d",)))
        self.sut.register_module(_module("a", imports=("b", "c")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("d", "b", "c", "a"))

    def test_projection_normalizes_against_matching_impl(self) -> None:
        """Verify a uniquely determined associated type may normalize to its bound type."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "item", (), type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Item")
                ),
            ),
            ("Item",),
        )
        impl = type_link_old.TraitImpl("Eq", Int, (), (("Item", Bool),))
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(impl,),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "item", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertIn(
            self.sut.query_binding_type("a", "probe").body,
            (Bool, type_link_old.TProj(Int, "Eq", "Item")),
        )

    def test_projection_without_matching_impl_is_retained(self) -> None:
        """Verify an unnormalized projection survives into the principal scheme."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "item", (), type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Item")
                ),
            ),
            ("Item",),
        )
        impl = type_link_old.TraitImpl("Eq", Int, (), (("Item", Bool),))
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(impl,),
                bindings=(
                    _binding(
                        "project",
                        type_link_old.Lam(
                            "x",
                            type_link_old.TraitMethodCall(
                                "Eq", "item", type_link_old.Var("x")
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "project")
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(
                type_link_old.TVar("t0"),
                type_link_old.TProj(type_link_old.TVar("t0"), "Eq", "Item"),
            ),
        )

    def test_projection_without_matching_assoc_binding_is_retained(self) -> None:
        """Verify a projection referencing an unbound associated name stays unnormalized."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "item", (), type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Missing")
                ),
            ),
            (),
        )
        impl = type_link_old.TraitImpl("Eq", Int)
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(impl,),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "item", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "probe").body,
            type_link_old.TProj(Int, "Eq", "Missing"),
        )

    def test_cyclic_projection_is_rejected(self) -> None:
        """Verify resolution rejects a cyclic associated type projection."""
        trait = type_link_old.TraitDef("Eq", "a", (), (), ("Item",))
        impl = type_link_old.TraitImpl(
            "Eq",
            type_link_old.TVar("a"),
            (),
            (("Item", type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Item")),),
        )
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TProj(Int, "Eq", "Item")
            )

    def test_impl_with_bounds_and_assoc_bindings_is_coherent(self) -> None:
        """Verify bounds and associated bindings pass coherence validation."""
        eq_trait = type_link_old.TraitDef("Eq", "a", (), (), ("Item",))
        ord_trait = type_link_old.TraitDef("Ord", "a", ("Eq",), (), ())
        eq_impl = type_link_old.TraitImpl(
            "Eq",
            Int,
            (type_link_old.TraitConstraint("Eq", Int),),
            (("Item", Int),),
        )
        ord_impl = type_link_old.TraitImpl(
            "Ord", Int, (type_link_old.TraitConstraint("Eq", Int),)
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(eq_trait, ord_trait),
                impls=(eq_impl, ord_impl),
            )
        )
        self.sut.check_workspace()

    def test_overlapping_same_trait_impls_are_rejected(self) -> None:
        """Verify two unifiable implementations of one trait overlap."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                impls=(_eq_impl(Int), _eq_impl(type_link_old.TVar("a"))),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_supertrait_cycle_is_rejected(self) -> None:
        """Verify cyclic supertrait declarations are rejected."""
        first = type_link_old.TraitDef("A", "a", ("B",), (), ())
        second = type_link_old.TraitDef("B", "a", ("A",), (), ())
        self.sut.register_module(_module("a", traits=(first, second)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_unknown_supertrait_is_rejected(self) -> None:
        """Verify a supertrait naming an invisible trait is rejected."""
        trait = type_link_old.TraitDef("A", "a", ("Missing",), (), ())
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_trait_methods_are_rejected(self) -> None:
        """Verify trait method names are unique."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig("same", (), type_link_old.TVar("a")),
                type_link_old.MethodSig("same", (), type_link_old.TVar("a")),
            ),
            (),
        )
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_trait_assoc_types_are_rejected(self) -> None:
        """Verify associated type names are unique per trait."""
        trait = type_link_old.TraitDef("Eq", "a", (), (), ("Item", "Item"))
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old_impl.coherence_supertrait_cycle]
            self.sut.check_workspace()

    def test_duplicate_record_field_in_method_param_is_rejected(self) -> None:
        """Verify method parameters reject duplicate record fields."""
        duplicate = type_link_old.TRecord((("a", Int), ("a", Bool)))
        trait = type_link_old.TraitDef(
            "Eq", "a", (), (type_link_old.MethodSig("same", (duplicate,), Bool),), ()
        )
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_record_field_in_method_return_is_rejected(self) -> None:
        """Verify method return types reject duplicate record fields."""
        duplicate = type_link_old.TRecord((("a", Int), ("a", Bool)))
        trait = type_link_old.TraitDef(
            "Eq", "a", (), (type_link_old.MethodSig("same", (), duplicate),), ()
        )
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_record_field_in_constructor_arg_is_rejected(self) -> None:
        """Verify constructor arguments reject nested duplicate record fields."""
        duplicate = type_link_old.TRecord((("a", Int), ("a", Bool)))
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (type_link_old.MethodSig("same", (type_link_old.TCon("Box", (duplicate,)),), Bool),),
            (),
        )
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_record_field_in_function_type_is_rejected(self) -> None:
        """Verify function types reject nested duplicate record fields."""
        duplicate = type_link_old.TRecord((("a", Int), ("a", Bool)))
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "same", (type_link_old.TFun(duplicate, duplicate),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_record_field_in_projection_is_rejected(self) -> None:
        """Verify projection targets reject nested duplicate record fields."""
        duplicate = type_link_old.TRecord((("a", Int), ("a", Bool)))
        projection = type_link_old.TProj(duplicate, "Eq", "Item")
        trait = type_link_old.TraitDef(
            "Eq", "a", (), (type_link_old.MethodSig("same", (), projection),), ("Item",)
        )
        impl = type_link_old.TraitImpl("Eq", Int, (), (("Item", Int),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_repeated_assoc_bindings_are_rejected(self) -> None:
        """Verify an implementation may not repeat associated type bindings."""
        trait = type_link_old.TraitDef("Eq", "a", (), (), ("Item", "Other"))
        impl = type_link_old.TraitImpl(
            "Eq", Int, (), (("Item", Int), ("Item", Int))
        )
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_mismatched_assoc_bindings_are_rejected(self) -> None:
        """Verify an implementation must bind exactly the declared associated types."""
        trait = type_link_old.TraitDef("Eq", "a", (), (), ("Item",))
        impl = type_link_old.TraitImpl("Eq", Int, (), (("Other", Int),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_record_in_impl_head_is_rejected(self) -> None:
        """Verify an implementation head rejects duplicate record fields."""
        duplicate = type_link_old.TRecord((("a", Int), ("a", Bool)))
        impl = type_link_old.TraitImpl("Eq", duplicate)
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old_impl.coherence_duplicate_record_fields]
            self.sut.check_workspace()

    def test_duplicate_record_in_assoc_binding_is_rejected(self) -> None:
        """Verify associated type values reject duplicate record fields."""
        duplicate = type_link_old.TRecord((("a", Int), ("a", Bool)))
        trait = type_link_old.TraitDef("Eq", "a", (), (), ("Item",))
        impl = type_link_old.TraitImpl("Eq", Int, (), (("Item", duplicate),))
        self.sut.register_module(_module("a", traits=(trait,), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old_impl.coherence_duplicate_record_fields]
            self.sut.check_workspace()

    def test_impl_bound_with_invisible_trait_is_rejected(self) -> None:
        """Verify implementation bounds reference visible traits."""
        impl = type_link_old.TraitImpl(
            "Eq", Int, (type_link_old.TraitConstraint("Missing", Int),)
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_escaping_head_is_rejected(self) -> None:
        """Verify implementation bound variables occur in the implementation head."""
        impl = type_link_old.TraitImpl(
            "Eq",
            Int,
            (type_link_old.TraitConstraint("Eq", type_link_old.TVar("a")),),
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_orphan_impl_on_local_constructor_is_legal(self) -> None:
        """Verify a foreign trait may be implemented for a local constructor."""
        base = _module("base", traits=(_eq_trait(),))
        local = _module(
            "local",
            imports=("base",),
            type_decls=("Local",),
            impls=(type_link_old.TraitImpl("Eq", type_link_old.TCon("Local")),),
        )
        self.sut.register_module(base)
        self.sut.register_module(local)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("local"))

    def test_diamond_supertrait_constraints_reduce_to_strongest(self) -> None:
        """Verify diamond supertrait constraints reduce to the strongest bound."""
        traits = (
            type_link_old.TraitDef(
                "D", "a", (), (type_link_old.MethodSig("dual", (), type_link_old.TVar("a")),), ()
            ),
            type_link_old.TraitDef(
                "C", "a", ("D",), (type_link_old.MethodSig("dual", (), type_link_old.TVar("a")),), ()
            ),
            type_link_old.TraitDef(
                "B", "a", ("D",), (type_link_old.MethodSig("dual", (), type_link_old.TVar("a")),), ()
            ),
            type_link_old.TraitDef(
                "A", "a", ("B", "C"), (type_link_old.MethodSig("dual", (), type_link_old.TVar("a")),), ()
            ),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=traits,
                bindings=(
                    _binding(
                        "combined",
                        type_link_old.Lam(
                            "x",
                            type_link_old.Record(
                                (
                                    (
                                        "a",
                                        type_link_old.TraitMethodCall(
                                            "A", "dual", type_link_old.Var("x")
                                        ),
                                    ),
                                    (
                                        "b",
                                        type_link_old.TraitMethodCall(
                                            "B", "dual", type_link_old.Var("x")
                                        ),
                                    ),
                                    (
                                        "c",
                                        type_link_old.TraitMethodCall(
                                            "C", "dual", type_link_old.Var("x")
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
        scheme = self.sut.query_binding_type("a", "combined")
        self.assertEqual(len(scheme.constraints), 1)
        self.assertEqual(scheme.constraints[0].trait_name, "A")

    def test_recursive_bound_discharge_cycle_is_accepted(self) -> None:
        """Verify a self-referential bound closes its discharge cycle."""
        impl = type_link_old.TraitImpl(
            "Eq", Int, (type_link_old.TraitConstraint("Eq", Int),)
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                impls=(impl,),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "same", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "probe").body, Int)

    def test_diamond_supertrait_impls_check_successfully(self) -> None:
        """Verify implementations across a diamond supertrait hierarchy are coherent."""
        traits = (
            type_link_old.TraitDef("D", "a", (), (), ()),
            type_link_old.TraitDef("C", "a", ("D",), (), ()),
            type_link_old.TraitDef("B", "a", ("D",), (), ()),
            type_link_old.TraitDef("A", "a", ("B", "C"), (), ()),
        )
        impls = (
            type_link_old.TraitImpl("D", Int),
            type_link_old.TraitImpl("C", Int),
            type_link_old.TraitImpl("B", Int),
            type_link_old.TraitImpl("A", Int),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_concrete_constraint_with_failing_bound_is_rejected(self) -> None:
        """Verify a concrete constraint whose implementation bound fails is rejected."""
        impl = type_link_old.TraitImpl(
            "Eq", Int, (type_link_old.TraitConstraint("Ord", Int),)
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(impl,),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "same", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_concrete_constraint_without_impl_is_rejected(self) -> None:
        """Verify a concrete constraint without any matching implementation is rejected."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "same", (type_link_old.TVar("a"),), type_link_old.TVar("a")
                ),
            ),
            (),
        )
        impl = _eq_impl(Int)
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(impl,),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.Lam(
                            "x",
                            type_link_old.TraitMethodCall(
                                "Eq",
                                "same",
                                type_link_old.Var("x"),
                                (type_link_old.Lit("Bool"),),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_ambiguous_generalized_constraint_is_rejected(self) -> None:
        """Verify a constraint variable absent from the body is rejected as ambiguous."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "inner", (), type_link_old.TVar("y")
                ),
                type_link_old.MethodSig(
                    "outer", (), type_link_old.TVar("z")
                ),
            ),
            (),
        )
        impl = _eq_impl(type_link_old.TVar("a"))
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(impl,),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.Lam(
                            "q",
                            type_link_old.Let(
                                "v",
                                type_link_old.TraitMethodCall(
                                    "Eq", "inner", type_link_old.Lit("Int")
                                ),
                                type_link_old.TraitMethodCall(
                                    "Eq", "outer", type_link_old.Var("v")
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_constraints_on_distinct_variables_are_both_retained(self) -> None:
        """Verify constraints over distinct variables are both generalized."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                bindings=(
                    _binding(
                        "both",
                        type_link_old.Lam(
                            "x",
                            type_link_old.Lam(
                                "y",
                                type_link_old.Record(
                                    (
                                        (
                                            "a",
                                            type_link_old.TraitMethodCall(
                                                "Ord", "dual", type_link_old.Var("x")
                                            ),
                                        ),
                                        (
                                            "b",
                                            type_link_old.TraitMethodCall(
                                                "Eq", "same", type_link_old.Var("y")
                                            ),
                                        ),
                                    )
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "both")
        self.assertEqual(len(scheme.constraints), 2)

    def test_duplicate_constraints_on_one_variable_are_reduced(self) -> None:
        """Verify duplicate constraints on one variable reduce to a single constraint."""
        call = type_link_old.TraitMethodCall("Ord", "dual", type_link_old.Var("x"))
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                bindings=(
                    _binding(
                        "twice",
                        type_link_old.Lam(
                            "x",
                            type_link_old.Record((("a", call), ("b", call))),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "twice")
        self.assertEqual(len(scheme.constraints), 1)
        self.assertEqual(scheme.constraints[0].trait_name, "Ord")

    def test_queries_alias_constrained_scheme(self) -> None:
        """Verify instantiating a constrained scheme preserves its constraint."""
        probe = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Ord", "dual", type_link_old.Var("x"))
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                bindings=(
                    _binding("probe", probe),
                    _binding("copy", type_link_old.Var("probe")),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "copy")
        self.assertEqual(len(scheme.constraints), 1)

    def test_resolve_matches_repeated_pattern_variable(self) -> None:
        """Verify a repeated pattern variable matches only identical arguments."""
        impl = type_link_old.TraitImpl(
            "Eq", type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("a")))
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        target = type_link_old.TCon("Pair", (Int, Int))
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", target), impl)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TCon("Pair", (Int, Bool))
            )

    def test_resolve_matches_function_head(self) -> None:
        """Verify function-shaped implementation heads match structurally."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TFun(Int, Int))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", type_link_old.TFun(Int, Int)), impl
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", type_link_old.TFun(Int, Bool))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", Int)

    def test_resolve_matches_record_head(self) -> None:
        """Verify record-shaped implementation heads match structurally."""
        record = type_link_old.TRecord((("a", Int),))
        impl = type_link_old.TraitImpl("Eq", record)
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        self.assertEqual(self.sut.resolve_trait_impl("a", "Eq", record), impl)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TRecord((("b", Int),))
            )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", Int)

    def test_resolve_rejects_projection_headed_targets(self) -> None:
        """Verify projection targets that do not normalize cannot be resolved."""
        projection = type_link_old.TProj(Int, "Base", "Assoc")
        impl = type_link_old.TraitImpl("Eq", projection)
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", projection)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TProj(Int, "Other", "Assoc")
            )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "Eq", Int)

    def test_resolve_normalizes_projection_headed_impl(self) -> None:
        """Verify a projection-headed implementation matching a normalized target."""
        assoc_trait = type_link_old.TraitDef("Assoc", "a", (), (), ("Item",))
        assoc_impl = type_link_old.TraitImpl("Assoc", Int, (), (("Item", Int),))
        eq_impl = type_link_old.TraitImpl(
            "Eq", type_link_old.TProj(Int, "Assoc", "Item")
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(assoc_trait, _eq_trait()),
                impls=(assoc_impl, eq_impl),
            )
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", Int), eq_impl
        )

    def test_unify_constructor_name_mismatch_raises(self) -> None:
        """Verify unifying distinct constructors raises a type error."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "same", (type_link_old.TVar("a"), type_link_old.TVar("a")), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq",
                            "same",
                            type_link_old.Lit("Int"),
                            (type_link_old.Lit("Bool"),),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_constructor_arity_mismatch_raises(self) -> None:
        """Verify unifying constructors of different arities raises a type error."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "pair", (), type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("a")))
                ),
                type_link_old.MethodSig(
                    "use",
                    (type_link_old.TCon("Pair", (type_link_old.TVar("a"),)),),
                    Bool,
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "pair",
                        type_link_old.TraitMethodCall("Eq", "pair", type_link_old.Lit("Int")),
                    ),
                    _binding(
                        "use",
                        type_link_old.TraitMethodCall(
                            "Eq", "use", type_link_old.Var("pair"), (type_link_old.Var("pair"),)
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_constructor_argument_mismatch_raises(self) -> None:
        """Verify unifying constructor arguments of different types raises a type error."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "pair", (), type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("a")))
                ),
                type_link_old.MethodSig(
                    "use",
                    (type_link_old.TCon("Pair", (Bool, Bool)),),
                    Bool,
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "pair",
                        type_link_old.TraitMethodCall("Eq", "pair", type_link_old.Lit("Int")),
                    ),
                    _binding(
                        "use",
                        type_link_old.TraitMethodCall(
                            "Eq", "use", type_link_old.Lit("Int"), (type_link_old.Var("pair"),)
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_function_against_non_function_raises(self) -> None:
        """Verify unifying a function with a non-function raises a type error."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig("take", (Bool,), Bool),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq",
                            "take",
                            type_link_old.Lit("Int"),
                            (type_link_old.Lam("x", type_link_old.Var("x")),),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_function_parameter_mismatch_raises(self) -> None:
        """Verify unifying functions with mismatched parameters raises a type error."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig("make", (), type_link_old.TFun(Int, Bool)),
                type_link_old.MethodSig(
                    "take", (type_link_old.TFun(Bool, Int),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "make",
                        type_link_old.TraitMethodCall("Eq", "make", type_link_old.Lit("Int")),
                    ),
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq", "take", type_link_old.Var("make"), (type_link_old.Var("make"),)
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_record_against_non_record_raises(self) -> None:
        """Verify unifying a record with a non-record raises a type error."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (type_link_old.MethodSig("take", (Bool,), Bool),),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq",
                            "take",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.Record((("a", type_link_old.Lit("Int")),)),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_record_field_set_mismatch_raises(self) -> None:
        """Verify records with different field names do not unify."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "take", (type_link_old.TRecord((("a", Int),)),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq",
                            "take",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.Record((("b", type_link_old.Lit("Int")),)),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_record_field_type_mismatch_raises(self) -> None:
        """Verify corresponding record fields must unify."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "take", (type_link_old.TRecord((("a", Bool),)),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq",
                            "take",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.Record((("a", type_link_old.Lit("Int")),)),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_projection_against_concrete_raises(self) -> None:
        """Verify a projection does not unify with a concrete type."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "item", (), type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Missing")
                ),
                type_link_old.MethodSig("take", (Bool,), Bool),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "item",
                        type_link_old.TraitMethodCall("Eq", "item", type_link_old.Lit("Int")),
                    ),
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq", "take", type_link_old.Lit("Int"), (type_link_old.Var("item"),)
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_projection_name_mismatch_raises(self) -> None:
        """Verify projections with different names do not unify."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "item", (), type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Missing")
                ),
                type_link_old.MethodSig(
                    "take", (type_link_old.TProj(Int, "Other", "Missing"),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "item",
                        type_link_old.TraitMethodCall("Eq", "item", type_link_old.Lit("Int")),
                    ),
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq", "take", type_link_old.Lit("Int"), (type_link_old.Var("item"),)
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_occurs_check_rejects_infinite_type(self) -> None:
        """Verify self-application is rejected by the occurs check."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "selfapp",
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

    def test_mutually_recursive_bindings_form_one_component(self) -> None:
        """Verify mutually recursive bindings generalize as one component."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding("left", type_link_old.Var("right")),
                    _binding("right", type_link_old.Var("left")),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "left").quantified,
            self.sut.query_binding_type("a", "right").quantified,
        )

    def test_binding_dependencies_form_shared_components(self) -> None:
        """Verify dependencies are inferred before the bindings that reference them."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "middle_b",
                        type_link_old.TraitMethodCall(
                            "Eq", "same", type_link_old.Lit("Int")
                        ),
                    ),
                    _binding(
                        "middle_c",
                        type_link_old.TraitMethodCall(
                            "Eq", "same", type_link_old.Lit("Int")
                        ),
                    ),
                    _binding(
                        "top",
                        type_link_old.Record(
                            (
                                ("b", type_link_old.Var("middle_b")),
                                ("c", type_link_old.Var("middle_c")),
                            )
                        ),
                    ),
                ),
                traits=(
                    type_link_old.TraitDef(
                        "Eq",
                        "a",
                        (),
                        (type_link_old.MethodSig("same", (), type_link_old.TVar("a")),),
                        (),
                    ),
                ),
                impls=(_eq_impl(Int),),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_checked_module_alpha_normalizes_varied_impl_heads(self) -> None:
        """Verify implementation heads of every shape enter the signature digest."""
        traits = (
            type_link_old.TraitDef("Con", "a", (), (), ()),
            type_link_old.TraitDef("Fun", "a", (), (), ()),
            type_link_old.TraitDef("Rec", "a", (), (), ()),
            type_link_old.TraitDef("Proj", "x", (), (), ("Item",)),
        )
        impls = (
            type_link_old.TraitImpl(
                "Con", type_link_old.TCon("Pair", (type_link_old.TVar("a"),))
            ),
            type_link_old.TraitImpl(
                "Fun",
                type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TVar("a")),
            ),
            type_link_old.TraitImpl(
                "Rec", type_link_old.TRecord((("f", type_link_old.TVar("a")),))
            ),
            type_link_old.TraitImpl(
                "Proj",
                type_link_old.TProj(type_link_old.TVar("x"), "Proj", "Item"),
                (),
                (("Item", Int),),
            ),
        )
        self.sut.register_module(_module("a", traits=traits, impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))


    def test_trait_impl_change_forces_transitive_dependents(self) -> None:
        """Verify a trait implementation change re-checks all transitive dependents."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                impls=(_eq_impl(Int),),
                bindings=(_binding("x", type_link_old.Lit("Int")),),
            )
        )
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("y", type_link_old.Lit("Int")),))
        )
        self.sut.register_module(
            _module("c", imports=("b",), bindings=(_binding("z", type_link_old.Lit("Int")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                impls=(_eq_impl(Bool),),
                bindings=(_binding("x", type_link_old.Lit("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))  # [slug:edge.type_link_old_impl.check_closure_change_forces_recheck] [slug:edge.type_link_old.check_trait_change_breaks_cutoff]

    def test_batch_removal_with_unrelated_survivor(self) -> None:
        """Verify a removal skips survivors that do not import the removed module."""
        self.sut.register_module(_module("gone"))
        self.sut.register_module(_module("kept"))
        report = self.sut.apply_workspace_batch((), ("gone",))
        self.assertEqual(self.sut.module_ids(), ("kept",))
        self.assertEqual(report.checked_modules, ("kept",))
        self.assertEqual(report.skipped_modules, ())

    def test_resolve_function_head_parameter_mismatch(self) -> None:
        """Verify function heads with mismatched parameters do not match."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TFun(Int, Int))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TFun(Bool, Bool)
            )

    def test_resolve_record_head_field_type_mismatch(self) -> None:
        """Verify record heads with mismatched field types do not match."""
        impl = type_link_old.TraitImpl("Eq", type_link_old.TRecord((("a", Int),)))
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TRecord((("a", Bool),))
            )

    def test_projection_scans_multiple_assoc_bindings(self) -> None:
        """Verify projection queries tolerate multiple associated bindings."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "other", (), type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Other")
                ),
            ),
            ("Item", "Other"),
        )
        impl = type_link_old.TraitImpl(
            "Eq", Int, (), (("Item", Int), ("Other", Bool))
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(impl,),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall("Eq", "other", type_link_old.Lit("Int")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertIn(
            self.sut.query_binding_type("a", "probe").body,
            (Bool, type_link_old.TProj(Int, "Eq", "Other")),
        )

    def test_unify_constructor_arguments_succeed(self) -> None:
        """Verify constructor arguments unify pairwise."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "pair",
                    (),
                    type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("a"))),
                ),
                type_link_old.MethodSig(
                    "use", (type_link_old.TCon("Pair", (Int, Int)),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "pair",
                        type_link_old.TraitMethodCall("Eq", "pair", type_link_old.Lit("Int")),
                    ),
                    _binding(
                        "use",
                        type_link_old.TraitMethodCall(
                            "Eq", "use", type_link_old.Lit("Int"), (type_link_old.Var("pair"),)
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "use").body, Bool)

    def test_unify_record_fields_succeed(self) -> None:
        """Verify corresponding record fields unify successfully."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "take", (type_link_old.TRecord((("a", Int),)),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq",
                            "take",
                            type_link_old.Lit("Int"),
                            (
                                type_link_old.Record((("a", type_link_old.Lit("Int")),)),
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_unify_projections_succeed(self) -> None:
        """Verify projections with the same name unify through their targets."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "item", (), type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Missing")
                ),
                type_link_old.MethodSig(
                    "take", (type_link_old.TProj(Int, "Eq", "Missing"),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "item",
                        type_link_old.TraitMethodCall("Eq", "item", type_link_old.Lit("Int")),
                    ),
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq", "take", type_link_old.Lit("Int"), (type_link_old.Var("item"),)
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_non_overlapping_impls_are_coherent(self) -> None:
        """Verify distinct implementation heads do not overlap."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                impls=(_eq_impl(Int), _eq_impl(Bool)),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_check_empty_module_reports_zero_bindings(self) -> None:
        """Verify an empty module checks successfully with zero bindings."""
        self.sut.register_module(_module("a"))
        report = self.sut.check_workspace()  # [slug:edge.type_link_old.check_empty_module]
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.total_bindings, 0)

    def test_check_early_cutoff_skips_transitive_dependents(self) -> None:
        """Verify an alpha-equivalent update skips dependents several hops away."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(_binding("id", type_link_old.Lam("x", type_link_old.Var("x"))),),
            )
        )
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("copy", type_link_old.Var("id")),))
        )
        self.sut.register_module(
            _module("c", imports=("b",), bindings=(_binding("again", type_link_old.Var("copy")),))
        )
        self.sut.check_workspace()
        dependent_counts = (
            self.sut.recheck_count("b"),
            self.sut.recheck_count("c"),
        )
        self.sut.update_module(
            _module(
                "a",
                bindings=(_binding("id", type_link_old.Lam("z", type_link_old.Var("z"))),),
            )
        )
        report = self.sut.check_workspace()  # [slug:edge.type_link_old.check_early_cutoff_transitive_skip]
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b", "c"))
        self.assertEqual(
            (self.sut.recheck_count("b"), self.sut.recheck_count("c")),
            dependent_counts,
        )

    def test_check_trait_declaration_change_forces_dependents(self) -> None:
        """Verify a trait declaration change re-checks all transitive dependents."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(),),
                bindings=(_binding("x", type_link_old.Lit("Int")),),
            )
        )
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_binding("y", type_link_old.Var("x")),))
        )
        self.sut.register_module(
            _module("c", imports=("b",), bindings=(_binding("z", type_link_old.Var("y")),))
        )
        self.sut.check_workspace()
        renamed = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (type_link_old.MethodSig("equal", (), type_link_old.TVar("a")),),
            (),
        )
        self.sut.update_module(
            _module(
                "a",
                traits=(renamed,),
                bindings=(_binding("x", type_link_old.Lit("Int")),),
            )
        )
        report = self.sut.check_workspace()  # [slug:edge.type_link_old_impl.check_traitdecl_change_forces_dependents]
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(self.sut.query_binding_type("c", "z").body, Int)

    def test_check_midpass_failure_preserves_prior_certified_state(self) -> None:
        """Verify a mid-pass failure discards staged increments of earlier modules."""
        self.sut.register_module(
            _module("a", bindings=(_binding("value", type_link_old.Lit("Int")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _module("a", bindings=(_binding("value", type_link_old.Lit("Bool")),))
        )
        self.sut.register_module(
            _module("b", bindings=(_binding("bad", type_link_old.Var("missing")),))
        )
        prior_count = self.sut.recheck_count("a")
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:edge.type_link_old_impl.check_midpass_rollback_preserves_prior]
            self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("a"), prior_count)  # [slug:edge.type_link_old.check_failure_preserves_prior_certified]
        self.assertFalse(self.sut.is_module_checked("a"))
        self.sut.update_module(
            _module("b", bindings=(_binding("bad", type_link_old.Lit("Int")),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "value").body, Bool)

    def test_query_after_update_raises_until_rechecked(self) -> None:
        """Verify an update invalidates the certified snapshot for queries."""
        self.sut.register_module(
            _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "x").body, Int)
        self.sut.update_module(
            _module("a", bindings=(_binding("x", type_link_old.Lit("Bool")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:edge.type_link_old_impl.query_invalidated_after_update]
            self.sut.query_binding_type("a", "x")
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "x").body, Bool)  # [slug:type_link_old.query.ok]

    def test_query_is_alpha_stable_across_repeated_calls(self) -> None:
        """Verify repeated queries return canonical t0, t1 pre-order schemes."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "pick",
                        type_link_old.Lam(
                            "x",
                            type_link_old.Lam("y", type_link_old.Var("x")),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        first = self.sut.query_binding_type("a", "pick")  # [slug:edge.type_link_old.query_alpha_stable]
        second = self.sut.query_binding_type("a", "pick")
        self.assertEqual(first, second)
        self.assertEqual(first.quantified, ("t0", "t1"))
        self.assertEqual(
            first.body,
            type_link_old.TFun(
                type_link_old.TVar("t0"),
                type_link_old.TFun(type_link_old.TVar("t1"), type_link_old.TVar("t0")),
            ),
        )

    def test_query_monomorphic_scheme_has_no_quantifiers(self) -> None:
        """Verify a monomorphic binding returns empty quantifier and constraint tuples."""
        self.sut.register_module(
            _module("a", bindings=(_binding("x", type_link_old.Lit("Int")),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "x")  # [slug:edge.type_link_old.query_monomorphic_scheme]
        self.assertEqual(scheme.quantified, ())
        self.assertEqual(scheme.constraints, ())

    def test_resolve_after_update_uses_visible_closure(self) -> None:
        """Verify resolution still works after a dependent module is invalidated."""
        impl = _eq_impl(Int)
        base = _module(
            "base", traits=(_eq_trait(),), impls=(impl,)
        )
        self.sut.register_module(base)
        self.sut.register_module(_module("consumer", imports=("base",)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "base",
                traits=(_eq_trait(),),
                impls=(impl,),
                bindings=(_binding("v", type_link_old.Lit("Int")),),
            )
        )
        self.assertFalse(self.sut.is_module_checked("consumer"))
        self.assertEqual(
            self.sut.resolve_trait_impl("consumer", "Eq", Int), impl
        )  # [slug:edge.type_link_old_impl.resolve_before_recheck_uses_closure]

    def test_resolve_ignores_sibling_branch_impls(self) -> None:
        """Verify resolution ignores impls outside the queried transitive closure."""
        base = _module("base", traits=(_eq_trait(),))
        left = _module(
            "left", imports=("base",), impls=(_eq_impl(Int),)
        )
        right = _module("right", imports=("base",))
        child = _module("child", imports=("left",))
        for module in (base, left, right, child):
            self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old_impl.resolve_excludes_sibling_branch_impls]
            self.sut.resolve_trait_impl("right", "Eq", Int)
        self.assertEqual(
            self.sut.resolve_trait_impl("child", "Eq", Int), _eq_impl(Int)
        )  # [slug:edge.type_link_old.resolve_visibility_closure_boundary]

    def test_resolve_normalizes_associated_type_projection(self) -> None:
        """Verify resolution normalizes projections and matches variable heads."""
        assoc_trait = type_link_old.TraitDef(
            "Assoc", "a", (), (type_link_old.MethodSig("item", (), type_link_old.TVar("a")),), ("Item",)
        )
        assoc_impl = type_link_old.TraitImpl(
            "Assoc", Int, (), (("Item", Int),)
        )
        eq_impl = _eq_impl(type_link_old.TVar("x"))
        self.sut.register_module(
            _module(
                "a",
                traits=(assoc_trait, _eq_trait()),
                impls=(assoc_impl, eq_impl),
            )
        )
        normalized_target = type_link_old.TProj(Int, "Assoc", "Item")
        self.assertEqual(
            self.sut.resolve_trait_impl("a", "Eq", normalized_target), eq_impl
        )  # [slug:edge.type_link_old.resolve_associated_type_requires_normalization]
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TProj(type_link_old.TVar("q"), "Assoc", "Item")
            )

    def test_resolve_rejects_unnormalized_projection_on_concrete_target(self) -> None:
        """Verify a projection lacking an associated binding does not resolve."""
        assoc_trait = type_link_old.TraitDef("Assoc", "a", (), (), ())
        assoc_impl = type_link_old.TraitImpl("Assoc", Int)
        eq_impl = _eq_impl(type_link_old.TVar("x"))
        self.sut.register_module(
            _module(
                "a",
                traits=(assoc_trait, _eq_trait()),
                impls=(assoc_impl, eq_impl),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old.resolve_associated_type_requires_normalization]
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TProj(Int, "Assoc", "Item")
            )

    def test_coherence_overlap_after_freshening_heads(self) -> None:
        """Verify variable-bearing impl heads are freshened before overlap checks."""
        base = _module("base", traits=(_eq_trait(),))
        first = _module(
            "first",
            imports=("base",),
            type_decls=("Pair",),
            impls=(
                type_link_old.TraitImpl(
                    "Eq", type_link_old.TCon("Pair", (type_link_old.TVar("a"),))
                ),
            ),
        )
        second = _module(
            "second",
            imports=("base",),
            type_decls=("Pair",),
            impls=(
                type_link_old.TraitImpl(
                    "Eq", type_link_old.TCon("Pair", (type_link_old.TVar("b"),))
                ),
            ),
        )
        consumer = _module("consumer", imports=("first", "second"))
        for module in (base, first, second, consumer):
            self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old_impl.coherence_overlap_after_freshening]
            self.sut.check_workspace()

    def test_coherence_missing_assoc_binding_rolls_back_batch(self) -> None:
        """Verify a missing associated binding fails the staged coherence pass."""
        base = _module(
            "base",
            traits=(
                type_link_old.TraitDef("Eq", "a", (), (), ("Item",)),
            ),
        )
        invalid = _module(
            "impl",
            imports=("base",),
            impls=(type_link_old.TraitImpl("Eq", Int),),
        )
        before = self._state_snapshot()
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old_impl.coherence_missing_assoc_binding_rollback]
            self.sut.apply_workspace_batch((base, invalid))
        self.assertEqual(self._state_snapshot(), before)

    def test_update_cycle_does_not_invalidate_dependents(self) -> None:
        """Verify a rejected self-closure cycle leaves dependents certified."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        count = self.sut.recheck_count("b")
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:edge.type_link_old_impl.update_self_closure_cycle_no_invalidate]
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("b"), count)




    def test_resolve_projection_head_assoc_mismatch_raises(self) -> None:
        """Verify projection heads differing in associated name do not match."""
        impl = type_link_old.TraitImpl(
            "Eq", type_link_old.TProj(Int, "T", "A")
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "a", "Eq", type_link_old.TProj(Int, "T", "B")
            )

    def test_occurs_check_rejects_record_self_containment(self) -> None:
        """Verify a record containing its own recursive binding is rejected."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding(
                        "bad",
                        type_link_old.Record((("f", type_link_old.Var("bad")),)),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unify_projection_assoc_mismatch_raises(self) -> None:
        """Verify projections with different associated names do not unify."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "item", (), type_link_old.TProj(type_link_old.TVar("a"), "Eq", "Missing")
                ),
                type_link_old.MethodSig(
                    "take", (type_link_old.TProj(Int, "Eq", "Other"),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(_eq_impl(type_link_old.TVar("a")),),
                bindings=(
                    _binding(
                        "item",
                        type_link_old.TraitMethodCall("Eq", "item", type_link_old.Lit("Int")),
                    ),
                    _binding(
                        "probe",
                        type_link_old.TraitMethodCall(
                            "Eq", "take", type_link_old.Lit("Int"), (type_link_old.Var("item"),)
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()


    def test_batch_total_bindings_counts_skipped_modules(self) -> None:
        """Verify a batch counts exported bindings skipped by early cutoff."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding("x", type_link_old.Lit("Int")),
                    _binding("y", type_link_old.Lit("Bool")),
                ),
            )
        )
        self.sut.register_module(
            _module("b", bindings=(_binding("z", type_link_old.Lit("Int")),))
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((), ("b",))  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 2)

    def test_impl_bound_duplicate_record_is_rejected(self) -> None:
        """Verify implementation bound targets reject duplicate record fields."""
        duplicate = type_link_old.TRecord((("a", Int), ("a", Bool)))
        impl = type_link_old.TraitImpl(
            "Eq", Int, (type_link_old.TraitConstraint("Eq", duplicate),)
        )
        self.sut.register_module(_module("a", traits=(_eq_trait(),), impls=(impl,)))
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:edge.type_link_old_impl.coherence_duplicate_record_fields]
            self.sut.check_workspace()


    def test_trait_method_call_with_self_typed_argument(self) -> None:
        """Verify dispatch unifies a variable receiver with its own argument type."""
        trait = type_link_old.TraitDef(
            "Eq",
            "a",
            (),
            (
                type_link_old.MethodSig(
                    "same", (type_link_old.TVar("a"),), Bool
                ),
            ),
            (),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                bindings=(
                    _binding(
                        "probe",
                        type_link_old.Lam(
                            "x",
                            type_link_old.TraitMethodCall(
                                "Eq",
                                "same",
                                type_link_old.Var("x"),
                                (type_link_old.Var("x"),),
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "probe")
        self.assertEqual(len(scheme.constraints), 1)


    def test_projection_headed_supertrait_impl_entails(self) -> None:
        """Verify projection-headed implementations satisfy supertrait entailment."""
        projection = type_link_old.TProj(Int, "Base", "Assoc")
        eq_impl = type_link_old.TraitImpl("Eq", projection)
        ord_impl = type_link_old.TraitImpl("Ord", projection)
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(eq_impl, ord_impl),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_projection_headed_supertrait_trait_mismatch_rejected(self) -> None:
        """Verify projection-headed supertrait impls with different traits are rejected."""
        eq_impl = type_link_old.TraitImpl("Eq", type_link_old.TProj(Int, "Other", "Assoc"))
        ord_impl = type_link_old.TraitImpl("Ord", type_link_old.TProj(Int, "Base", "Assoc"))
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(eq_impl, ord_impl),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_projection_headed_supertrait_assoc_mismatch_rejected(self) -> None:
        """Verify projection-headed supertrait impls with different assoc names are rejected."""
        eq_impl = type_link_old.TraitImpl("Eq", type_link_old.TProj(Int, "Base", "Other"))
        ord_impl = type_link_old.TraitImpl("Ord", type_link_old.TProj(Int, "Base", "Assoc"))
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(eq_impl, ord_impl),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_missing_supertrait_impl_is_rejected(self) -> None:
        """Verify an implementation without a matching supertrait impl is rejected."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(_ord_impl(Int),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_non_matching_supertrait_head_is_rejected(self) -> None:
        """Verify a supertrait impl with a different head does not satisfy entailment."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(_ord_impl(Int), _eq_impl(Bool)),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_unentailed_supertrait_bounds_are_rejected(self) -> None:
        """Verify supertrait impl bounds must be entailed by the implementation bounds."""
        eq_impl = type_link_old.TraitImpl(
            "Eq",
            Int,
            (type_link_old.TraitConstraint("Ord", Bool),),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(_ord_impl(Int), eq_impl),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_supertrait_entailment_via_assumed_supertrait_bound(self) -> None:
        """Verify an assumed bound entails its own supertrait requirement."""
        eq_impl = type_link_old.TraitImpl(
            "Eq", Int, (type_link_old.TraitConstraint("Eq", Int),)
        )
        ord_impl = type_link_old.TraitImpl(
            "Ord", Int, (type_link_old.TraitConstraint("Ord", Int),)
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait()),
                impls=(eq_impl, ord_impl),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_supertrait_assumed_bounds_scan_unrelated_and_mismatched(self) -> None:
        """Verify assumed bounds that do not match fall through to impl discharge."""
        other_trait = type_link_old.TraitDef("Other", "a", (), (), ())
        eq_impl = type_link_old.TraitImpl(
            "Eq", Int, (type_link_old.TraitConstraint("Eq", Int),)
        )
        ord_impl = type_link_old.TraitImpl(
            "Ord",
            Int,
            (
                type_link_old.TraitConstraint("Other", Int),
                type_link_old.TraitConstraint("Eq", Bool),
            ),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_eq_trait(), _ord_trait(), other_trait),
                impls=(eq_impl, ord_impl),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:41:01Z
# LAST_CHANGED: 2026-11-20T22:40:09Z
# CHANGES:
# - [2026-11-20T22:40:09Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:40:09Z
# CROSS_QA_AUDIT: 2026-11-20T22:41:01Z
# QA_AUDIT: 2026-11-20T22:40:09Z
# TEST_REQ_AUDIT: 2026-11-20T22:40:14Z
# --- END AUTOFAB METADATA ---

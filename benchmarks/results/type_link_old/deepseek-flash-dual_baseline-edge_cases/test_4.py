"""Unit tests for the incremental type linker implementation."""

from __future__ import annotations

import unittest
from typing import cast
from support.lib.lifecycle import LifecycleTestCase
from type_link_old.lib_a import type_link_old_impl
from type_link_old.lib_a.type_link_old import (
    App,
    BindingDef,
    DuplicateModuleError,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    MethodSig,
    MissingImportError,
    ModuleDef,
    ModuleDependencyCycleError,
    Record,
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
    TypeLinker,
    TypeTerm,
    UnknownModuleError,
    Var,
)


def _module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[TraitDef, ...] = (),
    impls: tuple[TraitImpl, ...] = (),
    bindings: tuple[BindingDef, ...] = (),
) -> ModuleDef:
    return ModuleDef(module_id, imports, type_decls, traits, impls, bindings)


def _binding(name: str, expr: object) -> BindingDef:
    return BindingDef(name, cast(Expr, expr))


def _trait(
    name: str,
    supertraits: tuple[str, ...] = (),
    methods: tuple[MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
    type_param: str = "t",
) -> TraitDef:
    return TraitDef(name, type_param, supertraits, methods, assoc_types)


def _impl(
    trait_name: str,
    head: TypeTerm,
    bounds: tuple[TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, TypeTerm], ...] = (),
) -> TraitImpl:
    return TraitImpl(trait_name, head, bounds, assoc_bindings)


class TypeLinkerImplTest(LifecycleTestCase):
    """Contract tests for the incremental type linker service."""

    target = type_link_old_impl

    # [slug:edge.type_link_old.module_ids_empty_workspace] [slug:type_link_old_impl.register.init_state]
    def test_fresh_workspace_has_no_modules(self) -> None:
        """Verify a new workspace exposes no registered identifiers."""
        self.assertEqual(list(self.sut.module_ids()), [])

    # [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_ok_isolated] [slug:edge.type_link_old_impl.register_initial_zero_recheck] [slug:type_link_old_impl.register.init_state]
    def test_register_module_records_unchecked_state(self) -> None:
        """Verify registration stores the definition as unchecked with a zero counter."""
        module = _module("a", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(module)
        self.assertEqual(list(self.sut.module_ids()), ["a"])
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)
        self.assertEqual(self.sut.get_module("a"), module)

    # [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_ok_isolated]
    def test_register_second_module_preserves_first(self) -> None:
        """Verify registering another module leaves existing records untouched."""
        first = _module("a")
        second = _module("b", imports=("a",))
        self.sut.register_module(first)
        self.sut.register_module(second)
        self.assertEqual(set(self.sut.module_ids()), {"a", "b"})
        self.assertEqual(self.sut.get_module("a"), first)

    # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate_no_mutation]
    def test_register_duplicate_raises(self) -> None:
        """Verify a duplicate identifier raises without replacing the definition."""
        module = _module("a", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(module)
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(_module("a", bindings=(_binding("y", Lit("Bool")),)))
        self.assertEqual(self.sut.get_module("a"), module)

    # [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_import_cycle] [slug:edge.type_link_old_impl.self_and_mutual_cycle_rejected]
    def test_register_self_import_raises_cycle(self) -> None:
        """Verify a module importing itself is rejected as a cycle."""
        with self.assertRaises(ModuleDependencyCycleError) as raised:
            self.sut.register_module(_module("a", imports=("a",)))
        self.assertIn("a", raised.exception.cycle)
        self.assertEqual(list(self.sut.module_ids()), [])

    # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_duplicate_imports_allowed]
    def test_register_missing_and_duplicate_imports(self) -> None:
        """Verify missing imports fail while repeated existing imports are accepted."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(MissingImportError):
            self.sut.register_module(_module("b", imports=("a", "missing")))
        self.sut.register_module(_module("c", imports=("a", "a")))
        self.assertEqual(set(self.sut.module_ids()), {"a", "c"})

    # [slug:edge.type_link_old.register_empty_module] [slug:type_link_old.register.ok]
    def test_register_empty_module_is_unchecked(self) -> None:
        """Verify an empty module registers as unchecked with no exported bindings."""
        self.sut.register_module(_module("empty"))
        self.assertFalse(self.sut.is_module_checked("empty"))
        self.assertEqual(self.sut.recheck_count("empty"), 0)

    # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_no_implicit_register]
    def test_update_unknown_raises_without_registering(self) -> None:
        """Verify updating an absent module never implicitly registers it."""
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(_module("ghost"))
        self.assertEqual(list(self.sut.module_ids()), [])

    # [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import_preserves_prior] [slug:edge.type_link_old_impl.update_error_no_invalidation] [slug:type_link_old_impl.update.preserve_on_error]
    def test_update_missing_import_preserves_prior(self) -> None:
        """Verify a failed import validation preserves definition and check state."""
        original = _module("a", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(original)
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.update_module(_module("a", imports=("missing",)))
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertTrue(self.sut.is_module_checked("b"))

    # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_cycle_multihop_rollback] [slug:edge.type_link_old_impl.update_cycle_preserve_checked_state] [slug:type_link_old_impl.inv.acyclic_dag]
    def test_update_cycle_rolls_back(self) -> None:
        """Verify an update closing a cycle reports the cycle and rolls back."""
        original = _module("a", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(original)
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(ModuleDependencyCycleError) as raised:
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertGreaterEqual(len(raised.exception.cycle), 3)
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertIn("a", report.skipped_modules)
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_diamond_invalidation] [slug:type_link_old_impl.inv.acyclic_dag]
    def test_update_invalidates_transitive_diamond(self) -> None:
        """Verify a diamond of dependents is invalidated through both paths."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Var("a.x")),)))
        self.sut.register_module(_module("c", imports=("a",), bindings=(_binding("z", Var("a.x")),)))
        self.sut.register_module(
            _module("d", imports=("b", "c"), bindings=(_binding("w", Var("b.y")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("c"))
        self.assertFalse(self.sut.is_module_checked("d"))

    # [slug:edge.type_link_old_impl.update_invalidates_only_dependents]
    def test_update_invalidates_only_dependents(self) -> None:
        """Verify unrelated modules remain certified after an update."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("other", bindings=(_binding("q", Lit("Bool")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertTrue(self.sut.is_module_checked("other"))

    # [slug:edge.type_link_old_impl.update_empty_definition_invalidates] [slug:type_link_old.check.type_error]
    def test_update_empty_definition_invalidates_dependent(self) -> None:
        """Verify removing exported bindings makes dependents fail re-checking."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a"))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))

    # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown_idempotent_error] [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_leaf_resets_state]
    def test_remove_unknown_and_leaf(self) -> None:
        """Verify removing an absent module errors and a leaf clears its state."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.remove_module("a")
        self.assertEqual(list(self.sut.module_ids()), [])
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("a")

    # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported_blocked]
    def test_remove_imported_module_is_blocked(self) -> None:
        """Verify a module still imported by a survivor cannot be removed."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(MissingImportError) as raised:
            self.sut.remove_module("a")
        self.assertEqual(raised.exception.module_id, "b")
        self.assertEqual(raised.exception.missing_import, "a")
        self.assertIn("a", self.sut.module_ids())
        self.assertTrue(self.sut.is_module_checked("a"))

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_failure_atomic]
    def test_batch_unknown_removal_is_atomic(self) -> None:
        """Verify an unknown removal aborts the batch without applying upserts."""
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch((_module("b"),), removals=("missing",))
        self.assertEqual(list(self.sut.module_ids()), [])

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old_impl.batch_duplicate_removal_ids]
    def test_batch_duplicate_removal_fails(self) -> None:
        """Verify removing the same module twice fails on the second occurrence."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch((), removals=("a", "a"))
        self.assertIn("a", self.sut.module_ids())

    # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import_atomic]
    def test_batch_missing_import_is_atomic(self) -> None:
        """Verify a missing import aborts the staged batch."""
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((_module("c", imports=("missing",)),))
        self.assertEqual(list(self.sut.module_ids()), [])

    # [slug:edge.type_link_old.remove_then_import_same_batch] [slug:edge.type_link_old_impl.batch_removal_before_upsert]
    def test_batch_removal_before_upsert(self) -> None:
        """Verify an upsert importing a module removed in the same batch fails."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((_module("c", imports=("a",)),), removals=("a",))
        self.assertIn("a", self.sut.module_ids())
        self.assertNotIn("c", self.sut.module_ids())

    # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag]
    def test_batch_cycle_rolls_back(self) -> None:
        """Verify a batch that closes a cycle commits nothing."""
        with self.assertRaises(ModuleDependencyCycleError) as raised:
            self.sut.apply_workspace_batch(
                (_module("a", imports=("b",)), _module("b", imports=("a",)))
            )
        self.assertIn("a", raised.exception.cycle)
        self.assertEqual(list(self.sut.module_ids()), [])

    # [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.batch_coherence_atomic] [slug:type_link_old_impl.inv.coherence]
    def test_batch_coherence_error_is_atomic(self) -> None:
        """Verify a coherence failure discards every staged upsert."""
        bad = _module("bad", impls=(_impl("Foreign", TCon("Int")),))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((_module("good"), bad))
        self.assertEqual(list(self.sut.module_ids()), [])

    # [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_type_error_atomic]
    def test_batch_type_error_is_atomic(self) -> None:
        """Verify a type error discards otherwise valid staged upserts."""
        good = _module("good", bindings=(_binding("x", Lit("Int")),))
        bad = _module("bad", bindings=(_binding("y", App(Lit("Int"), Lit("Int"))),))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((good, bad))
        self.assertEqual(list(self.sut.module_ids()), [])

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_commit_report_consistency]
    def test_batch_commit_report_is_consistent(self) -> None:
        """Verify a committed batch reports checked modules and binding totals."""
        report = self.sut.apply_workspace_batch(
            (_module("a", bindings=(_binding("x", Lit("Int")),)),)
        )
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 1)
        self.assertTrue(self.sut.is_module_checked("a"))

    # [slug:edge.type_link_old.batch_remove_upsert_same_id] [slug:edge.type_link_old_impl.batch_remove_and_readd_same_id]
    def test_batch_remove_and_readd_same_module(self) -> None:
        """Verify removing then re-adding an identifier gives a fresh registration."""
        module = _module("a", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(module)
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((module,), removals=("a",))
        self.assertEqual(report.checked_modules, ("a",))
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:edge.type_link_old_impl.batch_duplicate_upsert_ids]
    def test_batch_duplicate_upsert_keeps_last(self) -> None:
        """Verify duplicate upsert identifiers commit only the last definition."""
        first = _module("dup", bindings=(_binding("x", Lit("Int")),))
        second = _module("dup", bindings=(_binding("y", Lit("Bool")),))
        report = self.sut.apply_workspace_batch((first, second))
        self.assertEqual(report.checked_modules, ("dup",))
        self.assertEqual(self.sut.get_module("dup"), second)

    # [slug:edge.type_link_old_impl.batch_empty_empty_workspace]
    def test_batch_empty_workspace(self) -> None:
        """Verify an empty batch over an empty workspace reports nothing."""
        report = self.sut.apply_workspace_batch(())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)

    # [slug:edge.type_link_old.batch_empty_early_cutoff] [slug:type_link_old.batch.commit_ok]
    def test_batch_empty_skips_certified_modules(self) -> None:
        """Verify an empty batch reports certified modules as skipped."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Lit("Bool")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a", "b"))
        self.assertEqual(report.total_bindings, 2)

    # [slug:edge.type_link_old.batch_signature_identical_skip] [slug:edge.type_link_old_impl.batch_commit_counter_precision] [slug:type_link_old_impl.check.early_cutoff] [slug:type_link_old.check.early_cutoff]
    def test_batch_identical_signature_skips_dependents(self) -> None:
        """Verify an unchanged exported signature skips downstream dependents."""
        module = _module("a", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(module)
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Var("a.x")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((module,))
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("b"), 1)
        self.assertEqual(report.total_bindings, 1)

    # [slug:edge.type_link_old_impl.batch_late_failure_no_partial_counters] [slug:edge.type_link_old_impl.batch_failure_leaves_all_untouched]
    def test_batch_late_failure_preserves_counters(self) -> None:
        """Verify a late batch failure leaves earlier upserts uncommitted."""
        self.sut.register_module(_module("base", bindings=(_binding("x", Lit("Int")),)))
        self.sut.check_workspace()
        valid = _module("valid", bindings=(_binding("y", Lit("Bool")),))
        invalid = _module("invalid", bindings=(_binding("z", App(Lit("Int"), Lit("Bool"))),))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((valid, invalid))
        self.assertNotIn("valid", self.sut.module_ids())
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.assertTrue(self.sut.is_module_checked("base"))

    # [slug:edge.type_link_old_impl.introspection_after_failed_batch] [slug:type_link_old_impl.batch.staged_atomicity]
    def test_introspection_after_failed_batch(self) -> None:
        """Verify introspection reflects the unchanged workspace after a failure."""
        original = _module("base", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (_module("base", imports=("other",)), _module("other", imports=("base",)))
            )
        self.assertEqual(list(self.sut.module_ids()), ["base"])
        self.assertEqual(self.sut.get_module("base"), original)
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)

    # [slug:edge.type_link_old_impl.check_failure_rolls_back_pass] [slug:edge.type_link_old_impl.check_failure_preserves_prior_flags] [slug:type_link_old_impl.check.rollback_on_error]
    def test_check_failure_rolls_back_whole_pass(self) -> None:
        """Verify a failed pass preserves prior snapshots and certification flags."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module("b", imports=("a",), bindings=(_binding("y", App(Lit("Int"), Lit("Bool"))),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.recheck_count("b"), 1)

    # [slug:edge.type_link_old_impl.check_failure_no_midpass_certification] [slug:type_link_old_impl.check.rollback_on_error]
    def test_failed_pass_does_not_certify_earlier_module(self) -> None:
        """Verify a pass failing later leaves an earlier unchecked module uncertified."""
        self.sut.register_module(_module("first", bindings=(_binding("x", Lit("Int")),)))
        self.sut.register_module(
            _module("second", bindings=(_binding("y", App(Lit("Int"), Lit("Bool"))),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("first"))
        self.assertEqual(self.sut.recheck_count("first"), 0)
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("first", "x")

    # [slug:edge.type_link_old_impl.diamond_single_certification] [slug:edge.type_link_old.check_topological_order] [slug:edge.type_link_old_impl.topological_order_deterministic] [slug:type_link_old.check.ok]
    def test_diamond_certifies_each_module_once(self) -> None:
        """Verify a diamond graph is checked in dependency-first order."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Var("a.x")),)))
        self.sut.register_module(_module("c", imports=("a",), bindings=(_binding("z", Var("a.x")),)))
        self.sut.register_module(
            _module("d", imports=("b", "c"), bindings=(_binding("w", Var("b.y")),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c", "d"))
        self.assertEqual(len(set(report.checked_modules)), 4)

    # [slug:edge.type_link_old_impl.coherence_orphan_locality] [slug:edge.type_link_old.check_orphan_and_duplicate_members] [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_orphan_rule_locality(self) -> None:
        """Verify orphans require a local trait or a local head type."""
        bad = _module("bad", impls=(_impl("Foreign", TCon("Int")),))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((bad,))
        local_trait = _module(
            "local_trait",
            traits=(_trait("Own"),),
            impls=(_impl("Own", TCon("Other")),),
        )
        local_type = _module(
            "local_type",
            type_decls=("Int",),
            impls=(_impl("Foreign", TCon("Int")),),
        )
        report = self.sut.apply_workspace_batch((local_trait, local_type))
        self.assertEqual(report.checked_modules, ("local_trait", "local_type"))

    # [slug:edge.type_link_old_impl.coherence_per_visible_closure] [slug:type_link_old_impl.inv.coherence]
    def test_coherence_uses_visible_closure(self) -> None:
        """Verify a legal impl is visible through the transitive closure."""
        self.sut.register_module(
            _module("base", traits=(_trait("Marker"),), impls=(_impl("Marker", TVar("a")),))
        )
        self.sut.register_module(_module("child", imports=("base",)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "child"))

    # [slug:edge.type_link_old_impl.coherence_conflict_across_closure]
    def test_coherence_conflict_across_closure(self) -> None:
        """Verify an ancestor impl conflicts with a descendant impl."""
        self.sut.register_module(
            _module("base", traits=(_trait("Marker"),), impls=(_impl("Marker", TVar("a")),))
        )
        self.sut.check_workspace()
        self.sut.register_module(
            _module(
                "child",
                imports=("base",),
                type_decls=("Int",),
                impls=(_impl("Marker", TCon("Int")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.check_orphan_and_duplicate_members] [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_duplicate_trait_members(self) -> None:
        """Verify duplicate trait methods and associated types are rejected."""
        method = MethodSig("m", (), TCon("Int"))
        duplicate_methods = _module("dup_methods", traits=(_trait("T", methods=(method, method)),))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((duplicate_methods,))
        duplicate_assoc = _module("dup_assoc", traits=(_trait("T", assoc_types=("A", "A")),))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((duplicate_assoc,))

    # [slug:edge.type_link_old.check_orphan_and_duplicate_members]
    def test_impl_associated_type_validation(self) -> None:
        """Verify impl associated bindings are unique and declared."""
        trait = _trait("T", assoc_types=("A",))
        duplicate = _module(
            "dup_binding",
            traits=(trait,),
            impls=(
                _impl(
                    "T",
                    TCon("Int"),
                    assoc_bindings=(("A", TCon("Int")), ("A", TCon("Bool"))),
                ),
            ),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((duplicate,))
        undeclared = _module(
            "undeclared",
            traits=(trait,),
            impls=(_impl("T", TCon("Int"), assoc_bindings=(("B", TCon("Int")),)),),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((undeclared,))

    # [slug:edge.type_link_old.check_duplicate_record_fields_positions] [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_fields_positions(self) -> None:
        """Verify duplicate record fields are rejected in expressions, traits, and impls."""
        duplicate = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        expression = _module(
            "expr",
            bindings=(_binding("bad", Record((("x", Lit("Int")), ("x", Lit("Bool"))))),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((expression,))
        method = MethodSig("m", (TFun(duplicate, TCon("Int")),), TCon("Int"))
        trait_module = _module("trait_param", traits=(_trait("T", methods=(method,)),))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((trait_module,))
        return_method = MethodSig("m", (), duplicate)
        trait_return = _module("trait_ret", traits=(_trait("T", methods=(return_method,)),))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((trait_return,))
        impl_module = _module(
            "impl_rec",
            traits=(_trait("Foreign"),),
            impls=(_impl("Foreign", duplicate),),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((impl_module,))
        bound_module = _module(
            "impl_bound",
            traits=(_trait("Foreign"),),
            impls=(
                _impl(
                    "Foreign",
                    TCon("Int"),
                    bounds=(TraitConstraint("Foreign", duplicate),),
                ),
            ),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((bound_module,))
        assoc_module = _module(
            "impl_assoc_rec",
            traits=(_trait("Foreign", assoc_types=("A",)),),
            impls=(_impl("Foreign", TCon("Int"), assoc_bindings=(("A", duplicate),)),),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((assoc_module,))
        valid_assoc = _module(
            "impl_assoc_ok",
            traits=(_trait("Foreign", assoc_types=("A",)),),
            impls=(_impl("Foreign", TCon("Int"), assoc_bindings=(("A", TCon("Int")),)),),
        )
        report = self.sut.apply_workspace_batch((valid_assoc,))
        self.assertEqual(report.checked_modules, ("impl_assoc_ok",))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment_edges]
    def test_supertrait_cycle_and_entailment(self) -> None:
        """Verify supertrait cycles and missing entailed bounds are rejected."""
        cycle = _module(
            "cycle",
            traits=(_trait("A", supertraits=("B",)), _trait("B", supertraits=("A",))),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((cycle,))
        missing = _module(
            "missing",
            traits=(_trait("Root"), _trait("Base", supertraits=("Root",))),
            impls=(
                _impl(
                    "Base",
                    TVar("a"),
                    bounds=(TraitConstraint("Base", TVar("a")),),
                ),
            ),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((missing,))
        complete = _module(
            "complete",
            traits=(_trait("Root"), _trait("Base", supertraits=("Root",))),
            impls=(
                _impl(
                    "Base",
                    TVar("a"),
                    bounds=(
                        TraitConstraint("Base", TVar("a")),
                        TraitConstraint("Root", TVar("a")),
                    ),
                ),
            ),
        )
        report = self.sut.apply_workspace_batch((complete,))
        self.assertEqual(report.checked_modules, ("complete",))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old_impl.inv.coherence]
    def test_overlapping_impl_heads_rejected(self) -> None:
        """Verify unifiable implementation heads for one trait are rejected."""
        overlap = _module(
            "overlap",
            traits=(_trait("T"),),
            impls=(_impl("T", TVar("a")), _impl("T", TVar("b"))),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((overlap,))

    # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_coherence_before_type_error]
    def test_coherence_precedes_type_checking(self) -> None:
        """Verify coherence failures surface before type inference failures."""
        module = _module(
            "mixed",
            impls=(_impl("Foreign", TCon("Int")),),
            bindings=(_binding("bad", App(Lit("Int"), Lit("Int"))),),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((module,))

    # [slug:type_link_old.check.ok] [slug:type_link_old.query.ok] [slug:edge.type_link_old.var_shadowing_and_import_order]
    def test_inference_and_query_paths(self) -> None:
        """Verify inference for lambdas, application, records, and imports."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _binding("x", Lit("Int")),
                    _binding("ident", Lam("p", Var("p"))),
                ),
            )
        )
        self.sut.register_module(
            _module(
                "c",
                bindings=(
                    _binding("x", Lit("Bool")),
                    _binding("only_c", Lit("Bool")),
                ),
            )
        )
        self.sut.register_module(
            _module(
                "b",
                imports=("a", "c"),
                bindings=(
                    _binding("first", Var("x")),
                    _binding("second", Var("only_c")),
                    _binding("qualified", Var("c.x")),
                    _binding("shadow", Lam("x", Var("x"))),
                    _binding("pick", Lam("r", FieldAccess(Var("r"), "x"))),
                    _binding("pair", Record((("b", Lit("Int")), ("a", Lit("Bool"))))),
                    _binding("get_a", FieldAccess(Var("pair"), "a")),
                    _binding("applied", App(Lam("z", Var("z")), Lit("Int"))),
                    _binding("alias", Var("ident")),
                    _binding("let_value", Let("q", Lit("Int"), Var("q"))),
                    _binding(
                        "let_expansive",
                        Let("q", App(Lam("z", Var("z")), Lit("Int")), Var("q")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("b", "first").body, TCon("Int"))
        self.assertEqual(self.sut.query_binding_type("b", "second").body, TCon("Bool"))
        self.assertEqual(self.sut.query_binding_type("b", "qualified").body, TCon("Bool"))
        self.assertEqual(
            self.sut.query_binding_type("b", "shadow").body,
            TFun(TVar("t0"), TVar("t0")),
        )
        self.assertEqual(
            self.sut.query_binding_type("b", "pick").body,
            TFun(TRecord((("x", TVar("t0")),)), TVar("t0")),
        )
        self.assertEqual(
            self.sut.query_binding_type("b", "pair").body,
            TRecord((("a", TCon("Bool")), ("b", TCon("Int")))),
        )
        self.assertEqual(self.sut.query_binding_type("b", "get_a").body, TCon("Bool"))
        self.assertEqual(self.sut.query_binding_type("b", "applied").body, TCon("Int"))
        self.assertEqual(
            self.sut.query_binding_type("b", "alias").body,
            TFun(TVar("t0"), TVar("t0")),
        )
        self.assertEqual(self.sut.query_binding_type("b", "let_value").body, TCon("Int"))
        self.assertEqual(self.sut.query_binding_type("b", "let_expansive").body, TCon("Int"))

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.check_occurs_check_type_error]
    def test_occurs_check_reports_type_error(self) -> None:
        """Verify a self-application triggers the occurs check."""
        module = _module("occurs", bindings=(_binding("loop", Lam("x", App(Var("x"), Var("x")))),))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((module,))

    # [slug:type_link_old.check.type_error]
    def test_application_mismatch_reports_type_error(self) -> None:
        """Verify applying a non-function reports a type error."""
        module = _module("mismatch", bindings=(_binding("bad", App(Lit("Int"), Lit("Int"))),))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((module,))

    # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction_expansive]
    def test_value_restriction_rejects_free_variables(self) -> None:
        """Verify an expansive top-level binding cannot retain free variables."""
        module = _module(
            "restricted",
            bindings=(
                _binding("const", Lam("x", Lam("y", Var("x")))),
                _binding("bad", App(Var("const"), Lit("Int"))),
            ),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((module,))

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_missing_and_duplicate_field_access(self) -> None:
        """Verify record projection rejects absent fields and duplicate fields."""
        duplicate = _module(
            "duplicate",
            bindings=(_binding("bad", Record((("x", Lit("Int")), ("x", Lit("Bool"))))),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((duplicate,))
        missing = _module("missing", bindings=(_binding("bad", FieldAccess(Lit("Int"), "x")),))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((missing,))
        absent = _module(
            "absent",
            bindings=(_binding("bad", FieldAccess(Record((("y", Lit("Int")),)), "x")),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((absent,))

    # [slug:edge.type_link_old.query_alpha_normalized_result] [slug:type_link_old.query.ok]
    def test_query_alpha_normalizes_schemes(self) -> None:
        """Verify alpha-equivalent schemes normalize identically."""
        self.sut.register_module(_module("a", bindings=(_binding("f", Lam("x", Var("x"))),)))
        self.sut.register_module(_module("b", bindings=(_binding("g", Lam("y", Var("y"))),)))
        self.sut.register_module(
            _module("c", bindings=(_binding("r", Record((("b", Lit("Int")), ("a", Lit("Bool"))))),))
        )
        self.sut.register_module(
            _module("d", bindings=(_binding("s", Record((("a", Lit("Bool")), ("b", Lit("Int"))))),))
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "f"),
            self.sut.query_binding_type("b", "g"),
        )
        self.assertEqual(
            self.sut.query_binding_type("c", "r"),
            self.sut.query_binding_type("d", "s"),
        )

    # [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_unregistered_vs_unchecked]
    def test_query_unknown_module(self) -> None:
        """Verify querying an unregistered module raises before binding lookup."""
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("missing", "")

    # [slug:type_link_old.query.missing_or_unchecked]
    def test_query_unchecked_module(self) -> None:
        """Verify querying an unchecked module raises a type error."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "x")

    # [slug:edge.type_link_old_impl.query_unchecked_after_invalidation]
    def test_query_unchecked_after_invalidation(self) -> None:
        """Verify an invalidated module refuses queries while remaining registered."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        dependent = _module("b", imports=("a",), bindings=(_binding("y", Var("a.x")),))
        self.sut.register_module(dependent)
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("b", "y")
        self.assertEqual(self.sut.get_module("b"), dependent)
        self.assertIn("b", self.sut.module_ids())

    # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_missing_binding_edge] [slug:edge.type_link_old_impl.query_snapshot_only]
    def test_query_missing_binding(self) -> None:
        """Verify absent and imported-only bindings are not queried from imports."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "missing")
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "")
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("b", "x")

    # [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_unregistered_vs_invisible]
    def test_resolve_unknown_module_and_invisible_trait(self) -> None:
        """Verify resolution distinguishes unknown modules from invisible traits."""
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("missing", "T", TCon("Int"))
        self.sut.register_module(_module("a"))
        self.sut.check_workspace()
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "T", TCon("Int"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_ambiguous_or_absent]
    def test_resolve_absent_impl(self) -> None:
        """Verify resolution with zero matching implementations errors."""
        self.sut.register_module(_module("a", traits=(_trait("T"),)))
        self.sut.check_workspace()
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "T", TCon("Int"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old_impl.resolve_freshened_heads_overlap] [slug:edge.type_link_old_impl.resolve_open_target_ambiguous]
    def test_resolve_multiple_impls(self) -> None:
        """Verify ambiguous impl heads are rejected instead of first-matched."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_trait("T"),),
                impls=(_impl("T", TVar("a")), _impl("T", TVar("b"))),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "T", TVar("open"))

    # [slug:type_link_old.resolve.ok]
    def test_resolve_open_target_with_single_impl(self) -> None:
        """Verify a single freshened head matching an open target is returned."""
        impl = _impl("T", TVar("a"))
        self.sut.register_module(_module("a", traits=(_trait("T"),), impls=(impl,)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.resolve_trait_impl("a", "T", TVar("open")), impl)

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_transitive_visibility] [slug:edge.type_link_old_impl.resolve_forward_not_reverse_closure]
    def test_resolve_transitive_visibility(self) -> None:
        """Verify resolution spans the transitive closure but not reverse dependents."""
        impl = _impl("T", TCon("Int"))
        self.sut.register_module(_module("a", traits=(_trait("T"),), impls=(impl,)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.resolve_trait_impl("c", "T", TCon("Int")), impl)
        self.sut.register_module(
            _module(
                "d",
                imports=("a",),
                type_decls=("Int",),
                traits=(_trait("T"),),
                impls=(_impl("T", TCon("Int")),),
            )
        )
        self.assertEqual(self.sut.resolve_trait_impl("a", "T", TCon("Int")), impl)

    # [slug:edge.type_link_old.resolve_projection_reduction_cycle] [slug:edge.type_link_old_impl.resolve_projection_termination]
    def test_resolve_projection_targets(self) -> None:
        """Verify projection targets either match uniquely or terminate with an error."""
        projection = TProj(TCon("Int"), "T", "A")
        impl = _impl("T", projection)
        self.sut.register_module(_module("a", traits=(_trait("T"),), impls=(impl,)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.resolve_trait_impl("a", "T", projection), impl)
        nested = TProj(projection, "T", "A")
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("a", "T", nested)

    # [slug:type_link_old.resolve.ok]
    def test_resolve_reduces_projection_through_assoc_binding(self) -> None:
        """Verify a projection reduces through an associated type before matching."""
        alpha_impl = _impl(
            "T",
            TCon("Alpha"),
            assoc_bindings=(("B", TCon("Int")), ("A", TCon("Beta"))),
        )
        beta_impl = _impl("T", TCon("Beta"))
        self.sut.register_module(
            _module(
                "assoc",
                type_decls=("Alpha", "Beta"),
                traits=(_trait("T", assoc_types=("A", "B")), _trait("Other")),
                impls=(_impl("Other", TCon("Alpha")), alpha_impl, beta_impl),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl("assoc", "T", TProj(TCon("Alpha"), "T", "A")),
            beta_impl,
        )

    # [slug:edge.type_link_old.resolve_projection_reduction_cycle]
    def test_resolve_projection_cycle_terminates(self) -> None:
        """Verify self-referential associated bindings terminate with an error."""
        projection = TProj(TCon("Alpha"), "T", "A")
        impl = _impl(
            "T",
            TCon("Alpha"),
            assoc_bindings=(("A", projection),),
        )
        self.sut.register_module(
            _module("cycle_proj", traits=(_trait("T", assoc_types=("A",)),), impls=(impl,))
        )
        self.sut.check_workspace()
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("cycle_proj", "T", projection)

    # [slug:type_link_old.resolve.ok]
    def test_resolve_function_target(self) -> None:
        """Verify function-typed targets are matched structurally."""
        impl = _impl("T", TFun(TCon("Int"), TCon("Bool")))
        self.sut.register_module(_module("fun", traits=(_trait("T"),), impls=(impl,)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl("fun", "T", TFun(TCon("Int"), TCon("Bool"))),
            impl,
        )

    # [slug:type_link_old.resolve.error]
    def test_resolve_repeated_variable_head_mismatch(self) -> None:
        """Verify repeated head variables must bind to structurally equal targets."""
        impl = _impl("T", TFun(TVar("a"), TVar("a")))
        self.sut.register_module(_module("repeat", traits=(_trait("T"),), impls=(impl,)))
        self.sut.check_workspace()
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("repeat", "T", TFun(TCon("Int"), TCon("Bool")))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "repeat",
                "T",
                TFun(
                    TRecord((("x", TCon("Int")),)),
                    TRecord((("y", TCon("Int")),)),
                ),
            )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "repeat",
                "T",
                TFun(
                    TProj(TCon("Int"), "T", "A"),
                    TProj(TCon("Int"), "T", "B"),
                ),
            )

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_bound_discharge_depth_limit]
    def test_constraint_discharge_termination(self) -> None:
        """Verify cyclic and overly deep concrete constraint discharge is rejected."""
        method = MethodSig("m", (), TCon("Int"))
        cyclic = _module(
            "cyclic",
            traits=(_trait("T", methods=(method,)),),
            impls=(_impl("T", TCon("Int"), bounds=(TraitConstraint("T", TCon("Int")),)),),
            bindings=(_binding("call", TraitMethodCall("T", "m", Lit("Int"))),),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((cyclic,))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((self._deep_constraint_module(),))

    def _deep_constraint_module(self) -> ModuleDef:
        traits: list[TraitDef] = []
        impls: list[TraitImpl] = []
        for index in range(34):
            methods = (MethodSig("m", (), TCon("Int")),) if index == 0 else ()
            traits.append(_trait(f"T{index}", methods=methods))
        for index in range(34):
            if index == 33:
                bounds: tuple[TraitConstraint, ...] = ()
            else:
                bounds = (TraitConstraint(f"T{index + 1}", TCon("Int")),)
            impls.append(_impl(f"T{index}", TCon("Int"), bounds=bounds))
        return _module(
            "deep",
            traits=tuple(traits),
            impls=tuple(impls),
            bindings=(_binding("call", TraitMethodCall("T0", "m", Lit("Int"))),),
        )

    # [slug:type_link_old.check.ok]
    def test_mutually_recursive_scc_generalizes(self) -> None:
        """Verify mutually recursive bindings share variables before generalization."""
        module = _module(
            "scc",
            bindings=(
                _binding("f", Lam("x", App(Var("g"), Var("x")))),
                _binding("g", Lam("x", App(Var("f"), Var("x")))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("scc", "f").body,
            TFun(TVar("t0"), TVar("t1")),
        )
        self.assertEqual(
            self.sut.query_binding_type("scc", "g").body,
            TFun(TVar("t0"), TVar("t1")),
        )

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_scc_ambiguous_constraint]
    def test_ambiguous_constraint_is_rejected(self) -> None:
        """Verify a constraint mentioning an unbound variable is an ambiguity error."""
        trait = _trait("Show", methods=(MethodSig("show", (), TCon("Str")),))
        module = _module(
            "ambiguous",
            traits=(trait,),
            impls=(_impl("Show", TCon("Int")),),
            bindings=(
                _binding(
                    "call",
                    TraitMethodCall("Show", "show", Lam("x", Var("x"))),
                ),
            ),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((module,))

    # [slug:type_link_old.check.ok]
    def test_trait_method_calls_infer_and_discharge(self) -> None:
        """Verify trait method dispatch infers results and discharges concrete constraints."""
        trait = _trait(
            "Show",
            methods=(
                MethodSig("other", (TCon("Bool"),), TCon("Int")),
                MethodSig("show", (TVar("t"),), TCon("Str")),
                MethodSig("wrap", (), TCon("Box", (TVar("t"),))),
                MethodSig("proj", (), TProj(TVar("t"), "Show", "Item")),
            ),
            assoc_types=("Item",),
        )
        module = _module(
            "calls",
            traits=(trait,),
            impls=(_impl("Show", TCon("Int")),),
            bindings=(
                _binding(
                    "direct",
                    TraitMethodCall("Show", "show", Lit("Int"), (Lit("Int"),)),
                ),
                _binding(
                    "generic_show",
                    Lam("x", TraitMethodCall("Show", "show", Var("x"), (Var("x"),))),
                ),
                _binding("wrap", Lam("x", TraitMethodCall("Show", "wrap", Var("x")))),
                _binding("proj", Lam("x", TraitMethodCall("Show", "proj", Var("x")))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("calls", "direct").body, TCon("Str"))
        self.assertEqual(self.sut.query_binding_type("calls", "direct").constraints, ())
        generic = self.sut.query_binding_type("calls", "generic_show")
        self.assertEqual(generic.quantified, ("t0",))
        self.assertEqual(generic.body, TFun(TVar("t0"), TCon("Str")))
        self.assertEqual(generic.constraints, (TraitConstraint("Show", TVar("t0")),))
        self.assertEqual(
            self.sut.query_binding_type("calls", "wrap").body,
            TFun(TVar("t0"), TCon("Box", (TVar("t0"),))),
        )
        self.assertEqual(
            self.sut.query_binding_type("calls", "proj").body,
            TFun(TVar("t0"), TProj(TVar("t0"), "Show", "Item")),
        )

    # [slug:type_link_old.check.ok]
    def test_supertrait_subsumed_constraints_are_dropped(self) -> None:
        """Verify redundant supertrait bounds are dropped from exported schemes."""
        traits = (
            _trait("Root", methods=(MethodSig("m", (), TVar("t")),)),
            _trait("Sub", supertraits=("Root",), methods=(MethodSig("m", (), TVar("t")),)),
        )
        module = _module(
            "subsumed",
            traits=traits,
            bindings=(
                _binding(
                    "generic",
                    Lam(
                        "x",
                        Lam(
                            "y",
                            Record(
                                (
                                    ("a", TraitMethodCall("Sub", "m", Var("x"))),
                                    ("b", TraitMethodCall("Root", "m", Var("x"))),
                                    ("c", TraitMethodCall("Root", "m", Var("y"))),
                                )
                            ),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("subsumed", "generic")
        self.assertEqual(
            scheme.body,
            TFun(
                TVar("t0"),
                TFun(
                    TVar("t1"),
                    TRecord(
                        (
                            ("a", TVar("t0")),
                            ("b", TVar("t0")),
                            ("c", TVar("t1")),
                        )
                    ),
                ),
            ),
        )
        self.assertIn(TraitConstraint("Sub", TVar("t0")), scheme.constraints)
        self.assertIn(TraitConstraint("Root", TVar("t1")), scheme.constraints)
        self.assertNotIn(TraitConstraint("Root", TVar("t0")), scheme.constraints)
        self.assertEqual(len(scheme.constraints), 2)

    # [slug:type_link_old.check.type_error]
    def test_unknown_trait_and_method_errors(self) -> None:
        """Verify unknown trait and method references are type errors."""
        unknown_trait = _module(
            "unknown_trait",
            bindings=(_binding("bad", TraitMethodCall("Nope", "m", Lit("Int"))),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((unknown_trait,))
        unknown_method = _module(
            "unknown_method",
            traits=(_trait("T"),),
            bindings=(_binding("bad", TraitMethodCall("T", "m", Lit("Int"))),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((unknown_method,))
        wrong_args = _module(
            "wrong_args",
            traits=(_trait("T", methods=(MethodSig("m", (), TCon("Int")),)),),
            impls=(_impl("T", TCon("Int")),),
            bindings=(
                _binding("bad", TraitMethodCall("T", "m", Lit("Int"), (Lit("Bool"),))),
            ),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((wrong_args,))

    # [slug:type_link_old.check.type_error]
    def test_unknown_variable_references(self) -> None:
        """Verify local, qualified, and imported binding lookups fail cleanly."""
        unknown_local = _module("unknown_local", bindings=(_binding("bad", Var("nope")),))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((unknown_local,))
        unknown_module = _module("unknown_module", bindings=(_binding("bad", Var("Z.x")),))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((unknown_module,))
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        missing_binding = _module(
            "missing_binding",
            imports=("a",),
            bindings=(_binding("bad", Var("a.y")),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((missing_binding,))

    # [slug:edge.type_link_old.check_early_cutoff_no_recount] [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_all_conditions]
    def test_early_cutoff_skips_without_recount(self) -> None:
        """Verify an unchanged upstream digest skips dependents without recounting."""
        module = _module("a", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(module)
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(module)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("b"), 1)

    # [slug:edge.type_link_old.check_early_cutoff_alpha_equivalence] [slug:type_link_old.check.early_cutoff]
    def test_early_cutoff_alpha_equivalence(self) -> None:
        """Verify record field order does not defeat the signature digest cutoff."""
        first = _module(
            "a",
            bindings=(_binding("r", Record((("b", Lit("Int")), ("a", Lit("Bool"))))),),
        )
        self.sut.register_module(first)
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Var("a.r")),)))
        self.sut.check_workspace()
        reordered = _module(
            "a",
            bindings=(_binding("r", Record((("a", Lit("Bool")), ("b", Lit("Int"))))),),
        )
        self.sut.update_module(reordered)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))

    # [slug:edge.type_link_old.check_early_cutoff_impl_change] [slug:edge.type_link_old_impl.early_cutoff_impl_closure_changed]
    def test_early_cutoff_rechecks_after_impl_change(self) -> None:
        """Verify a changed impl forces downstream re-checking."""
        first = _module(
            "a",
            type_decls=("Int", "Bool"),
            traits=(_trait("T"),),
            impls=(_impl("T", TCon("Int")),),
        )
        self.sut.register_module(first)
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        changed = _module(
            "a",
            type_decls=("Int", "Bool"),
            traits=(_trait("T"),),
            impls=(_impl("T", TCon("Bool")),),
        )
        self.sut.update_module(changed)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(self.sut.recheck_count("b"), 2)

    # [slug:edge.type_link_old_impl.early_cutoff_restored_digest] [slug:type_link_old.check.early_cutoff]
    def test_early_cutoff_restored_digest(self) -> None:
        """Verify restoring an earlier digest after two updates skips dependents."""
        original = _module("a", bindings=(_binding("x", Lit("Int")),))
        self.sut.register_module(original)
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Var("a.x")),)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module("a", bindings=(_binding("x", Lit("Int")), _binding("z", Lit("Bool"))))
        )
        self.sut.update_module(original)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))

    # [slug:edge.type_link_old_impl.early_cutoff_empty_digest_stable]
    def test_early_cutoff_empty_digest_stable(self) -> None:
        """Verify modules with empty digests keep dependents skipped."""
        empty = _module("a")
        self.sut.register_module(empty)
        self.sut.register_module(_module("b", imports=("a",), bindings=(_binding("y", Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(empty)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))

    # [slug:edge.type_link_old_impl.early_cutoff_imports_changed]
    def test_early_cutoff_imports_changed(self) -> None:
        """Verify a changed direct import tuple forces a dependent re-check."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("c"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        self.sut.update_module(_module("b", imports=("a", "c")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("b",))

    # [slug:type_link_old.remove.ok] [slug:edge.type_link_old.get_module_after_remove_upsert]
    def test_get_module_after_remove_and_readd(self) -> None:
        """Verify removal forgets the definition and a later upsert replaces it."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.remove_module("a")
        with self.assertRaises(UnknownModuleError):
            self.sut.get_module("a")
        replacement = _module("a", bindings=(_binding("y", Lit("Bool")),))
        self.sut.apply_workspace_batch((replacement,))
        self.assertEqual(self.sut.get_module("a"), replacement)

    # [slug:edge.type_link_old_impl.reregister_after_remove_fresh]
    def test_reregister_after_remove_starts_fresh(self) -> None:
        """Verify re-registering a removed identifier starts an unchecked zero counter."""
        self.sut.register_module(_module("a", bindings=(_binding("x", Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(_module("a", bindings=(_binding("y", Lit("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)

    # [slug:edge.type_link_old.introspection_unregistered_defaults]
    def test_introspection_defaults_for_unregistered(self) -> None:
        """Verify unregistered identifiers report unchecked and zero."""
        self.assertFalse(self.sut.is_module_checked("missing"))
        self.assertEqual(self.sut.recheck_count("missing"), 0)

    # [slug:edge.type_link_old_impl.graph_acyclic_after_mutation] [slug:edge.type_link_old_impl.self_and_mutual_cycle_rejected]
    def test_mutual_cycle_rejected_on_update(self) -> None:
        """Verify an update that creates a mutual cycle leaves the graph acyclic."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a"), _module("a"))
        self.assertEqual(self.sut.get_module("b"), _module("b", imports=("a",)))

    def test_error_message_is_rendered(self) -> None:
        """Verify contract errors render their diagnostic message."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(DuplicateModuleError) as raised:
            self.sut.register_module(_module("a"))
        self.assertEqual(str(raised.exception), raised.exception.message)

    def test_parameterized_constructor_resolution(self) -> None:
        """Verify constructors with arguments unify and reject mismatched shapes."""
        impls = (
            _impl("T", TCon("Box", (TVar("a"),))),
            _impl("T", TCon("Other", (TCon("Int"),))),
        )
        self.sut.register_module(_module("shapes", traits=(_trait("T"),), impls=impls))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl("shapes", "T", TCon("Box", (TCon("Int"),))),
            impls[0],
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("shapes", "T", TCon("Other", (TCon("Int"),))),
            impls[1],
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("shapes", "T", TCon("Box", (TCon("Int"), TCon("Bool"))))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("shapes", "T", TCon("Nope", (TCon("Int"),)))

    def test_record_head_unification(self) -> None:
        """Verify record heads unify by field name and reject mismatched fields."""
        impl = _impl(
            "T",
            TRecord((("x", TVar("a")), ("y", TCon("Int")))),
        )
        self.sut.register_module(_module("records", traits=(_trait("T"),), impls=(impl,)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl(
                "records",
                "T",
                TRecord((("y", TCon("Int")), ("x", TCon("Int")))),
            ),
            impl,
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "records",
                "T",
                TRecord((("x", TCon("Int")), ("z", TCon("Int")))),
            )

    def test_projection_head_unification(self) -> None:
        """Verify projection heads unify through their target terms."""
        impl = _impl("T", TProj(TVar("a"), "T", "A"))
        self.sut.register_module(_module("projection", traits=(_trait("T"),), impls=(impl,)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl("projection", "T", TProj(TCon("Int"), "T", "A")),
            impl,
        )

    def test_projection_name_mismatch(self) -> None:
        """Verify projections with differing trait or associated names do not match."""
        impl = _impl("T", TProj(TCon("Int"), "T", "B"))
        self.sut.register_module(_module("mismatch_proj", traits=(_trait("T"),), impls=(impl,)))
        self.sut.check_workspace()
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("mismatch_proj", "T", TProj(TCon("Int"), "T", "A"))

    def test_entailment_via_visible_implementation(self) -> None:
        """Verify supertrait requirements can be entailed by a visible implementation."""
        module = _module(
            "impl_entail",
            traits=(_trait("Root"), _trait("Base", supertraits=("Root",))),
            impls=(
                _impl("Root", TCon("Bool")),
                _impl("Root", TCon("Int")),
                _impl(
                    "Base",
                    TCon("Int"),
                    bounds=(TraitConstraint("Base", TCon("Int")),),
                ),
            ),
        )
        report = self.sut.apply_workspace_batch((module,))
        self.assertEqual(report.checked_modules, ("impl_entail",))

    def test_entailment_with_unknown_bound_trait(self) -> None:
        """Verify a bound naming an undeclared trait requires no entailment."""
        module = _module(
            "unknown_bound",
            traits=(_trait("T"),),
            impls=(
                _impl(
                    "T",
                    TCon("Int"),
                    bounds=(TraitConstraint("Missing", TCon("Int")),),
                ),
            ),
        )
        report = self.sut.apply_workspace_batch((module,))
        self.assertEqual(report.checked_modules, ("unknown_bound",))

    def test_entailment_through_diamond_supertraits(self) -> None:
        """Verify diamond supertrait closures and mixed bound targets entail correctly."""
        module = _module(
            "diamond_entail",
            traits=(
                _trait("Root"),
                _trait("A", supertraits=("B", "C")),
                _trait("B", supertraits=("D",)),
                _trait("C", supertraits=("D",)),
                _trait("D"),
            ),
            impls=(
                _impl(
                    "A",
                    TCon("Int"),
                    bounds=(
                        TraitConstraint("D", TVar("c")),
                        TraitConstraint("A", TCon("Int")),
                        TraitConstraint("Root", TVar("b")),
                        TraitConstraint("Root", TCon("Int")),
                        TraitConstraint("B", TCon("Int")),
                        TraitConstraint("C", TCon("Int")),
                        TraitConstraint("D", TCon("Int")),
                    ),
                ),
            ),
        )
        report = self.sut.apply_workspace_batch((module,))
        self.assertEqual(report.checked_modules, ("diamond_entail",))

    def test_entailment_with_unknown_supertrait(self) -> None:
        """Verify an undeclared supertrait cannot be entailed."""
        module = _module(
            "ghost_super",
            traits=(_trait("A", supertraits=("Ghost",)),),
            impls=(
                _impl(
                    "A",
                    TCon("Int"),
                    bounds=(TraitConstraint("A", TCon("Int")),),
                ),
            ),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((module,))

    def test_non_overlapping_impl_heads_are_allowed(self) -> None:
        """Verify distinct constructor heads for one trait do not overlap."""
        module = _module(
            "distinct_impls",
            traits=(_trait("T"),),
            impls=(_impl("T", TCon("Int")), _impl("T", TCon("Bool"))),
        )
        report = self.sut.apply_workspace_batch((module,))
        self.assertEqual(report.checked_modules, ("distinct_impls",))

    def test_duplicate_trait_names_across_closure(self) -> None:
        """Verify the first declaration wins when trait names repeat in a closure."""
        self.sut.register_module(_module("a", traits=(_trait("T"),)))
        self.sut.register_module(_module("b", imports=("a",), traits=(_trait("T"),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))

    def test_discharge_without_matching_implementation(self) -> None:
        """Verify a concrete constraint without a matching implementation is rejected."""
        module = _module(
            "no_discharge",
            traits=(_trait("T", methods=(MethodSig("m", (), TCon("Int")),)),),
            impls=(_impl("T", TCon("Bool")),),
            bindings=(_binding("call", TraitMethodCall("T", "m", Lit("Int"))),),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((module,))

    def test_binding_dependency_cross_edges(self) -> None:
        """Verify dependency components handle chained and cross edges deterministically."""
        module = _module(
            "edges",
            bindings=(
                _binding("a", Lit("Int")),
                _binding("b", Var("a")),
                _binding("c", App(Lam("x", Var("x")), Var("b"))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("edges", "c").body, TCon("Int"))

    def test_resolve_repeated_variable_head_match(self) -> None:
        """Verify repeated head variables accept structurally equal targets."""
        impl = _impl("T", TFun(TVar("a"), TVar("a")))
        self.sut.register_module(_module("repeat_ok", traits=(_trait("T"),), impls=(impl,)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.resolve_trait_impl(
                "repeat_ok", "T", TFun(TCon("Int"), TCon("Int"))
            ),
            impl,
        )

    def test_resolve_head_shape_mismatches(self) -> None:
        """Verify function and record heads reject targets of another shape."""
        function_head = _impl("T", TFun(TCon("Int"), TCon("Int")))
        self.sut.register_module(
            _module("function_head", traits=(_trait("T"),), impls=(function_head,))
        )
        self.sut.check_workspace()
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("function_head", "T", TCon("Int"))
        record_head = _impl("T", TRecord((("x", TCon("Int")),)))
        self.sut.register_module(
            _module("record_head", traits=(_trait("T"),), impls=(record_head,))
        )
        self.sut.check_workspace()
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("record_head", "T", TCon("Int"))

    def test_overlap_structural_heads(self) -> None:
        """Verify structural head differences still participate in overlap checking."""
        cases = (
            _module(
                "overlap_args",
                traits=(_trait("T"),),
                impls=(
                    _impl("T", TCon("Box", (TVar("a"),))),
                    _impl("T", TCon("Box", (TCon("Bool"),))),
                ),
            ),
            _module(
                "overlap_fun",
                traits=(_trait("T"),),
                impls=(
                    _impl("T", TFun(TVar("a"), TCon("Int"))),
                    _impl("T", TFun(TCon("Bool"), TCon("Int"))),
                ),
            ),
            _module(
                "overlap_record",
                traits=(_trait("T"),),
                impls=(
                    _impl("T", TRecord((("x", TVar("a")),))),
                    _impl("T", TRecord((("x", TCon("Bool")),))),
                ),
            ),
            _module(
                "overlap_proj",
                traits=(_trait("T"),),
                impls=(
                    _impl("T", TProj(TVar("a"), "T", "A")),
                    _impl("T", TProj(TCon("Bool"), "T", "A")),
                ),
            ),
        )
        for case in cases:
            with self.assertRaises(TraitCoherenceError):
                self.sut.apply_workspace_batch((case,))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T05:57:45Z
# LAST_CHANGED: 2026-11-21T05:54:00Z
# CHANGES:
# - [2026-11-21T05:54:00Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T05:54:00Z
# CROSS_QA_A_AUDIT: 2026-11-21T05:57:43Z
# CROSS_QA_B_AUDIT: 2026-11-21T05:57:45Z
# QA_AUDIT: 2026-11-21T05:54:00Z
# TEST_REQ_AUDIT: 2026-11-21T05:54:05Z
# --- END AUTOFAB METADATA ---

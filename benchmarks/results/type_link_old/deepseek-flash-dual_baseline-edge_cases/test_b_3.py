"""Unit tests for the incremental Hindley-Milner type linker implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from type_link_old.lib_b.type_link_old import (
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
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitCoherenceError,
    TraitConstraint,
    TraitDef,
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    Var,
)
from type_link_old.lib_b import type_link_old as type_link_old_spec
from type_link_old.lib_b import type_link_old_impl


def identity_lambda(name: str = "x") -> Expr:
    """Build the lambda identity expression over one parameter name."""

    return Lam(name, Var(name))


def applied_identity() -> Expr:
    """Build an expansive expression with a ground result type."""

    return App(identity_lambda("y"), Lit("Int"))


def module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[TraitDef, ...] = (),
    impls: tuple[type_link_old_spec.TraitImpl, ...] = (),
    bindings: tuple[BindingDef, ...] = (),
) -> ModuleDef:
    """Build a module definition with the supplied declarations."""

    return ModuleDef(module_id, imports, type_decls, traits, impls, bindings)


def binding(name: str, expression: Expr) -> BindingDef:
    """Build a top-level binding definition."""

    return BindingDef(name, expression)


def show_trait() -> TraitDef:
    """Build a trait with one method that returns a constructor type."""

    return TraitDef(
        "Show",
        "a",
        methods=(MethodSig("show", (TVar("a"),), TCon("Str")),),
    )


def int_show_impl() -> type_link_old_spec.TraitImpl:
    """Build the local implementation of Show for Int."""

    return type_link_old_spec.TraitImpl("Show", TCon("Int"))


class TypeLinkerImplTest(LifecycleTestCase):
    """Contract tests for the incremental type linker singleton."""

    target = type_link_old_impl.TypeLinkerImpl

    # [slug:type_link_old.register.ok] [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old.empty_module] [slug:edge.type_link_old_impl.register_init_state] [slug:edge.type_link_old_impl.snapshot_atomicity]
    def test_register_empty_module_reports_initial_state(self) -> None:
        """Verify registration records an empty module unchecked with zero re-checks."""

        self.sut.register_module(module("empty"))
        self.assertIn("empty", self.sut.module_ids())
        self.assertFalse(self.sut.is_module_checked("empty"))
        self.assertEqual(self.sut.recheck_count("empty"), 0)
        self.assertEqual(self.sut.get_module("empty").module_id, "empty")
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("empty",))
        self.assertEqual(report.total_bindings, 0)

    # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.duplicate_module] [slug:edge.type_link_old_impl.register_preserves_certified]
    def test_register_duplicate_module_raises_and_preserves_snapshot(self) -> None:
        """Verify a duplicate module registration raises without disturbing certified state."""

        self.sut.register_module(module("dup", bindings=(binding("f", identity_lambda()),)))
        self.sut.check_workspace()
        prior = self.sut.query_binding_type("dup", "f")
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(module("dup", bindings=(binding("g", Lit("Int")),)))
        self.assertTrue(self.sut.is_module_checked("dup"))
        self.assertEqual(self.sut.query_binding_type("dup", "f"), prior)

    # [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.self_import]
    def test_register_self_import_raises_cycle_with_single_member(self) -> None:
        """Verify a self-import is rejected as a single-element dependency cycle."""

        with self.assertRaises(ModuleDependencyCycleError) as caught:
            self.sut.register_module(module("self", imports=("self",)))
        self.assertEqual(caught.exception.cycle, ("self",))

    # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.import_mix]
    def test_register_mixed_imports_rejects_unregistered_identifier(self) -> None:
        """Verify duplicate registered imports are accepted but a missing one is rejected."""

        self.sut.register_module(module("base"))
        with self.assertRaises(MissingImportError) as caught:
            self.sut.register_module(module("consumer", imports=("base", "base", "ghost")))
        self.assertEqual(caught.exception.missing_import, "ghost")
        self.sut.register_module(module("consumer", imports=("base", "base")))
        self.assertEqual(self.sut.get_module("consumer").imports, ("base", "base"))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("consumer"))

    # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown]
    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module raises UnknownModuleError."""

        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(module("absent"))

    # [slug:type_link_old.update.missing_import] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old.update_missing_import] [slug:edge.type_link_old_impl.update_preserve_on_error]
    def test_update_with_missing_import_raises(self) -> None:
        """Verify an update adding an unregistered import is rejected."""

        self.sut.register_module(module("root"))
        target = module("target", imports=("root",), bindings=(binding("f", Lit("Int")),))
        self.sut.register_module(target)
        self.sut.check_workspace()
        prior_scheme = self.sut.query_binding_type("target", "f")
        with self.assertRaises(MissingImportError):
            self.sut.update_module(module("target", imports=("root", "ghost")))
        self.assertEqual(self.sut.get_module("target"), target)
        self.assertTrue(self.sut.is_module_checked("target"))
        self.assertEqual(self.sut.recheck_count("target"), 1)
        self.assertEqual(self.sut.query_binding_type("target", "f"), prior_scheme)

    # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_cycle_rollback]
    def test_update_introducing_cycle_raises(self) -> None:
        """Verify an update that closes an import cycle is rejected."""

        prior = module("a", bindings=(binding("f", Lit("Int")),))
        self.sut.register_module(prior)
        self.sut.register_module(module("b", imports=("a",)))
        self.sut.check_workspace()
        prior_scheme = self.sut.query_binding_type("a", "f")
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a"), prior)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.query_binding_type("a", "f"), prior_scheme)

    # [slug:type_link_old.update.ok] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old.update_transitive_invalidation] [slug:edge.type_link_old_impl.update_invalidates_dependents] [slug:edge.type_link_old_impl.update_unchecked_noop]
    def test_update_invalidates_transitive_dependents_only(self) -> None:
        """Verify an update invalidates reverse dependents while unrelated modules stay certified."""

        self.sut.register_module(module("a", bindings=(binding("f", identity_lambda()),)))
        self.sut.register_module(module("b", imports=("a",)))
        self.sut.register_module(module("c", imports=("a",)))
        self.sut.register_module(module("d", imports=("b", "c")))
        self.sut.register_module(module("free", bindings=(binding("g", Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(module("a", bindings=(binding("h", Lit("Int")),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("c"))
        self.assertFalse(self.sut.is_module_checked("d"))
        self.assertTrue(self.sut.is_module_checked("free"))
        report = self.sut.check_workspace()
        self.assertEqual(set(report.checked_modules), {"a", "b", "c"})
        self.assertIn("d", report.skipped_modules)
        self.assertIn("free", report.skipped_modules)

    # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown]
    def test_remove_unknown_module_raises(self) -> None:
        """Verify removing an unregistered module raises UnknownModuleError."""

        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("absent")

    # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported]
    def test_remove_imported_module_raises(self) -> None:
        """Verify removing a still-imported module raises MissingImportError."""

        self.sut.register_module(module("base"))
        self.sut.register_module(module("consumer", imports=("base",)))
        with self.assertRaises(MissingImportError):
            self.sut.remove_module("base")

    # [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_ok] [slug:edge.type_link_old_impl.remove_clears_state]
    def test_remove_module_clears_certified_state(self) -> None:
        """Verify removal discards certified state so re-registration starts fresh."""

        self.sut.register_module(module("gone", bindings=(binding("f", Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.remove_module("gone")
        self.assertNotIn("gone", self.sut.module_ids())
        self.sut.register_module(module("gone", bindings=(binding("f", Lit("Int")),)))
        self.assertFalse(self.sut.is_module_checked("gone"))
        self.assertEqual(self.sut.recheck_count("gone"), 0)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty] [slug:edge.type_link_old_impl.batch_empty_noop] [slug:type_link_old_impl.batch.staged_atomicity]
    def test_empty_batch_is_noop(self) -> None:
        """Verify an empty batch performs no work and reports an empty partition."""

        self.sut.register_module(module("kept", bindings=(binding("f", Lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((), ())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        self.assertTrue(self.sut.is_module_checked("kept"))
        self.assertEqual(self.sut.recheck_count("kept"), 1)

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_error]
    def test_batch_removal_unknown_module_raises(self) -> None:
        """Verify a batch removal of an unregistered module raises UnknownModuleError."""

        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch((), ("ghost",))

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_error]
    def test_batch_removal_of_imported_module_raises(self) -> None:
        """Verify a batch removal of a module still imported by a survivor fails."""

        base = module("base", bindings=(binding("f", Lit("Int")),))
        self.sut.register_module(base)
        self.sut.register_module(module("consumer", imports=("base",)))
        self.sut.check_workspace()
        prior_scheme = self.sut.query_binding_type("base", "f")
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((), ("base",))
        self.assertEqual(self.sut.get_module("base"), base)
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.assertEqual(self.sut.query_binding_type("base", "f"), prior_scheme)
        self.assertIn("consumer", self.sut.module_ids())

    # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.invariant_dag]
    def test_batch_introducing_cycle_raises(self) -> None:
        """Verify a batch whose staged imports form a cycle is rejected."""

        self.sut.register_module(module("a"))
        self.sut.register_module(module("b"))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (
                    module("a", imports=("b",)),
                    module("b", imports=("a",)),
                )
            )

    # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import]
    def test_batch_with_unregistered_import_raises(self) -> None:
        """Verify a batch referencing an absent import is rejected before commit."""

        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((module("bad", imports=("ghost",)),))

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_commit_report] [slug:edge.type_link_old_impl.report_partition] [slug:type_link_old_impl.check.early_cutoff]
    def test_batch_commits_upserts_atomically(self) -> None:
        """Verify a valid batch certifies all staged modules and reports full coverage."""

        self.sut.register_module(module("a", bindings=(binding("f", Lit("Int")),)))
        report = self.sut.apply_workspace_batch((module("b", imports=("a",)),))
        self.assertEqual(set(report.checked_modules), {"a", "b"})
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 1)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))

    # [slug:type_link_old.batch.coherence_error] [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_staged_atomicity] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_staged_rollback] [slug:type_link_old_impl.inv.coherence]
    def test_batch_staged_coherence_failure_raises(self) -> None:
        """Verify a batch failing a trait coherence check is rejected as a whole."""

        base = module("base", type_decls=("Local",), bindings=(binding("f", Lit("Int")),))
        self.sut.register_module(base)
        self.sut.check_workspace()
        prior_scheme = self.sut.query_binding_type("base", "f")
        orphan = type_link_old_spec.TraitImpl("Show", TCon("Foreign"))
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch(
                (
                    module("aaa", bindings=(binding("g", identity_lambda()),)),
                    module("broken", impls=(orphan,)),
                )
            )
        self.assertEqual(self.sut.get_module("base"), base)
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.assertEqual(self.sut.query_binding_type("base", "f"), prior_scheme)
        self.assertNotIn("aaa", self.sut.module_ids())
        self.assertNotIn("broken", self.sut.module_ids())

    # [slug:edge.type_link_old_impl.batch_remove_upsert_same_id] [slug:type_link_old.batch.commit_ok]
    def test_batch_remove_then_upsert_same_identifier(self) -> None:
        """Verify a batch removing then re-upserting one identifier commits a fresh module."""

        self.sut.register_module(module("same", bindings=(binding("f", Lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (module("same", bindings=(binding("g", Lit("Str")),)),),
            ("same",),
        )
        self.assertNotIn("same", report.checked_modules)
        self.assertFalse(self.sut.is_module_checked("same"))
        self.assertEqual(self.sut.recheck_count("same"), 0)
        self.assertEqual(self.sut.get_module("same").bindings[0].name, "g")
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("same", "g")
        retry = self.sut.check_workspace()
        self.assertEqual(retry.checked_modules, ("same",))
        self.assertTrue(self.sut.is_module_checked("same"))
        self.assertEqual(self.sut.recheck_count("same"), 1)

    # [slug:type_link_old.batch.type_error] [slug:type_link_old.check.type_error] [slug:edge.type_link_old.occurs_check]
    def test_batch_forwarding_type_error_raises(self) -> None:
        """Verify a staged batch that fails type inference raises TypeCheckError."""

        recursive = binding("bad", Lam("x", App(Var("x"), Var("x"))))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((module("bad", bindings=(recursive,)),))
        self.assertEqual(tuple(self.sut.module_ids()), ())

    # [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.batch_staged_atomicity]
    def test_batch_staged_type_error_raises(self) -> None:
        """Verify a staged batch that cannot type a binding raises TypeCheckError."""

        base = module("base", bindings=(binding("f", Lit("Int")),))
        self.sut.register_module(base)
        self.sut.check_workspace()
        prior_scheme = self.sut.query_binding_type("base", "f")
        duplicate = binding(
            "dup",
            Record((("f", Lit("Int")), ("f", Lit("Str")))),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                (
                    module("aaa", bindings=(binding("g", identity_lambda()),)),
                    module("dupmod", bindings=(duplicate,)),
                )
            )
        self.assertEqual(self.sut.get_module("base"), base)
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.assertEqual(self.sut.query_binding_type("base", "f"), prior_scheme)
        self.assertNotIn("aaa", self.sut.module_ids())
        self.assertNotIn("dupmod", self.sut.module_ids())

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_order] [slug:edge.type_link_old_impl.check_topological_order]
    def test_check_workspace_orders_dependencies_first(self) -> None:
        """Verify modules are checked after their transitive imports deterministically."""

        self.sut.register_module(module("zeta"))
        self.sut.register_module(module("alpha"))
        self.sut.register_module(module("middle", imports=("zeta",)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "zeta", "middle"))

    # [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_rollback_on_error]
    def test_failing_pass_preserves_prior_certification(self) -> None:
        """Verify a multi-module failing pass preserves all prior certifications."""

        base = module("base", bindings=(binding("f", Lit("Int")),))
        self.sut.register_module(base)
        self.sut.check_workspace()
        prior_scheme = self.sut.query_binding_type("base", "f")
        self.sut.register_module(
            module("aaa", bindings=(binding("g", identity_lambda()),))
        )
        recursive = binding("bad", Lam("x", App(Var("x"), Var("x"))))
        self.sut.register_module(module("zzz", bindings=(recursive,)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertEqual(self.sut.get_module("base"), base)
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.assertEqual(self.sut.query_binding_type("base", "f"), prior_scheme)
        self.assertFalse(self.sut.is_module_checked("aaa"))
        self.assertEqual(self.sut.recheck_count("aaa"), 0)
        self.assertFalse(self.sut.is_module_checked("zzz"))
        self.assertEqual(self.sut.recheck_count("zzz"), 0)

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.recheck_counters] [slug:edge.type_link_old_impl.report_partition]
    def test_repeated_check_skips_certified_modules(self) -> None:
        """Verify a clean repeated pass skips every module and advances no counter."""

        self.sut.register_module(module("a", bindings=(binding("f", Lit("Int")),)))
        self.sut.register_module(module("b", imports=("a",), bindings=(binding("g", Lit("Str")),)))
        self.sut.check_workspace()
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(set(report.skipped_modules), {"a", "b"})
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.recheck_count("b"), 1)

    # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old.early_cutoff] [slug:edge.type_link_old_impl.cutoff_equivalent_digest] [slug:edge.type_link_old_impl.query_after_skip]
    def test_early_cutoff_skips_downstream_for_equivalent_digest(self) -> None:
        """Verify an alpha-equivalent upstream update skips re-checking dependents."""

        self.sut.register_module(module("a", bindings=(binding("f", identity_lambda("x")),)))
        self.sut.register_module(
            module("b", imports=("a",), bindings=(binding("g", Var("a.f")),))
        )
        self.sut.check_workspace()
        prior = self.sut.query_binding_type("b", "g")
        self.sut.update_module(module("a", bindings=(binding("f", identity_lambda("renamed")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertIn("b", report.skipped_modules)
        self.assertEqual(self.sut.recheck_count("b"), 1)
        self.assertEqual(self.sut.query_binding_type("b", "g"), prior)

    # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.cutoff_digest_boundary]
    def test_changed_trait_impl_defeats_early_cutoff(self) -> None:
        """Verify a changed trait implementation forces downstream re-checking."""

        trait = show_trait()
        impl = type_link_old_spec.TraitImpl("Show", TCon("Int"))
        self.sut.register_module(module("a", type_decls=("Local",), traits=(trait,), impls=(impl,)))
        self.sut.register_module(module("b", imports=("a",), bindings=(binding("g", Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(
            module(
                "a",
                type_decls=("Local",),
                traits=(trait,),
                impls=(type_link_old_spec.TraitImpl("Show", TCon("Int"), assoc_bindings=(("Item", TCon("Int")),)),),
            )
        )
        report = self.sut.check_workspace()
        self.assertIn("b", report.checked_modules)
        self.assertEqual(self.sut.recheck_count("b"), 2)

    # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.cutoff_changed_signature]
    def test_changed_exported_signature_rechecks_dependent(self) -> None:
        """Verify a changed exported binding signature forces one dependent re-check."""

        self.sut.register_module(module("a", bindings=(binding("f", identity_lambda()),)))
        self.sut.register_module(
            module("b", imports=("a",), bindings=(binding("g", Var("a.f")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(module("a", bindings=(binding("f", applied_identity()),)))
        report = self.sut.check_workspace()
        self.assertIn("a", report.checked_modules)
        self.assertIn("b", report.checked_modules)
        self.assertEqual(self.sut.recheck_count("b"), 2)

    # [slug:type_link_old.check.coherence_error] [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.orphan_rule] [slug:edge.type_link_old_impl.invariant_coherence]
    def test_orphan_impl_raises_coherence_error(self) -> None:
        """Verify a foreign trait and foreign head impl violates the orphan rule."""

        foreign = type_link_old_spec.TraitImpl("Show", TCon("Foreign"))
        self.sut.register_module(module("orphan", impls=(foreign,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.orphan_rule]
    def test_local_trait_permits_foreign_head(self) -> None:
        """Verify an impl of a locally declared trait is legal for a foreign head."""

        self.sut.register_module(module("owner", traits=(show_trait(),), impls=(int_show_impl(),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("owner",))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.overlap_duplicates]
    def test_overlapping_impl_heads_raise_coherence_error(self) -> None:
        """Verify two visible impl heads that unify are rejected as overlapping."""

        trait = show_trait()
        self.sut.register_module(
            module(
                "overlap",
                traits=(trait,),
                impls=(type_link_old_spec.TraitImpl("Show", TCon("Int")), type_link_old_spec.TraitImpl("Show", TCon("Int"))),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.overlap_duplicates] [slug:edge.type_link_old.supertrait_chain]
    def test_duplicate_trait_members_raise_coherence_error(self) -> None:
        """Verify duplicate method names within one trait are rejected."""

        duplicate = TraitDef(
            "Show",
            "a",
            methods=(
                MethodSig("show", (), TCon("Int")),
                MethodSig("show", (), TCon("Int")),
            ),
        )
        self.sut.register_module(module("dup", traits=(duplicate,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.supertrait_chain]
    def test_supertrait_cycle_raises_coherence_error(self) -> None:
        """Verify a cyclic supertrait declaration is rejected."""

        first = TraitDef("First", "a", supertraits=("Second",))
        second = TraitDef("Second", "a", supertraits=("First",))
        self.sut.register_module(module("cycle", traits=(first, second)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.supertrait_chain]
    def test_supertrait_chain_entails_transitive_bounds(self) -> None:
        """Verify an acyclic supertrait chain discharges transitive bounds."""

        base = TraitDef("Base", "a")
        middle = TraitDef("Middle", "a", supertraits=("Base",))
        top = TraitDef("Top", "a", supertraits=("Middle",))
        self.sut.register_module(
            module(
                "chain",
                traits=(base, middle, top),
                impls=(
                    type_link_old_spec.TraitImpl(
                        "Top",
                        TCon("Int"),
                        bounds=(TraitConstraint("Middle", TCon("Int")),),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("chain",))

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.bound_discharge_depth]
    def test_recursive_bound_cycle_raises_coherence_error(self) -> None:
        """Verify a bound that revisits its own constraint is rejected."""

        trait = TraitDef("Loop", "a", methods=(MethodSig("m", (), TCon("Int")),))
        recursive = type_link_old_spec.TraitImpl(
            "Loop",
            TCon("Int"),
            bounds=(TraitConstraint("Loop", TCon("Int")),),
        )
        dispatch = binding("x", TraitMethodCall("Loop", "m", Lit("Int")))
        self.sut.register_module(
            module("loop", traits=(trait,), impls=(recursive,), bindings=(dispatch,))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.bound_discharge_depth]
    def test_bound_discharge_depth_limit_raises(self) -> None:
        """Verify a concrete bound chain deeper than 32 is rejected."""

        trait = TraitDef("Deep", "a", methods=(MethodSig("m", (), TCon("Int")),))
        impls: list[type_link_old_spec.TraitImpl] = []
        for index in range(34):
            head = TCon("Int") if index == 0 else TCon(f"T{index}")
            bound = (
                (TraitConstraint("Deep", TCon(f"T{index + 1}")),)
                if index < 33
                else ()
            )
            impls.append(type_link_old_spec.TraitImpl("Deep", head, bounds=bound))
        dispatch = binding("x", TraitMethodCall("Deep", "m", Lit("Int")))
        self.sut.register_module(
            module("deep", traits=(trait,), impls=tuple(impls), bindings=(dispatch,))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.bound_discharge_depth]
    def test_bound_discharge_at_depth_limit_succeeds(self) -> None:
        """Verify an acyclic bounded chain at depth 32 is accepted."""

        trait = TraitDef("Deep", "a", methods=(MethodSig("m", (), TCon("Int")),))
        impls: list[type_link_old_spec.TraitImpl] = []
        for index in range(33):
            head = TCon("Int") if index == 0 else TCon(f"T{index}")
            bound = (
                (TraitConstraint("Deep", TCon(f"T{index + 1}")),)
                if index < 32
                else ()
            )
            impls.append(type_link_old_spec.TraitImpl("Deep", head, bounds=bound))
        dispatch = binding("x", TraitMethodCall("Deep", "m", Lit("Int")))
        self.sut.register_module(
            module("deep_ok", traits=(trait,), impls=tuple(impls), bindings=(dispatch,))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("deep_ok",))

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.record_duplicate_fields] [slug:type_link_old.check.type_error]
    def test_duplicate_record_fields_in_expression_raise_type_error(self) -> None:
        """Verify a record literal with duplicate field names is rejected."""

        duplicate = binding("bad", Record((("a", Lit("Int")), ("a", Lit("Str")))))
        self.sut.register_module(module("dup", bindings=(duplicate,)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.record_duplicate_fields]
    def test_duplicate_record_fields_in_trait_signature_raise(self) -> None:
        """Verify a trait method signature with duplicate record fields is rejected."""

        trait = TraitDef(
            "Bad",
            "a",
            methods=(
                MethodSig(
                    "m",
                    (TRecord((("x", TCon("Int")), ("x", TCon("Str")))),),
                    TCon("Int"),
                ),
            ),
        )
        self.sut.register_module(module("bad", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.record_duplicate_fields]
    def test_duplicate_record_fields_in_impl_head_raise(self) -> None:
        """Verify an impl head record with duplicate fields is rejected."""

        trait = TraitDef("Bad", "a")
        impl = type_link_old_spec.TraitImpl("Bad", TRecord((("x", TCon("Int")), ("x", TCon("Str")))))
        self.sut.register_module(module("bad", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.record_duplicate_fields]
    def test_reordered_record_fields_unify_and_normalize(self) -> None:
        """Verify field order does not matter for unification or normalization."""

        first = binding(
            "f",
            Lam("x", Record((("b", Lit("Int")), ("a", Lit("Str"))))),
        )
        self.sut.register_module(module("records", bindings=(first,)))
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("records", "f")
        self.assertEqual(
            scheme.body,
            TFun(
                TVar("t0"),
                TRecord((("a", TCon("Str")), ("b", TCon("Int")))),
            ),
        )

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.occurs_check]
    def test_occurs_check_rejects_recursive_unification(self) -> None:
        """Verify unifying a variable with a term containing it is rejected."""

        recursive = binding("bad", Lam("x", App(Var("x"), Var("x"))))
        self.sut.register_module(module("occurs", bindings=(recursive,)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.value_restriction]
    def test_expansive_binding_with_free_variables_raises(self) -> None:
        """Verify an expansive top-level binding cannot retain free type variables."""

        self.sut.register_module(module("a", bindings=(binding("f", identity_lambda()),)))
        expansive = binding("x", App(Var("f"), Var("f")))
        self.sut.register_module(module("b", imports=("a",), bindings=(expansive,)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.value_restriction] [slug:type_link_old.query.ok]
    def test_lambda_binding_generalizes(self) -> None:
        """Verify a syntactic value generalizes its free variables."""

        self.sut.register_module(module("gen", bindings=(binding("id", identity_lambda()),)))
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("gen", "id")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(scheme.body, TFun(TVar("t0"), TVar("t0")))

    # [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_errors]
    def test_query_unknown_module_raises(self) -> None:
        """Verify querying an unregistered module raises UnknownModuleError."""

        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("absent", "f")

    # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_errors]
    def test_query_unchecked_module_raises(self) -> None:
        """Verify querying an unchecked module raises TypeCheckError."""

        self.sut.register_module(module("pending", bindings=(binding("f", Lit("Int")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("pending", "f")

    # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_errors]
    def test_query_absent_binding_raises(self) -> None:
        """Verify querying an absent binding raises TypeCheckError."""

        self.sut.register_module(module("done", bindings=(binding("f", Lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("done", "missing")

    # [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_errors]
    def test_resolve_unknown_module_raises(self) -> None:
        """Verify resolving from an unregistered module raises UnknownModuleError."""

        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("absent", "Show", TCon("Int"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_errors]
    def test_resolve_invisible_trait_raises(self) -> None:
        """Verify resolving a trait absent from the closure raises TraitCoherenceError."""

        self.sut.register_module(module("plain"))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("plain", "Show", TCon("Int"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_errors]
    def test_resolve_zero_matches_raises(self) -> None:
        """Verify resolving with no matching impl raises TraitCoherenceError."""

        self.sut.register_module(
            module("empty", traits=(show_trait(),), impls=(int_show_impl(),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("empty", "Show", TCon("Str"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_errors]
    def test_resolve_multiple_matches_raises(self) -> None:
        """Verify resolution requires a unique matching implementation."""

        self.sut.register_module(
            module(
                "many",
                traits=(show_trait(),),
                impls=(type_link_old_spec.TraitImpl("Show", TVar("a")), type_link_old_spec.TraitImpl("Show", TCon("Int"))),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("many", "Show", TCon("Int"))

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_closure] [slug:edge.type_link_old_impl.resolve_closure]
    def test_resolve_searches_transitive_closure(self) -> None:
        """Verify resolution finds implementations across a transitive import closure."""

        declaration = TraitDef("Wrap", "a", assoc_types=("Item",))
        impl = type_link_old_spec.TraitImpl(
            "Wrap",
            TCon("Box", (TVar("a"),)),
            assoc_bindings=(("Item", TVar("a")),),
        )
        self.sut.register_module(
            module("base", type_decls=("Box",), traits=(declaration,), impls=(impl,))
        )
        self.sut.register_module(module("middle", imports=("base",)))
        self.sut.register_module(module("leaf", imports=("middle",)))
        resolved = self.sut.resolve_trait_impl(
            "leaf",
            "Wrap",
            TCon("Box", (TCon("Int"),)),
        )
        self.assertEqual(resolved.trait_name, "Wrap")
        self.assertEqual(resolved.head, TCon("Box", (TVar("a"),)))

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_closure] [slug:edge.type_link_old_impl.resolve_closure]
    def test_resolve_matches_projection_bearing_target(self) -> None:
        """Verify resolution matches an impl whose head contains a projection."""

        declaration = TraitDef("Wrap", "a")
        impl = type_link_old_spec.TraitImpl("Wrap", TProj(TVar("a"), "Wrap", "Item"))
        self.sut.register_module(module("base", traits=(declaration,), impls=(impl,)))
        resolved = self.sut.resolve_trait_impl(
            "base",
            "Wrap",
            TProj(TCon("Int"), "Wrap", "Item"),
        )
        self.assertEqual(resolved.trait_name, "Wrap")

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.occurs_check]
    def test_inference_of_scalar_lambda_and_application(self) -> None:
        """Verify scalar, lambda, and application expressions infer their shapes."""

        bindings = (
            binding("n", Lit("Int")),
            binding("id", identity_lambda()),
            binding("applied", applied_identity()),
        )
        self.sut.register_module(module("exprs", bindings=bindings))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("exprs", "n").body, TCon("Int"))
        self.assertEqual(
            self.sut.query_binding_type("exprs", "applied").body,
            TCon("Int"),
        )

    # [slug:type_link_old.check.type_error]
    def test_let_expression_generalizes_value_binding(self) -> None:
        """Verify a let binding of a syntactic value is generalized for both uses."""

        expression = Let(
            "id",
            identity_lambda(),
            Record(
                (
                    ("a", App(Var("id"), Lit("Int"))),
                    ("b", App(Var("id"), Lit("Str"))),
                )
            ),
        )
        self.sut.register_module(module("let", bindings=(binding("r", expression),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("let",))

    # [slug:type_link_old.check.type_error]
    def test_field_access_projects_single_field_record(self) -> None:
        """Verify field access unifies the target with a matching record shape."""

        expression = FieldAccess(Record((("a", Lit("Int")),)), "a")
        self.sut.register_module(module("field", bindings=(binding("x", expression),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("field", "x").body, TCon("Int"))

    # [slug:type_link_old.check.type_error]
    def test_unbound_variable_raises_type_error(self) -> None:
        """Verify an unbound variable reference is rejected."""

        self.sut.register_module(module("unbound", bindings=(binding("x", Var("nope")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_application_type_mismatch_raises(self) -> None:
        """Verify applying a non-function value is rejected."""

        self.sut.register_module(
            module("mismatch", bindings=(binding("x", App(Lit("Int"), Lit("Int"))),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error]
    def test_trait_method_call_discharges_concrete_constraint(self) -> None:
        """Verify a concrete trait method dispatch discharges its impl bound."""

        expression = TraitMethodCall("Show", "show", Lit("Int"), (Lit("Int"),))
        self.sut.register_module(
            module(
                "dispatch",
                traits=(show_trait(),),
                impls=(int_show_impl(),),
                bindings=(binding("s", expression),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("dispatch", "s").body, TCon("Str"))

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
    def test_trait_method_call_keeps_polymorphic_constraint(self) -> None:
        """Verify a polymorphic trait dispatch retains a quantified constraint."""

        expression = Lam(
            "x",
            TraitMethodCall("Show", "show", Var("x"), (Var("x"),)),
        )
        self.sut.register_module(module("poly", traits=(show_trait(),), bindings=(binding("f", expression),)))
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("poly", "f")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(scheme.constraints, (TraitConstraint("Show", TVar("t0")),))

    # [slug:type_link_old.check.coherence_error]
    def test_trait_method_call_of_invisible_trait_raises(self) -> None:
        """Verify dispatching an invisible trait name is rejected."""

        expression = TraitMethodCall("Nope", "m", Lit("Int"))
        self.sut.register_module(module("invisible", bindings=(binding("x", expression),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error]
    def test_trait_method_call_of_unknown_method_raises(self) -> None:
        """Verify dispatching an undeclared method name is rejected."""

        expression = TraitMethodCall("Show", "absent", Lit("Int"))
        self.sut.register_module(
            module("unknown", traits=(show_trait(),), bindings=(binding("x", expression),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.scc_ambiguous_constraint]
    def test_ambiguous_constraint_raises_coherence_error(self) -> None:
        """Verify a constraint variable absent from the generalized body is rejected."""

        trait = TraitDef(
            "Disp",
            "a",
            methods=(MethodSig("m", (), TCon("Int")),),
        )
        expression = TraitMethodCall("Disp", "m", identity_lambda())
        self.sut.register_module(
            module(
                "ambiguous",
                traits=(trait,),
                impls=(type_link_old_spec.TraitImpl("Disp", TFun(TVar("a"), TVar("a"))),),
                bindings=(binding("x", expression),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok] [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_retry_after_failure]
    def test_retry_after_failed_check_rechecks_unchecked_modules(self) -> None:
        """Verify a failed pass leaves modules unchecked and a retry re-checks them."""

        recursive = binding("bad", Lam("x", App(Var("x"), Var("x"))))
        self.sut.register_module(module("retry", bindings=(recursive,)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.update_module(module("retry", bindings=(binding("good", Lit("Int")),)))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("retry"))
        self.assertEqual(self.sut.query_binding_type("retry", "good").body, TCon("Int"))

    # [slug:type_link_old.update.missing_import] [slug:type_link_old_impl.update.preserve_on_error]
    def test_update_without_import_change_keeps_certified_dependents(self) -> None:
        """Verify a dependent that is not reverse-reachable from an update stays checked."""

        self.sut.register_module(module("leaf", bindings=(binding("f", Lit("Int")),)))
        self.sut.register_module(module("other", bindings=(binding("g", Lit("Str")),)))
        self.sut.check_workspace()
        self.sut.update_module(module("leaf", bindings=(binding("f", Lit("Str")),)))
        self.assertTrue(self.sut.is_module_checked("other"))
        report = self.sut.check_workspace()
        self.assertIn("leaf", report.checked_modules)
        self.assertIn("other", report.skipped_modules)

    # [slug:type_link_old.check.scc_ambiguity]
    def test_mutually_recursive_scc_generalizes(self) -> None:
        """Verify mutually recursive bindings are inferred jointly as one component."""

        first = binding("f", Lam("x", App(Var("g"), Var("x"))))
        second = binding("g", Lam("x", App(Var("f"), Var("x"))))
        self.sut.register_module(module("mutual", bindings=(first, second)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("mutual", "f").quantified,
            ("t0", "t1"),
        )

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.overlap_duplicates]
    def test_duplicate_associated_types_raise(self) -> None:
        """Verify duplicate associated type names within one trait are rejected."""

        duplicate = TraitDef("DupAssoc", "a", assoc_types=("Item", "Item"))
        self.sut.register_module(module("dup_assoc", traits=(duplicate,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.record_duplicate_fields]
    def test_duplicate_fields_in_impl_bound_raise(self) -> None:
        """Verify an impl bound record with duplicate fields is rejected."""

        trait = TraitDef("Bounded", "a")
        bound = TraitConstraint(
            "Bounded",
            TRecord((("x", TCon("Int")), ("x", TCon("Str")))),
        )
        impl = type_link_old_spec.TraitImpl("Bounded", TCon("Int"), bounds=(bound,))
        self.sut.register_module(module("bounded", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.record_duplicate_fields]
    def test_duplicate_fields_in_associated_binding_raise(self) -> None:
        """Verify an associated type binding with duplicate fields is rejected."""

        trait = TraitDef("Assoc", "a")
        assoc_type = TRecord((("x", TCon("Int")), ("x", TCon("Str"))))
        impl = type_link_old_spec.TraitImpl(
            "Assoc",
            TCon("Int"),
            assoc_bindings=(("Item", assoc_type),),
        )
        self.sut.register_module(module("assoc", traits=(trait,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old.check.cyclic_bound_discharge]
    def test_distinct_impl_heads_and_entailed_bounds_are_coherent(self) -> None:
        """Verify non-overlapping impls and discharged bounds certify a module."""

        first = TraitDef("First", "a")
        second = TraitDef("Second", "a")
        third = TraitDef("Third", "a")
        impls = (
            type_link_old_spec.TraitImpl("Second", TCon("Str")),
            type_link_old_spec.TraitImpl("First", TCon("Int")),
            type_link_old_spec.TraitImpl("First", TCon("Str")),
            type_link_old_spec.TraitImpl(
                "Third",
                TCon("Int"),
                bounds=(TraitConstraint("First", TCon("Int")),),
            ),
        )
        self.sut.register_module(
            module("coherent", traits=(first, second, third), impls=impls)
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("coherent",))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.supertrait_chain]
    def test_unknown_supertrait_reference_is_ignored(self) -> None:
        """Verify a declared supertrait absent from the closure does not break checking."""

        trait = TraitDef("Loose", "a", supertraits=("Missing",))
        self.sut.register_module(module("loose", traits=(trait,)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("loose",))

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.supertrait_chain]
    def test_bound_entailed_by_subtrait_impl(self) -> None:
        """Verify a bound satisfied only through a subtrait impl is discharged."""

        base = TraitDef("Base", "a")
        sub = TraitDef("Sub", "a", supertraits=("Base",))
        other = TraitDef("Other", "a")
        impls = (
            type_link_old_spec.TraitImpl("Base", TCon("Int")),
            type_link_old_spec.TraitImpl("Sub", TCon("Int")),
            type_link_old_spec.TraitImpl(
                "Other",
                TCon("Int"),
                bounds=(TraitConstraint("Base", TCon("Int")),),
            ),
        )
        self.sut.register_module(
            module("entailed", traits=(base, sub, other), impls=impls)
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("entailed",))

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.record_duplicate_fields]
    def test_supertrait_subsumed_constraint_is_dropped(self) -> None:
        """Verify a supertrait constraint is dropped when a subtrait constraint is kept."""

        base = TraitDef("Base", "a", methods=(MethodSig("bm", (), TCon("Int")),))
        sub = TraitDef(
            "Sub",
            "a",
            supertraits=("Base",),
            methods=(MethodSig("sm", (), TCon("Int")),),
        )
        expression = Lam(
            "x",
            Record(
                (
                    ("left", TraitMethodCall("Sub", "sm", Var("x"))),
                    ("right", TraitMethodCall("Base", "bm", Var("x"))),
                )
            ),
        )
        self.sut.register_module(
            module("subsume", traits=(base, sub), bindings=(binding("f", expression),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("subsume", "f")
        self.assertEqual(scheme.constraints, (TraitConstraint("Sub", TVar("t0")),))

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
    def test_consumer_generalizes_with_constrained_environment(self) -> None:
        """Verify a consumer generalizes while reading a constrained imported scheme."""

        constrained = Lam(
            "x",
            TraitMethodCall("Show", "show", Var("x"), (Var("x"),)),
        )
        self.sut.register_module(
            module(
                "poly2",
                traits=(show_trait(),),
                bindings=(binding("f", constrained),),
            )
        )
        self.sut.register_module(
            module(
                "consumer",
                imports=("poly2",),
                bindings=(binding("g", Lam("y", Var("poly2.f"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("poly2", "consumer"))

    # [slug:type_link_old.check.type_error]
    def test_expansive_let_value_binding(self) -> None:
        """Verify a let binding with an expansive value stays monomorphic."""

        expression = Let("v", applied_identity(), Var("v"))
        self.sut.register_module(module("let_expansive", bindings=(binding("x", expression),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("let_expansive", "x").body,
            TCon("Int"),
        )

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.check_topological_order]
    def test_shared_dependency_scc_orders_bindings(self) -> None:
        """Verify bindings sharing earlier dependencies form dependency-first components."""

        bindings = (
            binding("a", identity_lambda()),
            binding("b", App(Var("a"), Lit("Int"))),
            binding("c", Record((("p", Var("a")), ("q", Var("b"))))),
        )
        self.sut.register_module(module("shared", bindings=bindings))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("shared",))

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_commit_report]
    def test_batch_acyclic_staged_graph_commits(self) -> None:
        """Verify a batch staging an acyclic import graph commits successfully."""

        self.sut.register_module(module("z"))
        report = self.sut.apply_workspace_batch((module("a", imports=("z",)),))
        self.assertEqual(set(report.checked_modules), {"a", "z"})

    # [slug:type_link_old.check.type_error]
    def test_field_access_field_name_mismatch_raises(self) -> None:
        """Verify projecting an absent record field is rejected."""

        expression = FieldAccess(Record((("a", Lit("Int")),)), "b")
        self.sut.register_module(module("badfield", bindings=(binding("x", expression),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_closure]
    def test_resolve_projection_with_mismatched_trait_raises(self) -> None:
        """Verify a projection whose trait name differs from an impl head does not match."""

        declaration = TraitDef("Wrap", "a")
        impl = type_link_old_spec.TraitImpl("Wrap", TProj(TVar("a"), "Wrap", "Item"))
        self.sut.register_module(module("base", traits=(declaration,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "base",
                "Wrap",
                TProj(TCon("Int"), "Other", "Item"),
            )

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.record_duplicate_fields]
    def test_resolve_duplicate_record_head_does_not_match(self) -> None:
        """Verify record heads with duplicate fields never match a query target."""

        declaration = TraitDef("Dup", "a")
        head = TRecord((("x", TCon("Int")), ("x", TCon("Str"))))
        impl = type_link_old_spec.TraitImpl("Dup", head)
        self.sut.register_module(module("dup_head", traits=(declaration,), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "dup_head",
                "Dup",
                TRecord((("x", TCon("Int")),)),
            )

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
    def test_trait_method_signature_variables_instantiate(self) -> None:
        """Verify method signature variables and constructor return types instantiate."""

        declaration = TraitDef(
            "Bag",
            "a",
            methods=(
                MethodSig("wrap", (TVar("a"), TVar("b")), TCon("Box", (TVar("b"),))),
                MethodSig("peek", (TVar("a"),), TProj(TVar("a"), "Bag", "Item")),
            ),
        )
        expression = Lam(
            "x",
            Record(
                (
                    ("wrapped", TraitMethodCall("Bag", "wrap", Var("x"), (Var("x"), Var("x")))),
                    ("peeked", TraitMethodCall("Bag", "peek", Var("x"), (Var("x"),))),
                )
            ),
        )
        self.sut.register_module(
            module("bag", traits=(declaration,), bindings=(binding("f", expression),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("bag", "f")
        self.assertEqual(
            scheme.body,
            TFun(
                TVar("t0"),
                TRecord(
                    (
                        ("peeked", TProj(TVar("t0"), "Bag", "Item")),
                        ("wrapped", TCon("Box", (TVar("t0"),))),
                    )
                ),
            ),
        )

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.record_duplicate_fields]
    def test_nested_duplicate_record_fields_in_method_raise(self) -> None:
        """Verify a method signature with nested duplicate record fields is rejected."""

        inner = TRecord((("x", TCon("Int")), ("x", TCon("Str"))))
        trait = TraitDef(
            "Nest",
            "a",
            methods=(MethodSig("m", (TRecord((("outer", inner),)),), TCon("Int")),),
        )
        self.sut.register_module(module("nest", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.record_duplicate_fields]
    def test_duplicate_record_fields_behind_projection_raise(self) -> None:
        """Verify duplicate record fields nested under a projection are rejected."""

        inner = TRecord((("x", TCon("Int")), ("x", TCon("Str"))))
        trait = TraitDef(
            "Projected",
            "a",
            methods=(MethodSig("m", (TProj(inner, "Projected", "Item"),), TCon("Int")),),
        )
        self.sut.register_module(module("projected", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.supertrait_chain]
    def test_unentailed_bound_raises_coherence_error(self) -> None:
        """Verify a bound with no direct or supertrait entailing impl is rejected."""

        target = TraitDef("Target", "a")
        weird = TraitDef("Weird", "a", supertraits=("Target", "Missing"))
        other = TraitDef("Other", "a")
        impls = (
            type_link_old_spec.TraitImpl("Weird", TCon("Int")),
            type_link_old_spec.TraitImpl("Other", TCon("Int"), bounds=(TraitConstraint("Target", TCon("Str")),)),
        )
        self.sut.register_module(
            module("unentailed", traits=(target, weird, other), impls=impls)
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
    def test_constraints_on_distinct_targets_are_retained(self) -> None:
        """Verify constraints over distinct type variables are all retained and renamed."""

        expression = Lam(
            "x",
            Lam(
                "y",
                Record(
                    (
                        ("left", TraitMethodCall("Show", "show", Var("x"), (Var("x"),))),
                        ("right", TraitMethodCall("Show", "show", Var("y"), (Var("y"),))),
                    )
                ),
            ),
        )
        self.sut.register_module(
            module("distinct", traits=(show_trait(),), bindings=(binding("f", expression),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("distinct", "f")
        self.assertEqual(
            scheme.constraints,
            (
                TraitConstraint("Show", TVar("t0")),
                TraitConstraint("Show", TVar("t1")),
            ),
        )
    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.supertrait_chain]
    def test_unentailed_impl_bound_raises(self) -> None:
        """Verify an impl whose declared bound cannot be discharged is rejected."""

        base = TraitDef("Base", "a")
        derived = TraitDef("Derived", "a", supertraits=("Base",))
        self.sut.register_module(
            module(
                "unbounded",
                traits=(base, derived),
                impls=(
                    type_link_old_spec.TraitImpl(
                        "Derived",
                        TCon("Int"),
                        bounds=(TraitConstraint("Base", TCon("Str")),),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_field_access_projects_field_from_wider_record(self) -> None:
        """Verify projecting a field from a record with additional fields succeeds."""

        expression = FieldAccess(
            Record((("a", Lit("Int")), ("b", Lit("Str")))),
            "a",
        )
        self.sut.register_module(module("wider", bindings=(binding("x", expression),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("wider", "x").body, TCon("Int"))

    # [slug:type_link_old.check.type_error]
    def test_field_access_on_variable_unifies_record_shape(self) -> None:
        """Verify field access on a variable binds it to the projected record shape."""

        expression = Lam("r", FieldAccess(Var("r"), "a"))
        self.sut.register_module(module("project", bindings=(binding("f", expression),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("project", "f").body,
            TFun(TRecord((("a", TVar("t0")),)), TVar("t0")),
        )

    # [slug:type_link_old.check.type_error]
    def test_field_access_on_non_record_raises(self) -> None:
        """Verify projecting from a non-record type is rejected."""

        expression = FieldAccess(Lit("Int"), "a")
        self.sut.register_module(module("nonrecord", bindings=(binding("x", expression),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_trait_method_arity_mismatch_raises(self) -> None:
        """Verify dispatching a trait method with the wrong argument count is rejected."""

        expression = TraitMethodCall("Show", "show", Lit("Int"))
        self.sut.register_module(
            module(
                "arity",
                traits=(show_trait(),),
                impls=(int_show_impl(),),
                bindings=(binding("x", expression),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.batch.commit_ok] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.report_partition]
    def test_batch_skips_unaffected_certified_modules(self) -> None:
        """Verify a batch skips certified modules unaffected by the staged changes."""

        self.sut.register_module(module("base", bindings=(binding("f", Lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (module("staged", imports=("base",), bindings=(binding("g", identity_lambda()),)),)
        )
        self.assertEqual(report.checked_modules, ("staged",))
        self.assertEqual(report.skipped_modules, ("base",))
        self.assertEqual(report.total_bindings, 1)
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.assertEqual(self.sut.recheck_count("staged"), 1)
    # [slug:type_link_old.check.type_error]
    def test_application_record_field_mismatch_raises(self) -> None:
        """Verify applying a function expecting one record shape to another is rejected."""

        expression = App(
            Lam("r", FieldAccess(Var("r"), "a")),
            Record((("b", Lit("Str")),)),
        )
        self.sut.register_module(module("fieldies", bindings=(binding("x", expression),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_application_projects_matching_record_field(self) -> None:
        """Verify applying a projecting function to a matching record succeeds."""

        expression = App(
            Lam("r", FieldAccess(Var("r"), "a")),
            Record((("a", Lit("Int")),)),
        )
        self.sut.register_module(module("fieldmatch", bindings=(binding("x", expression),)))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("fieldmatch", "x").body,
            TCon("Int"),
        )

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.supertrait_chain]
    def test_constraint_discharged_through_subtrait_impl(self) -> None:
        """Verify a concrete constraint is discharged by a subtrait implementation."""

        base = TraitDef("Base", "a", methods=(MethodSig("m", (), TCon("Int")),))
        derived = TraitDef("Derived", "a", supertraits=("Base",))
        weird = TraitDef("Weird", "a", supertraits=("Base",))
        other = TraitDef("Other", "a")
        impls = (
            type_link_old_spec.TraitImpl("Other", TCon("Str")),
            type_link_old_spec.TraitImpl(
                "Weird",
                TCon("Str"),
                bounds=(TraitConstraint("Base", TCon("Str")),),
            ),
            type_link_old_spec.TraitImpl(
                "Derived",
                TCon("Int"),
                bounds=(TraitConstraint("Base", TCon("Int")),),
            ),
        )
        dispatch = binding("x", TraitMethodCall("Base", "m", Lit("Int")))
        self.sut.register_module(
            module(
                "subimpl",
                traits=(base, derived, weird, other),
                impls=impls,
                bindings=(dispatch,),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("subimpl",))

    # [slug:type_link_old.check.cyclic_bound_discharge]
    def test_undischargeable_constraint_raises(self) -> None:
        """Verify a concrete constraint with no matching impl is rejected."""

        base = TraitDef("Base", "a", methods=(MethodSig("m", (), TCon("Int")),))
        dispatch = binding("x", TraitMethodCall("Base", "m", Lit("Int")))
        self.sut.register_module(
            module("nodispatch", traits=(base,), bindings=(dispatch,))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.supertrait_chain]
    def test_supertrait_impl_without_bounds_is_accepted(self) -> None:
        """Verify an impl's own trait entails its declared supertrait closure."""

        base = TraitDef("Base", "a")
        derived = TraitDef("Derived", "a", supertraits=("Base",))
        self.sut.register_module(
            module(
                "own_trait",
                traits=(base, derived),
                impls=(type_link_old_spec.TraitImpl("Derived", TCon("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("own_trait",))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.supertrait_chain]
    def test_diamond_supertrait_hierarchy_is_accepted(self) -> None:
        """Verify a diamond supertrait hierarchy is entailed by the impl's own trait."""

        base = TraitDef("Base", "a")
        left = TraitDef("Left", "a", supertraits=("Base",))
        right = TraitDef("Right", "a", supertraits=("Base",))
        diamond = TraitDef("Diamond", "a", supertraits=("Left", "Right"))
        self.sut.register_module(
            module(
                "diamond",
                traits=(base, left, right, diamond),
                impls=(type_link_old_spec.TraitImpl("Diamond", TCon("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("diamond",))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.supertrait_chain]
    def test_subtrait_impl_stands_in_for_supertrait(self) -> None:
        """Verify a subtrait impl is accepted as entailing its supertrait."""

        base = TraitDef("Base", "a")
        sub = TraitDef("Sub", "a", supertraits=("Base",))
        self.sut.register_module(
            module(
                "substitute",
                traits=(base, sub),
                impls=(type_link_old_spec.TraitImpl("Sub", TCon("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("substitute",))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:09:43Z
# LAST_CHANGED: 2026-11-21T03:58:53Z
# CHANGES:
# - [2026-11-21T03:58:53Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T03:58:53Z
# CROSS_QA_A_AUDIT: 2026-11-21T04:09:41Z
# CROSS_QA_B_AUDIT: 2026-11-21T04:09:43Z
# QA_AUDIT: 2026-11-21T03:58:53Z
# TEST_REQ_AUDIT: 2026-11-21T03:59:03Z
# --- END AUTOFAB METADATA ---

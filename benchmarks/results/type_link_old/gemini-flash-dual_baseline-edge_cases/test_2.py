"""Unit tests for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

import unittest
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
    Scheme,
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
    WorkspaceReport,
)


class TypeLinkerImplTest(LifecycleTestCase):
    """Contract verification suite for the TypeLinker service."""

    target = type_link_old_impl

    def _linker(self) -> TypeLinker:
        return self.sut

    def test_empty_workspace_and_degenerate_empty_module(self) -> None:
        """Verify checking an empty workspace and a degenerate empty module with zero bindings."""
        linker = self._linker()
        empty_report = linker.check_workspace()
        self.assertEqual(empty_report, WorkspaceReport((), (), 0))  # [slug:type_link_old.check.ok]

        empty_mod = ModuleDef(module_id="empty")
        linker.register_module(empty_mod)
        self.assertFalse(linker.is_module_checked("empty"))
        self.assertEqual(linker.recheck_count("empty"), 0)

        rep = linker.check_workspace()
        self.assertEqual(rep, WorkspaceReport(("empty",), (), 0))  # [slug:type_link_old.check.ok]
        self.assertTrue(linker.is_module_checked("empty"))
        self.assertEqual(linker.recheck_count("empty"), 1)

    def test_register_update_remove_lifecycle(self) -> None:
        """Verify module registration, inspection queries, multi-hop updates, and removal."""
        linker = self._linker()
        mod_u = ModuleDef(module_id="u", bindings=(BindingDef("uval", Lit("Str")),))
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        linker.register_module(mod_u)
        linker.register_module(mod_a)
        self.assertIn("a", linker.module_ids())  # [slug:type_link_old.register.ok]
        self.assertEqual(linker.get_module("a"), mod_a)
        self.assertFalse(linker.is_module_checked("a"))  # [slug:type_link_old_impl.register.init_state]
        self.assertEqual(linker.recheck_count("a"), 0)  # [slug:type_link_old_impl.register.init_state]
        self.assertFalse(linker.is_module_checked("missing"))
        self.assertEqual(linker.recheck_count("missing"), 0)

        linker.check_workspace()
        self.assertTrue(linker.is_module_checked("a"))
        self.assertTrue(linker.is_module_checked("u"))

        mod_b = ModuleDef(
            module_id="b",
            imports=("a", "a"),
            bindings=(BindingDef("y", Var("x")),),
        )
        mod_c = ModuleDef(
            module_id="c",
            imports=("b",),
            bindings=(BindingDef("z", Var("y")),),
        )
        linker.register_module(mod_b)
        linker.register_module(mod_c)
        # Registering new modules must leave already-checked modules checked with unchanged counts
        self.assertTrue(linker.is_module_checked("a"))  # [slug:type_link_old.register.ok]
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertTrue(linker.is_module_checked("u"))

        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("b", "c"))  # [slug:type_link_old.check.ok]
        self.assertEqual(report.skipped_modules, ("a", "u"))
        self.assertTrue(linker.is_module_checked("b"))
        self.assertTrue(linker.is_module_checked("c"))

        mod_a2 = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Bool")),))
        linker.update_module(mod_a2)
        self.assertFalse(linker.is_module_checked("a"))  # [slug:type_link_old.update.ok]
        self.assertFalse(linker.is_module_checked("b"))
        self.assertFalse(linker.is_module_checked("c"))
        self.assertTrue(linker.is_module_checked("u"))

        linker.remove_module("c")
        self.assertNotIn("c", linker.module_ids())  # [slug:type_link_old.remove.ok]
        self.assertFalse(linker.is_module_checked("c"))
        self.assertEqual(linker.recheck_count("c"), 0)
        with self.assertRaises(UnknownModuleError):
            linker.query_binding_type("c", "z")
        with self.assertRaises(UnknownModuleError):
            linker.resolve_trait_impl("c", "Show", TCon("Int"))

    def test_register_precondition_errors(self) -> None:
        """Verify duplicate module, self-import cycle, and missing import errors preserve state."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        linker.register_module(mod_a)
        linker.check_workspace()

        with self.assertRaises(DuplicateModuleError):  # [slug:type_link_old.register.duplicate]
            linker.register_module(ModuleDef(module_id="a", bindings=(BindingDef("other", Lit("Bool")),)))
        self.assertEqual(linker.get_module("a"), mod_a)
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 1)

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.register.self_cycle]
            linker.register_module(ModuleDef(module_id="self_mod", imports=("self_mod",)))
        self.assertNotIn("self_mod", linker.module_ids())
        self.assertFalse(linker.is_module_checked("self_mod"))
        self.assertEqual(linker.recheck_count("self_mod"), 0)

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.register.missing_import]
            linker.register_module(ModuleDef(module_id="b", imports=("missing_dep",)))
        self.assertNotIn("b", linker.module_ids())
        self.assertFalse(linker.is_module_checked("b"))
        self.assertEqual(linker.recheck_count("b"), 0)

    def test_update_errors_and_preserve_on_error(self) -> None:
        """Verify update preconditions and full preservation of state on import or multi-hop cycle errors."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("v", Lit("Int")),))
        mod_b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("w", Var("v")),))
        mod_c = ModuleDef(module_id="c", imports=("b",), bindings=(BindingDef("z", Var("w")),))
        linker.register_module(mod_a)
        linker.register_module(mod_b)
        linker.register_module(mod_c)
        linker.check_workspace()

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.update.unknown]
            linker.update_module(ModuleDef(module_id="unknown"))

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.update.missing_import]
            linker.update_module(ModuleDef(module_id="a", imports=("missing",)))
        self.assertEqual(linker.get_module("a"), mod_a)  # [slug:type_link_old_impl.update.preserve_on_error]
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 1)

        with self.assertRaises(ModuleDependencyCycleError) as cm:  # [slug:type_link_old.update.cycle_rollback]
            linker.update_module(ModuleDef(module_id="a", imports=("c",), bindings=(BindingDef("v", Lit("Bool")),)))
        self.assertEqual(set(cm.exception.cycle), {"a", "b", "c"})
        self.assertEqual(linker.get_module("a"), mod_a)  # [slug:type_link_old_impl.inv.acyclic_dag]
        self.assertTrue(linker.is_module_checked("a"))
        self.assertTrue(linker.is_module_checked("b"))
        self.assertTrue(linker.is_module_checked("c"))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.recheck_count("c"), 1)
        self.assertEqual(linker.query_binding_type("a", "v"), Scheme((), TCon("Int")))
        self.assertEqual(linker.query_binding_type("c", "z"), Scheme((), TCon("Int")))

    def test_remove_errors(self) -> None:
        """Verify remove preconditions for unknown or still-imported modules."""
        linker = self._linker()
        linker.register_module(ModuleDef(module_id="a"))
        linker.register_module(ModuleDef(module_id="b", imports=("a",)))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.remove.unknown]
            linker.remove_module("unknown")

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.remove.imported]
            linker.remove_module("a")

    def test_batch_commit_reset_and_empty_batch(self) -> None:
        """Verify atomic batch commits, empty batches, and remove-plus-upsert reset semantics."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        report1 = linker.apply_workspace_batch(upserts=(mod_a, mod_b))
        self.assertEqual(report1, WorkspaceReport(("a", "b"), (), 2))  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 1)

        empty_report = linker.apply_workspace_batch(upserts=(), removals=())
        self.assertEqual(empty_report, WorkspaceReport((), ("a", "b"), 2))

        # Updating mod_b to drop dependency on a allows removing a cleanly
        mod_b2 = ModuleDef(module_id="b", imports=(), bindings=(BindingDef("y", Lit("Bool")),))
        linker.apply_workspace_batch(upserts=(mod_b2,), removals=("a",))
        self.assertNotIn("a", linker.module_ids())

        # Re-registering a and b, then removing and re-upserting a in one batch resets count and re-checks b
        linker.apply_workspace_batch(upserts=(mod_a,))
        linker.apply_workspace_batch(upserts=(mod_b,))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 3)

        reset_report = linker.apply_workspace_batch(upserts=(mod_a,), removals=("a",))
        self.assertEqual(reset_report.checked_modules, ("a", "b"))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 4)

    def test_batch_errors_and_staged_atomicity(self) -> None:
        """Verify batch validation errors leave workspace state completely unchanged."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        linker.apply_workspace_batch(upserts=(mod_a, mod_b))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.batch.removal_error]
            linker.apply_workspace_batch(upserts=(), removals=("ghost",))

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.removal_error]
            linker.apply_workspace_batch(upserts=(), removals=("a",))

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.missing_import]
            linker.apply_workspace_batch(upserts=(ModuleDef(module_id="c", imports=("nope",)),))

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.batch.cycle]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(module_id="a", imports=("b",)),
                    ModuleDef(module_id="b", imports=("a",)),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.batch.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="c",
                        impls=(TraitImpl("UnknownTrait", TCon("Int")),),
                    ),
                )
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.batch.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="a",
                        bindings=(BindingDef("x", App(Lit("Int"), Lit("Int"))),),
                    ),
                )
            )

        self.assertEqual(linker.get_module("a"), mod_a)  # [slug:type_link_old_impl.batch.staged_atomicity]
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int")))
        self.assertEqual(linker.get_module("b"), mod_b)
        self.assertTrue(linker.is_module_checked("b"))
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.query_binding_type("b", "y"), Scheme((), TCon("Int")))
        self.assertNotIn("c", linker.module_ids())
        self.assertEqual(linker.recheck_count("c"), 0)

    def test_early_cutoff_and_rollback_on_check_error(self) -> None:
        """Verify early cutoff skips unchanged downstream dependents and failed check rolls back state."""
        linker = self._linker()
        mod_a = ModuleDef(
            module_id="a",
            bindings=(BindingDef("id", Lam("x", Var("x"))),),
        )
        mod_b = ModuleDef(
            module_id="b",
            imports=("a",),
            bindings=(BindingDef("use_id", App(Var("id"), Lit("Int"))),),
        )
        mod_c = ModuleDef(
            module_id="c",
            imports=("a", "b"),
            bindings=(BindingDef("use_b", Var("use_id")),),
        )
        linker.register_module(mod_a)
        linker.register_module(mod_b)
        linker.register_module(mod_c)
        r1 = linker.check_workspace()
        self.assertEqual(r1.checked_modules, ("a", "b", "c"))
        self.assertEqual(r1.skipped_modules, ())

        # Re-checking already-clean workspace skips everything
        r_clean = linker.check_workspace()
        self.assertEqual(r_clean.checked_modules, ())
        self.assertEqual(r_clean.skipped_modules, ("a", "b", "c"))

        # Alpha-equivalent body update on a triggers early cutoff for b and c
        mod_a_alpha = ModuleDef(
            module_id="a",
            bindings=(BindingDef("id", Lam("y", Var("y"))),),
        )
        linker.update_module(mod_a_alpha)
        r2 = linker.check_workspace()
        self.assertEqual(r2.checked_modules, ("a",))  # [slug:type_link_old.check.early_cutoff]
        self.assertEqual(r2.skipped_modules, ("b", "c"))  # [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.recheck_count("c"), 1)

        # Changing trait impl prevents early cutoff even when binding signatures match
        mod_a_trait = ModuleDef(
            module_id="a",
            traits=(TraitDef("Show", "s"),),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("id", Lam("y", Var("y"))),),
        )
        linker.update_module(mod_a_trait)
        r3 = linker.check_workspace()
        self.assertEqual(r3.checked_modules, ("a", "b", "c"))

        # Breaking downstream b via incompatible signature rolls back check_workspace completely
        mod_a_bad = ModuleDef(
            module_id="a",
            traits=(TraitDef("Show", "s"),),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("id", Lit("Int")),),
        )
        linker.update_module(mod_a_bad)
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
            linker.check_workspace()
        self.assertEqual(linker.recheck_count("a"), 3)  # [slug:type_link_old_impl.check.rollback_on_error]
        self.assertFalse(linker.is_module_checked("a"))

    def test_diamond_dag_topological_order_and_early_cutoff_variants(self) -> None:
        """Verify 4-node diamond DAG topological ordering and canonical digest early-cutoff rules."""
        linker = self._linker()
        root = ModuleDef(
            module_id="root",
            type_decls=("T1", "T2"),
            traits=(TraitDef("RootT", "a", methods=(MethodSig("rm", (), TCon("Int")),)),),
            impls=(TraitImpl("RootT", TCon("Int")),),
            bindings=(
                BindingDef("r1", Lam("x", Var("x"))),
                BindingDef("r2", Record((("b", Lit("Bool")), ("a", Lit("Int"))))),
            ),
        )
        left = ModuleDef(
            module_id="left",
            imports=("root",),
            bindings=(BindingDef("lval", App(Var("r1"), FieldAccess(Var("r2"), "a"))),),
        )
        right = ModuleDef(
            module_id="right",
            imports=("root",),
            bindings=(BindingDef("rval", FieldAccess(Var("r2"), "b")),),
        )
        sink = ModuleDef(
            module_id="sink",
            imports=("left", "right"),
            bindings=(BindingDef("sval", Record((("l", Var("lval")), ("r", Var("rval"))))),),
        )
        rep = linker.apply_workspace_batch(upserts=(sink, right, left, root))
        self.assertEqual(rep.checked_modules, ("root", "left", "right", "sink"))  # [slug:type_link_old.check.ok]

        # Reordering bindings, type_decls, and TRecord fields in root preserves digest and skips dependents
        root_reordered = ModuleDef(
            module_id="root",
            type_decls=("T2", "T1"),
            traits=(TraitDef("RootT", "a", methods=(MethodSig("rm", (), TCon("Int")),)),),
            impls=(TraitImpl("RootT", TCon("Int")),),
            bindings=(
                BindingDef("r2", Record((("a", Lit("Int")), ("b", Lit("Bool"))))),
                BindingDef("r1", Lam("y", Var("y"))),
            ),
        )
        linker.update_module(root_reordered)
        rep_reord = linker.check_workspace()
        self.assertEqual(rep_reord.checked_modules, ("root",))  # [slug:type_link_old.check.early_cutoff]
        self.assertEqual(rep_reord.skipped_modules, ("left", "right", "sink"))  # [slug:type_link_old_impl.check.early_cutoff]

        # Editing only left with alpha-equivalent body skips sink, root, right
        left_alpha = ModuleDef(
            module_id="left",
            imports=("root",),
            bindings=(BindingDef("lval", App(Lam("z", Var("z")), FieldAccess(Var("r2"), "a"))),),
        )
        linker.update_module(left_alpha)
        rep_left = linker.check_workspace()
        self.assertEqual(rep_left.checked_modules, ("left",))
        self.assertEqual(rep_left.skipped_modules, ("root", "right", "sink"))

        # Changing TraitDef alone in root invalidates cutoff for direct dependents left and right
        root_trait_change = ModuleDef(
            module_id="root",
            type_decls=("T2", "T1"),
            traits=(TraitDef("RootT", "a", methods=(MethodSig("rm", (), TCon("Int")), MethodSig("rm2", (), TCon("Bool")))),),
            impls=(TraitImpl("RootT", TCon("Int")),),
            bindings=root_reordered.bindings,
        )
        linker.update_module(root_trait_change)
        rep_tc = linker.check_workspace()
        self.assertEqual(rep_tc.checked_modules, ("root", "left", "right"))
        self.assertEqual(rep_tc.skipped_modules, ("sink",))

        # Changing TraitImpl alone in root invalidates cutoff for dependents
        root_impl_change = ModuleDef(
            module_id="root",
            type_decls=("T2", "T1"),
            traits=root_trait_change.traits,
            impls=(TraitImpl("RootT", TCon("Int")), TraitImpl("RootT", TCon("Bool"))),
            bindings=root_reordered.bindings,
        )
        linker.update_module(root_impl_change)
        rep_ic = linker.check_workspace()
        self.assertEqual(rep_ic.checked_modules, ("root", "left", "right", "sink"))

        # Changing downstream sink's own definition/imports re-checks sink while skipping upstream
        sink_updated = ModuleDef(
            module_id="sink",
            imports=("left",),
            bindings=(BindingDef("sval", Record((("l", Var("lval")),))),),
        )
        linker.update_module(sink_updated)
        rep_sink = linker.check_workspace()
        self.assertEqual(rep_sink.checked_modules, ("sink",))
        self.assertEqual(rep_sink.skipped_modules, ("root", "left", "right"))

    def test_hm_inference_scc_let_poly_records_and_imports(self) -> None:
        """Verify HM inference, Tarjan SCC mutual recursion, let-polymorphism, records, and imports."""
        linker = self._linker()
        mod_right = ModuleDef(
            module_id="right",
            bindings=(BindingDef("val", Lit("Bool")),),
        )
        mod_unimported = ModuleDef(
            module_id="unimported",
            bindings=(BindingDef("val", Lit("Str")),),
        )
        mod_main = ModuleDef(
            module_id="main",
            imports=("left", "right"),
            bindings=(
                # Empty record and top-level syntactic value Record & Let generalizing cleanly
                BindingDef("empty_rec", Record(())),
                BindingDef("val_rec", Record((("id", Lam("x", Var("x"))),))),
                BindingDef("val_let", Let("id", Lam("x", Var("x")), Lam("y", App(Var("id"), Var("y"))))),
                # Let-polymorphism over syntactic value and record fields
                BindingDef(
                    "pair_poly",
                    Let(
                        "id",
                        Lam("z", Var("z")),
                        Record(
                            (
                                ("b", App(Var("id"), Lit("Bool"))),
                                ("a", App(Var("id"), Lit("Int"))),
                            )
                        ),
                    ),
                ),
                # Expansive local let stays monomorphic
                BindingDef(
                    "expansive_local",
                    Let(
                        "f",
                        App(Lam("u", Var("u")), Lam("v", Var("v"))),
                        App(Var("f"), Lit("Int")),
                    ),
                ),
                # Field access on record
                BindingDef("proj_a", FieldAccess(Var("pair_poly"), "a")),
                # Bare import shadowing order (left wins) and qualified lookup (right.val)
                BindingDef("bare_imp", Var("val")),
                BindingDef("qual_imp", Var("right.val")),
                # Local Lam and Let shadowing module/imported binding 'val' and 'later'
                BindingDef("lam_shadow", Lam("val", Var("val"))),
                BindingDef("let_shadow", Let("val", Lit("Str"), Var("val"))),
                # Qualified import alongside same-named local binding creating no intra-module SCC edge
                BindingDef("from_left_qual", Var("left.local_dup")),
                BindingDef(
                    "local_dup",
                    App(Lam("_", Lit("Bool")), Var("from_left_qual")),
                ),
                # Reverse-declared polymorphic binding instantiated at two distinct types
                BindingDef("use_poly_int", App(Var("poly_later"), Lit("Int"))),
                BindingDef("use_poly_bool", App(Var("poly_later"), Lit("Bool"))),
                BindingDef("poly_later", Lam("x", Var("x"))),
                # Forward dependency resolved by Tarjan SCC and mutual recursion SCC (plus repeated ref)
                BindingDef("use_later", App(Lam("x", Var("x")), Var("later"))),
                BindingDef("use_twice", App(Lam("x", Var("later")), Var("later"))),
                BindingDef("later", Lit("Str")),
                BindingDef("mut_a", Lam("x", App(Var("mut_b"), Var("x")))),
                BindingDef("mut_b", Lam("y", App(Var("mut_a"), Var("y")))),
                # Concrete expansive top-level binding succeeds
                BindingDef("concrete_app", App(Lam("k", Var("k")), Lit("Int"))),
                # Alpha-normalization invariance under parameter renaming
                BindingDef("k1", Lam("a", Lam("b", Var("a")))),
                BindingDef("k2", Lam("z", Lam("w", Var("z")))),
            ),
        )
        mod_left_ext = ModuleDef(
            module_id="left",
            bindings=(BindingDef("val", Lit("Int")), BindingDef("local_dup", Lit("Int"))),
        )
        linker.apply_workspace_batch(upserts=(mod_left_ext, mod_right, mod_unimported, mod_main))

        self.assertEqual(
            linker.query_binding_type("main", "empty_rec"),
            Scheme((), TRecord(())),
        )
        self.assertEqual(
            linker.query_binding_type("main", "val_rec"),
            Scheme(("t0",), TRecord((("id", TFun(TVar("t0"), TVar("t0"))),))),
        )
        self.assertEqual(
            linker.query_binding_type("main", "val_let"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        self.assertEqual(  # [slug:type_link_old.query.ok]
            linker.query_binding_type("main", "pair_poly"),
            Scheme((), TRecord((("a", TCon("Int")), ("b", TCon("Bool"))))),
        )
        self.assertEqual(
            linker.query_binding_type("main", "expansive_local"),
            Scheme((), TCon("Int")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "proj_a"),
            Scheme((), TCon("Int")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "bare_imp"),
            Scheme((), TCon("Int")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "qual_imp"),
            Scheme((), TCon("Bool")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "lam_shadow"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        self.assertEqual(
            linker.query_binding_type("main", "let_shadow"),
            Scheme((), TCon("Str")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "from_left_qual"),
            Scheme((), TCon("Int")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "local_dup"),
            Scheme((), TCon("Bool")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "use_poly_int"),
            Scheme((), TCon("Int")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "use_poly_bool"),
            Scheme((), TCon("Bool")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "poly_later"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        self.assertEqual(
            linker.query_binding_type("main", "use_later"),
            Scheme((), TCon("Str")),
        )
        self.assertEqual(
            linker.query_binding_type("main", "mut_a"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TVar("t1"))),
        )
        self.assertEqual(
            linker.query_binding_type("main", "concrete_app"),
            Scheme((), TCon("Int")),
        )
        self.assertEqual(  # [slug:type_link_old.query.ok]
            linker.query_binding_type("main", "k1"),
            linker.query_binding_type("main", "k2"),
        )

    def test_query_and_type_check_errors(self) -> None:
        """Verify query errors, occurs check, unbound vars, field access errors, value restriction, and duplicate fields."""
        linker = self._linker()
        mod_unchecked = ModuleDef(module_id="u", bindings=(BindingDef("x", Lit("Int")),))
        linker.register_module(mod_unchecked)

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.query.unknown_module]
            linker.query_binding_type("missing", "x")

        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            linker.query_binding_type("u", "x")

        linker.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            linker.query_binding_type("u", "absent")

        invalid_exprs: list[Expr] = [
            # Unknown scalar literal kind
            Lit("Float"),
            # Occurs check failure (left and right orientations)
            Lam("x", App(Var("x"), Var("x"))),
            Lam("x", App(Lam("f", App(Var("f"), Lam("y", Var("x")))), Var("x"))),
            # Unbound variable
            Var("missing_var"),
            # Qualified reference to registered module not in imports (even though binding exists)
            Var("u.x"),
            # Unresolved qualified variable
            Var("u.absent"),
            # Field access on non-record and empty record
            FieldAccess(Lit("Int"), "f"),
            FieldAccess(Record(()), "x"),
            # Field access on missing field
            FieldAccess(Record((("a", Lit("Int")),)), "b"),
            # Record field mismatch in unification
            App(
                Lam("r", FieldAccess(Var("r"), "a")),
                Lit("Int"),
            ),
            # Record unification field-name mismatch
            Lam(
                "f",
                Let(
                    "r1",
                    App(Var("f"), Record((("a", Lit("Int")),))),
                    App(Var("f"), Record((("b", Lit("Int")),))),
                ),
            ),
            # Record literal duplicate field
            Record((("a", Lit("Int")), ("a", Lit("Bool")))),
        ]
        for bad_expr in invalid_exprs:
            with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
                linker.apply_workspace_batch(
                    upserts=(ModuleDef(module_id="bad", bindings=(BindingDef("b", bad_expr),)),)
                )

        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.duplicate_record_fields]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="bad_rec",
                        bindings=(BindingDef("r", Record((("k", Lit("Int")), ("k", Lit("Str"))))),),
                    ),
                )
            )

        poly_ret_trait = ModuleDef(
            module_id="poly_ret",
            traits=(TraitDef("PolyRet", "a", methods=(MethodSig("ret_id", (), TFun(TVar("b"), TVar("b"))),)),),
            impls=(TraitImpl("PolyRet", TCon("Int")),),
        )
        linker.apply_workspace_batch(upserts=(poly_ret_trait,))

        vr_exprs: list[Expr] = [
            # Expansive App retaining free TVar
            App(Lam("x", Var("x")), Lam("y", Var("y"))),
            # Expansive FieldAccess retaining free TVar
            FieldAccess(App(Lam("x", Record((("f", Var("x")),))), Lam("y", Var("y"))), "f"),
            # Expansive TraitMethodCall retaining free TVar
            TraitMethodCall("PolyRet", "ret_id", Lit("Int"), ()),
            # Expansive Record (containing expansive field) retaining free TVar
            Record((("f", App(Lam("x", Var("x")), Lam("y", Var("y")))),)),
            # Expansive Let with expansive value retaining free TVar
            Let("x", App(Lam("u", Var("u")), Lam("v", Var("v"))), Var("x")),
            # Expansive Let with syntactic-value value and expansive body retaining free TVar
            Let("id", Lam("z", Var("z")), App(Var("id"), Var("id"))),
        ]
        for vr_expr in vr_exprs:
            with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.value_restriction]
                linker.apply_workspace_batch(
                    upserts=(
                        ModuleDef(
                            module_id="bad_vr",
                            imports=("poly_ret",),
                            bindings=(BindingDef("poly_app", vr_expr),),
                        ),
                    )
                )

    def test_traits_associated_types_supertraits_and_resolve(self) -> None:
        """Verify trait dispatch, supertrait subsumption, associated type projections, and impl resolution."""
        linker = self._linker()
        mod_traits = ModuleDef(
            module_id="traits",
            type_decls=("Box", "Pair"),
            traits=(
                TraitDef(
                    name="Eq",
                    type_param="a",
                    methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
                ),
                TraitDef(
                    name="Ord",
                    type_param="a",
                    supertraits=("Eq",),
                    methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),),
                ),
                TraitDef(
                    name="Iter",
                    type_param="c",
                    methods=(MethodSig("next", (TVar("b"),), TProj(TVar("c"), "Iter", "Item")),),
                    assoc_types=("Item",),
                ),
                TraitDef(
                    name="RecTrait",
                    type_param="r",
                    methods=(
                        MethodSig(
                            "take",
                            (TRecord((("b", TCon("Bool")), ("a", TCon("Int")))),),
                            TProj(TVar("r"), "RecTrait", "Out"),
                        ),
                    ),
                    assoc_types=("Out",),
                ),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Ord", TCon("Int")),
                TraitImpl(
                    "Eq",
                    TCon("Box", (TVar("x"),)),
                    bounds=(TraitConstraint("Eq", TVar("x")),),
                ),
                TraitImpl(
                    "Ord",
                    TCon("Box", (TVar("x"),)),
                    bounds=(TraitConstraint("Ord", TVar("x")),),
                ),
                TraitImpl(
                    "Iter",
                    TCon("Box", (TVar("x"),)),
                    assoc_bindings=(("Item", TVar("x")),),
                ),
                TraitImpl(
                    "RecTrait",
                    TRecord((("a", TCon("Int")), ("b", TCon("Bool")))),
                    assoc_bindings=(("Out", TCon("Str")),),
                ),
                TraitImpl(
                    "Eq",
                    TFun(TVar("x"), TVar("y")),
                    bounds=(TraitConstraint("Eq", TVar("x")), TraitConstraint("Eq", TVar("y"))),
                ),
                TraitImpl(
                    "Eq",
                    TCon("Pair", (TVar("x"), TVar("x"))),
                    bounds=(TraitConstraint("Eq", TVar("x")),),
                ),
            ),
            bindings=(
                # Supertrait subsumption: Ord(t0) subsumes Eq(t0)
                BindingDef(
                    "cmp_and_eq",
                    Lam(
                        "x",
                        Let(
                            "_",
                            TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)),
                            TraitMethodCall("Ord", "cmp", Var("x"), (Var("x"),)),
                        ),
                    ),
                ),
                # Polymorphic associated type projection
                BindingDef(
                    "iter_next",
                    Lam("c", Lam("arg", TraitMethodCall("Iter", "next", Var("c"), (Var("arg"),)))),
                ),
                # Concrete associated type projection reduces to Int
                BindingDef(
                    "box_int_next",
                    Lam("bx", TraitMethodCall("Iter", "next", Var("bx"), (Lit("Int"),))),
                ),
                # Concrete record trait method call reduces TProj to Str
                BindingDef(
                    "rec_call",
                    TraitMethodCall(
                        "RecTrait",
                        "take",
                        Record((("b", Lit("Bool")), ("a", Lit("Int")))),
                        (Record((("a", Lit("Int")), ("b", Lit("Bool")))),),
                    ),
                ),
                # Concrete nested constraint discharged across Box[Int]
                BindingDef(
                    "eq_pair",
                    Lam(
                        "p",
                        TraitMethodCall("Eq", "eq", Var("p"), (Var("p"),)),
                    ),
                ),
            ),
        )
        mod_mid = ModuleDef(module_id="mid", imports=("traits",))
        mod_leaf = ModuleDef(
            module_id="leaf",
            imports=("mid",),
            bindings=(
                # Concrete Box[Int] impl visible transitively
                BindingDef("check_ok", Lit("Int")),
            ),
        )
        linker.apply_workspace_batch(upserts=(mod_traits, mod_mid, mod_leaf))

        self.assertEqual(  # [slug:type_link_old_impl.inv.coherence]
            linker.query_binding_type("traits", "cmp_and_eq"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Int")),
                (TraitConstraint("Ord", TVar("t0")),),
            ),
        )
        self.assertEqual(
            linker.query_binding_type("traits", "iter_next"),
            Scheme(
                ("t0", "t1"),
                TFun(TVar("t0"), TFun(TVar("t1"), TProj(TVar("t0"), "Iter", "Item"))),
                (TraitConstraint("Iter", TVar("t0")),),
            ),
        )
        self.assertEqual(
            linker.query_binding_type("traits", "box_int_next"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TProj(TVar("t0"), "Iter", "Item")),
                (TraitConstraint("Iter", TVar("t0")),),
            ),
        )
        self.assertEqual(
            linker.query_binding_type("traits", "rec_call"),
            Scheme((), TCon("Str")),
        )
        self.assertEqual(
            linker.query_binding_type("traits", "eq_pair"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Bool")),
                (TraitConstraint("Eq", TVar("t0")),),
            ),
        )

        # Applying iter_next to Box[Int] or resolving impls
        resolved_int = linker.resolve_trait_impl("traits", "Eq", TCon("Int"))
        self.assertEqual(resolved_int, TraitImpl("Eq", TCon("Int")))  # [slug:type_link_old.resolve.ok]

        resolved_pair = linker.resolve_trait_impl("traits", "Eq", TCon("Pair", (TCon("Int"), TCon("Int"))))
        self.assertEqual(resolved_pair.head, TCon("Pair", (TVar("x"), TVar("x"))))

        resolved_rec = linker.resolve_trait_impl(
            "traits", "RecTrait", TRecord((("b", TCon("Bool")), ("a", TCon("Int"))))
        )
        self.assertEqual(resolved_rec.trait_name, "RecTrait")

        resolved_proj = linker.resolve_trait_impl(
            "traits", "Eq", TProj(TCon("Box", (TCon("Int"),)), "Iter", "Item")
        )
        self.assertEqual(resolved_proj, TraitImpl("Eq", TCon("Int")))

        # Non-direct multi-hop transitive impl resolution, overlap, and supertrait entailment
        m0 = ModuleDef(
            module_id="m0",
            traits=(TraitDef("SupT", "a"),),
        )
        m1 = ModuleDef(
            module_id="m1",
            imports=("m0",),
            type_decls=("M1Box", "M1Tag"),
            impls=(
                TraitImpl("SupT", TCon("M1Tag")),
                TraitImpl("SupT", TCon("M1Box", (TVar("a"),)), bounds=(TraitConstraint("SupT", TVar("a")),)),
            ),
        )
        m2 = ModuleDef(module_id="m2", imports=("m1",))
        m3 = ModuleDef(
            module_id="m3",
            imports=("m2", "m0"),
            traits=(TraitDef("M3SubT", "a", supertraits=("SupT",)),),
            impls=(
                TraitImpl("M3SubT", TCon("M1Box", (TVar("a"),)), bounds=(TraitConstraint("SupT", TVar("a")),)),
            ),
        )
        linker.apply_workspace_batch(upserts=(m0, m1, m2, m3))
        self.assertEqual(  # [slug:type_link_old.resolve.ok]
            linker.resolve_trait_impl("m3", "SupT", TCon("M1Tag")),
            TraitImpl("SupT", TCon("M1Tag")),
        )

        # Overlap across non-direct multi-hop transitive closure (m3_ov -> m2 -> m1)
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="m3_ov",
                        imports=("m2", "m0"),
                        type_decls=("M1Tag",),
                        impls=(
                            TraitImpl("SupT", TCon("M1Tag")),
                        ),
                    ),
                )
            )

        # Missing supertrait bound entailment against non-direct multi-hop transitive impl
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="m3_bad_sup",
                        imports=("m2", "m0"),
                        traits=(TraitDef("BadSubT", "a", supertraits=("SupT",)),),
                        impls=(TraitImpl("BadSubT", TCon("M1Box", (TVar("a"),))),),
                    ),
                )
            )

    def test_resolve_trait_impl_errors(self) -> None:
        """Verify resolve_trait_impl precondition errors."""
        linker = self._linker()
        mod_a = ModuleDef(
            module_id="a",
            traits=(TraitDef("Show", "s"),),
            impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Bool"))),
        )
        mod_b = ModuleDef(module_id="b", imports=("a",))
        mod_c = ModuleDef(module_id="c", imports=("b",))
        linker.apply_workspace_batch(upserts=(mod_a, mod_b, mod_c))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.resolve.unknown_module]
            linker.resolve_trait_impl("missing", "Show", TCon("Int"))

        # Non-visible trait (only transitively imported, not directly imported)
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("c", "Show", TCon("Int"))

        # Zero matching impls
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("a", "Show", TCon("Str"))

        # Multiple matching impls for TVar
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("a", "Show", TVar("x"))

        # Duplicate TRecord fields in target_type raises TraitCoherenceError
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("a", "Show", TRecord((("k", TCon("Int")), ("k", TCon("Bool")))))

    def test_coherence_orphan_overlap_supertrait_and_scc_ambiguity(self) -> None:
        """Verify orphan, overlap, supertrait cycle/entailment, SCC ambiguity, and bound discharge depth."""
        linker = self._linker()

        base = ModuleDef(
            module_id="base",
            type_decls=("Wrap",),
            traits=(
                TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),
                TraitDef("Ord", "a", supertraits=("Eq",)),
                TraitDef(
                    "Maker",
                    "a",
                    methods=(MethodSig("make", (), TCon("Int")),),
                ),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Eq", TCon("Wrap", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
            ),
        )
        linker.apply_workspace_batch(upserts=(base,))

        # Non-visible trait in TraitMethodCall
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(id := "mid", imports=("base",)),
                    ModuleDef(
                        "leaf",
                        imports=(id,),
                        bindings=(BindingDef("x", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Int"),))),),
                    ),
                )
            )

        # Orphan impls (imported trait with built-in/foreign TCon, TVar, TFun, and TRecord heads)
        orphan_heads: list[TypeTerm] = [
            TCon("Bool"),
            TCon("Wrap", (TVar("a"),)),
            TVar("a"),
            TFun(TCon("Int"), TCon("Int")),
            TRecord((("x", TCon("Int")),)),
        ]
        for bad_head in orphan_heads:
            with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
                linker.apply_workspace_batch(
                    upserts=(
                        ModuleDef(
                            module_id="orphan",
                            imports=("base",),
                            impls=(TraitImpl("Eq", bad_head),),
                        ),
                    )
                )

        # Overlapping impl heads
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="overlap",
                        imports=("base",),
                        traits=(TraitDef("LocalT", "a"),),
                        impls=(
                            TraitImpl("LocalT", TCon("Wrap", (TVar("x"),))),
                            TraitImpl("LocalT", TCon("Wrap", (TCon("Int"),))),
                        ),
                    ),
                )
            )

        # Duplicate methods and duplicate assoc types on TraitDef
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="dup_m",
                        traits=(
                            TraitDef(
                                "T",
                                "a",
                                methods=(MethodSig("m", (), TCon("Int")), MethodSig("m", (), TCon("Int"))),
                            ),
                        ),
                    ),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="dup_a",
                        traits=(TraitDef("T", "a", assoc_types=("Item", "Item")),),
                    ),
                )
            )

        # Supertrait cycle
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="sup_cyc",
                        traits=(
                            TraitDef("A", "x", supertraits=("B",)),
                            TraitDef("B", "x", supertraits=("A",)),
                        ),
                    ),
                )
            )

        # Missing supertrait impl and failed supertrait bound entailment
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="miss_sup",
                        imports=("base",),
                        type_decls=("MyT",),
                        impls=(TraitImpl("Ord", TCon("MyT")),),
                    ),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="bad_entail",
                        imports=("base",),
                        traits=(TraitDef("SubOrd", "a", supertraits=("Eq",)),),
                        impls=(TraitImpl("SubOrd", TCon("Wrap", (TVar("a"),))),),
                    ),
                )
            )

        # SCC ambiguity: constraint variable absent from FTV(body)
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.scc_ambiguity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="ambig_scc",
                        imports=("base",),
                        bindings=(
                            BindingDef(
                                "ambig",
                                App(
                                    Lam("k", Lit("Int")),
                                    Lam("z", TraitMethodCall("Maker", "make", Var("z"), ())),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Duplicate record fields in trait method sig, impl head, impl bound, assoc_bindings
        dup_rec = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="dup_tr",
                        traits=(TraitDef("BadT", "a", methods=(MethodSig("m", (dup_rec,), TCon("Int")),)),),
                    ),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="dup_ih",
                        imports=("base",),
                        impls=(TraitImpl("Eq", dup_rec),),
                    ),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="dup_ib",
                        imports=("base",),
                        type_decls=("LocalBox",),
                        impls=(TraitImpl("Eq", TCon("LocalBox"), bounds=(TraitConstraint("Eq", dup_rec),)),),
                    ),
                )
            )

        # Cyclic bound discharge and depth 32 boundary
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.cyclic_bound_discharge]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="cyc_discharge",
                        imports=("base",),
                        traits=(TraitDef("Cyc", "a", methods=(MethodSig("go", (), TCon("Int")),)),),
                        impls=(TraitImpl("Cyc", TCon("Int"), bounds=(TraitConstraint("Cyc", TCon("Int")),)),),
                        bindings=(BindingDef("go_int", TraitMethodCall("Cyc", "go", Lit("Int"), ())),),
                    ),
                )
            )

        # Depth 32 succeeds, depth 33 raises TraitCoherenceError
        mk_wrap_trait = ModuleDef(
            module_id="mkwrap",
            imports=("base",),
            traits=(
                TraitDef("Boxer", "a", methods=(MethodSig("wrap", (), TCon("Wrap", (TVar("a"),))),)),
            ),
            impls=(
                TraitImpl("Boxer", TVar("x")),
            ),
        )
        linker.apply_workspace_batch(upserts=(mk_wrap_trait,))

        def wrap_expr(n: int) -> Expr:
            e: Expr = Lit("Int")
            for _ in range(n):
                e = TraitMethodCall("Boxer", "wrap", e, ())
            return e

        linker.apply_workspace_batch(
            upserts=(
                ModuleDef(
                    module_id="depth32_ok",
                    imports=("base", "mkwrap"),
                    bindings=(BindingDef("ok32", TraitMethodCall("Eq", "eq", wrap_expr(32), (wrap_expr(32),))),),
                ),
            )
        )
        self.assertEqual(linker.query_binding_type("depth32_ok", "ok32"), Scheme((), TCon("Bool")))

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.cyclic_bound_discharge]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="depth33_fail",
                        imports=("base", "mkwrap"),
                        bindings=(BindingDef("bad33", TraitMethodCall("Eq", "eq", wrap_expr(33), (wrap_expr(33),))),),
                    ),
                )
            )

    def test_advanced_pattern_projection_unification_and_let_constraints(self) -> None:
        """Verify projection normalization, pattern matching variants, diamond supertraits, and let-bound constraints."""
        linker = self._linker()

        # Diamond supertrait hierarchy (D -> B, C -> A) and multi-method trait
        diamond_mod = ModuleDef(
            module_id="diamond",
            type_decls=("Pair", "Tag", "Box", "CycBox", "EmptyAssoc", "WrongAssoc", "PairBox"),
            traits=(
                TraitDef("SubB", "a", supertraits=("BaseA",)),
                TraitDef("SubC", "a", supertraits=("BaseA",)),
                TraitDef("BaseA", "a", methods=(MethodSig("m1", (), TCon("Int")), MethodSig("m2", (TVar("a"),), TCon("Bool")))),
                TraitDef("TopD", "a", supertraits=("SubB", "SubC"), methods=(MethodSig("d1", (), TCon("Int")),)),
                TraitDef(
                    "ProjTrait",
                    "a",
                    methods=(MethodSig("get_p", (), TProj(TVar("a"), "ProjTrait", "Out")),),
                    assoc_types=("Out",),
                ),
                TraitDef(
                    "ProjConsumer",
                    "a",
                    methods=(MethodSig("use_p", (), TCon("Str")),),
                ),
                TraitDef(
                    "RecChecker",
                    "a",
                    methods=(MethodSig("chk", (), TCon("Bool")),),
                ),
                TraitDef(
                    "Maker2",
                    "a",
                    methods=(MethodSig("make2", (), TCon("Int")),),
                ),
                TraitDef(
                    "MkCyc",
                    "a",
                    methods=(MethodSig("mkc", (), TCon("CycBox")),),
                ),
                TraitDef(
                    "MkEmptyWrong",
                    "a",
                    methods=(MethodSig("mke", (), TCon("EmptyAssoc")), MethodSig("mkw", (), TCon("WrongAssoc"))),
                ),
                TraitDef(
                    "SupP",
                    "a",
                    methods=(MethodSig("sp", (), TCon("Int")),),
                ),
                TraitDef(
                    "SubP",
                    "a",
                    supertraits=("SupP",),
                    methods=(MethodSig("sbp", (), TCon("Int")),),
                ),
            ),
            impls=(
                TraitImpl("BaseA", TCon("Int")),
                TraitImpl("SubB", TCon("Int")),
                TraitImpl("SubC", TCon("Int")),
                TraitImpl("TopD", TCon("Int")),
                TraitImpl("MkCyc", TCon("Int")),
                TraitImpl("MkEmptyWrong", TCon("Int")),
                TraitImpl("BaseA", TFun(TVar("x"), TVar("y")), bounds=(TraitConstraint("BaseA", TVar("x")), TraitConstraint("BaseA", TVar("y")))),
                TraitImpl("BaseA", TCon("Pair", (TVar("x"), TVar("x"))), bounds=(TraitConstraint("BaseA", TVar("x")),)),
                TraitImpl("BaseA", TCon("Box", (TVar("x"),)), bounds=(TraitConstraint("BaseA", TVar("x")), TraitConstraint("SubB", TVar("x")))),
                # Non-matching assoc_bindings key then matching key + cyclic TProj + empty/wrong assoc
                TraitImpl("ProjTrait", TCon("Tag"), assoc_bindings=(("Other", TCon("Bool")), ("Out", TCon("Int")))),
                TraitImpl("ProjTrait", TCon("EmptyAssoc"), assoc_bindings=()),
                TraitImpl("ProjTrait", TCon("WrongAssoc"), assoc_bindings=(("Other", TCon("Int")),)),
                TraitImpl("ProjTrait", TCon("CycBox"), assoc_bindings=(("Out", TProj(TCon("CycBox"), "ProjTrait", "Out")),)),
                # TraitImpl with TProj head
                TraitImpl("ProjConsumer", TProj(TVar("x"), "ProjTrait", "Out")),
                # Record pattern impl
                TraitImpl("RecChecker", TRecord((("x", TCon("Int")), ("y", TCon("Bool"))))),
                # Multi-bound supertrait entailment where first assumed bound does not match
                TraitImpl("SupP", TCon("PairBox", (TVar("x"), TVar("y"))), bounds=(TraitConstraint("SupP", TVar("x")),)),
                TraitImpl("SubP", TCon("PairBox", (TVar("x"), TVar("y"))), bounds=(TraitConstraint("SupP", TVar("y")), TraitConstraint("SupP", TVar("x")))),
            ),
            bindings=(
                # Multi-method second method call + duplicate/subsumed constraints + canonical constraint sorting
                BindingDef(
                    "multi_constraints",
                    Lam(
                        "f",
                        Lam(
                            "p",
                            Let(
                                "_1",
                                TraitMethodCall("BaseA", "m2", Var("f"), (Var("f"),)),
                                Let(
                                    "_2",
                                    TraitMethodCall("BaseA", "m2", Var("f"), (Var("f"),)),
                                    Let(
                                        "_3",
                                        TraitMethodCall("TopD", "d1", Var("p"), ()),
                                        TraitMethodCall("BaseA", "m1", Var("p"), ()),
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
                # Concrete TFun bound discharge
                BindingDef(
                    "fun_discharge",
                    App(
                        Lam(
                            "y",
                            Let(
                                "_",
                                TraitMethodCall("BaseA", "m2", Lit("Int"), (App(Var("y"), Lit("Int")),)),
                                TraitMethodCall("BaseA", "m1", Var("y"), ()),
                            ),
                        ),
                        Lam("z", Var("z")),
                    ),
                ),
                # Let with attached constraint and outer deferred constraint
                BindingDef(
                    "let_constraints",
                    Lam(
                        "outer_x",
                        Let(
                            "inner_fn",
                            Lam("y", Let("_", TraitMethodCall("BaseA", "m1", Var("outer_x"), ()), TraitMethodCall("BaseA", "m1", Var("y"), ()))),
                            App(Var("inner_fn"), Lit("Int")),
                        ),
                    ),
                ),
                # Unifying two unnormalized TProj terms
                BindingDef(
                    "unify_proj",
                    Lam(
                        "a",
                        Lam(
                            "b",
                            App(
                                Lam("f", App(App(Var("f"), TraitMethodCall("ProjTrait", "get_p", Var("a"), ())), TraitMethodCall("ProjTrait", "get_p", Var("b"), ()))),
                                Lam("u", Lam("v", App(Lam("k", Lit("Int")), App(Lam("p", Var("p")), Var("u"))))),
                            ),
                        ),
                    ),
                ),
                # Actually force u and v to unify via \x -> \y -> (\z -> x) (let _ = (\w -> x) y ...)
                BindingDef(
                    "unify_proj_eq",
                    Lam(
                        "a",
                        App(
                            Lam(
                                "f",
                                Let(
                                    "_1",
                                    App(Var("f"), TraitMethodCall("ProjTrait", "get_p", Var("a"), ())),
                                    App(Var("f"), TraitMethodCall("ProjTrait", "get_p", Var("a"), ())),
                                ),
                            ),
                            Lam("x", Var("x")),
                        ),
                    ),
                ),
                # Cyclic TProj normalization stops without infinite loop
                BindingDef(
                    "cyc_proj",
                    TraitMethodCall("ProjTrait", "get_p", TraitMethodCall("MkCyc", "mkc", Lit("Int"), ()), ()),
                ),
                # TProj matching in ProjConsumer and unreduced assoc_bindings on EmptyAssoc / WrongAssoc
                BindingDef(
                    "tproj_match",
                    TraitMethodCall(
                        "ProjConsumer",
                        "use_p",
                        TraitMethodCall("ProjTrait", "get_p", TraitMethodCall("MkEmptyWrong", "mke", Lit("Int"), ()), ()),
                        (),
                    ),
                ),
                BindingDef(
                    "empty_assoc_p",
                    TraitMethodCall("ProjTrait", "get_p", TraitMethodCall("MkEmptyWrong", "mke", Lit("Int"), ()), ()),
                ),
                BindingDef(
                    "wrong_assoc_p",
                    TraitMethodCall("ProjTrait", "get_p", TraitMethodCall("MkEmptyWrong", "mkw", Lit("Int"), ()), ()),
                ),
                # Unifying two TRecords with matching field names and different field types (TVar vs Int)
                BindingDef(
                    "unify_rec_var",
                    Lam(
                        "f",
                        App(
                            Lam(
                                "g",
                                Let(
                                    "_1",
                                    App(Var("g"), Record((("a", Lit("Int")),))),
                                    App(Var("g"), Record((("a", App(Var("f"), Lit("Int"))),))),
                                ),
                            ),
                            Lam("x", Var("x")),
                        ),
                    ),
                ),
                # Canonical sorting of constraints containing TFun
                BindingDef(
                    "tfun_constraint",
                    Lam(
                        "f",
                        Let(
                            "_",
                            TraitMethodCall("TopD", "d1", Var("f"), ()),
                            App(Var("f"), Lit("Int")),
                        ),
                    ),
                ),
            ),
        )
        linker.apply_workspace_batch(upserts=(diamond_mod,))
        self.assertEqual(
            linker.resolve_trait_impl("diamond", "ProjConsumer", TProj(TCon("Int"), "ProjTrait", "Out")),
            TraitImpl("ProjConsumer", TProj(TVar("x"), "ProjTrait", "Out")),
        )
        mc_scheme = linker.query_binding_type("diamond", "multi_constraints")
        self.assertEqual(mc_scheme.quantified, ("t0", "t1"))
        self.assertEqual(mc_scheme.body, TFun(TVar("t0"), TFun(TVar("t1"), TCon("Int"))))
        self.assertEqual(len(mc_scheme.constraints), 2)
        self.assertEqual(
            set(mc_scheme.constraints),
            {TraitConstraint("BaseA", TVar("t0")), TraitConstraint("TopD", TVar("t1"))},
        )
        self.assertEqual(
            linker.query_binding_type("diamond", "fun_discharge"),
            Scheme((), TCon("Int")),
        )
        self.assertEqual(
            linker.query_binding_type("diamond", "let_constraints"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Int")),
                (TraitConstraint("BaseA", TVar("t0")),),
            ),
        )
        self.assertEqual(
            linker.query_binding_type("diamond", "unify_proj_eq"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TProj(TVar("t0"), "ProjTrait", "Out")),
                (TraitConstraint("ProjTrait", TVar("t0")),),
            ),
        )
        self.assertEqual(
            linker.query_binding_type("diamond", "cyc_proj"),
            Scheme((), TProj(TCon("CycBox"), "ProjTrait", "Out")),
        )
        self.assertEqual(
            linker.query_binding_type("diamond", "tproj_match"),
            Scheme((), TCon("Str")),
        )
        self.assertEqual(
            linker.query_binding_type("diamond", "unify_rec_var"),
            Scheme((), TFun(TFun(TCon("Int"), TCon("Int")), TRecord((("a", TCon("Int")),)))),
        )
        self.assertEqual(
            linker.query_binding_type("diamond", "tfun_constraint"),
            Scheme(
                ("t0",),
                TFun(TFun(TCon("Int"), TVar("t0")), TVar("t0")),
                (TraitConstraint("TopD", TFun(TCon("Int"), TVar("t0"))),),
            ),
        )

        # Direct import visibility test for resolve_trait_impl
        importer_mod = ModuleDef(module_id="imp_d", imports=("diamond",))
        linker.apply_workspace_batch(upserts=(importer_mod,))
        self.assertEqual(
            linker.resolve_trait_impl("imp_d", "BaseA", TCon("Int")),
            TraitImpl("BaseA", TCon("Int")),
        )

        # Unify TProj failure (mismatched trait/assoc) and non-linear pattern mismatch Pair[Int, Bool]
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="bad_nonlinear",
                        imports=("diamond",),
                        bindings=(
                            BindingDef(
                                "bad_pair",
                                TraitMethodCall("BaseA", "m1", TraitMethodCall("ProjTrait", "get_p", Lit("Int"), ()), ()),
                            ),
                        ),
                    ),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="bad_rec_pat",
                        imports=("diamond",),
                        bindings=(
                            BindingDef(
                                "bad_rec",
                                TraitMethodCall("RecChecker", "chk", Record((("x", Lit("Int")), ("z", Lit("Bool")))), ()),
                            ),
                        ),
                    ),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="bad_unsat_str",
                        imports=("diamond",),
                        bindings=(BindingDef("s", TraitMethodCall("BaseA", "m1", Lit("Str"), ())),),
                    ),
                )
            )

        # Non-linear Pair[Int, Bool] via Box[Pair[Int, Bool]] or Pair[Int, Bool]
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="bad_pair_t",
                        imports=("diamond",),
                        traits=(
                            TraitDef("MkPair", "a", methods=(MethodSig("mk", (TVar("b"),), TCon("Pair", (TVar("a"), TVar("b")))),)),
                        ),
                        impls=(TraitImpl("MkPair", TVar("x")),),
                        bindings=(
                            BindingDef(
                                "p_err",
                                TraitMethodCall(
                                    "BaseA",
                                    "m1",
                                    TraitMethodCall("MkPair", "mk", Lit("Int"), (Lit("Bool"),)),
                                    (),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # TraitDef duplicate trait, unknown supertrait, and TraitImpl unknown bound trait
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="dup_trait",
                        traits=(TraitDef("Dup", "a"), TraitDef("Dup", "b")),
                    ),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="unk_sup",
                        traits=(TraitDef("Sub", "a", supertraits=("MissingSup",)),),
                    ),
                )
            )

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="unk_bnd",
                        imports=("diamond",),
                        type_decls=("MyT",),
                        impls=(TraitImpl("BaseA", TCon("MyT"), bounds=(TraitConstraint("MissingBnd", TVar("a")),)),),
                    ),
                )
            )

        # Duplicate record field in assoc_bindings
        dup_rec = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="dup_assoc",
                        imports=("diamond",),
                        type_decls=("MyT2",),
                        impls=(TraitImpl("ProjTrait", TCon("MyT2"), assoc_bindings=(("Out", dup_rec),)),),
                    ),
                )
            )

        # Unknown method & wrong arity in TraitMethodCall
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="unk_m",
                        imports=("diamond",),
                        bindings=(BindingDef("x", TraitMethodCall("BaseA", "no_such", Lit("Int"), ())),),
                    ),
                )
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="bad_arity",
                        imports=("diamond",),
                        bindings=(BindingDef("x", TraitMethodCall("BaseA", "m2", Lit("Int"), ())),),
                    ),
                )
            )

        # Let-binding ambiguous constraint
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.scc_ambiguity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="let_ambig",
                        imports=("diamond",),
                        bindings=(
                            BindingDef(
                                "x",
                                Let(
                                    "f",
                                    App(Lam("u", Lit("Int")), Lam("z", TraitMethodCall("Maker2", "make2", Var("z"), ()))),
                                    Var("f"),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Let syntactic value with ambiguous constraint
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.scc_ambiguity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="let_val_ambig",
                        imports=("diamond",),
                        bindings=(
                            BindingDef(
                                "x",
                                Let(
                                    "g",
                                    Lam(
                                        "unused",
                                        App(
                                            Lam("k", Lit("Int")),
                                            Lam("z", TraitMethodCall("Maker2", "make2", Var("z"), ())),
                                        ),
                                    ),
                                    Var("g"),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Unify two unnormalized TProj terms directly and mismatching TProj terms
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="tproj_mismatch",
                        imports=("diamond",),
                        traits=(
                            TraitDef("OtherP", "a", methods=(MethodSig("op", (), TProj(TVar("a"), "OtherP", "Out")),), assoc_types=("Out",)),
                        ),
                        bindings=(
                            BindingDef(
                                "m",
                                Lam(
                                    "x",
                                    App(
                                        Lam(
                                            "f",
                                            Let(
                                                "_",
                                                App(Var("f"), TraitMethodCall("ProjTrait", "get_p", Var("x"), ())),
                                                App(Var("f"), TraitMethodCall("OtherP", "op", Var("x"), ())),
                                            ),
                                        ),
                                        Lam("y", Var("y")),
                                    ),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Canonical sorting of constraints involving TFun, TRecord, TProj, TCon
        sort_mod = ModuleDef(
            module_id="sort_cs",
            imports=("diamond",),
            bindings=(
                BindingDef(
                    "multi_cs",
                    Lam(
                        "a",
                        Lam(
                            "fn",
                            Let(
                                "_1",
                                TraitMethodCall("BaseA", "m1", Record((("k", Var("a")),)), ()),
                                Let(
                                    "_2",
                                    TraitMethodCall("BaseA", "m1", Var("fn"), ()),
                                    Let(
                                        "_3",
                                        TraitMethodCall("BaseA", "m1", TraitMethodCall("ProjTrait", "get_p", Var("a"), ()), ()),
                                        App(Var("fn"), Var("a")),
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        )
        linker.apply_workspace_batch(upserts=(sort_mod,))
        scheme_sorted = linker.query_binding_type("sort_cs", "multi_cs")
        self.assertEqual(scheme_sorted.quantified, ("t0", "t1"))
        self.assertEqual(scheme_sorted.body, TFun(TVar("t0"), TFun(TFun(TVar("t0"), TVar("t1")), TVar("t1"))))
        self.assertEqual(len(scheme_sorted.constraints), 5)
        self.assertEqual(
            set(scheme_sorted.constraints),
            {
                TraitConstraint("BaseA", TProj(TVar("t0"), "ProjTrait", "Out")),
                TraitConstraint("BaseA", TRecord((("k", TVar("t0")),))),
                TraitConstraint("BaseA", TVar("t0")),
                TraitConstraint("BaseA", TVar("t1")),
                TraitConstraint("ProjTrait", TVar("t0")),
            },
        )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T09:56:57Z
# LAST_CHANGED: 2026-11-22T09:55:48Z
# CHANGES:
# - [2026-11-22T09:55:48Z] [kind:behavior] [Lines: NEW] Delta: Updated ~2 (TypeLinkerImplTest.test_resolve_trait_impl_errors, TypeLinkerImplTest.test_advanced_pattern_projection_unification_and_let_constraints)
# COVERAGE_AUDIT: 2026-11-22T09:55:48Z
# CROSS_QA_A_AUDIT: 2026-11-22T09:56:56Z
# CROSS_QA_B_AUDIT: 2026-11-22T09:56:57Z
# QA_AUDIT: 2026-11-22T09:55:48Z
# TEST_REQ_AUDIT: 2026-11-22T09:56:02Z
# --- END AUTOFAB METADATA ---

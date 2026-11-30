"""Unit tests for incremental Hindley-Milner type checking and trait linking."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from type_link_old_gemini_flash_1.parts.type_link_old.lib import type_link_old, type_link_old_impl


def _make_box_chain(depth: int, inner: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    term = inner
    for _ in range(depth):
        term = type_link_old.TCon("Box", (term,))
    return term


class TypeLinkerImplTest(LifecycleTestCase):
    """Comprehensive verification suite for TypeLinkerImpl."""

    target = type_link_old_impl

    def _sut(self) -> type_link_old.TypeLinker:
        return self.sut

    def test_register_update_remove_lifecycle(self) -> None:
        """Verify module registration, update invalidation, duplicate imports, and removal."""
        sut = self._sut()
        mod_a = type_link_old.ModuleDef(
            module_id="a",
            bindings=(type_link_old.BindingDef("id", type_link_old.Lam("x", type_link_old.Var("x"))),),
        )
        sut.register_module(mod_a)  # [slug:type_link_old.register.ok]
        self.assertEqual(list(sut.module_ids()), ["a"])  # [slug:type_link_old_impl.register.init_state]
        self.assertEqual(sut.get_module("a"), mod_a)
        self.assertFalse(sut.is_module_checked("a"))
        self.assertEqual(sut.recheck_count("a"), 0)
        self.assertFalse(sut.is_module_checked("unregistered"))
        self.assertEqual(sut.recheck_count("unregistered"), 0)

        # Duplicate registered imports are permitted on registration.
        mod_b = type_link_old.ModuleDef(
            module_id="b",
            imports=("a", "a"),
            bindings=(type_link_old.BindingDef("use_id", type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Int"))),),
        )
        sut.register_module(mod_b)
        report = sut.check_workspace()  # [slug:type_link_old.check.ok]
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 2)
        self.assertTrue(sut.is_module_checked("a"))
        self.assertTrue(sut.is_module_checked("b"))

        # Updating A marks A and transitive dependent B unchecked.
        mod_a2 = type_link_old.ModuleDef(
            module_id="a",
            bindings=(type_link_old.BindingDef("id", type_link_old.Lam("y", type_link_old.Var("y"))),),
        )
        sut.update_module(mod_a2)  # [slug:type_link_old.update.ok]
        self.assertFalse(sut.is_module_checked("a"))
        self.assertFalse(sut.is_module_checked("b"))
        self.assertEqual(sut.get_module("a"), mod_a2)

        # Remove B then A.
        sut.remove_module("b")
        sut.remove_module("a")
        self.assertEqual(list(sut.module_ids()), [])  # [slug:type_link_old.remove.ok]

    def test_register_update_remove_precondition_errors(self) -> None:
        """Verify registration, update, and removal precondition errors and rollback."""
        sut = self._sut()
        mod_a = type_link_old.ModuleDef(module_id="a")
        mod_b = type_link_old.ModuleDef(module_id="b", imports=("a",))
        sut.register_module(mod_a)
        sut.register_module(mod_b)
        sut.check_workspace()

        with self.assertRaises(type_link_old.DuplicateModuleError) as dup_ctx:  # [slug:type_link_old.register.duplicate]
            sut.register_module(mod_a)
        self.assertEqual(dup_ctx.exception.module_id, "a")

        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as self_ctx:  # [slug:type_link_old.register.self_cycle]
            sut.register_module(type_link_old.ModuleDef(module_id="self_m", imports=("self_m",)))
        self.assertIn("self_m", self_ctx.exception.cycle)

        with self.assertRaises(type_link_old.MissingImportError) as miss_ctx:  # [slug:type_link_old.register.missing_import]
            sut.register_module(type_link_old.ModuleDef(module_id="c", imports=("nope",)))
        self.assertEqual(miss_ctx.exception.missing_import, "nope")

        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.update.unknown]
            sut.update_module(type_link_old.ModuleDef(module_id="unknown"))

        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.update.missing_import]
            sut.update_module(type_link_old.ModuleDef(module_id="a", imports=("missing",)))
        self.assertEqual(sut.get_module("a"), mod_a)  # [slug:type_link_old_impl.update.preserve_on_error]
        self.assertTrue(sut.is_module_checked("a"))

        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as cyc_ctx:  # [slug:type_link_old.update.cycle_rollback]
            sut.update_module(type_link_old.ModuleDef(module_id="a", imports=("b",)))
        self.assertIn("a", cyc_ctx.exception.cycle)  # [slug:type_link_old_impl.inv.acyclic_dag]
        self.assertIn("b", cyc_ctx.exception.cycle)
        self.assertEqual(sut.get_module("a"), mod_a)
        self.assertTrue(sut.is_module_checked("a"))

        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.remove.unknown]
            sut.remove_module("unknown")

        with self.assertRaises(type_link_old.MissingImportError) as rem_ctx:  # [slug:type_link_old.remove.imported]
            sut.remove_module("a")
        self.assertEqual(rem_ctx.exception.module_id, "b")
        self.assertEqual(rem_ctx.exception.missing_import, "a")

    def test_early_cutoff_and_incremental_recheck(self) -> None:
        """Verify early cutoff skips unchanged downstream modules and rechecks on changes."""
        sut = self._sut()
        mod_a = type_link_old.ModuleDef(
            module_id="a",
            bindings=(type_link_old.BindingDef("id", type_link_old.Lam("x", type_link_old.Var("x"))),),
        )
        mod_b = type_link_old.ModuleDef(
            module_id="b",
            imports=("a",),
            bindings=(type_link_old.BindingDef("n", type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Int"))),),
        )
        mod_c = type_link_old.ModuleDef(
            module_id="c",
            imports=("b",),
            bindings=(type_link_old.BindingDef("m", type_link_old.Var("n")),),
        )
        sut.apply_workspace_batch((mod_a, mod_b, mod_c))

        # Already certified check_workspace skips everything.
        clean_rep = sut.check_workspace()
        self.assertEqual(clean_rep.checked_modules, ())
        self.assertEqual(clean_rep.skipped_modules, ("a", "b", "c"))

        # Update A with alpha-equivalent body; B and C must be skipped via early cutoff.
        mod_a_equiv = type_link_old.ModuleDef(
            module_id="a",
            bindings=(
                type_link_old.BindingDef(
                    "id",
                    type_link_old.Let("z", type_link_old.Lam("y", type_link_old.Var("y")), type_link_old.Var("z")),
                ),
            ),
        )
        sut.update_module(mod_a_equiv)
        rep = sut.check_workspace()
        self.assertEqual(rep.checked_modules, ("a",))  # [slug:type_link_old.check.early_cutoff]
        self.assertEqual(rep.skipped_modules, ("b", "c"))  # [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(sut.recheck_count("a"), 2)
        self.assertEqual(sut.recheck_count("b"), 1)
        self.assertEqual(sut.recheck_count("c"), 1)
        self.assertTrue(sut.is_module_checked("b"))

        # Update A changing exported signature; B and C must recheck.
        mod_a_changed = type_link_old.ModuleDef(
            module_id="a",
            bindings=(type_link_old.BindingDef("id", type_link_old.Lam("x", type_link_old.Lit("Bool"))),),
        )
        sut.update_module(mod_a_changed)
        rep2 = sut.check_workspace()
        self.assertEqual(rep2.checked_modules, ("a", "b", "c"))
        self.assertEqual(sut.recheck_count("b"), 2)

    def test_early_cutoff_invalidated_by_trait_impl_change(self) -> None:
        """Verify changing TraitImpl assoc_bindings triggers downstream re-checking."""
        sut = self._sut()
        trait_iter = type_link_old.TraitDef(
            name="Iter",
            type_param="self_t",
            assoc_types=("Item",),
            methods=(
                type_link_old.MethodSig("first", params=(), ret=type_link_old.TProj(type_link_old.TVar("self_t"), "Iter", "Item")),
            ),
        )
        mod_a = type_link_old.ModuleDef(
            module_id="a",
            type_decls=("Bag",),
            traits=(trait_iter,),
            impls=(
                type_link_old.TraitImpl(
                    trait_name="Iter",
                    head=type_link_old.TCon("Bag"),
                    assoc_bindings=(("Item", type_link_old.TCon("Int")),),
                ),
            ),
            bindings=(type_link_old.BindingDef("mk_bag", type_link_old.Lam("x", type_link_old.Var("x"))),),
        )
        mod_b = type_link_old.ModuleDef(
            module_id="b",
            imports=("a",),
            bindings=(
                type_link_old.BindingDef(
                    "get_item",
                    type_link_old.Lam(
                        "b",
                        type_link_old.TraitMethodCall("Iter", "first", type_link_old.Var("b")),
                    ),
                ),
            ),
        )
        sut.apply_workspace_batch((mod_a, mod_b))
        # Update A changing only assoc_bindings (same trait_name and head).
        mod_a2 = type_link_old.ModuleDef(
            module_id="a",
            type_decls=("Bag",),
            traits=(trait_iter,),
            impls=(
                type_link_old.TraitImpl(
                    trait_name="Iter",
                    head=type_link_old.TCon("Bag"),
                    assoc_bindings=(("Item", type_link_old.TCon("Bool")),),
                ),
            ),
            bindings=(type_link_old.BindingDef("mk_bag", type_link_old.Lam("x", type_link_old.Var("x"))),),
        )
        sut.update_module(mod_a2)
        rep = sut.check_workspace()
        self.assertEqual(rep.checked_modules, ("a", "b"))

    def test_apply_workspace_batch_atomicity_and_reset(self) -> None:
        """Verify atomic batch commits, remove+upsert snapshot reset, and rollback on all errors."""
        sut = self._sut()
        mod_a = type_link_old.ModuleDef(
            module_id="a",
            bindings=(type_link_old.BindingDef("x", type_link_old.Lit("Int")),),
        )
        mod_b = type_link_old.ModuleDef(
            module_id="b",
            imports=("a",),
            bindings=(type_link_old.BindingDef("y", type_link_old.Var("x")),),
        )
        sut.apply_workspace_batch((mod_a, mod_b))

        # Empty batch returns checked_modules=() and certified modules in skipped_modules.
        empty_rep = sut.apply_workspace_batch(())  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(empty_rep.checked_modules, ())
        self.assertEqual(empty_rep.skipped_modules, ("a", "b"))
        self.assertEqual(empty_rep.total_bindings, 2)

        # Removing and upserting same module_id resets recheck_count to 1 and rechecks dependents.
        mod_a_same = type_link_old.ModuleDef(
            module_id="a",
            bindings=(type_link_old.BindingDef("x", type_link_old.Lit("Int")),),
        )
        reset_rep = sut.apply_workspace_batch((mod_a_same,), removals=("a",))
        self.assertEqual(reset_rep.checked_modules, ("a", "b"))
        self.assertEqual(sut.recheck_count("a"), 1)
        self.assertEqual(sut.recheck_count("b"), 2)

        # Error rollbacks preserve all registered modules, snapshots, and recheck counts.
        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.batch.removal_error]
            sut.apply_workspace_batch((), removals=("missing",))

        with self.assertRaises(type_link_old.MissingImportError):
            sut.apply_workspace_batch((), removals=("a",))

        with self.assertRaises(type_link_old.MissingImportError):  # [slug:type_link_old.batch.missing_import]
            sut.apply_workspace_batch((type_link_old.ModuleDef(module_id="c", imports=("nope",)),))

        with self.assertRaises(type_link_old.ModuleDependencyCycleError):  # [slug:type_link_old.batch.cycle]
            sut.apply_workspace_batch((type_link_old.ModuleDef(module_id="a", imports=("b",)),))

        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.batch.coherence_error]
            sut.apply_workspace_batch(
                (
                    type_link_old.ModuleDef(
                        module_id="bad_coh",
                        impls=(type_link_old.TraitImpl(trait_name="MissingTrait", head=type_link_old.TCon("Int")),),
                    ),
                )
            )

        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.batch.type_error]
            sut.apply_workspace_batch(
                (
                    type_link_old.ModuleDef(
                        module_id="bad_ty",
                        bindings=(type_link_old.BindingDef("bad", type_link_old.App(type_link_old.Lit("Int"), type_link_old.Lit("Bool"))),),
                    ),
                )
            )

        self.assertEqual(list(sut.module_ids()), ["a", "b"])  # [slug:type_link_old_impl.batch.staged_atomicity]
        self.assertEqual(sut.recheck_count("a"), 1)
        self.assertEqual(sut.recheck_count("b"), 2)
        self.assertEqual(sut.query_binding_type("b", "y").body, type_link_old.TCon("Int"))

    def test_hm_inference_scc_records_and_query(self) -> None:
        """Verify HM inference, import priority, qualified vars, records, Tarjan SCCs, and query."""
        sut = self._sut()
        m1 = type_link_old.ModuleDef(
            module_id="m1",
            bindings=(type_link_old.BindingDef("val", type_link_old.Lit("Int")),),
        )
        m2 = type_link_old.ModuleDef(
            module_id="m2",
            bindings=(type_link_old.BindingDef("val", type_link_old.Lit("Bool")),),
        )
        m3 = type_link_old.ModuleDef(
            module_id="m3",
            imports=("m1", "m2"),
            bindings=(
                # Bare import searches m1 then m2 -> Int; qualified resolves directly against m2 -> Bool.
                type_link_old.BindingDef("bare_val", type_link_old.Var("val")),
                type_link_old.BindingDef("qual_val", type_link_old.Var("m2.val")),
                # Record field canonical sorting and FieldAccess.
                type_link_old.BindingDef(
                    "rec_fn",
                    type_link_old.Lam(
                        "x",
                        type_link_old.Lam(
                            "y",
                            type_link_old.Record((("b", type_link_old.Var("y")), ("a", type_link_old.Var("x")))),
                        ),
                    ),
                ),
                type_link_old.BindingDef(
                    "proj_b",
                    type_link_old.FieldAccess(
                        type_link_old.App(
                            type_link_old.App(type_link_old.Var("rec_fn"), type_link_old.Lit("Int")),
                            type_link_old.Lit("Str"),
                        ),
                        "b",
                    ),
                ),
                # Let-polymorphism + expansive Let bound monomorphically.
                type_link_old.BindingDef(
                    "let_poly",
                    type_link_old.Let(
                        "id",
                        type_link_old.Lam("z", type_link_old.Var("z")),
                        type_link_old.Record(
                            (
                                ("i", type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Int"))),
                                ("s", type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Str"))),
                            )
                        ),
                    ),
                ),
                type_link_old.BindingDef(
                    "let_mono",
                    type_link_old.Let(
                        "f",
                        type_link_old.App(type_link_old.Lam("x", type_link_old.Var("x")), type_link_old.Lam("y", type_link_old.Var("y"))),
                        type_link_old.App(type_link_old.Var("f"), type_link_old.Lit("Int")),
                    ),
                ),
                # Mutually recursive binding SCC (even calls odd and odd calls even).
                type_link_old.BindingDef(
                    "even",
                    type_link_old.Lam("n", type_link_old.App(type_link_old.Var("odd"), type_link_old.Var("n"))),
                ),
                type_link_old.BindingDef(
                    "odd",
                    type_link_old.Lam("n", type_link_old.App(type_link_old.Var("even"), type_link_old.Var("n"))),
                ),
            ),
        )
        sut.apply_workspace_batch((m1, m2, m3))

        self.assertEqual(sut.query_binding_type("m3", "bare_val").body, type_link_old.TCon("Int"))  # [slug:type_link_old.query.ok]
        self.assertEqual(sut.query_binding_type("m3", "qual_val").body, type_link_old.TCon("Bool"))
        self.assertEqual(sut.query_binding_type("m3", "proj_b").body, type_link_old.TCon("Str"))
        self.assertEqual(sut.query_binding_type("m3", "let_mono").body, type_link_old.TCon("Int"))

        rec_scheme = sut.query_binding_type("m3", "rec_fn")
        self.assertEqual(rec_scheme.quantified, ("t0", "t1"))
        self.assertEqual(
            rec_scheme.body,
            type_link_old.TFun(
                type_link_old.TVar("t0"),
                type_link_old.TFun(
                    type_link_old.TVar("t1"),
                    type_link_old.TRecord((("a", type_link_old.TVar("t0")), ("b", type_link_old.TVar("t1")))),
                ),
            ),
        )

        even_scheme = sut.query_binding_type("m3", "even")
        self.assertEqual(even_scheme.quantified, ("t0", "t1"))

        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.query.unknown_module]
            sut.query_binding_type("nope", "x")

        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            sut.query_binding_type("m3", "missing_binding")

        sut.register_module(type_link_old.ModuleDef(module_id="unchecked", bindings=(type_link_old.BindingDef("k", type_link_old.Lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            sut.query_binding_type("unchecked", "k")

    def test_type_errors_value_restriction_and_rollback(self) -> None:
        """Verify HM unification, occurs check, lookup, value restriction, and check rollback."""
        sut = self._sut()
        good = type_link_old.ModuleDef(
            module_id="good",
            bindings=(type_link_old.BindingDef("id", type_link_old.Lam("x", type_link_old.Var("x"))),),
        )
        sut.register_module(good)
        sut.check_workspace()

        bad_cases = [
            # Unbound var & bad qualified var
            type_link_old.BindingDef("u", type_link_old.Var("missing")),
            type_link_old.BindingDef("q", type_link_old.Var("missing_mod.x")),
            # Occurs check (\x -> x x)
            type_link_old.BindingDef("occ", type_link_old.Lam("x", type_link_old.App(type_link_old.Var("x"), type_link_old.Var("x")))),
            # Constructor mismatch & arity mismatch
            type_link_old.BindingDef("app_err", type_link_old.App(type_link_old.Lam("x", type_link_old.Var("x")), type_link_old.Lit("Int"))),
            # Record field access on non-record & missing field
            type_link_old.BindingDef("non_rec", type_link_old.FieldAccess(type_link_old.Lit("Int"), "a")),
            type_link_old.BindingDef("miss_fld", type_link_old.FieldAccess(type_link_old.Record((("a", type_link_old.Lit("Int")),)), "b")),
            # Unify different record shapes
            type_link_old.BindingDef(
                "rec_unify",
                type_link_old.App(
                    type_link_old.Lam("r", type_link_old.FieldAccess(type_link_old.Var("r"), "a")),
                    type_link_old.Lit("Int"),
                ),
            ),
            # Function applied to wrong type via record mismatch
            type_link_old.BindingDef(
                "rec_mismatch",
                type_link_old.App(
                    type_link_old.Lam(
                        "f",
                        type_link_old.App(
                            type_link_old.Var("f"),
                            type_link_old.Record((("a", type_link_old.Lit("Int")),)),
                        ),
                    ),
                    type_link_old.Lam(
                        "g",
                        type_link_old.App(
                            type_link_old.Lam("x", type_link_old.Var("x")),
                            type_link_old.Record((("b", type_link_old.Lit("Int")),)),
                        ),
                    ),
                ),
            ),
        ]

        # Test a subset of distinct TypeCheckError triggers via check_workspace rollback.
        for bdef in (bad_cases[0], bad_cases[1], bad_cases[2], bad_cases[4], bad_cases[5]):
            bad_mod = type_link_old.ModuleDef(module_id="bad", imports=("good",), bindings=(bdef,))
            sut.register_module(bad_mod)
            with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.type_error]
                sut.check_workspace()
            self.assertEqual(sut.recheck_count("good"), 1)  # [slug:type_link_old_impl.check.rollback_on_error]
            sut.remove_module("bad")

        # Value restriction: expansive top-level App retaining free TVar fails.
        expansive_mod = type_link_old.ModuleDef(
            module_id="vr",
            imports=("good",),
            bindings=(type_link_old.BindingDef("bad_vr", type_link_old.App(type_link_old.Var("id"), type_link_old.Var("id"))),),
        )
        sut.register_module(expansive_mod)
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.value_restriction]
            sut.check_workspace()
        sut.remove_module("vr")

        # Expansive Record with non-value field retaining free TVar fails.
        expansive_rec = type_link_old.ModuleDef(
            module_id="vr_rec",
            imports=("good",),
            bindings=(
                type_link_old.BindingDef(
                    "bad_rec",
                    type_link_old.Record((("f", type_link_old.App(type_link_old.Var("id"), type_link_old.Var("id"))),)),
                ),
            ),
        )
        sut.register_module(expansive_rec)
        with self.assertRaises(type_link_old.TypeCheckError):
            sut.check_workspace()
        sut.remove_module("vr_rec")

        # Duplicate record fields in expression raises TypeCheckError.
        dup_rec_mod = type_link_old.ModuleDef(
            module_id="dup_rec",
            bindings=(
                type_link_old.BindingDef(
                    "r",
                    type_link_old.Record((("a", type_link_old.Lit("Int")), ("a", type_link_old.Lit("Bool")))),
                ),
            ),
        )
        sut.register_module(dup_rec_mod)
        with self.assertRaises(type_link_old.TypeCheckError):  # [slug:type_link_old.check.duplicate_record_fields]
            sut.check_workspace()
        sut.remove_module("dup_rec")

        # Record unification mismatch.
        rec_unif_err = type_link_old.ModuleDef(
            module_id="rec_u",
            bindings=(
                type_link_old.BindingDef(
                    "bad",
                    type_link_old.Lam(
                        "m",
                        type_link_old.Let(
                            "_",
                            type_link_old.App(type_link_old.Var("m"), type_link_old.Record((("a", type_link_old.Lit("Int")),))),
                            type_link_old.App(type_link_old.Var("m"), type_link_old.Record((("b", type_link_old.Lit("Int")),))),
                        ),
                    ),
                ),
            ),
        )
        sut.register_module(rec_unif_err)
        with self.assertRaises(type_link_old.TypeCheckError):
            sut.check_workspace()
        sut.remove_module("rec_u")

    def test_traits_projections_subsumption_and_resolve(self) -> None:
        """Verify traits, supertrait subsumption, TProj reduction, and resolve_trait_impl."""
        sut = self._sut()
        eq_trait = type_link_old.TraitDef(
            name="Eq",
            type_param="self_t",
            methods=(type_link_old.MethodSig("eq", params=(type_link_old.TVar("self_t"),), ret=type_link_old.TCon("Bool")),),
        )
        ord_trait = type_link_old.TraitDef(
            name="Ord",
            type_param="self_t",
            supertraits=("Eq",),
            methods=(type_link_old.MethodSig("cmp", params=(type_link_old.TVar("self_t"),), ret=type_link_old.TCon("Int")),),
        )
        iter_trait = type_link_old.TraitDef(
            name="Iter",
            type_param="self_t",
            assoc_types=("Item",),
            methods=(
                type_link_old.MethodSig("head", params=(), ret=type_link_old.TProj(type_link_old.TVar("self_t"), "Iter", "Item")),
            ),
        )
        impl_eq_int = type_link_old.TraitImpl(trait_name="Eq", head=type_link_old.TCon("Int"))
        impl_ord_int = type_link_old.TraitImpl(trait_name="Ord", head=type_link_old.TCon("Int"))
        impl_eq_box = type_link_old.TraitImpl(
            trait_name="Eq",
            head=type_link_old.TCon("Box", (type_link_old.TVar("a"),)),
            bounds=(type_link_old.TraitConstraint("Eq", type_link_old.TVar("a")),),
        )
        impl_ord_box = type_link_old.TraitImpl(
            trait_name="Ord",
            head=type_link_old.TCon("Box", (type_link_old.TVar("a"),)),
            bounds=(type_link_old.TraitConstraint("Ord", type_link_old.TVar("a")),),
        )
        impl_iter_box = type_link_old.TraitImpl(
            trait_name="Iter",
            head=type_link_old.TCon("Box", (type_link_old.TVar("a"),)),
            assoc_bindings=(("Item", type_link_old.TVar("a")),),
        )

        base = type_link_old.ModuleDef(
            module_id="base",
            type_decls=("Box",),
            traits=(eq_trait, ord_trait, iter_trait),
            impls=(impl_eq_int, impl_ord_int, impl_eq_box, impl_ord_box, impl_iter_box),
            bindings=(
                type_link_old.BindingDef(
                    "mk_box",
                    type_link_old.Lam("x", type_link_old.Var("x")),
                ),
            ),
        )
        user = type_link_old.ModuleDef(
            module_id="user",
            imports=("base",),
            bindings=(
                # Supertrait subsumption: both Eq and Ord on x -> only Ord[t0] remains.
                type_link_old.BindingDef(
                    "both",
                    type_link_old.Lam(
                        "x",
                        type_link_old.Let(
                            "_e",
                            type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"), (type_link_old.Var("x"),)),
                            type_link_old.TraitMethodCall("Ord", "cmp", type_link_old.Var("x"), (type_link_old.Var("x"),)),
                        ),
                    ),
                ),
                # Concrete constraint discharge on Int.
                type_link_old.BindingDef(
                    "cmp_int",
                    type_link_old.TraitMethodCall("Ord", "cmp", type_link_old.Lit("Int"), (type_link_old.Lit("Int"),)),
                ),
            ),
        )
        sut.apply_workspace_batch((base, user))

        both_scheme = sut.query_binding_type("user", "both")
        self.assertEqual(both_scheme.constraints, (type_link_old.TraitConstraint("Ord", type_link_old.TVar("t0")),))
        self.assertEqual(sut.query_binding_type("user", "cmp_int").body, type_link_old.TCon("Int"))

        # resolve_trait_impl checks.
        resolved = sut.resolve_trait_impl("user", "Eq", type_link_old.TCon("Box", (type_link_old.TCon("Int"),)))  # [slug:type_link_old.resolve.ok]
        self.assertEqual(resolved, impl_eq_box)

        with self.assertRaises(type_link_old.UnknownModuleError):  # [slug:type_link_old.resolve.unknown_module]
            sut.resolve_trait_impl("missing", "Eq", type_link_old.TCon("Int"))

        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            sut.resolve_trait_impl("user", "UnknownTrait", type_link_old.TCon("Int"))

        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.resolve_trait_impl("user", "Eq", type_link_old.TCon("Str"))

        with self.assertRaises(type_link_old.TraitCoherenceError):
            # TVar unifies with both Int and Box[a].
            sut.resolve_trait_impl("user", "Eq", type_link_old.TVar("any_t"))

    def test_trait_coherence_errors_and_discharge_depth(self) -> None:
        """Verify orphan, overlap, supertrait entailment, SCC ambiguity, and bound depth limits."""
        sut = self._sut()
        show_trait = type_link_old.TraitDef(
            name="Show",
            type_param="a",
            methods=(type_link_old.MethodSig("show", params=(), ret=type_link_old.TCon("Str")),),
        )
        read_trait = type_link_old.TraitDef(
            name="Read",
            type_param="a",
            methods=(type_link_old.MethodSig("read", params=(), ret=type_link_old.TVar("a")),),
        )
        base = type_link_old.ModuleDef(
            module_id="base",
            type_decls=("Box",),
            traits=(show_trait, read_trait),
            impls=(
                type_link_old.TraitImpl(trait_name="Show", head=type_link_old.TCon("Int")),
                type_link_old.TraitImpl(
                    trait_name="Show",
                    head=type_link_old.TCon("Box", (type_link_old.TVar("x"),)),
                    bounds=(type_link_old.TraitConstraint("Show", type_link_old.TVar("x")),),
                ),
            ),
        )
        sut.register_module(base)
        sut.check_workspace()

        # Orphan rule violation: foreign trait and foreign/builtin head.
        orphan_mod = type_link_old.ModuleDef(
            module_id="orphan",
            imports=("base",),
            impls=(type_link_old.TraitImpl(trait_name="Show", head=type_link_old.TCon("Bool")),),
        )
        sut.register_module(orphan_mod)
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            sut.check_workspace()
        sut.remove_module("orphan")

        # Overlap violation across two modules imported together.
        m_left = type_link_old.ModuleDef(
            module_id="left",
            imports=("base",),
            type_decls=("Wrap",),
            impls=(type_link_old.TraitImpl(trait_name="Show", head=type_link_old.TCon("Wrap", (type_link_old.TVar("x"),))),),
        )
        m_right = type_link_old.ModuleDef(
            module_id="right",
            imports=("base",),
            traits=(
                type_link_old.TraitDef(name="Show2", type_param="a"),
            ),
        )
        sut.register_module(m_left)
        sut.register_module(m_right)
        sut.check_workspace()

        overlap_mod = type_link_old.ModuleDef(
            module_id="overlap",
            imports=("base",),
            type_decls=("Dup",),
            impls=(
                type_link_old.TraitImpl(trait_name="Show", head=type_link_old.TCon("Dup", (type_link_old.TVar("a"),))),
                type_link_old.TraitImpl(trait_name="Show", head=type_link_old.TCon("Dup", (type_link_old.TCon("Int"),))),
            ),
        )
        sut.register_module(overlap_mod)
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old_impl.inv.coherence]
            sut.check_workspace()
        sut.remove_module("overlap")

        # Supertrait cycle.
        cyc_trait_mod = type_link_old.ModuleDef(
            module_id="cyc_trait",
            traits=(
                type_link_old.TraitDef(name="T1", type_param="a", supertraits=("T2",)),
                type_link_old.TraitDef(name="T2", type_param="a", supertraits=("T1",)),
            ),
        )
        sut.register_module(cyc_trait_mod)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.check_workspace()
        sut.remove_module("cyc_trait")

        # Supertrait entailment failure (missing supertrait bound in subtrait impl).
        sub_trait = type_link_old.TraitDef(name="Pretty", type_param="a", supertraits=("Show",))
        bad_entail = type_link_old.ModuleDef(
            module_id="bad_entail",
            imports=("base",),
            traits=(sub_trait,),
            impls=(
                type_link_old.TraitImpl(
                    trait_name="Pretty",
                    head=type_link_old.TCon("Box", (type_link_old.TVar("x"),)),
                    bounds=(),
                ),
            ),
        )
        sut.register_module(bad_entail)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.check_workspace()
        sut.remove_module("bad_entail")

        # SCC ambiguity: show(read()) leaves unconstrained TVar absent from FTV(body).
        ambig_mod = type_link_old.ModuleDef(
            module_id="ambig",
            imports=("base",),
            bindings=(
                type_link_old.BindingDef(
                    "ambig_fn",
                    type_link_old.TraitMethodCall(
                        "Show",
                        "show",
                        type_link_old.TraitMethodCall("Read", "read", type_link_old.Lit("Int")),
                    ),
                ),
            ),
        )
        sut.register_module(ambig_mod)
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.scc_ambiguity]
            sut.check_workspace()
        sut.remove_module("ambig")

        # Unknown trait or method in TraitMethodCall, and non-TVar unsatisfied constraint.
        for call_expr in (
            type_link_old.TraitMethodCall("NoTrait", "show", type_link_old.Lit("Int")),
            type_link_old.TraitMethodCall("Show", "no_method", type_link_old.Lit("Int")),
            type_link_old.TraitMethodCall("Show", "show", type_link_old.Lit("Bool")),
        ):
            bad_call = type_link_old.ModuleDef(
                module_id="bad_call",
                imports=("base",),
                bindings=(type_link_old.BindingDef("c", call_expr),),
            )
            sut.register_module(bad_call)
            with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
                sut.check_workspace()
            sut.remove_module("bad_call")

        # Depth 32 succeeds, depth 33 fails, and cyclic bound discharge fails.
        deep_trait = type_link_old.TraitDef(
            name="Deep",
            type_param="a",
            methods=(type_link_old.MethodSig("go", params=(), ret=type_link_old.TCon("Int")),),
        )
        deep_mod_ok = type_link_old.ModuleDef(
            module_id="deep_ok",
            type_decls=("Box",),
            traits=(deep_trait,),
            impls=(
                type_link_old.TraitImpl(trait_name="Deep", head=type_link_old.TCon("Int")),
                type_link_old.TraitImpl(
                    trait_name="Deep",
                    head=type_link_old.TCon("Box", (type_link_old.TVar("x"),)),
                    bounds=(type_link_old.TraitConstraint("Deep", type_link_old.TVar("x")),),
                ),
            ),
            bindings=(
                type_link_old.BindingDef(
                    "mk32",
                    type_link_old.Lam("x", type_link_old.TraitMethodCall("Deep", "go", type_link_old.Var("x"))),
                ),
            ),
        )
        sut.register_module(deep_mod_ok)
        sut.check_workspace()

        # Cyclic bound discharge: impl Loop[Box[a]] where Loop[Box[a]]
        cyc_bound_mod = type_link_old.ModuleDef(
            module_id="cyc_bound",
            type_decls=("Box",),
            traits=(
                type_link_old.TraitDef(
                    name="Loop",
                    type_param="a",
                    methods=(type_link_old.MethodSig("spin", params=(), ret=type_link_old.TCon("Int")),),
                ),
            ),
            impls=(
                type_link_old.TraitImpl(
                    trait_name="Loop",
                    head=type_link_old.TCon("Box", (type_link_old.TVar("x"),)),
                    bounds=(type_link_old.TraitConstraint("Loop", type_link_old.TCon("Box", (type_link_old.TVar("x"),))),),
                ),
            ),
            bindings=(
                type_link_old.BindingDef(
                    "call_spin",
                    type_link_old.TraitMethodCall(
                        "Loop",
                        "spin",
                        type_link_old.App(
                            type_link_old.Lam("b", type_link_old.Var("b")),
                            type_link_old.Lit("Int"),
                        ),
                    ),
                ),
            ),
        )
        # Use a concrete Box[Int] receiver via a helper binding or method returning Box[Int].
        box_maker = type_link_old.TraitDef(
            name="MkBox",
            type_param="a",
            methods=(type_link_old.MethodSig("mk", params=(), ret=_make_box_chain(1, type_link_old.TCon("Int"))),),
        )
        cyc_bound_mod2 = type_link_old.ModuleDef(
            module_id="cyc_bound2",
            type_decls=("Box",),
            traits=(
                box_maker,
                type_link_old.TraitDef(
                    name="Loop",
                    type_param="a",
                    methods=(type_link_old.MethodSig("spin", params=(), ret=type_link_old.TCon("Int")),),
                ),
            ),
            impls=(
                type_link_old.TraitImpl(trait_name="MkBox", head=type_link_old.TCon("Int")),
                type_link_old.TraitImpl(
                    trait_name="Loop",
                    head=type_link_old.TCon("Box", (type_link_old.TVar("x"),)),
                    bounds=(type_link_old.TraitConstraint("Loop", type_link_old.TCon("Box", (type_link_old.TVar("x"),))),),
                ),
            ),
            bindings=(
                type_link_old.BindingDef(
                    "call_spin",
                    type_link_old.TraitMethodCall(
                        "Loop",
                        "spin",
                        type_link_old.TraitMethodCall("MkBox", "mk", type_link_old.Lit("Int")),
                    ),
                ),
            ),
        )
        sut.register_module(cyc_bound_mod2)
        with self.assertRaises(type_link_old.TraitCoherenceError):  # [slug:type_link_old.check.cyclic_bound_discharge]
            sut.check_workspace()
        sut.remove_module("cyc_bound2")
        del cyc_bound_mod

        # Depth 32 passes, depth 33 fails.
        depth_ok_mod = type_link_old.ModuleDef(
            module_id="depth32",
            imports=("deep_ok",),
            traits=(
                type_link_old.TraitDef(
                    name="Mk32",
                    type_param="a",
                    methods=(type_link_old.MethodSig("v", params=(), ret=_make_box_chain(32, type_link_old.TCon("Int"))),),
                ),
            ),
            impls=(type_link_old.TraitImpl(trait_name="Mk32", head=type_link_old.TCon("Int")),),
            bindings=(
                type_link_old.BindingDef(
                    "ok32",
                    type_link_old.TraitMethodCall(
                        "Deep",
                        "go",
                        type_link_old.TraitMethodCall("Mk32", "v", type_link_old.Lit("Int")),
                    ),
                ),
            ),
        )
        sut.register_module(depth_ok_mod)
        sut.check_workspace()
        self.assertEqual(sut.query_binding_type("depth32", "ok32").body, type_link_old.TCon("Int"))

        depth_fail_mod = type_link_old.ModuleDef(
            module_id="depth33",
            imports=("deep_ok",),
            traits=(
                type_link_old.TraitDef(
                    name="Mk33",
                    type_param="a",
                    methods=(type_link_old.MethodSig("v", params=(), ret=_make_box_chain(33, type_link_old.TCon("Int"))),),
                ),
            ),
            impls=(type_link_old.TraitImpl(trait_name="Mk33", head=type_link_old.TCon("Int")),),
            bindings=(
                type_link_old.BindingDef(
                    "fail33",
                    type_link_old.TraitMethodCall(
                        "Deep",
                        "go",
                        type_link_old.TraitMethodCall("Mk33", "v", type_link_old.Lit("Int")),
                    ),
                ),
            ),
        )
        sut.register_module(depth_fail_mod)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.check_workspace()
        sut.remove_module("depth33")

    def test_pattern_matching_projections_and_constrained_let(self) -> None:
        """Verify TFun/TRecord/TProj pattern matching, cyclic TProj, constrained let, and symmetric occurs."""
        sut = self._sut()
        iter_trait = type_link_old.TraitDef(
            name="Iter",
            type_param="s",
            assoc_types=("Item",),
            methods=(
                type_link_old.MethodSig("item", params=(), ret=type_link_old.TProj(type_link_old.TVar("s"), "Iter", "Item")),
            ),
        )
        show_trait = type_link_old.TraitDef(
            name="Show",
            type_param="a",
            methods=(type_link_old.MethodSig("show", params=(), ret=type_link_old.TCon("Str")),),
        )
        read_trait = type_link_old.TraitDef(
            name="Read",
            type_param="a",
            methods=(type_link_old.MethodSig("read", params=(), ret=type_link_old.TVar("a")),),
        )
        mk_trait = type_link_old.TraitDef(
            name="Mk",
            type_param="a",
            methods=(
                type_link_old.MethodSig("pair_same", params=(), ret=type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Int")))),
                type_link_old.MethodSig("pair_diff", params=(), ret=type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Bool")))),
                type_link_old.MethodSig("pair_bad1", params=(), ret=type_link_old.TCon("Pair", (type_link_old.TCon("Bool"), type_link_old.TCon("Int")))),
                type_link_old.MethodSig("wrap_box", params=(type_link_old.TVar("b"),), ret=type_link_old.TCon("Box", (type_link_old.TVar("b"),))),
            ),
        )
        fn_trait = type_link_old.TraitDef(name="FnTag", type_param="a")
        rec_trait = type_link_old.TraitDef(name="RecTag", type_param="a")
        proj_trait = type_link_old.TraitDef(name="ProjTag", type_param="a")
        same_trait = type_link_old.TraitDef(name="SamePair", type_param="a")
        first_int_trait = type_link_old.TraitDef(name="FirstInt", type_param="a")

        mod = type_link_old.ModuleDef(
            module_id="m",
            type_decls=("Pair", "Bag", "Box"),
            traits=(iter_trait, show_trait, read_trait, mk_trait, fn_trait, rec_trait, proj_trait, same_trait, first_int_trait),
            impls=(
                type_link_old.TraitImpl(trait_name="Mk", head=type_link_old.TCon("Int")),
                type_link_old.TraitImpl(trait_name="Show", head=type_link_old.TCon("Int")),
                type_link_old.TraitImpl(
                    trait_name="Iter",
                    head=type_link_old.TCon("Bag"),
                    assoc_bindings=(("Item", type_link_old.TCon("Int")),),
                ),
                type_link_old.TraitImpl(
                    trait_name="Iter",
                    head=type_link_old.TCon("Box", (type_link_old.TVar("x"),)),
                    assoc_bindings=(("Item", type_link_old.TProj(type_link_old.TCon("Box", (type_link_old.TVar("x"),)), "Iter", "Item")),),
                ),
                type_link_old.TraitImpl(trait_name="FnTag", head=type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TVar("b"))),
                type_link_old.TraitImpl(trait_name="RecTag", head=type_link_old.TRecord((("b", type_link_old.TVar("y")), ("a", type_link_old.TCon("Int"))))),
                type_link_old.TraitImpl(
                    trait_name="ProjTag",
                    head=type_link_old.TProj(type_link_old.TVar("z"), "Iter", "Item"),
                ),
                type_link_old.TraitImpl(
                    trait_name="SamePair",
                    head=type_link_old.TCon("Pair", (type_link_old.TVar("a"), type_link_old.TVar("a"))),
                ),
                type_link_old.TraitImpl(
                    trait_name="FirstInt",
                    head=type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TVar("b"))),
                ),
            ),
            bindings=(
                # Top-level constrained polymorphic Scheme instantiated later.
                type_link_old.BindingDef(
                    "poly_show",
                    type_link_old.Lam("x", type_link_old.TraitMethodCall("Show", "show", type_link_old.Var("x"))),
                ),
                type_link_old.BindingDef(
                    "use_poly_show",
                    type_link_old.App(type_link_old.Var("poly_show"), type_link_old.Lit("Int")),
                ),
                # Let-bound constrained poly + outer env constraint + concrete TProj + TCon args in Scheme.
                type_link_old.BindingDef(
                    "let_constrained",
                    type_link_old.Let(
                        "f",
                        type_link_old.Lam("x", type_link_old.TraitMethodCall("Show", "show", type_link_old.Var("x"))),
                        type_link_old.App(type_link_old.Var("f"), type_link_old.Lit("Int")),
                    ),
                ),
                type_link_old.BindingDef(
                    "let_outer_constraint",
                    type_link_old.Lam(
                        "y",
                        type_link_old.Let(
                            "g",
                            type_link_old.Lam("z", type_link_old.TraitMethodCall("Show", "show", type_link_old.Var("y"))),
                            type_link_old.App(type_link_old.Var("g"), type_link_old.Lit("Int")),
                        ),
                    ),
                ),
                type_link_old.BindingDef(
                    "wrap_id",
                    type_link_old.Lam(
                        "x",
                        type_link_old.TraitMethodCall("Mk", "wrap_box", type_link_old.Lit("Int"), (type_link_old.Var("x"),)),
                    ),
                ),
                # Matching TRecord unification.
                type_link_old.BindingDef(
                    "unify_rec",
                    type_link_old.Lam(
                        "m",
                        type_link_old.Let(
                            "_",
                            type_link_old.App(type_link_old.Var("m"), type_link_old.Record((("a", type_link_old.Lit("Int")),))),
                            type_link_old.App(type_link_old.Var("m"), type_link_old.Record((("a", type_link_old.Lit("Int")),))),
                        ),
                    ),
                ),
                # Unifying matching unreduced TProj pairs (and cyclic TProj).
                type_link_old.BindingDef(
                    "unify_proj",
                    type_link_old.Lam(
                        "m",
                        type_link_old.Lam(
                            "a",
                            type_link_old.Lam(
                                "b",
                                type_link_old.Let(
                                    "_",
                                    type_link_old.App(
                                        type_link_old.Var("m"),
                                        type_link_old.TraitMethodCall("Iter", "item", type_link_old.Var("a")),
                                    ),
                                    type_link_old.App(
                                        type_link_old.Var("m"),
                                        type_link_old.TraitMethodCall("Iter", "item", type_link_old.Var("b")),
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
                type_link_old.BindingDef(
                    "cyc_proj",
                    type_link_old.TraitMethodCall(
                        "Iter",
                        "item",
                        type_link_old.TraitMethodCall("Mk", "wrap_box", type_link_old.Lit("Int"), (type_link_old.Lit("Int"),)),
                    ),
                ),
            ),
        )
        sut.register_module(mod)
        sut.check_workspace()
        self.assertEqual(sut.query_binding_type("m", "use_poly_show").body, type_link_old.TCon("Str"))
        self.assertEqual(sut.query_binding_type("m", "wrap_id").quantified, ("t0",))

        # resolve_trait_impl exercising TFun, TRecord, TProj heads.
        self.assertEqual(
            sut.resolve_trait_impl("m", "FnTag", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Bool"))).trait_name,
            "FnTag",
        )
        self.assertEqual(
            sut.resolve_trait_impl(
                "m",
                "RecTag",
                type_link_old.TRecord((("a", type_link_old.TCon("Int")), ("b", type_link_old.TCon("Str")))),
            ).trait_name,
            "RecTag",
        )
        self.assertEqual(
            sut.resolve_trait_impl(
                "m",
                "ProjTag",
                type_link_old.TProj(type_link_old.TVar("q"), "Iter", "Item"),
            ).trait_name,
            "ProjTag",
        )

        # Pattern-match failure branches for TFun, TRecord, TProj, repeated var, TCon arg mismatch.
        sub_check = type_link_old.ModuleDef(
            module_id="sub_check",
            imports=("m",),
            traits=(
                type_link_old.TraitDef(name="FnSub", type_param="a", supertraits=("FnTag",)),
                type_link_old.TraitDef(name="RecSub", type_param="a", supertraits=("RecTag",)),
                type_link_old.TraitDef(name="ProjSub", type_param="a", supertraits=("ProjTag",)),
                type_link_old.TraitDef(name="SameSub", type_param="a", supertraits=("SamePair",)),
                type_link_old.TraitDef(name="FirstIntSub", type_param="a", supertraits=("FirstInt",)),
            ),
            impls=(
                type_link_old.TraitImpl(
                    trait_name="FnSub",
                    head=type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Bool")),
                ),
                type_link_old.TraitImpl(
                    trait_name="RecSub",
                    head=type_link_old.TRecord((("a", type_link_old.TCon("Int")), ("b", type_link_old.TCon("Str")))),
                ),
                type_link_old.TraitImpl(
                    trait_name="ProjSub",
                    head=type_link_old.TProj(type_link_old.TVar("w"), "Iter", "Item"),
                ),
                type_link_old.TraitImpl(
                    trait_name="SameSub",
                    head=type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Int"))),
                ),
                type_link_old.TraitImpl(
                    trait_name="FirstIntSub",
                    head=type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Bool"))),
                ),
            ),
        )
        sut.register_module(sub_check)
        sut.check_workspace()
        self.assertTrue(sut.is_module_checked("sub_check"))

        # Test failing pattern match branches in supertrait entailment.
        failing_sub_heads = [
            ("FnSub", type_link_old.TFun(type_link_old.TCon("Bool"), type_link_old.TCon("Bool"))),
            ("FnSub", type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Int"))),
            ("RecSub", type_link_old.TRecord((("a", type_link_old.TCon("Int")), ("c", type_link_old.TCon("Str"))))),
            ("RecSub", type_link_old.TRecord((("a", type_link_old.TCon("Int")), ("b", type_link_old.TCon("Int"))))),
            ("ProjSub", type_link_old.TProj(type_link_old.TVar("w"), "Iter", "Other")),
            ("SameSub", type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Bool")))),
            ("FirstIntSub", type_link_old.TCon("Pair", (type_link_old.TCon("Bool"), type_link_old.TCon("Bool")))),
        ]
        for sub_name, bad_head in failing_sub_heads:
            bad_sub = type_link_old.ModuleDef(
                module_id="bad_sub",
                imports=("m", "sub_check"),
                traits=(type_link_old.TraitDef(name="SubBad", type_param="a", supertraits=(sub_name,)),),
                impls=(type_link_old.TraitImpl(trait_name="SubBad", head=bad_head),),
            )
            sut.register_module(bad_sub)
            with self.assertRaises(type_link_old.TraitCoherenceError):
                sut.check_workspace()
            sut.remove_module("bad_sub")

        # Symmetric occurs check (u2 is TVar in _ftv(u1)).
        sym_occ = type_link_old.ModuleDef(
            module_id="sym_occ",
            bindings=(
                type_link_old.BindingDef(
                    "f",
                    type_link_old.Lam(
                        "x",
                        type_link_old.App(
                            type_link_old.Lam(
                                "y",
                                type_link_old.App(type_link_old.Var("y"), type_link_old.Lam("z", type_link_old.Var("x"))),
                            ),
                            type_link_old.Var("x"),
                        ),
                    ),
                ),
            ),
        )
        sut.register_module(sym_occ)
        with self.assertRaises(type_link_old.TypeCheckError):
            sut.check_workspace()
        sut.remove_module("sym_occ")

        # Let ambiguity error.
        let_ambig = type_link_old.ModuleDef(
            module_id="let_ambig",
            imports=("m",),
            bindings=(
                type_link_old.BindingDef(
                    "f",
                    type_link_old.Let(
                        "x",
                        type_link_old.TraitMethodCall(
                            "Show",
                            "show",
                            type_link_old.TraitMethodCall("Read", "read", type_link_old.Lit("Int")),
                        ),
                        type_link_old.Var("x"),
                    ),
                ),
            ),
        )
        sut.register_module(let_ambig)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.check_workspace()
        sut.remove_module("let_ambig")

        # Unification failure between mismatched TProj terms.
        other_proj_trait = type_link_old.TraitDef(
            name="OtherProj",
            type_param="s",
            assoc_types=("Val",),
            methods=(type_link_old.MethodSig("get", params=(), ret=type_link_old.TProj(type_link_old.TVar("s"), "OtherProj", "Val")),),
        )
        proj_mismatch = type_link_old.ModuleDef(
            module_id="proj_mis",
            imports=("m",),
            traits=(other_proj_trait,),
            bindings=(
                type_link_old.BindingDef(
                    "f",
                    type_link_old.Lam(
                        "fn",
                        type_link_old.Lam(
                            "a",
                            type_link_old.Lam(
                                "b",
                                type_link_old.Let(
                                    "_",
                                    type_link_old.App(type_link_old.Var("fn"), type_link_old.TraitMethodCall("Iter", "item", type_link_old.Var("a"))),
                                    type_link_old.App(type_link_old.Var("fn"), type_link_old.TraitMethodCall("OtherProj", "get", type_link_old.Var("b"))),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        )
        sut.register_module(proj_mismatch)
        with self.assertRaises(type_link_old.TypeCheckError):
            sut.check_workspace()
        sut.remove_module("proj_mis")

    def test_duplicate_trait_members_record_fields_and_entailment_depth(self) -> None:
        """Verify duplicate trait members, duplicate TRecord fields in traits/impls, and recursive entailment."""
        sut = self._sut()
        dup_rec = type_link_old.TRecord((("a", type_link_old.TCon("Int")), ("a", type_link_old.TCon("Bool"))))

        # Duplicate method, duplicate assoc_type, and duplicate TRecord in MethodSig/TraitImpl.
        coherence_cases = [
            type_link_old.ModuleDef(
                module_id="c1",
                traits=(
                    type_link_old.TraitDef(
                        name="T",
                        type_param="a",
                        methods=(
                            type_link_old.MethodSig("m", params=(), ret=type_link_old.TCon("Int")),
                            type_link_old.MethodSig("m", params=(), ret=type_link_old.TCon("Int")),
                        ),
                    ),
                ),
            ),
            type_link_old.ModuleDef(
                module_id="c2",
                traits=(type_link_old.TraitDef(name="T", type_param="a", assoc_types=("A", "A")),),
            ),
            type_link_old.ModuleDef(
                module_id="c3",
                traits=(
                    type_link_old.TraitDef(
                        name="T",
                        type_param="a",
                        methods=(type_link_old.MethodSig("m", params=(dup_rec,), ret=type_link_old.TCon("Int")),),
                    ),
                ),
            ),
            type_link_old.ModuleDef(
                module_id="c4",
                traits=(type_link_old.TraitDef(name="T", type_param="a"),),
                impls=(type_link_old.TraitImpl(trait_name="T", head=dup_rec),),
            ),
            type_link_old.ModuleDef(
                module_id="c5",
                traits=(type_link_old.TraitDef(name="T", type_param="a", assoc_types=("X",)),),
                impls=(
                    type_link_old.TraitImpl(
                        trait_name="T",
                        head=type_link_old.TCon("Int"),
                        assoc_bindings=(("X", dup_rec),),
                    ),
                ),
            ),
        ]
        for cmod in coherence_cases:
            sut.register_module(cmod)
            with self.assertRaises(type_link_old.TraitCoherenceError):
                sut.check_workspace()
            sut.remove_module(cmod.module_id)

        # Recursive supertrait entailment: succeeding impl discharge, cyclic impl entailment, and depth > 32.
        base_sup = type_link_old.ModuleDef(
            module_id="bs",
            type_decls=("Box",),
            traits=(
                type_link_old.TraitDef(name="Sup", type_param="a"),
                type_link_old.TraitDef(name="Sub", type_param="a", supertraits=("Sup",)),
            ),
            impls=(
                type_link_old.TraitImpl(trait_name="Sup", head=type_link_old.TCon("Int")),
                type_link_old.TraitImpl(
                    trait_name="Sup",
                    head=type_link_old.TCon("Box", (type_link_old.TVar("x"),)),
                    bounds=(type_link_old.TraitConstraint("Sup", type_link_old.TVar("x")),),
                ),
                type_link_old.TraitImpl(
                    trait_name="Sub",
                    head=type_link_old.TCon("Box", (type_link_old.TCon("Int"),)),
                ),
            ),
        )
        sut.register_module(base_sup)
        sut.check_workspace()
        self.assertTrue(sut.is_module_checked("bs"))

        # Cyclic supertrait entailment (Sup2 on Box[x] requires Sup2 on Box[x]).
        cyc_ent = type_link_old.ModuleDef(
            module_id="ce",
            type_decls=("Box",),
            traits=(
                type_link_old.TraitDef(name="Sup2", type_param="a"),
                type_link_old.TraitDef(name="Sub2", type_param="a", supertraits=("Sup2",)),
            ),
            impls=(
                type_link_old.TraitImpl(
                    trait_name="Sup2",
                    head=type_link_old.TCon("Box", (type_link_old.TVar("x"),)),
                    bounds=(type_link_old.TraitConstraint("Sup2", type_link_old.TCon("Box", (type_link_old.TVar("x"),))),),
                ),
                type_link_old.TraitImpl(
                    trait_name="Sub2",
                    head=type_link_old.TCon("Box", (type_link_old.TCon("Int"),)),
                ),
            ),
        )
        sut.register_module(cyc_ent)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.check_workspace()
        sut.remove_module("ce")

        # Deep supertrait entailment (> 32 steps).
        deep_ent = type_link_old.ModuleDef(
            module_id="de",
            imports=("bs",),
            traits=(type_link_old.TraitDef(name="Sub3", type_param="a", supertraits=("Sup",)),),
            impls=(
                type_link_old.TraitImpl(
                    trait_name="Sub3",
                    head=_make_box_chain(34, type_link_old.TCon("Int")),
                ),
            ),
        )
        sut.register_module(deep_ent)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.check_workspace()
        sut.remove_module("de")

        # Transitive trait definition chain: C imports B (not A), B defines Mid: Sup.
        t_a = type_link_old.ModuleDef(
            module_id="ta",
            type_decls=("Box",),
            traits=(type_link_old.TraitDef(name="TSup", type_param="a"),),
            impls=(type_link_old.TraitImpl(trait_name="TSup", head=type_link_old.TCon("Int")),),
        )
        t_b = type_link_old.ModuleDef(
            module_id="tb",
            imports=("ta",),
            traits=(type_link_old.TraitDef(name="TMid", type_param="a", supertraits=("TSup",)),),
            impls=(type_link_old.TraitImpl(trait_name="TMid", head=type_link_old.TCon("Int")),),
        )
        t_c = type_link_old.ModuleDef(
            module_id="tc",
            imports=("tb",),
            traits=(type_link_old.TraitDef(name="TSub", type_param="a", supertraits=("TMid",)),),
            impls=(type_link_old.TraitImpl(trait_name="TSub", head=type_link_old.TCon("Int")),),
        )
        sut.apply_workspace_batch((t_a, t_b, t_c))
        self.assertTrue(sut.is_module_checked("tc"))

        # Diamond import sharing identical TraitImpl does not false-overlap.
        d_left = type_link_old.ModuleDef(module_id="dl", imports=("ta",))
        d_right = type_link_old.ModuleDef(module_id="dr", imports=("ta",))
        d_top = type_link_old.ModuleDef(module_id="dt", imports=("dl", "dr"))
        sut.apply_workspace_batch((d_left, d_right, d_top))
        self.assertTrue(sut.is_module_checked("dt"))

        # Unknown supertrait, duplicate trait name, and TraitMethodCall arity mismatch.
        unk_sup = type_link_old.ModuleDef(
            module_id="us",
            traits=(type_link_old.TraitDef(name="Bad", type_param="a", supertraits=("NoSuch",)),),
        )
        sut.register_module(unk_sup)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.check_workspace()
        sut.remove_module("us")

        dup_tr = type_link_old.ModuleDef(
            module_id="dt2",
            traits=(
                type_link_old.TraitDef(name="DupT", type_param="a"),
                type_link_old.TraitDef(name="DupT", type_param="a"),
            ),
        )
        sut.register_module(dup_tr)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            sut.check_workspace()
        sut.remove_module("dt2")

        arity_mod = type_link_old.ModuleDef(
            module_id="am",
            traits=(
                type_link_old.TraitDef(
                    name="HasArg",
                    type_param="a",
                    methods=(type_link_old.MethodSig("m", params=(type_link_old.TCon("Int"),), ret=type_link_old.TCon("Int")),),
                ),
            ),
            impls=(type_link_old.TraitImpl(trait_name="HasArg", head=type_link_old.TCon("Int")),),
            bindings=(
                type_link_old.BindingDef(
                    "bad_arity",
                    type_link_old.TraitMethodCall("HasArg", "m", type_link_old.Lit("Int"), ()),
                ),
            ),
        )
        sut.register_module(arity_mod)
        with self.assertRaises(type_link_old.TypeCheckError):
            sut.check_workspace()
        sut.remove_module("am")


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T16:50:12Z
# LAST_CHANGED: 2026-11-22T16:50:12Z
# CHANGES:
# - [2026-11-22T16:50:12Z] [kind:behavior] [Lines: NEW] Delta: Updated +13 (_make_box_chain, TypeLinkerImplTest._sut, TypeLinkerImplTest.test_register_update_remove_lifecycle, TypeLinkerImplTest.test_register_update_remove_precondition_errors)
# COVERAGE_AUDIT: 2026-11-22T16:50:12Z
# QA_AUDIT: 2026-11-22T16:50:12Z
# TEST_REQ_AUDIT: 2026-11-22T16:50:12Z
# --- END AUTOFAB METADATA ---

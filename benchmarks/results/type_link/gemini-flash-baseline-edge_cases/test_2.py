"""Unit tests for incremental Hindley-Milner type checking and module linking."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from type_link.lib import type_link_impl
from type_link.lib.type_link import (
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
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeLinker,
    UnknownModuleError,
    Var,
)


class TypeLinkerImplTest(LifecycleTestCase):
    """Contract verification suite for the incremental type linker."""

    target = type_link_impl.TypeLinkerImpl

    def _linker(self) -> TypeLinker:
        """Return the typed TypeLinker singleton under test."""
        return self.get_singleton(TypeLinker)

    def test_register_module_ok_and_duplicate_imports(self) -> None:  # [slug:type_link.register.ok] [slug:type_link_impl.register.init_state]
        """Verify module registration initializes unchecked state with zero rechecks."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef(module_id="b", imports=("a", "a"), bindings=(BindingDef("y", Var("x")),))
        linker.register_module(mod_a)
        linker.register_module(mod_b)

        self.assertEqual(set(linker.module_ids()), {"a", "b"})
        self.assertEqual(linker.get_module("a"), mod_a)
        self.assertFalse(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 0)
        self.assertFalse(linker.is_module_checked("b"))
        self.assertEqual(linker.recheck_count("b"), 0)
        self.assertFalse(linker.is_module_checked("nonexistent"))
        self.assertEqual(linker.recheck_count("nonexistent"), 0)

    def test_register_module_preconditions(self) -> None:
        """Verify duplicate registration, self-cycle, and missing import raise contracted errors."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="a")
        linker.register_module(mod_a)

        with self.assertRaises(DuplicateModuleError) as dup_ctx:  # [slug:type_link.register.duplicate]
            linker.register_module(mod_a)
        self.assertEqual(dup_ctx.exception.module_id, "a")

        with self.assertRaises(ModuleDependencyCycleError) as cyc_ctx:  # [slug:type_link.register.self_cycle]
            linker.register_module(ModuleDef(module_id="self_mod", imports=("self_mod",)))
        self.assertIn("self_mod", cyc_ctx.exception.cycle)

        with self.assertRaises(MissingImportError) as imp_ctx:  # [slug:type_link.register.missing_import]
            linker.register_module(ModuleDef(module_id="b", imports=("missing",)))
        self.assertEqual(imp_ctx.exception.module_id, "b")
        self.assertEqual(imp_ctx.exception.missing_import, "missing")

    def test_update_module_invalidates_transitive_dependents(self) -> None:  # [slug:type_link.update.ok]
        """Verify updating a module replaces its definition and invalidates transitive dependents."""
        linker = self._linker()
        linker.register_module(ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),)))
        linker.register_module(ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("x")),)))
        linker.register_module(ModuleDef("c", imports=("b",), bindings=(BindingDef("z", Var("y")),)))
        linker.check_workspace()

        updated_a = ModuleDef("a", bindings=(BindingDef("x", Lit("Bool")),))
        linker.update_module(updated_a)

        self.assertEqual(linker.get_module("a"), updated_a)
        self.assertFalse(linker.is_module_checked("a"))
        self.assertFalse(linker.is_module_checked("b"))
        self.assertFalse(linker.is_module_checked("c"))

    def test_update_module_preconditions_and_preservation(self) -> None:  # [slug:type_link_impl.update.preserve_on_error] [slug:type_link_impl.inv.acyclic_dag]
        """Verify update validation failures raise contracted errors without mutating prior state."""
        linker = self._linker()
        mod_a = ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        linker.register_module(mod_a)
        linker.register_module(mod_b)
        linker.check_workspace()

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.update.unknown]
            linker.update_module(ModuleDef("missing"))

        with self.assertRaises(MissingImportError):  # [slug:type_link.update.missing_import]
            linker.update_module(ModuleDef("a", imports=("unknown_dep",)))
        self.assertEqual(linker.get_module("a"), mod_a)
        self.assertTrue(linker.is_module_checked("a"))

        with self.assertRaises(ModuleDependencyCycleError) as cyc_ctx:  # [slug:type_link.update.cycle_rollback]
            linker.update_module(ModuleDef("a", imports=("b",)))
        self.assertTrue(len(cyc_ctx.exception.cycle) >= 2)
        self.assertEqual(linker.get_module("a"), mod_a)
        self.assertTrue(linker.is_module_checked("a"))
        self.assertTrue(linker.is_module_checked("b"))

    def test_remove_module_ok_and_errors(self) -> None:
        """Verify module removal succeeds when unreferenced and rejects unknown or imported modules."""
        linker = self._linker()
        linker.register_module(ModuleDef("a"))
        linker.register_module(ModuleDef("b", imports=("a",)))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.remove.unknown]
            linker.remove_module("missing")

        with self.assertRaises(MissingImportError) as imp_ctx:  # [slug:type_link.remove.imported]
            linker.remove_module("a")
        self.assertEqual(imp_ctx.exception.missing_import, "a")

        linker.remove_module("b")
        linker.remove_module("a")
        self.assertEqual(list(linker.module_ids()), [])  # [slug:type_link.remove.ok]

    def test_apply_workspace_batch_commit_and_reset_reupsert(self) -> None:  # [slug:type_link.batch.commit_ok]
        """Verify atomic batch commits upserts/removals, empty batches, and remove-plus-upsert reset."""
        linker = self._linker()
        mod_a = ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        mod_unused = ModuleDef("unused", bindings=(BindingDef("u", Lit("Str")),))

        report1 = linker.apply_workspace_batch(upserts=(mod_b, mod_a, mod_unused))
        self.assertEqual(report1.checked_modules.index("a") < report1.checked_modules.index("b"), True)
        self.assertEqual(report1.total_bindings, 3)

        empty_report = linker.apply_workspace_batch(upserts=())
        self.assertEqual(empty_report.checked_modules, ())
        self.assertEqual(set(empty_report.skipped_modules), {"a", "b", "unused"})
        self.assertEqual(empty_report.total_bindings, 3)

        mod_a_same = ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),))
        report2 = linker.apply_workspace_batch(upserts=(mod_a_same,), removals=("a", "unused"))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 2)
        self.assertIn("a", report2.checked_modules)
        self.assertIn("b", report2.checked_modules)
        self.assertEqual(report2.total_bindings, 2)

    def test_apply_workspace_batch_errors_are_atomic(self) -> None:  # [slug:type_link_impl.batch.staged_atomicity]
        """Verify failed batches leave registered modules, snapshots, and recheck counts unchanged."""
        linker = self._linker()
        mod_a = ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        linker.apply_workspace_batch(upserts=(mod_a, mod_b))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.batch.removal_error]
            linker.apply_workspace_batch(upserts=(), removals=("missing",))

        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.removal_error]
            linker.apply_workspace_batch(upserts=(), removals=("a",))

        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.missing_import]
            linker.apply_workspace_batch(upserts=(ModuleDef("c", imports=("nope",)),))

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.batch.cycle]
            linker.apply_workspace_batch(
                upserts=(ModuleDef("c", imports=("d",)), ModuleDef("d", imports=("c",)))
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "c",
                        impls=(TraitImpl("UnknownTrait", TCon("Int")),),
                    ),
                )
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "c",
                        bindings=(BindingDef("bad", App(Lit("Int"), Lit("Bool"))),),
                    ),
                )
            )

        self.assertEqual(set(linker.module_ids()), {"a", "b"})
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int")))

    def test_check_workspace_topological_order_and_early_cutoff(self) -> None:  # [slug:type_link.check.ok] [slug:type_link.check.early_cutoff] [slug:type_link_impl.check.early_cutoff]
        """Verify diamond dependency order and early cutoff skipping for unchanged signatures."""
        linker = self._linker()
        mod_a = ModuleDef(
            "a",
            bindings=(BindingDef("id", Lam("x", Var("x"))),),
        )
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("b_id", Var("id")),))
        mod_c = ModuleDef("c", imports=("a",), bindings=(BindingDef("c_val", Lit("Int")),))
        mod_d = ModuleDef(
            "d",
            imports=("b", "c"),
            bindings=(BindingDef("d_val", App(Var("b_id"), Var("c_val"))),),
        )
        linker.register_module(mod_a)
        linker.register_module(mod_b)
        linker.register_module(mod_c)
        linker.register_module(mod_d)

        rep1 = linker.check_workspace()
        idx = {m: i for i, m in enumerate(rep1.checked_modules)}
        self.assertTrue(idx["a"] < idx["b"] < idx["d"])
        self.assertTrue(idx["a"] < idx["c"] < idx["d"])
        self.assertEqual(rep1.total_bindings, 4)

        rep2 = linker.check_workspace()
        self.assertEqual(rep2.checked_modules, ())
        self.assertEqual(set(rep2.skipped_modules), {"a", "b", "c", "d"})

        # Alpha-equivalent body update in `a` must skip `b`, `c`, and `d`.
        linker.update_module(
            ModuleDef(
                "a",
                bindings=(BindingDef("id", Let("k", Lit("Int"), Lam("y", Var("y")))),),
            )
        )
        rep3 = linker.check_workspace()
        self.assertEqual(rep3.checked_modules, ("a",))
        self.assertEqual(set(rep3.skipped_modules), {"b", "c", "d"})
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 1)

        # Signature change in `a` re-checks `b` and `c`, but `d` can skip if `b` & `c` signatures don't change?
        # Here `b` exports `Var("id")` so `b`'s signature changes, while `c` exports `Lit("Int")` (unchanged).
        linker.register_module(ModuleDef("e", imports=("c",), bindings=(BindingDef("e_val", Var("c_val")),)))
        linker.check_workspace()
        linker.update_module(ModuleDef("a", bindings=(BindingDef("id", Lam("x", Lit("Bool"))),)))
        rep4 = linker.check_workspace()
        self.assertIn("c", rep4.checked_modules)
        self.assertIn("e", rep4.skipped_modules)

    def test_check_workspace_trait_change_prevents_early_cutoff(self) -> None:  # [slug:type_link.check.early_cutoff] [slug:type_link_impl.check.early_cutoff]
        """Verify trait definition or implementation changes prevent skipping transitive dependents."""
        linker = self._linker()
        show_trait = TraitDef("Show", "a", methods=(MethodSig("show", (), TCon("Str")),))
        mod_a = ModuleDef(
            "a",
            type_decls=("Tag",),
            traits=(show_trait,),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("x", Lit("Int")),),
        )
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Lit("Bool")),))
        mod_c = ModuleDef("c", imports=("b",), bindings=(BindingDef("z", Lit("Str")),))
        linker.apply_workspace_batch(upserts=(mod_a, mod_b, mod_c))

        # Adding a new TraitImpl in `a` must force transitive dependent `c` to re-check.
        linker.update_module(
            ModuleDef(
                "a",
                type_decls=("Tag",),
                traits=(show_trait,),
                impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Tag"))),
                bindings=(BindingDef("x", Lit("Int")),),
            )
        )
        rep = linker.check_workspace()
        self.assertEqual(set(rep.checked_modules), {"a", "b", "c"})

    def test_check_workspace_rollback_on_error(self) -> None:  # [slug:type_link_impl.check.rollback_on_error]
        """Verify check_workspace preserves prior certified snapshots and recheck counts on failure."""
        linker = self._linker()
        linker.register_module(ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),)))
        linker.register_module(ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("x")),)))
        linker.check_workspace()

        linker.update_module(ModuleDef("a", bindings=(BindingDef("x", Lit("Bool")),)))
        linker.register_module(ModuleDef("c", imports=("a",), bindings=(BindingDef("bad", Var("missing")),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.check_workspace()

        self.assertFalse(linker.is_module_checked("a"))
        self.assertFalse(linker.is_module_checked("b"))
        self.assertFalse(linker.is_module_checked("c"))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.recheck_count("c"), 0)

    def test_polymorphism_records_imports_and_sccs(self) -> None:  # [slug:type_link.query.ok]
        """Verify let-polymorphism, record canonicalization, qualified/ordered imports, and SCC inference."""
        linker = self._linker()
        mod_1 = ModuleDef(
            "m1",
            bindings=(
                BindingDef("shared", Lit("Int")),
                BindingDef("only1", Lit("Str")),
            ),
        )
        mod_2 = ModuleDef(
            "m2",
            bindings=(BindingDef("shared", Lit("Bool")),),
        )
        mod_main = ModuleDef(
            "main",
            imports=("m1", "m2"),
            bindings=(
                BindingDef("first_match", Var("shared")),
                BindingDef("qual_match", Var("m2.shared")),
                BindingDef(
                    "poly_let",
                    Let(
                        "id",
                        Lam("x", Var("x")),
                        Record((("b", App(Var("id"), Lit("Bool"))), ("a", App(Var("id"), Lit("Int"))))),
                    ),
                ),
                BindingDef("field_direct", FieldAccess(Var("poly_let"), "a")),
                BindingDef(
                    "field_deferred",
                    App(Lam("r", FieldAccess(Var("r"), "x")), Record((("x", Lit("Str")), ("y", Lit("Int"))))),
                ),
                BindingDef("even", Lam("n", App(Var("odd"), Var("n")))),
                BindingDef("odd", Lam("n", App(Var("even"), Var("n")))),
                BindingDef("const_fn", Lam("x", Lam("y", Var("x")))),
            ),
        )
        linker.apply_workspace_batch(upserts=(mod_1, mod_2, mod_main))

        self.assertEqual(linker.query_binding_type("main", "first_match"), Scheme((), TCon("Int")))
        self.assertEqual(linker.query_binding_type("main", "qual_match"), Scheme((), TCon("Bool")))
        self.assertEqual(
            linker.query_binding_type("main", "poly_let"),
            Scheme((), TRecord((("a", TCon("Int")), ("b", TCon("Bool"))))),
        )
        self.assertEqual(linker.query_binding_type("main", "field_direct"), Scheme((), TCon("Int")))
        self.assertEqual(linker.query_binding_type("main", "field_deferred"), Scheme((), TCon("Str")))
        self.assertEqual(
            linker.query_binding_type("main", "const_fn"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TFun(TVar("t1"), TVar("t0")))),
        )
        even_scheme = linker.query_binding_type("main", "even")
        self.assertEqual(even_scheme.quantified, ("t0", "t1"))
        self.assertEqual(even_scheme.body, TFun(TVar("t0"), TVar("t1")))

    def test_type_inference_and_unification_errors(self) -> None:
        """Verify occurs check, unification mismatches, unbound vars, and invalid field accesses."""
        linker = self._linker()
        linker.register_module(ModuleDef("dep", bindings=(BindingDef("ok", Lit("Int")),)))
        bad_modules: list[ModuleDef] = [
            ModuleDef("u1", imports=("dep",), bindings=(BindingDef("b", Var("dep.nope")),)),
            ModuleDef("u2", bindings=(BindingDef("b", Lam("x", App(Var("x"), Var("x")))),)),
            ModuleDef("u3", bindings=(BindingDef("b", Lam("x", App(Lam("f", App(Var("f"), Var("x"))), Var("x")))),)),
            ModuleDef(
                "u4",
                bindings=(
                    BindingDef(
                        "b",
                        App(
                            Lam("r", FieldAccess(Var("r"), "missing")),
                            Record((("x", Lit("Int")),)),
                        ),
                    ),
                ),
            ),
            ModuleDef("u5", bindings=(BindingDef("b", FieldAccess(Lit("Int"), "x")),)),
            ModuleDef("u6", bindings=(BindingDef("b", Lam("r", FieldAccess(Var("r"), "x"))),)),
            ModuleDef(
                "u7",
                bindings=(
                    BindingDef(
                        "b",
                        App(
                            Lam("r", FieldAccess(Var("r"), "x")),
                            Record((("y", Lit("Int")),)),
                        ),
                    ),
                ),
            ),
            ModuleDef(
                "u8",
                bindings=(
                    BindingDef(
                        "b",
                        App(
                            Lam("x", App(Lam("f", App(Var("f"), Lit("Int"))), Var("x"))),
                            Lit("Bool"),
                        ),
                    ),
                ),
            ),
            ModuleDef(
                "u9",
                bindings=(
                    BindingDef(
                        "b",
                        App(
                            Lam("r", FieldAccess(Var("r"), "b")),
                            Record((("a", Lit("Int")),)),
                        ),
                    ),
                ),
            ),
        ]
        # Also test direct TRecord field set mismatch, TFun vs TCon, TCon mismatch via TraitMethodCall
        t_mismatch = TraitDef(
            "PairCheck",
            "a",
            methods=(
                MethodSig("m_rec", (TRecord((("x", TCon("Int")),)),), TCon("Int")),
                MethodSig("m_con", (TCon("Box", (TCon("Int"),)),), TCon("Int")),
            ),
        )
        bad_modules.extend(
            [
                ModuleDef(
                    "u10",
                    traits=(t_mismatch,),
                    impls=(TraitImpl("PairCheck", TCon("Int")),),
                    bindings=(
                        BindingDef(
                            "b",
                            TraitMethodCall("PairCheck", "m_rec", Lit("Int"), (Record((("y", Lit("Int")),)),)),
                        ),
                    ),
                ),
                ModuleDef(
                    "u11",
                    traits=(t_mismatch,),
                    impls=(TraitImpl("PairCheck", TCon("Int")),),
                    bindings=(
                        BindingDef(
                            "b",
                            TraitMethodCall("PairCheck", "m_con", Lit("Int"), (Lit("Int"),)),
                        ),
                    ),
                ),
                ModuleDef(
                    "u12",
                    bindings=(
                        BindingDef(
                            "b",
                            App(
                                Lam(
                                    "x",
                                    Let(
                                        "f",
                                        Lam("y", Var("y")),
                                        App(Lam("g", App(Var("g"), Var("x"))), Var("x")),
                                    ),
                                ),
                                Lit("Int"),
                            ),
                        ),
                    ),
                ),
            ]
        )
        for mod in bad_modules:
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
                linker.apply_workspace_batch(upserts=(mod,))

    def test_occurs_check_right_hand_tvar(self) -> None:
        """Verify occurs check rejects recursive binding when TVar is on the right-hand side."""
        linker = self._linker()
        t_eq = TraitDef("Same", "a", methods=(MethodSig("same", (TVar("a"),), TCon("Int")),))
        mod = ModuleDef(
            "m_occ",
            traits=(t_eq,),
            impls=(TraitImpl("Same", TVar("x")),),
            bindings=(
                BindingDef(
                    "bad",
                    Lam("x", TraitMethodCall("Same", "same", Var("x"), (Lam("z", Var("x")),))),
                ),
            ),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(upserts=(mod,))

    def test_duplicate_record_fields_rejected(self) -> None:
        """Verify duplicate record field names are rejected in expressions, traits, impls, and nested terms."""
        linker = self._linker()
        dup_rec = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        cases = [
            ModuleDef("d1", bindings=(BindingDef("r", Record((("a", Lit("Int")), ("a", Lit("Bool"))))),)),
            ModuleDef("d2", traits=(TraitDef("T", "a", methods=(MethodSig("m", (dup_rec,), TCon("Int")),)),)),
            ModuleDef("d3", traits=(TraitDef("T", "a", methods=(MethodSig("m", (), TFun(TCon("Int"), dup_rec)),)),)),
            ModuleDef(
                "d4",
                traits=(TraitDef("T", "a", assoc_types=("A",)),),
                impls=(TraitImpl("T", TCon("Box", (dup_rec,))),),
            ),
            ModuleDef(
                "d5",
                traits=(TraitDef("T", "a"), TraitDef("B", "a")),
                impls=(TraitImpl("T", TCon("Int"), bounds=(TraitConstraint("B", TProj(dup_rec, "T", "A")),)),),
            ),
            ModuleDef(
                "d6",
                traits=(TraitDef("T", "a", assoc_types=("A",)),),
                impls=(TraitImpl("T", TCon("Int"), assoc_bindings=(("A", dup_rec),)),),
            ),
        ]
        for mod in cases:
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
                linker.apply_workspace_batch(upserts=(mod,))

    def test_value_restriction_and_expansive_let(self) -> None:  # [slug:type_link.check.value_restriction]
        """Verify syntactic values generalize while expansive expressions do not retain free type variables."""
        linker = self._linker()
        t_show = TraitDef("Show", "a", methods=(MethodSig("show", (), TCon("Str")),))
        mod_ok = ModuleDef(
            "ok",
            traits=(t_show,),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(
                BindingDef("app_concrete", App(Lam("x", Var("x")), Lit("Int"))),
                BindingDef(
                    "let_val",
                    Let("a", Lit("Int"), Lam("x", Var("x"))),
                ),
                BindingDef(
                    "rec_val",
                    Record((("id", Lam("x", Var("x"))), ("n", Lit("Int")))),
                ),
                BindingDef(
                    "exp_let_mono",
                    Let("f", App(Lam("x", Var("x")), Lam("y", Var("y"))), App(Var("f"), Lit("Int"))),
                ),
            ),
        )
        linker.apply_workspace_batch(upserts=(mod_ok,))
        self.assertEqual(linker.query_binding_type("ok", "app_concrete"), Scheme((), TCon("Int")))
        self.assertEqual(linker.query_binding_type("ok", "exp_let_mono"), Scheme((), TCon("Int")))

        # Expansive top-level expression retaining free type variable fails value restriction.
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_vr",
                        bindings=(BindingDef("poly_app", App(Lam("x", Var("x")), Lam("y", Var("y")))),),
                    ),
                )
            )

        # Expansive local let cannot be used polymorphically at two distinct types.
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_let",
                        bindings=(
                            BindingDef(
                                "f",
                                Let(
                                    "id",
                                    App(Lam("x", Var("x")), Lam("y", Var("y"))),
                                    Record((("a", App(Var("id"), Lit("Int"))), ("b", App(Var("id"), Lit("Bool"))))),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Expansive binding with ungeneralized residual trait constraint fails.
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_exp_c",
                        traits=(t_show,),
                        bindings=(
                            BindingDef(
                                "c",
                                App(
                                    Lam("_", Lit("Int")),
                                    Lam("z", TraitMethodCall("Show", "show", Var("z"))),
                                ),
                            ),
                        ),
                    ),
                )
            )

    def test_scc_ambiguity_detection(self) -> None:
        """Verify generalizing a binding or local let with an unconstrained constraint variable fails."""
        linker = self._linker()
        t_default = TraitDef("Def", "a", methods=(MethodSig("empty", (), TCon("Int")),))
        mod_ambig = ModuleDef(
            "amb1",
            traits=(t_default,),
            bindings=(
                BindingDef(
                    "bad",
                    Lam("y", App(Lam("_", Var("y")), Lam("x", TraitMethodCall("Def", "empty", Var("x"))))),
                ),
            ),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.apply_workspace_batch(upserts=(mod_ambig,))

        mod_let_ambig = ModuleDef(
            "amb2",
            traits=(t_default,),
            bindings=(
                BindingDef(
                    "bad",
                    Let(
                        "g",
                        Lam(
                            "y",
                            App(
                                Lam("_", Var("y")),
                                Lam("x", TraitMethodCall("Def", "empty", Var("x"))),
                            ),
                        ),
                        App(Var("g"), Lit("Int")),
                    ),
                ),
            ),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.apply_workspace_batch(upserts=(mod_let_ambig,))

    def test_traits_projections_subsumption_and_coherence(self) -> None:  # [slug:type_link_impl.inv.coherence]
        """Verify trait method dispatch, TProj reduction, cyclic TProj, supertrait subsumption, and let floating."""
        linker = self._linker()
        t_eq = TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),))
        t_ord = TraitDef(
            "Ord",
            "a",
            supertraits=("Eq",),
            methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),),
        )
        t_iter = TraitDef(
            "Iter",
            "a",
            assoc_types=("Item",),
            methods=(MethodSig("next", (), TProj(TVar("a"), "Iter", "Item")),),
        )
        t_cyc = TraitDef(
            "Cyc",
            "a",
            assoc_types=("SelfItem",),
            methods=(MethodSig("val", (), TProj(TVar("a"), "Cyc", "SelfItem")),),
        )
        mod_base = ModuleDef(
            "base",
            type_decls=("Pair", "Wrap", "RecWrap"),
            traits=(t_eq, t_ord, t_iter, t_cyc),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Ord", TCon("Int")),
                TraitImpl("Eq", TCon("Box", (TVar("x"),)), bounds=(TraitConstraint("Eq", TVar("x")),)),
                TraitImpl(
                    "Ord",
                    TCon("Box", (TVar("x"),)),
                    bounds=(TraitConstraint("Ord", TVar("x")),),
                ),
                TraitImpl(
                    "Iter",
                    TCon("Pair", (TVar("x"), TVar("x"))),
                    assoc_bindings=(("Item", TVar("x")),),
                ),
                TraitImpl(
                    "Iter",
                    TRecord((("v", TVar("x")),)),
                    assoc_bindings=(("Item", TVar("x")),),
                ),
                TraitImpl(
                    "Iter",
                    TFun(TVar("x"), TVar("y")),
                    assoc_bindings=(("Item", TVar("y")),),
                ),
                TraitImpl(
                    "Cyc",
                    TCon("Wrap"),
                    assoc_bindings=(("SelfItem", TProj(TCon("Wrap"), "Cyc", "SelfItem")),),
                ),
                TraitImpl(
                    "Cyc",
                    TCon("RecWrap"),
                    assoc_bindings=(("SelfItem", TProj(TCon("RecWrap"), "Cyc", "Missing")),),
                ),
            ),
        )
        mod_use = ModuleDef(
            "use",
            imports=("base",),
            bindings=(
                BindingDef(
                    "subsumed",
                    Lam(
                        "x",
                        Record(
                            (
                                ("a", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),))),
                                ("b", TraitMethodCall("Ord", "cmp", Var("x"), (Var("x"),))),
                            )
                        ),
                    ),
                ),
                BindingDef(
                    "poly_proj",
                    Lam("xs", TraitMethodCall("Iter", "next", Var("xs"))),
                ),
                BindingDef(
                    "record_proj",
                    Lam(
                        "w",
                        App(
                            Lam(
                                "item",
                                App(
                                    Lam("_", Var("item")),
                                    TraitMethodCall("Iter", "next", Record((("v", Lit("Int")),))),
                                ),
                            ),
                            TraitMethodCall("Iter", "next", Record((("v", Lit("Int")),))),
                        ),
                    ),
                ),
                BindingDef(
                    "fun_proj",
                    TraitMethodCall("Iter", "next", Lam("z", Lit("Bool"))),
                ),
                BindingDef(
                    "cyc_proj",
                    Lam(
                        "w",
                        App(
                            Lam("_", TraitMethodCall("Cyc", "val", Var("w"))),
                            TraitMethodCall("Cyc", "val", Var("w")),
                        ),
                    ),
                ),
                BindingDef(
                    "let_float",
                    Lam(
                        "x",
                        Let(
                            "f",
                            Lam("y", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),))),
                            App(Var("f"), Lit("Int")),
                        ),
                    ),
                ),
            ),
        )
        linker.apply_workspace_batch(upserts=(mod_base, mod_use))

        sub_scheme = linker.query_binding_type("use", "subsumed")
        self.assertEqual(sub_scheme.constraints, (TraitConstraint("Ord", TVar("t0")),))
        self.assertEqual(linker.query_binding_type("use", "fun_proj"), Scheme((), TCon("Bool")))
        self.assertEqual(
            linker.query_binding_type("use", "let_float"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Bool")), (TraitConstraint("Eq", TVar("t0")),)),
        )

    def test_tproj_unification_and_pattern_match_variants(self) -> None:
        """Verify TProj structural unification and non-linear/TProj pattern matching."""
        linker = self._linker()
        t_iter = TraitDef(
            "Iter",
            "a",
            assoc_types=("Item",),
            methods=(MethodSig("next", (), TProj(TVar("a"), "Iter", "Item")),),
        )
        t_other = TraitDef(
            "Other",
            "a",
            assoc_types=("Val",),
            methods=(MethodSig("get", (), TProj(TVar("a"), "Other", "Val")),),
        )
        t_pair_use = TraitDef(
            "UseProj",
            "a",
            methods=(
                MethodSig("take_proj", (TProj(TVar("a"), "Iter", "Item"),), TCon("Int")),
                MethodSig("take_other", (TProj(TVar("a"), "Other", "Val"),), TCon("Int")),
                MethodSig("take_rec", (TRecord((("a", TCon("Int")), ("b", TCon("Bool")))),), TCon("Int")),
                MethodSig("mk_box", (TVar("a"),), TCon("Box", (TVar("a"),))),
                MethodSig("mk_pair_same", (), TCon("Pair", (TCon("Int"), TCon("Int")))),
                MethodSig("mk_pair_diff", (), TCon("Pair", (TCon("Int"), TCon("Bool")))),
                MethodSig("mk_wrap", (), TCon("Wrap")),
            ),
        )
        t_show = TraitDef("Show", "a", methods=(MethodSig("show", (), TCon("Str")),))
        t_cyc = TraitDef(
            "Cyc",
            "a",
            assoc_types=("SelfItem",),
            methods=(MethodSig("val", (), TProj(TVar("a"), "Cyc", "SelfItem")),),
        )
        mod = ModuleDef(
            "m",
            type_decls=("Pair", "Tag", "Wrap"),
            traits=(t_iter, t_other, t_pair_use, t_show, t_cyc),
            impls=(
                TraitImpl("UseProj", TVar("x")),
                TraitImpl("Show", TCon("Int")),
                TraitImpl("Other", TVar("x")),
                TraitImpl(
                    "Iter",
                    TProj(TVar("x"), "Other", "Val"),
                    assoc_bindings=(("Item", TCon("Int")),),
                ),
                TraitImpl(
                    "Iter",
                    TCon("Pair", (TVar("x"), TVar("x"))),
                    assoc_bindings=(("Item", TVar("x")),),
                ),
                TraitImpl(
                    "Iter",
                    TRecord((("v", TVar("x")),)),
                    assoc_bindings=(("Item", TVar("x")),),
                ),
                TraitImpl(
                    "Cyc",
                    TCon("Wrap"),
                    assoc_bindings=(("SelfItem", TProj(TCon("Wrap"), "Cyc", "SelfItem")),),
                ),
            ),
            bindings=(
                BindingDef(
                    "match_proj",
                    Lam(
                        "x",
                        Lam(
                            "y",
                            TraitMethodCall(
                                "UseProj",
                                "take_proj",
                                Var("x"),
                                (TraitMethodCall("Iter", "next", Var("y")),),
                            ),
                        ),
                    ),
                ),
                BindingDef(
                    "poly_box",
                    Lam("x", TraitMethodCall("UseProj", "mk_box", Var("x"), (Var("x"),))),
                ),
                BindingDef(
                    "rec_match",
                    Lam(
                        "v",
                        TraitMethodCall(
                            "UseProj",
                            "take_rec",
                            Lit("Int"),
                            (Record((("b", Lit("Bool")), ("a", Var("v")))),),
                        ),
                    ),
                ),
                BindingDef(
                    "pair_same_ok",
                    TraitMethodCall(
                        "Iter",
                        "next",
                        TraitMethodCall("UseProj", "mk_pair_same", Lit("Int")),
                    ),
                ),
                BindingDef(
                    "tproj_subj_ok",
                    TraitMethodCall(
                        "Iter",
                        "next",
                        TraitMethodCall("Other", "get", Lit("Int")),
                    ),
                ),
                BindingDef(
                    "cyc_concrete",
                    Lam(
                        "f",
                        App(
                            Var("f"),
                            TraitMethodCall("Cyc", "val", TraitMethodCall("UseProj", "mk_wrap", Lit("Int"))),
                        ),
                    ),
                ),
                BindingDef(
                    "let_poly_constrained",
                    Let(
                        "sh",
                        Lam("x", TraitMethodCall("Show", "show", Var("x"))),
                        App(Var("sh"), Lit("Int")),
                    ),
                ),
                BindingDef(
                    "let_outer_field",
                    App(
                        Lam(
                            "r",
                            Let(
                                "getter",
                                Lam("_", FieldAccess(Var("r"), "x")),
                                App(Var("getter"), Lit("Int")),
                            ),
                        ),
                        Record((("x", Lit("Int")),)),
                    ),
                ),
            ),
        )
        linker.apply_workspace_batch(upserts=(mod,))
        self.assertEqual(
            linker.query_binding_type("m", "match_proj").body,
            TFun(TVar("t0"), TFun(TVar("t0"), TCon("Int"))),
        )
        self.assertEqual(
            linker.query_binding_type("m", "poly_box"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Box", (TVar("t0"),)))),
        )
        self.assertEqual(
            linker.query_binding_type("m", "rec_match"),
            Scheme((), TFun(TCon("Int"), TCon("Int"))),
        )
        self.assertEqual(linker.query_binding_type("m", "pair_same_ok"), Scheme((), TCon("Int")))
        self.assertEqual(linker.query_binding_type("m", "tproj_subj_ok"), Scheme((), TCon("Int")))
        self.assertEqual(linker.query_binding_type("m", "let_poly_constrained"), Scheme((), TCon("Str")))
        self.assertEqual(linker.query_binding_type("m", "let_outer_field"), Scheme((), TCon("Int")))

        # Non-linear pattern match mismatch: Pair(Int, Bool) fails Pair(x, x)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "m_nl_fail",
                        imports=("m",),
                        bindings=(
                            BindingDef(
                                "bad",
                                TraitMethodCall(
                                    "Iter",
                                    "next",
                                    TraitMethodCall("UseProj", "mk_pair_diff", Lit("Int")),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Record pattern match mismatch against TRecord((("v", TVar("x")),))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "m_rec_fail",
                        imports=("m",),
                        bindings=(
                            BindingDef(
                                "bad",
                                TraitMethodCall("Iter", "next", Record((("other", Lit("Int")),))),
                            ),
                        ),
                    ),
                )
            )

        # TProj pattern match mismatch (Iter.Item vs Other.Val)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "m_tproj_fail",
                        traits=(t_iter, t_other),
                        impls=(
                            TraitImpl("Other", TVar("x")),
                            TraitImpl("Iter", TProj(TVar("x"), "Other", "OtherAssoc")),
                        ),
                        bindings=(
                            BindingDef(
                                "bad",
                                TraitMethodCall(
                                    "Iter",
                                    "next",
                                    TraitMethodCall("Other", "get", Lit("Int")),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Mismatched projection trait/assoc fails unification
        bad_proj = ModuleDef(
            "m_bad",
            traits=(t_iter, t_other, t_pair_use),
            impls=(TraitImpl("UseProj", TVar("x")),),
            bindings=(
                BindingDef(
                    "bad",
                    Lam(
                        "x",
                        TraitMethodCall(
                            "UseProj",
                            "take_other",
                            Var("x"),
                            (TraitMethodCall("Iter", "next", Var("x")),),
                        ),
                    ),
                ),
            ),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(upserts=(bad_proj,))

    def test_orphan_overlap_and_supertrait_errors(self) -> None:
        """Verify orphan rule, overlap, duplicate members, supertrait cycle, and entailment errors."""
        linker = self._linker()
        t_eq = TraitDef("Eq", "a")
        t_ord = TraitDef("Ord", "a", supertraits=("Eq",))
        linker.register_module(
            ModuleDef(
                "traits",
                type_decls=("Foreign",),
                traits=(t_eq, t_ord),
                impls=(
                    TraitImpl("Eq", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                ),
            )
        )
        linker.check_workspace()

        bad_cases: list[ModuleDef] = [
            # Orphan: neither trait nor TCon head is local
            ModuleDef("o1", imports=("traits",), impls=(TraitImpl("Eq", TCon("Int")),)),
            # Orphan: head is not a TCon
            ModuleDef("o2", imports=("traits",), impls=(TraitImpl("Eq", TFun(TCon("Int"), TCon("Int"))),)),
            # Duplicate trait in same module
            ModuleDef("o3", traits=(t_eq, t_eq)),
            # Conflicting trait with direct import
            ModuleDef("o4", imports=("traits",), traits=(t_eq,)),
            # Duplicate method in trait
            ModuleDef(
                "o5",
                traits=(
                    TraitDef(
                        "DupM",
                        "a",
                        methods=(MethodSig("m", (), TCon("Int")), MethodSig("m", (), TCon("Bool"))),
                    ),
                ),
            ),
            # Duplicate assoc_type in trait
            ModuleDef("o6", traits=(TraitDef("DupA", "a", assoc_types=("Item", "Item")),)),
            # Unknown supertrait
            ModuleDef("o7", traits=(TraitDef("BadSup", "a", supertraits=("Missing",)),)),
            # Supertrait cycle
            ModuleDef(
                "o8",
                traits=(
                    TraitDef("C1", "a", supertraits=("C2",)),
                    TraitDef("C2", "a", supertraits=("C1",)),
                ),
            ),
            # Duplicate assoc_binding in impl
            ModuleDef(
                "o9",
                traits=(TraitDef("Iter", "a", assoc_types=("Item",)),),
                impls=(
                    TraitImpl(
                        "Iter",
                        TCon("Int"),
                        assoc_bindings=(("Item", TCon("Int")), ("Item", TCon("Bool"))),
                    ),
                ),
            ),
            # Unknown bound trait in impl
            ModuleDef(
                "o10",
                traits=(t_eq,),
                impls=(TraitImpl("Eq", TCon("Int"), bounds=(TraitConstraint("Missing", TCon("Int")),)),),
            ),
            # Missing supertrait impl
            ModuleDef(
                "o11",
                imports=("traits",),
                type_decls=("Local",),
                impls=(TraitImpl("Ord", TCon("Local")),),
            ),
            # Supertrait impl bounds not entailed
            ModuleDef(
                "o12",
                imports=("traits",),
                type_decls=("Local",),
                impls=(
                    TraitImpl("Eq", TCon("Local")),
                    TraitImpl("Ord", TCon("Box", (TCon("Local"),))),
                ),
            ),
            # Overlap within same module
            ModuleDef(
                "o13",
                traits=(t_eq,),
                impls=(
                    TraitImpl("Eq", TCon("Box", (TVar("a"),))),
                    TraitImpl("Eq", TCon("Box", (TCon("Int"),))),
                ),
            ),
        ]
        for mod in bad_cases:
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
                linker.apply_workspace_batch(upserts=(mod,))

        # Diamond overlap across two independent branches
        linker.register_module(
            ModuleDef("b1", imports=("traits",), type_decls=("B1",), impls=(TraitImpl("Eq", TCon("Box", (TCon("B1"),))),))
        )
        linker.register_module(
            ModuleDef("b2", imports=("traits",), type_decls=("B2",), impls=(TraitImpl("Eq", TCon("Box", (TVar("a"),))),))
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(upserts=(ModuleDef("diamond_bad", imports=("b1", "b2")),))

    def test_coherence_errors_on_method_call_and_residual_constraints(self) -> None:
        """Verify TraitMethodCall errors and failing non-TVar context reduction raise TypeCheckError."""
        linker = self._linker()
        t_show = TraitDef("Show", "a", methods=(MethodSig("show", (TVar("b"),), TCon("Str")),))
        linker.register_module(ModuleDef("t_mod", traits=(t_show,)))
        linker.register_module(ModuleDef("mid", imports=("t_mod",)))
        linker.check_workspace()

        cases = [
            # Unknown trait
            ModuleDef("c1", bindings=(BindingDef("x", TraitMethodCall("Nope", "show", Lit("Int"))),)),
            # Transitive-only trait is NOT directly visible
            ModuleDef(
                "c2",
                imports=("mid",),
                bindings=(BindingDef("x", TraitMethodCall("Show", "show", Lit("Int"), (Lit("Int"),))),),
            ),
            # Unknown method
            ModuleDef(
                "c3",
                imports=("t_mod",),
                bindings=(BindingDef("x", TraitMethodCall("Show", "missing", Lit("Int"))),),
            ),
            # Arity mismatch
            ModuleDef(
                "c4",
                imports=("t_mod",),
                bindings=(BindingDef("x", TraitMethodCall("Show", "show", Lit("Int"))),),
            ),
            # Non-TVar constraint target failing to match any TraitImpl
            ModuleDef(
                "c5",
                imports=("t_mod",),
                bindings=(BindingDef("x", TraitMethodCall("Show", "show", Lit("Int"), (Lit("Bool"),))),),
            ),
        ]
        for mod in cases:
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
                linker.apply_workspace_batch(upserts=(mod,))

    def test_recursive_bound_discharge_depth_limit_and_cycles(self) -> None:
        """Verify recursive concrete constraint discharge succeeds up to depth 32 and rejects > 32 or cycles."""
        linker = self._linker()
        t_rec = TraitDef("Deep", "a", methods=(MethodSig("ping", (), TCon("Int")),))

        # Helper to construct an expression of type Box^N(Int)
        t_mk = TraitDef(
            "Wrap",
            "a",
            methods=(MethodSig("mk", (), TCon("Box", (TVar("a"),))),),
        )

        def make_boxed_expr(depth: int):
            expr = Lit("Int")
            for _ in range(depth):
                expr = TraitMethodCall("Wrap", "mk", expr)
            return expr

        mod_32 = ModuleDef(
            "d32",
            traits=(t_rec, t_mk),
            impls=(
                TraitImpl("Wrap", TVar("x")),
                TraitImpl("Deep", TCon("Int")),
                TraitImpl("Deep", TCon("Box", (TVar("x"),)), bounds=(TraitConstraint("Deep", TVar("x")),)),
            ),
            bindings=(
                BindingDef("ok32", TraitMethodCall("Deep", "ping", make_boxed_expr(32))),
            ),
        )
        linker.apply_workspace_batch(upserts=(mod_32,))
        self.assertEqual(linker.query_binding_type("d32", "ok32"), Scheme((), TCon("Int")))

        mod_33 = ModuleDef(
            "d33",
            traits=(t_rec, t_mk),
            impls=(
                TraitImpl("Wrap", TVar("x")),
                TraitImpl("Deep", TCon("Int")),
                TraitImpl("Deep", TCon("Box", (TVar("x"),)), bounds=(TraitConstraint("Deep", TVar("x")),)),
            ),
            bindings=(
                BindingDef("fail33", TraitMethodCall("Deep", "ping", make_boxed_expr(33))),
            ),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            linker.apply_workspace_batch(upserts=(mod_33,))

        # Cyclic bound discharge
        mod_cyc = ModuleDef(
            "d_cyc",
            traits=(t_rec,),
            impls=(
                TraitImpl("Deep", TCon("Int"), bounds=(TraitConstraint("Deep", TCon("Int")),)),
            ),
            bindings=(
                BindingDef("loop", TraitMethodCall("Deep", "ping", Lit("Int"))),
            ),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            linker.apply_workspace_batch(upserts=(mod_cyc,))

    def test_query_binding_type_errors(self) -> None:
        """Verify query_binding_type raises contracted errors for unknown, unchecked, or missing bindings."""
        linker = self._linker()
        linker.register_module(ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),)))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.query.unknown_module]
            linker.query_binding_type("missing", "x")

        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            linker.query_binding_type("a", "x")

        linker.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            linker.query_binding_type("a", "nonexistent")

    def test_resolve_trait_impl_ok_and_errors(self) -> None:
        """Verify resolve_trait_impl resolves across transitive imports and rejects missing or ambiguous matches."""
        linker = self._linker()
        t_show = TraitDef("Show", "a")
        impl_int = TraitImpl("Show", TCon("Int"))
        impl_box = TraitImpl("Show", TCon("Box", (TVar("x"),)))
        linker.register_module(ModuleDef("a", traits=(t_show,), impls=(impl_int,)))
        linker.register_module(ModuleDef("b", imports=("a",), type_decls=("B",), impls=(impl_box,)))
        linker.register_module(ModuleDef("c", imports=("a", "b")))
        linker.register_module(ModuleDef("d_trans", imports=("b",)))

        resolved = linker.resolve_trait_impl("c", "Show", TCon("Box", (TCon("Str"),)))  # [slug:type_link.resolve.ok]
        self.assertEqual(resolved, impl_box)

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.resolve.unknown_module]
            linker.resolve_trait_impl("missing", "Show", TCon("Int"))

        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("d_trans", "Show", TCon("Int"))

        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("c", "Show", TCon("Bool"))

        # Ambiguous resolution matching multiple impls (Int and Box(x) both unify with TVar("z"))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("c", "Show", TVar("z"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:58:35Z
# LAST_CHANGED: 2026-11-22T18:58:35Z
# CHANGES:
# - [2026-11-22T18:58:35Z] [kind:behavior] [Lines: NEW] Delta: Updated +24 (TypeLinkerImplTest._linker, TypeLinkerImplTest.test_register_module_ok_and_duplicate_imports, TypeLinkerImplTest.test_register_module_preconditions, TypeLinkerImplTest.test_update_module_
# COVERAGE_AUDIT: 2026-11-22T18:58:35Z
# QA_AUDIT: 2026-11-22T18:58:35Z
# TEST_REQ_AUDIT: 2026-11-22T18:58:35Z
# --- END AUTOFAB METADATA ---

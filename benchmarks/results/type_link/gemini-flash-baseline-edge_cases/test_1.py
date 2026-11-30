"""Unit tests for incremental Hindley-Milner type checking and trait linking."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from type_link.lib import type_link_impl
from type_link.lib.type_link import (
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


def _wrap_call(depth: int, inner: Expr) -> Expr:
    cur = inner
    for _ in range(depth):
        cur = App(Var("mk_wrap"), cur)
    return cur


class TypeLinkerImplTest(LifecycleTestCase):
    """Contract verification suite for TypeLinkerImpl."""

    target = type_link_impl.TypeLinkerImpl

    def _sut(self) -> TypeLinker:
        return self.sut

    def test_register_initial_state_and_duplicate_imports(self) -> None:
        """Verify registration records unchecked state with zero rechecks and allows duplicate imports."""
        linker = self._sut()
        base = ModuleDef(module_id="base", bindings=(BindingDef("k", Lit("Int")),))
        app = ModuleDef(
            module_id="app",
            imports=("base", "base"),
            bindings=(BindingDef("use_k", Var("k")),),
        )
        linker.register_module(base)
        linker.register_module(app)

        self.assertEqual(set(linker.module_ids()), {"base", "app"})  # [slug:type_link.register.ok]
        self.assertEqual(linker.get_module("app"), app)  # [slug:type_link.register.ok]
        self.assertFalse(linker.is_module_checked("base"))  # [slug:type_link_impl.register.init_state]
        self.assertFalse(linker.is_module_checked("app"))  # [slug:type_link_impl.register.init_state]
        self.assertEqual(linker.recheck_count("base"), 0)  # [slug:type_link_impl.register.init_state]
        self.assertEqual(linker.recheck_count("unregistered"), 0)
        self.assertFalse(linker.is_module_checked("unregistered"))

        report = linker.check_workspace()
        self.assertEqual(report, WorkspaceReport(("base", "app"), (), 2))  # [slug:type_link.check.ok]
        self.assertTrue(linker.is_module_checked("app"))
        self.assertEqual(linker.recheck_count("app"), 1)

    def test_register_precondition_errors(self) -> None:
        """Verify duplicate module, self-cycle, and missing import errors on registration."""
        linker = self._sut()
        base = ModuleDef(module_id="base")
        linker.register_module(base)

        with self.assertRaises(DuplicateModuleError):  # [slug:type_link.register.duplicate]
            linker.register_module(ModuleDef(module_id="base"))

        with self.assertRaises(ModuleDependencyCycleError) as self_cyc:  # [slug:type_link.register.self_cycle]
            linker.register_module(ModuleDef(module_id="self_mod", imports=("self_mod",)))
        self.assertIn("self_mod", self_cyc.exception.cycle)

        with self.assertRaises(MissingImportError):  # [slug:type_link.register.missing_import]
            linker.register_module(ModuleDef(module_id="bad", imports=("nope",)))

    def test_update_module_invalidates_dependents_and_preserves_on_error(self) -> None:
        """Verify update invalidates transitive dependents and rolls back on import/cycle errors."""
        linker = self._sut()
        m_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        m_b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        m_c = ModuleDef(module_id="c", imports=("b",), bindings=(BindingDef("z", Var("y")),))
        linker.register_module(m_a)
        linker.register_module(m_b)
        linker.register_module(m_c)
        linker.check_workspace()

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.update.unknown]
            linker.update_module(ModuleDef(module_id="ghost"))

        with self.assertRaises(MissingImportError):  # [slug:type_link.update.missing_import]
            linker.update_module(ModuleDef(module_id="a", imports=("missing",)))
        self.assertTrue(linker.is_module_checked("a"))  # [slug:type_link_impl.update.preserve_on_error]
        self.assertEqual(linker.get_module("a"), m_a)  # [slug:type_link_impl.update.preserve_on_error]

        with self.assertRaises(ModuleDependencyCycleError) as cyc_ctx:  # [slug:type_link.update.cycle_rollback] [slug:type_link_impl.inv.acyclic_dag]
            linker.update_module(ModuleDef(module_id="a", imports=("c",)))
        self.assertGreaterEqual(len(cyc_ctx.exception.cycle), 3)
        self.assertTrue(linker.is_module_checked("a"))  # [slug:type_link_impl.update.preserve_on_error]
        self.assertTrue(linker.is_module_checked("b"))  # [slug:type_link_impl.update.preserve_on_error]
        self.assertEqual(linker.get_module("a"), m_a)  # [slug:type_link_impl.update.preserve_on_error]

        m_a2 = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Bool")),))
        linker.update_module(m_a2)
        self.assertEqual(linker.get_module("a"), m_a2)  # [slug:type_link.update.ok]
        self.assertFalse(linker.is_module_checked("a"))  # [slug:type_link.update.ok]
        self.assertFalse(linker.is_module_checked("b"))  # [slug:type_link.update.ok]
        self.assertFalse(linker.is_module_checked("c"))  # [slug:type_link.update.ok]

    def test_remove_module_success_and_errors(self) -> None:
        """Verify module removal checks existence and reverse dependencies."""
        linker = self._sut()
        linker.register_module(ModuleDef(module_id="a"))
        linker.register_module(ModuleDef(module_id="b", imports=("a",)))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.remove.unknown]
            linker.remove_module("missing")

        with self.assertRaises(MissingImportError):  # [slug:type_link.remove.imported]
            linker.remove_module("a")

        linker.remove_module("b")
        linker.remove_module("a")
        self.assertEqual(set(linker.module_ids()), set())  # [slug:type_link.remove.ok]

    def test_batch_commit_empty_and_reset_reupsert(self) -> None:
        """Verify atomic batch commits, empty batch skips, and remove+upsert resets."""
        linker = self._sut()
        m_a = ModuleDef(module_id="a", bindings=(BindingDef("id", Lam("x", Var("x"))),))
        m_b = ModuleDef(
            module_id="b",
            imports=("a",),
            bindings=(BindingDef("val", App(Var("id"), Lit("Int"))),),
        )
        m_c = ModuleDef(module_id="c", bindings=(BindingDef("c_val", Lit("Str")),))
        report1 = linker.apply_workspace_batch([m_a, m_b, m_c])
        self.assertEqual(report1, WorkspaceReport(("a", "b", "c"), (), 3))  # [slug:type_link.batch.commit_ok]

        empty_report = linker.apply_workspace_batch((), ())
        self.assertEqual(empty_report, WorkspaceReport((), ("a", "b", "c"), 3))  # [slug:type_link.batch.commit_ok]

        reset_report = linker.apply_workspace_batch(upserts=[m_a], removals=["a"])
        self.assertEqual(reset_report.checked_modules, ("a", "b"))  # [slug:type_link.batch.commit_ok]
        self.assertEqual(reset_report.skipped_modules, ("c",))  # [slug:type_link.batch.commit_ok]
        self.assertEqual(linker.recheck_count("a"), 1)  # [slug:type_link.batch.commit_ok]
        self.assertEqual(linker.recheck_count("b"), 2)  # [slug:type_link.batch.commit_ok]

        # Removing 'c' and dropping any dependency in one batch succeeds.
        drop_report = linker.apply_workspace_batch(upserts=[], removals=["c"])
        self.assertEqual(drop_report, WorkspaceReport((), ("a", "b"), 2))

    def test_batch_atomicity_on_all_errors(self) -> None:
        """Verify failed batches leave modules, snapshots, and recheck counts untouched."""
        linker = self._sut()
        m_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        m_b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        linker.apply_workspace_batch([m_a, m_b])

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.batch.removal_error]
            linker.apply_workspace_batch(upserts=[], removals=["missing"])

        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.removal_error]
            linker.apply_workspace_batch(upserts=[], removals=["a"])

        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.missing_import]
            linker.apply_workspace_batch(
                upserts=[ModuleDef(module_id="c", imports=("unknown",))]
            )

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.batch.cycle]
            linker.apply_workspace_batch(
                upserts=[ModuleDef(module_id="a", imports=("b",))]
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.coherence_error]
            linker.apply_workspace_batch(
                upserts=[
                    ModuleDef(
                        module_id="c",
                        impls=(TraitImpl("UnknownTrait", TCon("Int")),),
                    )
                ]
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.type_error]
            linker.apply_workspace_batch(
                upserts=[
                    ModuleDef(
                        module_id="c",
                        bindings=(BindingDef("bad", App(Lit("Int"), Lit("Bool"))),),
                    )
                ]
            )

        self.assertEqual(set(linker.module_ids()), {"a", "b"})  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertEqual(linker.recheck_count("a"), 1)  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertEqual(linker.recheck_count("b"), 1)  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int"), ()))  # [slug:type_link_impl.batch.staged_atomicity]

    def test_hm_inference_polymorphism_records_and_imports(self) -> None:
        """Verify HM inference, let-polymorphism, records, field access, and alpha-normalization."""
        linker = self._sut()
        m1 = ModuleDef(
            module_id="m1",
            bindings=(BindingDef("shared", Lit("Int")), BindingDef("id1", Lam("x", Var("x")))),
        )
        m2 = ModuleDef(
            module_id="m2",
            bindings=(BindingDef("shared", Lit("Bool")),),
        )
        m3 = ModuleDef(
            module_id="m3",
            imports=("m1", "m2"),
            bindings=(
                BindingDef("first_wins", Var("shared")),
                BindingDef("qualified_m2", Var("m2.shared")),
                BindingDef(
                    "shadowed_local",
                    Let("shared", Lit("Str"), Var("shared")),
                ),
                BindingDef(
                    "poly_let",
                    Let(
                        "f",
                        Lam("x", Var("x")),
                        Record(
                            (
                                ("z_bool", App(Var("f"), Lit("Bool"))),
                                ("a_int", App(Var("f"), Lit("Int"))),
                            )
                        ),
                    ),
                ),
                BindingDef(
                    "proj_direct",
                    FieldAccess(
                        Record((("b", Lit("Str")), ("a", Lit("Int")))),
                        "a",
                    ),
                ),
                BindingDef(
                    "proj_via_app",
                    App(
                        Lam("r", FieldAccess(Var("r"), "x")),
                        Record((("y", Lit("Bool")), ("x", Lit("Str")))),
                    ),
                ),
                BindingDef(
                    "proj_chained",
                    FieldAccess(
                        FieldAccess(
                            Record((("inner", Record((("v", Lit("Int")),))),)),
                            "inner",
                        ),
                        "v",
                    ),
                ),
                BindingDef(
                    "const_fn",
                    Lam("p", Lam("q", Var("p"))),
                ),
                BindingDef(
                    "nested_expansive_let",
                    Let(
                        "r",
                        App(Var("id1"), Var("id1")),
                        App(Var("r"), Lit("Int")),
                    ),
                ),
            ),
        )
        linker.apply_workspace_batch([m1, m2, m3])

        self.assertEqual(
            linker.query_binding_type("m3", "first_wins"),
            Scheme((), TCon("Int"), ()),
        )  # [slug:type_link.query.ok]
        self.assertEqual(
            linker.query_binding_type("m3", "qualified_m2"),
            Scheme((), TCon("Bool"), ()),
        )  # [slug:type_link.query.ok]
        self.assertEqual(
            linker.query_binding_type("m3", "shadowed_local"),
            Scheme((), TCon("Str"), ()),
        )
        self.assertEqual(
            linker.query_binding_type("m3", "poly_let"),
            Scheme(
                (),
                TRecord((("a_int", TCon("Int")), ("z_bool", TCon("Bool")))),
                (),
            ),
        )  # [slug:type_link.query.ok]
        self.assertEqual(linker.query_binding_type("m3", "proj_direct"), Scheme((), TCon("Int"), ()))
        self.assertEqual(linker.query_binding_type("m3", "proj_via_app"), Scheme((), TCon("Str"), ()))
        self.assertEqual(linker.query_binding_type("m3", "proj_chained"), Scheme((), TCon("Int"), ()))
        self.assertEqual(
            linker.query_binding_type("m3", "const_fn"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TFun(TVar("t1"), TVar("t0"))), ()),
        )  # [slug:type_link.query.ok]
        self.assertEqual(
            linker.query_binding_type("m3", "nested_expansive_let"),
            Scheme((), TCon("Int"), ()),
        )

    def test_query_errors_and_type_errors_with_rollback(self) -> None:
        """Verify query errors, unification/occurs/lookup errors, value restriction, and rollback."""
        linker = self._sut()
        ok_mod = ModuleDef(module_id="ok", bindings=(BindingDef("id", Lam("x", Var("x"))),))
        linker.register_module(ok_mod)

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.query.unknown_module]
            linker.query_binding_type("missing", "id")

        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            linker.query_binding_type("ok", "id")

        linker.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            linker.query_binding_type("ok", "absent")

        rec_a = Record((("a", Lit("Int")),))
        rec_b = Record((("b", Lit("Int")),))
        rec_ab = Record((("a", Lit("Int")), ("b", Lit("Bool"))))
        bad_exprs = [
            BindingDef("unbound", Var("nope")),
            BindingDef("bad_qual", Var("other.x")),
            BindingDef("occurs", Lam("x", App(Var("x"), Var("x")))),
            BindingDef("tfun_vs_tcon", App(Lit("Int"), Lit("Bool"))),
            BindingDef(
                "tcon_vs_tcon",
                App(
                    Lam(
                        "f",
                        Record(
                            (
                                ("a", App(Var("f"), Lit("Int"))),
                                ("b", App(Var("f"), Lit("Bool"))),
                            )
                        ),
                    ),
                    Lam("x", Var("x")),
                ),
            ),
            BindingDef("missing_field", FieldAccess(rec_a, "z")),
            BindingDef("non_rec_field", FieldAccess(Lit("Int"), "a")),
            BindingDef("open_rec_field", Lam("r", FieldAccess(Var("r"), "a"))),
            BindingDef(
                "rec_key_mismatch",
                App(
                    Lam(
                        "f",
                        Record((("x", App(Var("f"), rec_a)), ("y", App(Var("f"), rec_b)))),
                    ),
                    Lam("r", Var("r")),
                ),
            ),
            BindingDef(
                "rec_len_mismatch",
                App(
                    Lam(
                        "f",
                        Record((("x", App(Var("f"), rec_a)), ("y", App(Var("f"), rec_ab)))),
                    ),
                    Lam("r", Var("r")),
                ),
            ),
            BindingDef(
                "expansive_let_conflict",
                Let(
                    "r",
                    App(Var("id"), Var("id")),
                    Record(
                        (
                            ("x", App(Var("r"), Lit("Int"))),
                            ("y", App(Var("r"), Lit("Bool"))),
                        )
                    ),
                ),
            ),
        ]
        for bdef in bad_exprs:
            m_bad = ModuleDef(module_id="bad", imports=("ok",), bindings=(bdef,))
            linker.register_module(m_bad)
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
                linker.check_workspace()
            self.assertTrue(linker.is_module_checked("ok"))  # [slug:type_link_impl.check.rollback_on_error]
            self.assertEqual(linker.recheck_count("ok"), 1)  # [slug:type_link_impl.check.rollback_on_error]
            linker.remove_module("bad")

        # Duplicate record fields in expression
        linker.register_module(
            ModuleDef(module_id="dup", bindings=(BindingDef("d", Record((("a", Lit("Int")), ("a", Lit("Bool"))))),))
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            linker.check_workspace()
        linker.remove_module("dup")

        # Value restriction: expansive top-level expression retaining free type variable
        linker.register_module(
            ModuleDef(
                module_id="vr",
                imports=("ok",),
                bindings=(BindingDef("bad_poly", App(Var("id"), Var("id"))),),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.check_workspace()
        linker.remove_module("vr")

    def test_scc_mutual_recursion_and_ambiguity(self) -> None:
        """Verify dependency-first SCC joint generalization and ambiguity rejection."""
        linker = self._sut()
        m_scc = ModuleDef(
            module_id="scc_mod",
            bindings=(
                BindingDef("top_caller", App(Var("f"), Lit("Int"))),
                BindingDef("f", Lam("x", App(Var("g"), Var("x")))),
                BindingDef("g", Lam("y", Var("y"))),
                BindingDef("self_rec", Lam("x", App(Var("self_rec"), Var("x")))),
            ),
        )
        linker.register_module(m_scc)
        linker.check_workspace()
        self.assertEqual(
            linker.query_binding_type("scc_mod", "f"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0")), ()),
        )  # [slug:type_link.check.ok]
        self.assertEqual(
            linker.query_binding_type("scc_mod", "top_caller"),
            Scheme((), TCon("Int"), ()),
        )

        # Ambiguous trait constraint: Show(t_unused) where t_unused is absent from FTV(body)
        show_trait = TraitDef(
            name="Show",
            type_param="Self",
            methods=(MethodSig("show", (), TCon("Str")),),
        )
        ambig_mod2 = ModuleDef(
            module_id="ambig",
            traits=(
                TraitDef(
                    name="Produce",
                    type_param="Self",
                    methods=(MethodSig("make", (), TVar("a")),),
                ),
                show_trait,
            ),
            impls=(TraitImpl("Produce", TCon("Int")),),
            bindings=(
                BindingDef(
                    "bad_single",
                    Lam(
                        "x",
                        Let(
                            "_s",
                            TraitMethodCall(
                                "Show",
                                "show",
                                TraitMethodCall("Produce", "make", Lit("Int")),
                            ),
                            Var("x"),
                        ),
                    ),
                ),
            ),
        )
        linker.register_module(ambig_mod2)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.check_workspace()
        linker.remove_module("ambig")

        # Ambiguity inside SCC mutual recursion
        ambig_scc = ModuleDef(
            module_id="ambig_scc",
            traits=(
                TraitDef(
                    name="Produce",
                    type_param="Self",
                    methods=(MethodSig("make", (), TVar("a")),),
                ),
                show_trait,
            ),
            impls=(TraitImpl("Produce", TCon("Int")),),
            bindings=(
                BindingDef(
                    "p1",
                    Lam(
                        "x",
                        Let(
                            "_s",
                            TraitMethodCall(
                                "Show",
                                "show",
                                TraitMethodCall("Produce", "make", Lit("Int")),
                            ),
                            App(Var("p2"), Var("x")),
                        ),
                    ),
                ),
                BindingDef("p2", Lam("y", App(Var("p1"), Var("y")))),
            ),
        )
        linker.register_module(ambig_scc)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.check_workspace()
        linker.remove_module("ambig_scc")

    def test_traits_supertraits_projections_and_resolve(self) -> None:
        """Verify trait dispatch, supertrait subsumption, TProj reduction, cyclic projections, and resolve_trait_impl."""
        linker = self._sut()
        eq_trait = TraitDef(
            name="Eq",
            type_param="Self",
            methods=(MethodSig("eq", (TVar("Self"),), TCon("Bool")),),
        )
        ord_trait = TraitDef(
            name="Ord",
            type_param="Self",
            supertraits=("Eq",),
            methods=(MethodSig("lt", (TVar("Self"),), TCon("Bool")),),
        )
        iter_trait = TraitDef(
            name="Iter",
            type_param="Self",
            assoc_types=("Item",),
            methods=(
                MethodSig("next", (), TProj(TVar("Self"), "Iter", "Item")),
                MethodSig("take_item", (TProj(TVar("Self"), "Iter", "Item"),), TCon("Bool")),
            ),
        )
        cyc_proj_trait = TraitDef(
            name="CycProj",
            type_param="Self",
            assoc_types=("Out",),
            methods=(MethodSig("val", (), TProj(TVar("Self"), "CycProj", "Out")),),
        )
        box_mk_trait = TraitDef(
            name="BoxMk",
            type_param="Self",
            methods=(MethodSig("wrap", (), TCon("Box", (TVar("Self"),))),),
        )
        m_traits = ModuleDef(
            module_id="traits",
            type_decls=("Box",),
            traits=(eq_trait, ord_trait, iter_trait, cyc_proj_trait, box_mk_trait),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Ord", TCon("Int")),
                TraitImpl("BoxMk", TVar("a")),
                TraitImpl(
                    "Eq",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Eq", TVar("a")),),
                ),
                TraitImpl(
                    "Ord",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Ord", TVar("a")),),
                ),
                TraitImpl(
                    "Iter",
                    TCon("Box", (TVar("a"),)),
                    assoc_bindings=(("Item", TVar("a")),),
                ),
                TraitImpl(
                    "CycProj",
                    TCon("Int"),
                    assoc_bindings=(("Out", TProj(TCon("Int"), "CycProj", "Out")),),
                ),
            ),
        )
        m_use = ModuleDef(
            module_id="use_traits",
            imports=("traits",),
            bindings=(
                BindingDef(
                    "subsumed",
                    Lam(
                        "x",
                        Let(
                            "_e",
                            TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)),
                            TraitMethodCall("Ord", "lt", Var("x"), (Var("x"),)),
                        ),
                    ),
                ),
                BindingDef(
                    "proj_roundtrip",
                    Lam(
                        "b",
                        TraitMethodCall(
                            "Iter",
                            "take_item",
                            Var("b"),
                            (TraitMethodCall("Iter", "next", Var("b")),),
                        ),
                    ),
                ),
                BindingDef(
                    "concrete_box_ord",
                    Let(
                        "b",
                        TraitMethodCall("BoxMk", "wrap", Lit("Int")),
                        Let(
                            "_e",
                            TraitMethodCall("Ord", "lt", Var("b"), (Var("b"),)),
                            TraitMethodCall(
                                "Iter",
                                "take_item",
                                Var("b"),
                                (Lit("Int"),),
                            ),
                        ),
                    ),
                ),
                BindingDef(
                    "cyc_proj_ok",
                    Lam(
                        "z",
                        App(
                            Lam("w", TraitMethodCall("CycProj", "val", Lit("Int"))),
                            Var("z"),
                        ),
                    ),
                ),
            ),
        )
        linker.apply_workspace_batch([m_traits, m_use])

        # Supertrait subsumption: Ord(t0) subsumes Eq(t0)
        self.assertEqual(
            linker.query_binding_type("use_traits", "subsumed"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Bool")),
                (TraitConstraint("Ord", TVar("t0")),),
            ),
        )  # [slug:type_link.check.ok] [slug:type_link_impl.inv.coherence]

        # TProj(b, Iter, Item) unifies cleanly with TProj(b, Iter, Item)
        self.assertEqual(
            linker.query_binding_type("use_traits", "proj_roundtrip"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Bool")),
                (TraitConstraint("Iter", TVar("t0")),),
            ),
        )

        # Resolve trait impl across transitive closure
        m_trans = ModuleDef(module_id="trans_m", imports=("use_traits",))
        linker.register_module(m_trans)
        linker.check_workspace()

        resolved_box = linker.resolve_trait_impl(
            "use_traits",
            "Eq",
            TCon("Box", (TCon("Int"),)),
        )
        self.assertEqual(resolved_box.head, TCon("Box", (TVar("a"),)))  # [slug:type_link.resolve.ok]

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.resolve.unknown_module]
            linker.resolve_trait_impl("no_mod", "Eq", TCon("Int"))

        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("trans_m", "Eq", TCon("Int"))

        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("use_traits", "Eq", TCon("Str"))

        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("use_traits", "Eq", TVar("u"))

    def test_coherence_orphan_overlap_supertrait_and_record_errors(self) -> None:
        """Verify all trait coherence, orphan, overlap, supertrait, and record field errors."""
        linker = self._sut()
        base = ModuleDef(
            module_id="base",
            type_decls=("LocalT",),
            traits=(
                TraitDef(
                    name="BaseT",
                    type_param="Self",
                    methods=(MethodSig("m", (), TCon("Int")),),
                    assoc_types=("A",),
                ),
            ),
            impls=(TraitImpl("BaseT", TCon("Int"), assoc_bindings=(("A", TCon("Str")),)),),
        )
        linker.register_module(base)
        linker.check_workspace()

        coherence_bad_modules = [
            # Unknown trait in TraitMethodCall
            ModuleDef(module_id="c1", bindings=(BindingDef("x", TraitMethodCall("NoTrait", "m", Lit("Int"))),)),
            # Unknown method in TraitMethodCall
            ModuleDef(module_id="c2", imports=("base",), bindings=(BindingDef("x", TraitMethodCall("BaseT", "bad_m", Lit("Int"))),)),
            # Non-TVar context reduction failure (TCon("Bool") has no BaseT impl)
            ModuleDef(module_id="c3", imports=("base",), bindings=(BindingDef("x", TraitMethodCall("BaseT", "m", Lit("Bool"))),)),
            # Duplicate trait name locally
            ModuleDef(module_id="c4", traits=(TraitDef("T1", "a"), TraitDef("T1", "b"))),
            # Colliding trait name with direct import
            ModuleDef(module_id="c5", imports=("base",), traits=(TraitDef("BaseT", "a"),)),
            # Duplicate method in trait
            ModuleDef(module_id="c6", traits=(TraitDef("T1", "a", methods=(MethodSig("m", (), TCon("Int")), MethodSig("m", (), TCon("Int")))),)),
            # Duplicate assoc_type in trait
            ModuleDef(module_id="c7", traits=(TraitDef("T1", "a", assoc_types=("X", "X")),)),
            # Unknown supertrait
            ModuleDef(module_id="c8", traits=(TraitDef("T1", "a", supertraits=("Missing",)),)),
            # Supertrait cycle
            ModuleDef(module_id="c9", traits=(TraitDef("T1", "a", supertraits=("T2",)), TraitDef("T2", "a", supertraits=("T1",)))),
            # Duplicate record fields in method sig param / ret
            ModuleDef(module_id="c10", traits=(TraitDef("T1", "a", methods=(MethodSig("m", (TRecord((("f", TCon("Int")), ("f", TCon("Bool")))),), TCon("Int")),)),)),
            # Impl for unknown trait
            ModuleDef(module_id="c11", impls=(TraitImpl("NoT", TCon("Int")),)),
            # Impl with duplicate record fields in head
            ModuleDef(module_id="c12", imports=("base",), impls=(TraitImpl("BaseT", TRecord((("f", TCon("Int")), ("f", TCon("Bool")))), assoc_bindings=(("A", TCon("Int")),)),)),
            # Impl with unknown bound trait
            ModuleDef(module_id="c13", imports=("base",), traits=(TraitDef("Loc", "a"),), impls=(TraitImpl("Loc", TCon("Int"), bounds=(TraitConstraint("NoBound", TCon("Int")),)),)),
            # Impl with duplicate assoc_bindings
            ModuleDef(module_id="c14", traits=(TraitDef("Loc", "a", assoc_types=("A",)),), impls=(TraitImpl("Loc", TCon("Int"), assoc_bindings=(("A", TCon("Int")), ("A", TCon("Str")))),)),
            # Impl with mismatched assoc_bindings
            ModuleDef(module_id="c15", traits=(TraitDef("Loc", "a", assoc_types=("A",)),), impls=(TraitImpl("Loc", TCon("Int"), assoc_bindings=()),)),
            # Orphan violation: foreign trait + foreign TCon
            ModuleDef(module_id="c16", imports=("base",), impls=(TraitImpl("BaseT", TCon("Bool"), assoc_bindings=(("A", TCon("Int")),)),)),
            # Overlapping impl heads
            ModuleDef(module_id="c17", traits=(TraitDef("Loc", "a"),), impls=(TraitImpl("Loc", TCon("Wrap", (TVar("x"),))), TraitImpl("Loc", TCon("Wrap", (TCon("Int"),))))),
            # Missing supertrait impl
            ModuleDef(module_id="c18", imports=("base",), traits=(TraitDef("Sub", "a", supertraits=("BaseT",)),), impls=(TraitImpl("Sub", TCon("Bool")),)),
        ]
        for bad_mod in coherence_bad_modules:
            linker.register_module(bad_mod)
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error] [slug:type_link.check.orphan_overlap_supertrait] [slug:type_link.check.duplicate_record_fields]
                linker.check_workspace()
            linker.remove_module(bad_mod.module_id)

        # Supertrait bound not entailed
        linker.register_module(
            ModuleDef(
                module_id="entail_setup",
                type_decls=("Wrap",),
                traits=(
                    TraitDef("Sup", "a"),
                    TraitDef("Sub", "a", supertraits=("Sup",)),
                ),
                impls=(
                    TraitImpl("Sup", TCon("Wrap", (TVar("a"),)), bounds=(TraitConstraint("Sup", TVar("a")),)),
                    TraitImpl("Sub", TCon("Wrap", (TVar("a"),))),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.check_workspace()
        linker.remove_module("entail_setup")

        # Duplicate record field in TraitImpl.bounds and assoc_bindings
        for bad_imp in (
            TraitImpl("BaseT", TCon("LocalT2"), bounds=(TraitConstraint("BaseT", TRecord((("x", TCon("Int")), ("x", TCon("Str"))))),), assoc_bindings=(("A", TCon("Int")),)),
            TraitImpl("BaseT", TCon("LocalT2"), assoc_bindings=(("A", TRecord((("x", TCon("Int")), ("x", TCon("Str"))))),)),
        ):
            linker.register_module(ModuleDef(module_id="rec_imp", imports=("base",), type_decls=("LocalT2",), impls=(bad_imp,)))
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
                linker.check_workspace()
            linker.remove_module("rec_imp")

        # Trait method arity mismatch -> TypeCheckError
        linker.register_module(
            ModuleDef(
                module_id="arity",
                imports=("base",),
                bindings=(BindingDef("bad_arity", TraitMethodCall("BaseT", "m", Lit("Int"), (Lit("Int"),))),),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.check_workspace()
        linker.remove_module("arity")

    def test_cyclic_and_depth_32_bound_discharge(self) -> None:
        """Verify bound discharge allows up to 32 recursive steps and rejects cycles and depth > 32."""
        linker = self._sut()
        deep_trait = TraitDef(
            name="Deep",
            type_param="Self",
            methods=(MethodSig("check", (), TCon("Int")),),
        )
        wrap_trait = TraitDef(
            name="WrapMk",
            type_param="Self",
            methods=(MethodSig("wrap", (), TCon("Wrap", (TVar("Self"),))),),
        )
        setup = ModuleDef(
            module_id="deep_mod",
            type_decls=("Wrap",),
            traits=(deep_trait, wrap_trait),
            impls=(
                TraitImpl("Deep", TCon("Int")),
                TraitImpl(
                    "Deep",
                    TCon("Wrap", (TVar("a"),)),
                    bounds=(TraitConstraint("Deep", TVar("a")),),
                ),
                TraitImpl("WrapMk", TVar("a")),
            ),
            bindings=(
                BindingDef(
                    "mk_wrap",
                    Lam("x", TraitMethodCall("WrapMk", "wrap", Var("x"))),
                ),
                BindingDef(
                    "ok_32",
                    TraitMethodCall("Deep", "check", _wrap_call(32, Lit("Int"))),
                ),
            ),
        )
        linker.register_module(setup)
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("deep_mod",))  # [slug:type_link.check.ok]

        # Depth 33 exceeds limit
        bad_33 = ModuleDef(
            module_id="too_deep",
            imports=("deep_mod",),
            bindings=(BindingDef("fail_33", TraitMethodCall("Deep", "check", _wrap_call(33, Lit("Int")))),),
        )
        linker.register_module(bad_33)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            linker.check_workspace()
        linker.remove_module("too_deep")

        # Direct cyclic bound discharge
        cyc_mod = ModuleDef(
            module_id="cyc_bound",
            traits=(TraitDef("Loop", "a", methods=(MethodSig("go", (), TCon("Int")),)),),
            impls=(TraitImpl("Loop", TCon("Int"), bounds=(TraitConstraint("Loop", TCon("Int")),)),),
            bindings=(BindingDef("loop_call", TraitMethodCall("Loop", "go", Lit("Int"))),),
        )
        linker.register_module(cyc_mod)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            linker.check_workspace()
        linker.remove_module("cyc_bound")

    def test_early_cutoff_and_trait_or_signature_invalidation(self) -> None:
        """Verify early cutoff skips dependents iff signature digest and trait/impl closures match."""
        linker = self._sut()
        show = TraitDef("Show", "Self", methods=(MethodSig("show", (), TCon("Str")),))
        m_a = ModuleDef(
            module_id="a",
            traits=(show,),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("id", Lam("x", Var("x"))),),
        )
        m_b = ModuleDef(
            module_id="b",
            imports=("a",),
            bindings=(BindingDef("b_fn", Lam("y", App(Var("id"), Var("y")))),),
        )
        m_c = ModuleDef(
            module_id="c",
            imports=("b",),
            bindings=(BindingDef("c_val", App(Var("b_fn"), Lit("Int"))),),
        )
        linker.apply_workspace_batch([m_a, m_b, m_c])

        # Alpha-equivalent body update in 'a' -> 'b' and 'c' skipped via early cutoff
        m_a_alpha = ModuleDef(
            module_id="a",
            traits=(show,),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("id", Let("_tmp", Lit("Int"), Lam("z", Var("z")))),),
        )
        linker.update_module(m_a_alpha)
        r_cutoff = linker.check_workspace()
        self.assertEqual(r_cutoff.checked_modules, ("a",))  # [slug:type_link.check.early_cutoff] [slug:type_link_impl.check.early_cutoff]
        self.assertEqual(r_cutoff.skipped_modules, ("b", "c"))  # [slug:type_link.check.early_cutoff] [slug:type_link_impl.check.early_cutoff]
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.recheck_count("c"), 1)

        # TraitImpl addition in 'a' invalidates early cutoff for 'b' and 'c'
        m_a_impl = ModuleDef(
            module_id="a",
            traits=(show,),
            impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Bool"))),
            bindings=(BindingDef("id", Let("_tmp", Lit("Int"), Lam("z", Var("z")))),),
        )
        linker.update_module(m_a_impl)
        r_impl = linker.check_workspace()
        self.assertEqual(r_impl.checked_modules, ("a", "b", "c"))  # [slug:type_link.check.early_cutoff]
        self.assertEqual(linker.recheck_count("b"), 2)
        self.assertEqual(linker.recheck_count("c"), 2)

        # Signature change in 'a' invalidates 'b' and 'c'
        m_a_sig = ModuleDef(
            module_id="a",
            traits=(show,),
            impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Bool"))),
            bindings=(BindingDef("id", Lam("x", Lit("Int"))),),
        )
        linker.update_module(m_a_sig)
        r_sig = linker.check_workspace()
        self.assertEqual(r_sig.checked_modules, ("a", "b", "c"))  # [slug:type_link.check.early_cutoff]

    def test_advanced_type_shapes_let_constraints_diamond_and_entailment(self) -> None:
        """Verify diamond imports, TFun/TRecord/TProj impls, deferred projection unification, let constraints, and entailment."""
        linker = self._sut()
        # Diamond graph: base <- left, base <- right, top imports left & right
        t_shape = TraitDef(
            name="Shape",
            type_param="Self",
            assoc_types=("Tag",),
            methods=(
                MethodSig(
                    "fn_method",
                    (TFun(TVar("Self"), TRecord((("z", TCon("Int")), ("a", TCon("Bool"))))),),
                    TRecord((("b", TCon("Str")), ("a", TCon("Int")))),
                ),
                MethodSig("shape_tag", (), TCon("Str")),
            ),
        )
        t_tag = TraitDef(
            name="Tag",
            type_param="Self",
            methods=(MethodSig("tag", (), TCon("Str")),),
        )
        t_pair = TraitDef(
            name="SamePair",
            type_param="Self",
            methods=(MethodSig("check", (), TCon("Bool")),),
        )
        t_mk_pair = TraitDef(
            name="MkPair",
            type_param="Self",
            methods=(MethodSig("mk", (TVar("b"),), TCon("Pair", (TVar("Self"), TVar("b")))),),
        )
        t_sup = TraitDef(name="Sup", type_param="Self")
        t_sub = TraitDef(name="Sub", type_param="Self", supertraits=("Sup",))
        t_iter = TraitDef(
            name="Iter2",
            type_param="Self",
            assoc_types=("Item",),
            methods=(
                MethodSig("next", (), TProj(TVar("Self"), "Iter2", "Item")),
                MethodSig("take", (TProj(TVar("Self"), "Iter2", "Item"),), TCon("Bool")),
                MethodSig("wrap", (), TCon("Box", (TVar("Self"),))),
            ),
        )
        m_base = ModuleDef(
            module_id="base",
            type_decls=("Box", "Pair"),
            traits=(t_shape, t_tag, t_pair, t_mk_pair, t_sup, t_sub, t_iter),
            impls=(
                TraitImpl(
                    "Shape",
                    TFun(TVar("a"), TVar("b")),
                    assoc_bindings=(("Tag", TCon("Str")),),
                ),
                TraitImpl(
                    "Shape",
                    TRecord((("y", TVar("b")), ("x", TVar("a")))),
                    assoc_bindings=(("Tag", TCon("Int")),),
                ),
                TraitImpl(
                    "Shape",
                    TProj(TVar("a"), "Iter2", "Item"),
                    assoc_bindings=(("Tag", TCon("Bool")),),
                ),
                TraitImpl(
                    "SamePair",
                    TCon("Pair", (TVar("a"), TVar("a"))),
                ),
                TraitImpl("MkPair", TVar("a")),
                TraitImpl("Sup", TCon("Int")),
                TraitImpl(
                    "Sup",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Sup", TVar("a")),),
                ),
                TraitImpl("Sub", TCon("Box", (TCon("Box", (TCon("Int"),)),))),
                TraitImpl(
                    "Iter2",
                    TCon("Box", (TVar("a"),)),
                    assoc_bindings=(("Item", TVar("a")),),
                ),
                TraitImpl("Iter2", TCon("Int"), assoc_bindings=(("Item", TCon("Int")),)),
                TraitImpl("Tag", TCon("Int")),
                TraitImpl("Tag", TCon("Str")),
                TraitImpl("Tag", TCon("Bool")),
            ),
        )
        m_left = ModuleDef(module_id="left", imports=("base",))
        m_right = ModuleDef(module_id="right", imports=("base",))
        m_top = ModuleDef(
            module_id="top",
            imports=("left", "right", "base"),
            bindings=(
                BindingDef(
                    "poly_constrained",
                    Lam(
                        "x",
                        Lam(
                            "y",
                            Record(
                                (
                                    ("a", TraitMethodCall("Tag", "tag", Var("x"))),
                                    ("b", TraitMethodCall("Tag", "tag", Var("y"))),
                                )
                            ),
                        ),
                    ),
                ),
                BindingDef(
                    "inst_constrained",
                    App(App(Var("poly_constrained"), Lit("Int")), Lit("Str")),
                ),
                BindingDef(
                    "let_local_and_outer",
                    Lam(
                        "x",
                        Let(
                            "g",
                            Lam(
                                "y",
                                Let(
                                    "_t",
                                    TraitMethodCall("Tag", "tag", Var("x")),
                                    TraitMethodCall("Tag", "tag", Var("y")),
                                ),
                            ),
                            App(Var("g"), Lit("Int")),
                        ),
                    ),
                ),
                BindingDef(
                    "let_with_env_constraints",
                    Let(
                        "f",
                        Lam("x", TraitMethodCall("Tag", "tag", Var("x"))),
                        Let(
                            "g",
                            Lam("y", Var("y")),
                            Record((("a", App(Var("f"), Lit("Int"))), ("b", App(Var("g"), Lit("Bool"))))),
                        ),
                    ),
                ),
                BindingDef(
                    "outer_lam_field_in_let",
                    App(
                        Lam(
                            "r",
                            Let(
                                "g",
                                Lam("y", FieldAccess(Var("r"), "x")),
                                App(Var("g"), Lit("Int")),
                            ),
                        ),
                        Record((("x", Lit("Int")),)),
                    ),
                ),
                BindingDef(
                    "unify_two_tprojs",
                    Lam(
                        "a",
                        Lam(
                            "b",
                            TraitMethodCall(
                                "Iter2",
                                "take",
                                Var("a"),
                                (TraitMethodCall("Iter2", "next", Var("b")),),
                            ),
                        ),
                    ),
                ),
                BindingDef(
                    "deferred_tproj_app",
                    App(
                        Lam("b", TraitMethodCall("Iter2", "take", Var("b"), (Lit("Int"),))),
                        TraitMethodCall("Iter2", "wrap", Lit("Int")),
                    ),
                ),
                BindingDef(
                    "unify_tcon_and_rec",
                    Lam(
                        "p",
                        Record(
                            (
                                (
                                    "tcon",
                                    Let(
                                        "id_b",
                                        Lam("z", Var("z")),
                                        App(
                                            Lam(
                                                "f",
                                                Record(
                                                    (
                                                        ("a", App(Var("f"), TraitMethodCall("Iter2", "wrap", Lit("Int")))),
                                                        ("b", App(Var("f"), TraitMethodCall("Iter2", "wrap", Var("p")))),
                                                    )
                                                ),
                                            ),
                                            Var("id_b"),
                                        ),
                                    ),
                                ),
                                (
                                    "trec",
                                    Lam(
                                        "q",
                                        Let(
                                            "id_r",
                                            Lam("z", Var("z")),
                                            App(
                                                Lam(
                                                    "f",
                                                    Record(
                                                        (
                                                            ("a", App(Var("f"), Record((("k", Lit("Int")),)))),
                                                            ("b", App(Var("f"), Record((("k", Var("q")),)))),
                                                        )
                                                    ),
                                                ),
                                                Var("id_r"),
                                            ),
                                        ),
                                    ),
                                ),
                            )
                        ),
                    ),
                ),
                BindingDef(
                    "match_shapes_and_pair",
                    Lam(
                        "v",
                        Record(
                            (
                                ("fn_shape", TraitMethodCall("Shape", "shape_tag", Lam("x", Lit("Int")))),
                                ("rec_shape", TraitMethodCall("Shape", "shape_tag", Record((("x", Lit("Int")), ("y", Lit("Bool")))))),
                                ("proj_shape", TraitMethodCall("Shape", "shape_tag", TraitMethodCall("Iter2", "next", Var("v")))),
                                ("same_pair", TraitMethodCall("SamePair", "check", TraitMethodCall("MkPair", "mk", Lit("Int"), (Lit("Int"),)))),
                            )
                        ),
                    ),
                ),
            ),
        )
        linker.apply_workspace_batch([m_base, m_left, m_right, m_top])

        self.assertEqual(
            linker.query_binding_type("top", "poly_constrained"),
            Scheme(
                ("t0", "t1"),
                TFun(
                    TVar("t0"),
                    TFun(TVar("t1"), TRecord((("a", TCon("Str")), ("b", TCon("Str"))))),
                ),
                (TraitConstraint("Tag", TVar("t0")), TraitConstraint("Tag", TVar("t1"))),
            ),
        )  # [slug:type_link.query.ok]
        self.assertEqual(
            linker.query_binding_type("top", "inst_constrained"),
            Scheme((), TRecord((("a", TCon("Str")), ("b", TCon("Str")))), ()),
        )  # [slug:type_link.query.ok]
        self.assertEqual(
            linker.query_binding_type("top", "let_local_and_outer"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Str")),
                (TraitConstraint("Tag", TVar("t0")),),
            ),
        )  # [slug:type_link.query.ok]
        self.assertEqual(
            linker.query_binding_type("top", "outer_lam_field_in_let"),
            Scheme((), TCon("Int"), ()),
        )  # [slug:type_link.query.ok]
        self.assertEqual(
            linker.query_binding_type("top", "deferred_tproj_app"),
            Scheme((), TCon("Bool"), ()),
        )  # [slug:type_link.query.ok]
        self.assertEqual(
            linker.query_binding_type("top", "match_shapes_and_pair"),
            Scheme(
                ("t0",),
                TFun(
                    TVar("t0"),
                    TRecord(
                        (
                            ("fn_shape", TCon("Str")),
                            ("proj_shape", TCon("Str")),
                            ("rec_shape", TCon("Str")),
                            ("same_pair", TCon("Bool")),
                        )
                    ),
                ),
                (TraitConstraint("Iter2", TVar("t0")),),
            ),
        )  # [slug:type_link.query.ok]

        # Verify update invalidates diamond cleanly
        linker.update_module(m_base)
        self.assertFalse(linker.is_module_checked("top"))
        linker.check_workspace()

        # Verify resolve_trait_impl across TFun, TRecord, TProj, and non-linear Pair[a, a]
        self.assertEqual(
            linker.resolve_trait_impl("top", "Shape", TFun(TCon("Int"), TCon("Bool"))).head,
            TFun(TVar("a"), TVar("b")),
        )  # [slug:type_link.resolve.ok]
        self.assertEqual(
            linker.resolve_trait_impl(
                "top", "Shape", TRecord((("x", TCon("Int")), ("y", TCon("Str"))))
            ).head,
            TRecord((("y", TVar("b")), ("x", TVar("a")))),
        )  # [slug:type_link.resolve.ok]
        self.assertEqual(
            linker.resolve_trait_impl(
                "top", "Shape", TProj(TVar("q"), "Iter2", "Item")
            ).head,
            TProj(TVar("a"), "Iter2", "Item"),
        )  # [slug:type_link.resolve.ok]
        self.assertEqual(
            linker.resolve_trait_impl(
                "top", "SamePair", TCon("Pair", (TCon("Int"), TCon("Int")))
            ).head,
            TCon("Pair", (TVar("a"), TVar("a"))),
        )  # [slug:type_link.resolve.ok]
        # Identical concrete head vs target and occurs check in resolve_trait_impl
        self.assertEqual(
            linker.resolve_trait_impl("top", "Tag", TCon("Int")).head,
            TCon("Int"),
        )  # [slug:type_link.resolve.ok]
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl(
                "top", "SamePair", TCon("Pair", (TVar("x"), TCon("Box", (TVar("x"),))))
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl(
                "top", "SamePair", TCon("Pair", (TCon("Box", (TVar("x"),)), TVar("x")))
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl(
                "top", "Shape", TRecord((("x", TCon("Int")),))
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl(
                "top", "Shape", TProj(TVar("q"), "Other", "Item")
            )

        # Duplicate record field in TFun and MethodSig.ret
        for bad_sig in (
            MethodSig("m", (TFun(TRecord((("a", TCon("Int")), ("a", TCon("Bool")))), TCon("Int")),), TCon("Int")),
            MethodSig("m", (), TRecord((("a", TCon("Int")), ("a", TCon("Bool"))))),
        ):
            linker.register_module(ModuleDef(module_id="bad_sig", traits=(TraitDef("BadS", "a", methods=(bad_sig,)),)))
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
                linker.check_workspace()
            linker.remove_module("bad_sig")

        # Entailment failure when nested transitive supertrait bound has no concrete impl
        linker.register_module(
            ModuleDef(
                module_id="bad_entail",
                imports=("base",),
                type_decls=("Wrap3",),
                traits=(TraitDef("Sub2", "a", supertraits=("Sup",)),),
                impls=(TraitImpl("Sub2", TCon("Box", (TCon("Box", (TCon("Str"),)),))),),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.check_workspace()
        linker.remove_module("bad_entail")

        # Non-linear Pair[a, a] failure on mismatched Pair[Int, Bool] + TFun/TRecord non-TVar reduction failure
        for bad_head_call in (
            TraitMethodCall("SamePair", "check", TraitMethodCall("MkPair", "mk", Lit("Int"), (Lit("Bool"),))),
            TraitMethodCall("Tag", "tag", Lam("x", Var("x"))),
            TraitMethodCall("Tag", "tag", Record((("a", Lit("Int")),))),
            TraitMethodCall("Shape", "shape_tag", Record((("x", Lit("Int")),))),
        ):
            linker.register_module(
                ModuleDef(
                    module_id="bad_non_tvar",
                    imports=("base",),
                    bindings=(BindingDef("k", bad_head_call),),
                )
            )
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
                linker.check_workspace()
            linker.remove_module("bad_non_tvar")

        # Ambiguous Let constraint
        linker.register_module(
            ModuleDef(
                module_id="ambig_let",
                imports=("base",),
                traits=(TraitDef("Mk", "a", methods=(MethodSig("mk", (), TVar("x")),)),),
                impls=(TraitImpl("Mk", TCon("Int")),),
                bindings=(
                    BindingDef(
                        "b",
                        Let(
                            "g",
                            Lam(
                                "x",
                                Let(
                                    "_s",
                                    TraitMethodCall("Tag", "tag", TraitMethodCall("Mk", "mk", Lit("Int"))),
                                    Var("x"),
                                ),
                            ),
                            Lit("Int"),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.check_workspace()
        linker.remove_module("ambig_let")

        # Mismatched TProj projection unification
        linker.register_module(
            ModuleDef(
                module_id="bad_proj2",
                imports=("base",),
                traits=(
                    TraitDef(
                        "OtherIter",
                        "Self",
                        assoc_types=("Item",),
                        methods=(MethodSig("next", (), TProj(TVar("Self"), "OtherIter", "Item")),),
                    ),
                ),
                bindings=(
                    BindingDef(
                        "m",
                        Lam(
                            "a",
                            Lam(
                                "b",
                                TraitMethodCall(
                                    "Iter2",
                                    "take",
                                    Var("a"),
                                    (TraitMethodCall("OtherIter", "next", Var("b")),),
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.check_workspace()
        linker.remove_module("bad_proj2")

        # Diamond overlap between identical heads in two distinct modules (TFun & TRecord)
        m_ov1 = ModuleDef(
            module_id="ov1",
            traits=(TraitDef("OV", "a"),),
            impls=(TraitImpl("OV", TFun(TVar("x"), TVar("y"))),),
        )
        m_ov2 = ModuleDef(
            module_id="ov2",
            imports=("ov1",),
            impls=(TraitImpl("OV", TFun(TCon("Int"), TCon("Bool"))),),
        )
        linker.register_module(m_ov1)
        linker.register_module(m_ov2)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.check_workspace()
        linker.remove_module("ov2")
        linker.remove_module("ov1")


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:02:52Z
# LAST_CHANGED: 2026-11-22T18:02:52Z
# CHANGES:
# - [2026-11-22T18:02:52Z] [kind:behavior] [Lines: NEW] Delta: Updated +16 (_wrap_call, TypeLinkerImplTest._sut, TypeLinkerImplTest.test_register_initial_state_and_duplicate_imports, TypeLinkerImplTest.test_register_precondition_errors)
# COVERAGE_AUDIT: 2026-11-22T18:02:52Z
# QA_AUDIT: 2026-11-22T18:02:52Z
# TEST_REQ_AUDIT: 2026-11-22T18:02:52Z
# --- END AUTOFAB METADATA ---

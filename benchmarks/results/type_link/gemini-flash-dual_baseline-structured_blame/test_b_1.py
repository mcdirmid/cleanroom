"""Unit tests for TypeLinkerImpl verifying incremental type checking and linking contracts."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from type_link.lib_b import type_link_impl
from type_link.lib_b.type_link import (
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
)


def _int_lit() -> Lit:
    return Lit("Int")


def _bool_lit() -> Lit:
    return Lit("Bool")


def _str_lit() -> Lit:
    return Lit("Str")


class TypeLinkerImplTest(LifecycleTestCase):
    """Contract verification suite for incremental Hindley-Milner type linker."""

    target = type_link_impl

    def _linker(self) -> TypeLinker:
        return self.sut

    def test_register_module_ok_and_init_state(self) -> None:
        """Verify registering valid modules initializes unchecked state and preserves existing checked modules."""
        linker = self._linker()
        mod_a = ModuleDef(
            "a",
            traits=(TraitDef("Tag", "a"),),
            impls=(TraitImpl("Tag", TCon("Int")),),
            bindings=(BindingDef("x", _int_lit()),),
        )
        linker.register_module(mod_a)

        self.assertEqual(set(linker.module_ids()), {"a"})  # [slug:type_link.register.ok]
        self.assertEqual(linker.get_module("a"), mod_a)  # [slug:type_link.register.ok]
        self.assertFalse(linker.is_module_checked("a"))  # [slug:type_link_impl.register.init_state]
        self.assertEqual(linker.recheck_count("a"), 0)  # [slug:type_link_impl.register.init_state]
        self.assertIsNone(linker.certified_signature_digest("a"))  # [slug:type_link_impl.register.init_state]

        linker.check_workspace()
        digest_a = linker.certified_signature_digest("a")
        mod_b = ModuleDef("b", imports=("a", "a"), bindings=(BindingDef("y", Var("x")),))
        linker.register_module(mod_b)

        self.assertEqual(set(linker.module_ids()), {"a", "b"})  # [slug:type_link.register.ok]
        self.assertTrue(linker.is_module_checked("a"))  # [slug:type_link.register.ok]
        self.assertEqual(linker.recheck_count("a"), 1)  # [slug:type_link.register.ok]
        self.assertEqual(linker.certified_signature_digest("a"), digest_a)  # [slug:type_link.register.ok]
        self.assertFalse(linker.is_module_checked("b"))  # [slug:type_link_impl.register.init_state]
        self.assertEqual(linker.recheck_count("b"), 0)  # [slug:type_link_impl.register.init_state]

        linker.check_workspace()
        self.assertEqual(linker.resolve_trait_impl("b", "Tag", TCon("Int")).trait_name, "Tag")  # [slug:type_link.resolve.ok]

    def test_register_module_errors(self) -> None:
        """Verify duplicate registration, self-import cycles, and missing imports raise contracted errors."""
        linker = self._linker()
        mod_a = ModuleDef("a")
        linker.register_module(mod_a)

        with self.assertRaises(DuplicateModuleError):  # [slug:type_link.register.duplicate]
            linker.register_module(mod_a)

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.register.self_cycle]
            linker.register_module(ModuleDef("self_mod", imports=("self_mod",)))

        with self.assertRaises(MissingImportError):  # [slug:type_link.register.missing_import]
            linker.register_module(ModuleDef("bad", imports=("nonexistent",)))

    def test_update_module_and_error_preservation(self) -> None:
        """Verify module updates invalidate transitive dependents and preserve prior state on error."""
        linker = self._linker()
        mod_a = ModuleDef("a", bindings=(BindingDef("x", _int_lit()),))
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        mod_c = ModuleDef("c", imports=("a",), bindings=(BindingDef("z", Var("x")),))
        mod_d = ModuleDef("d", imports=("b", "c"), bindings=(BindingDef("w", Var("y")),))
        for m in (mod_a, mod_b, mod_c, mod_d):
            linker.register_module(m)
        linker.check_workspace()

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.update.unknown]
            linker.update_module(ModuleDef("unknown"))

        with self.assertRaises(MissingImportError):  # [slug:type_link.update.missing_import] [slug:type_link_impl.update.preserve_on_error]
            linker.update_module(ModuleDef("a", imports=("ghost",)))
        self.assertEqual(linker.get_module("a"), mod_a)  # [slug:type_link_impl.update.preserve_on_error]
        self.assertTrue(linker.is_module_checked("a"))  # [slug:type_link_impl.update.preserve_on_error]

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.update.cycle_rollback] [slug:type_link_impl.inv.acyclic_dag]
            linker.update_module(ModuleDef("a", imports=("d",)))
        self.assertEqual(linker.get_module("a"), mod_a)  # [slug:type_link_impl.update.preserve_on_error]
        self.assertTrue(linker.is_module_checked("d"))  # [slug:type_link_impl.update.preserve_on_error]

        mod_a2 = ModuleDef("a", bindings=(BindingDef("x", _bool_lit()),))
        linker.update_module(mod_a2)
        self.assertEqual(linker.get_module("a"), mod_a2)  # [slug:type_link.update.ok]
        self.assertFalse(linker.is_module_checked("a"))  # [slug:type_link.update.ok]
        self.assertFalse(linker.is_module_checked("b"))  # [slug:type_link.update.ok]
        self.assertFalse(linker.is_module_checked("d"))  # [slug:type_link.update.ok]

    def test_remove_module_ok_and_errors(self) -> None:
        """Verify removing unknown or still-imported modules fails and unreferenced removal succeeds."""
        linker = self._linker()
        linker.register_module(ModuleDef("a"))
        linker.register_module(ModuleDef("b", imports=("a",)))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.remove.unknown]
            linker.remove_module("missing")

        with self.assertRaises(MissingImportError):  # [slug:type_link.remove.imported]
            linker.remove_module("a")

        linker.remove_module("b")
        linker.remove_module("a")
        self.assertEqual(set(linker.module_ids()), set())  # [slug:type_link.remove.ok]
        self.assertIsNone(linker.certified_signature_digest("a"))  # [slug:type_link.remove.ok]
        self.assertEqual(linker.recheck_count("a"), 0)  # [slug:type_link.remove.ok]
        self.assertFalse(linker.is_module_checked("a"))  # [slug:type_link.remove.ok]

    def test_apply_workspace_batch_ok_and_atomicity(self) -> None:
        """Verify atomic batch commit, empty batch, re-registration reset, and failure rollback."""
        linker = self._linker()
        mod_a = ModuleDef("a", bindings=(BindingDef("id", Lam("x", Var("x"))),))
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("use_id", App(Var("a.id"), _int_lit())),))
        report1 = linker.apply_workspace_batch(upserts=(mod_a, mod_b))
        self.assertEqual(report1.checked_modules, ("a", "b"))  # [slug:type_link.batch.commit_ok]
        self.assertEqual(report1.skipped_modules, ())  # [slug:type_link.batch.commit_ok]
        self.assertEqual(report1.total_bindings, 2)  # [slug:type_link.batch.commit_ok]

        empty_report = linker.apply_workspace_batch(upserts=())
        self.assertEqual(empty_report.checked_modules, ())  # [slug:type_link.batch.commit_ok]
        self.assertEqual(empty_report.skipped_modules, ("a", "b"))  # [slug:type_link.batch.commit_ok]

        snap_a = linker.certified_signature_digest("a")

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.batch.removal_error]
            linker.apply_workspace_batch(upserts=(), removals=("ghost",))

        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.removal_error] [slug:type_link_impl.batch.staged_atomicity]
            linker.apply_workspace_batch(upserts=(), removals=("a",))

        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.missing_import]
            linker.apply_workspace_batch(upserts=(ModuleDef("c", imports=("missing_dep",)),))

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.batch.cycle]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef("a", imports=("b",), bindings=(BindingDef("id", Lam("x", Var("x"))),)),
                )
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_trait",
                        impls=(TraitImpl("UnknownTrait", TCon("Int")),),
                    ),
                )
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_type",
                        bindings=(BindingDef("bad", App(_int_lit(), _bool_lit())),),
                    ),
                )
            )

        self.assertEqual(set(linker.module_ids()), {"a", "b"})  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertEqual(linker.recheck_count("a"), 1)  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertEqual(linker.certified_signature_digest("a"), snap_a)  # [slug:type_link_impl.batch.staged_atomicity]

        reset_report = linker.apply_workspace_batch(upserts=(mod_a,), removals=("a",))
        self.assertEqual(reset_report.checked_modules, ("a", "b"))  # [slug:type_link.batch.commit_ok]
        self.assertEqual(linker.recheck_count("a"), 1)  # [slug:type_link.batch.commit_ok]
        self.assertEqual(linker.recheck_count("b"), 2)  # [slug:type_link.batch.commit_ok]

        snap_b = linker.certified_signature_digest("b")
        with self.assertRaises(TypeCheckError):  # [slug:type_link_impl.batch.staged_atomicity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef("c_ok", bindings=(BindingDef("ok", _int_lit()),)),
                    ModuleDef("c_bad", bindings=(BindingDef("err", App(_int_lit(), _bool_lit())),)),
                ),
                removals=("b",),
            )
        self.assertEqual(set(linker.module_ids()), {"a", "b"})  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertTrue(linker.is_module_checked("b"))  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertEqual(linker.recheck_count("b"), 2)  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertEqual(linker.certified_signature_digest("b"), snap_b)  # [slug:type_link_impl.batch.staged_atomicity]

    def test_polymorphic_inference_records_let_sccs_and_query(self) -> None:
        """Verify HM inference, alpha-normalization, records, let-polymorphism, and binding queries."""
        linker = self._linker()
        rec_expr = Record((("b", _bool_lit()), ("a", _int_lit())))
        let_poly = Let(
            "id",
            Lam("x", Var("x")),
            Record((("n", App(Var("id"), _int_lit())), ("s", App(Var("id"), _str_lit())))),
        )
        let_expansive = Let(
            "v",
            App(Lam("x", Var("x")), _int_lit()),
            Var("v"),
        )
        mut_a = BindingDef("f", Lam("x", App(Var("g"), Var("x"))))
        mut_b = BindingDef("g", Lam("y", App(Var("f"), Var("y"))))
        shadow_let = Lam(
            "p",
            Let(
                "local_id",
                Lam("q", Var("q")),
                App(Var("local_id"), Var("p")),
            ),
        )

        mod_base = ModuleDef(
            "base",
            bindings=(
                BindingDef(
                    "fwd_use",
                    Record((("n", App(Var("later_id"), _int_lit())), ("s", App(Var("later_id"), _str_lit())))),
                ),
                BindingDef("later_id", Lam("x", Var("x"))),
                BindingDef("rec", rec_expr),
                BindingDef("proj", FieldAccess(Var("rec"), "a")),
                BindingDef("poly_let", let_poly),
                BindingDef("exp_let", let_expansive),
                BindingDef("shadow_let", shadow_let),
                BindingDef("lam_shadow", Lam("x", Lam("x", Var("x")))),
                BindingDef("let_shadow", Lam("x", Let("x", _bool_lit(), Var("x")))),
                BindingDef(
                    "syn_rec",
                    Record((("id", Lam("x", Var("x"))), ("k", Lam("y", Lam("z", Var("y")))))),
                ),
                BindingDef(
                    "syn_let",
                    Let("id", Lam("x", Var("x")), Lam("y", Var("y"))),
                ),
                BindingDef("shared", _int_lit()),
                mut_a,
                mut_b,
            ),
        )
        mod_alt = ModuleDef(
            "alt",
            bindings=(BindingDef("shared", _bool_lit()),),
        )
        mod_user = ModuleDef(
            "user",
            imports=("base", "alt"),
            bindings=(
                BindingDef("qual", Var("base.proj")),
                BindingDef("unqual", Var("proj")),
                BindingDef("first_match", Var("shared")),
                BindingDef("later_id", _str_lit()),
                BindingDef("local_wins", Var("later_id")),
            ),
        )
        mod_user_rev = ModuleDef(
            "user_rev",
            imports=("alt", "base"),
            bindings=(BindingDef("first_match", Var("shared")),),
        )
        linker.register_module(mod_base)
        linker.register_module(mod_alt)
        linker.register_module(mod_user)
        linker.register_module(mod_user_rev)

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.query.unknown_module]
            linker.query_binding_type("none", "x")

        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            linker.query_binding_type("base", "rec")

        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("alt", "base", "user", "user_rev"))  # [slug:type_link.check.ok]
        self.assertEqual(report.total_bindings, 21)  # [slug:type_link.check.ok]

        rec_scheme = linker.query_binding_type("base", "rec")
        self.assertEqual(  # [slug:type_link.query.ok]
            rec_scheme,
            Scheme((), TRecord((("a", TCon("Int")), ("b", TCon("Bool")))), ()),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("base", "fwd_use"),
            Scheme((), TRecord((("n", TCon("Int")), ("s", TCon("Str")))), ()),
        )
        self.assertEqual(linker.query_binding_type("base", "proj"), Scheme((), TCon("Int"), ()))  # [slug:type_link.query.ok]
        self.assertEqual(linker.query_binding_type("user", "qual"), Scheme((), TCon("Int"), ()))  # [slug:type_link.query.ok]
        self.assertEqual(linker.query_binding_type("user", "unqual"), Scheme((), TCon("Int"), ()))  # [slug:type_link.query.ok]
        self.assertEqual(linker.query_binding_type("user", "first_match"), Scheme((), TCon("Int"), ()))  # [slug:type_link.query.ok]
        self.assertEqual(linker.query_binding_type("user_rev", "first_match"), Scheme((), TCon("Bool"), ()))  # [slug:type_link.query.ok]
        self.assertEqual(linker.query_binding_type("user", "local_wins"), Scheme((), TCon("Str"), ()))  # [slug:type_link.query.ok]
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("base", "lam_shadow"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TFun(TVar("t1"), TVar("t1"))), ()),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("base", "let_shadow"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Bool")), ()),
        )
        self.assertEqual(  # [slug:type_link.check.value_restriction] [slug:type_link.query.ok]
            linker.query_binding_type("base", "syn_rec"),
            Scheme(
                ("t0", "t1", "t2"),
                TRecord(
                    (
                        ("id", TFun(TVar("t0"), TVar("t0"))),
                        ("k", TFun(TVar("t1"), TFun(TVar("t2"), TVar("t1")))),
                    )
                ),
                (),
            ),
        )
        self.assertEqual(  # [slug:type_link.check.value_restriction] [slug:type_link.query.ok]
            linker.query_binding_type("base", "syn_let"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0")), ()),
        )

        f_scheme = linker.query_binding_type("base", "f")
        self.assertEqual(
            f_scheme,
            Scheme(("t0", "t1"), TFun(TVar("t0"), TVar("t1")), ()),
        )

        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            linker.query_binding_type("base", "does_not_exist")

        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "scc_mono_fail",
                        bindings=(
                            BindingDef(
                                "mf",
                                Lam(
                                    "x",
                                    Record((("a", App(Var("mg"), _int_lit())), ("b", App(Var("mg"), _str_lit())))),
                                ),
                            ),
                            BindingDef("mg", Lam("y", App(Var("mf"), Var("y")))),
                        ),
                    ),
                )
            )

    def test_early_cutoff_and_trait_change_recheck(self) -> None:
        """Verify early cutoff skips dependents on identical digest and rechecks on trait changes."""
        linker = self._linker()
        eq_trait = TraitDef(
            "Eq",
            "a",
            methods=(MethodSig("eq", (TVar("a"), TVar("a")), TCon("Bool")),),
        )
        mod_a = ModuleDef(
            "a",
            type_decls=("Box",),
            traits=(eq_trait,),
            impls=(TraitImpl("Eq", TCon("Int")),),
            bindings=(BindingDef("val", _int_lit()),),
        )
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("b_val", Var("val")),))
        mod_c = ModuleDef("c", imports=("b",), bindings=(BindingDef("c_val", Var("b_val")),))
        for m in (mod_a, mod_b, mod_c):
            linker.register_module(m)
        linker.check_workspace()

        clean_report = linker.check_workspace()
        self.assertEqual(clean_report.checked_modules, ())  # [slug:type_link.check.ok]
        self.assertEqual(clean_report.skipped_modules, ("a", "b", "c"))  # [slug:type_link.check.ok]

        mod_a_same_sig = ModuleDef(
            "a",
            type_decls=("Box",),
            traits=(eq_trait,),
            impls=(TraitImpl("Eq", TCon("Int")),),
            bindings=(BindingDef("val", App(Lam("z", _int_lit()), _bool_lit())),),
        )
        linker.update_module(mod_a_same_sig)
        cutoff_report = linker.check_workspace()
        self.assertEqual(cutoff_report.checked_modules, ("a",))  # [slug:type_link.check.early_cutoff] [slug:type_link_impl.check.early_cutoff]
        self.assertEqual(cutoff_report.skipped_modules, ("b", "c"))  # [slug:type_link.check.early_cutoff] [slug:type_link_impl.check.early_cutoff]
        self.assertEqual(linker.recheck_count("a"), 2)  # [slug:type_link.check.early_cutoff]
        self.assertEqual(linker.recheck_count("b"), 1)  # [slug:type_link_impl.check.early_cutoff]

        mod_a_impl_changed = ModuleDef(
            "a",
            type_decls=("Box",),
            traits=(eq_trait,),
            impls=(TraitImpl("Eq", TCon("Int"), assoc_bindings=(("K", TCon("Int")),)),),
            bindings=(BindingDef("val", _int_lit()),),
        )
        linker.update_module(mod_a_impl_changed)
        recheck_report = linker.check_workspace()
        self.assertEqual(recheck_report.checked_modules, ("a", "b", "c"))  # [slug:type_link.check.early_cutoff]

    def test_traits_projections_subsumption_and_resolve(self) -> None:
        """Verify trait dispatch, associated type projections, supertrait subsumption, and impl resolution."""
        linker = self._linker()
        eq_trait = TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),))
        ord_trait = TraitDef(
            "Ord",
            "a",
            supertraits=("Eq",),
            methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),),
        )
        iter_trait = TraitDef(
            "Iter",
            "a",
            methods=(MethodSig("next", (TVar("a"),), TProj(TVar("a"), "Iter", "Item")),),
            assoc_types=("Item",),
        )
        proj_cyc_trait = TraitDef(
            "CycP",
            "a",
            methods=(MethodSig("go", (), TProj(TVar("a"), "CycP", "Out")),),
            assoc_types=("Out",),
        )
        mod_traits = ModuleDef(
            "traits",
            type_decls=("Pair", "Wrap", "EmptyAssoc", "CycTag", "DeepTag"),
            traits=(eq_trait, ord_trait, iter_trait, proj_cyc_trait),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Eq", TCon("Bool")),
                TraitImpl("Ord", TCon("Int")),
                TraitImpl(
                    "Eq",
                    TCon("Pair", (TVar("x"), TVar("x"))),
                    bounds=(TraitConstraint("Eq", TVar("x")),),
                ),
                TraitImpl(
                    "Eq",
                    TCon("Wrap", (TVar("a"),)),
                    bounds=(TraitConstraint("Eq", TVar("a")),),
                ),
                TraitImpl(
                    "Ord",
                    TCon("Wrap", (TVar("a"),)),
                    bounds=(TraitConstraint("Ord", TVar("a")),),
                ),
                TraitImpl(
                    "Eq",
                    TRecord((("b", TVar("y")), ("a", TVar("x")))),
                    bounds=(TraitConstraint("Eq", TVar("x")), TraitConstraint("Eq", TVar("y"))),
                ),
                TraitImpl(
                    "Eq",
                    TFun(TCon("Int"), TVar("r")),
                    bounds=(TraitConstraint("Eq", TVar("r")),),
                ),
                TraitImpl("Eq", TProj(TCon("EmptyAssoc"), "Iter", "Item")),
                TraitImpl(
                    "Iter",
                    TCon("Wrap", (TVar("t"),)),
                    assoc_bindings=(("Item", TVar("t")),),
                ),
                TraitImpl("Iter", TCon("EmptyAssoc")),
                TraitImpl(
                    "CycP",
                    TCon("CycTag"),
                    assoc_bindings=(("Out", TProj(TCon("CycTag"), "CycP", "Out")),),
                ),
                TraitImpl(
                    "CycP",
                    TCon("DeepTag", (TVar("n"),)),
                    assoc_bindings=(
                        ("Out", TProj(TCon("DeepTag", (TCon("DeepTag", (TVar("n"),)),)), "CycP", "Out")),
                    ),
                ),
            ),
            bindings=(
                BindingDef(
                    "subsumed",
                    Lam(
                        "x",
                        Let(
                            "_1",
                            TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)),
                            Let(
                                "_2",
                                TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)),
                                TraitMethodCall("Ord", "cmp", Var("x"), (Var("x"),)),
                            ),
                        ),
                    ),
                ),
                BindingDef(
                    "outer_c_let",
                    Lam(
                        "x",
                        Let(
                            "inner",
                            Lam("y", TraitMethodCall("Eq", "eq", Var("x"), (Var("y"),))),
                            App(Var("inner"), Var("x")),
                        ),
                    ),
                ),
                BindingDef(
                    "local_c_let",
                    Lam(
                        "z",
                        Let(
                            "poly_fn",
                            Lam("w", TraitMethodCall("Eq", "eq", Var("w"), (Var("w"),))),
                            Record((("a", App(Var("poly_fn"), _int_lit())), ("b", Var("z")))),
                        ),
                    ),
                ),
                BindingDef(
                    "unreduced_no_impl",
                    Lam(
                        "x",
                        TraitMethodCall(
                            "Iter",
                            "next",
                            Var("x"),
                            (Var("x"),),
                        ),
                    ),
                ),
                BindingDef(
                    "cyc_proj",
                    TraitMethodCall("CycP", "go", _int_lit(), ()),
                ),
                BindingDef(
                    "deep_proj",
                    TraitMethodCall(
                        "CycP",
                        "go",
                        Lam("x", Var("x")),
                        (),
                    ),
                ),
            ),
        )
        # Keep cyc_proj and deep_proj valid by calling CycP only on CycTag via concrete impls:
        mod_traits_clean = ModuleDef(
            "traits",
            type_decls=("Pair", "Wrap", "EmptyAssoc", "CycTag", "DeepTag", "NoIter"),
            traits=(
                eq_trait,
                ord_trait,
                iter_trait,
                proj_cyc_trait,
                TraitDef(
                    "Mk",
                    "a",
                    methods=(
                        MethodSig("mk_pair", (), TCon("Pair", (TVar("a"), TVar("a")))),
                        MethodSig("mk_wrap", (), TCon("Wrap", (TVar("a"),))),
                        MethodSig("mk_empty", (), TCon("EmptyAssoc")),
                        MethodSig("mk_cyc", (), TCon("CycTag")),
                        MethodSig("mk_deep", (), TCon("DeepTag", (TCon("Int"),))),
                        MethodSig("mk_no_iter", (), TCon("NoIter")),
                    ),
                ),
                TraitDef("DiaD", "a", supertraits=("DiaB", "DiaC"), methods=(MethodSig("d_op", (TVar("a"),), TCon("Int")),)),
                TraitDef("DiaB", "a", supertraits=("DiaA",)),
                TraitDef("DiaC", "a", supertraits=("DiaA",)),
                TraitDef("DiaA", "a", methods=(MethodSig("a_op", (TVar("a"),), TCon("Bool")),)),
            ),
            impls=mod_traits.impls
            + (
                TraitImpl("CycP", TCon("Int"), assoc_bindings=(("Out", TCon("Str")),)),
                TraitImpl("Iter", TCon("Int"), assoc_bindings=(("Item", TCon("Bool")),)),
                TraitImpl("Mk", TCon("Int")),
            ),
            bindings=(
                mod_traits.bindings[0],
                mod_traits.bindings[1],
                mod_traits.bindings[2],
                mod_traits.bindings[3],
                BindingDef("proj_int", TraitMethodCall("Iter", "next", _int_lit(), (_int_lit(),))),
                BindingDef(
                    "unreduced_missing_assoc",
                    Lam("x", TraitMethodCall("Iter", "next", Var("x"), (Var("x"),))),
                ),
                BindingDef(
                    "pair_eq",
                    Let(
                        "p",
                        TraitMethodCall("Mk", "mk_pair", _int_lit()),
                        TraitMethodCall("Eq", "eq", Var("p"), (Var("p"),)),
                    ),
                ),
                BindingDef(
                    "wrap_val",
                    Lam("x", TraitMethodCall("Mk", "mk_wrap", Var("x"))),
                ),
                BindingDef(
                    "fun_eq",
                    Let(
                        "f",
                        Lam("n", TraitMethodCall("Iter", "next", Var("n"), (_int_lit(),))),
                        Let(
                            "_",
                            App(Var("f"), _int_lit()),
                            TraitMethodCall("Eq", "eq", Var("f"), (Var("f"),)),
                        ),
                    ),
                ),
                BindingDef(
                    "empty_proj_eq",
                    Let(
                        "e",
                        TraitMethodCall("Mk", "mk_empty", _int_lit()),
                        Let(
                            "item",
                            TraitMethodCall("Iter", "next", Var("e"), (Var("e"),)),
                            TraitMethodCall("Eq", "eq", Var("item"), (Var("item"),)),
                        ),
                    ),
                ),
                BindingDef(
                    "diamond_sub",
                    Lam(
                        "x",
                        Let(
                            "_",
                            TraitMethodCall("DiaA", "a_op", Var("x"), (Var("x"),)),
                            TraitMethodCall("DiaD", "d_op", Var("x"), (Var("x"),)),
                        ),
                    ),
                ),
            ),
        )
        mod_proj_test = ModuleDef(
            "proj_user",
            imports=("traits",),
            type_decls=("Holder",),
            traits=(
                TraitDef(
                    "ProjCheck",
                    "a",
                    methods=(
                        MethodSig(
                            "check",
                            (TProj(TVar("a"), "CycP", "Out"),),
                            TProj(TVar("a"), "Iter", "Item"),
                        ),
                        MethodSig("out_cyc", (), TProj(TVar("a"), "CycP", "Out")),
                        MethodSig("out_item", (), TProj(TVar("a"), "Iter", "Item")),
                    ),
                ),
            ),
            impls=(
                TraitImpl("ProjCheck", TCon("CycTag")),
                TraitImpl("ProjCheck", TCon("DeepTag", (TCon("Int"),))),
                TraitImpl("ProjCheck", TCon("EmptyAssoc")),
                TraitImpl("ProjCheck", TCon("NoIter")),
                TraitImpl(
                    "ProjCheck",
                    TCon("Holder", (TVar("h"),)),
                    bounds=(TraitConstraint("Eq", TVar("h")),),
                ),
            ),
            bindings=(
                BindingDef(
                    "rec_eq",
                    Let(
                        "_",
                        FieldAccess(Record((("b", _bool_lit()), ("a", _int_lit()))), "a"),
                        TraitMethodCall(
                            "Eq",
                            "eq",
                            Record((("b", _bool_lit()), ("a", _int_lit()))),
                            (Record((("a", _int_lit()), ("b", _bool_lit()))),),
                        ),
                    ),
                ),
                BindingDef(
                    "proj_match",
                    Lam(
                        "p",
                        TraitMethodCall(
                            "ProjCheck",
                            "check",
                            Var("p"),
                            (TraitMethodCall("CycP", "go", Var("p"), ()),),
                        ),
                    ),
                ),
                BindingDef(
                    "unreduced_no_impl_concrete",
                    TraitMethodCall("ProjCheck", "out_item", TraitMethodCall("Mk", "mk_no_iter", _int_lit())),
                ),
                BindingDef(
                    "unreduced_omitted_assoc",
                    TraitMethodCall("ProjCheck", "out_item", TraitMethodCall("Mk", "mk_empty", _int_lit())),
                ),
                BindingDef(
                    "unreduced_cyc_proj",
                    TraitMethodCall("ProjCheck", "out_cyc", TraitMethodCall("Mk", "mk_cyc", _int_lit())),
                ),
                BindingDef(
                    "unreduced_deep_proj",
                    TraitMethodCall("ProjCheck", "out_cyc", TraitMethodCall("Mk", "mk_deep", _int_lit())),
                ),
            ),
        )
        mod_wrap_eq = ModuleDef(
            "wrap_eq",
            imports=("traits",),
            bindings=(
                BindingDef(
                    "use_wrap_ord",
                    TraitMethodCall(
                        "Ord",
                        "cmp",
                        App(Lam("x", Var("x")), _int_lit()),
                        (_int_lit(),),
                    ),
                ),
            ),
        )
        for m in (mod_traits_clean, mod_proj_test, mod_wrap_eq):
            linker.register_module(m)
        linker.check_workspace()

        subsumed = linker.query_binding_type("traits", "subsumed")
        self.assertEqual(  # [slug:type_link.query.ok]
            subsumed,
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("Ord", TVar("t0")),)),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("traits", "proj_int"),
            Scheme((), TCon("Bool"), ()),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("traits", "diamond_sub"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("DiaD", TVar("t0")),)),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("traits", "outer_c_let"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Bool")), (TraitConstraint("Eq", TVar("t0")),)),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("traits", "local_c_let"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TRecord((("a", TCon("Bool")), ("b", TVar("t0"))))),
                (),
            ),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("wrap_eq", "use_wrap_ord"),
            Scheme((), TCon("Int"), ()),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("traits", "pair_eq"),
            Scheme((), TCon("Bool"), ()),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("traits", "wrap_val"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Wrap", (TVar("t0"),))), (TraitConstraint("Mk", TVar("t0")),)),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("traits", "fun_eq"),
            Scheme((), TCon("Bool"), ()),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            linker.query_binding_type("traits", "empty_proj_eq"),
            Scheme((), TCon("Bool"), ()),
        )

        # Verify unreduced TProj schemes across all four causes without raising TypeCheckError
        self.assertEqual(  # [slug:type_link.check.ok]
            linker.query_binding_type("proj_user", "proj_match"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TProj(TVar("t0"), "Iter", "Item")),
                (
                    TraitConstraint("CycP", TVar("t0")),
                    TraitConstraint("ProjCheck", TVar("t0")),
                ),
            ),
        )
        self.assertEqual(  # [slug:type_link.check.ok]
            linker.query_binding_type("traits", "unreduced_no_impl"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TProj(TVar("t0"), "Iter", "Item")),
                (TraitConstraint("Iter", TVar("t0")),),
            ),
        )
        self.assertEqual(  # [slug:type_link.check.ok]
            linker.query_binding_type("proj_user", "unreduced_no_impl_concrete"),
            Scheme((), TProj(TCon("NoIter"), "Iter", "Item"), ()),
        )
        self.assertEqual(  # [slug:type_link.check.ok]
            linker.query_binding_type("proj_user", "unreduced_omitted_assoc"),
            Scheme((), TProj(TCon("EmptyAssoc"), "Iter", "Item"), ()),
        )
        self.assertEqual(  # [slug:type_link.check.ok]
            linker.query_binding_type("proj_user", "unreduced_cyc_proj"),
            Scheme((), TProj(TCon("CycTag"), "CycP", "Out"), ()),
        )
        deep_scheme = linker.query_binding_type("proj_user", "unreduced_deep_proj")
        self.assertEqual(deep_scheme.quantified, ())  # [slug:type_link.check.ok]
        self.assertEqual(deep_scheme.constraints, ())  # [slug:type_link.check.ok]
        self.assertIsInstance(deep_scheme.body, TProj)  # [slug:type_link.check.ok]
        assert isinstance(deep_scheme.body, TProj)
        self.assertEqual((deep_scheme.body.trait_name, deep_scheme.body.assoc_name), ("CycP", "Out"))  # [slug:type_link.check.ok]
        cur_t = deep_scheme.body.target
        deep_layers = 0
        while isinstance(cur_t, TCon) and cur_t.name == "DeepTag":
            deep_layers += 1
            cur_t = cur_t.args[0]
        self.assertGreaterEqual(deep_layers, 32)  # [slug:type_link.check.ok]
        self.assertEqual(cur_t, TCon("Int"))  # [slug:type_link.check.ok]

        # Verify 3-module visibility closure: TraitImpls propagate transitively while bindings/TraitDefs are direct-only
        c1_rich = ModuleDef(
            "chain1",
            type_decls=("M1Ty",),
            traits=(
                TraitDef("T1", "a", methods=(MethodSig("m1", (TVar("a"),), TCon("Int")),)),
                TraitDef("MkM1", "a", methods=(MethodSig("mk", (), TCon("M1Ty")),)),
            ),
            impls=(TraitImpl("T1", TCon("M1Ty")), TraitImpl("MkM1", TCon("Int"))),
            bindings=(BindingDef("b1", TraitMethodCall("MkM1", "mk", _int_lit())),),
        )
        c2_rich = ModuleDef(
            "chain2",
            imports=("chain1",),
            type_decls=("M2Ty",),
            traits=(TraitDef("T2", "a", supertraits=("T1",), methods=(MethodSig("m2", (TVar("a"),), TCon("Bool")),)),),
            impls=(TraitImpl("T1", TCon("M2Ty")), TraitImpl("T2", TCon("M2Ty"))),
            bindings=(
                BindingDef("use_t1", Lam("x", TraitMethodCall("T1", "m1", Var("x"), (Var("x"),)))),
                BindingDef("m1_val", Var("b1")),
            ),
        )
        c3_rich = ModuleDef(
            "chain3",
            imports=("chain2",),
            bindings=(BindingDef("trans_use", App(Var("use_t1"), Var("m1_val"))),),
        )
        linker.apply_workspace_batch(upserts=(c1_rich, c2_rich, c3_rich))
        self.assertEqual(linker.query_binding_type("chain3", "trans_use"), Scheme((), TCon("Int"), ()))  # [slug:type_link.query.ok]

        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(ModuleDef("c3_unqual", imports=("chain2",), bindings=(BindingDef("x", Var("b1")),)),)
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(ModuleDef("c3_qual", imports=("chain2",), bindings=(BindingDef("x", Var("chain1.b1")),)),)
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "c3_trait",
                        imports=("chain2",),
                        bindings=(BindingDef("x", TraitMethodCall("T1", "m1", Var("m1_val"), (Var("m1_val"),))),),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("chain3", "T1", TCon("M2Ty"))

        # Verify method-local TVar freshening across multiple TraitMethodCall invocations
        linker.apply_workspace_batch(
            upserts=(
                ModuleDef(
                    "method_freshen",
                    type_decls=("Box",),
                    traits=(
                        TraitDef(
                            "BoxIter",
                            "a",
                            assoc_types=("Item",),
                            methods=(
                                MethodSig("map_box", (TVar("x"),), TProj(TCon("Box", (TVar("x"),)), "BoxIter", "Item")),
                            ),
                        ),
                    ),
                    impls=(TraitImpl("BoxIter", TCon("Int")),),
                    bindings=(
                        BindingDef(
                            "multi_call",
                            Lam(
                                "y",
                                Record(
                                    (
                                        ("a", TraitMethodCall("BoxIter", "map_box", _int_lit(), (Var("y"),))),
                                        ("b", TraitMethodCall("BoxIter", "map_box", _int_lit(), (_int_lit(),))),
                                    )
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        self.assertEqual(  # [slug:type_link.check.ok]
            linker.query_binding_type("method_freshen", "multi_call"),
            Scheme(
                ("t0",),
                TFun(
                    TVar("t0"),
                    TRecord(
                        (
                            ("a", TProj(TCon("Box", (TVar("t0"),)), "BoxIter", "Item")),
                            ("b", TProj(TCon("Box", (TCon("Int"),)), "BoxIter", "Item")),
                        )
                    ),
                ),
                (),
            ),
        )

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.resolve.unknown_module]
            linker.resolve_trait_impl("no_mod", "Eq", TCon("Int"))

        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("traits", "UnknownTrait", TCon("Int"))

        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("traits", "Eq", TCon("Str"))

        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            linker.resolve_trait_impl("traits", "Eq", TVar("z"))

        resolved = linker.resolve_trait_impl("traits", "Eq", TCon("Pair", (TCon("Int"), TCon("Int"))))
        self.assertEqual(resolved.trait_name, "Eq")  # [slug:type_link.resolve.ok]

        # Resolve through TProj normalization and TFun / TRecord
        resolved_proj = linker.resolve_trait_impl(
            "traits",
            "Eq",
            TProj(TCon("Wrap", (TCon("Int"),)), "Iter", "Item"),
        )
        self.assertEqual(resolved_proj.head, TCon("Int"))  # [slug:type_link.resolve.ok]
        resolved_rec = linker.resolve_trait_impl(
            "traits",
            "Eq",
            TRecord((("a", TCon("Int")), ("b", TCon("Bool")))),
        )
        self.assertEqual(resolved_rec.trait_name, "Eq")  # [slug:type_link.resolve.ok]
        resolved_fun = linker.resolve_trait_impl(
            "traits",
            "Eq",
            TFun(TCon("Int"), TCon("Int")),
        )
        self.assertEqual(resolved_fun.trait_name, "Eq")  # [slug:type_link.resolve.ok]
        # Cyclic and depth-bounded TProj during resolve without erroring on TProj itself
        with self.assertRaises(TypeCheckError):
            linker.resolve_trait_impl("traits", "Eq", TProj(TCon("CycTag"), "CycP", "Out"))
        with self.assertRaises(TypeCheckError):
            linker.resolve_trait_impl("traits", "Eq", TProj(TCon("DeepTag", (TCon("Int"),)), "CycP", "Out"))
        resolved_empty_proj = linker.resolve_trait_impl(
            "traits",
            "Eq",
            TProj(TCon("EmptyAssoc"), "Iter", "Item"),
        )
        self.assertEqual(resolved_empty_proj.head, TProj(TCon("EmptyAssoc"), "Iter", "Item"))  # [slug:type_link.resolve.ok]

    def test_check_errors_coherence_type_ambiguity_records_value_restriction(self) -> None:
        """Verify all check_workspace error conditions and rollback preservation."""
        linker = self._linker()
        base = ModuleDef(
            "base",
            type_decls=("Box",),
            traits=(
                TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),
                TraitDef("Ord", "a", supertraits=("Eq",), methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),)),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Eq", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
            ),
            bindings=(BindingDef("ok", _int_lit()),),
        )
        linker.register_module(base)
        linker.check_workspace()
        base_digest = linker.certified_signature_digest("base")

        def assert_check_fails(bad_mod: ModuleDef, slug_tag_note: str = "") -> None:
            _ = slug_tag_note
            linker.register_module(bad_mod)
            with self.assertRaises(TypeCheckError):
                linker.check_workspace()
            self.assertEqual(linker.certified_signature_digest("base"), base_digest)
            self.assertEqual(linker.recheck_count("base"), 1)
            linker.remove_module(bad_mod.module_id)

        # Rollback on error for an existing module update
        linker.update_module(ModuleDef("base", bindings=(BindingDef("bad", App(_int_lit(), _int_lit())),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link_impl.check.rollback_on_error]
            linker.check_workspace()
        self.assertEqual(linker.certified_signature_digest("base"), base_digest)  # [slug:type_link_impl.check.rollback_on_error]
        self.assertEqual(linker.recheck_count("base"), 1)  # [slug:type_link_impl.check.rollback_on_error]
        linker.update_module(base)
        linker.check_workspace()

        # Coherence errors
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error] [slug:type_link_impl.inv.coherence]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "c1",
                        imports=("base",),
                        bindings=(BindingDef("x", TraitMethodCall("NoTrait", "m", _int_lit())),),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "c2",
                        imports=("base",),
                        bindings=(BindingDef("x", TraitMethodCall("Eq", "no_method", _int_lit())),),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "c3",
                        imports=("base",),
                        bindings=(BindingDef("x", TraitMethodCall("Eq", "eq", _bool_lit(), (_bool_lit(),))),),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "c4_rec_mismatch",
                        traits=(TraitDef("RecEq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
                        impls=(TraitImpl("RecEq", TRecord((("a", TCon("Int")),))),),
                        bindings=(
                            BindingDef(
                                "x",
                                TraitMethodCall("RecEq", "eq", Record((("c", _int_lit()),)), (Record((("c", _int_lit()),)),)),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "c5_partial_tvar_head",
                        type_decls=("Pair",),
                        traits=(
                            TraitDef("PairEq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),
                            TraitDef("MkAnyPair", "a", methods=(MethodSig("mk", (), TCon("Pair", (TVar("a"), TVar("a")))),)),
                        ),
                        impls=(
                            TraitImpl("PairEq", TCon("Pair", (TCon("Int"), TCon("Int")))),
                        ),
                        bindings=(
                            BindingDef(
                                "x",
                                Lam(
                                    "z",
                                    Let(
                                        "p",
                                        TraitMethodCall("MkAnyPair", "mk", Var("z")),
                                        TraitMethodCall("PairEq", "eq", Var("p"), (Var("p"),)),
                                    ),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Type errors (unification, occurs check both sides, arity, unbound var, field access, TProj mismatch)
        type_error_exprs: list[Expr] = [
            App(_int_lit(), _bool_lit()),
            Lam("x", App(Var("x"), Var("x"))),
            Lam("x", App(Lam("f", App(Var("f"), Var("x"))), Lam("y", App(Var("y"), Var("x"))))),
            Var("unbound_name"),
            Var("base.missing"),
            Var("other.ok"),
            FieldAccess(_int_lit(), "a"),
            FieldAccess(Record((("a", _int_lit()),)), "missing"),
            TraitMethodCall("Eq", "eq", _int_lit(), (_int_lit(), _int_lit())),
        ]
        for idx, expr in enumerate(type_error_exprs):
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
                linker.apply_workspace_batch(
                    upserts=(ModuleDef(f"te_{idx}", imports=("base",), bindings=(BindingDef("b", expr),)),)
                )

        # Unification structural failures: TFun vs TCon, TRecord field mismatch, TCon arity, TProj mismatch, occurs check reversed
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "te_struct",
                        traits=(
                            TraitDef("U", "a", methods=(MethodSig("f", (TVar("a"), TFun(TVar("a"), TVar("a"))), TCon("Int")),)),
                            TraitDef("P", "a", assoc_types=("A",), methods=(MethodSig("g", (TProj(TVar("a"), "P", "A"),), TCon("Int")),)),
                        ),
                        impls=(TraitImpl("U", TCon("Int")), TraitImpl("P", TCon("Int"))),
                        bindings=(
                            BindingDef("b1", TraitMethodCall("U", "f", _int_lit(), (_int_lit(), _int_lit()))),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "te_rec",
                        bindings=(
                            BindingDef(
                                "b",
                                App(
                                    Lam("r", FieldAccess(Var("r"), "x")),
                                    Record((("y", _int_lit()),)),
                                ),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "te_rec2",
                        traits=(TraitDef("R", "a", methods=(MethodSig("f", (TRecord((("x", TCon("Int")),)),), TCon("Int")),)),),
                        impls=(TraitImpl("R", TCon("Int")),),
                        bindings=(
                            BindingDef("b", TraitMethodCall("R", "f", _int_lit(), (Record((("y", _int_lit()),)),))),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "te_occurs_rev",
                        traits=(TraitDef("O", "a", methods=(MethodSig("f", (TFun(TVar("a"), TCon("Int")),), TCon("Int")),)),),
                        bindings=(
                            BindingDef(
                                "b",
                                Lam("x", TraitMethodCall("O", "f", Var("x"), (Var("x"),))),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "te_tproj",
                        traits=(
                            TraitDef("P1", "a", assoc_types=("A",), methods=(MethodSig("g", (TProj(TVar("a"), "P1", "A"),), TCon("Int")),)),
                            TraitDef("P2", "a", assoc_types=("B",), methods=(MethodSig("h", (), TProj(TVar("a"), "P2", "B")),)),
                        ),
                        bindings=(
                            BindingDef(
                                "b",
                                Lam(
                                    "x",
                                    Lam(
                                        "y",
                                        TraitMethodCall("P1", "g", Var("x"), (TraitMethodCall("P2", "h", Var("y"), ()),)),
                                    ),
                                ),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "te_tproj_same",
                        traits=(
                            TraitDef(
                                "P1",
                                "a",
                                assoc_types=("A",),
                                methods=(
                                    MethodSig("g", (TProj(TVar("a"), "P1", "A"),), TCon("Int")),
                                    MethodSig("h", (), TProj(TVar("a"), "P1", "A")),
                                ),
                            ),
                        ),
                        impls=(
                            TraitImpl("P1", TCon("Int")),
                            TraitImpl("P1", TCon("Bool")),
                        ),
                        bindings=(
                            BindingDef(
                                "b",
                                TraitMethodCall("P1", "g", _int_lit(), (TraitMethodCall("P1", "h", _bool_lit(), ()),)),
                            ),
                        ),
                    ),
                )
            )

        # SCC ambiguity
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "ambig1",
                        imports=("base",),
                        bindings=(
                            BindingDef(
                                "f",
                                Lam(
                                    "x",
                                    App(
                                        Lam("_", Var("x")),
                                        Lam("y", TraitMethodCall("Eq", "eq", Var("y"), (Var("y"),))),
                                    ),
                                ),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "ambig_let",
                        imports=("base",),
                        bindings=(
                            BindingDef(
                                "f",
                                Lam(
                                    "x",
                                    Let(
                                        "g",
                                        Lam(
                                            "z",
                                            App(
                                                Lam("_", Var("z")),
                                                Lam("y", TraitMethodCall("Eq", "eq", Var("y"), (Var("y"),))),
                                            ),
                                        ),
                                        App(Var("g"), Var("x")),
                                    ),
                                ),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "ambig_scc",
                        imports=("base",),
                        bindings=(
                            BindingDef(
                                "a",
                                Lam(
                                    "x",
                                    App(
                                        Lam("_", App(Var("b"), Var("x"))),
                                        Lam("y", TraitMethodCall("Eq", "eq", Var("y"), (Var("y"),))),
                                    ),
                                ),
                            ),
                            BindingDef("b", Lam("z", App(Var("a"), Var("z")))),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "ambig_scc_cross",
                        imports=("base",),
                        bindings=(
                            BindingDef(
                                "f",
                                Lam(
                                    "x",
                                    App(
                                        Lam("_", Var("x")),
                                        App(
                                            Var("g"),
                                            Lam("y", TraitMethodCall("Eq", "eq", Var("y"), (Var("y"),))),
                                        ),
                                    ),
                                ),
                            ),
                            BindingDef("g", Lam("cb", App(Lam("_", _int_lit()), Var("f")))),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "ambig_scc_joint",
                        imports=("base",),
                        bindings=(
                            BindingDef(
                                "f",
                                Lam(
                                    "n",
                                    App(
                                        Lam("_", _int_lit()),
                                        Record((("g", Var("g")), ("n", App(Lam("k", Var("k")), _int_lit())))),
                                    ),
                                ),
                            ),
                            BindingDef(
                                "g",
                                Lam(
                                    "z",
                                    Let(
                                        "_",
                                        TraitMethodCall("Eq", "eq", Var("z"), (Var("z"),)),
                                        App(Var("f"), _int_lit()),
                                    ),
                                ),
                            ),
                        ),
                    ),
                )
            )

        # Duplicate record fields
        dup_rec = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "dup_expr",
                        bindings=(BindingDef("r", Record((("x", _int_lit()), ("x", _bool_lit())))),),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "dup_sig",
                        traits=(TraitDef("D", "a", methods=(MethodSig("m", (TCon("List", (dup_rec,)),), TFun(dup_rec, dup_rec)),)),),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "dup_impl",
                        traits=(TraitDef("D", "a", assoc_types=("T",)),),
                        impls=(
                            TraitImpl(
                                "D",
                                TProj(dup_rec, "D", "T"),
                                bounds=(TraitConstraint("D", dup_rec),),
                                assoc_bindings=(("T", dup_rec),),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            linker.resolve_trait_impl("base", "Eq", dup_rec)

        # Value restriction
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "val_rest",
                        bindings=(BindingDef("bad", App(Lam("x", Var("x")), Lam("y", Var("y")))),),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "val_rest_rec",
                        bindings=(
                            BindingDef(
                                "bad",
                                Record((("a", App(Lam("x", Var("x")), Lam("y", Var("y")))),)),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "val_rest_let",
                        bindings=(
                            BindingDef(
                                "bad",
                                Let("x", _int_lit(), App(Lam("z", Var("z")), Lam("y", Var("y")))),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "val_rest_local_exp",
                        bindings=(
                            BindingDef(
                                "bad",
                                Let(
                                    "f",
                                    App(Lam("x", Var("x")), Lam("y", Var("y"))),
                                    Record((("a", App(Var("f"), _int_lit())), ("b", App(Var("f"), _bool_lit())))),
                                ),
                            ),
                        ),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "val_rest_cs",
                        imports=("base",),
                        bindings=(
                            BindingDef(
                                "bad",
                                App(
                                    Lam("_", _int_lit()),
                                    Lam("y", TraitMethodCall("Eq", "eq", Var("y"), (Var("y"),))),
                                ),
                            ),
                        ),
                    ),
                )
            )

    def test_orphan_overlap_supertrait_and_cyclic_bound_discharge(self) -> None:
        """Verify orphan, overlap, duplicate members, supertrait cycles/entailment, and bound depth limits."""
        linker = self._linker()
        base = ModuleDef(
            "base",
            type_decls=("Wrap", "Other"),
            traits=(
                TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),
                TraitDef("Ord", "a", supertraits=("Eq",), methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),)),
                TraitDef("Deep", "a"),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Eq", TCon("Wrap", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                TraitImpl("Deep", TCon("Int")),
                TraitImpl("Deep", TCon("Wrap", (TVar("a"),)), bounds=(TraitConstraint("Deep", TVar("a")),)),
            ),
        )
        linker.register_module(base)
        linker.check_workspace()

        bad_modules = [
            # Orphan violation
            ModuleDef("orphan", imports=("base",), impls=(TraitImpl("Eq", TCon("Bool")),)),
            # Overlap violation
            ModuleDef("overlap", imports=("base",), impls=(TraitImpl("Eq", TCon("Other")), TraitImpl("Eq", TVar("x"))), type_decls=("Other",)),
            # Duplicate methods
            ModuleDef("dup_m", traits=(TraitDef("M", "a", methods=(MethodSig("f", (), TCon("Int")), MethodSig("f", (), TCon("Int")))),)),
            # Duplicate assoc_types
            ModuleDef("dup_a", traits=(TraitDef("A", "a", assoc_types=("T", "T")),)),
            # Duplicate trait name locally
            ModuleDef("dup_t", traits=(TraitDef("T", "a"), TraitDef("T", "a"))),
            # Conflicting imported trait
            ModuleDef("conf_t", imports=("base",), traits=(TraitDef("Eq", "a"),)),
            # Unknown supertrait
            ModuleDef("unk_st", traits=(TraitDef("S", "a", supertraits=("Missing",)),)),
            # Supertrait cycle
            ModuleDef(
                "cyc_st",
                traits=(
                    TraitDef("A", "a", supertraits=("B",)),
                    TraitDef("B", "a", supertraits=("A",)),
                ),
            ),
            # Unknown bound trait on impl
            ModuleDef(
                "unk_b",
                type_decls=("L",),
                traits=(TraitDef("T", "a"),),
                impls=(TraitImpl("T", TCon("L"), bounds=(TraitConstraint("NoBound", TCon("L")),)),),
            ),
            # Missing supertrait impl
            ModuleDef(
                "miss_sup",
                imports=("base",),
                type_decls=("U",),
                impls=(TraitImpl("Ord", TCon("U")),),
            ),
            # Unsatisfied supertrait bound entailment
            ModuleDef(
                "bad_entail",
                imports=("base",),
                traits=(TraitDef("MyOrd", "a", supertraits=("Eq",)),),
                impls=(
                    TraitImpl(
                        "MyOrd",
                        TCon("Wrap", (TVar("a"),)),
                    ),
                ),
            ),
        ]
        for bad in bad_modules:
            with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
                linker.apply_workspace_batch(upserts=(bad,))

        # Overlap violation: partial parameterized heads Pair(Int, a) vs Pair(b, Bool)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "partial_ov",
                        type_decls=("Pair",),
                        traits=(TraitDef("POv", "a"),),
                        impls=(
                            TraitImpl("POv", TCon("Pair", (TCon("Int"), TVar("a")))),
                            TraitImpl("POv", TCon("Pair", (TVar("b"), TCon("Bool")))),
                        ),
                    ),
                )
            )

        # Cross-module and cross-branch TraitImpl overlap
        linker.apply_workspace_batch(
            upserts=(
                ModuleDef(
                    "ov_root",
                    traits=(TraitDef("OV", "a"),),
                    impls=(TraitImpl("OV", TCon("Tok", (TVar("a"),))),),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "ov_child",
                        imports=("ov_root",),
                        type_decls=("Tok",),
                        impls=(TraitImpl("OV", TCon("Tok", (TCon("Int"),))),),
                    ),
                )
            )
        linker.apply_workspace_batch(
            upserts=(
                ModuleDef("ov_l", imports=("ov_root",), type_decls=("SharedTy",), impls=(TraitImpl("OV", TCon("SharedTy")),)),
                ModuleDef("ov_r", imports=("ov_root",), type_decls=("SharedTy",), impls=(TraitImpl("OV", TCon("SharedTy")),)),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(upserts=(ModuleDef("ov_merge", imports=("ov_l", "ov_r")),))

        # Conflicting trait across two distinct direct imports
        linker.apply_workspace_batch(
            upserts=(
                ModuleDef("t1", traits=(TraitDef("Shared", "a"),)),
                ModuleDef("t2", traits=(TraitDef("Shared", "a"),)),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(upserts=(ModuleDef("merge_t", imports=("t1", "t2")),))

        # Cyclic concrete bound discharge
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "cyc_bound",
                        traits=(TraitDef("Cyc", "a", methods=(MethodSig("run", (TVar("a"),), TCon("Int")),)),),
                        impls=(
                            TraitImpl("Cyc", TCon("Int"), bounds=(TraitConstraint("Cyc", TCon("Int")),)),
                        ),
                        bindings=(BindingDef("x", TraitMethodCall("Cyc", "run", _int_lit(), (_int_lit(),))),),
                    ),
                )
            )

        # Bounded depth 32 succeeds, depth 33 fails
        deep_32 = TCon("Int")
        for _ in range(32):
            deep_32 = TCon("Wrap", (deep_32,))
        deep_33 = TCon("Wrap", (deep_32,))

        linker.apply_workspace_batch(
            upserts=(
                ModuleDef(
                    "depth_ok",
                    imports=("base",),
                    traits=(TraitDef("UseDeep", "a", supertraits=("Deep",)),),
                    impls=(TraitImpl("UseDeep", deep_32),),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "depth_fail",
                        imports=("base",),
                        traits=(TraitDef("UseDeepFail", "a", supertraits=("Deep",)),),
                        impls=(TraitImpl("UseDeepFail", deep_33),),
                    ),
                )
            )

        # Bounded depth 32 vs 33 on TVar-headed supertrait entailment
        tvar_32: TypeTerm = TVar("a")
        for _ in range(32):
            tvar_32 = TCon("Wrap", (tvar_32,))
        tvar_33 = TCon("Wrap", (tvar_32,))
        linker.apply_workspace_batch(
            upserts=(
                ModuleDef(
                    "tvar_depth_ok",
                    imports=("base",),
                    traits=(TraitDef("SubDeepOk", "a", supertraits=("Deep",)),),
                    impls=(
                        TraitImpl(
                            "SubDeepOk",
                            tvar_32,
                            bounds=(TraitConstraint("Deep", TVar("a")),),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "tvar_depth_fail",
                        imports=("base",),
                        traits=(TraitDef("SubDeepFail", "a", supertraits=("Deep",)),),
                        impls=(
                            TraitImpl(
                                "SubDeepFail",
                                tvar_33,
                                bounds=(TraitConstraint("Deep", TVar("a")),),
                            ),
                        ),
                    ),
                )
            )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:43:17Z
# LAST_CHANGED: 2026-11-30T21:42:02Z
# CHANGES:
# - [2026-11-30T21:42:02Z] [kind:behavior] [Lines: NEW] Delta: Updated ~1 (TypeLinkerImplTest.test_orphan_overlap_supertrait_and_cyclic_bound_discharge)
# COVERAGE_AUDIT: 2026-11-30T21:42:02Z
# CROSS_QA_A_AUDIT: 2026-11-30T21:43:08Z
# CROSS_QA_B_AUDIT: 2026-11-30T21:43:17Z
# QA_AUDIT: 2026-11-30T21:42:02Z
# TEST_REQ_AUDIT: 2026-11-30T21:42:17Z
# --- END AUTOFAB METADATA ---

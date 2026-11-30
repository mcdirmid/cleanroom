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
)


def _succ_type(depth: int, base: TypeTerm) -> TypeTerm:
    """Build nested Succ[...Succ[base]...] type term of given depth."""
    curr = base
    for _ in range(depth):
        curr = TCon("Succ", (curr,))
    return curr


def _succ_expr(depth: int, base: Expr) -> Expr:
    """Build nested wrap calls producing Succ[...Succ[base]...] expression."""
    curr = base
    for _ in range(depth):
        curr = App(Var("wrap"), curr)
    return curr


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit test suite for TypeLinkerImpl incremental type checking and linking."""

    target = type_link_old_impl

    def _linker(self) -> TypeLinker:
        """Return the active TypeLinker singleton under test."""
        return self.get_singleton(TypeLinker)

    def test_register_and_query_module_state(self) -> None:  # [slug:type_link_old.register.ok] [slug:type_link_old_impl.register.init_state]
        """Verify module registration initializes unchecked state with zero recheck count."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        linker.register_module(mod_a)
        linker.check_workspace()
        mod_b = ModuleDef(module_id="b", imports=("a", "a"), bindings=(BindingDef("y", Var("x")),))
        linker.register_module(mod_b)
        self.assertEqual(set(linker.module_ids()), {"a", "b"})
        self.assertEqual(linker.get_module("a"), mod_a)
        self.assertTrue(linker.is_module_checked("a"))  # [slug:type_link_old.register.ok]
        self.assertEqual(linker.recheck_count("a"), 1)  # [slug:type_link_old.register.ok]
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int")))
        self.assertFalse(linker.is_module_checked("b"))  # [slug:type_link_old_impl.register.init_state]
        self.assertEqual(linker.recheck_count("b"), 0)  # [slug:type_link_old_impl.register.init_state]
        self.assertFalse(linker.is_module_checked("missing"))
        self.assertEqual(linker.recheck_count("missing"), 0)

    def test_register_duplicate_module_raises(self) -> None:
        """Verify duplicate module registration raises DuplicateModuleError without mutating state."""
        linker = self._linker()
        mod = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        linker.register_module(mod)
        linker.check_workspace()
        with self.assertRaises(DuplicateModuleError) as dup_ctx:  # [slug:type_link_old.register.duplicate]
            linker.register_module(ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Bool")),)))
        self.assertIn("a", str(dup_ctx.exception))
        self.assertEqual(tuple(linker.module_ids()), ("a",))
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int")))

    def test_register_self_cycle_raises(self) -> None:
        """Verify self-importing module registration raises ModuleDependencyCycleError."""
        linker = self._linker()
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.register.self_cycle]
            linker.register_module(ModuleDef(module_id="a", imports=("a",)))

    def test_register_missing_import_raises(self) -> None:
        """Verify registering module with unknown import raises MissingImportError."""
        linker = self._linker()
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.register.missing_import]
            linker.register_module(ModuleDef(module_id="b", imports=("missing",)))

    def test_update_module_invalidates_and_preserves_on_error(self) -> None:  # [slug:type_link_old.update.ok]
        """Verify valid updates invalidate dependents while invalid updates preserve prior state."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("v", Lit("Int")),))
        mod_b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("w", Var("v")),))
        mod_c = ModuleDef(module_id="c", imports=("a",), bindings=(BindingDef("u", Var("v")),))
        mod_d = ModuleDef(module_id="d", imports=("b", "c"), bindings=(BindingDef("z", Var("w")),))
        mod_unrelated = ModuleDef(module_id="unrelated", bindings=(BindingDef("k", Lit("Bool")),))
        for m in (mod_a, mod_b, mod_c, mod_d, mod_unrelated):
            linker.register_module(m)
        linker.check_workspace()

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.update.unknown]
            linker.update_module(ModuleDef(module_id="nope"))

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.update.missing_import]
            linker.update_module(ModuleDef(module_id="a", imports=("unknown_dep",)))
        self.assertTrue(linker.is_module_checked("a"))  # [slug:type_link_old_impl.update.preserve_on_error]
        self.assertTrue(linker.is_module_checked("b"))  # [slug:type_link_old_impl.update.preserve_on_error]
        self.assertTrue(linker.is_module_checked("d"))
        self.assertEqual(linker.get_module("a"), mod_a)  # [slug:type_link_old_impl.update.preserve_on_error]

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.update.cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag]
            linker.update_module(ModuleDef(module_id="a", imports=("a",)))
        self.assertTrue(linker.is_module_checked("a"))
        self.assertTrue(linker.is_module_checked("d"))

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.update.cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag]
            linker.update_module(ModuleDef(module_id="a", imports=("d",)))
        self.assertTrue(linker.is_module_checked("a"))  # [slug:type_link_old_impl.update.preserve_on_error]
        self.assertTrue(linker.is_module_checked("b"))
        self.assertTrue(linker.is_module_checked("d"))
        self.assertEqual(linker.get_module("a"), mod_a)

        updated_a = ModuleDef(module_id="a", bindings=(BindingDef("v", Lit("Bool")),))
        linker.update_module(updated_a)
        self.assertFalse(linker.is_module_checked("a"))  # [slug:type_link_old.update.ok]
        self.assertFalse(linker.is_module_checked("b"))  # [slug:type_link_old.update.ok]
        self.assertFalse(linker.is_module_checked("c"))  # [slug:type_link_old.update.ok]
        self.assertFalse(linker.is_module_checked("d"))  # [slug:type_link_old.update.ok]
        self.assertTrue(linker.is_module_checked("unrelated"))

    def test_remove_module_preconditions_and_removal(self) -> None:
        """Verify module removal checks existence and importers before deleting and resets counters."""
        linker = self._linker()
        linker.register_module(ModuleDef(module_id="a"))
        linker.register_module(ModuleDef(module_id="b", imports=("a",)))
        linker.check_workspace()
        self.assertTrue(linker.is_module_checked("b"))
        self.assertEqual(linker.recheck_count("b"), 1)

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.remove.unknown]
            linker.remove_module("missing")

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.remove.imported]
            linker.remove_module("a")

        linker.remove_module("b")
        self.assertFalse(linker.is_module_checked("b"))  # [slug:type_link_old.remove.ok]
        self.assertEqual(linker.recheck_count("b"), 0)  # [slug:type_link_old.remove.ok]
        linker.remove_module("a")
        self.assertEqual(tuple(linker.module_ids()), ())  # [slug:type_link_old.remove.ok]

    def test_hm_inference_polymorphism_records_and_imports(self) -> None:  # [slug:type_link_old.check.ok] [slug:type_link_old.query.ok]
        """Verify HM inference, let-polymorphism, records, field order, and import resolution."""
        linker = self._linker()
        mod_a = ModuleDef(
            module_id="a",
            bindings=(
                BindingDef("val", Lit("Int")),
                BindingDef("poly_id", Lam("x", Var("x"))),
            ),
        )
        mod_b = ModuleDef(
            module_id="b",
            bindings=(
                BindingDef("val", Lit("Bool")),
                BindingDef("str_val", Lit("Str")),
            ),
        )
        mod_c = ModuleDef(
            module_id="c",
            imports=("a", "b"),
            traits=(
                TraitDef(
                    name="RecFn",
                    type_param="a",
                    methods=(
                        MethodSig(
                            "accept",
                            (TRecord((("x", TCon("Int")), ("y", TCon("Bool")))),),
                            TCon("Int"),
                        ),
                    ),
                ),
            ),
            impls=(TraitImpl("RecFn", TCon("Int")),),
            bindings=(
                BindingDef("first_match", Var("val")),
                BindingDef("second_import_match", Var("str_val")),
                BindingDef("qualified_match", Var("b.val")),
                BindingDef(
                    "let_poly",
                    Let(
                        "f",
                        Lam("x", Var("x")),
                        Record((("b", App(Var("f"), Lit("Bool"))), ("a", App(Var("f"), Lit("Int"))))),
                    ),
                ),
                BindingDef(
                    "proj_field",
                    FieldAccess(Record((("y", Lit("Str")), ("x", Lit("Int")))), "x"),
                ),
                BindingDef(
                    "let_rec_access",
                    Let("r", Record((("y", Lit("Bool")), ("x", Lit("Int")))), FieldAccess(Var("r"), "x")),
                ),
                BindingDef(
                    "unify_records",
                    TraitMethodCall(
                        "RecFn",
                        "accept",
                        Lit("Int"),
                        (Record((("y", Lit("Bool")), ("x", Lit("Int")))),),
                    ),
                ),
                BindingDef(
                    "let_value_rec",
                    Let("x", Lit("Int"), Record((("v", Var("x")),))),
                ),
                BindingDef("empty_rec", Record(())),
                BindingDef(
                    "lam_shadow_bypass",
                    App(
                        Lam("val", Record((("shadowed", Var("val")), ("bypass", Var("a.val"))))),
                        Lit("Bool"),
                    ),
                ),
                BindingDef(
                    "let_shadow_bypass",
                    Let(
                        "val",
                        Lit("Str"),
                        Record((("shadowed", Var("val")), ("bypass", Var("a.val")))),
                    ),
                ),
            ),
        )
        report = linker.apply_workspace_batch((mod_a, mod_b, mod_c))
        self.assertEqual(report.checked_modules, ("a", "b", "c"))  # [slug:type_link_old.check.ok]
        self.assertEqual(linker.query_binding_type("c", "first_match"), Scheme((), TCon("Int")))  # [slug:type_link_old.query.ok]
        self.assertEqual(linker.query_binding_type("c", "second_import_match"), Scheme((), TCon("Str")))
        self.assertEqual(linker.query_binding_type("c", "qualified_match"), Scheme((), TCon("Bool")))
        self.assertEqual(linker.query_binding_type("c", "empty_rec"), Scheme((), TRecord(())))
        self.assertEqual(
            linker.query_binding_type("c", "lam_shadow_bypass"),
            Scheme((), TRecord((("bypass", TCon("Int")), ("shadowed", TCon("Bool"))))),
        )
        self.assertEqual(
            linker.query_binding_type("c", "let_shadow_bypass"),
            Scheme((), TRecord((("bypass", TCon("Int")), ("shadowed", TCon("Str"))))),
        )
        self.assertEqual(
            linker.query_binding_type("c", "let_poly"),
            Scheme((), TRecord((("a", TCon("Int")), ("b", TCon("Bool"))))),
        )
        self.assertEqual(linker.query_binding_type("c", "proj_field"), Scheme((), TCon("Int")))
        self.assertEqual(
            linker.query_binding_type("a", "poly_id"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )

    def test_query_binding_preconditions(self) -> None:
        """Verify query_binding_type rejects unknown, unchecked, and missing bindings."""
        linker = self._linker()
        linker.register_module(ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),)))
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.query.unknown_module]
            linker.query_binding_type("missing", "x")
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            linker.query_binding_type("a", "x")
        linker.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            linker.query_binding_type("a", "absent")

    def test_scc_mutual_recursion_and_joint_generalization(self) -> None:
        """Verify Tarjan SCC partitioning shares monomorphic variables and constraints jointly."""
        linker = self._linker()
        eq_trait = TraitDef(
            name="Eq",
            type_param="a",
            methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
        )
        mod = ModuleDef(
            module_id="m",
            traits=(eq_trait,),
            bindings=(
                BindingDef(
                    "f",
                    Lam(
                        "x",
                        App(
                            Lam("_", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),))),
                            App(Var("g"), Var("x")),
                        ),
                    ),
                ),
                BindingDef("g", Lam("y", App(Var("f"), Var("y")))),
            ),
        )
        linker.register_module(mod)
        linker.check_workspace()
        expected = Scheme(
            ("t0",),
            TFun(TVar("t0"), TCon("Bool")),
            (TraitConstraint("Eq", TVar("t0")),),
        )
        self.assertEqual(linker.query_binding_type("m", "f"), expected)
        self.assertEqual(linker.query_binding_type("m", "g"), expected)

    def test_type_errors_and_rollback(self) -> None:
        """Verify HM type errors, same-pass rollback, scoping, and literal validation."""
        linker = self._linker()
        good = ModuleDef(module_id="good", bindings=(BindingDef("ok", Lit("Int")),))
        linker.register_module(good)
        linker.check_workspace()

        # Same-pass rollback: unchecked valid upstream module 'up' + failing downstream 'bad_down'
        mod_up_v1 = ModuleDef(module_id="up", bindings=(BindingDef("u", Lit("Int")),))
        linker.register_module(mod_up_v1)
        linker.check_workspace()
        mod_up_v2 = ModuleDef(module_id="up", bindings=(BindingDef("u", Lit("Bool")),))
        linker.update_module(mod_up_v2)
        mod_down = ModuleDef(
            module_id="bad_down",
            imports=("up",),
            bindings=(BindingDef("d", App(Var("u"), Lit("Int"))),),
        )
        linker.register_module(mod_down)
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old_impl.check.rollback_on_error]
            linker.check_workspace()
        self.assertFalse(linker.is_module_checked("up"))  # [slug:type_link_old_impl.check.rollback_on_error]
        self.assertEqual(linker.recheck_count("up"), 1)  # [slug:type_link_old_impl.check.rollback_on_error]
        linker.remove_module("bad_down")

        # Also verify fresh unchecked 'fresh_up' stays unchecked with recheck_count 0 on same-pass failure
        linker.register_module(ModuleDef(module_id="fresh_up", bindings=(BindingDef("fu", Lit("Int")),)))
        linker.register_module(
            ModuleDef(
                module_id="bad_down2",
                imports=("fresh_up",),
                bindings=(BindingDef("d", App(Var("fu"), Lit("Int"))),),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old_impl.check.rollback_on_error]
            linker.check_workspace()
        self.assertFalse(linker.is_module_checked("fresh_up"))  # [slug:type_link_old_impl.check.rollback_on_error]
        self.assertEqual(linker.recheck_count("fresh_up"), 0)  # [slug:type_link_old_impl.check.rollback_on_error]
        linker.remove_module("bad_down2")
        linker.remove_module("fresh_up")

        # Transitive-only import binding reference (bare and qualified) must fail
        linker.register_module(ModuleDef(module_id="mid", imports=("good",)))
        linker.check_workspace()
        for trans_ref in ("ok", "good.ok"):
            linker.register_module(
                ModuleDef(module_id="bad", imports=("mid",), bindings=(BindingDef("b", Var(trans_ref)),))
            )
            with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
                linker.check_workspace()
            linker.remove_module("bad")
        linker.remove_module("mid")
        linker.remove_module("up")

        bad_cases = [
            ModuleDef(module_id="bad", bindings=(BindingDef("b", Lit("Float")),)),
            ModuleDef(module_id="bad", bindings=(BindingDef("b", Var("nope")),)),
            ModuleDef(module_id="bad", bindings=(BindingDef("b", Var("good.nope")),)),
            ModuleDef(module_id="bad", bindings=(BindingDef("b", App(Lit("Int"), Lit("Int"))),)),
            ModuleDef(module_id="bad", bindings=(BindingDef("b", Lam("x", App(Var("x"), Var("x")))),)),
            ModuleDef(module_id="bad", bindings=(BindingDef("b", Lam("x", App(App(Var("x"), Lit("Int")), App(Var("x"), Lit("Bool"))))),)),
            ModuleDef(module_id="bad", bindings=(BindingDef("b", FieldAccess(Lit("Int"), "x")),)),
            ModuleDef(module_id="bad", bindings=(BindingDef("b", FieldAccess(Record((("a", Lit("Int")),)), "missing")),)),
            ModuleDef(
                module_id="bad",
                bindings=(
                    BindingDef(
                        "b",
                        App(
                            Lam("f", App(Var("f"), Record((("a", Lit("Int")),)))),
                            Lam("r", FieldAccess(Var("r"), "b")),
                        ),
                    ),
                ),
            ),
            ModuleDef(
                module_id="bad",
                bindings=(
                    BindingDef(
                        "b",
                        Let(
                            "expansive",
                            App(Lam("z", Var("z")), Lam("w", Var("w"))),
                            Record((("i", App(Var("expansive"), Lit("Int"))), ("s", App(Var("expansive"), Lit("Bool"))))),
                        ),
                    ),
                ),
            ),
        ]
        for bad_mod in bad_cases:
            linker.register_module(bad_mod)
            with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error] [slug:type_link_old_impl.check.rollback_on_error]
                linker.check_workspace()
            linker.remove_module("bad")

        self.assertEqual(linker.recheck_count("good"), 1)  # [slug:type_link_old_impl.check.rollback_on_error]
        self.assertEqual(linker.query_binding_type("good", "ok"), Scheme((), TCon("Int")))

    def test_value_restriction_and_duplicate_record_fields(self) -> None:
        """Verify value restriction on expansive bindings and duplicate record field errors."""
        linker = self._linker()
        vr_trait = TraitDef(
            name="AnyT",
            type_param="a",
            methods=(MethodSig("mk", (), TVar("b")),),
        )
        vr_bad_cases = [
            ModuleDef(
                module_id="vr_bad",
                bindings=(BindingDef("poly_app", App(Lam("x", Var("x")), Lam("y", Var("y")))),),
            ),
            ModuleDef(
                module_id="vr_bad",
                bindings=(
                    BindingDef(
                        "poly_rec",
                        Record((("a", Lit("Int")), ("b", App(Lam("x", Var("x")), Lam("y", Var("y")))))),
                    ),
                ),
            ),
            ModuleDef(
                module_id="vr_bad",
                bindings=(
                    BindingDef(
                        "poly_fa",
                        FieldAccess(Record((("f", Lam("x", Var("x"))),)), "f"),
                    ),
                ),
            ),
            ModuleDef(
                module_id="vr_bad",
                traits=(vr_trait,),
                impls=(TraitImpl("AnyT", TCon("Int")),),
                bindings=(
                    BindingDef("poly_call", TraitMethodCall("AnyT", "mk", Lit("Int"), ())),
                ),
            ),
            ModuleDef(
                module_id="vr_bad",
                bindings=(
                    BindingDef(
                        "poly_let_val",
                        Let("x", App(Lam("a", Var("a")), Lam("b", Var("b"))), Var("x")),
                    ),
                ),
            ),
            ModuleDef(
                module_id="vr_bad",
                bindings=(
                    BindingDef(
                        "poly_let_body",
                        Let("x", Lam("a", Var("a")), App(Var("x"), Lam("b", Var("b")))),
                    ),
                ),
            ),
        ]
        for vr_mod in vr_bad_cases:
            linker.register_module(vr_mod)
            with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.value_restriction]
                linker.check_workspace()
            linker.remove_module("vr_bad")

        linker.register_module(
            ModuleDef(
                module_id="vr_ok",
                bindings=(
                    BindingDef("val_rec", Record((("id", Lam("x", Var("x"))),))),
                    BindingDef("val_let", Let("id", Lam("x", Var("x")), Var("id"))),
                ),
            )
        )
        linker.check_workspace()
        self.assertEqual(
            linker.query_binding_type("vr_ok", "val_rec"),
            Scheme(("t0",), TRecord((("id", TFun(TVar("t0"), TVar("t0"))),))),
        )
        self.assertEqual(
            linker.query_binding_type("vr_ok", "val_let"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        linker.remove_module("vr_ok")

        linker.register_module(
            ModuleDef(
                module_id="dup_expr",
                bindings=(BindingDef("r", Record((("a", Lit("Int")), ("a", Lit("Bool"))))),),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.duplicate_record_fields]
            linker.check_workspace()
        linker.remove_module("dup_expr")

        bad_rec = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        linker.register_module(
            ModuleDef(
                module_id="dup_trait",
                traits=(
                    TraitDef(
                        name="BadT",
                        type_param="a",
                        methods=(MethodSig("m", (bad_rec,), TCon("Int")),),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
            linker.check_workspace()
        linker.remove_module("dup_trait")

        for dup_impl in (
            TraitImpl(trait_name="T", head=TFun(bad_rec, TCon("Int"))),
            TraitImpl(trait_name="T", head=TCon("Int"), bounds=(TraitConstraint("T", bad_rec),)),
            TraitImpl(trait_name="T", head=TCon("Int"), assoc_bindings=(("Item", bad_rec),)),
        ):
            linker.register_module(
                ModuleDef(
                    module_id="dup_impl",
                    traits=(TraitDef(name="T", type_param="a", assoc_types=("Item",)),),
                    impls=(dup_impl,),
                )
            )
            with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
                linker.check_workspace()
            linker.remove_module("dup_impl")

        linker.register_module(
            ModuleDef(
                module_id="ok_t",
                traits=(TraitDef(name="T", type_param="a"),),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.duplicate_record_fields]
            linker.resolve_trait_impl("ok_t", "T", TCon("Box", (bad_rec,)))
        linker.remove_module("ok_t")

    def test_trait_coherence_orphan_overlap_supertraits_and_resolve(self) -> None:  # [slug:type_link_old_impl.inv.coherence] [slug:type_link_old.resolve.ok]
        """Verify trait coherence, orphan rules, overlap detection, supertrait entailment, and resolution."""
        linker = self._linker()
        base = ModuleDef(
            module_id="base",
            type_decls=("Box",),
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
            ),
            impls=(
                TraitImpl(trait_name="Eq", head=TCon("Int")),
                TraitImpl(trait_name="Ord", head=TCon("Int")),
                TraitImpl(
                    trait_name="Eq",
                    head=TCon("Box", (TVar("x"),)),
                    bounds=(TraitConstraint("Eq", TVar("x")),),
                ),
                TraitImpl(
                    trait_name="Ord",
                    head=TCon("Box", (TVar("x"),)),
                    bounds=(TraitConstraint("Ord", TVar("x")),),
                ),
            ),
            bindings=(
                BindingDef(
                    "subsumed",
                    Lam(
                        "x",
                        Let(
                            "_",
                            TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)),
                            TraitMethodCall("Ord", "cmp", Var("x"), (Var("x"),)),
                        ),
                    ),
                ),
                BindingDef("check_int", TraitMethodCall("Ord", "cmp", Lit("Int"), (Lit("Int"),))),
            ),
        )
        mod_trans_impl = ModuleDef(
            module_id="trans_impl",
            imports=("base",),
            type_decls=("LocalM",),
            impls=(TraitImpl(trait_name="Eq", head=TCon("LocalM")),),
        )
        mod_mid = ModuleDef(module_id="mid", imports=("trans_impl",))
        mod_client = ModuleDef(module_id="client", imports=("base", "mid"))
        mod_indirect_only = ModuleDef(module_id="indirect_only", imports=("mid",))
        linker.apply_workspace_batch((base, mod_trans_impl, mod_mid, mod_client, mod_indirect_only))
        self.assertEqual(
            linker.query_binding_type("base", "subsumed"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("Ord", TVar("t0")),)),
        )

        # Resolve trait impl preconditions and success (including transitive impl and shared TVar name)
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.resolve.unknown_module]
            linker.resolve_trait_impl("missing", "Eq", TCon("Int"))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("base", "UnknownTrait", TCon("Int"))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("indirect_only", "Eq", TCon("Int"))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("base", "Eq", TCon("Bool"))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("base", "Eq", TVar("a"))
        resolved = linker.resolve_trait_impl("base", "Eq", TCon("Box", (TCon("Int"),)))
        self.assertEqual(resolved.head, TCon("Box", (TVar("x"),)))  # [slug:type_link_old.resolve.ok]
        resolved_shared_var = linker.resolve_trait_impl("base", "Eq", TCon("Box", (TCon("Box", (TVar("x"),)),)))
        self.assertEqual(resolved_shared_var.head, TCon("Box", (TVar("x"),)))  # [slug:type_link_old.resolve.ok]
        resolved_trans = linker.resolve_trait_impl("client", "Eq", TCon("LocalM"))
        self.assertEqual(resolved_trans.head, TCon("LocalM"))  # [slug:type_link_old.resolve.ok]

        # Test orphan, overlap, duplicate methods/assoc, supertrait cycle, and entailment failures
        invalid_modules = [
            # Orphan impls: foreign trait + foreign primitive, TVar, TFun, TRecord, ImportedTCon[LocalTCon]
            ModuleDef(module_id="bad", imports=("base",), impls=(TraitImpl("Eq", TCon("Bool")),)),
            ModuleDef(module_id="bad", imports=("base",), impls=(TraitImpl("Eq", TVar("a")),)),
            ModuleDef(
                module_id="bad",
                imports=("base",),
                type_decls=("Local",),
                impls=(TraitImpl("Eq", TFun(TCon("Local"), TCon("Int"))),),
            ),
            ModuleDef(
                module_id="bad",
                imports=("base",),
                type_decls=("Local",),
                impls=(TraitImpl("Eq", TRecord((("x", TCon("Local")),))),),
            ),
            ModuleDef(
                module_id="bad",
                imports=("base",),
                type_decls=("Local",),
                impls=(TraitImpl("Eq", TCon("Box", (TCon("Local"),))),),
            ),
            # Overlap with imported Eq[Int] and non-identical overlapping head Box[Int] vs Box[x]
            ModuleDef(module_id="bad", imports=("base",), type_decls=("Int",), impls=(TraitImpl("Eq", TCon("Int")),)),
            ModuleDef(module_id="bad", imports=("base",), type_decls=("Box",), impls=(TraitImpl("Eq", TCon("Box", (TCon("Int"),))),)),
            # Duplicate methods on TraitDef
            ModuleDef(
                module_id="bad",
                traits=(
                    TraitDef(
                        name="DupM",
                        type_param="a",
                        methods=(
                            MethodSig("m", (), TCon("Int")),
                            MethodSig("m", (), TCon("Int")),
                        ),
                    ),
                ),
            ),
            # Duplicate assoc_types on TraitDef
            ModuleDef(
                module_id="bad",
                traits=(TraitDef(name="DupA", type_param="a", assoc_types=("X", "X")),),
            ),
            # Supertrait cycle
            ModuleDef(
                module_id="bad",
                traits=(
                    TraitDef(name="S1", type_param="a", supertraits=("S2",)),
                    TraitDef(name="S2", type_param="a", supertraits=("S1",)),
                ),
            ),
            # Unknown supertrait
            ModuleDef(
                module_id="bad",
                traits=(TraitDef(name="S1", type_param="a", supertraits=("Missing",)),),
            ),
            # Missing supertrait impl
            ModuleDef(
                module_id="bad",
                imports=("base",),
                type_decls=("MyT",),
                impls=(TraitImpl("Ord", TCon("MyT")),),
            ),
            # Bounded supertrait entailment failure (Eq[Box[y]] requires Eq[y], Ord[Box[x]] has no bounds)
            ModuleDef(
                module_id="bad",
                imports=("base",),
                type_decls=("Pair",),
                impls=(
                    TraitImpl("Eq", TCon("Pair", (TVar("y"),)), bounds=(TraitConstraint("Eq", TVar("y")),)),
                    TraitImpl("Ord", TCon("Pair", (TVar("x"),)), bounds=()),
                ),
            ),
            # Unknown trait in impl
            ModuleDef(module_id="bad", impls=(TraitImpl("NoSuch", TCon("Int")),)),
            # Unknown bound trait in impl
            ModuleDef(
                module_id="bad",
                traits=(TraitDef(name="LT", type_param="a"),),
                impls=(TraitImpl("LT", TCon("Int"), bounds=(TraitConstraint("NoSuch", TCon("Int")),)),),
            ),
            # Duplicate visible trait definition
            ModuleDef(module_id="bad", imports=("base",), traits=(TraitDef(name="Eq", type_param="a"),)),
        ]
        for bad_mod in invalid_modules:
            linker.register_module(bad_mod)
            with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
                linker.check_workspace()
            linker.remove_module("bad")

        # Colliding impls merged across a diamond import (d -> left, right; left -> base; right -> base)
        linker.register_module(
            ModuleDef(
                module_id="d_left",
                imports=("base",),
                type_decls=("Shared",),
                impls=(TraitImpl("Eq", TCon("Shared")),),
            )
        )
        linker.register_module(
            ModuleDef(
                module_id="d_right",
                imports=("base",),
                type_decls=("Shared",),
                impls=(TraitImpl("Eq", TCon("Shared")),),
            )
        )
        linker.register_module(ModuleDef(module_id="d_top", imports=("d_left", "d_right")))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            linker.check_workspace()
        linker.remove_module("d_top")
        linker.remove_module("d_left")
        linker.remove_module("d_right")

        # TraitMethodCall on a transitively-imported non-visible trait_name
        linker.register_module(
            ModuleDef(
                module_id="trans_call_err",
                imports=("indirect_only",),
                bindings=(BindingDef("c", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Int"),))),),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error]
            linker.check_workspace()

    def test_assoc_projection_ambiguity_and_bound_discharge_limits(self) -> None:
        """Verify TProj reduction, unnormalized TProj unification, ambiguity, and depth 32 limit."""
        linker = self._linker()
        iter_trait = TraitDef(
            name="Iter",
            type_param="s",
            assoc_types=("Item",),
            methods=(MethodSig("next", (TVar("b"),), TProj(TVar("s"), "Iter", "Item")),),
        )
        peano_trait = TraitDef(
            name="Peano",
            type_param="a",
            methods=(MethodSig("check", (), TCon("Int")),),
        )
        mod = ModuleDef(
            module_id="m",
            type_decls=("Zero", "Succ", "Box", "Cyc"),
            traits=(iter_trait, peano_trait),
            impls=(
                TraitImpl("Iter", TCon("Box", (TVar("x"),)), assoc_bindings=(("Item", TVar("x")),)),
                TraitImpl("Iter", TCon("Cyc"), assoc_bindings=(("Item", TProj(TCon("Cyc"), "Iter", "Item")),)),
                TraitImpl("Peano", TCon("Zero")),
                TraitImpl("Peano", TCon("Succ", (TVar("n"),)), bounds=(TraitConstraint("Peano", TVar("n")),)),
            ),
            bindings=(
                BindingDef("wrap", Lam("x", Var("x"))),
                BindingDef("mk_box", Lam("x", Var("x"))),
                BindingDef(
                    "proj_call",
                    Lam("b", TraitMethodCall("Iter", "next", Var("b"), (Lit("Int"),))),
                ),
                BindingDef(
                    "unify_proj",
                    Lam(
                        "x",
                        Let(
                            "p1",
                            TraitMethodCall("Iter", "next", Var("x"), (Lit("Int"),)),
                            Let(
                                "p2",
                                TraitMethodCall("Iter", "next", Var("x"), (Lit("Bool"),)),
                                App(App(Lam("a", Lam("b", Var("a"))), Var("p1")), Var("p2")),
                            ),
                        ),
                    ),
                ),
                BindingDef("zero_val", Lit("Int")),
            ),
        )
        # Use TCon("Succ", ...) via a wrapper function typed as a -> Succ[a] using a trait method
        succ_trait = TraitDef(
            name="WrapSucc",
            type_param="a",
            methods=(MethodSig("succ", (), TCon("Succ", (TVar("a"),))),),
        )
        zero_trait = TraitDef(
            name="MkZero",
            type_param="a",
            methods=(MethodSig("zero", (), TCon("Zero")),),
        )
        mod_depth = ModuleDef(
            module_id="depth_ok",
            type_decls=("Zero", "Succ"),
            traits=(peano_trait, succ_trait, zero_trait),
            impls=(
                TraitImpl("Peano", TCon("Zero")),
                TraitImpl("Peano", TCon("Succ", (TVar("n"),)), bounds=(TraitConstraint("Peano", TVar("n")),)),
                TraitImpl("WrapSucc", TVar("a")),
                TraitImpl("MkZero", TVar("a")),
            ),
            bindings=(
                BindingDef("z", TraitMethodCall("MkZero", "zero", Lit("Int"), ())),
                BindingDef("wrap", Lam("x", TraitMethodCall("WrapSucc", "succ", Var("x"), ()))),
                BindingDef("ok_32", TraitMethodCall("Peano", "check", _succ_expr(32, Var("z")), ())),
            ),
        )
        linker.register_module(mod)
        linker.register_module(mod_depth)
        linker.check_workspace()
        self.assertEqual(linker.query_binding_type("depth_ok", "ok_32"), Scheme((), TCon("Int")))
        expected_proj = Scheme(
            ("t0",),
            TFun(TVar("t0"), TProj(TVar("t0"), "Iter", "Item")),
            (TraitConstraint("Iter", TVar("t0")),),
        )
        self.assertEqual(linker.query_binding_type("m", "proj_call"), expected_proj)
        self.assertEqual(linker.query_binding_type("m", "unify_proj"), expected_proj)

        # Depth 33 (> 32) raises TraitCoherenceError
        linker.register_module(
            ModuleDef(
                module_id="depth_33",
                imports=("depth_ok",),
                bindings=(BindingDef("fail_33", TraitMethodCall("Peano", "check", _succ_expr(33, Var("z")), ())),),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.cyclic_bound_discharge]
            linker.check_workspace()
        linker.remove_module("depth_33")

        # Direct bound cycle raises TraitCoherenceError
        linker.register_module(
            ModuleDef(
                module_id="cyc_bound",
                traits=(TraitDef(name="Loop", type_param="a", methods=(MethodSig("go", (), TCon("Int")),)),),
                impls=(TraitImpl("Loop", TCon("Int"), bounds=(TraitConstraint("Loop", TCon("Int")),)),),
                bindings=(BindingDef("run", TraitMethodCall("Loop", "go", Lit("Int"), ())),),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.cyclic_bound_discharge]
            linker.check_workspace()
        linker.remove_module("cyc_bound")

        # Ambiguity in binding and in let-binding
        ambig_cases = [
            ModuleDef(
                module_id="amb",
                imports=("depth_ok",),
                traits=(
                    TraitDef(
                        name="WrapT",
                        type_param="a",
                        methods=(MethodSig("w", (), TCon("Int")),),
                    ),
                ),
                impls=(
                    TraitImpl(
                        "WrapT",
                        TFun(TVar("x"), TVar("x")),
                        bounds=(TraitConstraint("Peano", TVar("x")),),
                    ),
                ),
                bindings=(
                    BindingDef("poly_id", Lam("p", Var("p"))),
                    BindingDef(
                        "bad",
                        Let(
                            "amb_let",
                            Lam(
                                "u",
                                Let(
                                    "_",
                                    TraitMethodCall("WrapT", "w", Var("poly_id"), ()),
                                    Lit("Int"),
                                ),
                            ),
                            Lit("Int"),
                        ),
                    ),
                ),
            ),
            ModuleDef(
                module_id="amb",
                imports=("depth_ok",),
                bindings=(
                    BindingDef(
                        "bad",
                        App(
                            Lam("_", Lit("Int")),
                            Lam("x", TraitMethodCall("Peano", "check", Var("x"), ())),
                        ),
                    ),
                ),
            ),
            # Ambiguity across a mutually recursive binding SCC
            ModuleDef(
                module_id="amb",
                imports=("depth_ok",),
                bindings=(
                    BindingDef(
                        "amb_f",
                        Lam(
                            "y",
                            App(
                                Lam(
                                    "_",
                                    App(
                                        Lam("_", Lit("Int")),
                                        Lam("x", TraitMethodCall("Peano", "check", Var("x"), ())),
                                    ),
                                ),
                                App(Var("amb_g"), Var("y")),
                            ),
                        ),
                    ),
                    BindingDef("amb_g", Lam("z", App(Var("amb_f"), Var("z")))),
                ),
            ),
        ]
        for amb in ambig_cases:
            linker.register_module(amb)
            with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.scc_ambiguity]
                linker.check_workspace()
            linker.remove_module("amb")

        # TraitMethodCall errors: unknown trait, unknown method, wrong arg count, non-TVar constraint failure
        call_err_cases = [
            (
                ModuleDef(
                    module_id="ce",
                    bindings=(BindingDef("b", TraitMethodCall("UnknownT", "m", Lit("Int"), ())),),
                ),
                TraitCoherenceError,
            ),
            (
                ModuleDef(
                    module_id="ce",
                    traits=(TraitDef(name="T", type_param="a", methods=(MethodSig("m", (), TCon("Int")),)),),
                    bindings=(BindingDef("b", TraitMethodCall("T", "missing_m", Lit("Int"), ())),),
                ),
                TraitCoherenceError,
            ),
            (
                ModuleDef(
                    module_id="ce",
                    traits=(TraitDef(name="T", type_param="a", methods=(MethodSig("m", (), TCon("Int")),)),),
                    bindings=(BindingDef("b", TraitMethodCall("T", "m", Lit("Int"), ())),),
                ),
                TraitCoherenceError,
            ),
            (
                ModuleDef(
                    module_id="ce",
                    traits=(TraitDef(name="T", type_param="a", methods=(MethodSig("m", (TVar("a"),), TCon("Int")),)),),
                    impls=(TraitImpl("T", TCon("Int")),),
                    bindings=(BindingDef("b", TraitMethodCall("T", "m", Lit("Int"), ())),),
                ),
                TypeCheckError,
            ),
        ]
        for ce_mod, err_cls in call_err_cases:
            linker.register_module(ce_mod)
            with self.assertRaises(err_cls):  # [slug:type_link_old.check.coherence_error]
                linker.check_workspace()
            linker.remove_module("ce")

    def test_early_cutoff_and_atomic_batch(self) -> None:
        """Verify early cutoff skips unchanged downstream modules and batch operations are atomic."""
        linker = self._linker()
        empty_ws_report = linker.apply_workspace_batch(())
        self.assertEqual(empty_ws_report.checked_modules, ())  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(empty_ws_report.skipped_modules, ())  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(empty_ws_report.total_bindings, 0)  # [slug:type_link_old.batch.commit_ok]

        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("f", Lam("x", Var("x"))),))
        mod_b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("g", Lam("y", App(Var("f"), Lit("Int")))),))
        mod_c = ModuleDef(module_id="c", imports=("b",), bindings=(BindingDef("h", Var("g")),))
        linker.register_module(mod_a)
        linker.register_module(mod_b)
        linker.register_module(mod_c)

        r1 = linker.check_workspace()
        self.assertEqual(r1.checked_modules, ("a", "b", "c"))
        self.assertEqual(r1.total_bindings, 3)

        # Empty batch returns checked_modules=() and all certified modules in skipped_modules
        empty_report = linker.apply_workspace_batch(())
        self.assertEqual(empty_report.checked_modules, ())  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(empty_report.skipped_modules, ("a", "b", "c"))  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(empty_report.total_bindings, 3)  # [slug:type_link_old.check.ok]

        # Body change preserving alpha-equivalent signature triggers early cutoff
        mod_a_same_sig = ModuleDef(
            module_id="a",
            bindings=(BindingDef("f", Let("id2", Lam("z", Var("z")), Var("id2"))),),
        )
        linker.update_module(mod_a_same_sig)
        r2 = linker.check_workspace()
        self.assertEqual(r2.checked_modules, ("a",))  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(r2.skipped_modules, ("b", "c"))  # [slug:type_link_old.check.early_cutoff]
        self.assertEqual(r2.total_bindings, 3)  # [slug:type_link_old.check.ok]
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.recheck_count("c"), 1)

        # Signature change in a causes b to recheck, but b still exports Int so c is skipped!
        mod_a_new_sig = ModuleDef(module_id="a", bindings=(BindingDef("f", Lam("x", Lit("Int"))),))
        linker.update_module(mod_a_new_sig)
        r3 = linker.check_workspace()
        self.assertEqual(r3.checked_modules, ("a", "b"))
        self.assertEqual(r3.skipped_modules, ("c",))
        self.assertEqual(r3.total_bindings, 3)  # [slug:type_link_old.check.ok]
        self.assertEqual(linker.recheck_count("c"), 1)

        # TraitImpl addition in a invalidates b and c
        mod_a_with_trait = ModuleDef(
            module_id="a",
            traits=(TraitDef(name="Show", type_param="a"),),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("f", Lam("x", Lit("Int"))),),
        )
        linker.update_module(mod_a_with_trait)
        r4 = linker.check_workspace()
        self.assertEqual(r4.checked_modules, ("a", "b", "c"))
        self.assertEqual(r4.total_bindings, 3)  # [slug:type_link_old.check.ok]

        # Batch errors leave live state unchanged (including multi-op batches with valid upserts/removals)
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.batch.removal_error]
            linker.apply_workspace_batch((), removals=("nonexistent",))
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.removal_error]
            linker.apply_workspace_batch((), removals=("a",))
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.missing_import]
            linker.apply_workspace_batch((ModuleDef(module_id="d", imports=("nope",)),))
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.missing_import]
            linker.apply_workspace_batch(
                upserts=(ModuleDef(module_id="d", imports=("c",)),),
                removals=("c",),
            )
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.batch.cycle]
            linker.apply_workspace_batch((ModuleDef(module_id="a", imports=("c",)),))
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.batch.cycle]
            linker.apply_workspace_batch(
                (
                    ModuleDef(module_id="x", imports=("y",)),
                    ModuleDef(module_id="y", imports=("x",)),
                )
            )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.batch.coherence_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(module_id="a", bindings=(BindingDef("f", Lam("x", Lit("Bool"))),)),
                    ModuleDef(module_id="d", impls=(TraitImpl("Missing", TCon("Int")),)),
                ),
                removals=("c",),
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.batch.type_error]
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(module_id="a", bindings=(BindingDef("f", Lam("x", Lit("Bool"))),)),
                    ModuleDef(module_id="d", bindings=(BindingDef("x", Var("unbound")),)),
                ),
                removals=("c",),
            )
        self.assertEqual(set(linker.module_ids()), {"a", "b", "c"})  # [slug:type_link_old_impl.batch.staged_atomicity]
        self.assertTrue(linker.is_module_checked("c"))  # [slug:type_link_old_impl.batch.staged_atomicity]
        self.assertEqual(linker.recheck_count("a"), 4)  # [slug:type_link_old_impl.batch.staged_atomicity]
        self.assertEqual(linker.query_binding_type("a", "f"), Scheme(("t0",), TFun(TVar("t0"), TCon("Int"))))  # [slug:type_link_old_impl.batch.staged_atomicity]

        # Removing and upserting the same module_id resets recheck_count to 1 and rechecks dependents
        r5 = linker.apply_workspace_batch(upserts=(mod_a_with_trait,), removals=("a",))
        self.assertEqual(linker.recheck_count("a"), 1)  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(r5.checked_modules, ("a", "b", "c"))  # [slug:type_link_old.batch.commit_ok]

        # Simultaneous removal of module while updating dependent to drop the import
        r6 = linker.apply_workspace_batch(
            upserts=(ModuleDef(module_id="c", imports=(), bindings=(BindingDef("h", Lit("Bool")),)),),
            removals=("b",),
        )
        self.assertEqual(set(linker.module_ids()), {"a", "c"})  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(r6.checked_modules, ("c",))
        self.assertEqual(r6.skipped_modules, ("a",))
        self.assertEqual(r6.total_bindings, 2)

        # Reordering ModuleDef.imports disables early cutoff and changes bare import resolution
        mod_x = ModuleDef(module_id="x", bindings=(BindingDef("k", Lit("Int")),))
        mod_y = ModuleDef(module_id="y", bindings=(BindingDef("k", Lit("Bool")),))
        mod_z = ModuleDef(module_id="z", imports=("x", "y"), bindings=(BindingDef("picked", Var("k")),))
        mod_w = ModuleDef(module_id="w", imports=("z",), bindings=(BindingDef("used", Var("picked")),))
        linker.apply_workspace_batch((mod_x, mod_y, mod_z, mod_w))
        linker.update_module(ModuleDef(module_id="z", imports=("y", "x"), bindings=(BindingDef("picked", Var("k")),)))
        r_reordered = linker.check_workspace()
        self.assertEqual(r_reordered.checked_modules, ("z", "w"))  # [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(linker.query_binding_type("w", "used"), Scheme((), TCon("Bool")))

    def test_extended_unification_patterns_projections_and_closures(self) -> None:
        """Verify pattern matching across type constructors, diamond closures, and edge unification cases."""
        linker = self._linker()
        # Diamond import closure (d -> b, c; b -> z; c -> z) plus multi-branch cycle detection
        mod_z = ModuleDef(module_id="z", type_decls=("Box", "Pair", "Cyc"))
        mod_b = ModuleDef(
            module_id="b",
            imports=("z",),
            traits=(
                TraitDef(name="T1", type_param="a", methods=(MethodSig("m1", (), TCon("Int")),)),
                TraitDef(name="T2", type_param="a", supertraits=("T1",), methods=(MethodSig("m2", (), TCon("Int")),)),
                TraitDef(
                    name="T3",
                    type_param="a",
                    supertraits=("T2",),
                    methods=(MethodSig("m3", (), TCon("Int")),),
                ),
                TraitDef(
                    name="T2b",
                    type_param="a",
                    supertraits=("T1",),
                    methods=(MethodSig("m2b", (), TCon("Int")),),
                ),
                TraitDef(
                    name="T4",
                    type_param="a",
                    supertraits=("T2", "T2b"),
                    methods=(MethodSig("m4", (), TCon("Int")),),
                ),
                TraitDef(
                    name="Iter",
                    type_param="s",
                    assoc_types=("Item",),
                    methods=(
                        MethodSig("item", (), TProj(TVar("s"), "Iter", "Item")),
                    ),
                ),
                TraitDef(
                    name="Pat",
                    type_param="a",
                    methods=(MethodSig("p", (), TCon("Int")),),
                ),
                TraitDef(
                    name="CheckProj",
                    type_param="a",
                    assoc_types=("Out",),
                    methods=(MethodSig("eq_proj", (TProj(TVar("a"), "Iter", "Item"),), TCon("Int")),),
                ),
                TraitDef(
                    name="Mk",
                    type_param="a",
                    methods=(
                        MethodSig("mk_box", (), TCon("Box", (TCon("Int"),))),
                        MethodSig("mk_cyc", (), TCon("Cyc")),
                        MethodSig("mk_bool_item", (), TProj(TCon("Bool"), "Iter", "Item")),
                        MethodSig("mk_pair_same", (), TCon("Pair", (TCon("Int"), TCon("Int")))),
                        MethodSig("mk_pair_diff", (), TCon("Pair", (TCon("Int"), TCon("Bool")))),
                        MethodSig("mk_proj", (), TProj(TCon("Int"), "Iter", "Item")),
                        MethodSig("id_int", (TCon("Int"),), TCon("Int")),
                    ),
                ),
            ),
            impls=(
                TraitImpl("T1", TCon("Int")),
                TraitImpl("T2", TCon("Int")),
                TraitImpl("T2b", TCon("Int")),
                TraitImpl("T3", TCon("Int")),
                TraitImpl("T4", TCon("Int")),
                TraitImpl("T1", TCon("Box", (TVar("x"),)), bounds=(TraitConstraint("T1", TVar("x")),)),
                TraitImpl("T2", TCon("Box", (TVar("x"),)), bounds=(TraitConstraint("T1", TVar("x")),)),
                TraitImpl("Iter", TCon("Box", (TCon("Int"),)), assoc_bindings=(("Other", TCon("Bool")), ("Item", TCon("Str")))),
                TraitImpl("Iter", TCon("Cyc"), assoc_bindings=(("Item", TProj(TCon("Cyc"), "Iter", "Item")),)),
                TraitImpl("Iter", TCon("Bool"), assoc_bindings=(("WrongAssoc", TCon("Int")),)),
                TraitImpl("Pat", TCon("Pair", (TVar("x"), TVar("x")))),
                TraitImpl("Pat", TFun(TCon("Int"), TCon("Bool"))),
                TraitImpl("Pat", TRecord((("a", TCon("Int")), ("b", TVar("x"))))),
                TraitImpl("Pat", TProj(TCon("Int"), "Iter", "Item")),
                TraitImpl("CheckProj", TVar("a")),
                TraitImpl("Mk", TCon("Int")),
            ),
        )
        mod_c = ModuleDef(module_id="c", imports=("z",))
        mod_d = ModuleDef(
            module_id="d",
            imports=("b", "c"),
            bindings=(
                BindingDef(
                    "proj_box_item",
                    TraitMethodCall("Iter", "item", TraitMethodCall("Mk", "mk_box", Lit("Int"), ()), ()),
                ),
                BindingDef(
                    "proj_cyc_item",
                    TraitMethodCall("Iter", "item", TraitMethodCall("Mk", "mk_cyc", Lit("Int"), ()), ()),
                ),
                BindingDef(
                    "proj_bool_item",
                    TraitMethodCall("Mk", "mk_bool_item", Lit("Int"), ()),
                ),
                BindingDef(
                    "unify_proj_ok",
                    Lam(
                        "x",
                        TraitMethodCall("CheckProj", "eq_proj", Var("x"), (TraitMethodCall("Mk", "mk_proj", Lit("Int"), ()),)),
                    ),
                ),
                BindingDef(
                    "sub_diamond",
                    Lam(
                        "x",
                        Let(
                            "_p",
                            TraitMethodCall("Pat", "p", Var("x"), ()),
                            Let(
                                "_",
                                TraitMethodCall("T1", "m1", Var("x"), ()),
                                TraitMethodCall("T4", "m4", Var("x"), ()),
                            ),
                        ),
                    ),
                ),
                BindingDef(
                    "inner_let_poly_cons",
                    Let(
                        "f",
                        Lam("x", TraitMethodCall("T1", "m1", Var("x"), ())),
                        App(Var("f"), Lit("Int")),
                    ),
                ),
                BindingDef(
                    "pat_pair_ok",
                    TraitMethodCall("Pat", "p", TraitMethodCall("Mk", "mk_pair_same", Lit("Int"), ()), ()),
                ),
                BindingDef(
                    "pat_fun_ok",
                    TraitMethodCall(
                        "Pat",
                        "p",
                        Lam("x", Let("_", TraitMethodCall("Mk", "id_int", Lit("Int"), (Var("x"),)), Lit("Bool"))),
                        (),
                    ),
                ),
                BindingDef(
                    "pat_rec_ok",
                    TraitMethodCall("Pat", "p", Record((("b", Lit("Str")), ("a", Lit("Int")))), ()),
                ),
                BindingDef(
                    "pat_proj_ok",
                    TraitMethodCall("Pat", "p", TraitMethodCall("Mk", "mk_proj", Lit("Int"), ()), ()),
                ),
                BindingDef(
                    "sub_3",
                    Lam(
                        "x",
                        Let(
                            "_",
                            TraitMethodCall("T1", "m1", Var("x"), ()),
                            TraitMethodCall("T3", "m3", Var("x"), ()),
                        ),
                    ),
                ),
                BindingDef(
                    "outer_let_cons",
                    Lam(
                        "x",
                        Let(
                            "id_inner",
                            Lam(
                                "y",
                                Let(
                                    "_",
                                    TraitMethodCall("T1", "m1", Var("x"), ()),
                                    Var("y"),
                                ),
                            ),
                            App(Var("id_inner"), Lit("Int")),
                        ),
                    ),
                ),
            ),
        )
        diamond_report = linker.apply_workspace_batch((mod_z, mod_b, mod_c, mod_d))
        self.assertEqual(diamond_report.checked_modules, ("z", "b", "c", "d"))  # [slug:type_link_old.check.ok]
        self.assertEqual(diamond_report.total_bindings, 12)  # [slug:type_link_old.check.ok]
        self.assertEqual(linker.query_binding_type("d", "proj_box_item"), Scheme((), TCon("Str")))
        self.assertEqual(
            linker.query_binding_type("d", "proj_cyc_item"),
            Scheme((), TProj(TCon("Cyc"), "Iter", "Item")),
        )
        self.assertEqual(
            linker.query_binding_type("d", "proj_bool_item"),
            Scheme((), TProj(TCon("Bool"), "Iter", "Item")),
        )
        self.assertEqual(
            linker.query_binding_type("d", "unify_proj_ok"),
            Scheme((), TFun(TCon("Int"), TCon("Int"))),
        )
        self.assertEqual(
            linker.query_binding_type("d", "sub_diamond"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Int")),
                (TraitConstraint("Pat", TVar("t0")), TraitConstraint("T4", TVar("t0"))),
            ),
        )
        self.assertEqual(
            linker.query_binding_type("d", "sub_3"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("T3", TVar("t0")),)),
        )
        self.assertEqual(
            linker.resolve_trait_impl("d", "Pat", TFun(TCon("Int"), TCon("Bool"))).head,
            TFun(TCon("Int"), TCon("Bool")),
        )
        self.assertEqual(
            linker.resolve_trait_impl("d", "Pat", TRecord((("a", TCon("Int")), ("b", TCon("Str"))))).head,
            TRecord((("a", TCon("Int")), ("b", TVar("x")))),
        )
        self.assertEqual(
            linker.resolve_trait_impl("d", "Pat", TProj(TCon("Int"), "Iter", "Item")).head,
            TProj(TCon("Int"), "Iter", "Item"),
        )

        # Multi-branch cycle check: a -> b, a -> c, where b is acyclic and c introduces cycle
        with self.assertRaises(ModuleDependencyCycleError):
            linker.update_module(ModuleDef(module_id="c", imports=("z", "d")))

        # Test remaining pattern/unification/method-arg error paths
        bad_cases = [
            # Repeated pattern var mismatch: Pair[Int, Bool] fails Pat[Pair[x, x]]
            (
                ModuleDef(
                    module_id="err",
                    imports=("b",),
                    bindings=(BindingDef("x", TraitMethodCall("Pat", "p", TraitMethodCall("Mk", "mk_pair_diff", Lit("Int"), ()), ())),),
                ),
                TraitCoherenceError,
            ),
            # Record field name mismatch in pattern match
            (
                ModuleDef(
                    module_id="err",
                    imports=("b",),
                    bindings=(BindingDef("x", TraitMethodCall("Pat", "p", Record((("a", Lit("Int")), ("c", Lit("Bool")))), ())),),
                ),
                TraitCoherenceError,
            ),
            # TProj trait/assoc mismatch in pattern match
            (
                ModuleDef(
                    module_id="err",
                    imports=("b",),
                    traits=(TraitDef(name="Other", type_param="a", assoc_types=("Out",), methods=(MethodSig("o", (), TProj(TVar("a"), "Other", "Out")),)),),
                    impls=(TraitImpl("Other", TCon("Int")),),
                    bindings=(BindingDef("x", TraitMethodCall("Pat", "p", TraitMethodCall("Other", "o", Lit("Int"), ()), ())),),
                ),
                TraitCoherenceError,
            ),
            # Right-side occurs check in unification
            (
                ModuleDef(
                    module_id="err",
                    bindings=(
                        BindingDef(
                            "x",
                            Lam("a", App(Lam("f", App(Var("f"), Lam("y", Var("a")))), Var("a"))),
                        ),
                    ),
                ),
                TypeCheckError,
            ),
            # SCC self-unification occurs check (bad_rec = lam x. bad_rec)
            (
                ModuleDef(
                    module_id="err",
                    bindings=(BindingDef("bad_rec", Lam("x", Var("bad_rec"))),),
                ),
                TypeCheckError,
            ),
            # Record field mismatch in unification
            (
                ModuleDef(
                    module_id="err",
                    traits=(TraitDef(name="R", type_param="a", methods=(MethodSig("m", (TRecord((("x", TCon("Int")),)),), TCon("Int")),)),),
                    impls=(TraitImpl("R", TCon("Int")),),
                    bindings=(BindingDef("b", TraitMethodCall("R", "m", Lit("Int"), (Record((("y", Lit("Int")),)),))),),
                ),
                TypeCheckError,
            ),
            # Unnormalized TProj mismatch in unification
            (
                ModuleDef(
                    module_id="err",
                    imports=("b",),
                    traits=(
                        TraitDef(
                            name="Other",
                            type_param="a",
                            assoc_types=("Out",),
                            methods=(MethodSig("o", (), TProj(TVar("a"), "Other", "Out")),),
                        ),
                    ),
                    impls=(TraitImpl("Other", TCon("Int")),),
                    bindings=(
                        BindingDef(
                            "b",
                            Lam(
                                "x",
                                TraitMethodCall("CheckProj", "eq_proj", Var("x"), (TraitMethodCall("Other", "o", Lit("Int"), ()),)),
                            ),
                        ),
                    ),
                ),
                TypeCheckError,
            ),
            # TraitMethodCall argument type mismatch
            (
                ModuleDef(
                    module_id="err",
                    traits=(TraitDef(name="Eq", type_param="a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
                    impls=(TraitImpl("Eq", TCon("Int")),),
                    bindings=(BindingDef("b", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Bool"),))),),
                ),
                TypeCheckError,
            ),
            # Duplicate record fields inside TFun.ret and nested TRecord
            (
                ModuleDef(
                    module_id="err",
                    traits=(
                        TraitDef(
                            name="BadRet",
                            type_param="a",
                            methods=(MethodSig("m", (), TFun(TCon("Int"), TRecord((("x", TCon("Int")), ("x", TCon("Bool")))))),),
                        ),
                    ),
                ),
                TraitCoherenceError,
            ),
            (
                ModuleDef(
                    module_id="err",
                    traits=(
                        TraitDef(
                            name="BadNested",
                            type_param="a",
                            methods=(MethodSig("m", (), TRecord((("ok", TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),))),),
                        ),
                    ),
                ),
                TraitCoherenceError,
            ),
        ]
        for mod_err, expected_err in bad_cases:
            linker.register_module(mod_err)
            with self.assertRaises(expected_err):
                linker.check_workspace()
            linker.remove_module("err")

    def test_transitive_supertrait_chain_without_direct_root_import(self) -> None:  # [slug:type_link_old_impl.inv.coherence] [slug:type_link_old.check.ok]
        """Verify transitive supertrait chains succeed when root trait is only transitively imported."""
        linker = self._linker()
        mod_a = ModuleDef(
            module_id="a",
            traits=(TraitDef("T1", "x", methods=(MethodSig("m1", (), TCon("Int")),)),),
            impls=(TraitImpl("T1", TCon("Int")),),
        )
        mod_b = ModuleDef(
            module_id="b",
            imports=("a",),
            traits=(TraitDef("T2", "x", supertraits=("T1",), methods=(MethodSig("m2", (), TCon("Int")),)),),
            impls=(TraitImpl("T2", TCon("Int")),),
            bindings=(BindingDef("use_t1", Lam("v", TraitMethodCall("T1", "m1", Var("v"), ()))),),
        )
        mod_c = ModuleDef(
            module_id="c",
            imports=("b",),
            traits=(TraitDef("T3", "x", supertraits=("T2",), methods=(MethodSig("m3", (), TCon("Int")),)),),
            impls=(TraitImpl("T3", TCon("Int")),),
            bindings=(
                BindingDef(
                    "use_t3_subsumes_t1",
                    Lam(
                        "v",
                        Let(
                            "_",
                            App(Var("use_t1"), Var("v")),
                            TraitMethodCall("T3", "m3", Var("v"), ()),
                        ),
                    ),
                ),
            ),
        )
        report = linker.apply_workspace_batch((mod_a, mod_b, mod_c))
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(
            linker.query_binding_type("c", "use_t3_subsumes_t1"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("T3", TVar("t0")),)),
        )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T11:06:22Z
# LAST_CHANGED: 2026-11-22T11:05:16Z
# CHANGES:
# - [2026-11-22T11:05:16Z] [kind:behavior] [Lines: NEW] Delta: Updated +1 (TypeLinkerImplTest.test_transitive_supertrait_chain_without_direct_root_import)
# COVERAGE_AUDIT: 2026-11-22T11:05:16Z
# CROSS_QA_A_AUDIT: 2026-11-22T11:06:22Z
# CROSS_QA_B_AUDIT: 2026-11-22T11:06:23Z
# QA_AUDIT: 2026-11-22T11:05:16Z
# TEST_REQ_AUDIT: 2026-11-22T11:05:33Z
# --- END AUTOFAB METADATA ---

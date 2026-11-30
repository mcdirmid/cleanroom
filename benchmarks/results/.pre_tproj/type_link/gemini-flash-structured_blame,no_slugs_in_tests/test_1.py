from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from type_link.lib import type_link, type_link_impl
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
    TRecord,
    TVar,
    TraitCoherenceError,
    TraitDef,
    TraitMethodCall,
    TypeCheckError,
    TypeLinker,
    UnknownModuleError,
    Var,
)


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit tests for the incremental Hindley-Milner type linker."""

    target = type_link_impl.TypeLinkerImpl

    def _linker(self) -> TypeLinker:
        return self.get_singleton(type_link_impl.TypeLinkerImpl)

    def test_register_module_initial_state(self) -> None:
        """Verify registering a module records it unchecked with zero re-checks."""
        linker = self._linker()
        mod_a = ModuleDef(module_id="mod_a", bindings=(BindingDef("n", Lit("Int")),))
        linker.register_module(mod_a)

        self.assertEqual(set(linker.module_ids()), {"mod_a"})
        self.assertFalse(linker.is_module_checked("mod_a"))
        self.assertEqual(linker.recheck_count("mod_a"), 0)

        mod_b = ModuleDef(
            module_id="mod_b",
            imports=("mod_a",),
            bindings=(BindingDef("m", Var("n")),),
        )
        linker.register_module(mod_b)
        self.assertEqual(set(linker.module_ids()), {"mod_a", "mod_b"})
        self.assertFalse(linker.is_module_checked("mod_a"))
        self.assertFalse(linker.is_module_checked("mod_b"))
        self.assertEqual(linker.recheck_count("mod_a"), 0)
        self.assertEqual(linker.recheck_count("mod_b"), 0)

        # Registering a new module preserves already-checked modules' states and counts
        linker.check_workspace()
        self.assertTrue(linker.is_module_checked("mod_a"))
        self.assertEqual(linker.recheck_count("mod_a"), 1)
        linker.register_module(ModuleDef(module_id="mod_c", bindings=(BindingDef("k", Lit("Bool")),)))
        self.assertTrue(linker.is_module_checked("mod_a"))
        self.assertTrue(linker.is_module_checked("mod_b"))
        self.assertEqual(linker.recheck_count("mod_a"), 1)
        self.assertEqual(linker.recheck_count("mod_b"), 1)
        self.assertFalse(linker.is_module_checked("mod_c"))
        self.assertEqual(linker.recheck_count("mod_c"), 0)

    def test_register_module_duplicate_raises(self) -> None:
        """Verify registering an already-registered module identifier raises DuplicateModuleError."""
        linker = self._linker()
        linker.register_module(ModuleDef(module_id="dup"))
        with self.assertRaises(DuplicateModuleError) as ctx:
            linker.register_module(ModuleDef(module_id="dup"))
        self.assertEqual(ctx.exception.module_id, "dup")

    def test_register_module_self_cycle_raises(self) -> None:
        """Verify registering a module that imports itself raises ModuleDependencyCycleError."""
        linker = self._linker()
        with self.assertRaises(ModuleDependencyCycleError) as ctx:
            linker.register_module(ModuleDef(module_id="self_mod", imports=("self_mod",)))
        self.assertIn("self_mod", ctx.exception.cycle)

    def test_register_module_missing_import_raises(self) -> None:
        """Verify registering a module with an unregistered import raises MissingImportError."""
        linker = self._linker()
        with self.assertRaises(MissingImportError) as ctx:
            linker.register_module(ModuleDef(module_id="child", imports=("ghost",)))
        self.assertEqual(ctx.exception.module_id, "child")
        self.assertEqual(ctx.exception.missing_import, "ghost")

    def test_update_module_invalidates_transitive_dependents(self) -> None:
        """Verify updating a module invalidates it and its transitive dependents only."""
        linker = self._linker()
        linker.register_module(ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),)))
        linker.register_module(ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),)))
        linker.register_module(ModuleDef(module_id="c", imports=("b",), bindings=(BindingDef("z", Var("y")),)))
        linker.register_module(ModuleDef(module_id="other", bindings=(BindingDef("w", Lit("Bool")),)))
        linker.check_workspace()

        linker.update_module(ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("String")),)))
        self.assertFalse(linker.is_module_checked("a"))
        self.assertFalse(linker.is_module_checked("b"))
        self.assertFalse(linker.is_module_checked("c"))
        self.assertTrue(linker.is_module_checked("other"))

    def test_update_module_unknown_raises(self) -> None:
        """Verify updating an unregistered module raises UnknownModuleError."""
        linker = self._linker()
        with self.assertRaises(UnknownModuleError) as ctx:
            linker.update_module(ModuleDef(module_id="missing"))
        self.assertEqual(ctx.exception.module_id, "missing")

    def test_update_module_missing_import_preserves_prior_state(self) -> None:
        """Verify failed import validation on update preserves prior definition and checked state."""
        linker = self._linker()
        linker.register_module(ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),)))
        linker.check_workspace()

        with self.assertRaises(MissingImportError) as ctx:
            linker.update_module(
                ModuleDef(
                    module_id="a",
                    imports=("nonexistent",),
                    bindings=(BindingDef("x", Lit("Bool")),),
                )
            )
        self.assertEqual(ctx.exception.module_id, "a")
        self.assertEqual(ctx.exception.missing_import, "nonexistent")
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int")))

    def test_update_module_cycle_preserves_prior_state(self) -> None:
        """Verify introducing a dependency cycle on update raises ModuleDependencyCycleError and rolls back."""
        linker = self._linker()
        linker.register_module(ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),)))
        linker.register_module(ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),)))
        linker.check_workspace()

        with self.assertRaises(ModuleDependencyCycleError) as ctx:
            linker.update_module(ModuleDef(module_id="a", imports=("b",), bindings=(BindingDef("x", Lit("Bool")),)))
        self.assertTrue({"a", "b"}.issubset(set(ctx.exception.cycle)))
        self.assertTrue(linker.is_module_checked("a"))
        self.assertTrue(linker.is_module_checked("b"))
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int")))

    def test_remove_module_success_and_errors(self) -> None:
        """Verify module removal succeeds when unimported and fails for unknown or imported modules."""
        linker = self._linker()
        with self.assertRaises(UnknownModuleError) as unknown_ctx:
            linker.remove_module("nope")
        self.assertEqual(unknown_ctx.exception.module_id, "nope")

        linker.register_module(ModuleDef(module_id="base"))
        linker.register_module(ModuleDef(module_id="dep", imports=("base",)))

        with self.assertRaises(MissingImportError) as imported_ctx:
            linker.remove_module("base")
        self.assertEqual({imported_ctx.exception.module_id, imported_ctx.exception.missing_import}, {"dep", "base"})
        self.assertEqual(set(linker.module_ids()), {"base", "dep"})

        linker.remove_module("dep")
        self.assertEqual(set(linker.module_ids()), {"base"})
        linker.remove_module("base")
        self.assertEqual(set(linker.module_ids()), set())

    def test_hm_polymorphic_inference_and_alpha_normalization(self) -> None:
        """Verify Hindley-Milner generalization, instantiation, records, and canonical alpha-normalization."""
        linker = self._linker()
        mod = ModuleDef(
            module_id="hm",
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef("const", Lam("x", Lam("y", Var("x")))),
                BindingDef("flip_app", Lam("x", Lam("y", App(Var("y"), Var("x"))))),
                BindingDef(
                    "let_poly",
                    Let(
                        "f",
                        Lam("x", Var("x")),
                        Record((("b", App(Var("f"), Lit("Bool"))), ("a", App(Var("f"), Lit("Int"))))),
                    ),
                ),
                BindingDef(
                    "proj",
                    Let(
                        "r",
                        Record((("y", Lit("Bool")), ("x", Var("id")))),
                        App(FieldAccess(Var("r"), "x"), Lit("String")),
                    ),
                ),
                BindingDef("shadow", Lam("x", Let("x", Lit("Bool"), Var("x")))),
                BindingDef("empty_rec", Record(())),
                BindingDef(
                    "unsorted_poly_rec",
                    Record((("z", Lam("x", Var("x"))), ("a", Lam("y", Var("y"))))),
                ),
            ),
        )
        linker.register_module(mod)
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("hm",))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 8)

        self.assertEqual(
            linker.query_binding_type("hm", "id"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        self.assertEqual(
            linker.query_binding_type("hm", "const"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TFun(TVar("t1"), TVar("t0")))),
        )
        self.assertEqual(
            linker.query_binding_type("hm", "flip_app"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TFun(TFun(TVar("t0"), TVar("t1")), TVar("t1")))),
        )
        self.assertEqual(
            linker.query_binding_type("hm", "let_poly"),
            Scheme((), TRecord((("a", TCon("Int")), ("b", TCon("Bool"))))),
        )
        self.assertEqual(
            linker.query_binding_type("hm", "proj"),
            Scheme((), TCon("String")),
        )
        self.assertEqual(
            linker.query_binding_type("hm", "shadow"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Bool"))),
        )
        self.assertEqual(
            linker.query_binding_type("hm", "empty_rec"),
            Scheme((), TRecord(())),
        )
        self.assertEqual(
            linker.query_binding_type("hm", "unsorted_poly_rec"),
            Scheme(
                ("t0", "t1"),
                TRecord(
                    (
                        ("a", TFun(TVar("t0"), TVar("t0"))),
                        ("z", TFun(TVar("t1"), TVar("t1"))),
                    )
                ),
            ),
        )

    def test_hm_let_generalization_respects_environment_ftv(self) -> None:
        """Verify let-bound variables do not generalize type variables free in the enclosing environment."""
        linker = self._linker()
        bad_expr = Lam(
            "x",
            Let(
                "alias_x",
                Var("x"),
                Record((("a", App(Var("alias_x"), Lit("Int"))), ("b", App(Var("alias_x"), Lit("Bool"))))),
            ),
        )
        linker.register_module(ModuleDef(module_id="env_scope", bindings=(BindingDef("bad", bad_expr),)))
        with self.assertRaises(TypeCheckError) as ctx:
            linker.check_workspace()
        self.assertEqual(ctx.exception.module_id, "env_scope")
        self.assertEqual(ctx.exception.binding_name, "bad")

    def test_hm_occurs_check_and_unification_failures(self) -> None:
        """Verify occurs check, application type mismatch, record errors, and unknown vars raise TypeCheckError."""
        linker = self._linker()

        failing_cases = [
            ("self_app", Lam("x", App(Var("x"), Var("x")))),
            (
                "record_occurs",
                Lam(
                    "x",
                    App(
                        Lam(
                            "f",
                            Record(
                                (
                                    ("a", App(Var("f"), Var("x"))),
                                    ("b", App(Var("f"), Record((("v", Var("x")),)))),
                                )
                            ),
                        ),
                        Lam("z", Var("z")),
                    ),
                ),
            ),
            ("non_fun_app", App(Lit("Int"), Lit("Int"))),
            ("dup_record_field", Record((("a", Lit("Int")), ("a", Lit("Bool"))))),
            ("missing_field", FieldAccess(Record((("a", Lit("Int")),)), "b")),
            ("field_on_scalar", FieldAccess(Lit("Int"), "a")),
            (
                "record_field_set_mismatch",
                App(
                    Lam(
                        "f",
                        Record(
                            (
                                ("x", App(Var("f"), Record((("a", Lit("Int")),)))),
                                ("y", App(Var("f"), Record((("b", Lit("Int")),)))),
                            )
                        ),
                    ),
                    Lam("z", Var("z")),
                ),
            ),
            (
                "record_field_type_mismatch",
                App(
                    Lam(
                        "f",
                        Record(
                            (
                                ("x", App(Var("f"), Record((("a", Lit("Int")),)))),
                                ("y", App(Var("f"), Record((("a", Lit("Bool")),)))),
                            )
                        ),
                    ),
                    Lam("z", Var("z")),
                ),
            ),
            ("unbound_var", Var("undefined_name")),
        ]

        for name, expr in failing_cases:
            with self.subTest(case=name):
                mod_id = f"fail_{name}"
                linker.register_module(ModuleDef(module_id=mod_id, bindings=(BindingDef("b", expr),)))
                with self.assertRaises(TypeCheckError) as ctx:
                    linker.check_workspace()
                self.assertEqual(ctx.exception.module_id, mod_id)
                self.assertEqual(ctx.exception.binding_name, "b")
                linker.remove_module(mod_id)

    def test_record_unification_ignores_field_order(self) -> None:
        """Verify two records with identical field sets in different orders unify successfully."""
        linker = self._linker()
        expr = App(
            Lam(
                "f",
                Record(
                    (
                        ("first", App(Var("f"), Record((("b", Lit("Bool")), ("a", Lit("Int")))))),
                        ("second", App(Var("f"), Record((("a", Lit("Int")), ("b", Lit("Bool")))))),
                    )
                ),
            ),
            Lam("z", Var("z")),
        )
        linker.register_module(ModuleDef(module_id="rec_order", bindings=(BindingDef("ok", expr),)))
        linker.check_workspace()
        scheme = linker.query_binding_type("rec_order", "ok")
        expected_rec = TRecord((("a", TCon("Int")), ("b", TCon("Bool"))))
        self.assertEqual(
            scheme,
            Scheme((), TRecord((("first", expected_rec), ("second", expected_rec)))),
        )

    def test_direct_import_binding_visibility_vs_transitive(self) -> None:
        """Verify bindings are visible only from direct imports, not transitively."""
        linker = self._linker()
        linker.register_module(ModuleDef(module_id="a", bindings=(BindingDef("secret", Lit("Int")),)))
        linker.register_module(ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("mid", Var("secret")),)))
        linker.register_module(ModuleDef(module_id="c", imports=("b",), bindings=(BindingDef("bad", Var("secret")),)))

        with self.assertRaises(TypeCheckError) as ctx:
            linker.check_workspace()
        self.assertEqual(ctx.exception.module_id, "c")
        self.assertEqual(ctx.exception.binding_name, "bad")

    def test_trait_methods_resolution_and_transitive_impl_visibility(self) -> None:
        """Verify trait method dispatch and transitive trait implementation resolution."""
        linker = self._linker()
        traits_mod = ModuleDef(
            module_id="traits",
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
                    methods=(MethodSig("lt", (TVar("a"),), TCon("Bool")),),
                ),
                TraitDef(
                    name="Boxed",
                    type_param="a",
                    methods=(MethodSig("wrap", (), TCon("Box", (TVar("a"),))),),
                ),
            ),
            impls=(
                type_link.TraitImpl("Eq", TCon("Int")),
                type_link.TraitImpl("Ord", TCon("Int")),
                type_link.TraitImpl("Boxed", TCon("Int")),
                type_link.TraitImpl("Ord", TCon("Box", (TVar("k"),))),
                type_link.TraitImpl("Eq", TCon("Box", (TVar("k"),))),
            ),
        )
        types_mod = ModuleDef(
            module_id="types",
            imports=("traits",),
            type_decls=("Widget", "Pair", "TagPair", "Same"),
            impls=(
                type_link.TraitImpl("Eq", TCon("Widget")),
                type_link.TraitImpl("Eq", TCon("Pair", (TCon("Int"), TVar("x")))),
                type_link.TraitImpl("Eq", TCon("Pair", (TCon("Bool"), TVar("y")))),
                type_link.TraitImpl("Eq", TCon("TagPair", (TCon("Int"), TVar("x")))),
                type_link.TraitImpl("Eq", TCon("Same", (TVar("v"), TVar("v")))),
            ),
        )
        relay_mod = ModuleDef(module_id="relay", imports=("types",))
        multi_mod = ModuleDef(
            module_id="multi",
            traits=(
                TraitDef(
                    name="Combine",
                    type_param="a",
                    methods=(MethodSig("combine", (TVar("a"), TCon("Int")), TVar("a")),),
                ),
            ),
            impls=(type_link.TraitImpl("Combine", TCon("String")),),
        )
        app_mod = ModuleDef(
            module_id="app",
            imports=("traits", "relay", "multi"),
            bindings=(
                BindingDef("cmp_int", TraitMethodCall("Ord", "lt", Lit("Int"), (Lit("Int"),))),
                BindingDef("wrapped", TraitMethodCall("Boxed", "wrap", Lit("Int"), ())),
                BindingDef(
                    "cmp_wrapped",
                    TraitMethodCall(
                        "Ord",
                        "lt",
                        TraitMethodCall("Boxed", "wrap", Lit("Int"), ()),
                        (TraitMethodCall("Boxed", "wrap", Lit("Int"), ()),),
                    ),
                ),
                BindingDef(
                    "combined",
                    TraitMethodCall("Combine", "combine", Lit("String"), (Lit("String"), Lit("Int"))),
                ),
            ),
        )
        linker.register_module(traits_mod)
        linker.register_module(types_mod)
        linker.register_module(relay_mod)
        linker.register_module(multi_mod)
        linker.register_module(app_mod)

        report = linker.check_workspace()
        self.assertEqual(set(report.checked_modules), {"traits", "types", "relay", "multi", "app"})
        self.assertLess(report.checked_modules.index("traits"), report.checked_modules.index("types"))
        self.assertLess(report.checked_modules.index("types"), report.checked_modules.index("relay"))
        self.assertLess(report.checked_modules.index("relay"), report.checked_modules.index("app"))

        self.assertEqual(linker.query_binding_type("app", "cmp_int"), Scheme((), TCon("Bool")))
        self.assertEqual(linker.query_binding_type("app", "wrapped"), Scheme((), TCon("Box", (TCon("Int"),))))
        self.assertEqual(linker.query_binding_type("app", "cmp_wrapped"), Scheme((), TCon("Bool")))
        self.assertEqual(linker.query_binding_type("app", "combined"), Scheme((), TCon("String")))

        resolved_widget = linker.resolve_trait_impl("app", "Eq", TCon("Widget"))
        self.assertEqual(resolved_widget, type_link.TraitImpl("Eq", TCon("Widget")))

        # Concrete target argument against parameterized impl head
        resolved_pair_concrete = linker.resolve_trait_impl(
            "app",
            "Eq",
            TCon("Pair", (TCon("Int"), TCon("String"))),
        )
        self.assertEqual(
            resolved_pair_concrete,
            type_link.TraitImpl("Eq", TCon("Pair", (TCon("Int"), TVar("x")))),
        )

        # Colliding variable name 'x' requiring head freshening prior to unification
        resolved_tagpair_freshened = linker.resolve_trait_impl(
            "app",
            "Eq",
            TCon("TagPair", (TVar("x"), TCon("Bool"))),
        )
        self.assertEqual(
            resolved_tagpair_freshened,
            type_link.TraitImpl("Eq", TCon("TagPair", (TCon("Int"), TVar("x")))),
        )

        # Ambiguous Pair target matching both Pair(Int, x) and Pair(Bool, y)
        with self.assertRaises(TraitCoherenceError):
            linker.resolve_trait_impl("app", "Eq", TCon("Pair", (TVar("x"), TCon("Bool"))))

        # Non-matching repeated variable head
        with self.assertRaises(TraitCoherenceError):
            linker.resolve_trait_impl("app", "Eq", TCon("Same", (TCon("Int"), TCon("Bool"))))

    def test_trait_method_call_errors_and_direct_trait_visibility(self) -> None:
        """Verify trait method call rejects arg mismatches, wrong arity, and non-direct trait visibility."""
        linker = self._linker()
        mod = ModuleDef(
            module_id="tm_err",
            traits=(
                TraitDef(
                    "Eq",
                    "a",
                    methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
                ),
            ),
            impls=(type_link.TraitImpl("Eq", TCon("Int")),),
            bindings=(BindingDef("bad", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Bool"),))),),
        )
        linker.register_module(mod)
        with self.assertRaises(TypeCheckError) as ctx:
            linker.check_workspace()
        self.assertEqual(ctx.exception.module_id, "tm_err")
        self.assertEqual(ctx.exception.binding_name, "bad")

        # Wrong arity (too few and too many arguments)
        linker.update_module(
            ModuleDef(
                module_id="tm_err",
                traits=(
                    TraitDef(
                        "Eq",
                        "a",
                        methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
                    ),
                ),
                impls=(type_link.TraitImpl("Eq", TCon("Int")),),
                bindings=(BindingDef("few", TraitMethodCall("Eq", "eq", Lit("Int"), ())),),
            )
        )
        with self.assertRaises(TypeCheckError) as ctx_few:
            linker.check_workspace()
        self.assertEqual(ctx_few.exception.module_id, "tm_err")
        self.assertEqual(ctx_few.exception.binding_name, "few")

        linker.update_module(
            ModuleDef(
                module_id="tm_err",
                traits=(
                    TraitDef(
                        "Eq",
                        "a",
                        methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
                    ),
                ),
                impls=(type_link.TraitImpl("Eq", TCon("Int")),),
                bindings=(BindingDef("many", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Int"), Lit("Int")))),),
            )
        )
        with self.assertRaises(TypeCheckError) as ctx_many:
            linker.check_workspace()
        self.assertEqual(ctx_many.exception.module_id, "tm_err")
        self.assertEqual(ctx_many.exception.binding_name, "many")
        linker.remove_module("tm_err")

        # Trait definitions are visible only from direct imports during check_workspace
        linker.register_module(
            ModuleDef(
                module_id="t_base",
                traits=(TraitDef("Show", "a", methods=(MethodSig("show", (), TCon("String")),)),),
                impls=(type_link.TraitImpl("Show", TCon("Int")),),
            )
        )
        linker.register_module(ModuleDef(module_id="t_mid", imports=("t_base",)))
        linker.register_module(
            ModuleDef(
                module_id="t_leaf",
                imports=("t_mid",),
                bindings=(BindingDef("s", TraitMethodCall("Show", "show", Lit("Int"), ())),),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            linker.check_workspace()

    def test_trait_coherence_violations(self) -> None:
        """Verify supertrait cycles, missing supertrait impls, orphan rules, and overlapping impls fail."""
        linker = self._linker()

        linker.register_module(
            ModuleDef(
                module_id="base_trait",
                type_decls=("ForeignType", "Wrapper"),
                traits=(
                    TraitDef("Show", "a"),
                    TraitDef("Eq", "a"),
                    TraitDef("Ord", "a", supertraits=("Eq",)),
                ),
            )
        )

        # 1. Supertrait cycle
        linker.register_module(
            ModuleDef(
                module_id="cyc",
                traits=(
                    TraitDef("A", "x", supertraits=("B",)),
                    TraitDef("B", "x", supertraits=("A",)),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            linker.check_workspace()
        linker.remove_module("cyc")

        # 2. Missing supertrait entailment
        linker.register_module(
            ModuleDef(
                module_id="no_super",
                imports=("base_trait",),
                type_decls=("LocalType",),
                impls=(type_link.TraitImpl("Ord", TCon("LocalType")),),
            )
        )
        with self.assertRaises(TraitCoherenceError) as ctx_super:
            linker.check_workspace()
        self.assertEqual(ctx_super.exception.trait_name, "Ord")
        linker.remove_module("no_super")

        # 3. Orphan impl: foreign trait with foreign type constructor
        linker.register_module(
            ModuleDef(
                module_id="orphan_foreign",
                imports=("base_trait",),
                type_decls=("MyType",),
                impls=(type_link.TraitImpl("Show", TCon("ForeignType")),),
            )
        )
        with self.assertRaises(TraitCoherenceError) as ctx_orphan1:
            linker.check_workspace()
        self.assertEqual(ctx_orphan1.exception.trait_name, "Show")
        linker.remove_module("orphan_foreign")

        # 4. Orphan impl: foreign trait with foreign outer constructor wrapping local type
        linker.register_module(
            ModuleDef(
                module_id="orphan_nested",
                imports=("base_trait",),
                type_decls=("MyType",),
                impls=(type_link.TraitImpl("Show", TCon("Wrapper", (TCon("MyType"),))),),
            )
        )
        with self.assertRaises(TraitCoherenceError) as ctx_orphan2:
            linker.check_workspace()
        self.assertEqual(ctx_orphan2.exception.trait_name, "Show")
        linker.remove_module("orphan_nested")

        # 5. Orphan impl: foreign trait with type variable blanket head
        linker.register_module(
            ModuleDef(
                module_id="orphan_blanket",
                imports=("base_trait",),
                impls=(type_link.TraitImpl("Show", TVar("a")),),
            )
        )
        with self.assertRaises(TraitCoherenceError) as ctx_orphan3:
            linker.check_workspace()
        self.assertEqual(ctx_orphan3.exception.trait_name, "Show")
        linker.remove_module("orphan_blanket")

        # 6. Overlapping impls across modules (blanket impl in trait owner + local impl in type owner)
        linker.register_module(
            ModuleDef(
                module_id="blanket_owner",
                traits=(TraitDef("Printable", "a"),),
                impls=(type_link.TraitImpl("Printable", TVar("x")),),
            )
        )
        linker.register_module(
            ModuleDef(
                module_id="type_owner",
                imports=("blanket_owner",),
                type_decls=("Item",),
                impls=(type_link.TraitImpl("Printable", TCon("Item")),),
            )
        )
        with self.assertRaises(TraitCoherenceError) as ctx_overlap:
            linker.check_workspace()
        self.assertEqual(ctx_overlap.exception.trait_name, "Printable")

    def test_resolve_trait_impl_errors(self) -> None:
        """Verify resolve_trait_impl rejects unknown modules, invisible traits, zero matches, and ambiguity."""
        linker = self._linker()
        with self.assertRaises(UnknownModuleError) as ctx_unk:
            linker.resolve_trait_impl("missing", "Show", TCon("Int"))
        self.assertEqual(ctx_unk.exception.module_id, "missing")

        linker.register_module(
            ModuleDef(
                module_id="a",
                traits=(TraitDef("Show", "a"),),
                impls=(type_link.TraitImpl("Show", TCon("Int")), type_link.TraitImpl("Show", TCon("Bool"))),
            )
        )
        linker.register_module(ModuleDef(module_id="b", imports=("a",)))
        linker.register_module(ModuleDef(module_id="c", imports=("b",)))
        linker.check_workspace()

        # Unknown / not directly visible trait in c (since traits are visible only from direct imports)
        with self.assertRaises(TraitCoherenceError) as ctx_vis:
            linker.resolve_trait_impl("c", "Show", TCon("Int"))
        self.assertEqual(ctx_vis.exception.trait_name, "Show")

        # Zero matching impls
        with self.assertRaises(TraitCoherenceError) as ctx_zero:
            linker.resolve_trait_impl("b", "Show", TCon("String"))
        self.assertEqual(ctx_zero.exception.trait_name, "Show")

        # Multiple matching impls (ambiguous target_type)
        with self.assertRaises(TraitCoherenceError) as ctx_ambig:
            linker.resolve_trait_impl("b", "Show", TVar("t"))
        self.assertEqual(ctx_ambig.exception.trait_name, "Show")

    def test_query_binding_type_errors(self) -> None:
        """Verify query_binding_type rejects unknown, unchecked, invalidated, and missing-binding queries."""
        linker = self._linker()
        with self.assertRaises(UnknownModuleError) as ctx_unk:
            linker.query_binding_type("absent", "x")
        self.assertEqual(ctx_unk.exception.module_id, "absent")

        linker.register_module(ModuleDef(module_id="m", bindings=(BindingDef("x", Lit("Int")),)))
        linker.register_module(ModuleDef(module_id="n", imports=("m",), bindings=(BindingDef("z", Var("x")),)))
        with self.assertRaises(TypeCheckError) as ctx_unchk:
            linker.query_binding_type("m", "x")
        self.assertEqual(ctx_unchk.exception.module_id, "m")
        self.assertEqual(ctx_unchk.exception.binding_name, "x")

        linker.check_workspace()
        with self.assertRaises(TypeCheckError) as ctx_missing:
            linker.query_binding_type("m", "y")
        self.assertEqual(ctx_missing.exception.module_id, "m")
        self.assertEqual(ctx_missing.exception.binding_name, "y")

        # Updating upstream m invalidates n, so querying n raises TypeCheckError
        linker.update_module(ModuleDef(module_id="m", bindings=(BindingDef("x", Lit("Bool")),)))
        with self.assertRaises(TypeCheckError) as ctx_inv:
            linker.query_binding_type("n", "z")
        self.assertEqual(ctx_inv.exception.module_id, "n")
        self.assertEqual(ctx_inv.exception.binding_name, "z")

    def test_check_workspace_empty_and_clean(self) -> None:
        """Verify check_workspace handles an empty workspace and an already-clean workspace."""
        linker = self._linker()
        empty_report = linker.check_workspace()
        self.assertEqual(empty_report.checked_modules, ())
        self.assertEqual(empty_report.skipped_modules, ())
        self.assertEqual(empty_report.total_bindings, 0)

        linker.register_module(ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),)))
        linker.register_module(ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),)))
        first = linker.check_workspace()
        self.assertEqual(first.checked_modules, ("a", "b"))
        self.assertEqual(first.total_bindings, 2)

        clean = linker.check_workspace()
        self.assertEqual(clean.checked_modules, ())
        self.assertEqual(set(clean.skipped_modules), {"a", "b"})
        self.assertEqual(clean.total_bindings, 2)
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 1)

    def test_early_cutoff_skips_downstream_on_alpha_equivalent_update(self) -> None:
        """Verify early cutoff digest equality across bindings, types, traits, and impls vs downstream changes."""
        linker = self._linker()
        linker.register_module(
            ModuleDef(
                module_id="extra",
                bindings=(BindingDef("ex", Lit("String")),),
            )
        )
        linker.register_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxA", "BoxB"),
                traits=(
                    TraitDef("T1", "a", methods=(MethodSig("m1", (), TVar("a")),)),
                    TraitDef("T2", "b", methods=(MethodSig("m2", (), TCon("Bool")),)),
                ),
                impls=(
                    type_link.TraitImpl("T1", TCon("BoxA", (TVar("u"),))),
                    type_link.TraitImpl("T2", TCon("BoxB", (TVar("v"),))),
                ),
                bindings=(BindingDef("id_fn", Lam("x", Var("x"))),),
            )
        )
        linker.register_module(
            ModuleDef(
                module_id="mid",
                imports=("base",),
                bindings=(BindingDef("use_id", App(Var("id_fn"), Lit("Int"))),),
            )
        )
        linker.register_module(
            ModuleDef(
                module_id="leaf",
                imports=("mid",),
                bindings=(BindingDef("leaf_val", Var("use_id")),),
            )
        )
        r1 = linker.check_workspace()
        self.assertEqual(set(r1.checked_modules), {"extra", "base", "mid", "leaf"})
        self.assertEqual(r1.total_bindings, 4)

        # Alpha-equivalent binding plus reordered type_decls, traits, and alpha-renamed impls -> skip mid & leaf
        linker.update_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxB", "BoxA"),
                traits=(
                    TraitDef("T2", "b", methods=(MethodSig("m2", (), TCon("Bool")),)),
                    TraitDef("T1", "a", methods=(MethodSig("m1", (), TVar("a")),)),
                ),
                impls=(
                    type_link.TraitImpl("T2", TCon("BoxB", (TVar("w"),))),
                    type_link.TraitImpl("T1", TCon("BoxA", (TVar("z"),))),
                ),
                bindings=(BindingDef("id_fn", Lam("y", Let("z", Var("y"), Var("z")))),),
            )
        )
        r2 = linker.check_workspace()
        self.assertEqual(r2.checked_modules, ("base",))
        self.assertEqual(set(r2.skipped_modules), {"extra", "mid", "leaf"})
        self.assertEqual(r2.total_bindings, 4)
        self.assertEqual(linker.recheck_count("base"), 2)
        self.assertEqual(linker.recheck_count("mid"), 1)
        self.assertEqual(linker.recheck_count("leaf"), 1)
        self.assertTrue(linker.is_module_checked("mid"))
        self.assertTrue(linker.is_module_checked("leaf"))

        # Signature-changing binding update in base forces mid re-check, but mid's own signature remains Int -> leaf skipped
        linker.update_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxA", "BoxB"),
                traits=(
                    TraitDef("T1", "a", methods=(MethodSig("m1", (), TVar("a")),)),
                    TraitDef("T2", "b", methods=(MethodSig("m2", (), TCon("Bool")),)),
                ),
                impls=(
                    type_link.TraitImpl("T1", TCon("BoxA", (TVar("u"),))),
                    type_link.TraitImpl("T2", TCon("BoxB", (TVar("v"),))),
                ),
                bindings=(BindingDef("id_fn", Lam("x", Lit("Int"))),),
            )
        )
        r3 = linker.check_workspace()
        self.assertEqual(r3.checked_modules, ("base", "mid"))
        self.assertEqual(set(r3.skipped_modules), {"extra", "leaf"})
        self.assertEqual(r3.total_bindings, 4)
        self.assertEqual(linker.recheck_count("base"), 3)
        self.assertEqual(linker.recheck_count("mid"), 2)
        self.assertEqual(linker.recheck_count("leaf"), 1)

        # Changing base's type_decls, TraitDef, or TraitImpl forces mid re-check
        linker.update_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxA", "BoxB", "BoxC"),
                traits=(
                    TraitDef("T1", "a", methods=(MethodSig("m1", (), TVar("a")),)),
                    TraitDef("T2", "b", methods=(MethodSig("m2", (), TCon("Bool")),)),
                ),
                impls=(
                    type_link.TraitImpl("T1", TCon("BoxA", (TVar("u"),))),
                    type_link.TraitImpl("T2", TCon("BoxB", (TVar("v"),))),
                ),
                bindings=(BindingDef("id_fn", Lam("x", Lit("Int"))),),
            )
        )
        r4 = linker.check_workspace()
        self.assertEqual(r4.checked_modules, ("base", "mid"))
        self.assertEqual(linker.recheck_count("mid"), 3)

        linker.update_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxA", "BoxB", "BoxC"),
                traits=(
                    TraitDef("T1", "a", methods=(MethodSig("m1", (), TVar("a")),)),
                    TraitDef("T2", "b", methods=(MethodSig("m2", (), TCon("Int")),)),
                ),
                impls=(
                    type_link.TraitImpl("T1", TCon("BoxA", (TVar("u"),))),
                    type_link.TraitImpl("T2", TCon("BoxB", (TVar("v"),))),
                ),
                bindings=(BindingDef("id_fn", Lam("x", Lit("Int"))),),
            )
        )
        r4_trait = linker.check_workspace()
        self.assertEqual(r4_trait.checked_modules, ("base", "mid"))
        self.assertEqual(linker.recheck_count("mid"), 4)

        linker.update_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxA", "BoxB", "BoxC"),
                traits=(
                    TraitDef("T1", "a", methods=(MethodSig("m1", (), TVar("a")),)),
                    TraitDef("T2", "b", methods=(MethodSig("m2", (), TCon("Int")),)),
                ),
                impls=(
                    type_link.TraitImpl("T1", TCon("BoxA", (TVar("u"),))),
                    type_link.TraitImpl("T2", TCon("BoxC", (TVar("v"),))),
                ),
                bindings=(BindingDef("id_fn", Lam("x", Lit("Int"))),),
            )
        )
        r4_impl = linker.check_workspace()
        self.assertEqual(r4_impl.checked_modules, ("base", "mid", "leaf"))
        self.assertEqual(linker.recheck_count("mid"), 5)
        self.assertEqual(linker.recheck_count("leaf"), 2)

        # Downstream with changed own definition or direct imports is re-checked even when upstream digest matches
        linker.update_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxB", "BoxA", "BoxC"),
                traits=(
                    TraitDef("T2", "b", methods=(MethodSig("m2", (), TCon("Int")),)),
                    TraitDef("T1", "a", methods=(MethodSig("m1", (), TVar("a")),)),
                ),
                impls=(
                    type_link.TraitImpl("T2", TCon("BoxC", (TVar("w"),))),
                    type_link.TraitImpl("T1", TCon("BoxA", (TVar("q"),))),
                ),
                bindings=(BindingDef("id_fn", Lam("y", Lit("Int"))),),
            )
        )
        linker.update_module(
            ModuleDef(
                module_id="mid",
                imports=("base", "extra"),
                bindings=(BindingDef("use_id", App(Var("id_fn"), Lit("Bool"))),),
            )
        )
        r5 = linker.check_workspace()
        self.assertEqual(r5.checked_modules, ("base", "mid"))
        self.assertEqual(set(r5.skipped_modules), {"extra", "leaf"})
        self.assertEqual(r5.total_bindings, 4)
        self.assertEqual(linker.recheck_count("base"), 7)
        self.assertEqual(linker.recheck_count("mid"), 6)
        self.assertEqual(linker.recheck_count("leaf"), 2)

    def test_check_workspace_rollback_on_type_and_coherence_errors(self) -> None:
        """Verify failed check_workspace preserves prior certified snapshots and re-check counts."""
        linker = self._linker()
        linker.register_module(
            ModuleDef(
                module_id="a",
                traits=(TraitDef("Show", "t"),),
                bindings=(BindingDef("x", Lam("p", Var("p"))),),
            )
        )
        linker.register_module(
            ModuleDef(
                module_id="b",
                imports=("a",),
                type_decls=("BType",),
                impls=(type_link.TraitImpl("Show", TCon("BType")),),
                bindings=(BindingDef("y", App(Var("x"), Lit("Int"))),),
            )
        )
        linker.register_module(
            ModuleDef(
                module_id="c",
                bindings=(BindingDef("z", Lit("Bool")),),
            )
        )
        linker.check_workspace()

        # 1. TypeCheckError in b after updating only a: a's tentative check rolls back and prior snapshot survives
        linker.update_module(
            ModuleDef(
                module_id="a",
                traits=(TraitDef("Show", "t"),),
                bindings=(BindingDef("x", Lit("Bool")),),
            )
        )
        with self.assertRaises(TypeCheckError) as ctx_type:
            linker.check_workspace()
        self.assertEqual(ctx_type.exception.module_id, "b")
        self.assertEqual(ctx_type.exception.binding_name, "y")
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.recheck_count("c"), 1)
        self.assertFalse(linker.is_module_checked("a"))
        self.assertFalse(linker.is_module_checked("b"))
        self.assertTrue(linker.is_module_checked("c"))
        self.assertEqual(linker.query_binding_type("c", "z"), Scheme((), TCon("Bool")))

        # 2. TraitCoherenceError in b (overlapping impl introduced by a) rolls back a's tentative check
        linker.update_module(
            ModuleDef(
                module_id="a",
                traits=(TraitDef("Show", "t"),),
                impls=(type_link.TraitImpl("Show", TVar("v")),),
                bindings=(BindingDef("x", Lam("p", Var("p"))),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            linker.check_workspace()
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertFalse(linker.is_module_checked("a"))
        self.assertFalse(linker.is_module_checked("b"))
        self.assertTrue(linker.is_module_checked("c"))
        self.assertEqual(linker.query_binding_type("c", "z"), Scheme((), TCon("Bool")))

        # Reverting a to its original signature matches preserved certified snapshot and skips b via early cutoff
        linker.update_module(
            ModuleDef(
                module_id="a",
                traits=(TraitDef("Show", "t"),),
                bindings=(BindingDef("x", Lam("q", Var("q"))),),
            )
        )
        recovered = linker.check_workspace()
        self.assertEqual(recovered.checked_modules, ("a",))
        self.assertEqual(set(recovered.skipped_modules), {"b", "c"})
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertTrue(linker.is_module_checked("b"))
        self.assertEqual(linker.query_binding_type("b", "y"), Scheme((), TCon("Int")))

    def test_apply_workspace_batch_commit_and_early_cutoff(self) -> None:
        """Verify apply_workspace_batch atomically commits out-of-order upserts, removals, and early cutoff."""
        linker = self._linker()
        r1 = linker.apply_workspace_batch(
            upserts=(
                ModuleDef(module_id="app", imports=("core",), bindings=(BindingDef("v", App(Var("f"), Lit("Int"))),)),
                ModuleDef(module_id="core", bindings=(BindingDef("f", Lam("x", Var("x"))),)),
                ModuleDef(module_id="unused", bindings=(BindingDef("u", Lit("Bool")),)),
            )
        )
        self.assertEqual(set(r1.checked_modules), {"core", "app", "unused"})
        self.assertLess(r1.checked_modules.index("core"), r1.checked_modules.index("app"))
        self.assertEqual(r1.total_bindings, 3)

        r2 = linker.apply_workspace_batch(
            upserts=(ModuleDef(module_id="core", bindings=(BindingDef("f", Lam("y", Var("y"))),)),),
            removals=("unused",),
        )
        self.assertEqual(set(linker.module_ids()), {"core", "app"})
        self.assertEqual(r2.checked_modules, ("core",))
        self.assertEqual(r2.skipped_modules, ("app",))
        self.assertEqual(linker.recheck_count("core"), 2)
        self.assertEqual(linker.recheck_count("app"), 1)
        self.assertEqual(linker.query_binding_type("app", "v"), Scheme((), TCon("Int")))

        # Validly drop import from dependent while removing the dependency in the same batch
        r3 = linker.apply_workspace_batch(
            upserts=(ModuleDef(module_id="app", imports=(), bindings=(BindingDef("v", Lit("Int")),)),),
            removals=("core",),
        )
        self.assertEqual(set(linker.module_ids()), {"app"})
        self.assertEqual(r3.checked_modules, ("app",))
        self.assertEqual(r3.total_bindings, 1)
        self.assertEqual(linker.query_binding_type("app", "v"), Scheme((), TCon("Int")))

    def test_apply_workspace_batch_atomicity_on_errors(self) -> None:
        """Verify any failure in apply_workspace_batch leaves modules, snapshots, and counts unchanged."""
        linker = self._linker()
        linker.apply_workspace_batch(
            upserts=(
                ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),)),
                ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),)),
            )
        )

        # 1. Removal of unknown module
        with self.assertRaises(UnknownModuleError):
            linker.apply_workspace_batch(
                upserts=(ModuleDef(module_id="c", bindings=(BindingDef("z", Lit("Bool")),)),),
                removals=("missing",),
            )
        self.assertEqual(set(linker.module_ids()), {"a", "b"})
        self.assertEqual(linker.recheck_count("a"), 1)

        # 2. Removal of module still imported by surviving module
        with self.assertRaises(MissingImportError):
            linker.apply_workspace_batch(upserts=(), removals=("a",))
        self.assertEqual(set(linker.module_ids()), {"a", "b"})
        self.assertTrue(linker.is_module_checked("a"))

        # 3. Missing import in resulting graph
        with self.assertRaises(MissingImportError):
            linker.apply_workspace_batch(
                upserts=(ModuleDef(module_id="c", imports=("nope",)),),
            )
        self.assertEqual(set(linker.module_ids()), {"a", "b"})

        # 4. Dependency cycle in resulting graph
        with self.assertRaises(ModuleDependencyCycleError):
            linker.apply_workspace_batch(
                upserts=(ModuleDef(module_id="a", imports=("b",), bindings=(BindingDef("x", Lit("Int")),)),),
            )
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int")))

        # 5. Trait coherence failure in batch
        with self.assertRaises(TraitCoherenceError):
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        module_id="bad_trait",
                        traits=(TraitDef("Bad", "t", supertraits=("Bad",)),),
                    ),
                ),
            )
        self.assertEqual(set(linker.module_ids()), {"a", "b"})

        # 6. Type check failure in batch
        with self.assertRaises(TypeCheckError):
            linker.apply_workspace_batch(
                upserts=(
                    ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Bool")),)),
                    ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", App(Var("x"), Lit("Int"))),)),
                ),
            )
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertTrue(linker.is_module_checked("a"))
        self.assertTrue(linker.is_module_checked("b"))
        self.assertEqual(linker.query_binding_type("a", "x"), Scheme((), TCon("Int")))
        self.assertEqual(linker.query_binding_type("b", "y"), Scheme((), TCon("Int")))

    def test_trait_tfun_trecord_validation_dispatch_overlap_and_early_cutoff(self) -> None:
        """Verify TFun and TRecord in MethodSig and TraitImpl heads across validation, dispatch, overlap, and early cutoff."""
        linker = self._linker()

        # Duplicate TRecord field names in MethodSig param, MethodSig ret, and TraitImpl heads
        bad_trait_cases = [
            (
                "dup_param",
                ModuleDef(
                    module_id="bad_param",
                    traits=(
                        TraitDef(
                            "T",
                            "a",
                            methods=(
                                MethodSig("m", (TRecord((("x", TCon("Int")), ("x", TCon("Bool")))),), TCon("Int")),
                            ),
                        ),
                    ),
                ),
            ),
            (
                "dup_ret",
                ModuleDef(
                    module_id="bad_ret",
                    traits=(
                        TraitDef(
                            "T",
                            "a",
                            methods=(
                                MethodSig(
                                    "m",
                                    (),
                                    TFun(TCon("Int"), TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
            (
                "dup_impl_rec",
                ModuleDef(
                    module_id="bad_impl_rec",
                    traits=(TraitDef("T", "a"),),
                    impls=(type_link.TraitImpl("T", TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),),
                ),
            ),
            (
                "dup_impl_fun",
                ModuleDef(
                    module_id="bad_impl_fun",
                    traits=(TraitDef("T", "a"),),
                    impls=(
                        type_link.TraitImpl(
                            "T",
                            TFun(TCon("Int"), TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),
                        ),
                    ),
                ),
            ),
            (
                "overlap_fun",
                ModuleDef(
                    module_id="overlap_fun",
                    traits=(TraitDef("F", "a"),),
                    impls=(
                        type_link.TraitImpl("F", TFun(TVar("x"), TCon("Int"))),
                        type_link.TraitImpl("F", TFun(TCon("Bool"), TVar("y"))),
                    ),
                ),
            ),
            (
                "overlap_rec_reordered",
                ModuleDef(
                    module_id="overlap_rec",
                    traits=(TraitDef("R", "a"),),
                    impls=(
                        type_link.TraitImpl("R", TRecord((("a", TCon("Int")), ("b", TVar("x"))))),
                        type_link.TraitImpl("R", TRecord((("b", TCon("Bool")), ("a", TVar("y"))))),
                    ),
                ),
            ),
        ]
        for label, mod_def in bad_trait_cases:
            with self.subTest(case=label):
                linker.register_module(mod_def)
                with self.assertRaises(TraitCoherenceError):
                    linker.check_workspace()
                linker.remove_module(mod_def.module_id)

        # Valid TFun and TRecord MethodSig / TraitImpl dispatch, non-overlap, local resolution, and duplicate-field resolve error
        base = ModuleDef(
            module_id="base_tr",
            traits=(
                TraitDef(
                    "FnBox",
                    "a",
                    methods=(
                        MethodSig(
                            "apply_rec",
                            (TFun(TVar("a"), TRecord((("v", TVar("a")),))),),
                            TRecord((("v", TVar("a")),)),
                        ),
                    ),
                ),
                TraitDef(
                    "RecTrait",
                    "a",
                    methods=(
                        MethodSig(
                            "tag",
                            (TRecord((("b", TCon("Bool")), ("a", TCon("Int")))),),
                            TCon("String"),
                        ),
                    ),
                ),
                TraitDef(
                    "FunTrait",
                    "a",
                    methods=(MethodSig("check_fn", (TFun(TCon("Int"), TCon("Int")),), TCon("Bool")),),
                ),
            ),
            impls=(
                type_link.TraitImpl("FnBox", TCon("Int")),
                type_link.TraitImpl("RecTrait", TRecord((("b", TCon("Bool")), ("a", TVar("x"))))),
                type_link.TraitImpl("RecTrait", TRecord((("a", TCon("Int")),))),
                type_link.TraitImpl("FunTrait", TFun(TCon("Int"), TVar("p"))),
                type_link.TraitImpl("FunTrait", TFun(TCon("Bool"), TVar("q"))),
            ),
        )
        downstream = ModuleDef(
            module_id="use_tr",
            imports=("base_tr",),
            bindings=(
                BindingDef(
                    "res_rec",
                    TraitMethodCall(
                        "FnBox",
                        "apply_rec",
                        Lit("Int"),
                        (Lam("n", Record((("v", Var("n")),))),),
                    ),
                ),
                BindingDef(
                    "res_tag",
                    TraitMethodCall(
                        "RecTrait",
                        "tag",
                        Record((("a", Lit("Int")), ("b", Lit("Bool")))),
                        (Record((("a", Lit("Int")), ("b", Lit("Bool")))),),
                    ),
                ),
                BindingDef(
                    "res_fun",
                    TraitMethodCall(
                        "FunTrait",
                        "check_fn",
                        Lam(
                            "n",
                            App(
                                Lam(
                                    "u",
                                    Record((("a", App(Var("u"), Var("n"))), ("b", App(Var("u"), Lit("Int"))))),
                                ),
                                Lam("z", Var("z")),
                            ),
                        ),
                        (Lam("k", Var("k")),),
                    ),
                ),
            ),
        )
        linker.register_module(base)
        linker.register_module(downstream)
        r1 = linker.check_workspace()
        self.assertEqual(r1.checked_modules, ("base_tr", "use_tr"))
        self.assertEqual(linker.query_binding_type("use_tr", "res_rec"), Scheme((), TRecord((("v", TCon("Int")),))))
        self.assertEqual(linker.query_binding_type("use_tr", "res_tag"), Scheme((), TCon("String")))
        self.assertEqual(linker.query_binding_type("use_tr", "res_fun"), Scheme((), TCon("Bool")))

        # Local trait resolution on the declaring module itself
        self.assertEqual(
            linker.resolve_trait_impl("base_tr", "RecTrait", TRecord((("a", TCon("Int")),))),
            type_link.TraitImpl("RecTrait", TRecord((("a", TCon("Int")),))),
        )
        self.assertEqual(
            linker.resolve_trait_impl("base_tr", "FunTrait", TFun(TCon("Int"), TCon("String"))),
            type_link.TraitImpl("FunTrait", TFun(TCon("Int"), TVar("p"))),
        )
        # Duplicate field names in target_type raises TraitCoherenceError
        with self.assertRaises(TraitCoherenceError):
            linker.resolve_trait_impl(
                "base_tr",
                "RecTrait",
                TRecord((("a", TCon("Int")), ("a", TCon("Int")))),
            )

        # Early cutoff: reordering TRecord fields and alpha-renaming TFun/TRecord impl heads skips downstream
        linker.update_module(
            ModuleDef(
                module_id="base_tr",
                traits=(
                    TraitDef(
                        "FunTrait",
                        "a",
                        methods=(MethodSig("check_fn", (TFun(TCon("Int"), TCon("Int")),), TCon("Bool")),),
                    ),
                    TraitDef(
                        "RecTrait",
                        "a",
                        methods=(
                            MethodSig(
                                "tag",
                                (TRecord((("a", TCon("Int")), ("b", TCon("Bool")))),),
                                TCon("String"),
                            ),
                        ),
                    ),
                    TraitDef(
                        "FnBox",
                        "a",
                        methods=(
                            MethodSig(
                                "apply_rec",
                                (TFun(TVar("a"), TRecord((("v", TVar("a")),))),),
                                TRecord((("v", TVar("a")),)),
                            ),
                        ),
                    ),
                ),
                impls=(
                    type_link.TraitImpl("FunTrait", TFun(TCon("Bool"), TVar("q2"))),
                    type_link.TraitImpl("FunTrait", TFun(TCon("Int"), TVar("p2"))),
                    type_link.TraitImpl("RecTrait", TRecord((("a", TCon("Int")),))),
                    type_link.TraitImpl("RecTrait", TRecord((("a", TVar("x2")), ("b", TCon("Bool"))))),
                    type_link.TraitImpl("FnBox", TCon("Int")),
                ),
            )
        )
        r2 = linker.check_workspace()
        self.assertEqual(r2.checked_modules, ("base_tr",))
        self.assertEqual(r2.skipped_modules, ("use_tr",))
        self.assertEqual(linker.recheck_count("use_tr"), 1)

        # Adding a TRecord TraitImpl in base_tr invalidates digest and forces use_tr re-check
        linker.update_module(
            ModuleDef(
                module_id="base_tr",
                traits=(
                    TraitDef(
                        "FunTrait",
                        "a",
                        methods=(MethodSig("check_fn", (TFun(TCon("Int"), TCon("Int")),), TCon("Bool")),),
                    ),
                    TraitDef(
                        "RecTrait",
                        "a",
                        methods=(
                            MethodSig(
                                "tag",
                                (TRecord((("a", TCon("Int")), ("b", TCon("Bool")))),),
                                TCon("String"),
                            ),
                        ),
                    ),
                    TraitDef(
                        "FnBox",
                        "a",
                        methods=(
                            MethodSig(
                                "apply_rec",
                                (TFun(TVar("a"), TRecord((("v", TVar("a")),))),),
                                TRecord((("v", TVar("a")),)),
                            ),
                        ),
                    ),
                ),
                impls=(
                    type_link.TraitImpl("FunTrait", TFun(TCon("Bool"), TVar("q2"))),
                    type_link.TraitImpl("FunTrait", TFun(TCon("Int"), TVar("p2"))),
                    type_link.TraitImpl("RecTrait", TRecord((("a", TCon("Int")),))),
                    type_link.TraitImpl("RecTrait", TRecord((("a", TVar("x2")), ("b", TCon("Bool"))))),
                    type_link.TraitImpl("RecTrait", TRecord((("c", TCon("String")),))),
                    type_link.TraitImpl("FnBox", TCon("Int")),
                ),
            )
        )
        r3 = linker.check_workspace()
        self.assertEqual(r3.checked_modules, ("base_tr", "use_tr"))
        self.assertEqual(linker.recheck_count("use_tr"), 2)

        # Changing TFun/TRecord inside MethodSig invalidates digest and re-checks downstream
        linker.update_module(
            ModuleDef(
                module_id="base_tr",
                traits=(
                    TraitDef(
                        "FunTrait",
                        "a",
                        methods=(MethodSig("check_fn", (TFun(TCon("Int"), TCon("Int")),), TCon("Bool")),),
                    ),
                    TraitDef(
                        "RecTrait",
                        "a",
                        methods=(
                            MethodSig(
                                "tag",
                                (TRecord((("a", TCon("Int")), ("b", TCon("Bool")))),),
                                TCon("String"),
                            ),
                        ),
                    ),
                    TraitDef(
                        "FnBox",
                        "a",
                        methods=(
                            MethodSig(
                                "apply_rec",
                                (TFun(TVar("a"), TRecord((("w", TVar("a")),))),),
                                TRecord((("v", TVar("a")),)),
                            ),
                        ),
                    ),
                ),
                impls=(
                    type_link.TraitImpl("FunTrait", TFun(TCon("Bool"), TVar("q2"))),
                    type_link.TraitImpl("FunTrait", TFun(TCon("Int"), TVar("p2"))),
                    type_link.TraitImpl("RecTrait", TRecord((("a", TCon("Int")),))),
                    type_link.TraitImpl("RecTrait", TRecord((("a", TVar("x2")), ("b", TCon("Bool"))))),
                    type_link.TraitImpl("FnBox", TCon("Int")),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            linker.check_workspace()

    def test_unification_identical_vars_and_symmetric_occurs_check(self) -> None:
        """Verify unifying identical/aliased type variables and symmetric occurs checks in both directions."""
        linker = self._linker()

        # Identical variables under active substitution in HM inference and repeated-var TraitImpl resolution
        same_var_expr = App(
            Lam(
                "k",
                Record(
                    (
                        ("a", App(Var("k"), Lam("x", Lam("y", App(Var("x"), Var("y")))))),
                        ("b", App(Var("k"), Lam("p", Var("p")))),
                    )
                ),
            ),
            Lam("z", Var("z")),
        )
        linker.register_module(
            ModuleDef(
                module_id="uni_sym",
                traits=(TraitDef("SameFn", "a"),),
                impls=(type_link.TraitImpl("SameFn", TFun(TVar("a"), TVar("a"))),),
                bindings=(BindingDef("same_fn", same_var_expr),),
            )
        )
        linker.check_workspace()

        fn_ty = TFun(TVar("t0"), TVar("t1"))
        self.assertEqual(
            linker.query_binding_type("uni_sym", "same_fn"),
            Scheme(
                ("t0", "t1"),
                TRecord((("a", TFun(fn_ty, fn_ty)), ("b", TFun(fn_ty, fn_ty)))),
            ),
        )
        self.assertEqual(
            linker.resolve_trait_impl("uni_sym", "SameFn", TFun(TVar("b"), TVar("b"))),
            type_link.TraitImpl("SameFn", TFun(TVar("a"), TVar("a"))),
        )
        self.assertEqual(
            linker.resolve_trait_impl("uni_sym", "SameFn", TFun(TVar("a"), TVar("a"))),
            type_link.TraitImpl("SameFn", TFun(TVar("a"), TVar("a"))),
        )

        # Symmetric occurs checks: compound term containing v constrained first, then unified with TVar(v)
        sym_rec_occurs = Lam(
            "x",
            App(
                Lam(
                    "f",
                    Record(
                        (
                            ("a", App(Var("f"), Record((("v", Var("x")),)))),
                            ("b", App(Var("f"), Var("x"))),
                        )
                    ),
                ),
                Lam("z", Var("z")),
            ),
        )
        sym_fun_occurs = Lam(
            "x",
            App(
                Lam(
                    "f",
                    Record(
                        (
                            ("a", App(Var("f"), Lam("y", Var("x")))),
                            ("b", App(Var("f"), Var("x"))),
                        )
                    ),
                ),
                Lam("z", Var("z")),
            ),
        )
        for name, expr in (("sym_rec", sym_rec_occurs), ("sym_fun", sym_fun_occurs)):
            with self.subTest(case=name):
                mod_id = f"fail_{name}"
                linker.register_module(ModuleDef(module_id=mod_id, bindings=(BindingDef("bad", expr),)))
                with self.assertRaises(TypeCheckError) as ctx:
                    linker.check_workspace()
                self.assertEqual(ctx.exception.module_id, mod_id)
                self.assertEqual(ctx.exception.binding_name, "bad")
                linker.remove_module(mod_id)

    def test_diamond_dependency_update_and_supertrait_hierarchy(self) -> None:
        """Verify diamond module update invalidation, transitive supertrait visibility, and diamond supertrait entailment."""
        linker = self._linker()

        # 1. Diamond module dependency graph for update_module invalidation
        linker.register_module(ModuleDef(module_id="root", bindings=(BindingDef("r", Lit("Int")),)))
        linker.register_module(ModuleDef(module_id="left", imports=("root",), bindings=(BindingDef("l", Var("r")),)))
        linker.register_module(ModuleDef(module_id="right", imports=("root",), bindings=(BindingDef("ri", Var("r")),)))
        linker.register_module(
            ModuleDef(
                module_id="join",
                imports=("left", "right"),
                bindings=(BindingDef("j", Record((("l", Var("l")), ("r", Var("ri"))))),),
            )
        )
        linker.register_module(ModuleDef(module_id="iso", bindings=(BindingDef("i", Lit("Bool")),)))
        linker.check_workspace()

        linker.update_module(ModuleDef(module_id="root", bindings=(BindingDef("r", Lit("String")),)))
        self.assertFalse(linker.is_module_checked("root"))
        self.assertFalse(linker.is_module_checked("left"))
        self.assertFalse(linker.is_module_checked("right"))
        self.assertFalse(linker.is_module_checked("join"))
        self.assertTrue(linker.is_module_checked("iso"))

        diamond_report = linker.check_workspace()
        self.assertEqual(set(diamond_report.checked_modules), {"root", "left", "right", "join"})
        self.assertEqual(diamond_report.skipped_modules, ("iso",))
        self.assertLess(diamond_report.checked_modules.index("root"), diamond_report.checked_modules.index("left"))
        self.assertLess(diamond_report.checked_modules.index("root"), diamond_report.checked_modules.index("right"))
        self.assertLess(diamond_report.checked_modules.index("left"), diamond_report.checked_modules.index("join"))
        self.assertLess(diamond_report.checked_modules.index("right"), diamond_report.checked_modules.index("join"))

        # 2. Direct import defining a trait whose supertrait lives only in a transitive (non-direct) import
        linker.register_module(ModuleDef(module_id="sup_a", traits=(TraitDef("BaseTrait", "t"),)))
        linker.register_module(
            ModuleDef(
                module_id="sup_b",
                imports=("sup_a",),
                traits=(TraitDef("SubTrait", "t", supertraits=("BaseTrait",)),),
            )
        )
        linker.register_module(
            ModuleDef(
                module_id="sup_c",
                imports=("sup_b",),
                traits=(TraitDef("LeafTrait", "t", supertraits=("SubTrait",)),),
            )
        )
        sup_report = linker.check_workspace()
        self.assertTrue(linker.is_module_checked("sup_c"))
        self.assertEqual(set(sup_report.checked_modules), {"sup_a", "sup_b", "sup_c"})

        # 3. Diamond supertrait hierarchy: valid entailment vs missing ancestor/branch impl
        linker.register_module(
            ModuleDef(
                module_id="dia_traits",
                type_decls=("OkTy", "BadTy"),
                traits=(
                    TraitDef("SR", "a"),
                    TraitDef("SL", "a", supertraits=("SR",)),
                    TraitDef("SRi", "a", supertraits=("SR",)),
                    TraitDef("SB", "a", supertraits=("SL", "SRi")),
                ),
                impls=(
                    type_link.TraitImpl("SR", TCon("OkTy")),
                    type_link.TraitImpl("SL", TCon("OkTy")),
                    type_link.TraitImpl("SRi", TCon("OkTy")),
                    type_link.TraitImpl("SB", TCon("OkTy")),
                ),
            )
        )
        linker.check_workspace()
        self.assertTrue(linker.is_module_checked("dia_traits"))

        linker.update_module(
            ModuleDef(
                module_id="dia_traits",
                type_decls=("OkTy", "BadTy"),
                traits=(
                    TraitDef("SR", "a"),
                    TraitDef("SL", "a", supertraits=("SR",)),
                    TraitDef("SRi", "a", supertraits=("SR",)),
                    TraitDef("SB", "a", supertraits=("SL", "SRi")),
                ),
                impls=(
                    type_link.TraitImpl("SR", TCon("BadTy")),
                    type_link.TraitImpl("SL", TCon("BadTy")),
                    type_link.TraitImpl("SB", TCon("BadTy")),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError) as ctx_dia:
            linker.check_workspace()
        self.assertEqual(ctx_dia.exception.trait_name, "SB")


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T03:29:10Z
# LAST_CHANGED: 2026-11-19T03:27:49Z
# CHANGES:
# - [2026-11-19T03:08:57Z] [kind:new] [Lines: 4-63, 76-200, 206-211, 213-236, 253-406, 409-413, 415-418, 421-423, 435-436, 438-440, 454-458, 460-462, 464-469, 472-475, 508-510, 518-525, 585-724, 726-731, 733-743, 772, 781-783, 793-810, 815-817, 827-831, 834-839, 841-843, 853-857, 860-863, 955-956, 965-967, 970-972, 1012-1015, 1034-1057, 1068-1137] Delta: Added LifecycleTestCase unit tests for TypeLinkerImpl covering registration, updates, removals, HM inference, trait coherence, early cutoff, and batch atomicity | Why: Verify all TypeLinker and TypeLinkerImpl contracts, invariants, preconditions, and postconditions
# - [2026-11-19T03:13:28Z] [kind:fix] [Lines: 64-75, 201-205, 212, 237-252, 420, 424-434, 437, 441-453, 459, 463, 470-471, 476-487, 489-490, 492-493, 501-507, 511-517, 526-584, 725, 732, 744-771, 773-780, 784-792, 811-814, 818-826, 832-833, 840, 844-852, 858-859, 864-918, 920, 922-951, 953-954, 957-964, 968-969, 973-1011, 1016-1033, 1058-1067, del@421] Delta: Expanded TypeLinkerImplTest with coherence rollback, snapshot preservation, full digest early cutoff, unsorted/empty record normalization, freshening resolution, arity/visibility TraitMethodCall, and batch dependency drop | Why: Resolve all test_spec_qa coverage and assertion strength gaps against type_link, type_link_ext, and type_link_impl contracts
# - [2026-11-19T03:15:10Z] [kind:fix] [Lines: 407-408, del@421] Delta: Moved Box Eq/Ord TraitImpl declarations from types_mod to traits_mod where Box, Eq, and Ord are declared | Why: Satisfy the orphan rule in test_trait_methods_resolution_and_transitive_impl_visibility
# - [2026-11-19T03:19:20Z] [kind:fix] [Lines: 414, 419, 488, 491, 494-500, 919, 921, 952] Delta: Fixed ambiguous Pair freshening query using unique TagPair and asserted TraitCoherenceError for ambiguous Pair; updated r4_impl/r5 to expect transitive TraitImpl re-check of leaf | Why: Resolve QA feedback on unique trait impl resolution vs ambiguity and transitive TraitImpl coherence invalidation
# - [2026-11-19T03:25:16Z] [kind:fix] [Lines: 1138-1292, 1308-1655] Delta: Added tests for TFun/TRecord MethodSig and TraitImpl, identical-var unification, symmetric occurs check, duplicate-field resolve error, local resolve, diamond module update, transitive supertrait visibility, and diamond supertrait entailment | Why: Address all coverage feedback scenarios against type_link, type_link_ext, and type_link_impl contracts
# - [2026-11-19T03:27:49Z] [kind:fix] [Lines: 1293-1307] Delta: Constrained res_fun receiver lambda parameter to Int so FunTrait dispatch resolves uniquely to TFun(Int, TVar(p)) | Why: Resolve QA finding where unconstrained Lam('n', Lit('Int')) receiver matched both FunTrait(Int->p) and FunTrait(Bool->q)
# COVERAGE_AUDIT: 2026-11-19T03:29:10Z
# QA_AUDIT: 2026-11-19T03:28:47Z
# TEST_REQ_AUDIT: 2026-11-19T03:28:06Z
# --- END AUTOFAB METADATA ---

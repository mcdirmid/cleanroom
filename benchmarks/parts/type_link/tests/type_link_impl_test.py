"""Unit tests for the incremental Hindley-Milner type checker and module linker."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from benchmarks.parts.type_link.lib.type_link import (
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
        TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TProj,
    TypeCheckError,
    UnknownModuleError,
    Var,
)
from benchmarks.parts.type_link.lib.type_link_impl import TypeLinkerImpl


def _alpha_equiv_term(
    a: object,
    b: object,
    a_vars: dict[str, int],
    b_vars: dict[str, int],
) -> bool:
    if isinstance(a, TVar) and isinstance(b, TVar):
        if a.name in a_vars or b.name in b_vars:
            return a_vars.get(a.name) == b_vars.get(b.name)
        return a.name == b.name
    if isinstance(a, TCon) and isinstance(b, TCon):
        return (
            a.name == b.name
            and len(a.args) == len(b.args)
            and all(_alpha_equiv_term(x, y, a_vars, b_vars) for x, y in zip(a.args, b.args))
        )
    if isinstance(a, TFun) and isinstance(b, TFun):
        return _alpha_equiv_term(a.param, b.param, a_vars, b_vars) and _alpha_equiv_term(
            a.ret, b.ret, a_vars, b_vars
        )
    if isinstance(a, TRecord) and isinstance(b, TRecord):
        fa = sorted(a.fields, key=lambda kv: kv[0])
        fb = sorted(b.fields, key=lambda kv: kv[0])
        return len(fa) == len(fb) and all(
            k1 == k2 and _alpha_equiv_term(v1, v2, a_vars, b_vars)
            for (k1, v1), (k2, v2) in zip(fa, fb)
        )
    if isinstance(a, TProj) and isinstance(b, TProj):
        return (
            a.trait_name == b.trait_name
            and a.assoc_name == b.assoc_name
            and _alpha_equiv_term(a.target, b.target, a_vars, b_vars)
        )
    return a == b


def _alpha_equiv_scheme(actual: Scheme, expected: Scheme) -> bool:
    if len(actual.quantified) != len(expected.quantified) or len(actual.constraints) != len(
        expected.constraints
    ):
        return False
    a_vars = {v: i for i, v in enumerate(actual.quantified)}
    b_vars = {v: i for i, v in enumerate(expected.quantified)}
    if len(a_vars) != len(actual.quantified) or len(b_vars) != len(expected.quantified):
        return False
    if not _alpha_equiv_term(actual.body, expected.body, a_vars, b_vars):
        return False
    ca = sorted(actual.constraints, key=lambda c: (c.trait_name, str(c.target)))
    cb = sorted(expected.constraints, key=lambda c: (c.trait_name, str(c.target)))
    return all(
        x.trait_name == y.trait_name
        and _alpha_equiv_term(x.target, y.target, a_vars, b_vars)
        for x, y in zip(ca, cb)
    )


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit test suite for TypeLinkerImpl."""

    target = TypeLinkerImpl

    def test_register_and_check_let_polymorphism(self) -> None:
        """Verify polymorphic let-generalization, instantiation, and record inference."""
        mod = ModuleDef(
            module_id="core",
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef(
                    "pair",
                    Let(
                        "f",
                        Lam("z", Var("z")),
                        Record(
                            (
                                ("second", App(Var("f"), Lit("Bool"))),
                                ("first", App(Var("f"), Lit("Int"))),
                            )
                        ),
                    ),
                ),
                BindingDef(
                    "fst",
                    FieldAccess(Var("pair"), "first"),
                ),
            ),
        )
        self.sut.register_module(mod)
        self.assertIn("core", self.sut.module_ids())
        self.assertFalse(self.sut.is_module_checked("core"))
        self.assertEqual(self.sut.recheck_count("core"), 0)

        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("core",))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 3)
        self.assertTrue(self.sut.is_module_checked("core"))
        self.assertEqual(self.sut.recheck_count("core"), 1)

        id_scheme = self.sut.query_binding_type("core", "id")
        self.assertTrue(_alpha_equiv_scheme(id_scheme, Scheme(("t0",), TFun(TVar("t0"), TVar("t0")))))

        pair_scheme = self.sut.query_binding_type("core", "pair")
        self.assertEqual(
            pair_scheme,
            Scheme((), TRecord((("first", TCon("Int")), ("second", TCon("Bool"))))),
        )
        self.assertEqual(self.sut.query_binding_type("core", "fst"), Scheme((), TCon("Int")))

    def test_early_cutoff_memoization_and_digest_change(self) -> None:
        """Verify early cutoff skips dependents when normalized signature is unchanged."""
        core = ModuleDef(
            module_id="core",
            bindings=(BindingDef("id", Lam("x", Var("x"))),),
        )
        app = ModuleDef(
            module_id="app",
            imports=("core",),
            bindings=(BindingDef("use_id", App(Var("core.id"), Lit("Int"))),),
        )
        self.sut.register_module(core)
        self.sut.register_module(app)
        first_report = self.sut.check_workspace()
        self.assertEqual(first_report.checked_modules, ("core", "app"))
        self.assertEqual(self.sut.recheck_count("core"), 1)
        self.assertEqual(self.sut.recheck_count("app"), 1)

        core_same_sig = ModuleDef(
            module_id="core",
            bindings=(BindingDef("id", Let("unused", Lit("Int"), Lam("y", Var("y")))),),
        )
        self.sut.update_module(core_same_sig)
        self.assertFalse(self.sut.is_module_checked("core"))
        self.assertFalse(self.sut.is_module_checked("app"))

        cutoff_report = self.sut.check_workspace()
        self.assertEqual(cutoff_report.checked_modules, ("core",))
        self.assertEqual(cutoff_report.skipped_modules, ("app",))
        self.assertEqual(self.sut.recheck_count("core"), 2)
        self.assertEqual(self.sut.recheck_count("app"), 1)
        self.assertTrue(self.sut.is_module_checked("app"))

        core_changed_sig = ModuleDef(
            module_id="core",
            bindings=(BindingDef("id", Lam("x", Lit("Bool"))),),
        )
        self.sut.update_module(core_changed_sig)
        recheck_report = self.sut.check_workspace()
        self.assertEqual(recheck_report.checked_modules, ("core", "app"))
        self.assertEqual(self.sut.recheck_count("app"), 2)
        self.assertEqual(self.sut.query_binding_type("app", "use_id"), Scheme((), TCon("Bool")))

    def test_trait_coherence_supertraits_and_method_call(self) -> None:
        """Verify trait definitions, supertrait entailment, method calls, and resolution."""
        eq_trait = TraitDef(
            name="Eq",
            type_param="a",
            methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
        )
        ord_trait = TraitDef(
            name="Ord",
            type_param="a",
            supertraits=("Eq",),
            methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),),
        )
        base = ModuleDef(
            module_id="traits",
            type_decls=("Box",),
            traits=(eq_trait, ord_trait),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Ord", TCon("Int")),
                TraitImpl("Eq", TCon("Box", (TVar("t"),))),
            ),
            bindings=(
                BindingDef(
                    "check_eq",
                    TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Int"),)),
                ),
                BindingDef(
                    "check_cmp",
                    TraitMethodCall("Ord", "cmp", Lit("Int"), (Lit("Int"),)),
                ),
            ),
        )
        self.sut.register_module(base)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("traits", "check_eq"), Scheme((), TCon("Bool")))
        self.assertEqual(self.sut.query_binding_type("traits", "check_cmp"), Scheme((), TCon("Int")))
        resolved = self.sut.resolve_trait_impl("traits", "Eq", TCon("Box", (TCon("Int"),)))
        self.assertEqual(resolved.trait_name, "Eq")

    def test_apply_workspace_batch_and_remove_module(self) -> None:
        """Verify atomic workspace batch commit and clean module removal."""
        m1 = ModuleDef("m1", bindings=(BindingDef("x", Lit("Int")),))
        m2 = ModuleDef("m2", imports=("m1",), bindings=(BindingDef("y", Var("x")),))
        report = self.sut.apply_workspace_batch(upserts=(m1, m2))
        self.assertEqual(report.checked_modules, ("m1", "m2"))
        self.assertEqual(report.total_bindings, 2)

        report2 = self.sut.apply_workspace_batch(upserts=(), removals=("m2",))
        self.assertEqual(report2.skipped_modules, ("m1",))
        self.sut.remove_module("m1")
        self.assertEqual(tuple(self.sut.module_ids()), ())

    def test_register_errors(self) -> None:
        """Verify duplicate module, self-cycle, and missing import errors on register."""
        self.sut.register_module(ModuleDef("a"))
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(ModuleDef("a"))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.register_module(ModuleDef("self_mod", imports=("self_mod",)))
        with self.assertRaises(MissingImportError):
            self.sut.register_module(ModuleDef("b", imports=("missing",)))

    def test_update_and_remove_errors(self) -> None:
        """Verify unknown module, missing import, and cycle errors on update and remove."""
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(ModuleDef("missing"))
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("missing")

        self.sut.register_module(ModuleDef("a"))
        self.sut.register_module(ModuleDef("b", imports=("a",)))
        with self.assertRaises(MissingImportError):
            self.sut.remove_module("a")
        with self.assertRaises(MissingImportError):
            self.sut.update_module(ModuleDef("a", imports=("nope",)))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(ModuleDef("a", imports=("b",)))

    def test_type_check_and_occurs_check_errors(self) -> None:
        """Verify occurs check, unbound var, record field mismatch, and query errors."""
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("missing", "x")

        self.sut.register_module(ModuleDef("unchecked", bindings=(BindingDef("x", Lit("Int")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("unchecked", "x")

        self.sut.register_module(
            ModuleDef("omega", bindings=(BindingDef("bad", Lam("x", App(Var("x"), Var("x")))),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(ModuleDef("dup_rec", bindings=(BindingDef("r", Record((("a", Lit("Int")), ("a", Lit("Int"))))),)),)
            )

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(ModuleDef("bad_field", bindings=(BindingDef("f", FieldAccess(Record((("a", Lit("Int")),)), "b")),)),)
            )

    def test_trait_coherence_errors(self) -> None:
        """Verify orphan rule, overlap, supertrait cycle, missing entailment, and resolve errors."""
        eq = TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),))
        self.sut.register_module(ModuleDef("traits", type_decls=("Box",), traits=(eq,)))
        self.sut.check_workspace()

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(ModuleDef("orphan", imports=("traits",), impls=(TraitImpl("Eq", TCon("Int")),)),)
            )

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "overlap",
                        imports=("traits",),
                        type_decls=("Wrap",),
                        impls=(
                            TraitImpl("Eq", TCon("Wrap", (TVar("x"),))),
                            TraitImpl("Eq", TCon("Wrap", (TCon("Int"),))),
                        ),
                    ),
                )
            )

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "cyc",
                        traits=(
                            TraitDef("T1", "a", ("T2",)),
                            TraitDef("T2", "a", ("T1",)),
                        ),
                    ),
                )
            )

        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("missing", "Eq", TCon("Int"))

        with self.assertRaises(TypeCheckError):
            self.sut.resolve_trait_impl("traits", "Eq", TCon("Int"))

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "dup_sig",
                        traits=(
                            TraitDef(
                                "RecSig",
                                "a",
                                (),
                                (MethodSig("m", (TRecord((("x", TCon("Int")), ("x", TCon("Bool")))),), TCon("Int")),),
                            ),
                        ),
                    ),
                )
            )

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "dup_impl",
                        imports=("traits",),
                        impls=(TraitImpl("Eq", TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),),
                    ),
                )
            )

    def test_transitive_trait_impl_invalidation(self) -> None:
        """Verify changing an upstream TraitImpl re-checks transitive dependents."""
        base = ModuleDef(
            module_id="base",
            type_decls=("BoxA", "BoxB"),
            traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
            impls=(TraitImpl("Eq", TCon("BoxA")),),
            bindings=(BindingDef("id_fn", Lam("x", Var("x"))),),
        )
        mid = ModuleDef(
            module_id="mid",
            imports=("base",),
            bindings=(BindingDef("use_id", App(Var("base.id_fn"), Lit("Int"))),),
        )
        leaf = ModuleDef(
            module_id="leaf",
            imports=("mid",),
            bindings=(BindingDef("leaf_val", Var("mid.use_id")),),
        )
        self.sut.apply_workspace_batch(upserts=(base, mid, leaf))
        self.assertEqual(self.sut.recheck_count("leaf"), 1)

        self.sut.update_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxA", "BoxB"),
                traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
                impls=(TraitImpl("Eq", TCon("BoxB")),),
                bindings=(BindingDef("id_fn", Lam("x", Var("x"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "mid", "leaf"))
        self.assertEqual(self.sut.recheck_count("leaf"), 2)

    def test_qualified_schemes_bounded_impls_assoc_types_and_sccs(self) -> None:
        """Verify qualified schemes, supertrait reduction, bounded impls, TProj, SCCs, and value restriction."""
        eq = TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),))
        ord_t = TraitDef("Ord", "a", ("Eq",), (MethodSig("cmp", (TVar("a"),), TCon("Int")),))
        iter_t = TraitDef(
            "Iter",
            "a",
            (),
            (MethodSig("next", (), TProj(TVar("a"), "Iter", "Item")),),
            assoc_types=("Item",),
        )
        mod = ModuleDef(
            module_id="adv",
            type_decls=("Box", "IntList"),
            traits=(eq, ord_t, iter_t),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Ord", TCon("Int")),
                TraitImpl("Eq", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                TraitImpl("Ord", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Ord", TVar("a")),)),
                TraitImpl("Iter", TCon("IntList"), assoc_bindings=(("Item", TCon("Int")),)),
            ),
            bindings=(
                BindingDef("poly_eq", Lam("x", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)))),
                BindingDef(
                    "super_reduced",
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
                    "iter_head",
                    Lam("xs", TraitMethodCall("Iter", "next", Var("xs"), ())),
                ),
                BindingDef("even", Lam("n", App(Var("odd"), Var("n")))),
                BindingDef("odd", Lam("n", App(Var("even"), Var("n")))),
            ),
        )
        self.sut.apply_workspace_batch(upserts=(mod,))
        self.assertTrue(
            _alpha_equiv_scheme(
                self.sut.query_binding_type("adv", "poly_eq"),
                Scheme(("t0",), TFun(TVar("t0"), TCon("Bool")), (TraitConstraint("Eq", TVar("t0")),)),
            )
        )
        self.assertTrue(
            _alpha_equiv_scheme(
                self.sut.query_binding_type("adv", "super_reduced"),
                Scheme(
                    ("t0",),
                    TFun(TVar("t0"), TRecord((("a", TCon("Bool")), ("b", TCon("Int"))))),
                    (TraitConstraint("Ord", TVar("t0")),),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "val_rest",
                        bindings=(BindingDef("bad_poly", App(Lam("x", Var("x")), Lam("y", Var("y")))),),
                    ),
                )
            )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_bound",
                        imports=("adv",),
                        type_decls=("PairBox",),
                        impls=(TraitImpl("Ord", TCon("PairBox", (TVar("a"),)), bounds=()),),
                    ),
                )
            )

    def test_qualified_cross_module_var_and_cyclic_bound_discharge(self) -> None:
        base = ModuleDef(
            "base",
            type_decls=("Int",),
            traits=(
                TraitDef(
                    "Cyclic",
                    "a",
                    methods=(MethodSig("ping", (), TCon("Int")),),
                ),
            ),
            bindings=(BindingDef("id_fn", Lam("x", Var("x"))),),
        )
        client = ModuleDef(
            "client",
            imports=("base",),
            bindings=(
                BindingDef("use_bare", Var("id_fn")),
                BindingDef("use_qual", Var("base.id_fn")),
            ),
        )
        self.sut.apply_workspace_batch(upserts=(base, client))
        self.assertTrue(
            _alpha_equiv_scheme(
                self.sut.query_binding_type("client", "use_qual"),
                self.sut.query_binding_type("client", "use_bare"),
            )
        )

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_cycle",
                        imports=("base",),
                        impls=(
                            TraitImpl(
                                "Cyclic",
                                TCon("Int"),
                                bounds=(TraitConstraint("Cyclic", TCon("Int")),),
                            ),
                        ),
                        bindings=(
                            BindingDef(
                                "hit",
                                TraitMethodCall("Cyclic", "ping", Lit("Int"), ()),
                            ),
                        ),
                    ),
                )
            )

    def test_duplicate_trait_method_and_duplicate_import_and_invisible_trait_call(self) -> None:
        base = ModuleDef(
            "base",
            type_decls=("Int",),
            traits=(TraitDef("Show", "a", methods=(MethodSig("show", (), TCon("Int")),)),),
            bindings=(BindingDef("val", Lit("Int")),),
        )
        dup_imp = ModuleDef(
            "dup_imp",
            imports=("base", "base"),
            bindings=(BindingDef("x", Var("base.val")),),
        )
        report = self.sut.apply_workspace_batch(upserts=(base, dup_imp))
        self.assertEqual(report.checked_modules, ("base", "dup_imp"))

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "dup_method_mod",
                        traits=(
                            TraitDef(
                                "Bad",
                                "a",
                                methods=(
                                    MethodSig("m", (), TCon("Int")),
                                    MethodSig("m", (TCon("Int"),), TCon("Int")),
                                ),
                            ),
                        ),
                    ),
                )
            )

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_call",
                        imports=("base",),
                        bindings=(
                            BindingDef("c1", TraitMethodCall("Missing", "m", Lit("Int"), ())),
                        ),
                    ),
                )
            )

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "bad_method",
                        imports=("base",),
                        bindings=(
                            BindingDef("c2", TraitMethodCall("Show", "missing", Lit("Int"), ())),
                        ),
                    ),
                )
            )

    def test_scc_ambiguity_and_duplicate_record_fields_and_orphan_overlap(self) -> None:
        # [slug:type_link.check.scc_ambiguity]
        traits_mod = ModuleDef(
            "tmod",
            type_decls=("Int", "Box"),
            traits=(
                TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Int")),)),
                TraitDef("Marker", "a", methods=(MethodSig("mark", (), TCon("Int")),)),
            ),
            impls=(TraitImpl("Eq", TCon("Int")),),
        )
        self.sut.apply_workspace_batch(upserts=(traits_mod,))

        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "scc_ambig",
                        imports=("tmod",),
                        bindings=(
                            BindingDef(
                                "f",
                                Lam(
                                    "x",
                                    Let(
                                        "id",
                                        Lam("z", Var("z")),
                                        Let(
                                            "_unused",
                                            TraitMethodCall("Marker", "mark", Var("id"), ()),
                                            Var("x"),
                                        ),
                                    ),
                                ),
                            ),
                            BindingDef("g", Lam("y", App(Var("f"), Var("y")))),
                        ),
                    ),
                )
            )

        # [slug:type_link.check.duplicate_record_fields]
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "dup_rec",
                        bindings=(
                            BindingDef("r", Record((("a", Lit("Int")), ("a", Lit("Bool"))))),
                        ),
                    ),
                )
            )

        # [slug:type_link.check.orphan_overlap_supertrait]
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    ModuleDef(
                        "orphan_mod",
                        imports=("tmod",),
                        impls=(TraitImpl("Eq", TCon("Other")),),
                    ),
                )
            )

    def test_empty_batch_remove_upsert_import_order_and_unregistered_queries(self) -> None:
        left = ModuleDef("left", bindings=(BindingDef("x", Lit("Int")),))
        right = ModuleDef("right", bindings=(BindingDef("x", Lit("Bool")),))
        consumer = ModuleDef(
            "consumer",
            imports=("left", "right"),
            bindings=(
                BindingDef("bare_x", Var("x")),
                BindingDef("right_x", Var("right.x")),
            ),
        )
        self.sut.apply_workspace_batch(upserts=(left, right, consumer))
        self.assertEqual(self.sut.query_binding_type("consumer", "bare_x"), Scheme((), TCon("Int")))
        self.assertEqual(self.sut.query_binding_type("consumer", "right_x"), Scheme((), TCon("Bool")))

        empty_report = self.sut.apply_workspace_batch((), ())
        self.assertEqual(empty_report.checked_modules, ())
        self.assertEqual(set(empty_report.skipped_modules), {"left", "right", "consumer"})
        self.assertLess(
            empty_report.skipped_modules.index("left"),
            empty_report.skipped_modules.index("consumer"),
        )
        self.assertLess(
            empty_report.skipped_modules.index("right"),
            empty_report.skipped_modules.index("consumer"),
        )

        self.sut.apply_workspace_batch(
            upserts=(ModuleDef("consumer", imports=("left", "right"), bindings=(BindingDef("bare_x", Var("x")),)),),
            removals=("consumer",),
        )
        self.assertEqual(self.sut.recheck_count("consumer"), 1)

        self.assertFalse(self.sut.is_module_checked("nonexistent"))
        self.assertEqual(self.sut.recheck_count("nonexistent"), 0)

    def test_tproj_missing_assoc_and_cyclic_projection_and_certified_digest(self) -> None:
        self.assertIsNone(self.sut.certified_signature_digest("proj"))
        cyc_trait = TraitDef(
            "Cyc",
            "a",
            methods=(MethodSig("cyc", (), TProj(TVar("a"), "Cyc", "Out")),),
            assoc_types=("Out",),
        )
        miss_trait = TraitDef(
            "Miss",
            "a",
            methods=(MethodSig("miss", (), TProj(TVar("a"), "Miss", "Missing")),),
            assoc_types=("Other",),
        )
        mod = ModuleDef(
            "proj",
            type_decls=("Int",),
            traits=(cyc_trait, miss_trait),
            impls=(
                TraitImpl(
                    "Cyc",
                    TCon("Int"),
                    assoc_bindings=(("Out", TProj(TCon("Int"), "Cyc", "Out")),),
                ),
                TraitImpl("Miss", TCon("Int"), assoc_bindings=(("Other", TCon("Int")),)),
            ),
            bindings=(
                BindingDef("cyc_val", TraitMethodCall("Cyc", "cyc", Lit("Int"), ())),
                BindingDef("miss_val", TraitMethodCall("Miss", "miss", Lit("Int"), ())),
            ),
        )
        self.sut.register_module(mod)
        self.assertIsNone(self.sut.certified_signature_digest("proj"))
        self.sut.check_workspace()
        digest_before = self.sut.certified_signature_digest("proj")
        self.assertIsNotNone(digest_before)
        self.assertEqual(
            self.sut.query_binding_type("proj", "cyc_val"),
            Scheme((), TProj(TCon("Int"), "Cyc", "Out")),
        )
        self.assertEqual(
            self.sut.query_binding_type("proj", "miss_val"),
            Scheme((), TProj(TCon("Int"), "Miss", "Missing")),
        )
        self.sut.update_module(mod)
        self.assertEqual(self.sut.certified_signature_digest("proj"), digest_before)


if __name__ == "__main__":
    unittest.main()

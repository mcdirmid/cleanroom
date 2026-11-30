"""Unit tests for incremental Hindley-Milner type checker and linker."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from type_link_old.lib_b import type_link_old_impl
from type_link_old.lib_b.type_link_old import (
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
    TraitCoherenceError,
    TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    Var,
)


def _nest_box(depth: int, inner: TypeTerm) -> TypeTerm:
    """Wrap inner in depth nested Box type constructors."""
    cur = inner
    for _ in range(depth):
        cur = TCon("Box", (cur,))
    return cur


class TypeLinkerImplTest(LifecycleTestCase):
    """Contract verification suite for TypeLinkerImpl."""

    target = type_link_old_impl

    def test_register_and_query_initial_state(self) -> None:  # [slug:type_link_old.register.ok] [slug:type_link_old_impl.register.init_state]
        """Verify module registration stores unchecked state with zero recheck count."""
        mod_a = ModuleDef(module_id="a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef(module_id="b", imports=("a", "a"))
        self.sut.register_module(mod_a)
        self.sut.register_module(mod_b)

        self.assertEqual(set(self.sut.module_ids()), {"a", "b"})
        self.assertEqual(self.sut.get_module("a"), mod_a)
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)
        self.assertFalse(self.sut.is_module_checked("unregistered"))
        self.assertEqual(self.sut.recheck_count("unregistered"), 0)

    def test_register_duplicate_module_raises(self) -> None:  # [slug:type_link_old.register.duplicate]
        """Verify registering an existing module identifier raises DuplicateModuleError."""
        mod_a = ModuleDef(module_id="a")
        self.sut.register_module(mod_a)
        with self.assertRaises(DuplicateModuleError) as ctx:
            self.sut.register_module(mod_a)
        self.assertIn("a", str(ctx.exception))

    def test_register_self_cycle_raises(self) -> None:  # [slug:type_link_old.register.self_cycle]
        """Verify self-importing module registration raises ModuleDependencyCycleError."""
        mod_a = ModuleDef(module_id="a", imports=("a",))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.register_module(mod_a)

    def test_register_missing_import_raises(self) -> None:  # [slug:type_link_old.register.missing_import]
        """Verify registering a module with an unregistered import raises MissingImportError."""
        mod_b = ModuleDef(module_id="b", imports=("missing",))
        with self.assertRaises(MissingImportError):
            self.sut.register_module(mod_b)

    def test_update_module_invalidates_transitive_dependents(self) -> None:  # [slug:type_link_old.update.ok]
        """Verify updating a module invalidates the module and its transitive dependents."""
        self.sut.register_module(ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),)))
        self.sut.register_module(ModuleDef("b", imports=("a",)))
        self.sut.register_module(ModuleDef("c", imports=("b",)))
        self.sut.check_workspace()

        self.assertTrue(self.sut.is_module_checked("c"))
        self.sut.update_module(ModuleDef("a", bindings=(BindingDef("x", Lit("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("c"))

    def test_update_unknown_module_raises(self) -> None:  # [slug:type_link_old.update.unknown]
        """Verify updating an unregistered module raises UnknownModuleError."""
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(ModuleDef("missing"))

    def test_update_missing_import_preserves_state(self) -> None:  # [slug:type_link_old.update.missing_import] [slug:type_link_old_impl.update.preserve_on_error]
        """Verify failed update due to missing import preserves prior definition and checked state."""
        orig_a = ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),))
        self.sut.register_module(orig_a)
        self.sut.check_workspace()

        with self.assertRaises(MissingImportError):
            self.sut.update_module(ModuleDef("a", imports=("ghost",)))

        self.assertEqual(self.sut.get_module("a"), orig_a)
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_update_cycle_rollback_preserves_state(self) -> None:  # [slug:type_link_old.update.cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag]
        """Verify introducing a multi-node dependency cycle on update rolls back cleanly."""
        orig_a = ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),))
        self.sut.register_module(orig_a)
        self.sut.register_module(ModuleDef("b", imports=("a",)))
        self.sut.register_module(ModuleDef("c", imports=("b",)))
        self.sut.check_workspace()

        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(ModuleDef("a", imports=("c",)))

        self.assertEqual(self.sut.get_module("a"), orig_a)
        self.assertTrue(self.sut.is_module_checked("a"))

    def test_remove_module_success_and_errors(self) -> None:
        """Verify module removal succeeds for unreferenced modules and fails otherwise."""
        self.sut.register_module(ModuleDef("a"))
        self.sut.register_module(ModuleDef("b", imports=("a",)))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.remove.unknown]
            self.sut.remove_module("missing")

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.remove.imported]
            self.sut.remove_module("a")

        self.sut.remove_module("b")  # [slug:type_link_old.remove.ok]
        self.assertEqual(list(self.sut.module_ids()), ["a"])

    def test_apply_workspace_batch_commit_and_empty_noop(self) -> None:  # [slug:type_link_old.batch.commit_ok]
        """Verify atomic batch upsert, removal-reupsert snapshot reset, and empty-batch reporting."""
        mod_a = ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        report1 = self.sut.apply_workspace_batch(upserts=(mod_a, mod_b))
        self.assertEqual(report1.checked_modules, ("a", "b"))
        self.assertEqual(report1.skipped_modules, ())
        self.assertEqual(report1.total_bindings, 2)

        empty_report = self.sut.apply_workspace_batch(upserts=(), removals=())
        self.assertEqual(empty_report.checked_modules, ())
        self.assertEqual(empty_report.skipped_modules, ("a", "b"))
        self.assertEqual(empty_report.total_bindings, 2)

        # Removing and re-upserting "a" in one batch resets count to 1 and forces "b" re-check.
        report2 = self.sut.apply_workspace_batch(upserts=(mod_a,), removals=("a",))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.recheck_count("b"), 2)
        self.assertEqual(report2.checked_modules, ("a", "b"))

    def test_apply_workspace_batch_staged_atomicity_errors(self) -> None:  # [slug:type_link_old_impl.batch.staged_atomicity]
        """Verify failed batches leave registered modules, snapshots, and counts unchanged."""
        mod_a = ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),))
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        self.sut.apply_workspace_batch(upserts=(mod_a, mod_b))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch(upserts=(), removals=("missing",))

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch(upserts=(), removals=("a",))

        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.missing_import]
            self.sut.apply_workspace_batch(upserts=(ModuleDef("c", imports=("missing",)),))

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.batch.cycle]
            self.sut.apply_workspace_batch(upserts=(ModuleDef("a", imports=("b",)),))

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.batch.coherence_error]
            self.sut.apply_workspace_batch(
                upserts=(ModuleDef("c", impls=(TraitImpl("Ghost", TCon("Int")),)),)
            )

        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.batch.type_error]
            self.sut.apply_workspace_batch(
                upserts=(ModuleDef("c", bindings=(BindingDef("bad", Var("nope")),)),)
            )

        self.assertEqual(set(self.sut.module_ids()), {"a", "b"})
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.query_binding_type("a", "x"), Scheme((), TCon("Int")))

    def test_hm_inference_scc_let_poly_records_and_query(self) -> None:  # [slug:type_link_old.check.ok] [slug:type_link_old.query.ok]
        """Verify HM inference across SCCs, let-polymorphism, imports, records, and queries."""
        mod_a = ModuleDef(
            module_id="a",
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef("val", Lit("Int")),
            ),
        )
        mod_b = ModuleDef(
            module_id="b",
            imports=("a",),
            bindings=(
                BindingDef("val", Lit("Bool")),
                BindingDef("pair_use", Var("a.val")),
                # Forward reference to "helper" exercises Tarjan SCC dependency ordering.
                BindingDef("use_helper", App(Var("helper"), Lit("Str"))),
                BindingDef("helper", Lam("s", Var("s"))),
                # Mutually recursive SCC bindings sharing monomorphic type variables.
                BindingDef("rec1", Lam("z", App(Var("rec2"), Var("z")))),
                BindingDef("rec2", Lam("w", App(Var("rec1"), Var("w")))),
                # Let-polymorphism over syntactic value and expansive local let.
                BindingDef(
                    "rec_demo",
                    Let(
                        "f",
                        Lam("x", Var("x")),
                        Let(
                            "mono",
                            App(Var("f"), Var("f")),
                            Record(
                                (
                                    ("z", App(Var("f"), Lit("Int"))),
                                    ("a", App(Var("mono"), Lit("Bool"))),
                                )
                            ),
                        ),
                    ),
                ),
                BindingDef(
                    "proj_field",
                    FieldAccess(Record((("b", Lit("Int")), ("a", Lit("Str")))), "a"),
                ),
                BindingDef("flip", Lam("x", Lam("y", Var("x")))),
            ),
        )
        self.sut.register_module(mod_a)
        self.sut.register_module(mod_b)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.total_bindings, 11)

        self.assertEqual(
            self.sut.query_binding_type("a", "id"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        self.assertEqual(self.sut.query_binding_type("b", "val"), Scheme((), TCon("Bool")))
        self.assertEqual(self.sut.query_binding_type("b", "pair_use"), Scheme((), TCon("Int")))
        self.assertEqual(
            self.sut.query_binding_type("b", "rec_demo"),
            Scheme((), TRecord((("a", TCon("Bool")), ("z", TCon("Int"))))),
        )
        self.assertEqual(self.sut.query_binding_type("b", "proj_field"), Scheme((), TCon("Str")))
        self.assertEqual(
            self.sut.query_binding_type("b", "flip"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TFun(TVar("t1"), TVar("t0")))),
        )

    def test_query_binding_errors(self) -> None:
        """Verify query_binding_type rejects unknown, unchecked, and missing bindings."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.query.unknown_module]
            self.sut.query_binding_type("missing", "x")

        self.sut.register_module(ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            self.sut.query_binding_type("a", "x")

        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            self.sut.query_binding_type("a", "absent")

    def test_type_check_errors_unification_occurs_and_lookup(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify unification mismatch, occurs check, unbound lookup, and record errors raise TypeCheckError."""
        bad_exprs = (
            App(Lit("Int"), Lit("Bool")),
            Lam("x", App(Var("x"), Var("x"))),
            Var("unbound"),
            Var("other.x"),
            FieldAccess(Lit("Int"), "f"),
            FieldAccess(Record((("a", Lit("Int")),)), "missing"),
        )
        for idx, expr in enumerate(bad_exprs):
            self.sut.register_module(ModuleDef(f"bad_{idx}", bindings=(BindingDef("b", expr),)))
            with self.assertRaises(TypeCheckError):
                self.sut.check_workspace()
            self.sut.remove_module(f"bad_{idx}")

    def test_check_workspace_rollback_on_error(self) -> None:  # [slug:type_link_old_impl.check.rollback_on_error]
        """Verify failing check_workspace preserves prior certified snapshots and recheck counts."""
        self.sut.register_module(ModuleDef("a", bindings=(BindingDef("x", Lit("Int")),)))
        self.sut.check_workspace()
        self.sut.register_module(ModuleDef("b", imports=("a",), bindings=(BindingDef("y", Var("nope")),)))

        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertFalse(self.sut.is_module_checked("b"))

    def test_value_restriction(self) -> None:  # [slug:type_link_old.check.value_restriction]
        """Verify top-level expansive expressions retaining free type variables raise TypeCheckError."""
        self.sut.register_module(
            ModuleDef(
                "ok",
                bindings=(
                    BindingDef("id", Lam("x", Var("x"))),
                    BindingDef("monomorphic_app", App(Var("id"), Lit("Int"))),
                    BindingDef("rec_val", Record((("id", Lam("x", Var("x"))),))),
                    BindingDef("let_val", Let("y", Lit("Int"), Lam("x", Var("x")))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("ok", "monomorphic_app"), Scheme((), TCon("Int")))

        self.sut.register_module(
            ModuleDef(
                "bad",
                imports=("ok",),
                bindings=(BindingDef("expansive_poly", App(Var("id"), Var("id"))),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_duplicate_record_fields(self) -> None:  # [slug:type_link_old.check.duplicate_record_fields]
        """Verify duplicate TRecord fields raise TypeCheckError or TraitCoherenceError."""
        self.sut.register_module(
            ModuleDef(
                "dup_expr",
                bindings=(BindingDef("r", Record((("a", Lit("Int")), ("a", Lit("Bool"))))),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("dup_expr")

        dup_rec = TRecord((("k", TCon("Int")), ("k", TCon("Bool"))))
        bad_traits = (
            ModuleDef(
                "t_param",
                traits=(TraitDef("T", "a", methods=(MethodSig("m", (dup_rec,), TCon("Int")),)),),
            ),
            ModuleDef(
                "t_ret",
                traits=(TraitDef("T", "a", methods=(MethodSig("m", (), dup_rec),)),),
            ),
            ModuleDef(
                "i_head",
                traits=(TraitDef("T", "a"),),
                impls=(TraitImpl("T", dup_rec),),
            ),
            ModuleDef(
                "i_bound",
                traits=(TraitDef("T", "a"), TraitDef("U", "a")),
                impls=(TraitImpl("T", TCon("Int"), bounds=(TraitConstraint("U", dup_rec),)),),
            ),
            ModuleDef(
                "i_assoc",
                traits=(TraitDef("T", "a", assoc_types=("A",)),),
                impls=(TraitImpl("T", TCon("Int"), assoc_bindings=(("A", dup_rec),)),),
            ),
        )
        for mod in bad_traits:
            self.sut.register_module(mod)
            with self.assertRaises(TraitCoherenceError):
                self.sut.check_workspace()
            self.sut.remove_module(mod.module_id)

        self.sut.register_module(ModuleDef("valid_t", traits=(TraitDef("T", "a"),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("valid_t", "T", dup_rec)

    def test_trait_coherence_orphan_overlap_supertrait_and_diamond(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old.check.coherence_error] [slug:type_link_old_impl.inv.coherence]
        """Verify orphan legality, non-overlap, diamond deduplication, supertrait cycles, and entailment."""
        base = ModuleDef(
            module_id="base",
            type_decls=("MyInt",),
            traits=(
                TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),
                TraitDef("Ord", "a", supertraits=("Eq",), methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),)),
            ),
            impls=(TraitImpl("Eq", TCon("Int")),),
        )
        left = ModuleDef("left", imports=("base",), type_decls=("L",), impls=(TraitImpl("Eq", TCon("L")),))
        right = ModuleDef("right", imports=("base",), type_decls=("R",), impls=(TraitImpl("Eq", TCon("R")),))
        # Diamond merge importing both left and right must not false-overlap base's Eq Int impl.
        diamond = ModuleDef(
            module_id="diamond",
            imports=("left", "right", "base"),
            bindings=(
                BindingDef(
                    "both",
                    Lam("x", Let("a", TraitMethodCall("Ord", "cmp", Var("x"), (Var("x"),)), TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)))),
                ),
            ),
        )
        self.sut.apply_workspace_batch(upserts=(base, left, right, diamond))
        # Eq is subsumed by Ord on the same variable t0.
        self.assertEqual(
            self.sut.query_binding_type("diamond", "both"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Bool")),
                (TraitConstraint("Ord", TVar("t0")),),
            ),
        )

        coherence_failures = (
            # Orphan impl: foreign trait Eq and foreign head Bool.
            ModuleDef("orphan", imports=("base",), impls=(TraitImpl("Eq", TCon("Bool")),)),
            # Overlapping impls: Eq Int already exists in base.
            ModuleDef("overlap", imports=("base",), type_decls=("Int",), impls=(TraitImpl("Eq", TCon("Int")),)),
            # Duplicate trait methods.
            ModuleDef(
                "dup_m",
                traits=(TraitDef("D", "a", methods=(MethodSig("f", (), TCon("Int")), MethodSig("f", (), TCon("Int")))),),
            ),
            # Duplicate assoc types.
            ModuleDef("dup_a", traits=(TraitDef("D", "a", assoc_types=("X", "X")),)),
            # Unknown supertrait.
            ModuleDef("unk_sup", traits=(TraitDef("D", "a", supertraits=("Ghost",)),)),
            # Supertrait cycle.
            ModuleDef(
                "cyc_sup",
                traits=(TraitDef("A", "a", supertraits=("B",)), TraitDef("B", "a", supertraits=("A",))),
            ),
            # Supertrait entailment failure (Ord Int has no bound, wait: Eq Int exists, so use Ord Bool without Eq Bool).
            ModuleDef("bad_sup", imports=("base",), type_decls=("Bool",), impls=(TraitImpl("Ord", TCon("Bool")),)),
            # TraitMethodCall referencing non-visible/unknown trait.
            ModuleDef("unk_call", bindings=(BindingDef("c", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Int"),))),)),
            # Conflicting trait definition with direct import.
            ModuleDef("conflict_t", imports=("base",), traits=(TraitDef("Eq", "a"),)),
        )
        for bad in coherence_failures:
            self.sut.register_module(bad)
            with self.assertRaises(TraitCoherenceError):
                self.sut.check_workspace()
            self.sut.remove_module(bad.module_id)

        # TraitMethodCall with missing method or wrong arity raises TypeCheckError.
        self.sut.register_module(
            ModuleDef("bad_m", imports=("base",), bindings=(BindingDef("c", TraitMethodCall("Eq", "nope", Lit("Int"), ())),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("bad_m")

        self.sut.register_module(
            ModuleDef("bad_arity", imports=("base",), bindings=(BindingDef("c", TraitMethodCall("Eq", "eq", Lit("Int"), ())),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("bad_arity")

    def test_projection_normalization_and_scc_ambiguity(self) -> None:  # [slug:type_link_old.check.scc_ambiguity]
        """Verify associated type projections normalize and ambiguous constraints raise TraitCoherenceError."""
        mod = ModuleDef(
            module_id="proj",
            type_decls=("IntList",),
            traits=(
                TraitDef(
                    "Iter",
                    "s",
                    assoc_types=("Item",),
                    methods=(MethodSig("next", (TVar("s"),), TProj(TVar("s"), "Iter", "Item")),),
                ),
                TraitDef(
                    "Make",
                    "a",
                    methods=(MethodSig("make", (), TVar("a")),),
                ),
                TraitDef(
                    "Use",
                    "a",
                    methods=(MethodSig("use", (TVar("a"),), TCon("Int")),),
                ),
            ),
            impls=(
                TraitImpl(
                    "Iter",
                    TCon("IntList"),
                    assoc_bindings=(("Item", TCon("Int")),),
                ),
            ),
            bindings=(
                BindingDef(
                    "head_int",
                    Lam("xs", TraitMethodCall("Iter", "next", Var("xs"), (Var("xs"),))),
                ),
                BindingDef(
                    "concrete_next",
                    Lam(
                        "xs",
                        Let(
                            "dummy",
                            App(Lam("n", Var("n")), TraitMethodCall("Iter", "next", Var("xs"), (Var("xs"),))),
                            Var("xs"),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(mod)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("proj", "head_int"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TProj(TVar("t0"), "Iter", "Item")),
                (TraitConstraint("Iter", TVar("t0")),),
            ),
        )

        # Ambiguous quantified variable in constraint absent from FTV(body) raises TraitCoherenceError.
        ambig = ModuleDef(
            module_id="ambig",
            imports=("proj",),
            bindings=(
                BindingDef(
                    "bad",
                    Lam(
                        "_",
                        TraitMethodCall(
                            "Use",
                            "use",
                            TraitMethodCall("Make", "make", Lit("Int"), ()),
                            (TraitMethodCall("Make", "make", Lit("Int"), ()),),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(ambig)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_cyclic_bound_discharge_and_depth_limit(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify recursive bound discharge succeeds up to depth 32 and fails on depth > 32 or cycles."""
        base = ModuleDef(
            module_id="rec",
            type_decls=("Box", "Int"),
            traits=(TraitDef("C", "a", methods=(MethodSig("c", (), TCon("Int")),)),),
            impls=(
                TraitImpl("C", TCon("Int")),
                TraitImpl(
                    "C",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("C", TVar("a")),),
                ),
            ),
        )
        # Depth 32 concrete discharge succeeds.
        # Construct receiver of type Box^32(Int) via a trait or record? Wait: Box^32(Int) via a helper trait method!
        maker = ModuleDef(
            module_id="maker",
            imports=("rec",),
            traits=(
                TraitDef("Mk32", "a", methods=(MethodSig("mk32", (), _nest_box(32, TCon("Int"))),)),
                TraitDef("Mk33", "a", methods=(MethodSig("mk33", (), _nest_box(33, TCon("Int"))),)),
            ),
            impls=(
                TraitImpl("Mk32", TCon("Int")),
                TraitImpl("Mk33", TCon("Int")),
            ),
            bindings=(
                BindingDef(
                    "ok32",
                    TraitMethodCall("C", "c", TraitMethodCall("Mk32", "mk32", Lit("Int"), ()), ()),
                ),
            ),
        )
        self.sut.apply_workspace_batch(upserts=(base, maker))
        self.assertEqual(self.sut.query_binding_type("maker", "ok32"), Scheme((), TCon("Int")))

        # Depth 33 exceeds limit (depth > 32).
        over_depth = ModuleDef(
            module_id="over33",
            imports=("maker", "rec"),
            bindings=(
                BindingDef(
                    "too_deep",
                    TraitMethodCall("C", "c", TraitMethodCall("Mk33", "mk33", Lit("Int"), ()), ()),
                ),
            ),
        )
        self.sut.register_module(over_depth)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("over33")

        # Direct cyclic bound discharge: impl Cyc a => Cyc a.
        cyc = ModuleDef(
            module_id="cyc_bound",
            traits=(TraitDef("Cyc", "a", methods=(MethodSig("go", (), TCon("Int")),)),),
            impls=(TraitImpl("Cyc", TVar("a"), bounds=(TraitConstraint("Cyc", TVar("a")),)),),
            bindings=(BindingDef("loop", TraitMethodCall("Cyc", "go", Lit("Int"), ())),),
        )
        self.sut.register_module(cyc)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_resolve_trait_impl_success_and_errors(self) -> None:
        """Verify resolve_trait_impl resolves unique visible impls and rejects unknown or ambiguous queries."""
        base = ModuleDef(
            module_id="base",
            type_decls=("Int", "Bool"),
            traits=(TraitDef("Show", "a"), TraitDef("Hidden", "a")),
            impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Bool"))),
        )
        leaf = ModuleDef(module_id="leaf", imports=("base",))
        self.sut.register_module(base)
        self.sut.register_module(leaf)

        resolved = self.sut.resolve_trait_impl("leaf", "Show", TCon("Int"))  # [slug:type_link_old.resolve.ok]
        self.assertEqual(resolved, TraitImpl("Show", TCon("Int")))

        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.resolve.unknown_module]
            self.sut.resolve_trait_impl("missing", "Show", TCon("Int"))

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("leaf", "NotATrait", TCon("Int"))

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("leaf", "Show", TCon("Str"))

        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("leaf", "Show", TVar("any"))

    def test_early_cutoff_alpha_equivalent_and_invalidation(self) -> None:  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff]
        """Verify early cutoff skips downstream modules on alpha-equivalent signatures and rechecks on trait/type changes."""
        mod_a = ModuleDef("a", bindings=(BindingDef("id", Lam("x", Var("x"))),))
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("use_id", App(Var("id"), Lit("Int"))),))
        mod_c = ModuleDef("c", imports=("b",), bindings=(BindingDef("use_b", Var("use_id")),))

        self.sut.apply_workspace_batch(upserts=(mod_a, mod_b, mod_c))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.recheck_count("b"), 1)
        self.assertEqual(self.sut.recheck_count("c"), 1)

        # No-op check skips all modules.
        noop = self.sut.check_workspace()
        self.assertEqual(noop.checked_modules, ())
        self.assertEqual(noop.skipped_modules, ("a", "b", "c"))

        # Alpha-equivalent change in "a" re-checks "a" but skips "b" and "c".
        self.sut.update_module(ModuleDef("a", bindings=(BindingDef("id", Lam("y", Var("y"))),)))
        cutoff_report = self.sut.check_workspace()
        self.assertEqual(cutoff_report.checked_modules, ("a",))
        self.assertEqual(cutoff_report.skipped_modules, ("b", "c"))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 1)
        self.assertEqual(self.sut.recheck_count("c"), 1)

        # Adding a TraitDef in "a" prevents early cutoff for direct dependent "b", while "c" is skipped.
        self.sut.update_module(
            ModuleDef("a", traits=(TraitDef("Marker", "x"),), bindings=(BindingDef("id", Lam("y", Var("y"))),))
        )
        trait_report = self.sut.check_workspace()
        self.assertEqual(trait_report.checked_modules, ("a", "b"))
        self.assertEqual(trait_report.skipped_modules, ("c",))
        self.assertEqual(self.sut.recheck_count("b"), 2)
        self.assertEqual(self.sut.recheck_count("c"), 1)

        # Adding a TraitImpl in "a" changes transitive trait implementation closure for "c" too.
        self.sut.update_module(
            ModuleDef(
                "a",
                traits=(TraitDef("Marker", "x"),),
                impls=(TraitImpl("Marker", TCon("Int")),),
                bindings=(BindingDef("id", Lam("y", Var("y"))),),
            )
        )
        impl_report = self.sut.check_workspace()
        self.assertEqual(impl_report.checked_modules, ("a", "b", "c"))
        self.assertEqual(self.sut.recheck_count("b"), 3)
        self.assertEqual(self.sut.recheck_count("c"), 2)

    def test_unification_edge_cases_and_let_constraints(self) -> None:
        """Verify RHS occurs check, TCon/TFun/TRecord/TProj unification, and constrained Let flows."""
        # RHS occurs check: \g. (\k. k g) g
        rhs_occurs = Lam("g", App(Lam("k", App(Var("k"), Var("g"))), Var("g")))
        self.sut.register_module(ModuleDef("rhs_occ", bindings=(BindingDef("b", rhs_occurs),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("rhs_occ")

        base = ModuleDef(
            module_id="u_base",
            type_decls=("Box", "Pair", "IntList", "Str"),
            traits=(
                TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),
                TraitDef("Sub", "a", supertraits=("Eq",), methods=(MethodSig("sub", (TVar("a"),), TCon("Int")),)),
                TraitDef("Sub2", "a", supertraits=("Sub", "Eq"), methods=(MethodSig("sub2", (TVar("a"),), TCon("Int")),)),
                TraitDef("BoxOp", "a", methods=(MethodSig("unbox", (TCon("Box", (TVar("a"),)),), TVar("a")),)),
                TraitDef("RecOp", "a", methods=(MethodSig("take_rec", (TRecord((("x", TVar("a")), ("y", TCon("Int")))),), TVar("a")),)),
                TraitDef("FunOp", "a", methods=(MethodSig("take_fun", (TFun(TCon("Int"), TVar("a")),), TVar("a")),)),
                TraitDef("PairOp", "a", methods=(MethodSig("take_pair", (TCon("Pair", (TVar("a"), TVar("a"))),), TCon("Bool")),)),
                TraitDef("Iter", "s", assoc_types=("Item",), methods=(MethodSig("next", (TVar("s"),), TProj(TVar("s"), "Iter", "Item")),)),
                TraitDef("ProjEq", "a", methods=(MethodSig("peq", (TProj(TVar("a"), "Iter", "Item"),), TCon("Bool")),)),
                TraitDef("MkList", "a", methods=(MethodSig("mk", (), TCon("IntList")),)),
                TraitDef("ExtraTVar", "a", methods=(MethodSig("ext", (TVar("b"),), TVar("b")),)),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Eq", TCon("Bool")),
                TraitImpl("Eq", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                TraitImpl("Sub", TCon("Int")),
                TraitImpl("Sub", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                TraitImpl("Sub2", TCon("Int")),
                TraitImpl("BoxOp", TCon("Int")),
                TraitImpl("RecOp", TCon("Int")),
                TraitImpl("RecOp", TCon("Str")),
                TraitImpl("FunOp", TCon("Int")),
                TraitImpl("PairOp", TCon("Int")),
                TraitImpl("Iter", TCon("IntList"), assoc_bindings=(("Item", TCon("Int")),)),
                TraitImpl("ProjEq", TCon("IntList")),
                TraitImpl("MkList", TCon("Int")),
                TraitImpl("ExtraTVar", TCon("Int")),
            ),
        )
        # Wait: ensure Sub2 Box a entails Sub Box a via Sub2's supertrait Sub.
        ok_mod = ModuleDef(
            module_id="u_ok",
            imports=("u_base",),
            bindings=(
                # Empty subst when _env_ftv runs in Let inside Lam.
                BindingDef("let_empty_subst", Lam("y", Let("f", Lam("x", Var("x")), Var("f")))),
                # Polymorphic scheme with constraints instantiated in another binding.
                BindingDef(
                    "poly_eq",
                    Lam("x", Let("d", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)), TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)))),
                ),
                BindingDef("call_poly_eq", Lam("z", App(Var("poly_eq"), Var("z")))),
                # Local Let with constrained syntactic value and outer-bound constraint floating.
                BindingDef(
                    "let_float",
                    Lam(
                        "y",
                        Let(
                            "inner",
                            Lam("z", TraitMethodCall("Eq", "eq", Var("y"), (Var("y"),))),
                            App(Var("inner"), Lit("Int")),
                        ),
                    ),
                ),
                # Local Let with polymorphic constrained value instantiated inside body.
                BindingDef(
                    "let_poly_constrained",
                    Let(
                        "eq_id",
                        Lam("x", Let("_r", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)), Var("x"))),
                        App(Var("eq_id"), Lit("Int")),
                    ),
                ),
                # Diamond supertrait subsumption: Sub2 subsumes Sub and Eq on same target.
                BindingDef(
                    "diamond_subsumption",
                    Lam(
                        "x",
                        Let(
                            "_a",
                            TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)),
                            Let(
                                "_b",
                                TraitMethodCall("Sub", "sub", Var("x"), (Var("x"),)),
                                TraitMethodCall("Sub2", "sub2", Var("x"), (Var("x"),)),
                            ),
                        ),
                    ),
                ),
                # Projection normalization on IntList reduces TProj(IntList, Iter, Item) -> Int.
                BindingDef(
                    "use_proj",
                    TraitMethodCall("ProjEq", "peq", TraitMethodCall("MkList", "mk", Lit("Int"), ()), (Lit("Int"),)),
                ),
                # Record unification with swapped field order and TCon arg unification.
                BindingDef(
                    "rec_unify",
                    TraitMethodCall("RecOp", "take_rec", Lit("Str"), (Record((("y", Lit("Int")), ("x", Lit("Str")))),)),
                ),
                # Extra TVar in MethodSig.
                BindingDef(
                    "extra_tv",
                    TraitMethodCall("ExtraTVar", "ext", Lit("Int"), (Lit("Bool"),)),
                ),
                # TProj unifying with TProj.
                BindingDef(
                    "tproj_unify",
                    Lam("a", TraitMethodCall("ProjEq", "peq", Var("a"), (TraitMethodCall("Iter", "next", Var("a"), (Var("a"),)),))),
                ),
                # Mutually recursive SCC where one member has constraint and another does not.
                BindingDef("scc_a", Lam("n", Let("_", Var("scc_b"), Lit("Int")))),
                BindingDef("scc_b", Lam("m", Let("_", App(Var("scc_a"), Lit("Int")), TraitMethodCall("Eq", "eq", Var("m"), (Var("m"),))))),
            ),
        )
        self.sut.apply_workspace_batch(upserts=(base, ok_mod))
        self.assertEqual(
            self.sut.query_binding_type("u_ok", "diamond_subsumption"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("Sub2", TVar("t0")),)),
        )
        self.assertEqual(self.sut.query_binding_type("u_ok", "rec_unify"), Scheme((), TCon("Str")))
        self.assertEqual(self.sut.query_binding_type("u_ok", "extra_tv"), Scheme((), TCon("Bool")))
        self.assertEqual(self.sut.query_binding_type("u_ok", "scc_a"), Scheme((), TFun(TCon("Int"), TCon("Int"))))

        # Type mismatch failures exercising TFun param/ret, TCon name/args, TRecord keys/vals, TProj mismatch.
        mismatch_exprs = (
            # TFun param mismatch: expects Int -> r, given Bool -> Bool.
            App(Lam("f", App(Var("f"), Lit("Int"))), Lam("b", TraitMethodCall("Eq", "eq", Lit("Bool"), (Var("b"),)))),
            # TCon name/arity mismatch: Box vs Int.
            TraitMethodCall("BoxOp", "unbox", Lit("Int"), (Lit("Int"),)),
            # TCon arg mismatch: Pair(Int, Bool) vs Pair(a, a).
            TraitMethodCall("PairOp", "take_pair", Lit("Int"), (Record((("a", Lit("Int")),)),)),
            # TRecord field keys mismatch.
            TraitMethodCall("RecOp", "take_rec", Lit("Int"), (Record((("x", Lit("Int")), ("z", Lit("Int")))),)),
            # TRecord field value type mismatch.
            TraitMethodCall("RecOp", "take_rec", Lit("Int"), (Record((("x", Lit("Int")), ("y", Lit("Bool")))),)),
            # TProj vs TCon mismatch when TProj cannot reduce.
            Lam("a", TraitMethodCall("ProjEq", "peq", Var("a"), (Lit("Int"),))),
        )
        for idx, bad_expr in enumerate(mismatch_exprs):
            self.sut.register_module(
                ModuleDef(f"mm_{idx}", imports=("u_base",), bindings=(BindingDef("bad", bad_expr),))
            )
            with self.assertRaises(TypeCheckError):
                self.sut.check_workspace()
            self.sut.remove_module(f"mm_{idx}")

    def test_pattern_matching_projections_and_coherence_edge_cases(self) -> None:
        """Verify pattern matching over TFun/TRecord/TProj, cyclic projections, and coherence edge cases."""
        base = ModuleDef(
            module_id="p_base",
            type_decls=("Pair", "Int", "Str", "Box"),
            traits=(
                TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),
                TraitDef("Ord", "a", supertraits=("Eq",), methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),)),
                TraitDef("SubOrd", "a", supertraits=("Ord",), methods=(MethodSig("scmp", (TVar("a"),), TCon("Int")),)),
                TraitDef("P", "a", assoc_types=("Out",), methods=(MethodSig("p", (TVar("a"),), TProj(TVar("a"), "P", "Out")),)),
                TraitDef("CycP", "a", assoc_types=("Loop",), methods=(MethodSig("cp", (TVar("a"),), TProj(TVar("a"), "CycP", "Loop")),)),
                TraitDef("Poly", "s", methods=(MethodSig("mk", (), TVar("b")),)),
                TraitDef("ATrait", "a", supertraits=("ZTrait",)),
                TraitDef("ZTrait", "a"),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Eq", TCon("Pair", (TVar("a"), TVar("a")))),
                TraitImpl("Eq", TFun(TVar("a"), TVar("b"))),
                TraitImpl("Eq", TRecord((("x", TVar("a")), ("y", TCon("Int"))))),
                TraitImpl("Eq", TProj(TVar("a"), "P", "Out")),
                TraitImpl("Eq", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                TraitImpl("Ord", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("SubOrd", TVar("a")),)),
                TraitImpl("P", TCon("Int"), assoc_bindings=(("Out", TCon("Int")),)),
                TraitImpl("CycP", TCon("Int"), assoc_bindings=(("Loop", TProj(TCon("Int"), "CycP", "Loop")),)),
                TraitImpl("Poly", TCon("Int")),
            ),
        )
        # Exercise pattern matching on Pair(Int, Int), TFun, TRecord, TProj, cyclic TProj, and resolve_trait_impl.
        use_mod = ModuleDef(
            module_id="p_use",
            imports=("p_base",),
            bindings=(
                BindingDef("use_cyc", TraitMethodCall("CycP", "cp", Lit("Int"), (Lit("Int"),))),
                BindingDef("use_fun", TraitMethodCall("Eq", "eq", Lam("x", Var("x")), (Lam("y", Var("y")),))),
                BindingDef("use_rec", TraitMethodCall("Eq", "eq", Record((("y", Lit("Int")), ("x", Lit("Str")))), (Record((("x", Lit("Str")), ("y", Lit("Int")))),))),
                BindingDef("use_proj_eq", Lam("a", TraitMethodCall("Eq", "eq", TraitMethodCall("P", "p", Var("a"), (Var("a"),)), (TraitMethodCall("P", "p", Var("a"), (Var("a"),)),)))),
            ),
        )
        self.sut.apply_workspace_batch(upserts=(base, use_mod))
        # resolve_trait_impl ignores impls for other traits in closure.
        self.assertEqual(self.sut.resolve_trait_impl("p_use", "P", TCon("Int")).trait_name, "P")
        # Pattern match failures on Pair(Int, Bool), TFun vs Int, TRecord mismatch, TProj mismatch.
        self.assertEqual(
            self.sut.resolve_trait_impl("p_use", "Eq", TCon("Pair", (TCon("Int"), TCon("Int")))).trait_name,
            "Eq",
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("p_use", "Eq", TCon("Pair", (TCon("Int"), TCon("Bool"))))

        # Non-matching Pair/TRecord/TProj/TFun in constraint reduction.
        bad_reductions = (
            TraitImpl("Ord", TCon("Pair", (TCon("Int"), TCon("Bool")))),
            TraitImpl("Ord", TCon("Box", (TCon("Str"),))),
        )
        for idx, bad_imp in enumerate(bad_reductions):
            self.sut.register_module(
                ModuleDef(f"bad_sup_{idx}", imports=("p_base",), type_decls=("Pair", "Box"), impls=(bad_imp,))
            )
            with self.assertRaises(TraitCoherenceError):
                self.sut.check_workspace()
            self.sut.remove_module(f"bad_sup_{idx}")

        # Unknown trait in impl bound raises TraitCoherenceError.
        self.sut.register_module(
            ModuleDef(
                "bad_bnd",
                imports=("p_base",),
                type_decls=("Str",),
                impls=(TraitImpl("Eq", TCon("Str"), bounds=(TraitConstraint("GhostTrait", TCon("Str")),)),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("bad_bnd")

        # Duplicate TRecord inside TFun and TProj in TraitDef raises TraitCoherenceError.
        dup_rec = TRecord((("k", TCon("Int")), ("k", TCon("Bool"))))
        for idx, bad_term in enumerate((TFun(dup_rec, TCon("Int")), TProj(dup_rec, "P", "Out"))):
            self.sut.register_module(
                ModuleDef(f"dup_nested_{idx}", traits=(TraitDef("DN", "a", methods=(MethodSig("m", (bad_term,), TCon("Int")),)),))
            )
            with self.assertRaises(TraitCoherenceError):
                self.sut.check_workspace()
            self.sut.remove_module(f"dup_nested_{idx}")

        # Non-concrete composite constraints (such as TFun/TRecord with free TVars) are retained in Scheme.
        self.sut.register_module(
            ModuleDef(
                "poly_comp_constraint",
                traits=(TraitDef("TopD", "a", methods=(MethodSig("td", (TVar("a"),), TCon("Int")),)),),
                bindings=(
                    BindingDef(
                        "keep_fun_constraint",
                        Lam(
                            "f",
                            Let(
                                "_",
                                TraitMethodCall(
                                    "TopD",
                                    "td",
                                    Lam("y", App(Var("f"), Var("y"))),
                                    (Lam("y", App(Var("f"), Var("y"))),),
                                ),
                                App(Var("f"), Lit("Int")),
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("poly_comp_constraint", "keep_fun_constraint"),
            Scheme(
                ("t0",),
                TFun(TFun(TCon("Int"), TVar("t0")), TVar("t0")),
                (TraitConstraint("TopD", TFun(TCon("Int"), TVar("t0"))),),
            ),
        )
        self.sut.remove_module("poly_comp_constraint")

        # Top-level SCC ambiguity and local Let ambiguity with Poly.mk.
        self.sut.register_module(
            ModuleDef(
                "top_ambig",
                imports=("p_base",),
                bindings=(
                    BindingDef(
                        "bad",
                        TraitMethodCall("Eq", "eq", TraitMethodCall("Poly", "mk", Lit("Int"), ()), (TraitMethodCall("Poly", "mk", Lit("Int"), ()),)),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("top_ambig")

        self.sut.register_module(
            ModuleDef(
                "let_ambig",
                imports=("p_base",),
                bindings=(
                    BindingDef(
                        "bad",
                        Let(
                            "h",
                            Lam("_", TraitMethodCall("Eq", "eq", TraitMethodCall("Poly", "mk", Lit("Int"), ()), (TraitMethodCall("Poly", "mk", Lit("Int"), ()),))),
                            Lit("Int"),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("let_ambig")

        # Diamond dependency cycle detection where leaf attaches to a cycle.
        self.sut.register_module(ModuleDef("c_leaf"))
        self.sut.register_module(ModuleDef("c1", imports=("c_leaf",)))
        self.sut.register_module(ModuleDef("c2", imports=("c1",)))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(ModuleDef("c1", imports=("c_leaf", "c2")))

    def test_structural_pattern_tproj_and_entails_bound_branches(self) -> None:
        """Verify structural pattern mismatches, partial assoc_bindings, TProj unification, and recursive bound entailment."""
        valid_base = ModuleDef(
            module_id="eb",
            type_decls=("Box", "Int", "Str", "EmptyAssoc", "Other", "W"),
            traits=(
                TraitDef("Show", "a"),
                TraitDef("Eq", "a", methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),)),
                TraitDef("Ord", "a", supertraits=("Eq",), methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),)),
                TraitDef("Iter", "s", assoc_types=("Item",), methods=(MethodSig("next", (TVar("s"),), TProj(TVar("s"), "Iter", "Item")),)),
                TraitDef("Alt", "s", assoc_types=("Item",)),
                TraitDef("Cyc", "a"),
                TraitDef("SubCyc", "a", supertraits=("Cyc",)),
                TraitDef("S", "a", methods=(MethodSig("s", (TVar("a"),), TCon("Int")),)),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Eq", TFun(TCon("Int"), TVar("a"))),
                TraitImpl("Eq", TRecord((("x", TVar("a")), ("y", TCon("Int"))))),
                TraitImpl("Eq", TProj(TVar("a"), "Iter", "Item")),
                TraitImpl("Eq", TCon("Box", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                TraitImpl("Ord", TCon("Box", (TCon("Box", (TCon("Int"),)),))),
                TraitImpl("Iter", TCon("EmptyAssoc")),
                TraitImpl("Iter", TCon("W"), assoc_bindings=(("Item", TProj(TCon("EmptyAssoc"), "Iter", "Item")),)),
                TraitImpl("Cyc", TCon("Other"), bounds=(TraitConstraint("Cyc", TCon("Other")),)),
                TraitImpl("Show", TCon("Int")),
                TraitImpl("S", TCon("Int")),
                TraitImpl("S", TCon("Str")),
            ),
        )
        use_clean = ModuleDef(
            module_id="eu",
            imports=("eb",),
            traits=(TraitDef("MkW", "a", methods=(MethodSig("mk", (), TCon("W")),)),),
            impls=(TraitImpl("MkW", TCon("Int")),),
            bindings=(
                BindingDef("w_item", TraitMethodCall("Iter", "next", TraitMethodCall("MkW", "mk", Lit("Int"), ()), (TraitMethodCall("MkW", "mk", Lit("Int"), ()),))),
                BindingDef("diam", Lam("x", Let("_", TraitMethodCall("S", "s", Var("x"), (Var("x"),)), Var("x")))),
            ),
        )
        self.sut.apply_workspace_batch(upserts=(valid_base, use_clean))
        self.assertEqual(
            self.sut.query_binding_type("eu", "w_item"),
            Scheme((), TProj(TCon("EmptyAssoc"), "Iter", "Item")),
        )

        # TProj unification in resolve_trait_impl: matching target vs different target vs different trait_name.
        self.assertEqual(
            self.sut.resolve_trait_impl("eu", "Eq", TProj(TCon("Box", (TVar("z"),)), "Iter", "Item")).trait_name,
            "Eq",
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("eu", "Eq", TProj(TVar("z"), "Alt", "Item"))

        # Pattern match failures in reduction: TFun param mismatch, TRecord key mismatch, TRecord val mismatch, TProj trait mismatch.
        pat_fails = (
            TraitMethodCall("Eq", "eq", Lam("b", TraitMethodCall("S", "s", Lit("Str"), (Var("b"),))), (Lam("b", Lit("Int")),)),
            TraitMethodCall("Eq", "eq", Record((("x", Lit("Int")), ("z", Lit("Int")))), (Record((("x", Lit("Int")), ("z", Lit("Int")))),)),
            TraitMethodCall("Eq", "eq", Record((("x", Lit("Int")), ("y", Lit("Str")))), (Record((("x", Lit("Int")), ("y", Lit("Str")))),)),
        )
        for idx, expr in enumerate(pat_fails):
            self.sut.register_module(
                ModuleDef(f"pf_{idx}", imports=("eb",), bindings=(BindingDef("bad", expr),))
            )
            with self.assertRaises(TraitCoherenceError):
                self.sut.check_workspace()
            self.sut.remove_module(f"pf_{idx}")

        # TProj trait mismatch in _match_pattern via concrete Alt projection passed to Eq.
        self.sut.register_module(
            ModuleDef(
                "pf_tproj",
                imports=("eb",),
                traits=(TraitDef("AltProj", "a", methods=(MethodSig("ap", (), TProj(TVar("a"), "Alt", "Item")),)),),
                impls=(TraitImpl("AltProj", TCon("Int")),),
                bindings=(
                    BindingDef(
                        "bad",
                        Let(
                            "v",
                            TraitMethodCall("AltProj", "ap", Lit("Int"), ()),
                            TraitMethodCall("Eq", "eq", Var("v"), (Var("v"),)),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("pf_tproj")

        # _entails_bound failures: unrelated bound on same target + different target, recursive failure, and cycle.
        entail_fails = (
            TraitImpl(
                "Ord",
                TCon("Box", (TCon("Str"),)),
                bounds=(TraitConstraint("Show", TCon("Str")), TraitConstraint("Show", TCon("Int"))),
            ),
            TraitImpl("Ord", TCon("Box", (TCon("Box", (TCon("Str"),)),))),
            TraitImpl("SubCyc", TCon("Other")),
        )
        for idx, imp in enumerate(entail_fails):
            self.sut.register_module(
                ModuleDef(f"ef_{idx}", imports=("eb",), type_decls=("Box", "Other"), impls=(imp,))
            )
            with self.assertRaises(TraitCoherenceError):
                self.sut.check_workspace()
            self.sut.remove_module(f"ef_{idx}")

        # _is_supertrait diamond miss: Diamond (with Left, Right) and Show on same TVar.
        self.sut.register_module(
            ModuleDef(
                "diam_miss",
                imports=("eb",),
                traits=(
                    TraitDef("D1", "a", methods=(MethodSig("d1", (TVar("a"),), TCon("Int")),)),
                    TraitDef("D2", "a", supertraits=("D1",), methods=(MethodSig("d2", (TVar("a"),), TCon("Int")),)),
                    TraitDef("D3", "a", supertraits=("D1",), methods=(MethodSig("d3", (TVar("a"),), TCon("Int")),)),
                    TraitDef("D4", "a", supertraits=("D2", "D3"), methods=(MethodSig("d4", (TVar("a"),), TCon("Int")),)),
                    TraitDef("Unrel", "a", methods=(MethodSig("u", (TVar("a"),), TCon("Int")),)),
                ),
                bindings=(
                    BindingDef(
                        "keep_both",
                        Lam(
                            "x",
                            Let(
                                "_",
                                TraitMethodCall("D4", "d4", Var("x"), (Var("x"),)),
                                TraitMethodCall("Unrel", "u", Var("x"), (Var("x"),)),
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("diam_miss", "keep_both"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TCon("Int")),
                (TraitConstraint("D4", TVar("t0")), TraitConstraint("Unrel", TVar("t0"))),
            ),
        )

    def test_empty_workspace_and_degenerate_empty_module(self) -> None:  # [slug:type_link_old.check.ok] [slug:type_link_old.register.ok]
        """Verify empty workspace check and degenerate empty ModuleDef registration and check."""
        empty_ws = self.sut.check_workspace()
        self.assertEqual(empty_ws.checked_modules, ())
        self.assertEqual(empty_ws.skipped_modules, ())
        self.assertEqual(empty_ws.total_bindings, 0)

        empty_mod = ModuleDef(module_id="empty")
        self.sut.register_module(empty_mod)
        self.assertFalse(self.sut.is_module_checked("empty"))
        self.assertEqual(self.sut.recheck_count("empty"), 0)

        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("empty",))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        self.assertTrue(self.sut.is_module_checked("empty"))

    def test_state_preservation_across_register_update_and_remove(self) -> None:
        """Verify state preservation on register, DuplicateModuleError, self-cycle, failed update, and remove."""
        mod_a = ModuleDef(
            module_id="a",
            traits=(TraitDef("T", "x"),),
            impls=(TraitImpl("T", TCon("Int")),),
            bindings=(BindingDef("x", Lit("Int")),),
        )
        mod_b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("y", Var("x")),))
        self.sut.register_module(mod_a)
        self.sut.check_workspace()

        # Registering a new module leaves existing checked modules and counts undisturbed.
        self.sut.register_module(mod_b)  # [slug:type_link_old.register.ok]
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertFalse(self.sut.is_module_checked("b"))

        # DuplicateModuleError preserves existing ModuleDef, checked flag, and recheck_count.
        with self.assertRaises(DuplicateModuleError):  # [slug:type_link_old.register.duplicate]
            self.sut.register_module(ModuleDef("a", bindings=(BindingDef("z", Lit("Bool")),)))
        self.assertEqual(self.sut.get_module("a"), mod_a)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

        # Self-cycle registration leaves module unregistered.
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.register.self_cycle]
            self.sut.register_module(ModuleDef("cyc", imports=("cyc",)))
        self.assertNotIn("cyc", set(self.sut.module_ids()))
        self.assertFalse(self.sut.is_module_checked("cyc"))
        self.assertEqual(self.sut.recheck_count("cyc"), 0)

        # Failed update_module preserves dependents' checked state and recheck counts.
        self.sut.check_workspace()
        with self.assertRaises(MissingImportError):  # [slug:type_link_old_impl.update.preserve_on_error]
            self.sut.update_module(ModuleDef("a", imports=("ghost",)))
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("b"), 1)

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old_impl.update.preserve_on_error]
            self.sut.update_module(ModuleDef("a", imports=("b",)))
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("b"), 1)

        # Removing a module resets its state and makes queries raise UnknownModuleError.
        self.sut.remove_module("b")  # [slug:type_link_old.remove.ok]
        self.assertNotIn("b", set(self.sut.module_ids()))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("b"), 0)
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("b", "y")
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("b", "T", TCon("Int"))

    def test_same_pass_check_workspace_rollback(self) -> None:  # [slug:type_link_old_impl.check.rollback_on_error]
        """Verify failure in a downstream unchecked module rolls back an unchecked upstream module in the same pass."""
        self.sut.register_module(ModuleDef("u", bindings=(BindingDef("x", Lit("Int")),)))
        self.sut.register_module(ModuleDef("d", imports=("u",), bindings=(BindingDef("bad", Var("missing")),)))

        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

        self.assertFalse(self.sut.is_module_checked("u"))
        self.assertEqual(self.sut.recheck_count("u"), 0)
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("u", "x")

    def test_early_cutoff_reordering_invalidation_and_diamond_dag(self) -> None:  # [slug:type_link_old_impl.check.early_cutoff] [slug:type_link_old.check.ok]
        """Verify diamond topological order, early cutoff on reordered declarations/records, and downstream invalidation."""
        mod_a = ModuleDef(
            module_id="a",
            type_decls=("T1", "T2"),
            bindings=(
                BindingDef("x", Lit("Int")),
                BindingDef("rec", Record((("b", Lit("Bool")), ("a", Lit("Int"))))),
            ),
        )
        mod_b = ModuleDef("b", imports=("a",), bindings=(BindingDef("vb", Var("x")),))
        mod_c = ModuleDef("c", imports=("a",), bindings=(BindingDef("vc", Var("x")),))
        mod_d = ModuleDef("d", imports=("b", "c"), bindings=(BindingDef("vd", Var("vb")),))

        init_report = self.sut.apply_workspace_batch(upserts=(mod_d, mod_c, mod_b, mod_a))
        self.assertEqual(init_report.checked_modules, ("a", "b", "c", "d"))
        self.assertEqual(init_report.skipped_modules, ())

        # Reorder bindings, type_decls, and Record fields in "a": all dependents skip via early cutoff.
        self.sut.update_module(
            ModuleDef(
                module_id="a",
                type_decls=("T2", "T1"),
                bindings=(
                    BindingDef("rec", Record((("a", Lit("Int")), ("b", Lit("Bool"))))),
                    BindingDef("x", Lit("Int")),
                ),
            )
        )
        reordered_report = self.sut.check_workspace()
        self.assertEqual(reordered_report.checked_modules, ("a",))
        self.assertEqual(reordered_report.skipped_modules, ("b", "c", "d"))
        self.assertEqual(self.sut.recheck_count("b"), 1)
        self.assertEqual(self.sut.recheck_count("c"), 1)
        self.assertEqual(self.sut.recheck_count("d"), 1)

        # Updating downstream "b"'s own definitions forces "b" recheck even when "a" is unchanged.
        self.sut.update_module(ModuleDef("b", imports=("a",), bindings=(BindingDef("vb", Lit("Bool")),)))
        b_report = self.sut.check_workspace()
        self.assertEqual(b_report.checked_modules, ("b", "d"))
        self.assertEqual(b_report.skipped_modules, ("a", "c"))

        # Updating "d"'s own imports forces "d" recheck.
        self.sut.update_module(ModuleDef("d", imports=("c", "b"), bindings=(BindingDef("vd", Var("vc")),)))
        d_report = self.sut.check_workspace()
        self.assertEqual(d_report.checked_modules, ("d",))
        self.assertEqual(d_report.skipped_modules, ("a", "b", "c"))

    def test_value_restriction_all_expansive_forms(self) -> None:  # [slug:type_link_old.check.value_restriction]
        """Verify value restriction rejects expansive FieldAccess, TraitMethodCall, Record, and Let expressions."""
        base = ModuleDef(
            module_id="vr_base",
            traits=(TraitDef("Poly", "a", methods=(MethodSig("mk", (), TVar("b")),)),),
            impls=(TraitImpl("Poly", TCon("Int")),),
        )
        self.sut.register_module(base)
        self.sut.check_workspace()

        id_fn = Lam("x", Var("x"))
        expansive_app = App(id_fn, Lam("y", Var("y")))
        expansive_cases = (
            FieldAccess(Record((("f", id_fn),)), "f"),
            TraitMethodCall("Poly", "mk", Lit("Int"), ()),
            Record((("f", expansive_app),)),
            Let("x", expansive_app, Var("x")),
            Let("x", Lit("Int"), expansive_app),
        )
        for idx, expr in enumerate(expansive_cases):
            self.sut.register_module(
                ModuleDef(f"vr_{idx}", imports=("vr_base",), bindings=(BindingDef("bad", expr),))
            )
            with self.assertRaises(TypeCheckError):
                self.sut.check_workspace()
            self.sut.remove_module(f"vr_{idx}")

    def test_hm_lookup_edge_cases_and_mutually_recursive_scc_ambiguity(self) -> None:
        """Verify unknown Lit kind, empty Record, import order resolution, qualified missing lookup, and SCC ambiguity."""
        # Unknown Lit scalar kind raises TypeCheckError.
        self.sut.register_module(ModuleDef("bad_lit", bindings=(BindingDef("f", Lit("Float")),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()
        self.sut.remove_module("bad_lit")

        # Empty Record(()) and bare Var import precedence (first match wins).
        m1 = ModuleDef("m1", bindings=(BindingDef("x", Lit("Int")), BindingDef("empty_rec", Record(()))))
        m2 = ModuleDef("m2", bindings=(BindingDef("x", Lit("Bool")),))
        m3 = ModuleDef("m3", imports=("m1", "m2"), bindings=(BindingDef("picked", Var("x")),))
        m4 = ModuleDef("m4", imports=("m2", "m1"), bindings=(BindingDef("picked", Var("x")),))
        self.sut.apply_workspace_batch(upserts=(m1, m2, m3, m4))
        self.assertEqual(self.sut.query_binding_type("m1", "empty_rec"), Scheme((), TRecord(())))
        self.assertEqual(self.sut.query_binding_type("m3", "picked"), Scheme((), TCon("Int")))
        self.assertEqual(self.sut.query_binding_type("m4", "picked"), Scheme((), TCon("Bool")))

        # Qualified lookup <imported>.<missing> raises TypeCheckError.
        self.sut.register_module(ModuleDef("q_miss", imports=("m1",), bindings=(BindingDef("bad", Var("m1.missing")),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()
        self.sut.remove_module("q_miss")

        # Ambiguous trait constraint inside a mutually recursive binding SCC raises TraitCoherenceError.
        poly_base = ModuleDef(
            module_id="scc_base",
            traits=(
                TraitDef("Eq", "a", methods=(MethodSig("eq", (), TCon("Bool")),)),
                TraitDef("Poly", "a", methods=(MethodSig("mk", (), TVar("b")),)),
            ),
            impls=(TraitImpl("Poly", TCon("Int")),),
        )
        scc_ambig = ModuleDef(
            module_id="scc_ambig",
            imports=("scc_base",),
            bindings=(
                BindingDef(
                    "b1",
                    Lam(
                        "n",
                        Let(
                            "_",
                            TraitMethodCall("Eq", "eq", TraitMethodCall("Poly", "mk", Lit("Int"), ()), ()),
                            App(Var("b2"), Var("n")),
                        ),
                    ),
                ),
                BindingDef("b2", Lam("m", App(Var("b1"), Var("m")))),
            ),
        )
        self.sut.register_module(poly_base)
        self.sut.register_module(scc_ambig)
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.scc_ambiguity]
            self.sut.check_workspace()

    def test_direct_vs_transitive_visibility_and_non_nominal_orphan_heads(self) -> None:
        """Verify non-nominal orphan heads and direct-only bindings/type_decls/TraitDefs vs transitive TraitImpls."""
        base = ModuleDef(
            module_id="vis_base",
            traits=(TraitDef("Show", "a", methods=(MethodSig("show", (TVar("a"),), TCon("Str")),)),),
        )
        mid = ModuleDef(
            module_id="vis_mid",
            imports=("vis_base",),
            type_decls=("MidType",),
            traits=(TraitDef("MidTrait", "a", methods=(MethodSig("mt", (TVar("a"),), TCon("Int")),)),),
            impls=(TraitImpl("Show", TCon("MidType")),),
            bindings=(BindingDef("mid_val", Lit("Int")),),
        )
        wrapper = ModuleDef(module_id="vis_wrap", imports=("vis_mid",))
        leaf = ModuleDef(module_id="vis_leaf", imports=("vis_base", "vis_wrap"))
        self.sut.apply_workspace_batch(upserts=(base, mid, wrapper, leaf))

        # Non-nominal orphan heads (TVar, TFun, TRecord) for imported trait raise TraitCoherenceError.
        non_nominal_heads = (
            TVar("a"),
            TFun(TVar("a"), TVar("b")),
            TRecord((("x", TCon("Int")),)),
        )
        for idx, head in enumerate(non_nominal_heads):
            self.sut.register_module(
                ModuleDef(f"orph_nn_{idx}", imports=("vis_base",), impls=(TraitImpl("Show", head),))
            )
            with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
                self.sut.check_workspace()
            self.sut.remove_module(f"orph_nn_{idx}")

        # Transitive TraitImpl from non-direct vis_mid IS visible to resolve_trait_impl in vis_leaf.
        resolved = self.sut.resolve_trait_impl("vis_leaf", "Show", TCon("MidType"))  # [slug:type_link_old.resolve.ok]
        self.assertEqual(resolved, TraitImpl("Show", TCon("MidType")))

        # Non-direct TraitDef is NOT visible in vis_leaf.
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("vis_leaf", "MidTrait", TCon("Int"))

        self.sut.register_module(
            ModuleDef("leaf_call_mid", imports=("vis_base", "vis_wrap"), bindings=(BindingDef("c", TraitMethodCall("MidTrait", "mt", Lit("Int"), ())),))
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old_impl.inv.coherence]
            self.sut.check_workspace()
        self.sut.remove_module("leaf_call_mid")

        # Non-direct binding (bare and qualified) is NOT visible in vis_leaf.
        for expr in (Var("mid_val"), Var("vis_mid.mid_val")):
            self.sut.register_module(
                ModuleDef("leaf_var_mid", imports=("vis_base", "vis_wrap"), bindings=(BindingDef("v", expr),))
            )
            with self.assertRaises(TypeCheckError):
                self.sut.check_workspace()
            self.sut.remove_module("leaf_var_mid")

        # Non-direct MidType cannot satisfy orphan rule without local type_decl; local MidType overlaps transitive impl.
        self.sut.register_module(
            ModuleDef("leaf_orph_mid", imports=("vis_base", "vis_wrap"), impls=(TraitImpl("Show", TCon("MidType")),))
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()
        self.sut.remove_module("leaf_orph_mid")

        self.sut.register_module(
            ModuleDef(
                "leaf_overlap_mid",
                imports=("vis_base", "vis_wrap"),
                type_decls=("MidType",),
                impls=(TraitImpl("Show", TCon("MidType")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old_impl.inv.coherence]
            self.sut.check_workspace()


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T09:56:57Z
# LAST_CHANGED: 2026-11-22T09:55:43Z
# CHANGES:
# - [2026-11-22T09:55:43Z] [kind:behavior] [Lines: NEW] Delta: Updated ~1 (TypeLinkerImplTest.test_pattern_matching_projections_and_coherence_edge_cases)
# COVERAGE_AUDIT: 2026-11-22T09:55:43Z
# CROSS_QA_A_AUDIT: 2026-11-22T09:56:56Z
# CROSS_QA_B_AUDIT: 2026-11-22T09:56:57Z
# QA_AUDIT: 2026-11-22T09:55:43Z
# TEST_REQ_AUDIT: 2026-11-22T09:56:09Z
# --- END AUTOFAB METADATA ---

"""Unit tests for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

import unittest
from support.lib.lifecycle import LifecycleTestCase
from type_link.lib_a import type_link_impl
from type_link.lib_a.type_link import (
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


def _mod(
    module_id: str,
    *,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[TraitDef, ...] = (),
    impls: tuple[TraitImpl, ...] = (),
    bindings: tuple[BindingDef, ...] = (),
) -> ModuleDef:
    return ModuleDef(
        module_id=module_id,
        imports=imports,
        type_decls=type_decls,
        traits=traits,
        impls=impls,
        bindings=bindings,
    )


class TypeLinkerImplTest(LifecycleTestCase):
    """Comprehensive verification suite for TypeLinkerImpl contracts."""

    target = type_link_impl

    def _sut(self) -> TypeLinker:
        return self.sut

    def test_register_update_remove_lifecycle(self) -> None:
        """Verify module registration, duplicate import handling, updates, and removal."""
        sut = self._sut()
        base = _mod("base", bindings=(BindingDef("x", Lit("Int")),))
        sut.register_module(base)
        self.assertIn("base", sut.module_ids())  # [slug:type_link.register.ok]
        self.assertEqual(sut.get_module("base"), base)
        self.assertFalse(sut.is_module_checked("base"))  # [slug:type_link_impl.register.init_state]
        self.assertEqual(sut.recheck_count("base"), 0)  # [slug:type_link_impl.register.init_state]
        self.assertIsNone(sut.certified_signature_digest("base"))

        with self.assertRaises(DuplicateModuleError):  # [slug:type_link.register.duplicate]
            sut.register_module(base)

        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.register.self_cycle] [slug:type_link_impl.inv.acyclic_dag]
            sut.register_module(_mod("self_loop", imports=("self_loop",)))

        with self.assertRaises(MissingImportError):  # [slug:type_link.register.missing_import]
            sut.register_module(_mod("orphan_imp", imports=("missing_mod",)))

        # Duplicate registered imports are permitted
        dep = _mod("dep", imports=("base", "base"), bindings=(BindingDef("y", Var("x")),))
        sut.register_module(dep)
        leaf = _mod("leaf", imports=("dep",))
        sut.register_module(leaf)

        report = sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "dep", "leaf"))  # [slug:type_link.check.ok]
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 2)
        self.assertTrue(sut.is_module_checked("leaf"))
        self.assertIsNotNone(sut.certified_signature_digest("base"))

        # Second check skips already-checked modules and still counts their bindings in total_bindings
        report2 = sut.check_workspace()
        self.assertEqual(report2.checked_modules, ())
        self.assertEqual(report2.skipped_modules, ("base", "dep", "leaf"))
        self.assertEqual(report2.total_bindings, 2)  # [slug:type_link.check.ok]

        # Update unknown module fails
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.update.unknown]
            sut.update_module(_mod("nope"))

        # Update with missing import preserves prior state
        with self.assertRaises(MissingImportError):  # [slug:type_link.update.missing_import] [slug:type_link_impl.update.preserve_on_error]
            sut.update_module(_mod("base", imports=("nope",)))
        self.assertEqual(sut.get_module("base"), base)
        self.assertTrue(sut.is_module_checked("base"))

        # Update introducing dependency cycle rolls back
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.update.cycle_rollback] [slug:type_link_impl.update.preserve_on_error]
            sut.update_module(_mod("base", imports=("leaf",)))
        self.assertEqual(sut.get_module("base"), base)
        self.assertTrue(sut.is_module_checked("base"))
        self.assertTrue(sut.is_module_checked("leaf"))

        # Valid update invalidates module and transitive dependents
        new_base = _mod("base", bindings=(BindingDef("x", Lit("Bool")),))
        sut.update_module(new_base)
        self.assertEqual(sut.get_module("base"), new_base)  # [slug:type_link.update.ok]
        self.assertFalse(sut.is_module_checked("base"))
        self.assertFalse(sut.is_module_checked("dep"))
        self.assertFalse(sut.is_module_checked("leaf"))

        # Remove errors and valid removal
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.remove.unknown]
            sut.remove_module("unknown_m")
        with self.assertRaises(MissingImportError):  # [slug:type_link.remove.imported]
            sut.remove_module("base")

        sut.remove_module("leaf")
        self.assertNotIn("leaf", sut.module_ids())  # [slug:type_link.remove.ok]
        self.assertFalse(sut.is_module_checked("leaf"))
        self.assertEqual(sut.recheck_count("leaf"), 0)
        self.assertIsNone(sut.certified_signature_digest("leaf"))

    def test_early_cutoff_and_rollback(self) -> None:
        """Verify early cutoff skipping and snapshot preservation on check failure."""
        sut = self._sut()
        show_trait = TraitDef(
            "Show",
            "a",
            methods=(MethodSig("show", (TVar("a"),), TCon("Str")),),
        )
        m_a = _mod(
            "a",
            traits=(show_trait,),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(
                BindingDef("id_fn", Lam("x", Var("x"))),
                BindingDef("num", Lit("Int")),
            ),
        )
        m_b = _mod("b", imports=("a",), bindings=(BindingDef("use_id", App(Var("id_fn"), Var("num"))),))
        m_c = _mod("c", imports=("b",), bindings=(BindingDef("use_b", Var("use_id")),))
        sut.register_module(m_a)
        sut.register_module(m_b)
        sut.register_module(m_c)
        sut.check_workspace()

        # Alpha-equivalent change in a triggers early cutoff on b and c
        m_a_alpha = _mod(
            "a",
            traits=(show_trait,),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(
                BindingDef("id_fn", Lam("z", Var("z"))),
                BindingDef("num", Lit("Int")),
            ),
        )
        sut.update_module(m_a_alpha)
        report = sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))  # [slug:type_link.check.early_cutoff] [slug:type_link_impl.check.early_cutoff]
        self.assertEqual(report.skipped_modules, ("b", "c"))
        self.assertEqual(report.total_bindings, 4)
        self.assertEqual(sut.recheck_count("a"), 2)
        self.assertEqual(sut.recheck_count("b"), 1)
        self.assertEqual(sut.recheck_count("c"), 1)

        # Changing TraitDef in a forces downstream re-check even when bindings are unchanged
        show_trait_v2 = TraitDef(
            "Show",
            "a",
            methods=(MethodSig("show", (TVar("a"),), TCon("Str")),),
            assoc_types=("Out",),
        )
        m_a_trait = _mod(
            "a",
            traits=(show_trait_v2,),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=m_a_alpha.bindings,
        )
        sut.update_module(m_a_trait)
        report_trait = sut.check_workspace()
        self.assertEqual(report_trait.checked_modules, ("a", "b", "c"))  # [slug:type_link.check.early_cutoff]
        self.assertEqual(sut.recheck_count("b"), 2)
        self.assertEqual(sut.recheck_count("c"), 2)

        # Changing TraitImpl in a forces downstream re-check
        m_a_impl = _mod(
            "a",
            traits=(show_trait_v2,),
            impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Bool"))),
            bindings=m_a_alpha.bindings,
        )
        sut.update_module(m_a_impl)
        report_impl = sut.check_workspace()
        self.assertEqual(report_impl.checked_modules, ("a", "b", "c"))
        self.assertEqual(sut.recheck_count("b"), 3)
        self.assertEqual(sut.recheck_count("c"), 3)

        # Changing binding type in a where b keeps same exported signature still skips c
        m_a_type = _mod(
            "a",
            traits=(show_trait_v2,),
            impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Bool"))),
            bindings=(
                BindingDef("id_fn", Lam("x", Lit("Bool"))),
                BindingDef("num", Lit("Int")),
            ),
        )
        m_b_stable = _mod("b", imports=("a",), bindings=(BindingDef("use_id", Lit("Int")),))
        sut.apply_workspace_batch([m_a_type, m_b_stable])
        # Update only a back with signature change while b keeps Lit("Int")
        m_a_type2 = _mod(
            "a",
            traits=(show_trait_v2,),
            impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Bool"))),
            bindings=(
                BindingDef("id_fn", Lam("x", Lit("Str"))),
                BindingDef("num", Lit("Int")),
            ),
        )
        sut.update_module(m_a_type2)
        report_mid = sut.check_workspace()
        self.assertEqual(report_mid.checked_modules, ("a", "b"))
        self.assertEqual(report_mid.skipped_modules, ("c",))
        self.assertEqual(report_mid.total_bindings, 4)

        # Rollback on error preserves prior certified snapshots and recheck counts
        prev_digest = sut.certified_signature_digest("a")
        prev_b_count = sut.recheck_count("b")
        sut.update_module(_mod("b", imports=("a",), bindings=(BindingDef("bad", Var("missing")),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link_impl.check.rollback_on_error]
            sut.check_workspace()
        self.assertEqual(sut.certified_signature_digest("a"), prev_digest)
        self.assertEqual(sut.recheck_count("b"), prev_b_count)
        self.assertFalse(sut.is_module_checked("b"))

    def test_atomic_workspace_batch_operations(self) -> None:
        """Verify batch validation, atomic rollback, empty batches, and remove+upsert reset."""
        sut = self._sut()
        m1 = _mod("m1", bindings=(BindingDef("v1", Lit("Int")),))
        m2 = _mod("m2", imports=("m1",), bindings=(BindingDef("v2", Var("v1")),))
        # Forward-referenced order [m2, m1] succeeds
        report = sut.apply_workspace_batch([m2, m1])
        self.assertEqual(report.checked_modules, ("m1", "m2"))  # [slug:type_link.batch.commit_ok]
        self.assertEqual(sut.recheck_count("m1"), 1)

        # Empty batch returns checked_modules=() and certified modules in skipped_modules
        empty_report = sut.apply_workspace_batch(())
        self.assertEqual(empty_report.checked_modules, ())
        self.assertEqual(empty_report.skipped_modules, ("m1", "m2"))
        self.assertEqual(empty_report.total_bindings, 2)

        # Removal error: unknown module
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.batch.removal_error]
            sut.apply_workspace_batch((), removals=("ghost",))

        # Removal error: still imported by surviving module
        with self.assertRaises(MissingImportError):
            sut.apply_workspace_batch((), removals=("m1",))

        # Missing import in batch upserts
        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.missing_import]
            sut.apply_workspace_batch([_mod("m3", imports=("no_such",))])

        # Cycle in batch
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.batch.cycle]
            sut.apply_workspace_batch([_mod("m1", imports=("m2",), bindings=(BindingDef("v1", Lit("Int")),))])

        # Coherence error in batch rolls back atomically
        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.coherence_error] [slug:type_link_impl.batch.staged_atomicity]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "m3",
                        impls=(TraitImpl("UnknownTrait", TCon("Int")),),
                    )
                ]
            )
        self.assertNotIn("m3", sut.module_ids())

        # Type error in batch rolls back atomically
        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.type_error] [slug:type_link_impl.batch.staged_atomicity]
            sut.apply_workspace_batch(
                [
                    _mod("m1", bindings=(BindingDef("v1", Lit("Bool")),)),
                    _mod("m3", imports=("m1",), bindings=(BindingDef("bad", App(Lit("Int"), Lit("Int"))),)),
                ]
            )
        self.assertEqual(sut.get_module("m1"), m1)
        self.assertEqual(sut.recheck_count("m1"), 1)
        self.assertNotIn("m3", sut.module_ids())

        # Removing and upserting the same module resets it to recheck_count 1 and re-checks dependents
        reset_report = sut.apply_workspace_batch([m1], removals=("m1",))
        self.assertEqual(sut.recheck_count("m1"), 1)
        self.assertEqual(reset_report.checked_modules, ("m1", "m2"))

    def test_polymorphic_inference_and_queries(self) -> None:
        """Verify HM inference, let-polymorphism, records, SCCs, and binding type queries."""
        sut = self._sut()
        m_lib = _mod(
            "lib",
            bindings=(
                BindingDef("shared", Lit("Int")),
                BindingDef("poly_id", Lam("x", Var("x"))),
            ),
        )
        m_other = _mod("other", bindings=(BindingDef("shared", Lit("Bool")),))
        m_app = _mod(
            "app",
            imports=("lib", "other"),
            bindings=(
                # Unqualified shared resolves to first import (lib -> Int)
                BindingDef("first_shared", Var("shared")),
                # Qualified import resolves explicitly to other -> Bool
                BindingDef("qual_shared", Var("other.shared")),
                # Let-polymorphism + Record + FieldAccess
                BindingDef(
                    "rec_pair",
                    Let(
                        "id",
                        Lam("x", Var("x")),
                        Record(
                            (
                                ("b", App(Var("id"), Lit("Bool"))),
                                ("a", App(Var("id"), Lit("Int"))),
                            )
                        ),
                    ),
                ),
                BindingDef("get_a", FieldAccess(Var("rec_pair"), "a")),
                # Expansive local Let stays monomorphic and unifies in body
                BindingDef(
                    "exp_local",
                    Let(
                        "f",
                        App(Lam("g", Var("g")), Lam("x", Var("x"))),
                        App(Var("f"), Lit("Str")),
                    ),
                ),
                # Mutually dependent binding SCC (cycle) + dependency-first order
                BindingDef("forward_use", Lam("k", App(Var("even"), Var("k")))),
                BindingDef("even", Lam("n", App(Var("odd"), Var("n")))),
                BindingDef("odd", Lam("n", App(Var("even"), Var("n")))),
            ),
        )
        sut.apply_workspace_batch([m_lib, m_other, m_app])

        self.assertEqual(sut.query_binding_type("app", "first_shared"), Scheme((), TCon("Int")))  # [slug:type_link.query.ok]
        self.assertEqual(sut.query_binding_type("app", "qual_shared"), Scheme((), TCon("Bool")))
        self.assertEqual(
            sut.query_binding_type("app", "rec_pair"),
            Scheme((), TRecord((("a", TCon("Int")), ("b", TCon("Bool"))))),
        )
        self.assertEqual(sut.query_binding_type("app", "get_a"), Scheme((), TCon("Int")))
        self.assertEqual(sut.query_binding_type("app", "exp_local"), Scheme((), TCon("Str")))
        self.assertEqual(
            sut.query_binding_type("lib", "poly_id"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        self.assertEqual(
            sut.query_binding_type("app", "even"),
            Scheme(("t0", "t1"), TFun(TVar("t0"), TVar("t1"))),
        )

        with self.assertRaises(UnknownModuleError):  # [slug:type_link.query.unknown_module]
            sut.query_binding_type("no_mod", "x")

        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            sut.query_binding_type("app", "no_binding")

        sut.update_module(m_app)
        with self.assertRaises(TypeCheckError):
            sut.query_binding_type("app", "get_a")

    def test_type_errors_occurs_value_restriction_and_records(self) -> None:
        """Verify unification failures, occurs check, value restriction, and record field errors."""
        sut = self._sut()
        sut.register_module(_mod("base", bindings=(BindingDef("k", Lit("Int")),)))
        sut.check_workspace()

        error_exprs: list[tuple[str, Expr]] = [
            ("unbound", Var("missing_var")),
            ("bad_qual_mod", Var("base.k")),
            ("app_non_fun", App(Lit("Int"), Lit("Int"))),
            ("tcon_mismatch", App(Lam("x", App(Var("x"), Lit("Int"))), Lam("y", App(Var("y"), Lit("Bool"))))),
            ("occurs_direct", Lam("x", App(Var("x"), Var("x")))),
            (
                "occurs_reverse",
                App(
                    Lam("g", App(Var("g"), Lam("y", Var("y")))),
                    Lam("x", App(Var("x"), Var("x"))),
                ),
            ),
            ("field_non_record", FieldAccess(Lit("Int"), "a")),
            ("field_missing", FieldAccess(Record((("a", Lit("Int")),)), "b")),
            (
                "rec_len_mismatch",
                App(
                    Lam("r", FieldAccess(Var("r"), "a")),
                    Record((("a", Lit("Int")), ("b", Lit("Bool")))),
                ),
            ),
            (
                "rec_name_mismatch",
                App(
                    Lam("r", App(Lam("x", FieldAccess(Var("x"), "b")), Var("r"))),
                    Record((("a", Lit("Int")),)),
                ),
            ),
        ]
        # Add qualified missing binding test with base imported
        for label, expr in error_exprs:
            with self.assertRaises(TypeCheckError, msg=label):  # [slug:type_link.check.type_error]
                sut.apply_workspace_batch([_mod("err_mod", bindings=(BindingDef("e", expr),))])

        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch([_mod("err_mod", imports=("base",), bindings=(BindingDef("e", Var("base.missing")),))])

        # Record unification errors (count mismatch and field name mismatch) via trait method params
        t_rec = TraitDef(
            "RecUse",
            "a",
            methods=(
                MethodSig("use_r", (TRecord((("a", TCon("Int")),)),), TCon("Int")),
            ),
        )
        sut.apply_workspace_batch(
            [_mod("rec_t", traits=(t_rec,), impls=(TraitImpl("RecUse", TCon("Int")),))]
        )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "rec_bad1",
                        imports=("rec_t",),
                        bindings=(
                            BindingDef(
                                "e",
                                TraitMethodCall(
                                    "RecUse",
                                    "use_r",
                                    Lit("Int"),
                                    (Record((("a", Lit("Int")), ("b", Lit("Bool")))),),
                                ),
                            ),
                        ),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "rec_bad2",
                        imports=("rec_t",),
                        bindings=(
                            BindingDef(
                                "e",
                                TraitMethodCall(
                                    "RecUse",
                                    "use_r",
                                    Lit("Int"),
                                    (Record((("z", Lit("Int")),)),),
                                ),
                            ),
                        ),
                    )
                ]
            )

        # Valid matching multi-field reordered record unification and symmetric occurs check
        rec_multi = TraitDef(
            "RecMulti",
            "a",
            methods=(
                MethodSig(
                    "use_multi",
                    (TRecord((("b", TCon("Bool")), ("a", TCon("Int")))),),
                    TCon("Int"),
                ),
            ),
        )
        rec_box = TraitDef(
            "WrapBox",
            "a",
            methods=(MethodSig("eq_wrap", (TCon("Wrap", (TVar("b"),)), TVar("b")), TCon("Bool")),),
        )
        sut.apply_workspace_batch(
            [
                _mod(
                    "rec_ok",
                    imports=("rec_t",),
                    traits=(rec_box, rec_multi),
                    impls=(TraitImpl("WrapBox", TCon("Int")), TraitImpl("RecMulti", TCon("Int"))),
                    bindings=(
                        BindingDef(
                            "ok_rec",
                            Lam(
                                "x",
                                TraitMethodCall(
                                    "RecUse",
                                    "use_r",
                                    Lit("Int"),
                                    (Record((("a", Var("x")),)),),
                                ),
                            ),
                        ),
                        BindingDef(
                            "ok_multi",
                            TraitMethodCall(
                                "RecMulti",
                                "use_multi",
                                Lit("Int"),
                                (Record((("a", Lit("Int")), ("b", Lit("Bool")))),),
                            ),
                        ),
                    ),
                )
            ]
        )
        self.assertEqual(sut.query_binding_type("rec_ok", "ok_rec"), Scheme((), TFun(TCon("Int"), TCon("Int"))))
        self.assertEqual(sut.query_binding_type("rec_ok", "ok_multi"), Scheme((), TCon("Int")))  # [slug:type_link.query.ok]
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "occurs_sym",
                        imports=("rec_ok",),
                        bindings=(
                            BindingDef(
                                "bad_sym",
                                Lam(
                                    "x",
                                    TraitMethodCall("WrapBox", "eq_wrap", Lit("Int"), (Var("x"), Var("x"))),
                                ),
                            ),
                        ),
                    )
                ]
            )

        # Value restriction: expansive App, Record, Let, and TraitMethodCall fail when retaining free TVars
        vr_poly_trait = TraitDef(
            "VrPoly",
            "a",
            methods=(MethodSig("mk", (), TVar("b")),),
        )
        sut.apply_workspace_batch(
            [
                _mod(
                    "vr_base",
                    traits=(vr_poly_trait,),
                    impls=(TraitImpl("VrPoly", TCon("Int")),),
                    bindings=(BindingDef("poly_id", Lam("x", Var("x"))),),
                )
            ]
        )
        expansive_vr_cases = [
            ("vr_app", BindingDef("poly_app", App(Lam("x", Var("x")), Lam("y", Var("y"))))),
            (
                "vr_rec",
                BindingDef(
                    "poly_rec_exp",
                    Record((("f", App(Lam("x", Var("x")), Lam("y", Var("y")))),)),
                ),
            ),
            (
                "vr_let_body",
                BindingDef(
                    "poly_let_exp",
                    Let("id", Lam("x", Var("x")), App(Var("id"), Var("id"))),
                ),
            ),
            (
                "vr_let_val",
                BindingDef(
                    "poly_let_exp_val",
                    Let("k", App(Lam("x", Var("x")), Lit("Int")), Lam("y", Var("y"))),
                ),
            ),
            (
                "vr_tmc",
                BindingDef("poly_tmc", TraitMethodCall("VrPoly", "mk", Lit("Int"), ())),
            ),
        ]
        for mod_name, bdef in expansive_vr_cases:
            with self.assertRaises(TypeCheckError, msg=mod_name):  # [slug:type_link.check.value_restriction]
                sut.apply_workspace_batch([_mod(mod_name, imports=("vr_base",), bindings=(bdef,))])

        # Syntactic values (Var, Record of syntactic values, Let of syntactic values) generalize cleanly
        sut.apply_workspace_batch(
            [
                _mod(
                    "vr_ok",
                    imports=("vr_base",),
                    bindings=(
                        BindingDef("val_var", Var("poly_id")),
                        BindingDef(
                            "val_rec",
                            Record((("f", Lam("x", Var("x"))), ("g", Lam("y", Var("y"))))),
                        ),
                        BindingDef(
                            "val_let",
                            Let("id", Lam("x", Var("x")), Record((("a", Var("id")), ("b", Lit("Int"))))),
                        ),
                    ),
                )
            ]
        )
        self.assertEqual(  # [slug:type_link.check.value_restriction]
            sut.query_binding_type("vr_ok", "val_var"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        self.assertEqual(
            sut.query_binding_type("vr_ok", "val_rec"),
            Scheme(
                ("t0", "t1"),
                TRecord(
                    (
                        ("f", TFun(TVar("t0"), TVar("t0"))),
                        ("g", TFun(TVar("t1"), TVar("t1"))),
                    )
                ),
            ),
        )
        self.assertEqual(
            sut.query_binding_type("vr_ok", "val_let"),
            Scheme(
                ("t0",),
                TRecord((("a", TFun(TVar("t0"), TVar("t0"))), ("b", TCon("Int")))),
            ),
        )

        # Duplicate record fields in expression, trait method, and TraitImpl (head, bounds, assoc_bindings)
        dup_rec = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            sut.apply_workspace_batch(
                [_mod("dup_rec_expr", bindings=(BindingDef("r", Record((("a", Lit("Int")), ("a", Lit("Bool"))))),))]
            )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "dup_rec_trait",
                        traits=(TraitDef("T", "a", methods=(MethodSig("m", (dup_rec,), TCon("Int")),)),),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "dup_rec_impl_head",
                        traits=(TraitDef("TH", "a"),),
                        impls=(TraitImpl("TH", dup_rec),),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "dup_rec_impl_bounds",
                        traits=(TraitDef("TB", "a"),),
                        impls=(TraitImpl("TB", TCon("Int"), bounds=(TraitConstraint("TB", dup_rec),)),),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "dup_rec_impl_assoc",
                        traits=(TraitDef("TA", "a", assoc_types=("Out",)),),
                        impls=(TraitImpl("TA", TCon("Int"), assoc_bindings=(("Out", dup_rec),)),),
                    )
                ]
            )

    def test_traits_coherence_orphan_overlap_supertraits_and_resolve(self) -> None:
        """Verify trait coherence, orphan rules, overlap checks, supertraits, and impl resolution."""
        sut = self._sut()
        eq_trait = TraitDef(
            "Eq",
            "a",
            methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
        )
        ord_trait = TraitDef(
            "Ord",
            "a",
            supertraits=("Eq",),
            methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),),
        )
        base_mod = _mod(
            "prelude",
            type_decls=("Box", "Pair"),
            traits=(eq_trait, ord_trait),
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
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Ord", TVar("a")),),
                ),
                TraitImpl(
                    "Eq",
                    TCon("Pair", (TVar("x"), TVar("x"))),
                ),
                TraitImpl(
                    "Eq",
                    TRecord((("k", TCon("Int")),)),
                ),
            ),
        )
        sut.apply_workspace_batch([base_mod])

        # Diamond supertrait closure & non-linear Pair / TRecord / TProj pattern matching
        top_t = TraitDef("TopT", "a", methods=(MethodSig("top", (), TCon("Int")),))
        left_t = TraitDef("LeftT", "a", supertraits=("TopT",))
        right_t = TraitDef("RightT", "a", supertraits=("TopT",))
        bot_t = TraitDef("BotT", "a", supertraits=("LeftT", "RightT"), methods=(MethodSig("bot", (), TCon("Int")),))
        pair_mk = TraitDef(
            "MkPair",
            "a",
            methods=(
                MethodSig("same", (), TCon("Pair", (TCon("Int"), TCon("Int")))),
                MethodSig("diff", (), TCon("Pair", (TCon("Int"), TCon("Bool")))),
            ),
        )
        proj_head_t = TraitDef("ProjH", "a")
        wrap_t = TraitDef("WrapEq", "a", supertraits=("Eq",))
        sut.apply_workspace_batch(
            [
                _mod("conf_a", traits=(TraitDef("ConfT", "a"),)),
                _mod("conf_b", traits=(TraitDef("ConfT", "a"),)),
                _mod(
                    "diamond",
                    imports=("prelude",),
                    type_decls=("Dia", "WrapA", "WrapB"),
                    traits=(top_t, left_t, right_t, bot_t, pair_mk, proj_head_t, wrap_t),
                    impls=(
                        TraitImpl("MkPair", TCon("Int")),
                        TraitImpl("TopT", TCon("Dia")),
                        TraitImpl("LeftT", TCon("Dia")),
                        TraitImpl("RightT", TCon("Dia")),
                        TraitImpl("BotT", TCon("Dia")),
                        TraitImpl("ProjH", TProj(TCon("Int"), "Iter", "Item")),
                        TraitImpl("Eq", TCon("WrapA", (TVar("x"),)), bounds=(TraitConstraint("Eq", TVar("x")),)),
                        TraitImpl("Eq", TCon("WrapB", (TVar("x"),)), bounds=(TraitConstraint("Eq", TCon("WrapA", (TVar("x"),))),)),
                        TraitImpl("WrapEq", TCon("WrapB", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                    ),
                    bindings=(
                        BindingDef(
                            "pair_ok",
                            TraitMethodCall("Eq", "eq", TraitMethodCall("MkPair", "same", Lit("Int"), ()), (TraitMethodCall("MkPair", "same", Lit("Int"), ()),)),
                        ),
                        BindingDef(
                            "rec_impl_ok",
                            TraitMethodCall("Eq", "eq", Record((("k", Lit("Int")),)), (Record((("k", Lit("Int")),)),)),
                        ),
                        BindingDef(
                            "dia_subsumed",
                            Lam(
                                "x",
                                Record(
                                    (
                                        ("b", TraitMethodCall("BotT", "bot", Var("x"), ())),
                                        ("t", TraitMethodCall("TopT", "top", Var("x"), ())),
                                    )
                                ),
                            ),
                        ),
                    ),
                ),
            ]
        )
        self.assertEqual(sut.query_binding_type("diamond", "pair_ok"), Scheme((), TCon("Bool")))
        self.assertEqual(sut.query_binding_type("diamond", "rec_impl_ok"), Scheme((), TCon("Bool")))
        self.assertEqual(
            sut.query_binding_type("diamond", "dia_subsumed"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TRecord((("b", TCon("Int")), ("t", TCon("Int"))))),
                (TraitConstraint("BotT", TVar("t0")),),
            ),
        )

        # Three-module transitive chain: TraitImpl visible transitively; TraitDef & BindingDef direct-only
        chain_root = _mod(
            "chain_root",
            imports=("prelude",),
            type_decls=("Token",),
            traits=(TraitDef("RootOnly", "a", methods=(MethodSig("r", (), TCon("Int")),)),),
            impls=(TraitImpl("Eq", TCon("Token")),),
            bindings=(BindingDef("root_secret", Lit("Int")),),
        )
        chain_mid = _mod(
            "chain_mid",
            imports=("prelude", "chain_root"),
            traits=(TraitDef("MkToken", "a", methods=(MethodSig("mk", (), TCon("Token")),)),),
            impls=(TraitImpl("MkToken", TCon("Int")),),
            bindings=(BindingDef("a_token", TraitMethodCall("MkToken", "mk", Lit("Int"), ())),),
        )
        chain_top = _mod(
            "chain_top",
            imports=("prelude", "chain_mid"),
            bindings=(
                BindingDef(
                    "eq_token",
                    TraitMethodCall("Eq", "eq", Var("a_token"), (Var("a_token"),)),
                ),
            ),
        )
        sut.apply_workspace_batch([chain_root, chain_mid, chain_top])
        self.assertEqual(sut.query_binding_type("chain_top", "eq_token"), Scheme((), TCon("Bool")))  # [slug:type_link_impl.inv.coherence]
        self.assertEqual(
            sut.resolve_trait_impl("chain_top", "Eq", TCon("Token")),
            TraitImpl("Eq", TCon("Token")),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link_impl.inv.coherence]
            sut.resolve_trait_impl("chain_top", "RootOnly", TCon("Int"))
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "chain_bad_trait",
                        imports=("prelude", "chain_mid"),
                        bindings=(BindingDef("e", TraitMethodCall("RootOnly", "r", Lit("Int"), ())),),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "chain_bad_bind_unqual",
                        imports=("chain_mid",),
                        bindings=(BindingDef("e", Var("root_secret")),),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "chain_bad_bind_qual",
                        imports=("chain_mid",),
                        bindings=(BindingDef("e", Var("chain_root.root_secret")),),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "chain_bad_overlap",
                        imports=("prelude", "chain_mid"),
                        type_decls=("Token",),
                        impls=(TraitImpl("Eq", TCon("Token")),),
                    )
                ]
            )

        # Pair(Int, Bool) fails non-linear Pair(x, x); mismatched TRecord fails; conflicting imports fail
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "pair_fail",
                        imports=("prelude", "diamond"),
                        bindings=(
                            BindingDef(
                                "bad_p",
                                TraitMethodCall("Eq", "eq", TraitMethodCall("MkPair", "diff", Lit("Int"), ()), (TraitMethodCall("MkPair", "diff", Lit("Int"), ()),)),
                            ),
                        ),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "rec_impl_fail_len",
                        imports=("prelude",),
                        bindings=(
                            BindingDef(
                                "bad_r",
                                TraitMethodCall("Eq", "eq", Record((("k", Lit("Int")), ("m", Lit("Int")))), (Record((("k", Lit("Int")), ("m", Lit("Int")))),)),
                            ),
                        ),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "rec_impl_fail_name",
                        imports=("prelude",),
                        bindings=(
                            BindingDef(
                                "bad_r2",
                                TraitMethodCall("Eq", "eq", Record((("z", Lit("Int")),)), (Record((("z", Lit("Int")),)),)),
                            ),
                        ),
                    )
                ]
            )
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch([_mod("conf_m", imports=("conf_a", "conf_b"))])
        # Cyclic supertrait bound entailment in is_entailed
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "cyc_entail",
                        imports=("prelude", "diamond"),
                        type_decls=("LoopT", "LoopWrap"),
                        impls=(
                            TraitImpl("Eq", TCon("LoopT"), bounds=(TraitConstraint("Eq", TCon("LoopT")),)),
                            TraitImpl("Eq", TCon("LoopWrap"), bounds=(TraitConstraint("Eq", TCon("LoopT")),)),
                            TraitImpl("WrapEq", TCon("LoopWrap")),
                        ),
                    )
                ]
            )

        # Supertrait subsumption drops Eq when Ord is present on same TVar; concrete Eq Int discharged
        user_mod = _mod(
            "user",
            imports=("prelude",),
            bindings=(
                BindingDef(
                    "both",
                    Lam(
                        "x",
                        Record(
                            (
                                ("c", TraitMethodCall("Ord", "cmp", Var("x"), (Var("x"),))),
                                ("e", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),))),
                            )
                        ),
                    ),
                ),
                BindingDef("eq_int", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Int"),))),
                BindingDef(
                    "eq_box_int",
                    App(
                        Lam("b", TraitMethodCall("Eq", "eq", Var("b"), (Var("b"),))),
                        App(Lam("z", Var("z")), Lit("Int")),
                    ),
                ),
            ),
        )
        # Replace eq_box_int with valid concrete Box(Int) via trait method return
        box_trait = TraitDef(
            "MkBox",
            "a",
            methods=(MethodSig("mk", (), TCon("Box", (TVar("a"),))),),
        )
        user_mod2 = _mod(
            "user",
            imports=("prelude",),
            traits=(box_trait,),
            impls=(TraitImpl("MkBox", TCon("Int")),),
            bindings=(
                user_mod.bindings[0],
                user_mod.bindings[1],
                BindingDef(
                    "eq_box_int",
                    TraitMethodCall(
                        "Eq",
                        "eq",
                        TraitMethodCall("MkBox", "mk", Lit("Int"), ()),
                        (TraitMethodCall("MkBox", "mk", Lit("Int"), ()),),
                    ),
                ),
            ),
        )
        sut.apply_workspace_batch([user_mod2])
        self.assertEqual(  # [slug:type_link_impl.inv.coherence]
            sut.query_binding_type("user", "both"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TRecord((("c", TCon("Int")), ("e", TCon("Bool"))))),
                (TraitConstraint("Ord", TVar("t0")),),
            ),
        )
        self.assertEqual(sut.query_binding_type("user", "eq_box_int"), Scheme((), TCon("Bool")))

        # resolve_trait_impl checks
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.resolve.unknown_module]
            sut.resolve_trait_impl("ghost", "Eq", TCon("Int"))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            sut.resolve_trait_impl("user", "NoSuchTrait", TCon("Int"))
        with self.assertRaises(TypeCheckError):
            sut.resolve_trait_impl("user", "Eq", TCon("Str"))
        with self.assertRaises(TypeCheckError):
            sut.resolve_trait_impl("user", "Eq", TVar("any"))

        resolved = sut.resolve_trait_impl("user", "Eq", TCon("Box", (TCon("Str"),)))
        self.assertEqual(resolved.head, TCon("Box", (TVar("x"),)))  # [slug:type_link.resolve.ok]

        # Coherence and method call errors
        coherence_bad_mods = [
            _mod("c1", traits=(eq_trait, eq_trait)),
            _mod("c2", imports=("prelude",), traits=(eq_trait,)),
            _mod("c3", traits=(TraitDef("DupM", "a", methods=(MethodSig("m", (), TCon("Int")), MethodSig("m", (), TCon("Bool")))),)),
            _mod("c4", traits=(TraitDef("DupA", "a", assoc_types=("X", "X")),)),
            _mod("c5", traits=(TraitDef("BadSup", "a", supertraits=("Missing",)),)),
            _mod("c6", traits=(TraitDef("CycA", "a", supertraits=("CycB",)), TraitDef("CycB", "a", supertraits=("CycA",)))),
            _mod("c7", imports=("prelude",), impls=(TraitImpl("Eq", TCon("Int"), bounds=(TraitConstraint("MissingB", TVar("a")),)),)),
            _mod("c8", imports=("prelude",), impls=(TraitImpl("Eq", TCon("Str")),)),  # orphan
            _mod("c9", imports=("prelude",), type_decls=("MyT",), impls=(TraitImpl("Eq", TCon("Int")),)),  # orphan TCon not local
            _mod("c10", imports=("prelude",), type_decls=("MyT",), impls=(TraitImpl("Eq", TCon("MyT")), TraitImpl("Eq", TCon("MyT")))),  # overlap
            _mod("c11", imports=("prelude",), type_decls=("Wrap",), impls=(TraitImpl("Ord", TCon("Wrap")),)),  # missing supertrait Eq impl
            _mod(
                "c12",
                imports=("prelude",),
                type_decls=("Box2",),
                impls=(
                    TraitImpl("Eq", TCon("Box2", (TVar("a"),)), bounds=(TraitConstraint("Eq", TVar("a")),)),
                    TraitImpl("Ord", TCon("Box2", (TVar("a"),)), bounds=()),  # supertrait bound not entailed
                ),
            ),
            _mod("c13", imports=("prelude",), bindings=(BindingDef("e", TraitMethodCall("NoTrait", "eq", Lit("Int"), (Lit("Int"),))),)),
            _mod("c14", imports=("prelude",), bindings=(BindingDef("e", TraitMethodCall("Eq", "no_method", Lit("Int"), (Lit("Int"),))),)),
            _mod("c15", imports=("prelude",), bindings=(BindingDef("e", TraitMethodCall("Eq", "eq", Lit("Int"), ())),)),
            _mod("c16", imports=("prelude",), bindings=(BindingDef("e", TraitMethodCall("Eq", "eq", Lit("Str"), (Lit("Str"),))),)),
        ]
        for bad_m in coherence_bad_mods:
            with self.assertRaises(TypeCheckError, msg=bad_m.module_id):  # [slug:type_link.check.coherence_error] [slug:type_link.check.orphan_overlap_supertrait]
                sut.apply_workspace_batch([bad_m])

    def test_tproj_ambiguity_and_depth_32_discharge(self) -> None:
        """Verify TProj reduction, unreduced edge cases, ambiguity, and depth-32 bound discharge."""
        sut = self._sut()
        iter_trait = TraitDef(
            "Iter",
            "c",
            assoc_types=("Item", "Extra"),
            methods=(MethodSig("next", (), TProj(TVar("c"), "Iter", "Item")),),
        )
        tag_trait = TraitDef(
            "Tag",
            "a",
            methods=(MethodSig("tag", (TVar("b"),), TCon("Int")),),
        )
        # Cyclic projection trait & growing projection trait
        cyc_trait = TraitDef("CycP", "a", assoc_types=("Out",))
        grow_trait = TraitDef("GrowP", "a", assoc_types=("Next",))
        deep_trait = TraitDef("Deep", "a")

        mod = _mod(
            "proj",
            type_decls=("IntList", "Box", "CycT", "GrowT", "Node"),
            traits=(iter_trait, tag_trait, cyc_trait, grow_trait, deep_trait),
            impls=(
                TraitImpl(
                    "Iter",
                    TCon("IntList"),
                    assoc_bindings=(("Item", TCon("Int")),),
                ),
                TraitImpl(
                    "Iter",
                    TFun(TVar("a"), TVar("b")),
                    assoc_bindings=(("Item", TRecord((("v", TVar("a")),))),),
                ),
                TraitImpl("CycP", TCon("CycT"), assoc_bindings=(("Out", TProj(TCon("CycT"), "CycP", "Out")),)),
                TraitImpl(
                    "GrowP",
                    TCon("GrowT", (TVar("a"),)),
                    assoc_bindings=(("Next", TProj(TCon("GrowT", (TCon("Box", (TVar("a"),)),)), "GrowP", "Next")),),
                ),
                TraitImpl("Tag", TCon("Int")),
                TraitImpl("Deep", TCon("Int")),
                TraitImpl(
                    "Deep",
                    TCon("Node", (TVar("a"),)),
                    bounds=(TraitConstraint("Deep", TVar("a")),),
                ),
                TraitImpl(
                    "Deep",
                    TCon("CycT"),
                    bounds=(TraitConstraint("Deep", TCon("CycT")),),
                ),
            ),
            bindings=(
                BindingDef(
                    "next_int",
                    TraitMethodCall(
                        "Iter",
                        "next",
                        App(
                            Lam("x", Var("x")),
                            TraitMethodCall("Iter", "next", Lam("z", Lit("Int")), ()),
                        ),
                        (),
                    ),
                ),
                # Wait: next on Lam("z", Lit("Int")) returns Record({v: t}) not IntList, so test IntList directly:
            ),
        )
        # Build a clean IntList producer via TraitMethodCall
        mk_list_trait = TraitDef(
            "MkList",
            "a",
            methods=(MethodSig("make", (), TCon("IntList")),),
        )
        poly_trait = TraitDef(
            "Poly",
            "a",
            methods=(MethodSig("make", (), TVar("b")),),
        )
        same_trait = TraitDef(
            "Same",
            "a",
            methods=(MethodSig("same", (TVar("x"), TVar("x")), TVar("x")),),
        )
        # Build depth-32 Node^32(Int) producer
        node_32: TypeTerm = TCon("Int")
        for _ in range(32):
            node_32 = TCon("Node", (node_32,))
        node_33 = TCon("Node", (node_32,))
        mk_deep_trait = TraitDef(
            "MkDeep",
            "a",
            methods=(
                MethodSig("ok32", (), node_32),
                MethodSig("bad33", (), node_33),
                MethodSig("cyc", (), TCon("CycT")),
                MethodSig("unred_miss", (), TProj(TCon("Str"), "Iter", "Item")),
                MethodSig("unred_omit", (), TProj(TCon("IntList"), "Iter", "Extra")),
                MethodSig("unred_cyc", (), TProj(TCon("CycT"), "CycP", "Out")),
                MethodSig("unred_grow", (), TProj(TCon("GrowT", (TCon("Int"),)), "GrowP", "Next")),
                MethodSig("unred_box", (TVar("x"),), TProj(TCon("Box", (TVar("x"),)), "Iter", "Item")),
                MethodSig("fun_proj", (), TProj(TFun(TCon("Int"), TCon("Bool")), "Iter", "Item")),
            ),
        )
        clean_mod = _mod(
            "proj",
            type_decls=("IntList", "Box", "CycT", "GrowT", "Node"),
            traits=(iter_trait, tag_trait, cyc_trait, grow_trait, deep_trait, mk_list_trait, mk_deep_trait),
            impls=mod.impls + (
                TraitImpl("MkList", TCon("Int")),
                TraitImpl("MkDeep", TCon("Int")),
            ),
            bindings=(
                BindingDef(
                    "next_int",
                    TraitMethodCall(
                        "Iter",
                        "next",
                        TraitMethodCall("MkList", "make", Lit("Int"), ()),
                        (),
                    ),
                ),
                BindingDef(
                    "proj_rec_field",
                    FieldAccess(TraitMethodCall("MkDeep", "fun_proj", Lit("Int"), ()), "v"),
                ),
                BindingDef(
                    "ok_depth_32",
                    TraitMethodCall("MkDeep", "ok32", Lit("Int"), ()),
                ),
                BindingDef("unred1", TraitMethodCall("MkDeep", "unred_miss", Lit("Int"), ())),
                BindingDef("unred2", TraitMethodCall("MkDeep", "unred_omit", Lit("Int"), ())),
                BindingDef("unred3", TraitMethodCall("MkDeep", "unred_cyc", Lit("Int"), ())),
                BindingDef("unred4", TraitMethodCall("MkDeep", "unred_grow", Lit("Int"), ())),
                BindingDef(
                    "unred_same_unify",
                    App(
                        Lam(
                            "x",
                            App(
                                Lam("y", Var("x")),
                                TraitMethodCall("MkDeep", "unred_miss", Lit("Int"), ()),
                            ),
                        ),
                        TraitMethodCall("MkDeep", "unred_miss", Lit("Int"), ()),
                    ),
                ),
            ),
        )
        # Also test Deep bound at depth 32 succeeds!
        deep_trait_with_method = TraitDef(
            "Deep",
            "a",
            methods=(MethodSig("ping", (), TCon("Int")),),
        )
        clean_mod = _mod(
            "proj",
            type_decls=clean_mod.type_decls,
            traits=(iter_trait, tag_trait, cyc_trait, grow_trait, deep_trait_with_method, mk_list_trait, mk_deep_trait, poly_trait, same_trait),
            impls=clean_mod.impls + (TraitImpl("Poly", TCon("Int")), TraitImpl("Same", TCon("Int"))),
            bindings=clean_mod.bindings
            + (
                BindingDef(
                    "deep_ok_32",
                    TraitMethodCall("Deep", "ping", TraitMethodCall("MkDeep", "ok32", Lit("Int"), ()), ()),
                ),
                # Local Let syntactic value with outer TVar constraint and local generalized TVar constraint
                BindingDef(
                    "outer_c",
                    Lam(
                        "x",
                        Let(
                            "f",
                            Lam(
                                "y",
                                Record(
                                    (
                                        ("a", TraitMethodCall("Deep", "ping", Var("x"), ())),
                                        ("b", Var("y")),
                                    )
                                ),
                            ),
                            App(Var("f"), Lit("Int")),
                        ),
                    ),
                ),
                BindingDef(
                    "local_poly_c",
                    Let(
                        "ping_any",
                        Lam("y", TraitMethodCall("Deep", "ping", Var("y"), ())),
                        App(Var("ping_any"), Lit("Int")),
                    ),
                ),
                BindingDef(
                    "unred_box_unify",
                    App(
                        Lam(
                            "p",
                            App(
                                Lam("q", Var("p")),
                                TraitMethodCall("MkDeep", "unred_box", Lit("Int"), (Lit("Int"),)),
                            ),
                        ),
                        TraitMethodCall("MkDeep", "unred_box", Lit("Int"), (Lit("Int"),)),
                    ),
                ),
                BindingDef(
                    "unred_box_poly",
                    Lam(
                        "a",
                        TraitMethodCall(
                            "Same",
                            "same",
                            Lit("Int"),
                            (
                                TraitMethodCall("MkDeep", "unred_box", Lit("Int"), (Var("a"),)),
                                TraitMethodCall("MkDeep", "unred_box", Lit("Int"), (Lit("Int"),)),
                            ),
                        ),
                    ),
                ),
            ),
        )
        sut.apply_workspace_batch([clean_mod])
        self.assertEqual(sut.query_binding_type("proj", "next_int"), Scheme((), TCon("Int")))
        self.assertEqual(sut.query_binding_type("proj", "proj_rec_field"), Scheme((), TCon("Int")))
        self.assertEqual(sut.query_binding_type("proj", "deep_ok_32"), Scheme((), TCon("Int")))
        self.assertEqual(sut.query_binding_type("proj", "local_poly_c"), Scheme((), TCon("Int")))
        self.assertEqual(  # [slug:type_link.query.ok]
            sut.query_binding_type("proj", "outer_c"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TRecord((("a", TCon("Int")), ("b", TCon("Int"))))),
                (TraitConstraint("Deep", TVar("t0")),),
            ),
        )
        self.assertEqual(  # [slug:type_link.query.ok]
            sut.query_binding_type("proj", "unred_box_poly"),
            Scheme(
                (),
                TFun(TCon("Int"), TProj(TCon("Box", (TCon("Int"),)), "Iter", "Item")),
            ),
        )
        # Unreduced TProj mismatch raises TypeCheckError
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "tproj_mismatch",
                        imports=("proj",),
                        bindings=(
                            BindingDef(
                                "bad_tp",
                                TraitMethodCall(
                                    "Same",
                                    "same",
                                    Lit("Int"),
                                    (
                                        TraitMethodCall("MkDeep", "unred_omit", Lit("Int"), ()),
                                        TraitMethodCall("MkDeep", "unred_miss", Lit("Int"), ()),
                                    ),
                                ),
                            ),
                        ),
                    )
                ]
            )
        # Resolve and pattern-match TProj heads
        m_ph = _mod(
            "ph",
            imports=("proj",),
            traits=(TraitDef("PH", "a", methods=(MethodSig("ph", (), TCon("Int")),)),),
            impls=(TraitImpl("PH", TProj(TCon("Str"), "Iter", "Item")),),
            bindings=(
                BindingDef(
                    "ph_ok",
                    TraitMethodCall("PH", "ph", TraitMethodCall("MkDeep", "unred_miss", Lit("Int"), ()), ()),
                ),
            ),
        )
        sut.apply_workspace_batch([m_ph])
        self.assertEqual(
            sut.resolve_trait_impl("ph", "PH", TProj(TCon("Str"), "Iter", "Item")),
            TraitImpl("PH", TProj(TCon("Str"), "Iter", "Item")),
        )
        with self.assertRaises(TypeCheckError):
            sut.resolve_trait_impl("ph", "PH", TProj(TCon("Int"), "Iter", "Extra"))
        with self.assertRaises(TypeCheckError):
            sut.apply_workspace_batch(
                [
                    _mod(
                        "ph_bad",
                        imports=("proj", "ph"),
                        bindings=(
                            BindingDef(
                                "ph_fail",
                                TraitMethodCall("PH", "ph", TraitMethodCall("MkDeep", "unred_omit", Lit("Int"), ()), ()),
                            ),
                        ),
                    )
                ]
            )
        self.assertEqual(
            sut.query_binding_type("proj", "unred1"),
            Scheme((), TProj(TCon("Str"), "Iter", "Item")),
        )
        self.assertEqual(
            sut.query_binding_type("proj", "unred2"),
            Scheme((), TProj(TCon("IntList"), "Iter", "Extra")),
        )
        self.assertEqual(
            sut.query_binding_type("proj", "unred3"),
            Scheme((), TProj(TCon("CycT"), "CycP", "Out")),
        )

        # Depth 33 exceeds limit -> TypeCheckError
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "depth33",
                        imports=("proj",),
                        bindings=(
                            BindingDef(
                                "fail33",
                                TraitMethodCall("Deep", "ping", TraitMethodCall("MkDeep", "bad33", Lit("Int"), ()), ()),
                            ),
                        ),
                    )
                ]
            )

        # Cyclic bound discharge -> TypeCheckError
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "cyc_bound",
                        imports=("proj",),
                        bindings=(
                            BindingDef(
                                "fail_cyc",
                                TraitMethodCall("Deep", "ping", TraitMethodCall("MkDeep", "cyc", Lit("Int"), ()), ()),
                            ),
                        ),
                    )
                ]
            )

        # SCC and Let ambiguity -> TypeCheckError
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "ambig_top",
                        imports=("proj",),
                        bindings=(
                            BindingDef(
                                "amb",
                                Lam(
                                    "z",
                                    TraitMethodCall(
                                        "Deep",
                                        "ping",
                                        TraitMethodCall("Poly", "make", Lit("Int"), ()),
                                        (),
                                    ),
                                ),
                            ),
                        ),
                    )
                ]
            )

        # Ambiguity inside local Let
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "ambig_let",
                        imports=("proj",),
                        bindings=(
                            BindingDef(
                                "amb3",
                                Let(
                                    "fn",
                                    Lam(
                                        "x",
                                        TraitMethodCall(
                                            "Deep",
                                            "ping",
                                            TraitMethodCall("Poly", "make", Lit("Int"), ()),
                                            (),
                                        ),
                                    ),
                                    Lit("Int"),
                                ),
                            ),
                        ),
                    )
                ]
            )

        # Mutually recursive SCC ambiguity: constraint variable in g absent from FTV(f_body)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "ambig_scc_fg",
                        imports=("proj",),
                        bindings=(
                            BindingDef(
                                "f",
                                Lam(
                                    "x",
                                    App(
                                        Lam("_", Var("x")),
                                        App(Var("g"), TraitMethodCall("Poly", "make", Lit("Int"), ())),
                                    ),
                                ),
                            ),
                            BindingDef(
                                "g",
                                Lam(
                                    "y",
                                    App(
                                        Lam("_", TraitMethodCall("Deep", "ping", Var("y"), ())),
                                        App(Var("f"), Lit("Int")),
                                    ),
                                ),
                            ),
                        ),
                    )
                ]
            )

        # Supertrait entailment depth 32 passes, depth 33 fails (concrete and assumed-bound)
        sub_deep = TraitDef("SubDeep", "a", supertraits=("Deep",))
        sut.apply_workspace_batch(
            [
                _mod(
                    "sub_deep_32",
                    imports=("proj",),
                    traits=(sub_deep,),
                    impls=(TraitImpl("SubDeep", node_32),),
                )
            ]
        )
        self.assertTrue(sut.is_module_checked("sub_deep_32"))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "sub_deep_33",
                        imports=("proj",),
                        traits=(sub_deep,),
                        impls=(TraitImpl("SubDeep", node_33),),
                    )
                ]
            )
        node_33_var: TypeTerm = TVar("a")
        for _ in range(33):
            node_33_var = TCon("Node", (node_33_var,))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            sut.apply_workspace_batch(
                [
                    _mod(
                        "sub_deep_33_assumed",
                        imports=("proj",),
                        traits=(sub_deep,),
                        impls=(
                            TraitImpl(
                                "SubDeep",
                                node_33_var,
                                bounds=(TraitConstraint("Deep", TVar("a")),),
                            ),
                        ),
                    )
                ]
            )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:43:17Z
# LAST_CHANGED: 2026-11-30T21:34:45Z
# CHANGES:
# - [2026-11-30T21:34:45Z] [kind:behavior] [Lines: NEW] Delta: Updated ~1 (TypeLinkerImplTest.test_tproj_ambiguity_and_depth_32_discharge)
# COVERAGE_AUDIT: 2026-11-30T21:34:45Z
# CROSS_QA_A_AUDIT: 2026-11-30T21:43:08Z
# CROSS_QA_B_AUDIT: 2026-11-30T21:43:17Z
# QA_AUDIT: 2026-11-30T21:34:45Z
# TEST_REQ_AUDIT: 2026-11-30T21:34:56Z
# --- END AUTOFAB METADATA ---

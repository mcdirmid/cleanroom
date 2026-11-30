from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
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
    UnknownModuleError,
    Var,
    WorkspaceReport,
)
from type_link.lib import type_link_impl


def _module(
    module_id: str,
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


def _bind(name: str, expr: Expr) -> BindingDef:
    return BindingDef(name=name, expr=expr)


def _int_literal() -> Lit:
    return Lit("Int")


def _bool_literal() -> Lit:
    return Lit("Bool")


def _show_trait() -> TraitDef:
    return TraitDef(
        name="Show",
        type_param="Self",
        methods=(MethodSig(name="show", params=(), ret=TCon("Int")),),
    )


def _container_trait() -> TraitDef:
    return TraitDef(
        name="Container",
        type_param="Self",
        methods=(
            MethodSig(name="get", params=(), ret=TProj(TVar("Self"), "Container", "Elem")),
        ),
        assoc_types=("Elem",),
    )


def _field_record() -> Record:
    return Record(fields=(("num", _int_literal()),))


class TypeLinkerImplTest(LifecycleTestCase):
    target = type_link_impl.TypeLinkerImpl

    def test_register_module_records_unchecked_state(self) -> None:
        """Verify registration records an unchecked module with a zero re-check count."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _int_literal()),)))
        self.assertIn("a", self.sut.module_ids())  # [slug:type_link.register.ok]
        self.assertFalse(self.sut.is_module_checked("a"))  # [slug:type_link.register.ok]
        self.assertEqual(self.sut.recheck_count("a"), 0)  # [slug:type_link_impl.register.init_state]

    def test_register_duplicate_module_raises(self) -> None:
        """Verify registering a duplicate module identifier is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(DuplicateModuleError):  # [slug:type_link.register.duplicate]
            self.sut.register_module(_module("a"))

    def test_register_self_import_raises(self) -> None:
        """Verify a module importing itself is rejected as a dependency cycle."""
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.register.self_cycle]
            self.sut.register_module(_module("a", imports=("a",)))
        self.assertNotIn("a", self.sut.module_ids())

    def test_register_unknown_import_raises(self) -> None:
        """Verify importing an unregistered module is rejected."""
        with self.assertRaises(MissingImportError):  # [slug:type_link.register.missing_import]
            self.sut.register_module(_module("a", imports=("missing",)))
        self.sut.register_module(_module("b"))
        self.sut.register_module(_module("c", imports=("b", "b")))
        self.assertIn("c", self.sut.module_ids())

    def test_registered_imports_remain_acyclic(self) -> None:
        """Verify accepted registrations and updates keep the import graph acyclic."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.assertNotIn("b", self.sut.get_module("a").imports)  # [slug:type_link_impl.inv.acyclic_dag]
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_impl.inv.acyclic_dag]
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a").imports, ())

    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.update.unknown]
            self.sut.update_module(_module("a"))

    def test_update_missing_import_raises(self) -> None:
        """Verify updating a module with an unregistered import is rejected."""
        self.sut.register_module(_module("a"))
        with self.assertRaises(MissingImportError):  # [slug:type_link.update.missing_import]
            self.sut.update_module(_module("a", imports=("missing",)))

    def test_update_cycle_rolls_back_prior_state(self) -> None:
        """Verify a cycle-introducing update preserves the module definition and check state."""
        self.sut.register_module(_module("b", bindings=(_bind("y", _bool_literal()),)))
        self.sut.register_module(_module("a", imports=("b",), bindings=(_bind("x", _int_literal()),)))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("b"))
        before_count = self.sut.recheck_count("b")
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.update.cycle_rollback]
            self.sut.update_module(_module("b", imports=("a",)))
        self.assertEqual(self.sut.get_module("b").imports, ())  # [slug:type_link_impl.update.preserve_on_error]
        self.assertTrue(self.sut.is_module_checked("b"))  # [slug:type_link_impl.update.preserve_on_error]
        self.assertEqual(self.sut.recheck_count("b"), before_count)  # [slug:type_link_impl.update.preserve_on_error]

    def test_update_invalidates_dependents(self) -> None:
        """Verify updating a module rechecks it and its transitive dependents."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _int_literal()),)))
        self.sut.register_module(_module("b", imports=("a",), bindings=(_bind("y", _bool_literal()),)))
        self.sut.register_module(_module("c", imports=("b",)))
        self.sut.check_workspace()
        self.sut.update_module(_module("a", bindings=(_bind("x", _bool_literal()),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:type_link.update.ok]
        self.assertEqual(report.skipped_modules, ("c",))  # [slug:type_link.update.ok]
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 2)
        self.assertEqual(self.sut.recheck_count("c"), 1)

    def test_update_unchanged_signature_skips_dependents(self) -> None:
        """Verify an alpha-equivalent updated signature triggers early cutoff for dependents."""
        self.sut.register_module(_module("up", bindings=(_bind("f", Lam("x", Var("x"))),)))
        self.sut.register_module(
            _module("down", imports=("up",), bindings=(_bind("g", Var("up.f")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(_module("up", bindings=(_bind("f", Lam("y", Var("y"))),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("up",))  # [slug:type_link.check.early_cutoff]
        self.assertEqual(report.skipped_modules, ("down",))  # [slug:type_link_impl.check.early_cutoff]
        self.assertEqual(self.sut.recheck_count("up"), 2)  # [slug:type_link.check.early_cutoff]
        self.assertEqual(self.sut.recheck_count("down"), 1)  # [slug:type_link_impl.check.early_cutoff]

    def test_remove_unknown_module_raises(self) -> None:
        """Verify removing an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.remove.unknown]
            self.sut.remove_module("a")

    def test_remove_imported_module_raises(self) -> None:
        """Verify removing a module still imported by a survivor is rejected."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(MissingImportError):  # [slug:type_link.remove.imported]
            self.sut.remove_module("a")
        self.assertIn("a", self.sut.module_ids())

    def test_remove_module_ok(self) -> None:
        """Verify removing an unimported module removes it from the workspace."""
        self.sut.register_module(_module("a"))
        self.sut.remove_module("a")
        self.assertNotIn("a", self.sut.module_ids())  # [slug:type_link.remove.ok]

    def test_batch_commit_applies_upserts_and_removals(self) -> None:
        """Verify an atomic batch commits upserts and removals and reports certified modules."""
        self.sut.register_module(_module("old", bindings=(_bind("o", _int_literal()),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            upserts=(
                _module("base", bindings=(_bind("base_value", _int_literal()),)),
                _module("top", imports=("base",), bindings=(_bind("top_value", Var("base.base_value")),)),
            ),
            removals=("old",),
        )
        self.assertEqual(report.checked_modules, ("base", "top"))  # [slug:type_link.batch.commit_ok]
        self.assertEqual(report.total_bindings, 2)  # [slug:type_link.batch.commit_ok]
        self.assertNotIn("old", self.sut.module_ids())
        self.assertEqual(self.sut.recheck_count("base"), 1)  # [slug:type_link.batch.commit_ok]

    def test_batch_removal_error_leaves_workspace_unchanged(self) -> None:
        """Verify removing unknown or still-imported modules is rejected atomically."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.batch.removal_error]
            self.sut.apply_workspace_batch(upserts=(), removals=("missing",))
        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.removal_error]
            self.sut.apply_workspace_batch(upserts=(), removals=("a",))
        self.assertEqual(set(self.sut.module_ids()), {"a", "b"})  # [slug:type_link_impl.batch.staged_atomicity]

    def test_batch_missing_import_raises(self) -> None:
        """Verify a batch upsert with an unregistered import is rejected."""
        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.missing_import]
            self.sut.apply_workspace_batch(upserts=(_module("a", imports=("missing",)),))

    def test_batch_cycle_raises(self) -> None:
        """Verify a batch introducing an import cycle is rejected."""
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.batch.cycle]
            self.sut.apply_workspace_batch(
                upserts=(
                    _module("a", imports=("b",)),
                    _module("b", imports=("a",)),
                )
            )

    def test_batch_coherence_error_rolls_back(self) -> None:
        """Verify a batch failing trait coherence leaves all prior state unchanged."""
        self.sut.register_module(_module("base", traits=(_show_trait(),), bindings=(_bind("x", _int_literal()),)))
        self.sut.check_workspace()
        orphan = _module(
            "bad",
            imports=("base",),
            impls=(TraitImpl(trait_name="Show", head=TCon("Int")),),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.coherence_error]
            self.sut.apply_workspace_batch(upserts=(orphan,))
        self.assertEqual(set(self.sut.module_ids()), {"base"})  # [slug:type_link_impl.batch.staged_atomicity]
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)

    def test_batch_type_error_rolls_back(self) -> None:
        """Verify a batch failing type inference leaves all prior state unchanged."""
        self.sut.register_module(_module("base", bindings=(_bind("x", _int_literal()),)))
        self.sut.check_workspace()
        bad = _module("bad", bindings=(_bind("y", App(_int_literal(), _bool_literal())),))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.type_error]
            self.sut.apply_workspace_batch(upserts=(bad,))
        self.assertEqual(set(self.sut.module_ids()), {"base"})  # [slug:type_link_impl.batch.staged_atomicity]

    def test_check_workspace_reports_certified_modules(self) -> None:
        """Verify checking reports dependency-first modules and total exported bindings."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _int_literal()),)))
        self.sut.register_module(
            _module("b", imports=("a",), bindings=(_bind("y", _int_literal()), _bind("z", _bool_literal())))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))  # [slug:type_link.check.ok]
        self.assertEqual(report.skipped_modules, ())  # [slug:type_link.check.ok]
        self.assertEqual(report.total_bindings, 3)  # [slug:type_link.check.ok]
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        repeat = self.sut.check_workspace()
        self.assertEqual(repeat.checked_modules, ())
        self.assertEqual(set(repeat.skipped_modules), {"a", "b"})

    def test_check_workspace_rolls_back_on_error(self) -> None:
        """Verify a failed check preserves prior certified snapshots and re-check counts."""
        self.sut.register_module(_module("good", bindings=(_bind("x", _int_literal()),)))
        self.sut.check_workspace()
        self.sut.register_module(_module("bad", bindings=(_bind("y", App(_int_literal(), _bool_literal())),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link_impl.check.rollback_on_error]
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("good"))  # [slug:type_link_impl.check.rollback_on_error]
        self.assertEqual(self.sut.recheck_count("good"), 1)  # [slug:type_link_impl.check.rollback_on_error]
        self.assertFalse(self.sut.is_module_checked("bad"))  # [slug:type_link_impl.check.rollback_on_error]
        self.assertEqual(self.sut.recheck_count("bad"), 0)  # [slug:type_link_impl.check.rollback_on_error]

    def test_check_type_error(self) -> None:
        """Verify mismatched application types raise a type check error."""
        self.sut.register_module(_module("a", bindings=(_bind("x", App(_int_literal(), _bool_literal())),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_check_unknown_trait_method_raises(self) -> None:
        """Verify a trait method call on an unknown method raises a coherence error."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_show_trait(),),
                bindings=(_bind("x", TraitMethodCall("Show", "missing", _int_literal())),),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            self.sut.check_workspace()

    def test_check_orphan_impl_raises(self) -> None:
        """Verify an orphan trait implementation raises a coherence error."""
        self.sut.register_module(_module("base", traits=(_show_trait(),)))
        self.sut.register_module(
            _module("orphan", imports=("base",), impls=(TraitImpl(trait_name="Show", head=TCon("Int")),))
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            self.sut.check_workspace()

    def test_check_overlapping_impls_raises(self) -> None:
        """Verify distinct implementations with unifiable heads raise a coherence error."""
        impl = TraitImpl(trait_name="Show", head=TCon("Int"))
        self.sut.register_module(_module("a", traits=(_show_trait(),), impls=(impl, impl)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait] [slug:type_link_impl.inv.coherence]
            self.sut.check_workspace()

    def test_check_supertrait_cycle_raises(self) -> None:
        """Verify cyclic supertrait declarations raise a coherence error."""
        first = TraitDef(name="A", type_param="Self", supertraits=("B",))
        second = TraitDef(name="B", type_param="Self", supertraits=("A",))
        self.sut.register_module(_module("a", traits=(first, second)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_supertrait_entailment(self) -> None:
        """Verify a missing supertrait implementation raises a coherence error."""
        base = TraitDef(name="Eq", type_param="Self")
        derived = TraitDef(name="Ord", type_param="Self", supertraits=("Eq",))
        self.sut.register_module(
            _module(
                "a",
                type_decls=("Node",),
                traits=(base, derived),
                impls=(TraitImpl(trait_name="Ord", head=TCon("Node")),),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_supertrait_entailment_ok(self) -> None:
        """Verify matching supertrait implementations satisfy entailment."""
        base = TraitDef(name="Eq", type_param="Self")
        derived = TraitDef(name="Ord", type_param="Self", supertraits=("Eq",))
        self.sut.register_module(
            _module(
                "a",
                type_decls=("Node",),
                traits=(base, derived),
                impls=(
                    TraitImpl(trait_name="Eq", head=TCon("Node")),
                    TraitImpl(trait_name="Ord", head=TCon("Node")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))

    def test_check_duplicate_record_fields(self) -> None:
        """Verify duplicate record literal fields raise a type check error."""
        duplicate = Record(fields=(("x", _int_literal()), ("x", _bool_literal())))
        self.sut.register_module(_module("a", bindings=(_bind("r", duplicate),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            self.sut.check_workspace()

    def test_check_duplicate_trait_method_signature_fields(self) -> None:
        """Verify duplicate record fields in a trait method signature raise a coherence error."""
        record_type = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        trait = TraitDef(
            name="Box",
            type_param="Self",
            methods=(MethodSig(name="get", params=(), ret=record_type),),
        )
        self.sut.register_module(_module("a", traits=(trait,)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            self.sut.check_workspace()

    def test_check_value_restriction(self) -> None:
        """Verify an expansive top-level binding with free type variables is rejected."""
        identity = Lam("x", Var("x"))
        expansive = App(identity, Lam("y", Var("y")))
        self.sut.register_module(_module("a", bindings=(_bind("bad", expansive),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            self.sut.check_workspace()

    def test_check_ambiguous_constraint_raises(self) -> None:
        """Verify a residual constraint on an unconstrained variable raises a coherence error."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_show_trait(),),
                bindings=(
                    _bind("any_value", Var("any_value")),
                    _bind("discarded", TraitMethodCall("Show", "show", Var("any_value"))),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            self.sut.check_workspace()

    def test_check_cyclic_constraint_discharge(self) -> None:
        """Verify a recursive implementation bound is rejected as a discharge cycle."""
        record_type = TRecord((("value", TCon("Int")),))
        recursive_impl = TraitImpl(
            trait_name="Show",
            head=record_type,
            bounds=(TraitConstraint("Show", record_type),),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_show_trait(),),
                impls=(recursive_impl,),
                bindings=(
                    _bind("render", Lam("r", TraitMethodCall("Show", "show", Var("r")))),
                    _bind("rendered", App(Var("render"), Record(fields=(("value", _int_literal()),)))),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            self.sut.check_workspace()

    def test_inference_records_fields_and_local_lets(self) -> None:
        """Verify inference over lambdas, applications, records, fields, and local lets."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _bind("identity", Lam("x", Var("x"))),
                    _bind("pair", _field_record()),
                    _bind("number", FieldAccess(Var("pair"), "num")),
                    _bind("constant", Let("k", Lam("z", _int_literal()), Var("k"))),
                    _bind("applied", App(Var("identity"), _int_literal())),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(
            self.sut.query_binding_type("a", "identity"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "pair"),
            Scheme((), TRecord((("num", TCon("Int")),))),
        )
        self.assertEqual(self.sut.query_binding_type("a", "number"), Scheme((), TCon("Int")))
        self.assertEqual(
            self.sut.query_binding_type("a", "constant"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int"))),
        )
        self.assertEqual(self.sut.query_binding_type("a", "applied"), Scheme((), TCon("Int")))

    def test_trait_method_projection_reduces(self) -> None:
        """Verify associated type projections reduce through a visible implementation."""
        impl = TraitImpl(
            trait_name="Container",
            head=TRecord((("value", TCon("Int")),)),
            assoc_bindings=(("Elem", TCon("Int")),),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_container_trait(),),
                impls=(impl,),
                bindings=(
                    _bind("boxed", Record(fields=(("value", _int_literal()),))),
                    _bind("element", TraitMethodCall("Container", "get", Var("boxed"))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "element"), Scheme((), TCon("Int")))

    def test_query_unknown_module_raises(self) -> None:
        """Verify querying a type from an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.query.unknown_module]
            self.sut.query_binding_type("missing", "x")

    def test_query_unchecked_module_raises(self) -> None:
        """Verify querying an unchecked module or absent binding raises a type error."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _int_literal()),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            self.sut.query_binding_type("a", "x")
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            self.sut.query_binding_type("a", "missing")

    def test_query_imported_binding_and_binding_type(self) -> None:
        """Verify queries return alpha-normalized schemes for local and imported bindings."""
        self.sut.register_module(_module("base", bindings=(_bind("identity", Lam("x", Var("x"))),)))
        self.sut.register_module(
            _module("user", imports=("base",), bindings=(_bind("alias", Var("base.identity")),))
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("base", "identity"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),  # [slug:type_link.query.ok]
        )
        self.assertEqual(
            self.sut.query_binding_type("user", "alias"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),  # [slug:type_link.query.ok]
        )

    def test_resolve_unknown_module_raises(self) -> None:
        """Verify resolving an implementation in an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.resolve.unknown_module]
            self.sut.resolve_trait_impl("missing", "Show", TCon("Int"))

    def test_resolve_trait_impl_ok(self) -> None:
        """Verify resolution finds an implementation visible through a transitive closure."""
        impl = TraitImpl(trait_name="Show", head=TCon("Int"))
        self.sut.register_module(_module("base", traits=(_show_trait(),), impls=(impl,)))
        self.sut.register_module(_module("middle", imports=("base",), traits=(_show_trait(),)))
        self.sut.register_module(_module("top", imports=("middle",)))
        self.sut.check_workspace()
        resolved = self.sut.resolve_trait_impl("top", "Show", TCon("Int"))
        self.assertEqual(resolved, impl)  # [slug:type_link.resolve.ok]

    def test_resolve_missing_impl_raises(self) -> None:
        """Verify resolution fails when no visible implementation matches."""
        self.sut.register_module(_module("a", traits=(_show_trait(),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            self.sut.resolve_trait_impl("a", "Show", TCon("Int"))

    def test_resolve_ambiguous_impl_raises(self) -> None:
        """Verify resolution fails when multiple visible implementations unify with the target."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_show_trait(),),
                impls=(
                    TraitImpl(trait_name="Show", head=TCon("Int")),
                    TraitImpl(trait_name="Show", head=TCon("Bool")),
                ),
            )
        )
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            self.sut.resolve_trait_impl("a", "Show", TVar("any"))

    def test_rich_type_shapes_resolve(self) -> None:
        """Verify resolution unifies constructor, function, record, and projection heads."""
        record_type = TRecord((("x", TCon("Int")),))
        traits = (
            TraitDef(name="Ta", type_param="Self"),
            TraitDef(name="Tb", type_param="Self"),
            TraitDef(name="Tc", type_param="Self"),
            TraitDef(name="Td", type_param="Self"),
            TraitDef(name="Te", type_param="Self"),
            TraitDef(name="To", type_param="Self"),
        )
        impls = (
            TraitImpl(trait_name="Ta", head=TCon("Box", (TVar("a"),))),
            TraitImpl(trait_name="Tb", head=TFun(TVar("a"), TVar("b"))),
            TraitImpl(trait_name="Tc", head=record_type),
            TraitImpl(trait_name="Td", head=TProj(TVar("a"), "Inner", "Assoc")),
            TraitImpl(trait_name="Te", head=TCon("Pair", (TVar("a"), TCon("Int")))),
            TraitImpl(trait_name="To", head=TFun(TVar("a"), TVar("a"))),
        )
        self.sut.register_module(_module("rich", traits=traits, impls=impls))
        self.assertEqual(
            self.sut.resolve_trait_impl("rich", "Ta", TCon("Box", (TCon("Int"),))),
            impls[0],
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("rich", "Tb", TFun(TCon("Int"), TCon("Bool"))),
            impls[1],
        )
        self.assertEqual(self.sut.resolve_trait_impl("rich", "Tc", record_type), impls[2])
        self.assertEqual(
            self.sut.resolve_trait_impl("rich", "Td", TProj(TCon("Int"), "Inner", "Assoc")),
            impls[3],
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("rich", "Te", TCon("Pair", (TCon("Bool"), TCon("Int")))),
            impls[4],
        )
        with self.assertRaises(TypeCheckError):
            self.sut.resolve_trait_impl(
                "rich", "To", TFun(TVar("x"), TFun(TVar("x"), TCon("Int")))
            )
        with self.assertRaises(TypeCheckError):
            self.sut.resolve_trait_impl(
                "rich", "To", TFun(TFun(TVar("y"), TCon("Int")), TVar("y"))
            )
        with self.assertRaises(TypeCheckError):
            self.sut.resolve_trait_impl(
                "rich", "Tc", TRecord((("x", TCon("Int")), ("y", TCon("Bool"))))
            )
        with self.assertRaises(TypeCheckError):
            self.sut.resolve_trait_impl("rich", "Td", TProj(TCon("Int"), "Other", "Assoc"))

    def test_trait_constraints_dedupe_and_discharge(self) -> None:
        """Verify duplicate constraints collapse and concrete targets are discharged."""
        traits = (
            _show_trait(),
            TraitDef(name="Eq", type_param="Self", methods=(MethodSig(name="eq", params=(), ret=TCon("Bool")),)),
        )
        impls = (
            TraitImpl(trait_name="Show", head=TCon("Int")),
            TraitImpl(trait_name="Eq", head=TCon("Int")),
            TraitImpl(trait_name="Show", head=TCon("Bool")),
            TraitImpl(trait_name="Eq", head=TCon("Bool")),
        )
        bindings = (
            _bind("render", Lam("r", TraitMethodCall("Show", "show", Var("r")))),
            _bind(
                "both",
                Lam(
                    "r",
                    Let(
                        "s",
                        TraitMethodCall("Show", "show", Var("r")),
                        TraitMethodCall("Eq", "eq", Var("r")),
                    ),
                ),
            ),
            _bind("applied", App(Var("both"), _bool_literal())),
            _bind(
                "repeated",
                Lam(
                    "r",
                    Let(
                        "s",
                        TraitMethodCall("Show", "show", Var("r")),
                        TraitMethodCall("Show", "show", Var("r")),
                    ),
                ),
            ),
            _bind(
                "nested",
                Lam(
                    "r",
                    Let("s", TraitMethodCall("Show", "show", Var("r")), _int_literal()),
                ),
            ),
            _bind(
                "pairwise",
                Lam(
                    "x",
                    Lam(
                        "y",
                        Let(
                            "s",
                            TraitMethodCall("Show", "show", Var("x")),
                            TraitMethodCall("Show", "show", Var("y")),
                        ),
                    ),
                ),
            ),
            _bind(
                "mixed",
                Lam(
                    "x",
                    Lam(
                        "y",
                        Let(
                            "s",
                            TraitMethodCall("Show", "show", Var("x")),
                            TraitMethodCall("Eq", "eq", Var("y")),
                        ),
                    ),
                ),
            ),
            _bind(
                "local_concrete",
                Lam(
                    "r",
                    Let(
                        "s",
                        TraitMethodCall("Show", "show", _int_literal()),
                        _int_literal(),
                    ),
                ),
            ),
            _bind(
                "local_poly",
                Lam(
                    "r",
                    Let(
                        "f",
                        Lam("y", TraitMethodCall("Show", "show", Var("y"))),
                        _int_literal(),
                    ),
                ),
            ),
        )
        self.sut.register_module(_module("c", traits=traits, impls=impls, bindings=bindings))
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("c", "repeated"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("Show", TVar("t0")),)),
        )
        self.assertEqual(self.sut.query_binding_type("c", "applied"), Scheme((), TCon("Bool")))

    def test_supertrait_method_inheritance(self) -> None:
        """Verify a method declared on a supertrait is found through the child trait."""
        parent = TraitDef(
            name="Parent",
            type_param="Self",
            methods=(MethodSig(name="inherited", params=(), ret=TCon("Int")),),
        )
        child = TraitDef(name="Child", type_param="Self", supertraits=("Parent",))
        self.sut.register_module(
            _module(
                "c",
                traits=(parent, child),
                bindings=(_bind("use", Lam("r", TraitMethodCall("Child", "inherited", Var("r")))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("c", "use"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("Child", TVar("t0")),)),
        )

    def test_supertrait_subsumption_and_diamond(self) -> None:
        """Verify supertrait-subsumed constraints drop and diamond traits close correctly."""
        base = TraitDef(
            name="Base",
            type_param="Self",
            methods=(MethodSig(name="base", params=(), ret=TCon("Int")),),
        )
        derived = TraitDef(
            name="Derived",
            type_param="Self",
            supertraits=("Base",),
            methods=(MethodSig(name="derived", params=(), ret=TCon("Int")),),
        )
        root = TraitDef(name="Root", type_param="Self", methods=(MethodSig(name="root", params=(), ret=TCon("Int")),))
        left = TraitDef(name="Left", type_param="Self", supertraits=("Root",))
        right = TraitDef(name="Right", type_param="Self", supertraits=("Root",))
        top = TraitDef(name="Top", type_param="Self", supertraits=("Left", "Right"))
        impls = (
            TraitImpl(trait_name="Root", head=TCon("Node")),
            TraitImpl(trait_name="Left", head=TCon("Node")),
            TraitImpl(trait_name="Right", head=TCon("Node")),
            TraitImpl(trait_name="Top", head=TCon("Node")),
        )
        combined = Lam(
            "r",
            Let(
                "b",
                TraitMethodCall("Base", "base", Var("r")),
                TraitMethodCall("Derived", "derived", Var("r")),
            ),
        )
        self.sut.register_module(
            _module(
                "c",
                type_decls=("Node",),
                traits=(base, derived, root, left, right, top),
                impls=impls,
                bindings=(_bind("combined", combined),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("c", "combined"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Int")), (TraitConstraint("Derived", TVar("t0")),)),
        )

    def test_supertrait_bounds_entailment(self) -> None:
        """Verify supertrait implementation bounds are entailed by implementation bounds."""
        base = TraitDef(
            name="Base",
            type_param="Self",
            methods=(MethodSig(name="base", params=(), ret=TCon("Int")),),
        )
        derived = TraitDef(name="Derived", type_param="Self", supertraits=("Base",))
        show = _show_trait()
        base_impl = TraitImpl(
            trait_name="Base",
            head=TCon("Box", (TVar("a"),)),
            bounds=(TraitConstraint("Base", TVar("a")),),
        )
        derived_impl = TraitImpl(
            trait_name="Derived",
            head=TCon("Box", (TVar("a"),)),
            bounds=(
                TraitConstraint("Show", TCon("Int")),
                TraitConstraint("Base", TVar("a")),
                TraitConstraint("Derived", TVar("a")),
            ),
        )
        self.sut.register_module(
            _module(
                "c",
                type_decls=("Box",),
                traits=(base, derived, show),
                impls=(base_impl, derived_impl),
            )
        )
        closure_derived = TraitImpl(
            trait_name="Derived",
            head=TCon("Box", (TVar("c"),)),
            bounds=(TraitConstraint("Derived", TVar("c")),),
        )
        closure_base = TraitImpl(
            trait_name="Base",
            head=TCon("Box", (TVar("c"),)),
            bounds=(TraitConstraint("Base", TVar("c")),),
        )
        self.sut.register_module(
            _module(
                "closure",
                type_decls=("Box",),
                traits=(base, derived),
                impls=(closure_base, closure_derived),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("c", "closure"))
        not_entailed_impl = TraitImpl(trait_name="Derived", head=TCon("Box", (TVar("b"),)))
        base_bounded = TraitImpl(
            trait_name="Base",
            head=TCon("Box", (TVar("b"),)),
            bounds=(TraitConstraint("Base", TVar("b")),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    _module(
                        "bad",
                        type_decls=("Box",),
                        traits=(base, derived),
                        impls=(base_bounded, not_entailed_impl),
                    ),
                )
            )

    def test_unknown_supertrait_raises(self) -> None:
        """Verify an unknown supertrait name raises a coherence error."""
        trait = TraitDef(name="A", type_param="Self", supertraits=("Missing",))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(upserts=(_module("bad", traits=(trait,)),))

    def test_duplicate_trait_method_names_raise(self) -> None:
        """Verify duplicate method declarations in a trait raise a coherence error."""
        trait = TraitDef(
            name="T",
            type_param="Self",
            methods=(
                MethodSig(name="m", params=(), ret=TCon("Int")),
                MethodSig(name="m", params=(), ret=TCon("Int")),
            ),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(upserts=(_module("bad", traits=(trait,)),))

    def test_duplicate_trait_method_signature_fields_raise(self) -> None:
        """Verify duplicate record fields in a method parameter raise a coherence error."""
        duplicate = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        trait = TraitDef(
            name="T",
            type_param="Self",
            methods=(MethodSig(name="m", params=(duplicate,), ret=TCon("Int")),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(upserts=(_module("bad", traits=(trait,)),))

    def test_duplicate_trait_assoc_types_raise(self) -> None:
        """Verify duplicate associated type declarations raise a coherence error."""
        trait = TraitDef(name="T", type_param="Self", assoc_types=("Elem", "Elem"))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(upserts=(_module("bad", traits=(trait,)),))

    def test_unknown_impl_trait_raises(self) -> None:
        """Verify an implementation of an unknown trait raises a coherence error."""
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(_module("bad", impls=(TraitImpl(trait_name="Ghost", head=TCon("Int")),)),)
            )

    def test_impl_structure_duplicates_raise(self) -> None:
        """Verify duplicate record fields and associated names in impls raise errors."""
        duplicate = TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))
        nested = TRecord((("outer", duplicate),))
        boxed = TCon("Box", (duplicate,))
        function_head = TFun(TCon("Int"), duplicate)
        cases = (
            _module(
                "bad",
                traits=(_show_trait(),),
                impls=(TraitImpl(trait_name="Show", head=duplicate),),
            ),
            _module(
                "bad",
                traits=(_show_trait(),),
                impls=(
                    TraitImpl(
                        trait_name="Show",
                        head=TRecord((("v", TCon("Int")),)),
                        bounds=(TraitConstraint("Show", duplicate),),
                    ),
                ),
            ),
            _module(
                "bad",
                traits=(_show_trait(),),
                impls=(TraitImpl(trait_name="Show", head=nested),),
            ),
            _module(
                "bad",
                traits=(_show_trait(),),
                impls=(TraitImpl(trait_name="Show", head=boxed),),
            ),
            _module(
                "bad",
                traits=(_show_trait(),),
                impls=(TraitImpl(trait_name="Show", head=function_head),),
            ),
            _module(
                "bad",
                traits=(_show_trait(),),
                impls=(TraitImpl(trait_name="Show", head=TFun(duplicate, TCon("Int"))),),
            ),
            _module(
                "bad",
                traits=(_container_trait(),),
                impls=(
                    TraitImpl(
                        trait_name="Container",
                        head=TRecord((("value", TCon("Int")),)),
                        assoc_bindings=(("Elem", duplicate),),
                    ),
                ),
            ),
        )
        for case in cases:
            with self.assertRaises(TypeCheckError):
                self.sut.apply_workspace_batch(upserts=(case,))

    def test_field_access_paths(self) -> None:
        """Verify generalized field access unifies with concrete record arguments."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _bind("box", _field_record()),
                    _bind("getter", Lam("r", FieldAccess(Var("r"), "num"))),
                    _bind("applied", App(Var("getter"), Var("box"))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "applied"), Scheme((), TCon("Int")))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    _module(
                        "bad",
                        bindings=(
                            _bind("box", _field_record()),
                            _bind("x", FieldAccess(Var("box"), "absent")),
                        ),
                    ),
                )
            )

    def test_method_call_arguments_and_arity(self) -> None:
        """Verify trait method arguments unify and arity mismatches are rejected."""
        trait = TraitDef(
            name="Combine",
            type_param="Self",
            methods=(
                MethodSig(name="pick", params=(TVar("Other"), TCon("Int")), ret=TVar("Other")),
            ),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                bindings=(
                    _bind(
                        "combine",
                        Lam(
                            "r",
                            TraitMethodCall(
                                "Combine", "pick", Var("r"), (_bool_literal(), _int_literal())
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "combine"),
            Scheme(("t0",), TFun(TVar("t0"), TCon("Bool")), (TraitConstraint("Combine", TVar("t0")),)),
        )

    def test_unknown_trait_call_raises(self) -> None:
        """Verify a trait method call on an unknown trait raises a coherence error."""
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    _module(
                        "bad",
                        bindings=(_bind("x", TraitMethodCall("Ghost", "m", _int_literal())),),
                    ),
                )
            )

    def test_projection_paths(self) -> None:
        """Verify projection reduction through records, functions, and constructors."""
        record_type = TRecord((("value", TCon("Int")),))
        map_trait = TraitDef(
            name="MapTrait",
            type_param="Self",
            methods=(MethodSig(name="get", params=(), ret=TFun(TVar("Self"), TCon("Int"))),),
        )
        ctor = TraitDef(
            name="Ctor",
            type_param="Self",
            methods=(
                MethodSig(
                    name="pack",
                    params=(),
                    ret=TCon("Pair", (TVar("Other"), TCon("Int"))),
                ),
            ),
        )
        impls = (
            TraitImpl(
                trait_name="Container",
                head=record_type,
                assoc_bindings=(("Elem", TCon("Int")),),
            ),
            TraitImpl(trait_name="MapTrait", head=record_type),
            TraitImpl(trait_name="Ctor", head=record_type),
        )
        bindings = (
            _bind("boxed", Record(fields=(("value", _int_literal()),))),
            _bind("element", TraitMethodCall("Container", "get", Var("boxed"))),
            _bind("generic_container", Lam("r", TraitMethodCall("Container", "get", Var("r")))),
            _bind("generic_used", App(Var("generic_container"), Var("boxed"))),
            _bind("mapped", TraitMethodCall("MapTrait", "get", Var("boxed"))),
            _bind("packed", Lam("r", TraitMethodCall("Ctor", "pack", Var("r")))),
            _bind("packed_copy", Var("packed")),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_container_trait(), map_trait, ctor),
                impls=impls,
                bindings=bindings,
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "element"), Scheme((), TCon("Int")))
        self.assertEqual(self.sut.query_binding_type("a", "generic_used"), Scheme((), TCon("Int")))
        self.assertEqual(
            self.sut.query_binding_type("a", "mapped"),
            Scheme((), TFun(record_type, TCon("Int"))),
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "generic_container"),
            Scheme(
                ("t0",),
                TFun(TVar("t0"), TProj(TVar("t0"), "Container", "Elem")),
                (TraitConstraint("Container", TVar("t0")),),
            ),
        )

    def test_projection_cycle_and_missing_assoc_raise(self) -> None:
        """Verify cyclic projections and missing associated bindings raise errors."""
        record_type = TRecord((("value", TCon("Int")),))
        cyclic = TraitImpl(
            trait_name="Container",
            head=record_type,
            assoc_bindings=(("Elem", TProj(record_type, "Container", "Elem")),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    _module(
                        "bad",
                        traits=(_container_trait(),),
                        impls=(cyclic,),
                        bindings=(
                            _bind("boxed", Record(fields=(("value", _int_literal()),))),
                            _bind("element", TraitMethodCall("Container", "get", Var("boxed"))),
                        ),
                    ),
                )
            )
        missing = TraitImpl(
            trait_name="Container",
            head=record_type,
            assoc_bindings=(("Other", TCon("Int")),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(
                    _module(
                        "bad",
                        traits=(_container_trait(),),
                        impls=(missing,),
                        bindings=(
                            _bind("boxed", Record(fields=(("value", _int_literal()),))),
                            _bind("element", TraitMethodCall("Container", "get", Var("boxed"))),
                        ),
                    ),
                )
            )

    def test_function_target_constraint_discharge_fails(self) -> None:
        """Verify a function-typed constraint without an implementation raises an error."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_show_trait(),),
                impls=(TraitImpl(trait_name="Show", head=TCon("Int")),),
                bindings=(
                    _bind("render", Lam("r", TraitMethodCall("Show", "show", Var("r")))),
                    _bind("rendered", App(Var("render"), Lam("x", Var("x")))),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_constraint_discharge_depth_limit(self) -> None:
        """Verify recursive concrete constraint discharge beyond the depth bound fails."""
        trait = TraitDef(
            name="Deep",
            type_param="Self",
            methods=(MethodSig(name="m", params=(), ret=TCon("Int")),),
        )
        records = [TRecord(((f"f{index}", TCon("Int")),)) for index in range(34)]
        impls = tuple(
            TraitImpl(
                trait_name="Deep",
                head=records[index],
                bounds=(TraitConstraint("Deep", records[index + 1]),),
            )
            for index in range(33)
        )
        self.sut.register_module(
            _module(
                "deep",
                traits=(trait,),
                impls=impls,
                bindings=(
                    _bind("render", Lam("r", TraitMethodCall("Deep", "m", Var("r")))),
                    _bind("rendered", App(Var("render"), Record(fields=(("f0", _int_literal()),)))),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_zero_match_constraint_discharge_fails(self) -> None:
        """Verify a concrete constraint with no matching implementation fails."""
        self.sut.register_module(
            _module(
                "a",
                traits=(_show_trait(),),
                impls=(TraitImpl(trait_name="Show", head=TCon("Bool")),),
                bindings=(
                    _bind("render", Lam("r", TraitMethodCall("Show", "show", Var("r")))),
                    _bind("rendered", App(Var("render"), _int_literal())),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_disposal_of_variable_bound_target(self) -> None:
        """Verify implementation bounds over free variables are satisfied structurally."""
        impl = TraitImpl(
            trait_name="Show",
            head=TRecord((("value", TCon("Int")),)),
            bounds=(TraitConstraint("Show", TVar("free")),),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(_show_trait(),),
                impls=(impl,),
                bindings=(
                    _bind("render", Lam("r", TraitMethodCall("Show", "show", Var("r")))),
                    _bind("rendered", App(Var("render"), Record(fields=(("value", _int_literal()),)))),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))

    def test_diamond_import_closure(self) -> None:
        """Verify diamond import graphs are traversed once for implementations and traits."""
        self.sut.register_module(
            _module(
                "root",
                traits=(_show_trait(),),
                impls=(TraitImpl(trait_name="Show", head=TCon("Int")),),
            )
        )
        self.sut.register_module(_module("left", imports=("root",)))
        self.sut.register_module(_module("right", imports=("root",)))
        self.sut.register_module(_module("top", imports=("left", "right")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("root", "left", "right", "top"))

    def test_imported_bare_binding_resolution(self) -> None:
        """Verify bare references search direct imports in declared order."""
        self.sut.register_module(_module("alpha", bindings=(_bind("foo", _int_literal()),)))
        self.sut.register_module(_module("beta", bindings=(_bind("bar", _bool_literal()),)))
        self.sut.register_module(
            _module(
                "user",
                imports=("alpha", "beta"),
                bindings=(
                    _bind("use", Var("bar")),
                    _bind("wrapped", Lam("x", Let("y", Var("x"), Var("y")))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("user", "use"), Scheme((), TCon("Bool")))

    def test_function_projection_target_requires_implementation(self) -> None:
        """Verify projections over function targets reduce through a matching implementation."""
        trait = TraitDef(
            name="FnProj",
            type_param="Self",
            methods=(
                MethodSig(
                    name="get",
                    params=(),
                    ret=TProj(TFun(TCon("Int"), TCon("Int")), "FnProj", "Elem"),
                ),
            ),
            assoc_types=("Elem",),
        )
        impls = (
            TraitImpl(
                trait_name="FnProj",
                head=TFun(TCon("Int"), TCon("Int")),
                assoc_bindings=(("Elem", TCon("Int")),),
            ),
            TraitImpl(
                trait_name="FnProj",
                head=TCon("Int"),
                assoc_bindings=(("Elem", TCon("Int")),),
            ),
        )
        self.sut.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=impls,
                bindings=(_bind("value", TraitMethodCall("FnProj", "get", _int_literal())),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("a", "value"), Scheme((), TCon("Int")))

    def test_mutual_recursion_group(self) -> None:
        """Verify mutually dependent bindings share a generalized monomorphic group type."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _bind("first", Var("second")),
                    _bind("second", Var("first")),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "first"), Scheme(("t0",), TVar("t0"))
        )

    def test_local_let_inside_lambda(self) -> None:
        """Verify local let generalization respects enclosing lambda bound variables."""
        self.sut.register_module(
            _module(
                "a",
                bindings=(
                    _bind("outer", Lam("x", Let("y", Var("x"), Var("y")))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("a", "outer"),
            Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))),
        )

    def test_lookup_unknown_bindings_raise(self) -> None:
        """Verify unresolved qualified and bare binding references raise type errors."""
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(_module("bad", bindings=(_bind("x", Var("no.binding")),)),)
            )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                upserts=(_module("bad", bindings=(_bind("x", Var("missing")),)),)
            )

    def test_trait_change_rechecks_transitive_dependents(self) -> None:
        """Verify a changed ancestor trait forces rechecking through an unchanged bridge."""
        self.sut.register_module(
            _module(
                "root",
                traits=(_show_trait(),),
            )
        )
        self.sut.register_module(_module("bridge", imports=("root",)))
        self.sut.register_module(_module("leaf", imports=("bridge",)))
        self.sut.check_workspace()
        changed = TraitDef(
            name="Show",
            type_param="Self",
            methods=(MethodSig(name="show", params=(), ret=TCon("Bool")),),
        )
        self.sut.update_module(_module("root", traits=(changed,)))
        report = self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("leaf"), 2)
        self.assertIn("leaf", report.checked_modules)

    def test_batch_upsert_existing_module(self) -> None:
        """Verify a batch upsert of a registered module replaces it and rechecks it."""
        self.sut.register_module(_module("a", bindings=(_bind("x", _int_literal()),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            upserts=(_module("a", bindings=(_bind("x", _int_literal()), _bind("y", _bool_literal()))),)
        )
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.total_bindings, 2)
        self.assertEqual(self.sut.recheck_count("a"), 2)

    def test_resolve_skips_unrelated_trait(self) -> None:
        """Verify resolution ignores visible implementations of other traits."""
        traits = (
            TraitDef(name="Alpha", type_param="Self"),
            TraitDef(name="Beta", type_param="Self"),
        )
        alpha = TraitImpl(trait_name="Alpha", head=TCon("Int"))
        beta = TraitImpl(trait_name="Beta", head=TCon("Int"))
        self.sut.register_module(_module("a", traits=traits, impls=(alpha, beta)))
        self.assertEqual(self.sut.resolve_trait_impl("a", "Alpha", TCon("Int")), alpha)

    def test_unknown_module_observability(self) -> None:
        """Verify observability queries treat unknown modules as unchecked with zero counts."""
        self.assertEqual(self.sut.recheck_count("missing"), 0)
        self.assertFalse(self.sut.is_module_checked("missing"))


def _value_record() -> Record:
    return Record(fields=(("value", _int_literal()),))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T18:05:30Z
# LAST_CHANGED: 2026-11-22T18:05:30Z
# CHANGES:
# - [2026-11-22T18:05:30Z] [kind:behavior] [Lines: NEW] Delta: Updated +80 (_module, _bind, _int_literal, _bool_literal)
# COVERAGE_AUDIT: 2026-11-22T18:05:30Z
# QA_AUDIT: 2026-11-22T18:05:30Z
# TEST_REQ_AUDIT: 2026-11-22T18:05:30Z
# --- END AUTOFAB METADATA ---

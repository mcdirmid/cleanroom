"""Unit tests for the incremental Hindley-Milner type linker implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from type_link_old.lib_b import type_link_old
from type_link_old.lib_b import type_link_old_impl


def _mod(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[type_link_old.TraitDef, ...] = (),
    impls: tuple[type_link_old.TraitImpl, ...] = (),
    bindings: tuple[type_link_old.BindingDef, ...] = (),
) -> type_link_old.ModuleDef:
    return type_link_old.ModuleDef(module_id, imports, type_decls, traits, impls, bindings)


def _bind(name: str, expr: type_link_old.Expr) -> type_link_old.BindingDef:
    return type_link_old.BindingDef(name, expr)


def _trait(
    name: str,
    type_param: str = "P",
    supertraits: tuple[str, ...] = (),
    methods: tuple[type_link_old.MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
) -> type_link_old.TraitDef:
    return type_link_old.TraitDef(name, type_param, supertraits, methods, assoc_types)


def _sig(
    name: str,
    params: tuple[type_link_old.TypeTerm, ...] = (),
    ret: type_link_old.TypeTerm | None = None,
) -> type_link_old.MethodSig:
    return type_link_old.MethodSig(name, params, type_link_old.TCon("Int") if ret is None else ret)


def _impl(
    trait_name: str,
    head: type_link_old.TypeTerm,
    bounds: tuple[type_link_old.TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, type_link_old.TypeTerm], ...] = (),
) -> type_link_old.TraitImpl:
    return type_link_old.TraitImpl(trait_name, head, bounds, assoc_bindings)


def _tcon(name: str, *args: type_link_old.TypeTerm) -> type_link_old.TCon:
    return type_link_old.TCon(name, tuple(args))


def _tvar(name: str) -> type_link_old.TVar:
    return type_link_old.TVar(name)


def _tfun(param: type_link_old.TypeTerm, ret: type_link_old.TypeTerm) -> type_link_old.TFun:
    return type_link_old.TFun(param, ret)


def _trecord(*fields: tuple[str, type_link_old.TypeTerm]) -> type_link_old.TRecord:
    return type_link_old.TRecord(tuple(fields))


def _tproj(target: type_link_old.TypeTerm, trait_name: str, assoc_name: str) -> type_link_old.TProj:
    return type_link_old.TProj(target, trait_name, assoc_name)


def _bound(trait_name: str, target: type_link_old.TypeTerm) -> type_link_old.TraitConstraint:
    return type_link_old.TraitConstraint(trait_name, target)


def _lit(kind: str) -> type_link_old.Lit:
    return type_link_old.Lit(kind)


def _var(name: str) -> type_link_old.Var:
    return type_link_old.Var(name)


def _lam(param: str, body: type_link_old.Expr) -> type_link_old.Lam:
    return type_link_old.Lam(param, body)


def _app(func: type_link_old.Expr, arg: type_link_old.Expr) -> type_link_old.App:
    return type_link_old.App(func, arg)


def _let(name: str, value: type_link_old.Expr, body: type_link_old.Expr) -> type_link_old.Let:
    return type_link_old.Let(name, value, body)


def _record(*fields: tuple[str, type_link_old.Expr]) -> type_link_old.Record:
    return type_link_old.Record(tuple(fields))


def _access(target: type_link_old.Expr, field_name: str) -> type_link_old.FieldAccess:
    return type_link_old.FieldAccess(target, field_name)


def _call(
    trait_name: str,
    method_name: str,
    receiver: type_link_old.Expr,
    args: tuple[type_link_old.Expr, ...] = (),
) -> type_link_old.TraitMethodCall:
    return type_link_old.TraitMethodCall(trait_name, method_name, receiver, args)


class TypeLinkerImplTest(LifecycleTestCase):
    """Exercises registration, incremental checking, coherence, and query contracts."""

    target = type_link_old_impl.TypeLinkerImpl
    tier = "system"

    # [slug:type_link_old.register.ok] [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old.register_unchecked_zero] [slug:edge.type_link_old.register_empty_imports] [slug:edge.type_link_old_impl.register_initial_state] [slug:edge.type_link_old.recheck_count_zero_defaults]
    def test_register_records_unchecked_state(self) -> None:
        """Verify registration records a module unchecked with a zero re-check count."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.assertCountEqual(self.sut.module_ids(), ("a",))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("a", "x")

    # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate_noop] [slug:edge.type_link_old_impl.register_validation_atomic]
    def test_register_duplicate_preserves_existing(self) -> None:
        """Verify duplicate registration raises without disturbing the prior module."""
        module = _mod("a", bindings=(_bind("x", _lit("Int")),))
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.DuplicateModuleError):
            self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Bool")),)))
        self.assertEqual(self.sut.get_module("a"), module)
        self.assertEqual(self.sut.recheck_count("a"), 0)

    # [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_import]
    def test_register_self_import_cycle(self) -> None:
        """Verify a module that imports itself raises a dependency cycle error."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.register_module(_mod("a", imports=("a",)))
        self.assertCountEqual(self.sut.module_ids(), ())

    # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old_impl.register_validation_atomic]
    def test_register_missing_import(self) -> None:
        """Verify registering a module with an unknown import raises and records nothing."""
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.register_module(_mod("a", imports=("ghost",)))
        self.assertCountEqual(self.sut.module_ids(), ())

    # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_duplicate_imports]
    def test_register_duplicate_imports_allowed(self) -> None:
        """Verify duplicated import entries are accepted by registration."""
        self.sut.register_module(_mod("base", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_mod("a", imports=("base", "base")))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("a"))

    # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_no_insert]
    def test_update_unknown_module(self) -> None:
        """Verify updating an unregistered module raises and inserts nothing."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.update_module(_mod("ghost"))
        self.assertCountEqual(self.sut.module_ids(), ())

    # [slug:type_link_old.update.missing_import] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old.update_missing_import_preserve] [slug:edge.type_link_old_impl.update_preserve_on_error]
    def test_update_missing_import_preserves_state(self) -> None:
        """Verify a rejected update preserves the prior definition and certification."""
        original = _mod("a", bindings=(_bind("x", _lit("Int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.update_module(_mod("a", imports=("ghost",)))
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.inv_dag_enforced]
    def test_update_cycle_rollback(self) -> None:
        """Verify an update introducing an import cycle rolls back to the prior graph."""
        self.sut.register_module(_mod("a"))
        self.sut.register_module(_mod("b", imports=("a",)))
        self.sut.register_module(_mod("c", imports=("b",)))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.update_module(_mod("b", imports=("c",)))
        self.assertEqual(self.sut.get_module("b").imports, ("a",))

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_invalidation] [slug:type_link_old.check.ok]
    def test_update_invalidates_transitive_dependents(self) -> None:
        """Verify an update forces its transitive dependents to be re-checked."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(
            _mod("b", imports=("a",), bindings=(_bind("y", _var("a.x")),))
        )
        self.sut.register_module(
            _mod("c", imports=("b",), bindings=(_bind("z", _var("b.y")),))
        )
        self.sut.register_module(_mod("d", bindings=(_bind("w", _lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(_mod("a", bindings=(_bind("x", _lit("Bool")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(report.skipped_modules, ("d",))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 2)
        self.assertEqual(self.sut.recheck_count("c"), 2)
        self.assertEqual(self.sut.recheck_count("d"), 1)

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_idempotent_invalidation]
    def test_update_identical_content_rechecks_self(self) -> None:
        """Verify even a content-identical update re-checks the updated module."""
        module = _mod("a", bindings=(_bind("x", _lit("Int")),))
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.sut.update_module(module)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 2)

    # [slug:edge.type_link_old_impl.update_reverse_dependents_only]
    def test_update_only_invalidates_reverse_dependents(self) -> None:
        """Verify an update invalidates only the module and modules importing it."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(
            _mod("b", imports=("a",), bindings=(_bind("y", _lit("Int")),))
        )
        self.sut.register_module(
            _mod("c", imports=("a",), bindings=(_bind("z", _lit("Int")),))
        )
        self.sut.register_module(_mod("d", bindings=(_bind("w", _lit("Int")),)))
        self.sut.check_workspace()
        self.sut.update_module(_mod("b", imports=("a",), bindings=(_bind("y", _lit("Bool")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.recheck_count("c"), 1)
        self.assertEqual(self.sut.recheck_count("d"), 1)

    # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown]
    def test_remove_unknown_module(self) -> None:
        """Verify removing an unregistered module raises and changes nothing."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.remove_module("ghost")
        self.assertCountEqual(self.sut.module_ids(), ())

    # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported_blocked]
    def test_remove_imported_blocked(self) -> None:
        """Verify removing a still-imported module raises and keeps it registered."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_mod("b", imports=("a",)))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.remove_module("a")
        self.assertCountEqual(self.sut.module_ids(), ("a", "b"))

    # [slug:type_link_old.remove.ok] [slug:edge.type_link_old_impl.remove_clears_state]
    def test_remove_clears_state(self) -> None:
        """Verify removal drops the definition, snapshot, and check counter."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        self.sut.remove_module("a")
        self.assertCountEqual(self.sut.module_ids(), ())
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty_report] [slug:edge.type_link_old_impl.batch_empty_noop]
    def test_batch_empty_report(self) -> None:
        """Verify an empty batch reports all certified modules as skipped."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 1)

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_unknown_atomic]
    def test_batch_removal_unknown_atomic(self) -> None:
        """Verify a batch removal of an unknown module commits nothing."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.apply_workspace_batch((), ("ghost",))
        self.assertCountEqual(self.sut.module_ids(), ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_removal_dangling_import]
    def test_batch_removal_dangling_import(self) -> None:
        """Verify a batch removal leaving a dangling import commits nothing."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_mod("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch((), ("a",))
        self.assertCountEqual(self.sut.module_ids(), ("a", "b"))
        self.assertTrue(self.sut.is_module_checked("b"))

    # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle_atomic]
    def test_batch_cycle_atomic(self) -> None:
        """Verify a batch introducing an import cycle commits no staged module."""
        self.sut.register_module(_mod("a"))
        self.sut.register_module(_mod("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (_mod("b", imports=("c",)), _mod("c", imports=("b",)))
            )
        self.assertEqual(self.sut.get_module("b").imports, ("a",))
        self.assertCountEqual(self.sut.module_ids(), ("a", "b"))

    # [slug:type_link_old.batch.coherence_error] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_coherence_rollback] [slug:edge.type_link_old_impl.batch_staged_rollback] [slug:edge.type_link_old_impl.batch_partial_verification_rollback] [slug:edge.type_link_old_impl.get_module_prebatch_view]
    def test_batch_coherence_rollback(self) -> None:
        """Verify a batch coherence failure rolls back earlier staged inference."""
        original = _mod("a", bindings=(_bind("x", _lit("Int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        duplicate = _trait("T", methods=(_sig("m"), _sig("m")))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.apply_workspace_batch(
                (
                    _mod("aaa", bindings=(_bind("y", _lit("Int")),)),
                    _mod("zzz", traits=(duplicate,)),
                )
            )
        self.assertCountEqual(self.sut.module_ids(), ("a",))
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_type_error_rollback]
    def test_batch_type_error_rollback(self) -> None:
        """Verify a batch type error rolls back already staged acyclic upserts."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.apply_workspace_batch(
                (
                    _mod("aaa", bindings=(_bind("y", _lit("Int")),)),
                    _mod("zzz", bindings=(_bind("z", _app(_lit("Int"), _lit("Int"))),)),
                )
            )
        self.assertCountEqual(self.sut.module_ids(), ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_remove_upsert_reset] [slug:edge.type_link_old_impl.batch_same_id_remove_upsert]
    def test_batch_remove_upsert_reset(self) -> None:
        """Verify removing and upserting one id resets it as a fresh registration."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (_mod("a", bindings=(_bind("x", _lit("Bool")),)),), ("a",)
        )
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.query_binding_type("a", "x").body, _tcon("Bool"))

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_upsert_update_vs_new]
    def test_batch_upsert_update_vs_new(self) -> None:
        """Verify an existing upsert behaves as an update while a new id registers."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (
                _mod("a", bindings=(_bind("x", _lit("Bool")),)),
                _mod("b", bindings=(_bind("y", _lit("Int")),)),
            )
        )
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 1)

    # [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_chained_ok]
    def test_batch_remove_chained(self) -> None:
        """Verify a batch can remove a chain of modules that only import each other."""
        self.sut.register_module(_mod("a"))
        self.sut.register_module(_mod("b", imports=("a",)))
        report = self.sut.apply_workspace_batch((), ("a", "b"))
        self.assertCountEqual(self.sut.module_ids(), ())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.total_bindings, 0)

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_noop_clean] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_repeat_no_recheck]
    def test_check_clean_workspace_noop(self) -> None:
        """Verify a clean workspace re-check reports every module as skipped."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        first = self.sut.check_workspace()
        self.assertEqual(first.checked_modules, ("a",))
        self.assertEqual(first.skipped_modules, ())
        second = self.sut.check_workspace()
        self.assertEqual(second.checked_modules, ())
        self.assertEqual(second.skipped_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.check.ok]
    def test_check_infers_expression_forms(self) -> None:
        """Verify inference supports literals, lambdas, application, lets, and records."""
        trait = _trait("T", methods=(_sig("m", (_tvar("P"),)),))
        impl = _impl("T", _tcon("Int"))
        module = _mod(
            "m",
            traits=(trait,),
            impls=(impl,),
            bindings=(
                _bind("a", _lit("Int")),
                _bind("b", _lam("p", _var("p"))),
                _bind("c", _app(_var("b"), _var("a"))),
                _bind("d", _let("q", _lit("Int"), _var("q"))),
                _bind("e", _record(("left", _var("a")), ("right", _var("b")))),
                _bind("f", _access(_var("e"), "left")),
                _bind("g", _call("T", "m", _var("a"))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "a").body, _tcon("Int"))
        self.assertEqual(self.sut.query_binding_type("m", "c").body, _tcon("Int"))
        self.assertEqual(self.sut.query_binding_type("m", "d").body, _tcon("Int"))
        self.assertEqual(self.sut.query_binding_type("m", "f").body, _tcon("Int"))
        self.assertEqual(self.sut.query_binding_type("m", "g").body, _tcon("Int"))

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_topological_order]
    def test_check_topological_order(self) -> None:
        """Verify modules are checked dependency-first."""
        self.sut.register_module(_mod("a"))
        self.sut.register_module(_mod("b", imports=("a",)))
        self.sut.register_module(_mod("c", imports=("b",)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))

    # [slug:type_link_old.check.ok]
    def test_check_mutual_recursion_scc(self) -> None:
        """Verify mutually recursive bindings share one strongly connected component."""
        module = _mod(
            "m",
            bindings=(
                _bind("f", _lam("x", _app(_var("g"), _var("x")))),
                _bind("g", _lam("x", _app(_var("f"), _var("x")))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        body = self.sut.query_binding_type("m", "f").body
        self.assertIsInstance(body, type_link_old.TFun)

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_skip] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_early_cutoff_digest] [slug:edge.type_link_old_impl.check_cutoff_count_unchanged]
    def test_check_early_cutoff_skip(self) -> None:
        """Verify an alpha-equivalent upstream signature skips downstream re-checking."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(
            _mod("b", imports=("a",), bindings=(_bind("y", _var("a.x")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _mod("a", bindings=(_bind("x", _let("q", _lit("Int"), _var("q"))),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("a"), 2)
        self.assertEqual(self.sut.recheck_count("b"), 1)

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old_impl.check_alpha_equivalent_cutoff]
    def test_check_alpha_equivalent_cutoff(self) -> None:
        """Verify a renamed type variable does not defeat early cutoff."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lam("p", _var("p"))),)))
        self.sut.register_module(
            _mod("b", imports=("a",), bindings=(_bind("y", _var("a.x")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(_mod("a", bindings=(_bind("x", _lam("q", _var("q"))),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_trait_change_forces_recheck] [slug:edge.type_link_old_impl.check_trait_change_blocks_cutoff]
    def test_check_trait_change_forces_recheck(self) -> None:
        """Verify a trait definition change forces downstream dependents to re-check."""
        self.sut.register_module(
            _mod("a", traits=(_trait("T"),), bindings=(_bind("x", _lit("Int")),))
        )
        self.sut.register_module(
            _mod("b", imports=("a",), bindings=(_bind("y", _var("a.x")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _mod(
                "a",
                traits=(_trait("T", methods=(_sig("m"),)),),
                bindings=(_bind("x", _lit("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(self.sut.recheck_count("b"), 2)

    # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.inv_transitive_coherence]
    def test_check_transitive_trait_change_blocks_cutoff(self) -> None:
        """Verify a transitive trait implementation change disables early cutoff."""
        self.sut.register_module(
            _mod(
                "a",
                type_decls=("C",),
                traits=(_trait("T"),),
                impls=(_impl("T", _tcon("C")),),
                bindings=(_bind("x", _lit("Int")),),
            )
        )
        self.sut.register_module(
            _mod("b", imports=("a",), bindings=(_bind("y", _var("a.x")),))
        )
        self.sut.register_module(
            _mod("c", imports=("b",), bindings=(_bind("z", _var("b.y")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _mod(
                "a",
                type_decls=("C", "D"),
                traits=(_trait("T"),),
                impls=(_impl("T", _tcon("D")),),
                bindings=(_bind("x", _lit("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(self.sut.recheck_count("c"), 2)

    # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_unknown_trait_method]
    def test_check_unknown_trait(self) -> None:
        """Verify a trait method call on an unknown trait raises a coherence error."""
        self.sut.register_module(
            _mod("m", bindings=(_bind("x", _call("Ghost", "m", _lit("Int"))),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_unknown_trait_method]
    def test_check_unknown_trait_method(self) -> None:
        """Verify a call to an undeclared trait method raises a coherence error."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("T", methods=(_sig("m"),)),),
                bindings=(_bind("x", _call("T", "nope", _lit("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_unknown_trait_method]
    def test_check_non_visible_trait_method(self) -> None:
        """Verify a trait declared only transitively is not visible to a module."""
        self.sut.register_module(_mod("a", traits=(_trait("T", methods=(_sig("m"),)),)))
        self.sut.register_module(_mod("b", imports=("a",)))
        self.sut.register_module(
            _mod("c", imports=("b",), bindings=(_bind("x", _call("T", "m", _lit("Int"))),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_residual_tvar_allowed] [slug:edge.type_link_old.resolve_tvar_no_impl]
    def test_check_residual_tvar_allowed(self) -> None:
        """Verify a residual trait constraint over a type variable is permitted."""
        module = _mod(
            "m",
            traits=(_trait("T", methods=(_sig("m", (_tvar("P"),)),)),),
            bindings=(_bind("x", _lam("p", _call("T", "m", _var("p")))),),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("m", "x")
        self.assertIsInstance(scheme.body, type_link_old.TFun)
        self.assertEqual(len(scheme.constraints), 1)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("m", "T", _tvar("z"))

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_ambiguous_constraint]
    def test_check_ambiguous_constraint(self) -> None:
        """Verify a residual constraint not determined by the body type is rejected."""
        constrained = _lam("p", _call("T", "m", _var("p")))
        discard = _lam("q", _lit("Int"))
        module = _mod(
            "m",
            traits=(_trait("T", methods=(_sig("m", (_tvar("P"),)),)),),
            bindings=(_bind("x", _app(discard, constrained)),),
        )
        self.sut.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.scc_ambiguity]
    def test_check_let_constraint_generalized(self) -> None:
        """Verify a let-bound value generalizes the constraints produced while inferring it."""
        value = _lam("p", _call("T", "m", _var("p")))
        module = _mod(
            "m",
            traits=(_trait("T", methods=(_sig("m", (_tvar("P"),)),)),),
            bindings=(_bind("x", _let("f", value, _lit("Int"))),),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "x").body, _tcon("Int"))

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_residual_tvar_allowed]
    def test_check_supertrait_subsumed_constraint_dropped(self) -> None:
        """Verify a supertrait-subsumed constraint on the same target is dropped."""
        traits = (
            _trait("Show", methods=(_sig("s", (_tvar("P"),)),)),
            _trait("Eq", supertraits=("Show",), methods=(_sig("e", (_tvar("P"),)),)),
        )
        value = _lam(
            "p",
            _lam(
                "r",
                _record(
                    ("a", _call("Show", "s", _var("p"))),
                    ("b", _call("Eq", "e", _var("p"))),
                    ("c", _call("Show", "s", _var("r"))),
                ),
            ),
        )
        self.sut.register_module(
            _mod("m", traits=traits, bindings=(_bind("x", value),))
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("m", "x"),
            type_link_old.Scheme(
                ("t0", "t1"),
                _tfun(
                    _tvar("t0"),
                    _tfun(
                        _tvar("t1"),
                        _trecord(
                            ("a", _tcon("Int")),
                            ("b", _tcon("Int")),
                            ("c", _tcon("Int")),
                        ),
                    ),
                ),
                (
                    type_link_old.TraitConstraint("Eq", _tvar("t0")),
                    type_link_old.TraitConstraint("Show", _tvar("t1")),
                ),
            ),
        )

    # [slug:type_link_old.check.ok]
    def test_check_lambda_field_projection_unifies_tvar(self) -> None:
        """Verify projecting a field from an unbound variable unifies it with a record type."""
        module = _mod(
            "m",
            bindings=(_bind("x", _lam("p", _access(_var("p"), "field"))),),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("m", "x"),
            type_link_old.Scheme(
                ("t0",),
                _tfun(_trecord(("field", _tvar("t0"))), _tvar("t0")),
            ),
        )

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
    def test_check_duplicate_record_in_expression(self) -> None:
        """Verify duplicate record fields in an expression are rejected."""
        module = _mod(
            "m",
            bindings=(_bind("x", _record(("a", _lit("Int")), ("a", _lit("Int")))),),
        )
        self.sut.register_module(module)
        with self.assertRaises((type_link_old.TypeCheckError, type_link_old.TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
    def test_check_duplicate_record_in_definition(self) -> None:
        """Verify duplicate record fields in a trait method signature are rejected."""
        trait = _trait(
            "T",
            methods=(
                _sig("m", (_trecord(("a", _tcon("Int")), ("a", _tcon("Int"))),)),
            ),
        )
        self.sut.register_module(_mod("m", traits=(trait,)))
        with self.assertRaises((type_link_old.TypeCheckError, type_link_old.TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
    def test_check_duplicate_record_in_unification(self) -> None:
        """Verify a duplicate-field record reaching method argument unification is rejected."""
        trait = _trait(
            "T",
            methods=(
                _sig(
                    "m",
                    (_trecord(("a", _tvar("P")), ("a", _tvar("P"))),),
                ),
            ),
        )
        record = _record(("a", _lit("Int")), ("a", _lit("Int")))
        self.sut.register_module(
            _mod(
                "m",
                traits=(trait,),
                impls=(_impl("T", _tcon("Int")),),
                bindings=(_bind("x", _call("T", "m", _lit("Int"), (record,))),),
            )
        )
        with self.assertRaises((type_link_old.TypeCheckError, type_link_old.TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
    def test_check_duplicate_record_in_impl_head(self) -> None:
        """Verify duplicate record fields in an implementation head are rejected."""
        duplicate = _trecord(("a", _tvar("P")), ("a", _tvar("P")))
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("T"),),
                impls=(_impl("T", duplicate),),
            )
        )
        with self.assertRaises((type_link_old.TypeCheckError, type_link_old.TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
    def test_check_duplicate_record_in_impl_bound(self) -> None:
        """Verify duplicate record fields in an implementation bound are rejected."""
        duplicate = _trecord(("a", _tvar("P")), ("a", _tvar("P")))
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("T"), _trait("S")),
                impls=(_impl("T", _tcon("Int"), bounds=(_bound("S", duplicate),)),),
            )
        )
        with self.assertRaises((type_link_old.TypeCheckError, type_link_old.TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
    def test_check_duplicate_record_in_assoc_bindings(self) -> None:
        """Verify duplicate record fields in associated type bindings are rejected."""
        duplicate = _trecord(("a", _tvar("P")), ("a", _tvar("P")))
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("T", assoc_types=("A",)),),
                impls=(_impl("T", _tcon("Int"), assoc_bindings=(("A", duplicate),)),),
            )
        )
        with self.assertRaises((type_link_old.TypeCheckError, type_link_old.TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_impl_overlap] [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.inv_transitive_coherence]
    def test_check_transitive_impl_overlap(self) -> None:
        """Verify an impl visible only through an import still triggers overlap rejection."""
        self.sut.register_module(
            _mod(
                "a",
                type_decls=("C",),
                traits=(_trait("T"),),
                impls=(_impl("T", _tcon("C", _tvar("P"))),),
            )
        )
        self.sut.register_module(
            _mod(
                "b",
                imports=("a",),
                type_decls=("C",),
                impls=(_impl("T", _tcon("C", _tcon("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction]
    def test_check_value_restriction(self) -> None:
        """Verify an expansive binding retaining a free type variable is rejected."""
        self.sut.register_module(
            _mod("a", bindings=(_bind("id", _lam("p", _var("p"))),))
        )
        self.sut.register_module(
            _mod(
                "b",
                imports=("a",),
                bindings=(_bind("x", _app(_var("a.id"), _lam("q", _var("q")))),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction]
    def test_check_value_restriction_exemptions(self) -> None:
        """Verify record, let, field access, and trait call expansiveness rules."""
        trait = _trait("T", methods=(_sig("m", (_tvar("P"),)),))
        module = _mod(
            "m",
            traits=(trait,),
            impls=(_impl("T", _tcon("Int")),),
            bindings=(
                _bind("r", _record(("a", _lit("Int")), ("b", _lit("Bool")))),
                _bind("l", _let("q", _lit("Int"), _var("q"))),
                _bind("f", _access(_var("r"), "a")),
                _bind("t", _call("T", "m", _lit("Int"))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "f").body, _tcon("Int"))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_violation]
    def test_check_orphan_violation(self) -> None:
        """Verify an implementation with neither a local trait nor head is rejected."""
        self.sut.register_module(
            _mod("m", impls=(_impl("T", _tcon("Foreign")),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_impl_overlap]
    def test_check_impl_overlap(self) -> None:
        """Verify two unifiable implementation heads are rejected as overlapping."""
        self.sut.register_module(
            _mod(
                "m",
                type_decls=("C",),
                traits=(_trait("T"),),
                impls=(_impl("T", _tcon("C")), _impl("T", _tcon("C"))),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_duplicate_members_supertrait_cycle]
    def test_check_duplicate_trait_methods(self) -> None:
        """Verify a trait declaring duplicate method names is rejected."""
        self.sut.register_module(
            _mod("m", traits=(_trait("T", methods=(_sig("m"), _sig("m"))),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_duplicate_members_supertrait_cycle]
    def test_check_duplicate_assoc_types(self) -> None:
        """Verify a trait declaring duplicate associated type names is rejected."""
        self.sut.register_module(_mod("m", traits=(_trait("T", assoc_types=("A", "A")),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_duplicate_members_supertrait_cycle]
    def test_check_supertrait_cycle(self) -> None:
        """Verify a cyclic supertrait relation is rejected."""
        traits = (
            _trait("A", supertraits=("B",)),
            _trait("B", supertraits=("A",)),
        )
        self.sut.register_module(_mod("m", traits=traits))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_check_shared_supertrait_acyclic(self) -> None:
        """Verify a shared acyclic supertrait and an unknown supertrait are accepted."""
        traits = (
            _trait("A"),
            _trait("B", supertraits=("A",)),
            _trait("C", supertraits=("A", "B")),
            _trait("D", supertraits=("Ghost",)),
        )
        self.sut.register_module(_mod("m", traits=traits))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment]
    def test_check_supertrait_entailment_failure(self) -> None:
        """Verify a missing supertrait implementation fails bounded entailment."""
        traits = (_trait("T", supertraits=("S",)), _trait("S"))
        self.sut.register_module(
            _mod("m", traits=traits, impls=(_impl("T", _tcon("Int")),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment]
    def test_check_bounded_supertrait_entailment(self) -> None:
        """Verify bounded supertrait entailment accepts transitively entailed bounds."""
        traits = (
            _trait("Q"),
            _trait("S", supertraits=("Q",)),
            _trait("T", supertraits=("S",), methods=(_sig("m", (_tvar("P"),)),)),
        )
        impls = (
            _impl("Q", _tcon("Int")),
            _impl("S", _tcon("Int"), bounds=(_bound("Q", _tcon("Int")),)),
            _impl(
                "T",
                _tcon("Int"),
                bounds=(_bound("S", _tcon("Int")),),
            ),
        )
        self.sut.register_module(
            _mod(
                "m",
                traits=traits,
                impls=impls,
                bindings=(_bind("x", _call("T", "m", _lit("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "x").body, _tcon("Int"))

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_bound_depth_limit]
    def test_check_bound_depth_limit(self) -> None:
        """Verify concrete constraint discharge beyond depth 32 is rejected."""
        traits = tuple(
            _trait(f"T{index}", methods=(_sig("m", (_tvar("P"),)),)) for index in range(34)
        )
        impls = tuple(
            _impl(f"T{index}", _tcon("Int"), bounds=(_bound(f"T{index + 1}", _tcon("Int")),))
            for index in range(33)
        ) + (_impl("T33", _tcon("Int")),)
        self.sut.register_module(
            _mod(
                "m",
                traits=traits,
                impls=impls,
                bindings=(_bind("x", _call("T0", "m", _lit("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.cyclic_bound_discharge]
    def test_check_cyclic_bound_discharge(self) -> None:
        """Verify a self-referential concrete bound is rejected as cyclic."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("T", methods=(_sig("m", (_tvar("P"),)),)),),
                impls=(_impl("T", _tcon("Int"), bounds=(_bound("T", _tcon("Int")),)),),
                bindings=(_bind("x", _call("T", "m", _lit("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error]
    def test_check_concrete_constraint_without_impl(self) -> None:
        """Verify a concrete trait constraint with no matching implementation fails."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("T", methods=(_sig("m", (_tvar("P"),)),)),),
                bindings=(_bind("x", _call("T", "m", _lit("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_check_constraint_bounds_discharge(self) -> None:
        """Verify concrete bounds of a matching implementation are discharged."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(
                    _trait("T", methods=(_sig("m", (_tvar("P"),)),)),
                    _trait("S"),
                ),
                impls=(
                    _impl("S", _tcon("Int")),
                    _impl("T", _tcon("Int"), bounds=(_bound("S", _tcon("Int")),)),
                ),
                bindings=(_bind("x", _call("T", "m", _lit("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "x").body, _tcon("Int"))

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.check_unification_failure]
    def test_check_unification_failure(self) -> None:
        """Verify an application of a non-function reports the offending binding context."""
        self.sut.register_module(
            _mod("m", bindings=(_bind("x", _app(_lit("Int"), _lit("Int"))),))
        )
        with self.assertRaises(type_link_old.TypeCheckError) as caught:
            self.sut.check_workspace()
        self.assertEqual(caught.exception.module_id, "m")
        self.assertEqual(caught.exception.binding_name, "x")
        self.assertTrue(str(caught.exception))

    # [slug:type_link_old.check.type_error]
    def test_check_occurs_failure(self) -> None:
        """Verify the occurs check rejects a self-applied lambda parameter."""
        self.sut.register_module(
            _mod(
                "m",
                bindings=(_bind("x", _lam("p", _app(_var("p"), _var("p")))),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_check_unresolved_binding(self) -> None:
        """Verify referencing an invisible bare binding raises a type error."""
        self.sut.register_module(_mod("m", bindings=(_bind("x", _var("missing")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_check_unresolved_qualified_binding(self) -> None:
        """Verify referencing a missing qualified binding raises a type error."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(
            _mod("b", imports=("a",), bindings=(_bind("y", _var("a.missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_empty_bindings]
    def test_check_empty_bindings(self) -> None:
        """Verify a module with no bindings certifies with no exported schemes."""
        self.sut.register_module(_mod("m"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("m",))
        self.assertEqual(report.total_bindings, 0)
        self.assertTrue(self.sut.is_module_checked("m"))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("m", "absent")

    # [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_failure_rollback] [slug:edge.type_link_old_impl.check_no_partial_certification]
    def test_check_rollback_on_failure(self) -> None:
        """Verify a failed pass certifies no earlier module of the same pass."""
        self.sut.register_module(_mod("aaa", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(
            _mod("zzz", bindings=(_bind("z", _app(_lit("Int"), _lit("Int"))),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("aaa"))
        self.assertFalse(self.sut.is_module_checked("zzz"))
        self.assertEqual(self.sut.recheck_count("aaa"), 0)
        self.assertEqual(self.sut.recheck_count("zzz"), 0)

    # [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.inv_chain_back_edge]
    def test_check_chain_back_edge(self) -> None:
        """Verify a back edge along a deep import chain is rejected."""
        self.sut.register_module(_mod("a"))
        self.sut.register_module(_mod("b", imports=("a",)))
        self.sut.register_module(_mod("c", imports=("b",)))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.apply_workspace_batch((_mod("a", imports=("c",)),))
        self.assertEqual(self.sut.get_module("a").imports, ())

    # [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_unknown_vs_unchecked]
    def test_query_unknown_module(self) -> None:
        """Verify querying an unregistered module raises an unknown module error."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("ghost", "x")

    # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_unknown_vs_unchecked] [slug:edge.type_link_old_impl.query_reads_snapshot]
    def test_query_unchecked_module(self) -> None:
        """Verify querying a registered but unchecked module raises a type error."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("a", "x")

    # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_absent_binding]
    def test_query_absent_binding(self) -> None:
        """Verify querying an absent binding of a checked module raises a type error."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("a", "absent")

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalized]
    def test_query_alpha_normalized(self) -> None:
        """Verify the queried scheme is alpha-normalized in first-appearance order."""
        module = _mod("a", bindings=(_bind("x", _lam("p", _lam("q", _var("p")))),))
        self.sut.register_module(module)
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("a", "x")
        self.assertEqual(
            scheme,
            type_link_old.Scheme(
                ("t0", "t1"), _tfun(_tvar("t0"), _tfun(_tvar("t1"), _tvar("t0")))
            ),
        )

    # [slug:edge.type_link_old.module_ids_includes_unchecked] [slug:edge.type_link_old.recheck_count_zero_defaults]
    def test_observability_defaults(self) -> None:
        """Verify observability queries include unchecked modules and zero defaults."""
        self.sut.register_module(_mod("a"))
        self.assertCountEqual(self.sut.module_ids(), ("a",))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("ghost"))
        self.assertEqual(self.sut.recheck_count("ghost"), 0)

    # [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_unknown_module]
    def test_resolve_unknown_module(self) -> None:
        """Verify resolving in an unregistered module raises an unknown module error."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.resolve_trait_impl("ghost", "T", _tcon("Int"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_zero_or_invisible]
    def test_resolve_invisible_or_zero(self) -> None:
        """Verify an invisible trait or a target with no matching impl is rejected."""
        self.sut.register_module(
            _mod("m", type_decls=("C",), traits=(_trait("T"),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("m", "Ghost", _tcon("C"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("m", "T", _tcon("C"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_ambiguous_heads]
    def test_resolve_ambiguous_heads(self) -> None:
        """Verify a target unifying with two visible heads is rejected as ambiguous."""
        self.sut.register_module(
            _mod(
                "m",
                type_decls=("C",),
                traits=(_trait("T"),),
                impls=(_impl("T", _tcon("C")), _impl("T", _tcon("C"))),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("m", "T", _tcon("C"))

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_unique_visibility]
    def test_resolve_unique_visibility(self) -> None:
        """Verify resolution finds the unique impl from the transitive closure."""
        self.sut.register_module(
            _mod(
                "a",
                type_decls=("C",),
                traits=(_trait("T"),),
                impls=(_impl("T", _tcon("C")),),
            )
        )
        self.sut.register_module(_mod("b", imports=("a",)))
        resolved = self.sut.resolve_trait_impl("b", "T", _tcon("C"))
        self.assertEqual(resolved, _impl("T", _tcon("C")))

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old_impl.resolve_freshened_heads]
    def test_resolve_freshened_heads(self) -> None:
        """Verify a parameterized impl head matches many fresh concrete targets."""
        self.sut.register_module(
            _mod(
                "m",
                type_decls=("C",),
                traits=(_trait("T"),),
                impls=(_impl("T", _tcon("C", _tvar("P"))),),
            )
        )
        resolved = self.sut.resolve_trait_impl("m", "T", _tcon("C", _tcon("Int")))
        self.assertEqual(resolved.trait_name, "T")
        other = self.sut.resolve_trait_impl("m", "T", _tcon("C", _tcon("Bool")))
        self.assertEqual(other.trait_name, "T")

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.trecord_sorted_fields]
    def test_check_record_sorted_fields(self) -> None:
        """Verify records with equal field pairs in different orders unify."""
        trait = _trait(
            "T",
            methods=(
                _sig(
                    "m",
                    (_trecord(("a", _tvar("P")), ("b", _tvar("P"))),),
                ),
            ),
        )
        record = _record(("b", _lit("Int")), ("a", _lit("Int")))
        self.sut.register_module(
            _mod(
                "m",
                traits=(trait,),
                impls=(_impl("T", _tcon("Int")),),
                bindings=(_bind("x", _call("T", "m", _lit("Int"), (record,))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "x").body, _tcon("Int"))

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.trecord_sorted_fields]
    def test_check_record_field_mismatch(self) -> None:
        """Verify closed records with differing field sets fail to unify."""
        trait = _trait(
            "T",
            methods=(
                _sig(
                    "m",
                    (_trecord(("a", _tvar("P")), ("b", _tvar("P"))),),
                ),
            ),
        )
        record = _record(("a", _lit("Int")))
        self.sut.register_module(
            _mod(
                "m",
                traits=(trait,),
                bindings=(_bind("x", _call("T", "m", _lit("Int"), (record,))),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_check_tproj_normalization(self) -> None:
        """Verify an associated type projection reduces through a visible impl."""
        trait = _trait(
            "T",
            methods=(_sig("m", (_tvar("P"),), _tproj(_tvar("P"), "T", "A")),),
            assoc_types=("A",),
        )
        self.sut.register_module(
            _mod(
                "m",
                type_decls=("C",),
                traits=(trait, _trait("U")),
                impls=(
                    _impl("U", _tcon("Int")),
                    _impl("T", _tcon("Bool"), assoc_bindings=(("A", _tcon("Str")),)),
                    _impl("T", _tcon("Int"), assoc_bindings=(("A", _tcon("Str")),)),
                ),
                bindings=(_bind("x", _call("T", "m", _lit("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "x").body, _tcon("Str"))

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.tproj_no_assoc_terminates]
    def test_check_tproj_absent_assoc(self) -> None:
        """Verify a projection whose associated type is absent stays unnormalized."""
        trait = _trait(
            "T",
            methods=(_sig("m", (_tvar("P"),), _tproj(_tvar("P"), "T", "B")),),
            assoc_types=("A",),
        )
        self.sut.register_module(
            _mod(
                "m",
                traits=(trait,),
                impls=(_impl("T", _tcon("Int"), assoc_bindings=(("A", _tcon("Str")),)),),
                bindings=(_bind("x", _call("T", "m", _lit("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertIsInstance(self.sut.query_binding_type("m", "x").body, type_link_old.TProj)

    # [slug:type_link_old.check.type_error]
    def test_check_tproj_unify_mismatch(self) -> None:
        """Verify projections with different associated names fail to unify."""
        trait = _trait(
            "T",
            methods=(
                _sig("p", (_tvar("P"),), _tproj(_tcon("Int"), "T", "B")),
                _sig("q", (_tproj(_tcon("Int"), "T", "C"),), _tcon("Int")),
            ),
        )
        self.sut.register_module(
            _mod(
                "m",
                traits=(trait,),
                impls=(_impl("T", _tcon("Int")),),
                bindings=(
                    _bind(
                        "x",
                        _call(
                            "T",
                            "q",
                            _lit("Int"),
                            (_call("T", "p", _lit("Int")),),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.tproj_no_assoc_terminates]
    def test_check_tproj_seen_guard(self) -> None:
        """Verify repeated projection normalization terminates via the seen guard."""
        trait = _trait(
            "T",
            methods=(_sig("m", (_tvar("P"),), _tproj(_tvar("P"), "T", "A")),),
            assoc_types=("A",),
        )
        self.sut.register_module(
            _mod(
                "m",
                traits=(trait,),
                impls=(
                    _impl(
                        "T",
                        _tcon("Int"),
                        assoc_bindings=(("A", _tproj(_tcon("Int"), "T", "A")),),
                    ),
                ),
                bindings=(_bind("x", _call("T", "m", _lit("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertIsInstance(self.sut.query_binding_type("m", "x").body, type_link_old.TProj)

    # [slug:type_link_old.check.type_error]
    def test_check_tcon_arity_mismatch(self) -> None:
        """Verify type constructors with differing arity fail to unify."""
        trait = _trait(
            "T",
            methods=(_sig("m", (_tcon("Pair", _tvar("P"), _tvar("P")),)),),
        )
        self.sut.register_module(
            _mod(
                "m",
                traits=(trait,),
                bindings=(_bind("x", _call("T", "m", _lit("Int"), (_lit("Pair"),))),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_check_tcon_name_mismatch(self) -> None:
        """Verify type constructors with differing names fail to unify."""
        trait = _trait(
            "T",
            methods=(_sig("m", (_tcon("Other"),)),),
        )
        self.sut.register_module(
            _mod(
                "m",
                traits=(trait,),
                bindings=(_bind("x", _call("T", "m", _lit("Int"), (_lit("Int"),))),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_check_constrained_type_constructor_forms(self) -> None:
        """Verify constructor, function, record, projection, and variable impl heads unify."""
        traits = (
            _trait("BoxT", methods=(_sig("box", (_tvar("P"),), _tcon("Box", _tvar("P"))),)),
            _trait("UnboxT", methods=(_sig("unbox", (_tcon("Box", _tvar("P")),), _tvar("P")),)),
            _trait("FunT", methods=(_sig("m", (_tvar("P"),)),)),
            _trait("RecT", methods=(_sig("m", (_tvar("P"),)),)),
            _trait("VarT", methods=(_sig("m", (_tvar("P"),)),)),
        )
        impls = (
            _impl("BoxT", _tcon("Int")),
            _impl("UnboxT", _tcon("Box", _tvar("P"))),
            _impl("FunT", _tfun(_tvar("P"), _tvar("P"))),
            _impl("RecT", _trecord(("k", _tvar("P")))),
            _impl("VarT", _tvar("P")),
        )
        bindings = (
            _bind("b", _call("BoxT", "box", _lit("Int"))),
            _bind("u", _call("UnboxT", "unbox", _var("b"))),
            _bind("f", _call("FunT", "m", _lam("z", _var("z")))),
            _bind("r", _call("RecT", "m", _record(("k", _lit("Int"))))),
            _bind("v", _call("VarT", "m", _lit("Bool"))),
        )
        self.sut.register_module(
            _mod("m", traits=traits, impls=impls, bindings=bindings)
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "u").body, _tcon("Box", _tcon("Int")))

    # [slug:type_link_old.check.type_error]
    def test_check_impl_head_mismatch_fails(self) -> None:
        """Verify a concrete constraint with no matching impl form fails discharge."""
        traits = (
            _trait("FunT", methods=(_sig("m", (_tvar("P"),)),)),
        )
        impls = (_impl("FunT", _tfun(_tvar("P"), _tvar("P"))),)
        self.sut.register_module(
            _mod(
                "m",
                traits=traits,
                impls=impls,
                bindings=(_bind("x", _call("FunT", "m", _lam("z", _lit("Int")))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()


    # [slug:type_link_old.check.ok]
    def test_check_bare_import_lookup(self) -> None:
        """Verify an unqualified binding resolves through the declared import order."""
        self.sut.register_module(_mod("a", bindings=(_bind("x", _lit("Int")),)))
        self.sut.register_module(_mod("c", bindings=(_bind("z", _lit("Bool")),)))
        self.sut.register_module(
            _mod("b", imports=("c", "a"), bindings=(_bind("y", _var("x")),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("b", "y").body, _tcon("Int"))

    # [slug:type_link_old.check.type_error]
    def test_check_unimported_qualified_binding(self) -> None:
        """Verify a qualified binding naming a non-imported module raises a type error."""
        self.sut.register_module(_mod("m", bindings=(_bind("x", _var("zzz.y")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_check_field_access_on_non_record(self) -> None:
        """Verify projecting a field from a non-record type raises a type error."""
        self.sut.register_module(
            _mod("m", bindings=(_bind("x", _access(_lit("Int"), "a")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_check_field_access_missing_field(self) -> None:
        """Verify projecting an absent field from a record raises a type error."""
        self.sut.register_module(
            _mod(
                "m",
                bindings=(
                    _bind("x", _access(_record(("a", _lit("Int"))), "b")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_impl_overlap]
    def test_check_non_overlapping_impls(self) -> None:
        """Verify same-trait implementations with disjoint heads are accepted."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("T"),),
                impls=(_impl("T", _tcon("Int")), _impl("T", _tcon("Bool"))),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.coherence_error]
    def test_check_impl_head_constructor_mismatch(self) -> None:
        """Verify a concrete constraint rejects a non-matching constructor head."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(
                    _trait(
                        "UnboxT",
                        methods=(_sig("unbox", (_tcon("Box", _tvar("P")),), _tvar("P")),),
                    ),
                ),
                impls=(_impl("UnboxT", _tcon("Box", _tvar("P"))),),
                bindings=(_bind("x", _call("UnboxT", "unbox", _lit("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error]
    def test_check_impl_head_function_mismatch(self) -> None:
        """Verify a concrete constraint rejects a non-matching function head."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("FunT", methods=(_sig("m", (_tvar("P"),)),)),),
                impls=(_impl("FunT", _tfun(_tvar("P"), _tvar("P"))),),
                bindings=(_bind("x", _call("FunT", "m", _lit("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error]
    def test_check_impl_head_record_mismatch(self) -> None:
        """Verify a concrete constraint rejects a non-record target for a record head."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("RecT", methods=(_sig("m", (_tvar("P"),)),)),),
                impls=(_impl("RecT", _trecord(("k", _tvar("P")))),),
                bindings=(_bind("x", _call("RecT", "m", _lit("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error]
    def test_check_impl_head_record_fields_mismatch(self) -> None:
        """Verify a concrete constraint rejects differing record field sets."""
        self.sut.register_module(
            _mod(
                "m",
                traits=(_trait("RecT", methods=(_sig("m", (_tvar("P"),)),)),),
                impls=(_impl("RecT", _trecord(("k", _tvar("P")))),),
                bindings=(
                    _bind("x", _call("RecT", "m", _record(("j", _lit("Int"))))),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_check_impl_head_projection_match(self) -> None:
        """Verify projection heads unify with projection targets."""
        traits = (
            _trait(
                "PT",
                methods=(
                    _sig("p", (_tvar("P"),), _tproj(_tcon("Int"), "PT", "A")),
                    _sig("q", (_tproj(_tcon("Int"), "PT", "A"),), _tcon("Int")),
                ),
                assoc_types=("A",),
            ),
        )
        impls = (
            _impl("PT", _tproj(_tcon("Int"), "PT", "A")),
            _impl("PT", _tcon("Int")),
        )
        bindings = (
            _bind("t", _call("PT", "p", _lit("Int"))),
            _bind("x", _call("PT", "q", _var("t"))),
        )
        self.sut.register_module(
            _mod("m", traits=traits, impls=impls, bindings=bindings)
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "x").body, _tcon("Int"))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment]
    def test_check_supertrait_candidate_head_mismatch(self) -> None:
        """Verify a supertrait candidate with a non-matching head fails entailment."""
        traits = (_trait("S"), _trait("T", supertraits=("S",)))
        impls = (_impl("S", _tcon("Bool")), _impl("T", _tcon("Int")))
        self.sut.register_module(_mod("m", traits=traits, impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment]
    def test_check_supertrait_bounds_not_entailed(self) -> None:
        """Verify bounds on differing targets fail bounded supertrait entailment."""
        traits = (_trait("Q"), _trait("S"), _trait("T", supertraits=("S",)))
        impls = (
            _impl("S", _tcon("Int"), bounds=(_bound("Q", _tcon("Bool")),)),
            _impl("T", _tcon("Int"), bounds=(_bound("S", _tcon("Int")),)),
        )
        self.sut.register_module(_mod("m", traits=traits, impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment]
    def test_check_supertrait_direct_bound_entailment(self) -> None:
        """Verify a candidate bound matching an impl bound directly is entailed."""
        traits = (_trait("Q"), _trait("S"), _trait("T", supertraits=("S",)))
        impls = (
            _impl("S", _tcon("Int"), bounds=(_bound("Q", _tcon("Int")),)),
            _impl("T", _tcon("Int"), bounds=(_bound("Q", _tcon("Int")),)),
        )
        self.sut.register_module(_mod("m", traits=traits, impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment]
    def test_check_supertrait_bound_not_a_subtrait(self) -> None:
        """Verify a candidate bound naming a non-supertrait fails entailment."""
        traits = (_trait("R"), _trait("S"), _trait("T", supertraits=("S",)))
        impls = (
            _impl("S", _tcon("Int"), bounds=(_bound("R", _tcon("Int")),)),
            _impl("T", _tcon("Int"), bounds=(_bound("S", _tcon("Int")),)),
        )
        self.sut.register_module(_mod("m", traits=traits, impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_duplicate_members_supertrait_cycle]
    def test_check_supertrait_duplicate_declaration(self) -> None:
        """Verify a duplicated supertrait declaration is accepted and entailed."""
        traits = (
            _trait("Q"),
            _trait("S", supertraits=("Q", "Q")),
            _trait("T", supertraits=("S",)),
        )
        impls = (
            _impl("Q", _tcon("Int")),
            _impl("S", _tcon("Int"), bounds=(_bound("Q", _tcon("Int")),)),
            _impl("T", _tcon("Int"), bounds=(_bound("S", _tcon("Int")),)),
        )
        self.sut.register_module(_mod("m", traits=traits, impls=impls))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment]
    def test_check_supertrait_unknown_bound_trait(self) -> None:
        """Verify an undeclared bound trait cannot entail a candidate requirement."""
        traits = (_trait("Q"), _trait("S"), _trait("T", supertraits=("S",)))
        impls = (
            _impl("S", _tcon("Int"), bounds=(_bound("Q", _tcon("Int")),)),
            _impl("T", _tcon("Int"), bounds=(_bound("Missing", _tcon("Int")),)),
        )
        self.sut.register_module(_mod("m", traits=traits, impls=impls))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T17:34:24Z
# LAST_CHANGED: 2026-11-22T17:31:01Z
# CHANGES:
# - [2026-11-22T17:31:01Z] [kind:behavior] [Lines: NEW] Delta: Updated ~1 (TypeLinkerImplTest.test_check_supertrait_subsumed_constraint_dropped)
# COVERAGE_AUDIT: 2026-11-22T17:31:01Z
# CROSS_QA_A_AUDIT: 2026-11-22T17:34:21Z
# CROSS_QA_B_AUDIT: 2026-11-22T17:34:24Z
# QA_AUDIT: 2026-11-22T17:31:01Z
# TEST_REQ_AUDIT: 2026-11-22T17:31:06Z
# --- END AUTOFAB METADATA ---

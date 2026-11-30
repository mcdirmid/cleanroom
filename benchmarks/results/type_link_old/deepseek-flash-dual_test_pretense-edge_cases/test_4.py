"""Unit tests for the incremental Hindley-Milner type linker implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from type_link_old.lib_a.type_link_old import (
    App,
    BindingDef,
    Expr,
    FieldAccess,
    Lam,
    Let,
    Lit,
    MethodSig,
    ModuleDef,
    ModuleDependencyCycleError,
    DuplicateModuleError,
    MissingImportError,
    Record,
    Scheme,
    TCon,
    TFun,
    TProj,
    TRecord,
    TVar,
    TraitConstraint,
    TraitCoherenceError,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeLinkError,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)
from type_link_old.lib_a import type_link_old_impl


def _module(
    module_id: str,
    imports: tuple[str, ...] = (),
    decls: tuple[str, ...] = (),
    traits: tuple[TraitDef, ...] = (),
    impls: tuple[TraitImpl, ...] = (),
    bindings: tuple[BindingDef, ...] = (),
) -> ModuleDef:
    return ModuleDef(module_id, imports, decls, traits, impls, bindings)


def _binding(name: str, expr: Expr) -> BindingDef:
    return BindingDef(name, expr)


def _lit(kind: str = "Int") -> Lit:
    return Lit(kind)


def _var(name: str) -> Var:
    return Var(name)


def _lam(param: str, body: Expr) -> Lam:
    return Lam(param, body)


def _app(func: Expr, arg: Expr) -> App:
    return App(func, arg)


def _record(*fields: tuple[str, Expr]) -> Record:
    return Record(tuple((name, value) for name, value in fields))


def _access(target: Expr, name: str) -> FieldAccess:
    return FieldAccess(target, name)


def _call(trait: str, method: str, receiver: Expr, *args: Expr) -> TraitMethodCall:
    return TraitMethodCall(trait, method, receiver, tuple(args))


def _eq_trait() -> TraitDef:
    return TraitDef(
        "Eq",
        "T",
        methods=(MethodSig("eq", (TVar("T"),), TCon("Bool")),),
    )


def _eq_impl(head: TypeTerm) -> TraitImpl:
    return TraitImpl("Eq", head)


def _ord_trait() -> TraitDef:
    return TraitDef(
        "Ord",
        "T",
        supertraits=("Eq",),
        methods=(MethodSig("cmp", (TVar("T"),), TCon("Bool")),),
    )


class TypeLinkerImplTest(LifecycleTestCase):
    """Contract tests for the type linker service."""

    target = type_link_old_impl.TypeLinkerImpl

    # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate] [slug:edge.type_link_old_impl.register_reject_no_state]
    def test_register_duplicate_preserves_state(self) -> None:
        """Verify duplicate registration fails without disturbing the existing module."""
        module = _module("m", bindings=(_binding("x", _lit()),))
        self.sut.register_module(module)
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(_module("m"))
        self.assertEqual(self.sut.get_module("m"), module)
        self.assertEqual(self.sut.recheck_count("m"), 0)
        self.assertFalse(self.sut.is_module_checked("m"))

    # [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_cycle]
    def test_register_self_import_is_cycle(self) -> None:
        """Verify a self import is reported as a dependency cycle."""
        with self.assertRaises(ModuleDependencyCycleError) as raised:
            self.sut.register_module(_module("m", imports=("m",)))
        self.assertEqual(raised.exception.cycle, ("m",))
        self.assertEqual(tuple(self.sut.module_ids()), ())

    # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_missing_import]
    def test_register_missing_import_records_nothing(self) -> None:
        """Verify registration fails when only the last of several imports is absent."""
        existing = _module("existing", bindings=(_binding("x", _lit()),))
        self.sut.register_module(existing)
        self.sut.check_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.register_module(_module("m", imports=("existing", "dep")))
        self.assertEqual(tuple(self.sut.module_ids()), ("existing",))
        self.assertEqual(self.sut.get_module("existing"), existing)
        self.assertTrue(self.sut.is_module_checked("existing"))
        self.assertEqual(self.sut.recheck_count("existing"), 1)

    # [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_empty_imports_root] [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_zero_recheck]
    def test_register_root_module(self) -> None:
        """Verify a root registration is unchecked with zero re-check count."""
        self.sut.register_module(_module("root"))
        self.assertEqual(tuple(self.sut.module_ids()), ("root",))
        self.assertFalse(self.sut.is_module_checked("root"))
        self.assertEqual(self.sut.recheck_count("root"), 0)

    # [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_isolated_state]
    def test_register_preserves_certified_modules(self) -> None:
        """Verify registering a new module leaves certified modules untouched."""
        existing = _module("existing", bindings=(_binding("x", _lit()),))
        self.sut.register_module(existing)
        self.sut.check_workspace()
        self.sut.register_module(_module("fresh"))
        self.assertEqual(self.sut.get_module("existing"), existing)
        self.assertTrue(self.sut.is_module_checked("existing"))
        self.assertEqual(self.sut.recheck_count("existing"), 1)
        self.assertFalse(self.sut.is_module_checked("fresh"))
        self.assertEqual(self.sut.recheck_count("fresh"), 0)

    # [slug:edge.type_link_old_impl.total_bindings_zero]
    def test_census_modules_contribute_zero_bindings(self) -> None:
        """Verify zero-binding census modules report zero and still drive digests."""
        census = _module("census", decls=("Extra",), traits=(_eq_trait(),))
        self.sut.register_module(census)
        self.sut.register_module(_module("root"))
        self.sut.register_module(_module("dependent", imports=("census",)))
        report = self.sut.check_workspace()
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(report.checked_modules, ("census", "dependent", "root"))
        self.sut.update_module(
            _module("census", decls=("Replacement",), traits=(_eq_trait(),))
        )
        changed = self.sut.check_workspace()
        self.assertIn("dependent", changed.checked_modules)
        self.assertEqual(changed.total_bindings, 0)

    # [slug:edge.type_link_old.register_duplicate_import_entries]
    def test_register_duplicate_import_entries(self) -> None:
        """Verify repeated import entries are tolerated when the module is registered."""
        self.sut.register_module(_module("dep"))
        self.sut.register_module(_module("m", imports=("dep", "dep")))
        self.assertEqual(self.sut.get_module("m").imports, ("dep", "dep"))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_no_register]
    def test_update_unknown_module(self) -> None:
        """Verify updating an unregistered module raises unknown module."""
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(_module("ghost"))
        self.assertEqual(tuple(self.sut.module_ids()), ())

    # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_self_cycle_rollback]
    def test_update_self_cycle_rolls_back(self) -> None:
        """Verify an update introducing a self import preserves the prior module."""
        original = _module("m")
        self.sut.register_module(original)
        self.sut.check_workspace()
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(_module("m", imports=("m",)))
        self.assertEqual(self.sut.get_module("m"), original)
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_multihop_cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.update_staged_validation]
    def test_update_multihop_cycle_rolls_back(self) -> None:
        """Verify a staged multi-hop cycle never becomes visible."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(_module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a").imports, ())
        self.assertEqual(tuple(self.sut.module_ids()), ("a", "b"))

    # [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import_rollback]
    def test_update_missing_import_rolls_back(self) -> None:
        """Verify an update with an unregistered import preserves the prior definition."""
        original = _module("m")
        self.sut.register_module(original)
        with self.assertRaises(MissingImportError):
            self.sut.update_module(_module("m", imports=("missing",)))
        self.assertEqual(self.sut.get_module("m"), original)

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_dependents] [slug:edge.type_link_old_impl.update_defer_counts] [slug:type_link_old_impl.update.preserve_on_error]
    def test_update_marks_transitive_dependents_unchecked(self) -> None:
        """Verify a valid update invalidates every transitive reverse dependent."""
        self.sut.register_module(_module("c"))
        self.sut.register_module(_module("b", imports=("c",)))
        self.sut.register_module(_module("a", imports=("b",)))
        self.sut.register_module(_module("d", imports=("b",)))
        self.sut.check_workspace()
        updated = _module("c", bindings=(_binding("v", _lit()),))
        self.sut.update_module(updated)
        self.assertEqual(self.sut.get_module("c"), updated)
        self.assertFalse(self.sut.is_module_checked("c"))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("d"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_identical_redefinition]
    def test_update_identical_definition_defers_cutoff(self) -> None:
        """Verify an identical redefinition still replaces and defers cutoff to checking."""
        module = _module("m", bindings=(_binding("x", _lit()),))
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.sut.update_module(_module("m", bindings=(_binding("x", _lit()),)))
        self.assertFalse(self.sut.is_module_checked("m"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("m",))

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old_impl.update_error_preserves_dependents]
    def test_update_error_preserves_dependent_checked_state(self) -> None:
        """Verify a rejected update leaves dependents certified."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("top", imports=("base",)))
        self.sut.check_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.update_module(_module("base", imports=("nowhere",)))
        self.assertTrue(self.sut.is_module_checked("top"))

    # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown]
    def test_remove_unknown_module(self) -> None:
        """Verify removing an unregistered module raises unknown module."""
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("ghost")

    # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported]
    def test_remove_imported_module(self) -> None:
        """Verify removing a still-imported module raises a missing import error."""
        self.sut.register_module(_module("dep"))
        self.sut.register_module(_module("top", imports=("dep",)))
        with self.assertRaises(MissingImportError):
            self.sut.remove_module("dep")
        self.assertEqual(tuple(self.sut.module_ids()), ("dep", "top"))

    # [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_leaf_then_reregister] [slug:edge.type_link_old_impl.remove_purges_state]
    def test_remove_leaf_then_reregister(self) -> None:
        """Verify removing a leaf purges its state and allows a fresh registration."""
        self.sut.register_module(_module("leaf", bindings=(_binding("x", _lit()),)))
        self.sut.check_workspace()
        self.sut.remove_module("leaf")
        self.assertFalse(self.sut.is_module_checked("leaf"))
        self.assertEqual(self.sut.recheck_count("leaf"), 0)
        self.sut.register_module(_module("leaf"))
        self.assertFalse(self.sut.is_module_checked("leaf"))
        self.assertEqual(self.sut.recheck_count("leaf"), 0)

    # [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_module_with_imports] [slug:edge.type_link_old_impl.module_ids_after_removal]
    def test_remove_module_with_imports(self) -> None:
        """Verify a module that imports others can be removed and the workspace empties."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("top", imports=("base",)))
        self.sut.remove_module("top")
        self.assertEqual(tuple(self.sut.module_ids()), ("base",))
        self.sut.remove_module("base")
        self.assertEqual(tuple(self.sut.module_ids()), ())
        self.assertEqual(tuple(self.sut.module_ids()), ())

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty_cutoff]
    def test_batch_empty_cutoff(self) -> None:
        """Verify an empty batch skips every certified module."""
        self.sut.register_module(_module("a", bindings=(_binding("x", _lit()),)))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a", "b"))
        self.assertEqual(report.total_bindings, 1)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_remove_then_upsert_same_id] [slug:edge.type_link_old_impl.batch_remove_upsert_reset]
    def test_batch_remove_then_upsert_same_id(self) -> None:
        """Verify removal plus upsert of one identifier is a fresh registration."""
        self.sut.register_module(_module("m", bindings=(_binding("x", _lit()),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (_module("m", bindings=(_binding("x", _lit()),)),), ("m",)
        )
        self.assertEqual(report.checked_modules, ("m",))
        self.assertEqual(self.sut.recheck_count("m"), 1)
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_error]
    def test_batch_removal_error(self) -> None:
        """Verify batch removals of unknown or imported modules fail wholesale."""
        self.sut.register_module(_module("dep"))
        self.sut.register_module(_module("top", imports=("dep",)))
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch((), ("ghost",))
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((), ("dep",))
        self.assertEqual(tuple(self.sut.module_ids()), ("dep", "top"))

    # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle]
    def test_batch_cycle(self) -> None:
        """Verify a batch producing a cycle commits nothing."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b"))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (_module("a", imports=("b",)), _module("b", imports=("a",)))
            )
        self.assertEqual(self.sut.get_module("a").imports, ())
        self.assertEqual(self.sut.get_module("b").imports, ())

    # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import]
    def test_batch_missing_import(self) -> None:
        """Verify batch upsert imports and orphaned imports are validated."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("top", imports=("base",)))
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((_module("new", imports=("absent",)),))
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((), ("base",))
        self.assertEqual(tuple(self.sut.module_ids()), ("base", "top"))

    # [slug:type_link_old.batch.coherence_error] [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_full_rollback] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_no_partial_commit]
    def test_batch_failure_rolls_back(self) -> None:
        """Verify a failing batch leaves definitions and counters unchanged."""
        module = _module("a", bindings=(_binding("x", _lit()),))
        self.sut.register_module(module)
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                (_module("b"), _module("a", bindings=(_binding("bad", _var("missing")),)))
            )
        self.assertEqual(self.sut.get_module("a"), module)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertNotIn("b", tuple(self.sut.module_ids()))

    # [slug:edge.type_link_old.batch_partial_failure_atomicity] [slug:edge.type_link_old_impl.batch_late_failure_rollback]
    def test_batch_late_failure_rolls_back_earlier_upserts(self) -> None:
        """Verify a late coherence failure discards earlier staged upserts."""
        original = _module("a")
        self.sut.register_module(original)
        self.sut.check_workspace()
        bad_impl = TraitDef(
            "Bad",
            "T",
            supertraits=("Bad",),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch(
                (
                    _module("new", bindings=(_binding("x", _lit()),)),
                    _module("late", traits=(bad_impl,)),
                )
            )
        self.assertNotIn("new", tuple(self.sut.module_ids()))
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_report_after_commit]
    def test_batch_report_reflects_commit(self) -> None:
        """Verify a successful batch reports post-commit checked and skipped modules."""
        self.sut.register_module(_module("a", bindings=(_binding("x", _lit()),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (_module("b", imports=("a",), bindings=(_binding("y", _lit()),)),)
        )
        self.assertEqual(report.checked_modules, ("b",))
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 2)
        self.assertTrue(self.sut.is_module_checked("b"))

    # [slug:edge.type_link_old_impl.batch_removal_only_failure]
    def test_batch_removal_only_still_checks_pending(self) -> None:
        """Verify a removal-only batch checks pending modules and can fail."""
        self.sut.register_module(_module("bad", bindings=(_binding("x", _var("nope")),)))
        self.sut.register_module(_module("leaf"))
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((), ("leaf",))
        self.assertEqual(tuple(self.sut.module_ids()), ("bad", "leaf"))

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_nothing_pending] [slug:edge.type_link_old_impl.check_idempotent_noop]
    def test_check_nothing_pending(self) -> None:
        """Verify re-checking a certified workspace performs no work."""
        self.sut.register_module(_module("a", bindings=(_binding("x", _lit()),)))
        self.sut.check_workspace()
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 1)
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_alpha_equivalent_cutoff]
    def test_alpha_equivalent_update_skips_dependent(self) -> None:
        """Verify an alpha-equivalent upstream digest skips its dependent."""
        self.sut.register_module(
            _module("up", bindings=(_binding("f", _lam("x", _var("x"))),))
        )
        self.sut.register_module(_module("down", imports=("up",)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module("up", bindings=(_binding("f", _lam("y", _var("y"))),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("up",))
        self.assertEqual(report.skipped_modules, ("down",))

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_trait_change_blocks_cutoff] [slug:edge.type_link_old_impl.check_trait_impl_blocks_cutoff] [slug:edge.type_link_old_impl.check_cutoff_closure_unchanged]
    def test_trait_impl_change_blocks_cutoff(self) -> None:
        """Verify an added trait implementation forces dependent re-checking."""
        self.sut.register_module(_module("up", traits=(_eq_trait(),)))
        self.sut.register_module(_module("down", imports=("up",)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module("up", traits=(_eq_trait(),), impls=(_eq_impl(TCon("Int")),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("up", "down"))

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_trait_change_blocks_cutoff] [slug:edge.type_link_old_impl.check_digest_covers_decls]
    def test_trait_definition_change_blocks_cutoff(self) -> None:
        """Verify a changed trait definition forces dependent re-checking."""
        original = TraitDef(
            "Eq",
            "T",
            methods=(MethodSig("eq", (), TCon("Bool")),),
        )
        self.sut.register_module(_module("up", traits=(original,)))
        self.sut.register_module(_module("down", imports=("up",)))
        self.sut.check_workspace()
        changed = TraitDef(
            "Eq",
            "T",
            supertraits=("Marker",),
            methods=(
                MethodSig("eq", (), TCon("Bool")),
                MethodSig("ne", (), TCon("Bool")),
            ),
        )
        self.sut.update_module(_module("up", traits=(changed,)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("up", "down"))

    # [slug:edge.type_link_old_impl.check_digest_covers_decls]
    def test_digest_covers_type_declarations(self) -> None:
        """Verify a type declaration change invalidates dependents."""
        self.sut.register_module(_module("up"))
        self.sut.register_module(_module("down", imports=("up",)))
        self.sut.check_workspace()
        self.sut.update_module(_module("up", decls=("Extra",)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("up", "down"))

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_dependency_first_order] [slug:edge.type_link_old_impl.check_chain_single_pass]
    def test_check_dependency_first_chain(self) -> None:
        """Verify a chain is re-checked once in dependency-first order."""
        self.sut.register_module(_module("c", bindings=(_binding("x", _lit()),)))
        self.sut.register_module(
            _module("b", imports=("c",), bindings=(_binding("y", _var("c.x")),))
        )
        self.sut.register_module(
            _module("a", imports=("b",), bindings=(_binding("z", _var("b.y")),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("c", "b", "a"))
        self.sut.update_module(_module("c", bindings=(_binding("x", _lit("Bool")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("c", "b", "a"))
        self.assertEqual(self.sut.recheck_count("a"), 2)

    # [slug:edge.type_link_old_impl.check_diamond_single_visit]
    def test_check_diamond_single_visit(self) -> None:
        """Verify diamond dependents are checked once after both branches."""
        self.sut.register_module(_module("a"))
        self.sut.register_module(_module("b", imports=("a",)))
        self.sut.register_module(_module("c", imports=("a",)))
        self.sut.register_module(_module("d", imports=("b", "c")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c", "d"))

    # [slug:edge.type_link_old_impl.recheck_count_per_pass]
    def test_recheck_count_increments_per_pass(self) -> None:
        """Verify re-check counts increment once per actual re-check."""
        self.sut.register_module(_module("m", bindings=(_binding("x", _lit()),)))
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("m"), 1)
        self.sut.update_module(
            _module("m", bindings=(_binding("x", _lit("Bool")),))
        )
        self.sut.update_module(
            _module("m", bindings=(_binding("x", _lit("Unit")),))
        )
        self.assertEqual(self.sut.recheck_count("m"), 1)
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("m"), 2)

    # [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_rollback_snapshots]
    def test_check_failure_preserves_snapshots_and_counts(self) -> None:
        """Verify a failed check preserves certified snapshots and counters."""
        original = _module("m", bindings=(_binding("x", _lit()),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        self.sut.update_module(_module("m", bindings=(_binding("x", _var("ghost")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("m"), 1)
        self.sut.update_module(original)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(self.sut.recheck_count("m"), 1)

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.unify_occurs_check]
    def test_occurs_check_rejects_self_application(self) -> None:
        """Verify unification with occurs check rejects recursive types."""
        module = _module(
            "m",
            bindings=(
                _binding("f", _lam("x", _app(_var("x"), _var("x")))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_unknown_binding_raises_type_error(self) -> None:
        """Verify an unresolved binding reference raises a type error."""
        self.sut.register_module(_module("m", bindings=(_binding("x", _var("ghost")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction]
    def test_value_restriction_rejects_expansive_free_type(self) -> None:
        """Verify an expansive top-level expression retaining free variables fails."""
        trait = TraitDef(
            "Make",
            "T",
            methods=(MethodSig("make", (), TVar("R")),),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(TraitImpl("Make", TCon("Int")),),
            bindings=(_binding("x", _call("Make", "make", _lit())),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_scc_ambiguity]
    def test_ambiguous_trait_constraint(self) -> None:
        """Verify a constraint on a variable absent from the body is ambiguous."""
        trait = TraitDef(
            "Make",
            "T",
            methods=(
                MethodSig("make", (), TVar("R")),
                MethodSig("done", (), TCon("Bool")),
            ),
        )
        inner = _call("Make", "make", _lit())
        module = _module(
            "m",
            traits=(trait,),
            impls=(TraitImpl("Make", TCon("Int")),),
            bindings=(
                _binding("f", _lam("x", _call("Make", "done", inner))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_cyclic_bound_depth]
    def test_cyclic_bound_discharge(self) -> None:
        """Verify recursive concrete constraint discharge detects cycles."""
        traits = (
            TraitDef("A", "T", methods=(MethodSig("go", (), TCon("Bool")),)),
            TraitDef("B", "T"),
        )
        impls = (
            TraitImpl("A", TCon("Int"), bounds=(TraitConstraint("B", TCon("Int")),)),
            TraitImpl("B", TCon("Int"), bounds=(TraitConstraint("A", TCon("Int")),)),
        )
        module = _module(
            "m",
            traits=traits,
            impls=impls,
            bindings=(_binding("x", _call("A", "go", _lit())),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.cyclic_bound_discharge]
    def test_constraint_discharge_exceeds_depth(self) -> None:
        """Verify deeply recursive concrete constraint discharge is bounded."""
        traits = tuple(
            TraitDef(f"T{index}", "X", methods=(MethodSig("go", (), TCon("Bool")),))
            for index in range(36)
        )
        impls = tuple(
            TraitImpl(
                f"T{index}",
                TCon("Int"),
                bounds=(TraitConstraint(f"T{index + 1}", TCon("Int")),),
            )
            for index in range(35)
        ) + (TraitImpl("T35", TCon("Int")),)
        module = _module(
            "m",
            traits=traits,
            impls=impls,
            bindings=(_binding("x", _call("T0", "go", _lit())),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_overlap_supertrait] [slug:type_link_old_impl.inv.coherence]
    def test_orphan_implementation_rejected(self) -> None:
        """Verify an implementation with no local trait or head is rejected."""
        module = _module(
            "m",
            imports=("base",),
            impls=(TraitImpl("Foreign", TCon("Foreign")),),
        )
        self.sut.register_module(_module("base", traits=(_eq_trait(),)))
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_overlapping_implementations_rejected(self) -> None:
        """Verify overlapping implementation heads are rejected."""
        module = _module(
            "m",
            decls=("Int",),
            traits=(_eq_trait(),),
            impls=(_eq_impl(TCon("Int")), _eq_impl(TVar("T"))),
        )
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old_impl.inv_coherence_enforced] [slug:type_link_old.check.coherence_error]
    def test_supertrait_cycle_rejected(self) -> None:
        """Verify illegal supertrait cycles prevent certification."""
        left = TraitDef("Left", "T", supertraits=("Right",))
        right = TraitDef("Right", "T", supertraits=("Left",))
        self.sut.register_module(_module("m", traits=(left, right)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_duplicate_trait_members_rejected(self) -> None:
        """Verify duplicate trait methods and associated types are rejected."""
        duplicate_method = TraitDef(
            "Dup",
            "T",
            methods=(
                MethodSig("m", (), TCon("Int")),
                MethodSig("m", (), TCon("Bool")),
            ),
        )
        self.sut.register_module(_module("m", traits=(duplicate_method,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_duplicate_associated_types_rejected(self) -> None:
        """Verify duplicate associated type declarations are rejected."""
        duplicate_assoc = TraitDef("Dup", "T", assoc_types=("Item", "Item"))
        self.sut.register_module(_module("m", traits=(duplicate_assoc,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_duplicate_impl_assoc_bindings_rejected(self) -> None:
        """Verify duplicate implementation associated bindings are rejected."""
        impl = TraitImpl(
            "Dup",
            TCon("Int"),
            assoc_bindings=(("Item", TCon("Int")), ("Item", TCon("Bool"))),
        )
        self.sut.register_module(_module("m", decls=("Int",), traits=(TraitDef("Dup", "T"),), impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_concrete_supertrait_entailed_by_subsumption(self) -> None:
        """Verify an implementation's own subtrait entails its supertrait."""
        self.sut.register_module(
            _module("m", decls=("Int",), traits=(_eq_trait(), _ord_trait()), impls=(TraitImpl("Ord", TCon("Int")),))
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
    def test_duplicate_record_fields_in_expression(self) -> None:
        """Verify duplicate record fields in an expression raise a type error."""
        module = _module(
            "m",
            bindings=(
                _binding("r", _record(("a", _lit()), ("a", _lit()))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_fields_in_trait_signature(self) -> None:
        """Verify duplicate record fields in a trait signature raise coherence errors."""
        trait = TraitDef(
            "Dup",
            "T",
            methods=(
                MethodSig(
                    "m",
                    (TRecord((("a", TCon("Int")), ("a", TCon("Bool")))),),
                    TCon("Int"),
                ),
            ),
        )
        self.sut.register_module(_module("m", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old_impl.test_accessor_unregistered_defaults]
    def test_accessors_for_unregistered_module(self) -> None:
        """Verify accessors default for an unknown module without raising."""
        self.assertFalse(self.sut.is_module_checked("ghost"))
        self.assertEqual(self.sut.recheck_count("ghost"), 0)

    # [slug:edge.type_link_old_impl.get_module_exact_roundtrip]
    def test_get_module_roundtrip(self) -> None:
        """Verify get_module returns the exact committed definition at every stage."""
        module = _module("m", imports=(), decls=(), traits=(), impls=(), bindings=())
        self.sut.register_module(module)
        self.assertEqual(self.sut.get_module("m"), module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.get_module("m"), module)
        updated = _module("m", decls=("Extra",))
        self.sut.update_module(updated)
        self.assertEqual(self.sut.get_module("m"), updated)
        batch_definition = _module("m", decls=("Extra",), bindings=(_binding("x", _lit()),))
        self.sut.apply_workspace_batch((batch_definition,))
        self.assertEqual(self.sut.get_module("m"), batch_definition)

    # [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_unknown_vs_unchecked]
    def test_query_unknown_module(self) -> None:
        """Verify querying an unregistered module raises unknown module."""
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("ghost", "x")

    # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old_impl.query_before_check]
    def test_query_unchecked_module(self) -> None:
        """Verify querying an unchecked module raises a type error."""
        self.sut.register_module(_module("m", bindings=(_binding("x", _lit()),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("m", "x")

    # [slug:type_link_old.query.missing_or_unchecked]
    def test_query_missing_binding(self) -> None:
        """Verify querying an absent binding raises a type error."""
        self.sut.register_module(_module("m", bindings=(_binding("x", _lit()),)))
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("m", "absent")

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalized]
    def test_query_returns_alpha_normalized_scheme(self) -> None:
        """Verify querying returns a canonical alpha-normalized scheme."""
        module = _module(
            "m",
            bindings=(
                _binding("k", _lam("x", _lam("y", _var("x")))),
                _binding(
                    "r",
                    _lam("x", _record(("b", _var("x")), ("a", _lit()))),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("m", "k")
        self.assertEqual(scheme.quantified, ("t0", "t1"))
        self.assertEqual(scheme.body, TFun(TVar("t0"), TFun(TVar("t1"), TVar("t0"))))
        record_scheme = self.sut.query_binding_type("m", "r")
        self.assertEqual(
            record_scheme.body,
            TFun(
                TVar("t0"),
                TRecord((("a", TCon("Int")), ("b", TVar("t0")))),
            ),
        )

    # [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_visibility_scope]
    def test_resolve_unknown_module(self) -> None:
        """Verify resolution against an unregistered module raises unknown module."""
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("ghost", "Eq", TCon("Int"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_visibility_scope]
    def test_resolve_invisible_trait(self) -> None:
        """Verify resolving an invisible trait raises a coherence error."""
        self.sut.register_module(_module("m"))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("m", "Eq", TCon("Int"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_unique_match_only]
    def test_resolve_requires_unique_match(self) -> None:
        """Verify zero or multiple matching implementations raise coherence errors."""
        self.sut.register_module(
            _module("m", traits=(_eq_trait(),), impls=(_eq_impl(TCon("Int")),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("m", "Eq", TCon("Bool"))
        self.sut.register_module(
            _module("n", traits=(_eq_trait(),), impls=(_eq_impl(TCon("Bool")),))
        )
        self.sut.register_module(_module("viewer", imports=("m", "n")))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("viewer", "Eq", TVar("A"))

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old_impl.resolve_excludes_outside_closure] [slug:edge.type_link_old_impl.resolve_freshened_heads]
    def test_resolve_uses_visible_closure_and_freshens(self) -> None:
        """Verify resolution follows the import closure and freshens generic heads."""
        impl = _eq_impl(TVar("A"))
        self.sut.register_module(_module("base", decls=("Int",), traits=(_eq_trait(),), impls=(impl,)))
        self.sut.register_module(_module("mid", imports=("base",)))
        self.sut.register_module(_module("other", decls=("Int",), traits=(TraitDef("Other", "T"),), impls=(TraitImpl("Other", TCon("Int")),)))
        self.sut.register_module(_module("user", imports=("mid",)))
        resolved = self.sut.resolve_trait_impl("user", "Eq", TCon("Int"))
        self.assertEqual(resolved, impl)
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("other", "Eq", TCon("Int"))

    # [slug:edge.type_link_old.degenerate_type_terms] [slug:type_link_old.check.type_error]
    def test_degenerate_type_terms_settle(self) -> None:
        """Verify zero-argument constructors, empty records, and projections settle."""
        trait = TraitDef(
            "Proj",
            "T",
            assoc_types=("Item",),
            methods=(
                MethodSig("project", (), TProj(TVar("T"), "Proj", "Item")),
                MethodSig("unit", (), TCon("Unit")),
                MethodSig("empty", (), TRecord(())),
            ),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(TraitImpl("Proj", TCon("Int")),),
            bindings=(
                _binding("projected", _call("Proj", "project", _lit())),
                _binding("unit", _call("Proj", "unit", _lit())),
                _binding("empty", _call("Proj", "empty", _lit())),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("m", "projected").body,
            TProj(TCon("Int"), "Proj", "Item"),
        )
        self.assertEqual(self.sut.query_binding_type("m", "unit").body, TCon("Unit"))
        self.assertEqual(self.sut.query_binding_type("m", "empty").body, TRecord(()))

    # [slug:type_link_old.check.ok]
    def test_inference_covers_expression_forms(self) -> None:
        """Verify application, let polymorphism, records, and field access infer types."""
        module = _module(
            "m",
            bindings=(
                _binding("identity", _lam("x", _var("x"))),
                _binding("applied", _app(_var("identity"), _lit())),
                _binding(
                    "poly",
                    Let(
                        "f",
                        _lam("x", _var("x")),
                        _app(_var("f"), _lit()),
                    ),
                ),
                _binding("getter", _lam("r", _access(_var("r"), "a"))),
                _binding("literal", _lit("Bool")),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "applied").body, TCon("Int"))
        self.assertEqual(self.sut.query_binding_type("m", "literal").body, TCon("Bool"))
        getter = self.sut.query_binding_type("m", "getter")
        self.assertIsInstance(getter.body, TFun)

    # [slug:type_link_old.check.type_error]
    def test_field_access_on_non_record_fails(self) -> None:
        """Verify field access on a non-record type raises a type error."""
        self.sut.register_module(
            _module("m", bindings=(_binding("x", _access(_lit(), "a")),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_field_access_missing_field_fails(self) -> None:
        """Verify field access on a record lacking the field raises a type error."""
        self.sut.register_module(
            _module(
                "m",
                bindings=(
                    _binding("x", _access(_record(("b", _lit())), "a")),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_application_of_non_function_fails(self) -> None:
        """Verify applying a non-function raises a type error."""
        self.sut.register_module(
            _module("m", bindings=(_binding("x", _app(_lit(), _lit())),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error] [slug:type_link_old.check.ok]
    def test_trait_method_call_infers_constraints(self) -> None:
        """Verify concrete and generic trait method calls infer and discharge constraints."""
        module = _module(
            "m",
            traits=(_eq_trait(),),
            impls=(_eq_impl(TCon("Int")),),
            bindings=(
                _binding(
                    "generic",
                    _lam("x", _call("Eq", "eq", _var("x"), _var("x"))),
                ),
                _binding("concrete", _call("Eq", "eq", _lit(), _lit())),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        generic = self.sut.query_binding_type("m", "generic")
        self.assertEqual(len(generic.constraints), 1)
        self.assertEqual(generic.constraints[0].trait_name, "Eq")
        self.assertEqual(self.sut.query_binding_type("m", "concrete").body, TCon("Bool"))

    # [slug:type_link_old.check.type_error]
    def test_unknown_trait_method_fails(self) -> None:
        """Verify an unknown trait method raises a coherence error."""
        module = _module(
            "m",
            traits=(_eq_trait(),),
            impls=(_eq_impl(TCon("Int")),),
            bindings=(_binding("x", _call("Eq", "missing", _lit())),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_trait_method_arity_mismatch_fails(self) -> None:
        """Verify a trait method arity mismatch raises a type error."""
        module = _module(
            "m",
            traits=(_eq_trait(),),
            impls=(_eq_impl(TCon("Int")),),
            bindings=(_binding("x", _call("Eq", "eq", _lit())),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_missing_imported_module_reference_fails(self) -> None:
        """Verify referencing a binding through a non-imported module fails."""
        self.sut.register_module(_module("base", bindings=(_binding("x", _lit()),)))
        self.sut.register_module(
            _module("m", bindings=(_binding("y", _var("base.x")),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_imported_binding_resolution(self) -> None:
        """Verify imported bindings resolve by module-qualified and bare names."""
        self.sut.register_module(
            _module("base", bindings=(_binding("x", _lit()),))
        )
        self.sut.register_module(
            _module(
                "m",
                imports=("base",),
                bindings=(
                    _binding("qualified", _var("base.x")),
                    _binding("bare", _var("x")),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "qualified").body, TCon("Int"))
        self.assertEqual(self.sut.query_binding_type("m", "bare").body, TCon("Int"))

    # [slug:type_link_old.check.type_error]
    def test_missing_imported_binding_fails(self) -> None:
        """Verify a qualified reference to an absent imported binding fails."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(
            _module(
                "m",
                imports=("base",),
                bindings=(_binding("y", _var("base.x")),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_mutually_recursive_scc(self) -> None:
        """Verify mutually recursive bindings share monomorphic inference."""
        module = _module(
            "m",
            bindings=(
                _binding("odd", _lam("n", _app(_var("even"), _var("n")))),
                _binding("even", _lam("n", _app(_var("odd"), _var("n")))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.ok]
    def test_let_shadowing_and_local_scopes(self) -> None:
        """Verify local let and lambda binders shadow module bindings."""
        module = _module(
            "m",
            bindings=(
                _binding("x", _lit("Bool")),
                _binding(
                    "user",
                    _app(
                        _lam("x", _var("x")),
                        Let("x", _lit(), _var("x")),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "user").body, TCon("Int"))


    def test_error_string_delegates_to_message(self) -> None:
        """Verify contract errors render their diagnostic message."""
        error = TypeLinkError("boom")
        self.assertEqual(str(error), "boom")

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.unify_occurs_check]
    def test_occurs_through_type_constructor(self) -> None:
        """Verify occurs check traverses type constructor arguments."""
        trait = TraitDef(
            "Box",
            "T",
            methods=(MethodSig("box", (TCon("Box", (TVar("T"),)),), TCon("Bool")),),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(TraitImpl("Box", TCon("Int")),),
            bindings=(
                _binding(
                    "f",
                    _lam("x", _call("Box", "box", _var("x"), _var("x"))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.unify_occurs_check]
    def test_occurs_through_record(self) -> None:
        """Verify occurs check traverses record field types."""
        trait = TraitDef(
            "Rec",
            "T",
            methods=(
                MethodSig("rec", (TRecord((("a", TVar("T")),)),), TCon("Bool")),
            ),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(TraitImpl("Rec", TCon("Int")),),
            bindings=(
                _binding("f", _lam("x", _call("Rec", "rec", _var("x"), _var("x")))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.unify_occurs_check]
    def test_occurs_through_projection(self) -> None:
        """Verify occurs check traverses projection targets."""
        trait = TraitDef(
            "Proj",
            "T",
            assoc_types=("Item",),
            methods=(
                MethodSig(
                    "project",
                    (TProj(TVar("T"), "Proj", "Item"),),
                    TCon("Bool"),
                ),
            ),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(TraitImpl("Proj", TCon("Int")),),
            bindings=(
                _binding(
                    "f",
                    _lam("x", _call("Proj", "project", _var("x"), _var("x"))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.unify_occurs_check]
    def test_occurs_through_right_hand_function(self) -> None:
        """Verify occurs check rejects a concrete function containing its target variable."""
        trait = TraitDef(
            "Fn",
            "T",
            methods=(
                MethodSig("fn", (TFun(TVar("T"), TVar("T")),), TCon("Bool")),
            ),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(TraitImpl("Fn", TCon("Int")),),
            bindings=(
                _binding("f", _lam("x", _call("Fn", "fn", _var("x"), _var("x")))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.degenerate_type_terms]
    def test_type_constructor_arguments_unify(self) -> None:
        """Verify parameterized constructors unify argument-wise and normalize."""
        trait = TraitDef(
            "Box",
            "T",
            methods=(
                MethodSig("make", (), TCon("Box", (TVar("T"),))),
                MethodSig("take", (TCon("Box", (TVar("T"),)),), TCon("Bool")),
            ),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(TraitImpl("Box", TCon("Int")),),
            bindings=(
                _binding("boxed", _lam("x", _call("Box", "make", _var("x")))),
                _binding(
                    "taken",
                    _lam(
                        "x",
                        _call(
                            "Box",
                            "take",
                            _var("x"),
                            _call("Box", "make", _var("x")),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("m", "boxed").body,
            TFun(TVar("t0"), TCon("Box", (TVar("t0"),))),
        )

    # [slug:type_link_old.check.ok] [slug:type_link_old.check.type_error]
    def test_record_unification_and_mismatch(self) -> None:
        """Verify record terms unify field-wise and reject differing field sets."""
        trait = TraitDef(
            "Rec",
            "T",
            methods=(
                MethodSig("take", (TRecord((("a", TVar("T")),)),), TCon("Bool")),
            ),
        )
        good = _module(
            "good",
            traits=(trait,),
            impls=(TraitImpl("Rec", TCon("Int")),),
            bindings=(
                _binding(
                    "f",
                    _lam(
                        "x",
                        _call("Rec", "take", _var("x"), _record(("a", _var("x")))),
                    ),
                ),
            ),
        )
        self.sut.register_module(good)
        self.sut.check_workspace()
        bad = _module(
            "bad",
            traits=(trait,),
            impls=(TraitImpl("Rec", TCon("Int")),),
            bindings=(
                _binding(
                    "g",
                    _lam(
                        "x",
                        _call("Rec", "take", _var("x"), _record(("b", _var("x")))),
                    ),
                ),
            ),
        )
        self.sut.register_module(bad)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok] [slug:type_link_old.check.type_error] [slug:edge.type_link_old.degenerate_type_terms]
    def test_projection_unification_and_mismatch(self) -> None:
        """Verify projection terms unify structurally and reject differing names."""
        trait = TraitDef(
            "Proj",
            "T",
            assoc_types=("Item", "Other"),
            methods=(
                MethodSig("item", (), TProj(TVar("T"), "Proj", "Item")),
                MethodSig(
                    "take",
                    (TProj(TVar("T"), "Proj", "Item"),),
                    TCon("Bool"),
                ),
                MethodSig(
                    "take_other",
                    (TProj(TVar("T"), "Proj", "Other"),),
                    TCon("Bool"),
                ),
            ),
        )
        good = _module(
            "good",
            traits=(trait,),
            impls=(TraitImpl("Proj", TCon("Int")),),
            bindings=(
                _binding(
                    "f",
                    _lam(
                        "x",
                        _call(
                            "Proj",
                            "take",
                            _var("x"),
                            _call("Proj", "item", _var("x")),
                        ),
                    ),
                ),
                _binding("just", _lam("x", _call("Proj", "item", _var("x")))),
            ),
        )
        self.sut.register_module(good)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("good", "just").body,
            TFun(TVar("t0"), TProj(TVar("t0"), "Proj", "Item")),
        )
        bad = _module(
            "bad",
            traits=(trait,),
            impls=(TraitImpl("Proj", TCon("Int")),),
            bindings=(
                _binding(
                    "g",
                    _lam(
                        "x",
                        _call(
                            "Proj",
                            "take_other",
                            _var("x"),
                            _call("Proj", "item", _var("x")),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(bad)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_non_overlapping_impls_discharge(self) -> None:
        """Verify non-overlapping implementations coexist and discharge concretely."""
        module = _module(
            "m",
            traits=(_eq_trait(),),
            impls=(_eq_impl(TCon("Int")), _eq_impl(TCon("Bool"))),
            bindings=(_binding("x", _call("Eq", "eq", _lit(), _lit())),),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "x").body, TCon("Bool"))

    # [slug:type_link_old.check.type_error]
    def test_discharge_without_impl_fails(self) -> None:
        """Verify concrete constraint discharge requires a visible implementation."""
        module = _module(
            "m",
            traits=(_eq_trait(),),
            bindings=(_binding("x", _call("Eq", "eq", _lit(), _lit())),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_records_across_trait_and_impl_forms(self) -> None:
        """Verify duplicate records are rejected in signatures, heads, bounds, and bindings."""
        duplicate = TRecord((("a", TCon("Int")), ("a", TCon("Bool"))))
        function_signature = TraitDef(
            "FnDup",
            "T",
            methods=(MethodSig("m", (TFun(duplicate, TVar("T")),), TCon("Bool")),),
        )
        self.sut.register_module(_module("one", traits=(function_signature,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("one")
        head_duplicate = _module(
            "two",
            traits=(TraitDef("Dup", "T"),),
            impls=(TraitImpl("Dup", duplicate),),
        )
        self.sut.register_module(head_duplicate)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("two")
        bound_duplicate = _module(
            "three",
            traits=(TraitDef("Dup", "T"),),
            impls=(
                TraitImpl(
                    "Dup",
                    TCon("Int"),
                    bounds=(TraitConstraint("Dup", duplicate),),
                ),
            ),
        )
        self.sut.register_module(bound_duplicate)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("three")
        assoc_duplicate = _module(
            "four",
            traits=(TraitDef("Dup", "T", assoc_types=("Item",)),),
            impls=(
                TraitImpl("Dup", TCon("Int"), assoc_bindings=(("Item", duplicate),)),
            ),
        )
        self.sut.register_module(assoc_duplicate)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_supertrait_diamond_entailment(self) -> None:
        """Verify diamond supertrait hierarchies certify with concrete entailment."""
        traits = (
            TraitDef("Root", "T"),
            TraitDef("Left", "T", supertraits=("Root",)),
            TraitDef("Right", "T", supertraits=("Root",)),
            TraitDef("Top", "T", supertraits=("Left", "Right", "Right")),
        )
        impls = (
            TraitImpl("Top", TCon("Int")),
            TraitImpl("Left", TCon("Int")),
            TraitImpl("Right", TCon("Int")),
            TraitImpl("Root", TCon("Int")),
        )
        self.sut.register_module(
            _module("m", decls=("Int",), traits=traits, impls=impls)
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_bounded_supertrait_entailment(self) -> None:
        """Verify a subtrait bound entails a supertrait obligation."""
        traits = (_eq_trait(), _ord_trait())
        impl = TraitImpl(
            "Ord",
            TVar("A"),
            bounds=(TraitConstraint("Ord", TVar("A")),),
        )
        self.sut.register_module(
            _module("m", traits=traits, impls=(impl,))
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_bounded_entailment_skips_nonmatching_bounds(self) -> None:
        """Verify non-subsuming variable bounds are skipped during entailment."""
        traits = (_eq_trait(), _ord_trait(), TraitDef("Other", "T"))
        impl = TraitImpl(
            "Ord",
            TVar("A"),
            bounds=(
                TraitConstraint("Eq", TVar("Z")),
                TraitConstraint("Other", TVar("A")),
                TraitConstraint("Ord", TVar("A")),
            ),
        )
        self.sut.register_module(_module("m", traits=traits, impls=(impl,)))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_bounded_variable_head_without_entailment_fails(self) -> None:
        """Verify a variable head whose bounds cannot entail a supertrait is rejected."""
        impl = TraitImpl("Ord", TVar("A"))
        self.sut.register_module(
            _module("m", traits=(_eq_trait(), _ord_trait()), impls=(impl,))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_concrete_supertrait_entailed_by_visible_impl(self) -> None:
        """Verify concrete supertraits are entailed by visible implementation heads."""
        traits = (_eq_trait(), _ord_trait())
        impls = (
            TraitImpl("Ord", TCon("Int")),
            _eq_impl(TCon("Bool")),
            _eq_impl(TCon("Int")),
        )
        self.sut.register_module(
            _module("m", decls=("Int",), traits=traits, impls=impls)
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.ok]
    def test_constraint_subsumption_and_local_forms(self) -> None:
        """Verify supertrait-subsumed constraints drop and local forms infer."""
        traits = (_eq_trait(), _ord_trait())
        module = _module(
            "m",
            traits=traits,
            bindings=(
                _binding("identity", _lam("x", _var("x"))),
                _binding("r", _record(("a", _lit()))),
                _binding("v", _record(("a", _app(_var("identity"), _lit())))),
                _binding("r2", _access(_var("r"), "a")),
                _binding(
                    "lv",
                    Let("y", _app(_var("identity"), _lit()), _var("y")),
                ),
                _binding(
                    "twice",
                    _lam(
                        "x",
                        _record(
                            ("p", _var("identity")),
                            ("q", _var("identity")),
                        ),
                    ),
                ),
                _binding(
                    "sub",
                    _lam(
                        "x",
                        _record(
                            ("a", _call("Eq", "eq", _var("x"), _var("x"))),
                            ("b", _call("Ord", "cmp", _var("x"), _var("x"))),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "r2").body, TCon("Int"))
        self.assertEqual(self.sut.query_binding_type("m", "lv").body, TCon("Int"))
        sub = self.sut.query_binding_type("m", "sub")
        self.assertEqual(len(sub.constraints), 1)
        self.assertEqual(sub.constraints[0].trait_name, "Ord")

    # [slug:type_link_old.check.ok]
    def test_bare_binding_searches_imports_in_order(self) -> None:
        """Verify bare binding lookup continues past imports lacking the name."""
        self.sut.register_module(_module("first"))
        self.sut.register_module(
            _module("second", bindings=(_binding("x", _lit()),))
        )
        self.sut.register_module(
            _module("user", imports=("first", "second"), bindings=(_binding("y", _var("x")),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("user", "y").body, TCon("Int"))

    # [slug:type_link_old.resolve.ok]
    def test_resolve_skips_other_trait_impls(self) -> None:
        """Verify resolution ignores implementations of unrelated traits."""
        module = _module(
            "m",
            decls=("Int",),
            traits=(_eq_trait(), TraitDef("Other", "T")),
            impls=(_eq_impl(TCon("Int")), TraitImpl("Other", TCon("Int"))),
        )
        self.sut.register_module(module)
        resolved = self.sut.resolve_trait_impl("m", "Eq", TCon("Int"))
        self.assertEqual(resolved, _eq_impl(TCon("Int")))


    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.degenerate_type_terms]
    def test_projection_reduction_through_assoc_bindings(self) -> None:
        """Verify associated-type projections reduce through visible impl bindings."""
        item = TProj(TVar("S"), "Shape", "Item")
        trait = TraitDef(
            "Shape",
            "S",
            assoc_types=("Item", "Repr", "Loop", "MissingAssoc"),
            methods=(
                MethodSig("item", (), item),
                MethodSig("repr", (), TProj(TVar("S"), "Shape", "Repr")),
                MethodSig(
                    "pair",
                    (),
                    TRecord((("left", item), ("right", TCon("Int")))),
                ),
                MethodSig("wrap", (), TCon("Wrap", (item,))),
                MethodSig("fn", (), TFun(item, TCon("Bool"))),
                MethodSig("absent", (), TProj(TVar("S"), "Absent", "Item")),
                MethodSig(
                    "other",
                    (),
                    TProj(TVar("S"), "Shape", "MissingAssoc"),
                ),
                MethodSig("loop", (), TProj(TVar("S"), "Shape", "Loop")),
            ),
        )
        impl = TraitImpl(
            "Shape",
            TCon("Box"),
            assoc_bindings=(
                ("Item", TCon("Int")),
                ("Repr", TCon("Bool")),
                ("Loop", TProj(TCon("Box"), "Shape", "Loop")),
            ),
        )
        dispatch = TraitDef(
            "Dispatch",
            "D",
            methods=(
                MethodSig("item2", (), TProj(TVar("D"), "Shape", "Item")),
            ),
        )
        module = _module(
            "m",
            traits=(trait, dispatch),
            impls=(impl, TraitImpl("Dispatch", TCon("Other"))),
            bindings=(
                _binding("item", _call("Shape", "item", _lit("Box"))),
                _binding("repr", _call("Shape", "repr", _lit("Box"))),
                _binding("pair", _call("Shape", "pair", _lit("Box"))),
                _binding("wrapped", _call("Shape", "wrap", _lit("Box"))),
                _binding("fn", _call("Shape", "fn", _lit("Box"))),
                _binding("absent", _call("Shape", "absent", _lit("Box"))),
                _binding("other", _call("Shape", "other", _lit("Box"))),
                _binding("loop", _call("Shape", "loop", _lit("Box"))),
                _binding("unmatched", _call("Dispatch", "item2", _lit("Other"))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "item").body, TCon("Int"))
        self.assertEqual(self.sut.query_binding_type("m", "repr").body, TCon("Bool"))
        self.assertEqual(
            self.sut.query_binding_type("m", "pair").body,
            TRecord((("left", TCon("Int")), ("right", TCon("Int")))),
        )
        self.assertEqual(
            self.sut.query_binding_type("m", "wrapped").body,
            TCon("Wrap", (TCon("Int"),)),
        )
        self.assertEqual(
            self.sut.query_binding_type("m", "fn").body,
            TFun(TCon("Int"), TCon("Bool")),
        )
        self.assertEqual(
            self.sut.query_binding_type("m", "absent").body,
            TProj(TCon("Box"), "Absent", "Item"),
        )
        self.assertEqual(
            self.sut.query_binding_type("m", "other").body,
            TProj(TCon("Box"), "Shape", "MissingAssoc"),
        )
        self.assertEqual(
            self.sut.query_binding_type("m", "loop").body,
            TProj(TCon("Box"), "Shape", "Loop"),
        )
        self.assertEqual(
            self.sut.query_binding_type("m", "unmatched").body,
            TProj(TCon("Other"), "Shape", "Item"),
        )

    # [slug:type_link_old.check.ok]
    def test_projection_reduction_substitutes_head_variables(self) -> None:
        """Verify projection reduction substitutes matched variables into assoc bindings."""
        trait = TraitDef(
            "Copy",
            "C",
            assoc_types=("Repr",),
            methods=(MethodSig("repr", (), TProj(TVar("C"), "Copy", "Repr")),),
        )
        impl = TraitImpl(
            "Copy",
            TVar("A"),
            assoc_bindings=(("Repr", TVar("A")),),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(impl,),
            bindings=(_binding("x", _call("Copy", "repr", _lit("Box"))),),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("m", "x").body, TCon("Box"))

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_undeclared_supertrait_rejected(self) -> None:
        """Verify an undeclared supertrait has no visible entailing implementation."""
        trait = TraitDef("Root", "T", supertraits=("Missing",))
        self.sut.register_module(
            _module(
                "m",
                decls=("Int",),
                traits=(trait,),
                impls=(TraitImpl("Root", TCon("Int")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old.check.cyclic_bound_discharge]
    def test_concrete_bound_without_impl_rejected(self) -> None:
        """Verify an implementation bound lacking a visible impl is rejected."""
        traits = (TraitDef("Need", "T"), TraitDef("Other", "T"))
        impl = TraitImpl(
            "Need",
            TCon("Int"),
            bounds=(TraitConstraint("Other", TCon("Int")),),
        )
        self.sut.register_module(
            _module("m", decls=("Int",), traits=traits, impls=(impl,))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_concrete_bound_discharged_by_exact_impl(self) -> None:
        """Verify a supertrait bound is satisfied by an exact visible implementation."""
        traits = (
            TraitDef("Base", "T"),
            TraitDef("Derived", "T", supertraits=("Base",)),
            TraitDef("Need", "T"),
        )
        impls = (
            TraitImpl(
                "Need",
                TCon("Int"),
                bounds=(TraitConstraint("Base", TCon("Int")),),
            ),
            TraitImpl("Base", TCon("Int")),
            TraitImpl("Derived", TCon("Int")),
        )
        self.sut.register_module(
            _module("m", decls=("Int",), traits=traits, impls=impls)
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_concrete_bound_not_discharged_by_subtrait_impl(self) -> None:
        """Verify a bound is not discharged by an implementation of a subtrait alone."""
        traits = (
            TraitDef("Base", "T"),
            TraitDef("Derived", "T", supertraits=("Base",)),
            TraitDef("Need", "T"),
        )
        impls = (
            TraitImpl(
                "Need",
                TCon("Int"),
                bounds=(TraitConstraint("Base", TCon("Int")),),
            ),
            TraitImpl("Derived", TCon("Int")),
        )
        self.sut.register_module(
            _module("m", decls=("Int",), traits=traits, impls=impls)
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_concrete_entailment_skips_nonmatching_candidates(self) -> None:
        """Verify entailment continues past subtrait impls with nonmatching heads."""
        traits = (_eq_trait(), _ord_trait())
        impls = (_eq_impl(TCon("Bool")), TraitImpl("Ord", TCon("Int")))
        self.sut.register_module(
            _module("m", decls=("Int", "Bool"), traits=traits, impls=impls)
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("m"))

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.degenerate_type_terms]
    def test_projection_leaves_free_receiver_unresolved(self) -> None:
        """Verify one-way matching never binds a free projection target to an impl head."""
        projection = TProj(TVar("C"), "Container", "Item")
        trait = TraitDef(
            "Container",
            "C",
            assoc_types=("Item",),
            methods=(
                MethodSig("item", (), projection),
                MethodSig("take", (projection,), TCon("Bool")),
            ),
        )
        impl = TraitImpl(
            "Container",
            TCon("Int"),
            assoc_bindings=(("Item", TCon("Int")),),
        )
        module = _module(
            "m",
            traits=(trait,),
            impls=(impl,),
            bindings=(
                _binding(
                    "projected",
                    _lam("x", _call("Container", "item", _var("x"))),
                ),
                _binding(
                    "forwarded",
                    _lam(
                        "x",
                        _call(
                            "Container",
                            "take",
                            _var("x"),
                            _call("Container", "item", _var("x")),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("m", "projected").body,
            TFun(TVar("t0"), TProj(TVar("t0"), "Container", "Item")),
        )
        self.assertEqual(
            self.sut.query_binding_type("m", "forwarded").body,
            TFun(TVar("t0"), TCon("Bool")),
        )

    # [slug:type_link_old.check.ok] [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_subtrait_impl_not_double_counted_in_discharge(self) -> None:
        """Verify parent-trait discharge matches only the exact trait implementation."""
        base_trait = TraitDef(
            "Base",
            "T",
            assoc_types=("Out",),
            methods=(MethodSig("base", (), TProj(TVar("T"), "Base", "Out")),),
        )
        derived_trait = TraitDef(
            "Derived",
            "T",
            supertraits=("Base",),
            assoc_types=("Out",),
            methods=(MethodSig("derived", (), TProj(TVar("T"), "Derived", "Out")),),
        )
        impls = (
            TraitImpl("Base", TCon("Item"), assoc_bindings=(("Out", TCon("Int")),)),
            TraitImpl("Derived", TCon("Item"), assoc_bindings=(("Out", TCon("Bool")),)),
        )
        module = _module(
            "m",
            traits=(base_trait, derived_trait),
            impls=impls,
            bindings=(
                _binding("base_dispatch", _call("Base", "base", _lit("Item"))),
                _binding(
                    "derived_dispatch",
                    _call("Derived", "derived", _lit("Item")),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("m", "base_dispatch").body, TCon("Int")
        )
        self.assertEqual(
            self.sut.query_binding_type("m", "derived_dispatch").body, TCon("Bool")
        )

    # [slug:type_link_old.check.ok] [slug:type_link_old.batch.commit_ok]
    def test_report_includes_all_certified_modules(self) -> None:
        """Verify total bindings covers the full post-commit certified set."""
        self.sut.register_module(_module("a", bindings=(_binding("x", _lit()),)))
        self.sut.register_module(_module("b", bindings=(_binding("y", _lit()),)))
        first = self.sut.check_workspace()
        self.assertEqual(first.total_bindings, 2)
        self.sut.update_module(_module("a", bindings=(_binding("x", _lit("Bool")),)))
        second = self.sut.check_workspace()
        self.assertEqual(second.checked_modules, ("a",))
        self.assertEqual(second.total_bindings, 2)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T06:26:56Z
# LAST_CHANGED: 2026-11-21T06:21:20Z
# CHANGES:
# - [2026-11-21T06:21:20Z] [kind:behavior] [Lines: NEW] Delta: Updated +1 (TypeLinkerImplTest.test_concrete_bound_not_discharged_by_subtrait_impl); ~1 (TypeLinkerImplTest.test_subtrait_impl_not_double_counted_in_discharge)
# COVERAGE_AUDIT: 2026-11-21T06:21:20Z
# CROSS_QA_A_AUDIT: 2026-11-21T06:26:54Z
# CROSS_QA_B_AUDIT: 2026-11-21T06:26:56Z
# QA_AUDIT: 2026-11-21T06:21:20Z
# TEST_REQ_AUDIT: 2026-11-21T06:21:27Z
# --- END AUTOFAB METADATA ---

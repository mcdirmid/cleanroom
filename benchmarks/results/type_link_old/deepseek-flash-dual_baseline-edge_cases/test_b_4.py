"""Unit tests for the incremental Hindley-Milner type checker implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from type_link_old.lib_b.type_link_old import (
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
    ModuleDependencyCycleError,
    ModuleDef,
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
from type_link_old.lib_b import type_link_old_impl


def _module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[TraitDef, ...] = (),
    impls: tuple[TraitImpl, ...] = (),
    bindings: tuple[BindingDef, ...] = (),
) -> ModuleDef:
    """Build a module definition with defaulted collections."""
    return ModuleDef(
        module_id=module_id,
        imports=imports,
        type_decls=type_decls,
        traits=traits,
        impls=impls,
        bindings=bindings,
    )


def _binding(name: str, expression: Expr) -> BindingDef:
    """Build a top-level binding definition."""
    return BindingDef(name, expression)


def _var(name: str) -> Expr:
    """Build a variable reference expression."""
    return Var(name)


def _lit(kind: str) -> Expr:
    """Build a scalar literal expression."""
    return Lit(kind)


def _lam(param: str, body: Expr) -> Expr:
    """Build a lambda abstraction expression."""
    return Lam(param, body)


def _app(func: Expr, arg: Expr) -> Expr:
    """Build a function application expression."""
    return App(func, arg)


def _let(name: str, value: Expr, body: Expr) -> Expr:
    """Build a let-polymorphic local binding expression."""
    return Let(name, value, body)


def _record(fields: tuple[tuple[str, Expr], ...]) -> Expr:
    """Build a record literal expression."""
    return Record(fields)


def _access(target: Expr, field_name: str) -> Expr:
    """Build a record field projection expression."""
    return FieldAccess(target, field_name)


def _call(
    trait_name: str,
    method_name: str,
    receiver: Expr,
    args: tuple[Expr, ...] = (),
) -> Expr:
    """Build a trait method dispatch expression."""
    return TraitMethodCall(trait_name, method_name, receiver, args)


def _tvar(name: str) -> TypeTerm:
    """Build a type variable term."""
    return TVar(name)


def _con(name: str, args: tuple[TypeTerm, ...] = ()) -> TypeTerm:
    """Build a type constructor application term."""
    return TCon(name, args)


def _tfun(param: TypeTerm, ret: TypeTerm) -> TypeTerm:
    """Build a function arrow type term."""
    return TFun(param, ret)


def _trec(fields: tuple[tuple[str, TypeTerm], ...]) -> TypeTerm:
    """Build a closed structural record type term."""
    return TRecord(fields)


def _tproj(target: TypeTerm, trait_name: str, assoc_name: str) -> TypeTerm:
    """Build an associated type projection term."""
    return TProj(target, trait_name, assoc_name)


def _trait(
    name: str,
    type_param: str = "s",
    supertraits: tuple[str, ...] = (),
    methods: tuple[MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
) -> TraitDef:
    """Build a trait definition."""
    return TraitDef(name, type_param, supertraits, methods, assoc_types)


def _method(
    name: str,
    params: tuple[TypeTerm, ...] = (),
    ret: TypeTerm | None = None,
) -> MethodSig:
    """Build a method signature defaulting its return type to the receiver variable."""
    return MethodSig(name, params, ret if ret is not None else TVar("s"))


def _impl(
    trait_name: str,
    head: TypeTerm,
    bounds: tuple[TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, TypeTerm], ...] = (),
) -> TraitImpl:
    """Build a trait implementation."""
    return TraitImpl(trait_name, head, bounds, assoc_bindings)


def _bound(trait_name: str, target: TypeTerm) -> TraitConstraint:
    """Build a trait constraint."""
    return TraitConstraint(trait_name, target)


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit tests for the incremental type linker implementation."""

    target = type_link_old_impl

    def _capture_workspace(
        self,
    ) -> tuple[
        tuple[str, ...],
        dict[str, ModuleDef],
        dict[str, bool],
        dict[str, int],
    ]:
        """Capture public workspace state to verify atomic preservation."""
        module_ids = tuple(self.sut.module_ids())
        return (
            module_ids,
            {module_id: self.sut.get_module(module_id) for module_id in module_ids},
            {
                module_id: self.sut.is_module_checked(module_id)
                for module_id in module_ids
            },
            {
                module_id: self.sut.recheck_count(module_id)
                for module_id in module_ids
            },
        )

    # [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_ok_isolated] [slug:edge.type_link_old.register_empty_module] [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_initial_zero_recheck] [slug:edge.type_link_old.module_ids_empty_workspace]
    def test_register_empty_module_records_unchecked_state(self) -> None:
        """Verify registering an empty module records it unchecked with zero rechecks."""
        self.assertEqual(tuple(self.sut.module_ids()), ())
        module = _module("alpha")
        self.sut.register_module(module)
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha",))
        self.assertEqual(self.sut.get_module("alpha"), module)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate_no_mutation]
    def test_register_duplicate_module_raises(self) -> None:
        """Verify a duplicate registration error preserves the original registration."""
        original = _module("alpha", bindings=(_binding("x", _lit("int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        state = self._capture_workspace()
        scheme = self.sut.query_binding_type("alpha", "x")
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(_module("alpha"))
        self.assertEqual(self._capture_workspace(), state)
        self.assertEqual(self.sut.query_binding_type("alpha", "x"), scheme)

    # [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_import_cycle]
    def test_register_self_import_raises_cycle_error(self) -> None:
        """Verify a self import reports a closed cycle including the module twice."""
        with self.assertRaises(ModuleDependencyCycleError) as context:
            self.sut.register_module(_module("alpha", imports=("alpha",)))
        self.assertEqual(context.exception.cycle, ("alpha", "alpha"))

    # [slug:type_link_old.register.missing_import]
    def test_register_missing_import_raises(self) -> None:
        """Verify registering a module with an unregistered import raises an error."""
        with self.assertRaises(MissingImportError):
            self.sut.register_module(_module("alpha", imports=("ghost",)))

    # [slug:edge.type_link_old.register_duplicate_imports_allowed]
    def test_register_duplicate_imports_allowed(self) -> None:
        """Verify repeated occurrences of a registered import are accepted."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("alpha", imports=("base", "base")))
        self.assertIn("alpha", tuple(self.sut.module_ids()))
        self.assertFalse(self.sut.is_module_checked("alpha"))

    # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_no_implicit_register]
    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module identifier raises an error."""
        self.assertEqual(tuple(self.sut.module_ids()), ())
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(_module("alpha"))

    # [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import_preserves_prior] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_error_no_invalidation]
    def test_update_missing_import_raises(self) -> None:
        """Verify a failed update preserves definitions, snapshots, and checked flags."""
        self.sut.register_module(
            _module("alpha", bindings=(_binding("x", _lit("int")),))
        )
        self.sut.register_module(_module("beta", imports=("alpha",)))
        self.sut.check_workspace()
        state = self._capture_workspace()
        scheme = self.sut.query_binding_type("alpha", "x")
        with self.assertRaises(MissingImportError):
            self.sut.update_module(_module("alpha", imports=("ghost",)))
        self.assertEqual(self._capture_workspace(), state)
        self.assertEqual(self.sut.query_binding_type("alpha", "x"), scheme)
        self.assertTrue(self.sut.is_module_checked("beta"))

    # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_cycle_multihop_rollback] [slug:edge.type_link_old_impl.update_cycle_preserve_checked_state]
    def test_update_cycle_rollback(self) -> None:
        """Verify a rejected cyclic update preserves the prior graph and checked state."""
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(_module("beta", imports=("alpha",)))
        self.sut.check_workspace()
        state = self._capture_workspace()
        with self.assertRaises(ModuleDependencyCycleError) as context:
            self.sut.update_module(_module("alpha", imports=("beta",)))
        self.assertEqual(context.exception.cycle, ("alpha", "beta", "alpha"))
        self.assertEqual(self._capture_workspace(), state)
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertTrue(self.sut.is_module_checked("beta"))

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_diamond_invalidation] [slug:edge.type_link_old_impl.update_invalidates_only_dependents] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.graph_acyclic_after_mutation]
    def test_update_invalidates_transitive_diamond_dependents(self) -> None:
        """Verify an update invalidates every transitive dependent but nothing else."""
        self.sut.register_module(_module("delta"))
        self.sut.register_module(_module("bravo", imports=("delta",)))
        self.sut.register_module(_module("charlie", imports=("delta",)))
        self.sut.register_module(_module("alpha", imports=("bravo", "charlie")))
        self.sut.register_module(_module("echo"))
        self.sut.check_workspace()
        for module_id in ("alpha", "bravo", "charlie", "delta", "echo"):
            self.assertTrue(self.sut.is_module_checked(module_id))
        self.sut.update_module(
            _module("delta", bindings=(_binding("dx", _lit("int")),))
        )
        self.assertFalse(self.sut.is_module_checked("delta"))
        self.assertFalse(self.sut.is_module_checked("bravo"))
        self.assertFalse(self.sut.is_module_checked("charlie"))
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertTrue(self.sut.is_module_checked("echo"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("delta", "bravo", "charlie"))
        self.assertEqual(self.sut.recheck_count("echo"), 1)
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    # [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_leaf_resets_state]
    def test_remove_leaf_module_resets_state(self) -> None:
        """Verify removing an unimported module deletes its state."""
        self.sut.register_module(_module("alpha"))
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.sut.remove_module("alpha")
        self.assertEqual(tuple(self.sut.module_ids()), ())
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    # [slug:edge.type_link_old.get_module_after_remove_upsert]
    def test_get_module_after_remove_raises(self) -> None:
        """Verify get_module on a removed module raises an unknown module error."""
        self.sut.register_module(_module("alpha"))
        self.sut.remove_module("alpha")
        with self.assertRaises(UnknownModuleError):
            self.sut.get_module("alpha")

    # [slug:edge.type_link_old_impl.reregister_after_remove_fresh]
    def test_reregister_after_remove_is_fresh(self) -> None:
        """Verify re-registering a removed module yields a fresh unchecked module."""
        self.sut.register_module(_module("alpha"))
        self.sut.check_workspace()
        self.sut.remove_module("alpha")
        replacement = _module("alpha", bindings=(_binding("x", _lit("int")),))
        self.sut.register_module(replacement)
        self.assertEqual(self.sut.get_module("alpha"), replacement)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown_idempotent_error]
    def test_remove_unknown_module_raises_repeatedly(self) -> None:
        """Verify removing an unregistered module raises an error each time."""
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("ghost")
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("ghost")

    # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported_blocked]
    def test_remove_imported_module_raises(self) -> None:
        """Verify a blocked removal preserves the imported module registration."""
        self.sut.register_module(
            _module("base", bindings=(_binding("x", _lit("int")),))
        )
        self.sut.register_module(_module("alpha", imports=("base",)))
        self.sut.check_workspace()
        state = self._capture_workspace()
        scheme = self.sut.query_binding_type("base", "x")
        with self.assertRaises(MissingImportError):
            self.sut.remove_module("base")
        self.assertEqual(self._capture_workspace(), state)
        self.assertEqual(self.sut.query_binding_type("base", "x"), scheme)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old_impl.batch_empty_empty_workspace] [slug:type_link_old_impl.batch.staged_atomicity]
    def test_batch_empty_workspace_reports_nothing(self) -> None:
        """Verify an empty batch over an empty workspace reports empty results."""
        self.assertEqual(
            self.sut.apply_workspace_batch((), ()), WorkspaceReport((), (), 0)
        )

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty_early_cutoff]
    def test_batch_empty_lists_certified_modules_as_skipped(self) -> None:
        """Verify an empty batch reports certified modules as skipped."""
        self.sut.register_module(_module("alpha", bindings=(_binding("x", _lit("int")),)))
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("y", _lit("bool")),))
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((), ())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("alpha", "beta"))
        self.assertEqual(report.total_bindings, 2)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_commit_report_consistency]
    def test_batch_commits_upserts_and_removals(self) -> None:
        """Verify a valid batch applies upserts and removals atomically."""
        self.sut.register_module(_module("alpha"))
        report = self.sut.apply_workspace_batch((_module("beta", imports=("alpha",)),), ())
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha", "beta"))
        report = self.sut.apply_workspace_batch((), ("beta",))
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("alpha",))
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha",))

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_failure_atomic]
    def test_batch_removal_of_unknown_module_raises(self) -> None:
        """Verify a rejected unknown removal leaves all workspace state untouched."""
        self.sut.register_module(_module("base"))
        self.sut.check_workspace()
        state = self._capture_workspace()
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch((_module("alpha"),), ("ghost",))
        self.assertEqual(self._capture_workspace(), state)

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.remove_then_import_same_batch]
    def test_batch_removal_still_imported_raises(self) -> None:
        """Verify a rejected imported removal leaves all workspace state untouched."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("alpha", imports=("base",)))
        self.sut.check_workspace()
        state = self._capture_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch(
                (_module("alpha", imports=("base",)),), ("base",)
            )
        self.assertEqual(self._capture_workspace(), state)

    # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import_atomic]
    def test_batch_missing_import_raises(self) -> None:
        """Verify a rejected missing import commits nothing to the workspace."""
        self.sut.register_module(_module("base"))
        self.sut.check_workspace()
        state = self._capture_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch(
                (_module("alpha", imports=("ghost",)),), ()
            )
        self.assertEqual(self._capture_workspace(), state)

    # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle_rollback]
    def test_batch_cycle_raises(self) -> None:
        """Verify a rejected cyclic batch leaves the prior graph fully intact."""
        self.sut.register_module(_module("alpha"))
        self.sut.check_workspace()
        state = self._capture_workspace()
        with self.assertRaises(ModuleDependencyCycleError) as context:
            self.sut.apply_workspace_batch(
                (
                    _module("beta", imports=("alpha",)),
                    _module("alpha", imports=("beta",)),
                ),
                (),
            )
        self.assertEqual(context.exception.cycle, ("alpha", "beta", "alpha"))
        self.assertEqual(self._capture_workspace(), state)

    # [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.batch_coherence_atomic]
    def test_batch_coherence_error_raises(self) -> None:
        """Verify a rejected incoherent batch leaves all registered state untouched."""
        self.sut.register_module(
            _module("base", bindings=(_binding("x", _lit("int")),))
        )
        self.sut.check_workspace()
        state = self._capture_workspace()
        scheme = self.sut.query_binding_type("base", "x")
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch(
                (_module("alpha", impls=(_impl("T", _con("X")),)),), ()
            )
        self.assertEqual(self._capture_workspace(), state)
        self.assertEqual(self.sut.query_binding_type("base", "x"), scheme)

    # [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_type_error_atomic] [slug:edge.type_link_old_impl.batch_failure_leaves_all_untouched] [slug:edge.type_link_old_impl.batch_late_failure_no_partial_counters] [slug:edge.type_link_old_impl.introspection_after_failed_batch]
    def test_batch_type_error_raises(self) -> None:
        """Verify a late type error in a batch commits none of its earlier upserts."""
        self.sut.register_module(
            _module("alpha", bindings=(_binding("x", _lit("int")),))
        )
        self.sut.register_module(_module("gamma"))
        self.sut.check_workspace()
        state = self._capture_workspace()
        scheme = self.sut.query_binding_type("alpha", "x")
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                (
                    _module(
                        "alpha",
                        bindings=(
                            _binding("x", _lit("int")),
                            _binding("z", _lit("bool")),
                        ),
                    ),
                    _module(
                        "beta",
                        bindings=(_binding("y", _app(_lit("int"), _lit("int"))),),
                    ),
                ),
                (),
            )
        self.assertEqual(self._capture_workspace(), state)
        self.assertEqual(self.sut.query_binding_type("alpha", "x"), scheme)

    # [slug:edge.type_link_old.batch_remove_upsert_same_id] [slug:edge.type_link_old_impl.batch_remove_and_readd_same_id] [slug:edge.type_link_old_impl.batch_removal_before_upsert]
    def test_batch_remove_and_readd_same_module(self) -> None:
        """Verify removing and re-upserting one module counts as a fresh registration."""
        self.sut.register_module(_module("alpha"))
        self.sut.check_workspace()
        replacement = _module("alpha", bindings=(_binding("x", _lit("int")),))
        report = self.sut.apply_workspace_batch((replacement,), ("alpha",))
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(self.sut.get_module("alpha"), replacement)

    # [slug:edge.type_link_old_impl.batch_duplicate_upsert_ids]
    def test_batch_duplicate_upserts_keep_last_definition(self) -> None:
        """Verify duplicate upserts of one identifier keep the last definition."""
        first = _module("alpha", bindings=(_binding("x", _lit("int")),))
        second = _module("alpha", bindings=(_binding("y", _lit("bool")),))
        self.sut.apply_workspace_batch((first, second), ())
        self.assertEqual(self.sut.get_module("alpha"), second)

    # [slug:edge.type_link_old_impl.batch_duplicate_removal_ids]
    def test_batch_duplicate_removals_raise(self) -> None:
        """Verify duplicate removals of one identifier raise on the second removal."""
        self.sut.register_module(_module("alpha"))
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch((), ("alpha", "alpha"))

    # [slug:edge.type_link_old.batch_signature_identical_skip] [slug:edge.type_link_old_impl.batch_commit_counter_precision]
    def test_batch_identical_upsert_skips_dependents(self) -> None:
        """Verify an identical re-upsert rechecks itself but skips dependents."""
        alpha = _module("alpha", bindings=(_binding("x", _lam("v", _var("v"))),))
        self.sut.register_module(alpha)
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("y", _lam("z", _var("x"))),))
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((alpha,), ())
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(report.total_bindings, 1)
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old_impl.inv.coherence]
    def test_supertrait_entailment_via_visible_impl(self) -> None:
        """Verify bounded impls discharge supertraits through visible implementations."""
        traits = (
            _trait("Root"),
            _trait("Base", supertraits=("Root",)),
            _trait("Local"),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=traits,
                impls=(
                    _impl("Local", _con("Widget")),
                    _impl("Root", _con("Int")),
                    _impl("Base", _con("Int"), bounds=(_bound("Base", _con("Int")),)),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    # [slug:type_link_old.check.ok] [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalized_result]
    def test_check_infers_and_queries_principal_types(self) -> None:
        """Verify checking certifies modules and queries return canonical schemes."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(
                    _binding("x", _lit("int")),
                    _binding("id", _lam("v", _var("v"))),
                    _binding(
                        "box",
                        _lam("z", _record((("b", _var("z")), ("a", _var("z"))))),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(self.sut.query_binding_type("alpha", "x"), Scheme((), _con("int")))
        self.assertEqual(
            self.sut.query_binding_type("alpha", "id"),
            Scheme(("t0",), _tfun(_tvar("t0"), _tvar("t0"))),
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "box"),
            Scheme(
                ("t0",),
                _tfun(
                    _tvar("t0"),
                    _trec((("a", _tvar("t0")), ("b", _tvar("t0")))),
                ),
            ),
        )

    # [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_unregistered_vs_unchecked]
    def test_query_unknown_module_raises(self) -> None:
        """Verify querying an unregistered module raises an unknown module error."""
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("ghost", "")

    # [slug:type_link_old.query.missing_or_unchecked]
    def test_query_unchecked_module_raises(self) -> None:
        """Verify querying a registered but unchecked module raises a type error."""
        self.sut.register_module(_module("alpha", bindings=(_binding("x", _lit("int")),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("alpha", "x")

    # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_missing_binding_edge]
    def test_query_missing_binding_raises(self) -> None:
        """Verify querying an absent or empty binding name raises a type error."""
        self.sut.register_module(_module("alpha", bindings=(_binding("x", _lit("int")),)))
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("alpha", "")
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("alpha", "absent")

    # [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.query_snapshot_only] [slug:edge.type_link_old_impl.query_unchecked_after_invalidation]
    def test_query_after_invalidation_raises(self) -> None:
        """Verify a dependent invalidated by an upstream update cannot be queried."""
        self.sut.register_module(_module("alpha", bindings=(_binding("x", _lit("int")),)))
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("y", _lam("z", _var("x"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "alpha",
                bindings=(_binding("x", _lit("int")), _binding("z", _lit("bool"))),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("beta", "y")

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_topological_order] [slug:edge.type_link_old_impl.topological_order_deterministic]
    def test_check_orders_modules_dependency_first(self) -> None:
        """Verify checking certifies imports before their importers deterministically."""
        self.sut.register_module(_module("charlie"))
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(_module("bravo", imports=("alpha", "charlie")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "charlie", "bravo"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("alpha", "charlie", "bravo"))

    # [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.self_and_mutual_cycle_rejected]
    def test_self_and_mutual_import_cycles_rejected(self) -> None:
        """Verify self imports and mutual imports are rejected as cycles."""
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.register_module(_module("alpha", imports=("alpha",)))
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(_module("bravo", imports=("alpha",)))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(_module("alpha", imports=("bravo",)))

    # [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.diamond_single_certification]
    def test_diamond_topology_certifies_each_node_once(self) -> None:
        """Verify a diamond import topology certifies every node exactly once."""
        self.sut.register_module(_module("delta"))
        self.sut.register_module(_module("bravo", imports=("delta",)))
        self.sut.register_module(_module("charlie", imports=("delta",)))
        self.sut.register_module(_module("alpha", imports=("bravo", "charlie")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("delta", "bravo", "charlie", "alpha"))
        self.assertEqual(len(set(report.checked_modules)), 4)

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.check_occurs_check_type_error]
    def test_check_application_and_occurs_check_errors(self) -> None:
        """Verify application mismatches and infinite types raise type errors."""
        self.sut.register_module(
            _module("mismatch", bindings=(_binding("x", _app(_lit("int"), _lit("int"))),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("mismatch")
        self.sut.register_module(
            _module("occurs", bindings=(_binding("x", _lam("v", _app(_var("v"), _var("v")))),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction_expansive]
    def test_check_value_restriction_errors(self) -> None:
        """Verify an expansive application retaining free types raises a type error."""
        self.sut.register_module(
            _module("provider", bindings=(_binding("poly", _lam("v", _var("v"))),))
        )
        self.sut.register_module(
            _module(
                "alpha",
                imports=("provider",),
                bindings=(
                    _binding(
                        "bad",
                        _app(_var("poly"), _lam("y", _var("y"))),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.value_restriction] [slug:type_link_old.check.ok]
    def test_value_restriction_generalizes_value_references(self) -> None:
        """Verify a bare reference to a polymorphic value is itself generalized."""
        self.sut.register_module(
            _module("provider", bindings=(_binding("poly", _lam("v", _var("v"))),))
        )
        self.sut.register_module(
            _module(
                "alpha",
                imports=("provider",),
                bindings=(_binding("alias", _var("poly")),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "alias"),
            Scheme(("t0",), _tfun(_tvar("t0"), _tvar("t0"))),
        )

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_scc_ambiguous_constraint]
    def test_check_ambiguous_constraint_raises(self) -> None:
        """Verify generalizing a constraint over a variable absent from the body raises."""
        trait = _trait(
            "T",
            methods=(
                _method("val", (), _con("int")),
                _method("constant", (), _con("int")),
            ),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                bindings=(
                    _binding(
                        "bad",
                        _lam(
                            "z",
                            _let(
                                "ignored",
                                _call("T", "val", _lam("w", _var("w"))),
                                _lit("int"),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                bindings=(
                    _binding(
                        "bad",
                        _call("T", "constant", _lam("w", _var("w"))),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields_positions]
    def test_check_duplicate_record_fields_raise(self) -> None:
        """Verify duplicate record fields in expressions raise a type error."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(
                    _binding(
                        "bad",
                        _record((("a", _lit("int")), ("a", _lit("bool")))),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_check_duplicate_record_in_trait_signature_raises(self) -> None:
        """Verify duplicate record fields in a trait method signature raise coherence errors."""
        trait = _trait(
            "T",
            methods=(
                _method(
                    "m",
                    (),
                    _trec((("a", _con("int")), ("a", _con("bool")))),
                ),
            ),
        )
        self.sut.register_module(_module("alpha", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_coherence_before_type_error]
    def test_check_reports_coherence_before_type_errors(self) -> None:
        """Verify a workspace with both defects reports the coherence error first."""
        self.sut.register_module(
            _module(
                "alpha",
                impls=(_impl("T", _con("X")),),
                bindings=(_binding("x", _app(_lit("int"), _lit("int"))),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_and_duplicate_members] [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.coherence_orphan_locality]
    def test_check_orphan_rule_requires_local_trait_or_type(self) -> None:
        """Verify an implementation with no local trait or type violates the orphan rule."""
        self.sut.register_module(_module("alpha", impls=(_impl("T", _con("X")),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old_impl.coherence_orphan_locality]
    def test_check_local_type_impl_passes_orphan_rule(self) -> None:
        """Verify an implementation for a non-local trait on a local type is legal."""
        self.sut.register_module(
            _module(
                "alpha",
                type_decls=("Widget", "Gadget"),
                traits=(_trait("External"), _trait("OtherExternal")),
                impls=(
                    _impl("External", _con("Widget")),
                    _impl("OtherExternal", _con("Widget")),
                    _impl("Undeclared", _con("Gadget")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old_impl.coherence_per_visible_closure]
    def test_check_overlapping_impl_heads_raise(self) -> None:
        """Verify overlapping implementation heads raise a coherence error."""
        self.sut.register_module(
            _module(
                "alpha",
                type_decls=("Widget",),
                traits=(_trait("T"),),
                impls=(
                    _impl("T", _con("Widget")),
                    _impl("T", _tvar("a")),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old_impl.coherence_conflict_across_closure]
    def test_check_overlap_detected_in_importing_descendant(self) -> None:
        """Verify a coherence conflict across a visible closure fails in the descendant."""
        self.sut.register_module(
            _module(
                "alpha",
                type_decls=("Widget",),
                traits=(_trait("T"),),
                impls=(_impl("T", _con("Widget")),),
            )
        )
        self.sut.register_module(
            _module(
                "beta",
                imports=("alpha",),
                impls=(_impl("T", _con("Widget")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_and_duplicate_members]
    def test_check_duplicate_trait_members_raise(self) -> None:
        """Verify duplicate trait methods and associated types raise coherence errors."""
        duplicate_methods = _trait(
            "T", methods=(_method("m"), _method("m"))
        )
        self.sut.register_module(_module("alpha", traits=(duplicate_methods,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        duplicate_assoc = _trait("T", assoc_types=("A", "A"))
        self.sut.register_module(_module("alpha", traits=(duplicate_assoc,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_and_duplicate_members]
    def test_check_invalid_associated_type_bindings_raise(self) -> None:
        """Verify duplicate or undeclared associated type bindings raise coherence errors."""
        trait = _trait("T", assoc_types=("A",))
        duplicate = _module(
            "alpha",
            traits=(trait,),
            impls=(
                _impl(
                    "T",
                    _con("X"),
                    assoc_bindings=(("A", _con("int")), ("A", _con("bool"))),
                ),
            ),
        )
        self.sut.register_module(duplicate)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        undeclared = _module(
            "alpha",
            traits=(trait,),
            impls=(_impl("T", _con("X"), assoc_bindings=(("B", _con("int")),)),),
        )
        self.sut.register_module(undeclared)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment_edges]
    def test_check_supertrait_cycle_raises(self) -> None:
        """Verify a supertrait hierarchy cycle raises a coherence error."""
        self.sut.register_module(
            _module(
                "alpha",
                traits=(
                    _trait("T", supertraits=("U",)),
                    _trait("U", supertraits=("T",)),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment_edges] [slug:type_link_old_impl.inv.coherence]
    def test_check_supertrait_entailment_failure_and_success(self) -> None:
        """Verify a missing bounded supertrait fails while an entailed one passes."""
        traits = (
            _trait("Base"),
            _trait("Required", supertraits=("Base",)),
            _trait("Local"),
        )
        failing = _module(
            "alpha",
            traits=traits,
            impls=(
                _impl(
                    "Local",
                    _con("X"),
                    bounds=(_bound("Required", _tvar("h")),),
                ),
            ),
        )
        self.sut.register_module(failing)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        passing = _module(
            "alpha",
            traits=traits,
            impls=(
                _impl(
                    "Local",
                    _con("X"),
                    bounds=(
                        _bound("Required", _tvar("h")),
                        _bound("Base", _tvar("h")),
                    ),
                ),
            ),
        )
        self.sut.register_module(passing)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.sut.remove_module("alpha")
        mismatched = _module(
            "alpha",
            traits=traits,
            impls=(
                _impl(
                    "Local",
                    _con("Int"),
                    bounds=(_bound("Required", _con("Int")),),
                ),
                _impl("Base", _con("Other")),
            ),
        )
        self.sut.register_module(mismatched)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_ambiguous_or_absent] [slug:type_link_old.check.coherence_error]
    def test_unresolvable_concrete_constraints_raise(self) -> None:
        """Verify concrete trait constraints without a unique impl raise coherence errors."""
        trait = _trait("T", methods=(_method("m", (), _con("int")),))
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                bindings=(_binding("x", _call("T", "m", _lit("int"))),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        self.sut.register_module(_module("beta", traits=(_trait("T"),)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "beta", "T", _tproj(_con("int"), "Hidden", "A")
            )

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment_edges]
    def test_check_unknown_supertrait_names_are_ignored(self) -> None:
        """Verify supertrait names absent from the visible closure are tolerated."""
        traits = (
            _trait("Local"),
            _trait("Required", supertraits=("Missing",)),
            _trait("Unknown"),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=traits,
                impls=(
                    _impl(
                        "Local",
                        _con("X"),
                        bounds=(
                            _bound("Unknown", _tvar("h")),
                            _bound("Missing", _tvar("h")),
                            _bound("Required", _tvar("h")),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_bound_discharge_depth_limit]
    def test_check_cyclic_bound_discharge_raises(self) -> None:
        """Verify a self-referential concrete bound is rejected as cyclic."""
        trait = _trait("T", methods=(_method("m", (), _con("int")),))
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                impls=(_impl("T", _con("int"), bounds=(_bound("T", _con("int")),)),),
                bindings=(_binding("x", _call("T", "m", _lit("int"))),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_bound_discharge_depth_limit]
    def test_check_bound_discharge_depth_limit(self) -> None:
        """Verify a long concrete bound discharge chain exceeds the depth limit."""
        impls = [
            _impl(
                "T",
                _con(f"N{index}"),
                bounds=(_bound("T", _con(f"N{index + 1}")),),
            )
            for index in range(40)
        ]
        self.sut.register_module(
            _module(
                "alpha",
                traits=(_trait("T", methods=(_method("m", (), _con("int")),)),),
                impls=tuple(impls),
                bindings=(_binding("x", _call("T", "m", _lit("N0"))),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_no_recount] [slug:edge.type_link_old.check_early_cutoff_alpha_equivalence] [slug:edge.type_link_old_impl.early_cutoff_all_conditions]
    def test_check_early_cutoff_alpha_equivalent_signature(self) -> None:
        """Verify an alpha-equivalent updated signature skips downstream dependents."""
        alpha = _module(
            "alpha",
            bindings=(
                _binding("x", _lam("p", _record((("b", _var("p")), ("a", _var("p")))))),
            ),
        )
        self.sut.register_module(alpha)
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("y", _lam("z", _var("x"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "alpha",
                bindings=(
                    _binding(
                        "x",
                        _lam(
                            "q",
                            _record((("b", _var("q")), ("a", _var("q")))),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertIn("beta", report.skipped_modules)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_impl_change] [slug:edge.type_link_old_impl.early_cutoff_impl_closure_changed]
    def test_check_early_cutoff_impl_change_forces_recheck(self) -> None:
        """Verify a changed trait implementation forces downstream rechecking."""
        self.sut.register_module(
            _module(
                "alpha",
                type_decls=("Alpha", "Beta"),
                traits=(_trait("T"),),
                impls=(_impl("T", _con("Alpha")),),
            )
        )
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("y", _lam("z", _var("z"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "alpha",
                type_decls=("Alpha", "Beta"),
                traits=(_trait("T"),),
                impls=(_impl("T", _con("Beta")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    # [slug:edge.type_link_old_impl.early_cutoff_imports_changed]
    def test_check_direct_import_change_forces_recheck(self) -> None:
        """Verify a dependent whose direct imports changed is rechecked."""
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(_module("charlie"))
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("y", _lam("z", _var("z"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "beta",
                imports=("alpha", "charlie"),
                bindings=(_binding("y", _lam("z", _var("z"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    # [slug:edge.type_link_old_impl.early_cutoff_restored_digest]
    def test_check_restored_digest_allows_cutoff(self) -> None:
        """Verify restoring a prior signature digest skips downstream dependents."""
        alpha = _module("alpha", bindings=(_binding("x", _lit("int")),))
        self.sut.register_module(alpha)
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("y", _lam("z", _var("x"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "alpha",
                bindings=(_binding("x", _lit("int")), _binding("z", _lit("bool"))),
            )
        )
        self.sut.update_module(alpha)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    # [slug:edge.type_link_old_impl.early_cutoff_empty_digest_stable]
    def test_check_empty_digest_update_skips_dependents(self) -> None:
        """Verify an identical empty update does not force dependents to recheck."""
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(_module("beta", imports=("alpha",)))
        self.sut.check_workspace()
        self.sut.update_module(_module("alpha"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    # [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_failure_rolls_back_pass] [slug:edge.type_link_old_impl.check_failure_no_midpass_certification] [slug:edge.type_link_old_impl.check_failure_preserves_prior_flags]
    def test_check_failure_stages_no_partial_certification(self) -> None:
        """Verify a failing pass does not leave partial certification behind."""
        self.sut.register_module(_module("alpha"))
        self.sut.register_module(
            _module("beta", bindings=(_binding("y", _app(_lit("int"), _lit("int"))),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.update_module(
            _module("beta", bindings=(_binding("y", _lit("int")),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    # [slug:edge.type_link_old_impl.update_empty_definition_invalidates]
    def test_update_empty_definition_invalidates_dependents(self) -> None:
        """Verify updating a module to an empty definition invalidates dependents."""
        self.sut.register_module(_module("alpha", bindings=(_binding("x", _lit("int")),)))
        self.sut.register_module(
            _module("beta", imports=("alpha",), bindings=(_binding("y", _lam("z", _var("x"))),))
        )
        self.sut.check_workspace()
        self.sut.update_module(_module("alpha"))
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.var_shadowing_and_import_order]
    def test_variable_shadowing_and_import_order(self) -> None:
        """Verify local bindings shadow imports and bare names follow import order."""
        self.sut.register_module(_module("first", bindings=(_binding("shared", _lit("int")),)))
        self.sut.register_module(_module("second", bindings=(_binding("shared", _lit("bool")),)))
        self.sut.register_module(
            _module(
                "alpha",
                imports=("first", "second"),
                bindings=(
                    _binding("chosen", _var("shared")),
                    _binding("shadowed", _lam("shared", _var("shared"))),
                    _binding("qualified", _var("second.shared")),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "chosen"), Scheme((), _con("int"))
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "shadowed"),
            Scheme(("t0",), _tfun(_tvar("t0"), _tvar("t0"))),
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "qualified"), Scheme((), _con("bool"))
        )

    # [slug:type_link_old.check.type_error]
    def test_unknown_binding_references_raise_type_errors(self) -> None:
        """Verify unresolved bare, qualified, and imported references raise type errors."""
        self.sut.register_module(_module("base", bindings=(_binding("x", _lit("int")),)))
        self.sut.register_module(
            _module("alpha", imports=("base",), bindings=(_binding("y", _var("ghost")),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.update_module(
            _module("alpha", imports=("base",), bindings=(_binding("y", _var("other.x")),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.update_module(
            _module("alpha", imports=("base",), bindings=(_binding("y", _var("base.missing")),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_inference_of_records_field_access_and_let(self) -> None:
        """Verify record literals, field projections, and let polymorphism infer types."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(
                    _binding(
                        "pair",
                        _record((("num", _lit("int")), ("flag", _lit("bool")))),
                    ),
                    _binding("first", _access(_var("pair"), "num")),
                    _binding(
                        "poly",
                        _let(
                            "id",
                            _lam("v", _var("v")),
                            _record(
                                (
                                    ("a", _app(_var("id"), _lit("int"))),
                                    ("b", _app(_var("id"), _lit("bool"))),
                                )
                            ),
                        ),
                    ),
                    _binding(
                        "mono",
                        _let(
                            "v",
                            _app(_lam("w", _var("w")), _lit("int")),
                            _var("v"),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "first"), Scheme((), _con("int"))
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "poly"),
            Scheme(
                (),
                _trec((("a", _con("int")), ("b", _con("bool")))),
            ),
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "mono"), Scheme((), _con("int"))
        )

    # [slug:type_link_old.check.ok]
    def test_inference_of_trait_method_calls(self) -> None:
        """Verify trait method calls unify receiver and arguments with the signature."""
        trait = _trait(
            "T",
            methods=(
                _method("get", (), _tvar("s")),
                _method("combine", (_tvar("s"),), _tvar("s")),
            ),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                impls=(_impl("T", _con("int")),),
                bindings=(
                    _binding("got", _call("T", "get", _lit("int"))),
                    _binding("combined", _call("T", "combine", _lit("int"), (_lit("int"),))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "got"), Scheme((), _con("int"))
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "combined"), Scheme((), _con("int"))
        )

    # [slug:type_link_old.check.type_error]
    def test_unknown_trait_calls_raise_type_errors(self) -> None:
        """Verify unknown traits, unknown methods, and arity mismatches raise type errors."""
        missing_trait = _module(
            "alpha", bindings=(_binding("x", _call("T", "m", _lit("int"))),)
        )
        self.sut.register_module(missing_trait)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        trait = _trait("T", methods=(_method("m"),))
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                bindings=(_binding("x", _call("T", "other", _lit("int"))),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                bindings=(
                    _binding("x", _call("T", "m", _lit("int"), (_lit("int"),))),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old.query_alpha_normalized_result]
    def test_projection_in_principal_type_is_preserved(self) -> None:
        """Verify a projected associated type appears in the queried principal scheme."""
        trait = _trait(
            "T",
            methods=(_method("proj", (), _tproj(_tvar("s"), "T", "A")),),
            assoc_types=("A",),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                impls=(
                    _impl(
                        "T",
                        _con("int"),
                        assoc_bindings=(("A", _con("bool")),),
                    ),
                ),
                bindings=(_binding("x", _call("T", "proj", _lit("int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "x"),
            Scheme((), _tproj(_con("int"), "T", "A")),
        )

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_transitive_visibility]
    def test_resolve_finds_impl_in_transitive_closure(self) -> None:
        """Verify resolution traverses a transitive import closure of depth greater than one."""
        impl = _impl("T", _con("Widget"))
        self.sut.register_module(
            _module("alpha", type_decls=("Widget",), traits=(_trait("T"),), impls=(impl,))
        )
        self.sut.register_module(_module("beta", imports=("alpha",)))
        self.sut.register_module(_module("gamma", imports=("beta",)))
        self.assertEqual(
            self.sut.resolve_trait_impl("gamma", "T", _con("Widget")), impl
        )

    # [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_unregistered_vs_invisible]
    def test_resolve_unknown_module_raises(self) -> None:
        """Verify resolving against an unregistered module raises an unknown module error."""
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("ghost", "T", _con("Widget"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_unregistered_vs_invisible]
    def test_resolve_invisible_trait_raises(self) -> None:
        """Verify resolving a trait absent from the closure raises a coherence error."""
        self.sut.register_module(
            _module("alpha", type_decls=("Widget",), traits=(_trait("T"),))
        )
        self.sut.register_module(_module("beta"))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("beta", "T", _con("Widget"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_ambiguous_or_absent] [slug:edge.type_link_old_impl.resolve_freshened_heads_overlap] [slug:edge.type_link_old_impl.resolve_open_target_ambiguous]
    def test_resolve_ambiguous_and_absent_impls_raise(self) -> None:
        """Verify zero or multiple matching implementations raise a coherence error."""
        self.sut.register_module(
            _module(
                "alpha",
                type_decls=("Alpha", "Beta"),
                traits=(_trait("T"),),
                impls=(_impl("T", _con("Alpha")), _impl("T", _con("Beta"))),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "T", _con("Gamma"))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "T", _tvar("a"))
        self.sut.register_module(
            _module(
                "ambiguous",
                type_decls=("Alpha",),
                traits=(_trait("T"),),
                impls=(_impl("T", _con("Alpha")), _impl("T", _tvar("a"))),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("ambiguous", "T", _con("Alpha"))

    # [slug:type_link_old.resolve.ok]
    def test_resolve_matches_projection_heads_before_reduction(self) -> None:
        """Verify projection targets pattern-match impl heads without eager reduction."""
        trait = _trait("T", assoc_types=("A",))
        pattern_impl = _impl("T", _tproj(_tvar("a"), "T", "A"))
        self.sut.register_module(
            _module(
                "pattern",
                type_decls=("Int",),
                traits=(trait,),
                impls=(pattern_impl,),
            )
        )
        self.assertEqual(
            self.sut.resolve_trait_impl(
                "pattern", "T", _tproj(_con("Int"), "T", "A")
            ),
            pattern_impl,
        )
        self.sut.register_module(
            _module(
                "identical",
                type_decls=("Int",),
                traits=(trait,),
                impls=(_impl("T", _tproj(_con("Int"), "T", "A")),),
            )
        )
        self.assertEqual(
            self.sut.resolve_trait_impl(
                "identical", "T", _tproj(_con("Int"), "T", "A")
            ).head,
            _tproj(_con("Int"), "T", "A"),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "pattern", "T", _trec((("a", _tvar("x")),))
            )

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old_impl.resolve_open_target_ambiguous]
    def test_resolve_open_target_counts_unifying_impls(self) -> None:
        """Verify open targets resolve only when exactly one visible head unifies."""
        unique_impl = _impl("T", _tvar("a"))
        self.sut.register_module(
            _module("alpha", traits=(_trait("T"),), impls=(unique_impl,))
        )
        self.assertEqual(
            self.sut.resolve_trait_impl("alpha", "T", _tvar("open")), unique_impl
        )
        self.sut.register_module(
            _module(
                "beta",
                traits=(_trait("T"),),
                impls=(_impl("T", _tvar("a")), _impl("T", _tvar("b"))),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("beta", "T", _tvar("open"))

    # [slug:type_link_old.resolve.ok]
    def test_resolve_reduces_projection_target(self) -> None:
        """Verify a projected target is reduced through associated type bindings."""
        trait = _trait("T", assoc_types=("A",))
        self.sut.register_module(
            _module(
                "alpha",
                type_decls=("Alpha", "Beta"),
                traits=(trait,),
                impls=(
                    _impl("T", _con("Alpha"), assoc_bindings=(("A", _con("Beta")),)),
                    _impl("T", _con("Beta")),
                ),
            )
        )
        resolved = self.sut.resolve_trait_impl(
            "alpha", "T", _tproj(_con("Alpha"), "T", "A")
        )
        self.assertEqual(resolved.head, _con("Beta"))

    # [slug:edge.type_link_old.resolve_projection_reduction_cycle] [slug:edge.type_link_old_impl.resolve_projection_termination]
    def test_resolve_projection_cycle_raises(self) -> None:
        """Verify a projection that reduces to itself raises a coherence error."""
        trait = _trait("T", assoc_types=("A",))
        self.sut.register_module(
            _module(
                "alpha",
                type_decls=("Alpha",),
                traits=(trait,),
                impls=(
                    _impl(
                        "T",
                        _con("Alpha"),
                        assoc_bindings=(("A", _tproj(_con("Alpha"), "T", "A")),),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "T", _tproj(_con("Alpha"), "T", "A"))

    # [slug:type_link_old.resolve.error]
    def test_resolve_unbound_associated_type_raises(self) -> None:
        """Verify an implementation without the requested associated binding raises."""
        trait = _trait("T", assoc_types=("A", "B"))
        self.sut.register_module(
            _module(
                "alpha",
                type_decls=("Alpha", "Beta"),
                traits=(trait,),
                impls=(
                    _impl("T", _con("Alpha"), assoc_bindings=(("A", _con("Beta")),)),
                    _impl("T", _con("Beta")),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "T", _tproj(_con("Alpha"), "T", "B"))

    # [slug:edge.type_link_old_impl.resolve_forward_not_reverse_closure]
    def test_resolve_does_not_follow_reverse_dependencies(self) -> None:
        """Verify an implementation in an importing descendant is invisible to its import."""
        self.sut.register_module(
            _module("alpha", type_decls=("Widget",), traits=(_trait("T"),))
        )
        self.sut.register_module(
            _module(
                "beta",
                imports=("alpha",),
                type_decls=("Gadget",),
                impls=(_impl("T", _con("Gadget")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "T", _con("Gadget"))

    # [slug:edge.type_link_old.introspection_unregistered_defaults]
    def test_introspection_defaults_for_unregistered_modules(self) -> None:
        """Verify unchecked and recheck queries default for unregistered modules."""
        self.assertFalse(self.sut.is_module_checked("ghost"))
        self.assertEqual(self.sut.recheck_count("ghost"), 0)
    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_failure_atomic]
    def test_batch_removal_of_registered_import_raises(self) -> None:
        """Verify a rejected removal of an imported module preserves workspace state."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("alpha", imports=("base",)))
        self.sut.check_workspace()
        state = self._capture_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((), ("base",))
        self.assertEqual(self._capture_workspace(), state)

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_impl_closure_changed]
    def test_transitive_impl_closure_change_forces_recheck(self) -> None:
        """Verify a transitive implementation closure change rechecks an indirect dependent."""
        self.sut.register_module(
            _module(
                "base",
                type_decls=("Alpha", "Beta"),
                traits=(_trait("T"),),
                impls=(_impl("T", _con("Alpha")),),
            )
        )
        self.sut.register_module(_module("middle", imports=("base",)))
        self.sut.register_module(_module("leaf", imports=("middle",)))
        self.sut.check_workspace()
        self.sut.update_module(
            _module(
                "base",
                type_decls=("Alpha", "Beta"),
                traits=(_trait("T"),),
                impls=(_impl("T", _con("Beta")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "middle", "leaf"))

    # [slug:type_link_old.check.ok]
    def test_error_values_render_their_message(self) -> None:
        """Verify domain errors stringify their diagnostic message."""
        self.assertEqual(str(TypeLinkError("boom")), "boom")
        self.assertEqual(str(UnknownModuleError("missing", "m")), "missing")

    # [slug:type_link_old.check.ok]
    def test_nested_let_scoped_generalization(self) -> None:
        """Verify let generalization accounts for an enclosing lambda scope."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(
                    _binding(
                        "nested",
                        _lam(
                            "k",
                            _let(
                                "id",
                                _lam("v", _var("v")),
                                _app(_var("id"), _var("k")),
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "nested"),
            Scheme(("t0",), _tfun(_tvar("t0"), _tvar("t0"))),
        )

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.diamond_single_certification]
    def test_mutually_recursive_bindings_share_variables(self) -> None:
        """Verify mutually recursive bindings share variables and generalize jointly."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(
                    _binding("f", _lam("x", _app(_var("g"), _var("x")))),
                    _binding("g", _lam("x", _app(_var("f"), _var("x")))),
                ),
            )
        )
        self.sut.check_workspace()
        expected = Scheme(("t0", "t1"), _tfun(_tvar("t0"), _tvar("t1")))
        self.assertEqual(self.sut.query_binding_type("alpha", "f"), expected)
        self.assertEqual(self.sut.query_binding_type("alpha", "g"), expected)

    # [slug:type_link_old.check.type_error]
    def test_field_access_open_target_infers_record(self) -> None:
        """Verify projecting a field from an open target constrains it to a record."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(_binding("opened", _lam("r", _access(_var("r"), "a"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "opened"),
            Scheme(
                ("t0",),
                _tfun(_trec(((("a", _tvar("t0")),))), _tvar("t0")),
            ),
        )

    # [slug:type_link_old.check.type_error]
    def test_field_access_absent_field_raises(self) -> None:
        """Verify projecting an absent field from a closed record raises a type error."""
        self.sut.register_module(
            _module(
                "alpha",
                bindings=(
                    _binding(
                        "record",
                        _record((("a", _lit("int")), ("b", _lit("bool")))),
                    ),
                    _binding("missing", _access(_var("record"), "zzz")),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok]
    def test_structural_unification_of_trait_signatures(self) -> None:
        """Verify constructor, record, function, and projection arguments unify."""
        trait = _trait(
            "T",
            assoc_types=("A", "B"),
            methods=(
                _method("pair", (), _con("Pair", (_tvar("s"), _tvar("s")))),
                _method("use_pair", (_con("Pair", (_tvar("s"), _tvar("s"))),), _tvar("s")),
                _method(
                    "record",
                    (),
                    _trec((("x", _tvar("s")), ("y", _tvar("s")))),
                ),
                _method(
                    "use_record",
                    (_trec((("x", _tvar("s")), ("y", _tvar("s")))),),
                    _tvar("s"),
                ),
                _method("proj", (), _tproj(_tvar("s"), "T", "A")),
                _method("use_proj", (_tproj(_tvar("s"), "T", "A"),), _tvar("s")),
                _method("apply", (_tfun(_tvar("s"), _con("int")),), _con("int")),
                _method(
                    "pair_mix", (), _con("Pair", (_tvar("s"), _con("bool")))
                ),
                _method(
                    "record_mix",
                    (),
                    _trec((("x", _tvar("s")), ("y", _con("bool")))),
                ),
                _method("proj_mix", (), _tproj(_tvar("s"), "T", "A")),
                _method(
                    "use_pair_mixed",
                    (_con("Pair", (_tvar("s"), _tvar("t"))),),
                    _con("int"),
                ),
                _method(
                    "use_record_mixed",
                    (_trec((("x", _tvar("s")), ("y", _tvar("t")))),),
                    _con("int"),
                ),
            ),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=(trait,),
                impls=(
                    _impl(
                        "T",
                        _con("int"),
                        assoc_bindings=(("A", _con("int")), ("B", _con("int"))),
                    ),
                    _impl("T", _con("bool")),
                ),
                bindings=(
                    _binding("p", _call("T", "pair", _lit("int"))),
                    _binding(
                        "up",
                        _call("T", "use_pair", _lit("int"), (_var("p"),)),
                    ),
                    _binding("r", _call("T", "record", _lit("int"))),
                    _binding(
                        "ur",
                        _call("T", "use_record", _lit("int"), (_var("r"),)),
                    ),
                    _binding("pj", _call("T", "proj", _lit("int"))),
                    _binding(
                        "upj",
                        _call("T", "use_proj", _lit("int"), (_var("pj"),)),
                    ),
                    _binding(
                        "ap",
                        _call(
                            "T",
                            "apply",
                            _lit("int"),
                            (_lam("z", _var("z")),),
                        ),
                    ),
                    _binding(
                        "mixed_pair",
                        _lam(
                            "q",
                            _call(
                                "T",
                                "use_pair_mixed",
                                _lit("int"),
                                (_call("T", "pair_mix", _var("q")),),
                            ),
                        ),
                    ),
                    _binding(
                        "mixed_record",
                        _lam(
                            "q",
                            _call(
                                "T",
                                "use_record_mixed",
                                _lit("int"),
                                (_call("T", "record_mix", _var("q")),),
                            ),
                        ),
                    ),
                    _binding(
                        "mixed_proj",
                        _lam(
                            "q",
                            _call(
                                "T",
                                "use_proj",
                                _lit("int"),
                                (_call("T", "proj_mix", _var("q")),),
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "p"),
            Scheme((), _con("Pair", (_con("int"), _con("int")))),
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "ur"),
            Scheme((), _con("int")),
        )

    # [slug:type_link_old.check.type_error]
    def test_mismatched_record_and_projection_arguments_raise(self) -> None:
        """Verify record key and projection label mismatches raise type errors."""
        record_trait = _trait(
            "T",
            methods=(
                _method(
                    "use_record",
                    (_trec((("x", _tvar("s")), ("y", _tvar("s")))),),
                    _tvar("s"),
                ),
            ),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=(record_trait,),
                impls=(_impl("T", _con("int")),),
                bindings=(
                    _binding(
                        "bad",
                        _call(
                            "T",
                            "use_record",
                            _lit("int"),
                            (_record((("x", _lit("int")),)),),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        projection_trait = _trait(
            "T",
            assoc_types=("A", "B"),
            methods=(
                _method("proj", (), _tproj(_tvar("s"), "T", "A")),
                _method("use_proj", (_tproj(_tvar("s"), "T", "B"),), _con("int")),
            ),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=(projection_trait,),
                impls=(
                    _impl(
                        "T",
                        _con("int"),
                        assoc_bindings=(("A", _con("int")), ("B", _con("int"))),
                    ),
                ),
                bindings=(
                    _binding("pj", _call("T", "proj", _lit("int"))),
                    _binding(
                        "bad",
                        _call("T", "use_proj", _lit("int"), (_var("pj"),)),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.resolve.ok]
    def test_resolve_structural_impl_heads(self) -> None:
        """Verify implementation heads of every structural shape can be resolved."""
        self.sut.register_module(
            _module(
                "alpha",
                traits=(
                    _trait("FnHead"),
                    _trait("RecordHead"),
                    _trait("ProjHead"),
                    _trait("VarHead"),
                    _trait("RepeatHead"),
                ),
                impls=(
                    _impl("FnHead", _tfun(_con("int"), _con("bool"))),
                    _impl("RecordHead", _trec((("a", _con("int")),))),
                    _impl("ProjHead", _tproj(_con("int"), "FnHead", "A")),
                    _impl("VarHead", _tvar("z")),
                    _impl("RepeatHead", _tfun(_tvar("z"), _tvar("z"))),
                ),
            )
        )
        self.assertIsInstance(
            self.sut.resolve_trait_impl(
                "alpha", "FnHead", _tfun(_con("int"), _con("bool"))
            ).head,
            TFun,
        )
        self.assertIsInstance(
            self.sut.resolve_trait_impl(
                "alpha", "RecordHead", _trec((("a", _con("int")),))
            ).head,
            TRecord,
        )
        self.assertIsInstance(
            self.sut.resolve_trait_impl(
                "alpha", "ProjHead", _tproj(_con("int"), "FnHead", "A")
            ).head,
            TProj,
        )
        self.assertIsInstance(
            self.sut.resolve_trait_impl("alpha", "VarHead", _con("Any")).head,
            TVar,
        )
        self.assertIsInstance(
            self.sut.resolve_trait_impl(
                "alpha", "RepeatHead", _tfun(_con("int"), _con("int"))
            ).head,
            TFun,
        )

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields_positions]
    def test_duplicate_record_fields_in_coherence_positions(self) -> None:
        """Verify duplicate record fields in impl positions raise coherence errors."""
        nested = _trec((("outer", _trec((("a", _con("int")), ("a", _con("bool"))))),))
        self.sut.register_module(
            _module("alpha", traits=(_trait("T"),), impls=(_impl("T", nested),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        bound_module = _module(
            "alpha",
            traits=(_trait("T"), _trait("Base")),
            impls=(
                _impl(
                    "T",
                    _con("X"),
                    bounds=(
                        _bound(
                            "Base",
                            _trec((("a", _con("int")), ("a", _con("bool")))),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(bound_module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        assoc_module = _module(
            "alpha",
            traits=(_trait("T", assoc_types=("A",)),),
            impls=(
                _impl(
                    "T",
                    _con("X"),
                    assoc_bindings=(
                        (
                            "A",
                            _trec((("a", _con("int")), ("a", _con("bool")))),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(assoc_module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_field_in_method_parameter_raises(self) -> None:
        """Verify a duplicate record field nested in a parameter type raises."""
        trait = _trait(
            "T",
            methods=(
                _method(
                    "m",
                    (
                        _tfun(
                            _trec((("a", _con("int")), ("a", _con("bool")))),
                            _con("int"),
                        ),
                    ),
                    _con("int"),
                ),
            ),
        )
        self.sut.register_module(_module("alpha", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old_impl.inv.coherence]
    def test_shared_trait_names_are_deduplicated(self) -> None:
        """Verify a shared trait declared by an import is collected only once."""
        self.sut.register_module(_module("base", traits=(_trait("T"),)))
        self.sut.register_module(
            _module(
                "alpha",
                imports=("base",),
                traits=(_trait("T"),),
                bindings=(_binding("x", _lit("int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "alpha"))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment_edges]
    def test_diamond_supertrait_entailment(self) -> None:
        """Verify diamond supertrait entailment resolves and deduplicates parents."""
        traits = (
            _trait("D"),
            _trait("B", supertraits=("D",)),
            _trait("C", supertraits=("D",)),
            _trait("A", supertraits=("B", "C")),
            _trait("Local"),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=traits,
                impls=(
                    _impl(
                        "Local",
                        _con("X"),
                        bounds=(
                            _bound("D", _tvar("k")),
                            _bound("A", _tvar("h")),
                            _bound("B", _tvar("h")),
                            _bound("C", _tvar("h")),
                            _bound("D", _tvar("h")),
                        ),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    # [slug:type_link_old.resolve.ok]
    def test_resolve_projection_depth_limit(self) -> None:
        """Verify a deep associated type projection chain is rejected at the limit."""
        impls = [
            _impl(
                "T",
                _con(f"M{index}"),
                assoc_bindings=(
                    ("A", _tproj(_con(f"M{index + 1}"), "T", "A")),
                ),
            )
            for index in range(40)
        ]
        self.sut.register_module(
            _module(
                "alpha",
                traits=(_trait("T", assoc_types=("A",)),),
                impls=tuple(impls),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "alpha", "T", _tproj(_con("M0"), "T", "A")
            )

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.query_alpha_normalized_result]
    def test_generic_constraints_are_reduced_and_deduplicated(self) -> None:
        """Verify generic constraints keep only the most specific non-duplicate bounds."""
        traits = (
            _trait("Base", methods=(_method("m", (), _tvar("s")),)),
            _trait(
                "Sub",
                supertraits=("Base",),
                methods=(_method("m", (), _tvar("s")),),
            ),
        )
        self.sut.register_module(
            _module(
                "alpha",
                traits=traits,
                bindings=(
                    _binding(
                        "f",
                        _lam(
                            "r",
                            _record(
                                (
                                    ("a", _call("Sub", "m", _var("r"))),
                                    ("b", _call("Base", "m", _var("r"))),
                                    ("c", _call("Sub", "m", _var("r"))),
                                )
                            ),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "f"),
            Scheme(
                ("t0",),
                _tfun(
                    _tvar("t0"),
                    _trec(
                        (
                            ("a", _tvar("t0")),
                            ("b", _tvar("t0")),
                            ("c", _tvar("t0")),
                        )
                    ),
                ),
                (_bound("Sub", _tvar("t0")),),
            ),
        )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T05:57:45Z
# LAST_CHANGED: 2026-11-21T05:54:39Z
# CHANGES:
# - [2026-11-21T05:54:39Z] [kind:behavior] [Lines: NEW] Delta: Updated +1 (TypeLinkerImplTest.test_resolve_open_target_counts_unifying_impls); ~3 (TypeLinkerImplTest.test_register_self_import_raises_cycle_error, TypeLinkerImplTest.test_update_cycle_rollback, Type
# COVERAGE_AUDIT: 2026-11-21T05:54:39Z
# CROSS_QA_A_AUDIT: 2026-11-21T05:57:43Z
# CROSS_QA_B_AUDIT: 2026-11-21T05:57:45Z
# QA_AUDIT: 2026-11-21T05:54:39Z
# TEST_REQ_AUDIT: 2026-11-21T05:54:44Z
# --- END AUTOFAB METADATA ---

"""Unit tests for the incremental polymorphic type linker implementation."""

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
    TypeTerm,
    TVar,
    TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    UnknownModuleError,
    Var,
)
from type_link.lib import type_link_impl as type_link_impl


def _var(name: str) -> Var:
    return Var(name)


def _lit(kind: str) -> Lit:
    return Lit(kind)


def _lam(parameter: str, body: Expr) -> Lam:
    return Lam(parameter, body)


def _app(function: Expr, argument: Expr) -> App:
    return App(function, argument)


def _let(name: str, value: Expr, body: Expr) -> Let:
    return Let(name, value, body)


def _record(*fields: tuple[str, Expr]) -> Record:
    return Record(tuple(fields))


def _field(target: Expr, field_name: str) -> FieldAccess:
    return FieldAccess(target, field_name)


def _call(
    trait_name: str,
    method_name: str,
    receiver: Expr,
    *args: Expr,
) -> TraitMethodCall:
    return TraitMethodCall(trait_name, method_name, receiver, tuple(args))


def _binding(name: str, expr: Expr) -> BindingDef:
    return BindingDef(name, expr)


def _tvar(name: str) -> TVar:
    return TVar(name)


def _con(name: str, *args: TypeTerm) -> TCon:
    return TCon(name, tuple(args))


def _fun(param: TypeTerm, ret: TypeTerm) -> TFun:
    return TFun(param, ret)


def _trait(
    name: str,
    type_param: str = "Self",
    supertraits: tuple[str, ...] = (),
    methods: tuple[MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
) -> TraitDef:
    return TraitDef(name, type_param, supertraits, methods, assoc_types)


def _method(
    name: str,
    params: tuple[TypeTerm, ...] = (),
    ret: TypeTerm | None = None,
) -> MethodSig:
    return MethodSig(name, params, _con("Int") if ret is None else ret)


def _impl(
    trait_name: str,
    head: TypeTerm,
    bounds: tuple[TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, TypeTerm], ...] = (),
) -> TraitImpl:
    return TraitImpl(trait_name, head, bounds, assoc_bindings)


def _constraint(trait_name: str, target: TypeTerm) -> TraitConstraint:
    return TraitConstraint(trait_name, target)


def _module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[TraitDef, ...] = (),
    impls: tuple[TraitImpl, ...] = (),
    bindings: tuple[BindingDef, ...] = (),
) -> ModuleDef:
    return ModuleDef(module_id, imports, type_decls, traits, impls, bindings)


def _scheme(
    quantified: tuple[str, ...],
    body: TypeTerm,
    constraints: tuple[TraitConstraint, ...] = (),
) -> Scheme:
    return Scheme(quantified, body, constraints)


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit tests for the incremental type linker singleton."""

    target = type_link_impl.TypeLinkerImpl

    def test_register_module_records_unchecked_state(self) -> None:  # [slug:type_link.register.ok] [slug:type_link_impl.register.init_state]
        """Verify successful registration records the module unchecked with a zero re-check count."""
        definition = _module("base")
        self.sut.register_module(definition)
        self.assertEqual(list(self.sut.module_ids()), ["base"])
        self.assertFalse(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 0)
        self.assertEqual(self.sut.get_module("base"), definition)

    def test_register_duplicate_module_raises(self) -> None:
        """Verify registering an already registered identifier is rejected."""
        self.sut.register_module(_module("base"))
        with self.assertRaises(DuplicateModuleError):  # [slug:type_link.register.duplicate]
            self.sut.register_module(_module("base"))

    def test_register_self_import_raises(self) -> None:
        """Verify a module that imports itself is rejected as a dependency cycle."""
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.register.self_cycle]
            self.sut.register_module(_module("loop", imports=("loop",)))

    def test_register_missing_import_raises(self) -> None:
        """Verify imports of unregistered modules are rejected."""
        with self.assertRaises(MissingImportError):  # [slug:type_link.register.missing_import]
            self.sut.register_module(_module("consumer", imports=("absent",)))

    def test_register_duplicate_imports_are_permitted(self) -> None:
        """Verify repeated entries of the same registered import are accepted."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("consumer", imports=("base", "base")))
        self.assertEqual(sorted(self.sut.module_ids()), ["base", "consumer"])

    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.update.unknown]
            self.sut.update_module(_module("absent"))

    def test_update_missing_import_preserves_state(self) -> None:
        """Verify an update with a missing import preserves the prior definition."""
        original = _module("base", bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(original)
        with self.assertRaises(MissingImportError):  # [slug:type_link.update.missing_import] [slug:type_link_impl.update.preserve_on_error]
            self.sut.update_module(_module("base", imports=("absent",)))
        self.assertEqual(self.sut.get_module("base"), original)

    def test_update_cycle_rolls_back(self) -> None:
        """Verify a cycle introduced by an update is rejected without mutating the workspace."""
        self.sut.register_module(_module("first"))
        self.sut.register_module(_module("second", imports=("first",)))
        self.sut.check_workspace()
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.update.cycle_rollback] [slug:type_link_impl.inv.acyclic_dag]
            self.sut.update_module(_module("first", imports=("second",)))
        self.assertEqual(self.sut.get_module("first").imports, ())
        self.assertTrue(self.sut.is_module_checked("first"))

    def test_update_module_invalidates_dependents(self) -> None:  # [slug:type_link.update.ok]
        """Verify replacing a module marks it and its transitive dependents unchecked."""
        self.sut.register_module(_module("base", bindings=(_binding("value", _lit("Int")),)))
        self.sut.register_module(
            _module("middle", imports=("base",), bindings=(_binding("copy", _var("base.value")),))
        )
        self.sut.register_module(
            _module("leaf", imports=("middle",), bindings=(_binding("again", _var("middle.copy")),))
        )
        self.sut.check_workspace()
        updated = _module("base", bindings=(_binding("value", _lit("Bool")),))
        self.sut.update_module(updated)
        self.assertEqual(self.sut.get_module("base"), updated)
        self.assertFalse(self.sut.is_module_checked("base"))
        self.assertFalse(self.sut.is_module_checked("middle"))
        self.assertFalse(self.sut.is_module_checked("leaf"))

    def test_remove_unknown_module_raises(self) -> None:
        """Verify removing an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.remove.unknown]
            self.sut.remove_module("absent")

    def test_remove_imported_module_raises(self) -> None:
        """Verify removing a module that remains imported is rejected."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("consumer", imports=("base",)))
        with self.assertRaises(MissingImportError):  # [slug:type_link.remove.imported]
            self.sut.remove_module("base")

    def test_remove_module_clears_registration(self) -> None:  # [slug:type_link.remove.ok]
        """Verify a module with no remaining importers is removed."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("consumer", imports=("base",)))
        self.sut.remove_module("consumer")
        self.sut.remove_module("base")
        self.assertEqual(list(self.sut.module_ids()), [])

    def test_batch_removal_errors(self) -> None:
        """Verify unknown and still imported removals are rejected atomically."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(_module("consumer", imports=("base",)))
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.batch.removal_error]
            self.sut.apply_workspace_batch((), ("absent",))
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((), ("base",))
        self.assertEqual(sorted(self.sut.module_ids()), ["base", "consumer"])

    def test_batch_missing_import_raises(self) -> None:
        """Verify a batch whose resulting module has an unregistered import is rejected."""
        with self.assertRaises(MissingImportError):  # [slug:type_link.batch.missing_import]
            self.sut.apply_workspace_batch((_module("consumer", imports=("absent",)),))
        self.assertEqual(list(self.sut.module_ids()), [])

    def test_batch_cycle_raises(self) -> None:
        """Verify a batch introducing a dependency cycle is rejected."""
        upserts = (
            _module("left", imports=("right",)),
            _module("right", imports=("left",)),
        )
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link.batch.cycle]
            self.sut.apply_workspace_batch(upserts)
        self.assertEqual(list(self.sut.module_ids()), [])

    def test_batch_coherence_failure_is_atomic(self) -> None:
        """Verify a coherence failure leaves the previously certified workspace untouched."""
        stable = _module("stable", bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(stable)
        self.sut.check_workspace()
        broken = _module(
            "broken",
            traits=(
                _trait(
                    "Broken",
                    methods=(_method("run"), _method("run")),
                ),
            ),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.coherence_error] [slug:type_link_impl.batch.staged_atomicity]
            self.sut.apply_workspace_batch((broken,))
        self.assertEqual(list(self.sut.module_ids()), ["stable"])
        self.assertTrue(self.sut.is_module_checked("stable"))
        self.assertEqual(self.sut.query_binding_type("stable", "value"), _scheme((), _con("Int")))

    def test_batch_type_failure_is_atomic(self) -> None:
        """Verify a polymorphic type failure leaves the workspace untouched."""
        stable = _module("stable", bindings=(_binding("value", _lit("Bool")),))
        self.sut.register_module(stable)
        self.sut.check_workspace()
        broken = _module("broken", bindings=(_binding("bad", _app(_lit("Int"), _lit("Int"))),))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.batch.type_error] [slug:type_link_impl.batch.staged_atomicity]
            self.sut.apply_workspace_batch((broken,))
        self.assertEqual(list(self.sut.module_ids()), ["stable"])
        self.assertEqual(self.sut.query_binding_type("stable", "value"), _scheme((), _con("Bool")))

    def test_batch_commit_reports_checked_modules(self) -> None:  # [slug:type_link.batch.commit_ok]
        """Verify a successful batch atomically commits and reports every checked module."""
        report = self.sut.apply_workspace_batch(
            (
                _module("base", bindings=(_binding("value", _lit("Int")),)),
                _module("leaf", imports=("base",), bindings=(_binding("copy", _var("base.value")),)),
            )
        )
        self.assertEqual(report.checked_modules, ("base", "leaf"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 2)
        self.assertTrue(self.sut.is_module_checked("leaf"))

    def test_batch_empty_reports_certified_modules(self) -> None:  # [slug:type_link.batch.commit_ok]
        """Verify an empty batch re-checks nothing and reports certified modules as skipped."""
        self.sut.register_module(_module("base", bindings=(_binding("value", _lit("Int")),)))
        self.sut.register_module(
            _module("leaf", imports=("base",), bindings=(_binding("copy", _var("base.value")),))
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("base", "leaf"))
        self.assertEqual(report.total_bindings, 2)

    def test_batch_remove_and_upsert_resets_registration(self) -> None:  # [slug:type_link.batch.commit_ok]
        """Verify removing and re-upserting an identifier resets it as a fresh registration."""
        base = _module("base", bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(base)
        self.sut.register_module(
            _module("leaf", imports=("base",), bindings=(_binding("copy", _var("base.value")),))
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((base,), ("base",))
        self.assertEqual(report.checked_modules, ("base", "leaf"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(self.sut.recheck_count("base"), 1)

    def test_check_reports_checked_and_skipped(self) -> None:  # [slug:type_link.check.ok]
        """Verify a first check reports checked modules and produces principal binding types."""
        self.sut.register_module(_module("base", bindings=(_binding("value", _lit("Int")),)))
        self.sut.register_module(
            _module("leaf", imports=("base",), bindings=(_binding("copy", _var("base.value")),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "leaf"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 2)
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("leaf"), 1)
        second = self.sut.check_workspace()
        self.assertEqual(second.checked_modules, ())
        self.assertEqual(second.skipped_modules, ("base", "leaf"))

    def test_check_early_cutoff_skips_equivalent_dependents(self) -> None:  # [slug:type_link.check.early_cutoff] [slug:type_link_impl.check.early_cutoff]
        """Verify dependents are skipped when an updated export signature is unchanged."""
        self.sut.register_module(_module("base", bindings=(_binding("value", _lit("Int")),)))
        self.sut.register_module(
            _module("leaf", imports=("base",), bindings=(_binding("copy", _var("base.value")),))
        )
        self.sut.check_workspace()
        equivalent = _module(
            "base",
            bindings=(_binding("value", _app(_lam("x", _var("x")), _lit("Int"))),),
        )
        self.sut.update_module(equivalent)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base",))
        self.assertEqual(report.skipped_modules, ("leaf",))
        self.assertEqual(self.sut.recheck_count("base"), 2)
        self.assertEqual(self.sut.recheck_count("leaf"), 1)
        self.assertEqual(self.sut.query_binding_type("leaf", "copy"), _scheme((), _con("Int")))

    def test_check_rechecks_dependents_on_changed_signature(self) -> None:  # [slug:type_link.check.ok]
        """Verify dependents are re-checked when an upstream exported signature changes."""
        self.sut.register_module(_module("base", bindings=(_binding("value", _lit("Int")),)))
        self.sut.register_module(
            _module("leaf", imports=("base",), bindings=(_binding("copy", _var("base.value")),))
        )
        self.sut.check_workspace()
        changed = _module("base", bindings=(_binding("value", _lit("Bool")),))
        self.sut.update_module(changed)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "leaf"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(self.sut.recheck_count("leaf"), 2)
        self.assertEqual(self.sut.query_binding_type("leaf", "copy"), _scheme((), _con("Bool")))

    def test_check_batch_early_cutoff_skips_dependents(self) -> None:  # [slug:type_link_impl.check.early_cutoff]
        """Verify a batch update with an equivalent signature skips downstream dependents."""
        base = _module("base", bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(base)
        self.sut.register_module(
            _module("leaf", imports=("base",), bindings=(_binding("copy", _var("base.value")),))
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((base,))
        self.assertEqual(report.checked_modules, ("base",))
        self.assertEqual(report.skipped_modules, ("leaf",))

    def test_check_rolls_back_on_error(self) -> None:
        """Verify a failing check preserves previously certified snapshots and counters."""
        stable = _module("stable", bindings=(_binding("value", _lit("Int")),))
        self.sut.register_module(stable)
        self.sut.check_workspace()
        self.sut.register_module(_module("broken", bindings=(_binding("bad", _app(_lit("Int"), _lit("Int"))),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link_impl.check.rollback_on_error]
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("stable"))
        self.assertEqual(self.sut.recheck_count("stable"), 1)
        self.assertFalse(self.sut.is_module_checked("broken"))
        self.assertEqual(self.sut.recheck_count("broken"), 0)
        self.assertEqual(self.sut.query_binding_type("stable", "value"), _scheme((), _con("Int")))

    def test_check_unknown_trait_call_raises(self) -> None:
        """Verify calling a method on an invisible trait is rejected."""
        module = _module(
            "broken",
            bindings=(_binding("value", _call("Absent", "run", _lit("Int"))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            self.sut.check_workspace()

    def test_check_unknown_trait_method_raises(self) -> None:
        """Verify calling an undeclared trait method is rejected."""
        module = _module(
            "broken",
            traits=(_trait("Known", methods=(_method("run"),)),),
            bindings=(_binding("value", _call("Known", "absent", _lit("Int"))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            self.sut.check_workspace()

    def test_check_context_reduction_failure_raises(self) -> None:
        """Verify a concrete trait bound with no visible implementation is rejected."""
        module = _module(
            "broken",
            traits=(_trait("Known", methods=(_method("run"),)),),
            impls=(_impl("Known", _con("Int")),),
            bindings=(_binding("value", _call("Known", "run", _lit("Bool"))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            self.sut.check_workspace()

    def test_check_orphan_impl_raises(self) -> None:
        """Verify a foreign trait implementation without a local head is rejected."""
        self.sut.register_module(_module("base", traits=(_trait("Foreign"),)))
        module = _module(
            "broken",
            imports=("base",),
            impls=(_impl("Foreign", _con("Int")),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_overlapping_impls_raise(self) -> None:
        """Verify two visible implementations of a trait with unifiable heads are rejected."""
        module = _module(
            "broken",
            traits=(_trait("Shared"),),
            impls=(_impl("Shared", _con("Thing")), _impl("Shared", _con("Thing"))),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait] [slug:type_link_impl.inv.coherence]
            self.sut.check_workspace()

    def test_check_duplicate_trait_members_raise(self) -> None:
        """Verify duplicate trait method names are rejected."""
        module = _module(
            "broken",
            traits=(_trait("Broken", methods=(_method("run"), _method("run"))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_duplicate_assoc_types_raise(self) -> None:
        """Verify duplicate declared associated type names are rejected."""
        module = _module(
            "broken",
            traits=(_trait("Broken", assoc_types=("Item", "Item")),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_supertrait_cycle_raises(self) -> None:
        """Verify a trait supertrait cycle is rejected."""
        module = _module(
            "broken",
            traits=(
                _trait("First", supertraits=("Second",)),
                _trait("Second", supertraits=("First",)),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_missing_supertrait_impl_raises(self) -> None:
        """Verify an implementation missing a required supertrait implementation is rejected."""
        module = _module(
            "broken",
            type_decls=("Local",),
            traits=(
                _trait("Super"),
                _trait("Sub", supertraits=("Super",)),
            ),
            impls=(_impl("Sub", _con("Local")),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_unsatisfied_supertrait_bounds_raise(self) -> None:
        """Verify a supertrait implementation whose bounds are not entailed is rejected."""
        module = _module(
            "broken",
            type_decls=("Local",),
            traits=(
                _trait("Wanted"),
                _trait("Super"),
                _trait("Sub", supertraits=("Super",)),
            ),
            impls=(
                _impl("Super", _con("Local"), bounds=(_constraint("Wanted", _tvar("a")),)),
                _impl("Sub", _con("Local")),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_duplicate_assoc_bindings_raise(self) -> None:
        """Verify duplicate associated type bindings in one implementation are rejected."""
        module = _module(
            "broken",
            traits=(_trait("Mapped", assoc_types=("Item",)),),
            impls=(
                _impl(
                    "Mapped",
                    _tvar("a"),
                    assoc_bindings=(
                        ("Item", _con("Int")),
                        ("Item", _con("Bool")),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_duplicate_record_fields_raise(self) -> None:
        """Verify duplicate record literal field names are rejected."""
        module = _module(
            "broken",
            bindings=(
                _binding(
                    "value",
                    _record(("field", _lit("Int")), ("field", _lit("Bool"))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            self.sut.check_workspace()

    def test_check_duplicate_record_fields_in_signature_raise(self) -> None:
        """Verify duplicate record fields in a trait method signature are rejected."""
        duplicate = TRecord((("field", _con("Int")), ("field", _con("Bool"))))
        module = _module(
            "broken",
            traits=(_trait("Broken", methods=(_method("run", (), duplicate),)),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.duplicate_record_fields]
            self.sut.check_workspace()

    def test_check_unification_failure_raises(self) -> None:
        """Verify applying a non-function expression is rejected."""
        module = _module(
            "broken",
            bindings=(_binding("bad", _app(_lit("Int"), _lit("Int"))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_check_occurs_check_failure_raises(self) -> None:
        """Verify recursive type variable binding is rejected."""
        recursive = _lam("self", _app(_var("self"), _var("self")))
        module = _module("broken", bindings=(_binding("bad", recursive),))
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_check_value_restriction_raises(self) -> None:
        """Verify an expansive top-level expression retaining free variables is rejected."""
        module = _module(
            "broken",
            bindings=(
                _binding("identity", _lam("x", _var("x"))),
                _binding("bad", _app(_var("identity"), _var("identity"))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.value_restriction]
            self.sut.check_workspace()

    def test_check_scc_ambiguity_raises(self) -> None:
        """Verify mutually dependent bindings resolving to independent return types are rejected."""
        traits = (
            _trait(
                "Producer",
                methods=(_method("produce", (), _tvar("Result")),),
            ),
        )
        module = _module(
            "broken",
            traits=traits,
            bindings=(
                _binding("first", _call("Producer", "produce", _var("second"))),
                _binding("second", _call("Producer", "produce", _var("first"))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.scc_ambiguity]
            self.sut.check_workspace()

    def test_check_cyclic_bound_discharge_raises(self) -> None:
        """Verify recursive concrete constraint discharge exceeding the depth bound is rejected."""
        module = _module(
            "broken",
            traits=(_trait("Looping", methods=(_method("run"),)),),
            impls=(
                _impl(
                    "Looping",
                    _tvar("a"),
                    bounds=(_constraint("Looping", _tvar("a")),),
                ),
            ),
            bindings=(_binding("value", _call("Looping", "run", _lit("Int"))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.cyclic_bound_discharge]
            self.sut.check_workspace()

    def test_query_unknown_module_raises(self) -> None:
        """Verify querying a binding on an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.query.unknown_module]
            self.sut.query_binding_type("absent", "value")

    def test_query_unchecked_module_raises(self) -> None:
        """Verify querying a binding on an unchecked module is rejected."""
        self.sut.register_module(_module("base", bindings=(_binding("value", _lit("Int")),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            self.sut.query_binding_type("base", "value")

    def test_query_missing_binding_raises(self) -> None:
        """Verify querying a binding absent from a checked module is rejected."""
        self.sut.register_module(_module("base", bindings=(_binding("value", _lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link.query.missing_or_unchecked]
            self.sut.query_binding_type("base", "absent")

    def test_query_normalizes_principal_schemes(self) -> None:  # [slug:type_link.query.ok]
        """Verify queried schemes are alpha-normalized and records are canonically ordered."""
        self.sut.register_module(
            _module(
                "base",
                bindings=(
                    _binding("identity", _lam("x", _var("x"))),
                    _binding("mapper", _lam("y", _var("y"))),
                    _binding(
                        "pair",
                        _record(("second", _lit("Bool")), ("first", _lit("Int"))),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        expected_identity = _scheme(("a0",), _fun(_tvar("a0"), _tvar("a0")))
        self.assertEqual(self.sut.query_binding_type("base", "identity"), expected_identity)
        self.assertEqual(self.sut.query_binding_type("base", "mapper"), expected_identity)
        expected_pair = _scheme(
            (),
            TRecord((("first", _con("Int")), ("second", _con("Bool")))),
        )
        self.assertEqual(self.sut.query_binding_type("base", "pair"), expected_pair)

    def test_resolve_unknown_module_raises(self) -> None:
        """Verify resolving an implementation for an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link.resolve.unknown_module]
            self.sut.resolve_trait_impl("absent", "Trait", _con("Int"))

    def test_resolve_trait_impl_success(self) -> None:  # [slug:type_link.resolve.ok]
        """Verify the unique visible implementation whose head matches a target type is returned."""
        implementation = _impl("Boxed", _con("Box", _tvar("a")))
        module = _module(
            "base",
            type_decls=("Box",),
            traits=(_trait("Boxed"),),
            impls=(implementation,),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        resolved = self.sut.resolve_trait_impl(
            "base",
            "Boxed",
            _con("Box", _con("Int")),
        )
        self.assertEqual(resolved, implementation)

    def test_resolve_missing_trait_raises(self) -> None:
        """Verify resolving a trait that is not visible is rejected."""
        self.sut.register_module(_module("base", type_decls=("Box",)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            self.sut.resolve_trait_impl("base", "Absent", _con("Box"))

    def test_resolve_no_matching_impl_raises(self) -> None:
        """Verify resolving a target type with no matching implementation is rejected."""
        module = _module(
            "base",
            type_decls=("Box",),
            traits=(_trait("Boxed"),),
            impls=(_impl("Boxed", _con("Box")),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            self.sut.resolve_trait_impl("base", "Boxed", _con("Other"))

    def test_resolve_multiple_impls_raise(self) -> None:
        """Verify resolving ambiguous matching implementations is rejected."""
        module = _module(
            "base",
            traits=(_trait("Boxed"),),
            impls=(
                _impl("Boxed", _tvar("a")),
                _impl("Boxed", _con("Int")),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.resolve.error]
            self.sut.resolve_trait_impl("base", "Boxed", _con("Int"))

    def test_module_query_helpers(self) -> None:  # [slug:type_link.check.ok]
        """Verify helper queries report registration, checked state, and counters."""
        self.sut.register_module(_module("base", bindings=(_binding("value", _lit("Int")),)))
        self.sut.check_workspace()
        self.assertEqual(sorted(self.sut.module_ids()), ["base"])
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertFalse(self.sut.is_module_checked("absent"))
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.assertEqual(self.sut.recheck_count("absent"), 0)

    def test_inference_covers_language_constructs(self) -> None:  # [slug:type_link.check.ok]
        """Verify let bindings, records, field access, application, and imported lookups type check."""
        self.sut.register_module(
            _module(
                "base",
                bindings=(
                    _binding("seed", _lit("Int")),
                    _binding("identity", _lam("x", _var("x"))),
                    _binding("record_value", _record(("count", _lit("Int")), ("flag", _lit("Bool")))),
                ),
            )
        )
        self.sut.register_module(
            _module(
                "consumer",
                imports=("base",),
                bindings=(
                    _binding("qualified", _var("base.seed")),
                    _binding("first", _var("seed")),
                    _binding("applied", _app(_var("identity"), _var("seed"))),
                    _binding("projected", _field(_var("record_value"), "flag")),
                    _binding("local", _let("x", _lit("Str"), _var("x"))),
                    _binding("lambda", _lam("y", _app(_var("identity"), _var("y")))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("consumer", "qualified"), _scheme((), _con("Int")))
        self.assertEqual(self.sut.query_binding_type("consumer", "first"), _scheme((), _con("Int")))
        self.assertEqual(self.sut.query_binding_type("consumer", "applied"), _scheme((), _con("Int")))
        self.assertEqual(self.sut.query_binding_type("consumer", "projected"), _scheme((), _con("Bool")))
        self.assertEqual(self.sut.query_binding_type("consumer", "local"), _scheme((), _con("Str")))
        self.assertEqual(
            self.sut.query_binding_type("consumer", "lambda"),
            _scheme(("a0",), _fun(_tvar("a0"), _tvar("a0"))),
        )

    def test_first_matching_import_wins(self) -> None:  # [slug:type_link.check.ok]
        """Verify bare imported lookups use the first declared import that exports the name."""
        self.sut.register_module(_module("first", bindings=(_binding("shared", _lit("Int")),)))
        self.sut.register_module(_module("second", bindings=(_binding("shared", _lit("Bool")),)))
        self.sut.register_module(
            _module(
                "consumer",
                imports=("first", "second"),
                bindings=(_binding("picked", _var("shared")),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("consumer", "picked"), _scheme((), _con("Int")))

    def test_unknown_bare_binding_raises(self) -> None:
        """Verify referencing an unknown bare binding is rejected."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(
            _module("broken", imports=("base",), bindings=(_binding("value", _var("absent")),))
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_unknown_qualified_binding_raises(self) -> None:
        """Verify referencing a binding qualified by a non-imported module is rejected."""
        self.sut.register_module(_module("base"))
        self.sut.register_module(
            _module(
                "broken",
                imports=("base",),
                bindings=(_binding("value", _var("foreign.value")),),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_field_access_on_non_record_raises(self) -> None:
        """Verify projecting a field from a non-record type is rejected."""
        self.sut.register_module(
            _module("broken", bindings=(_binding("value", _field(_lit("Int"), "absent")),))
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_missing_record_field_raises(self) -> None:
        """Verify projecting a field absent from a record type is rejected."""
        self.sut.register_module(
            _module(
                "broken",
                bindings=(
                    _binding("value", _field(_record(("present", _lit("Int"))), "absent")),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_trait_method_call_and_projection(self) -> None:  # [slug:type_link.check.ok]
        """Verify trait dispatch, associated type projection, and constrained schemes."""
        traits = (
            _trait(
                "Container",
                assoc_types=("Item",),
                methods=(
                    MethodSig(
                        "first",
                        (),
                        TProj(_tvar("Self"), "Container", "Item"),
                    ),
                ),
            ),
        )
        impls = (
            _impl(
                "Container",
                _con("Holder"),
                assoc_bindings=(("Item", _fun(_con("Int"), _con("Str"))),),
            ),
        )
        module = _module(
            "base",
            type_decls=("Holder",),
            traits=traits,
            impls=impls,
            bindings=(
                _binding(
                    "extracted",
                    _call("Container", "first", _lit("Holder")),
                ),
                _binding(
                    "direct",
                    _app(
                        _call("Container", "first", _lit("Holder")),
                        _lit("Int"),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("base", "direct"), _scheme((), _con("Str")))

    def test_constrained_polymorphic_scheme(self) -> None:  # [slug:type_link.check.ok]
        """Verify residual trait bounds are retained on generalized schemes."""
        traits = (_trait("Render", methods=(_method("render", (), _con("Str")),)),)
        impls = (_impl("Render", _con("Int")),)
        module = _module(
            "base",
            traits=traits,
            impls=impls,
            bindings=(
                _binding(
                    "renderer",
                    _lam("value", _call("Render", "render", _var("value"))),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("base", "renderer"),
            _scheme(
                ("a0",),
                _fun(_tvar("a0"), _con("Str")),
                (_constraint("Render", _tvar("a0")),),
            ),
        )

    def test_supertrait_subsumed_constraints_are_dropped(self) -> None:  # [slug:type_link.check.ok]
        """Verify bounds subsumed by a stricter supertrait bound are reduced away."""
        traits = (
            _trait("Base", methods=(_method("base"),)),
            _trait("Derived", supertraits=("Base",), methods=(_method("derived"),)),
        )
        module = _module(
            "base",
            type_decls=("Local",),
            traits=traits,
            impls=(
                _impl("Base", _con("Local")),
                _impl("Derived", _con("Local")),
            ),
            bindings=(
                _binding(
                    "combined",
                    _lam(
                        "value",
                        _let(
                            "ignored",
                            _call("Derived", "derived", _var("value")),
                            _call("Base", "base", _var("value")),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("base", "combined")
        self.assertEqual(scheme.quantified, ("a0",))
        self.assertEqual(len(scheme.constraints), 1)

    def test_mutually_recursive_bindings_generalize(self) -> None:  # [slug:type_link.check.ok]
        """Verify a mutually dependent binding group shares monomorphic types before generalization."""
        module = _module(
            "base",
            bindings=(
                _binding("even", _lam("value", _app(_var("odd"), _var("value")))),
                _binding("odd", _lam("value", _app(_var("even"), _var("value")))),
                _binding("identity", _lam("x", _var("x"))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("base", "identity"),
            _scheme(("a0",), _fun(_tvar("a0"), _tvar("a0"))),
        )
        even = self.sut.query_binding_type("base", "even")
        self.assertEqual(len(even.quantified), 2)

    def test_parametric_impl_heads_match_one_way(self) -> None:  # [slug:type_link.check.ok]
        """Verify one-way pattern matching handles function, record, and projection heads."""
        traits = (
            _trait("Applied", methods=(_method("apply", (), _con("Str")),)),
            _trait("Holds", methods=(_method("hold"),)),
            _trait("Projected", methods=(_method("project"),)),
            _trait(
                "Producing",
                methods=(
                    MethodSig(
                        "produce",
                        (),
                        TProj(_con("Int"), "Projected", "Wrapped"),
                    ),
                ),
            ),
        )
        impls = (
            _impl("Applied", _fun(_tvar("a"), _tvar("a"))),
            _impl(
                "Holds",
                TRecord((("field", _tvar("a")),)),
                bounds=(_constraint("Applied", _tvar("a")),),
            ),
            _impl("Applied", _con("Int")),
            _impl("Applied", TProj(_tvar("a"), "Projected", "Wrapped")),
            _impl("Projected", TProj(_tvar("a"), "Unknown", "Wrapped")),
            _impl("Producing", _con("Int")),
        )
        module = _module(
            "base",
            traits=traits,
            impls=impls,
            bindings=(
                _binding("applied", _call("Applied", "apply", _lam("x", _var("x")))),
                _binding(
                    "held",
                    _call(
                        "Holds",
                        "hold",
                        _record(("field", _lit("Int"))),
                    ),
                ),
                _binding(
                    "projected",
                    _call(
                        "Applied",
                        "apply",
                        _call("Producing", "produce", _lit("Int")),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("base", "applied").body, _con("Str"))
        self.assertEqual(self.sut.query_binding_type("base", "held").body, _con("Int"))
        self.assertEqual(self.sut.query_binding_type("base", "projected").body, _con("Str"))

    def test_impl_bounds_discharged_recursively(self) -> None:  # [slug:type_link.check.ok]
        """Verify concrete bounds required by a matching implementation are discharged recursively."""
        traits = (
            _trait("Outer", methods=(_method("run"),)),
            _trait("Inner", methods=(_method("run"),)),
        )
        impls = (
            _impl("Inner", _con("Int")),
            _impl("Outer", _con("Int"), bounds=(_constraint("Inner", _con("Int")),)),
        )
        module = _module(
            "base",
            traits=traits,
            impls=impls,
            bindings=(_binding("value", _call("Outer", "run", _lit("Int"))),),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("base", "value"), _scheme((), _con("Int")))

    def test_self_recursive_binding_checks(self) -> None:  # [slug:type_link.check.ok]
        """Verify a self-recursive binding is checked as a mutually dependent singleton group."""
        module = _module(
            "base",
            bindings=(
                _binding(
                    "loop",
                    _lam("value", _app(_var("loop"), _var("value"))),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("base", "loop")
        self.assertEqual(len(scheme.quantified), 2)

    def test_method_dispatch_argument_shapes(self) -> None:  # [slug:type_link.check.ok]
        """Verify projection normalization, record arguments, and independent projections unify."""
        traits = (
            _trait(
                "Container",
                assoc_types=("Item",),
                methods=(
                    MethodSig(
                        "first",
                        (),
                        TProj(_tvar("Self"), "Container", "Item"),
                    ),
                ),
            ),
            _trait(
                "Consumer",
                methods=(
                    MethodSig("consume", (_con("Str"),), _con("Int")),
                    MethodSig(
                        "takeRecord",
                        (TRecord((("field", _con("Int")),)),),
                        _con("Int"),
                    ),
                    MethodSig(
                        "dual",
                        (TProj(_con("Int"), "Unknown", "A"),),
                        _con("Int"),
                    ),
                    MethodSig(
                        "functionParam",
                        (_fun(_con("Int"), _con("Str")),),
                        _con("Int"),
                    ),
                ),
            ),
            _trait(
                "Producer",
                methods=(
                    MethodSig(
                        "mask",
                        (),
                        TProj(_con("Int"), "Unknown", "A"),
                    ),
                ),
            ),
        )
        impls = (
            _impl(
                "Container",
                _con("Holder"),
                assoc_bindings=(("Item", _con("Str")),),
            ),
            _impl("Consumer", _con("Int")),
            _impl("Producer", _con("Int")),
        )
        module = _module(
            "base",
            type_decls=("Holder",),
            traits=traits,
            impls=impls,
            bindings=(
                _binding(
                    "consumed",
                    _call(
                        "Consumer",
                        "consume",
                        _lit("Int"),
                        _call("Container", "first", _lit("Holder")),
                    ),
                ),
                _binding(
                    "taken",
                    _call(
                        "Consumer",
                        "takeRecord",
                        _lit("Int"),
                        _record(("field", _lit("Int"))),
                    ),
                ),
                _binding(
                    "dual",
                    _call(
                        "Consumer",
                        "dual",
                        _lit("Int"),
                        _call("Producer", "mask", _lit("Int")),
                    ),
                ),
                _binding(
                    "functionArg",
                    _call(
                        "Consumer",
                        "functionParam",
                        _lit("Int"),
                        _lam("x", _lit("Str")),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("base", "consumed"), _scheme((), _con("Int")))
        self.assertEqual(self.sut.query_binding_type("base", "taken"), _scheme((), _con("Int")))
        self.assertEqual(self.sut.query_binding_type("base", "dual"), _scheme((), _con("Int")))
        self.assertEqual(self.sut.query_binding_type("base", "functionArg"), _scheme((), _con("Int")))

    def test_record_impl_head_mismatch_raises(self) -> None:
        """Verify a record receiver whose field shape differs from every implementation is rejected."""
        module = _module(
            "broken",
            traits=(
                _trait(
                    "Holds",
                    methods=(_method("hold"),),
                ),
            ),
            impls=(
                _impl(
                    "Holds",
                    TRecord((("field", _tvar("a")),)),
                ),
            ),
            bindings=(
                _binding(
                    "value",
                    _call(
                        "Holds",
                        "hold",
                        _record(("other", _lit("Int"))),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            self.sut.check_workspace()

    def test_record_argument_shape_mismatch_raises(self) -> None:
        """Verify passing a record with a different field set than a method parameter is rejected."""
        module = _module(
            "broken",
            traits=(
                _trait(
                    "Takes",
                    methods=(
                        MethodSig(
                            "take",
                            (TRecord((("field", _con("Int")),)),),
                            _con("Int"),
                        ),
                    ),
                ),
            ),
            impls=(_impl("Takes", _con("Int")),),
            bindings=(
                _binding(
                    "value",
                    _call("Takes", "take", _lit("Int"), _record(("other", _lit("Int")))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_projection_name_mismatch_raises(self) -> None:
        """Verify unifying projections over different associated types is rejected."""
        traits = (
            _trait(
                "Consumer",
                methods=(
                    MethodSig(
                        "dual",
                        (TProj(_con("Int"), "Unknown", "A"),),
                        _con("Int"),
                    ),
                ),
            ),
            _trait(
                "Producer",
                methods=(
                    MethodSig(
                        "mask",
                        (),
                        TProj(_con("Int"), "Unknown", "B"),
                    ),
                ),
            ),
        )
        module = _module(
            "broken",
            traits=traits,
            impls=(
                _impl("Consumer", _con("Int")),
                _impl("Producer", _con("Int")),
            ),
            bindings=(
                _binding(
                    "value",
                    _call(
                        "Consumer",
                        "dual",
                        _lit("Int"),
                        _call("Producer", "mask", _lit("Int")),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_parametric_constructor_heads_match(self) -> None:  # [slug:type_link.check.ok]
        """Verify parameterized implementation heads match targets with type arguments."""
        traits = (
            _trait(
                "Wrapper",
                methods=(
                    MethodSig(
                        "wrap",
                        (),
                        _con("Box", _tvar("Self")),
                    ),
                ),
            ),
            _trait("Applied", methods=(_method("apply", (), _con("Str")),)),
        )
        impls = (
            _impl("Wrapper", _con("Int")),
            _impl("Applied", _con("Box", _tvar("a"))),
        )
        module = _module(
            "base",
            traits=traits,
            impls=impls,
            bindings=(
                _binding("wrapped", _call("Wrapper", "wrap", _lit("Int"))),
                _binding("applied", _call("Applied", "apply", _var("wrapped"))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("base", "applied"), _scheme((), _con("Str")))

    def test_recursive_occurrence_through_record_raises(self) -> None:
        """Verify recursive type variables nested in a record are rejected."""
        module = _module(
            "broken",
            bindings=(
                _binding(
                    "bad",
                    _lam("x", _app(_field(_var("x"), "field"), _var("x"))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_recursive_occurrence_through_constructor_raises(self) -> None:
        """Verify recursive type variables nested in a type constructor are rejected."""
        module = _module(
            "broken",
            traits=(
                _trait(
                    "Wrapper",
                    methods=(
                        MethodSig(
                            "wrap",
                            (),
                            _con("Box", _tvar("Self")),
                        ),
                    ),
                ),
            ),
            bindings=(
                _binding(
                    "bad",
                    _lam("x", _app(_var("x"), _call("Wrapper", "wrap", _var("x")))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_recursive_occurrence_through_projection_raises(self) -> None:
        """Verify recursive type variables nested in a projection are rejected."""
        module = _module(
            "broken",
            traits=(
                _trait(
                    "Container",
                    assoc_types=("Item",),
                    methods=(
                        MethodSig(
                            "first",
                            (),
                            TProj(_tvar("Self"), "Container", "Item"),
                        ),
                    ),
                ),
            ),
            bindings=(
                _binding(
                    "bad",
                    _lam("x", _app(_var("x"), _call("Container", "first", _var("x")))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.type_error]
            self.sut.check_workspace()

    def test_resolve_record_impl_head(self) -> None:  # [slug:type_link.resolve.ok]
        """Verify resolution freshens and matches a record-shaped implementation head."""
        implementation = _impl("Holds", TRecord((("field", _tvar("a")),)))
        module = _module(
            "base",
            traits=(_trait("Holds"),),
            impls=(implementation,),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        resolved = self.sut.resolve_trait_impl(
            "base",
            "Holds",
            TRecord((("field", _con("Int")),)),
        )
        self.assertEqual(resolved, implementation)

    def test_supertrait_graph_reuses_completed_nodes(self) -> None:  # [slug:type_link.check.ok]
        """Verify a diamond supertrait graph and undeclared supertrait references are accepted."""
        module = _module(
            "base",
            traits=(
                _trait("Shared"),
                _trait("Left", supertraits=("Shared", "Absent")),
                _trait("Right", supertraits=("Shared",)),
                _trait("Top", supertraits=("Left", "Right")),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("base"))

    def test_impl_of_unknown_trait_raises(self) -> None:
        """Verify an implementation naming an undeclared trait is rejected."""
        module = _module(
            "broken",
            type_decls=("Local",),
            impls=(_impl("Ghost", _con("Local")),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.coherence_error]
            self.sut.check_workspace()

    def test_supertrait_bounds_entailed_by_implementation_bounds(self) -> None:  # [slug:type_link.check.ok]
        """Verify supplied implementation bounds satisfy the required supertrait bounds."""
        module = _module(
            "base",
            type_decls=("Local",),
            traits=(
                _trait("Wanted"),
                _trait("Other"),
                _trait("Super"),
                _trait("Sub", supertraits=("Super",)),
            ),
            impls=(
                _impl("Super", _con("Local"), bounds=(_constraint("Wanted", _con("Int")),)),
                _impl(
                    "Sub",
                    _con("Local"),
                    bounds=(
                        _constraint("Other", _con("Int")),
                        _constraint("Wanted", _con("Int")),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("base"))

    def test_supertrait_bounds_entailed_through_head_matching(self) -> None:
        """Verify supertrait bounds are matched after applying implementation head bindings."""
        module = _module(
            "base",
            type_decls=("Box",),
            traits=(
                _trait("Wanted"),
                _trait("Super"),
                _trait("Sub", supertraits=("Super",)),
            ),
            impls=(
                _impl("Super", _con("Box", _tvar("a")), bounds=(_constraint("Wanted", _tvar("a")),)),
                _impl("Sub", _con("Box", _con("Int")), bounds=(_constraint("Wanted", _con("Int")),)),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()  # [slug:type_link.check.ok]
        self.assertTrue(self.sut.is_module_checked("base"))

    def test_supertrait_bounds_mismatch_raises(self) -> None:
        """Verify supertrait bounds with incompatible targets are rejected."""
        module = _module(
            "broken",
            type_decls=("Local",),
            traits=(
                _trait("Wanted"),
                _trait("Super"),
                _trait("Sub", supertraits=("Super",)),
            ),
            impls=(
                _impl("Super", _con("Local"), bounds=(_constraint("Wanted", _con("Int")),)),
                _impl("Sub", _con("Local"), bounds=(_constraint("Wanted", _con("Bool")),)),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_group_constraints_are_deduplicated(self) -> None:  # [slug:type_link.check.ok]
        """Verify duplicate residual trait bounds on one variable collapse into a single bound."""
        module = _module(
            "base",
            traits=(_trait("Render", methods=(_method("render", (), _con("Str")),)),),
            impls=(_impl("Render", _con("Int")),),
            bindings=(
                _binding(
                    "renderer",
                    _lam(
                        "value",
                        _let(
                            "first",
                            _call("Render", "render", _var("value")),
                            _call("Render", "render", _var("value")),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("base", "renderer")
        self.assertEqual(scheme.quantified, ("a0",))
        self.assertEqual(scheme.constraints, (_constraint("Render", _tvar("a0")),))

    def test_residual_bound_on_unbound_implementation_variable(self) -> None:  # [slug:type_link.check.ok]
        """Verify residual bounds over unbound implementation variables discharge without error."""
        module = _module(
            "base",
            traits=(
                _trait("Outer", methods=(_method("run"),)),
                _trait("Wanted"),
            ),
            impls=(
                _impl(
                    "Outer",
                    _tvar("a"),
                    bounds=(_constraint("Wanted", _tvar("z")),),
                ),
            ),
            bindings=(_binding("value", _call("Outer", "run", _lit("Int"))),),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(self.sut.query_binding_type("base", "value"), _scheme((), _con("Int")))

    def test_instantiation_copies_scheme_constraints(self) -> None:  # [slug:type_link.check.ok]
        """Verify instantiating an imported constrained scheme preserves its trait bounds."""
        self.sut.register_module(
            _module(
                "provider",
                traits=(_trait("Render", methods=(_method("render", (), _con("Str")),)),),
                impls=(_impl("Render", _con("Int")),),
                bindings=(
                    _binding(
                        "renderer",
                        _lam("value", _call("Render", "render", _var("value"))),
                    ),
                ),
            )
        )
        self.sut.register_module(
            _module(
                "client",
                imports=("provider",),
                bindings=(_binding("copied", _var("provider.renderer")),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("client", "copied"),
            _scheme(
                ("a0",),
                _fun(_tvar("a0"), _con("Str")),
                (_constraint("Render", _tvar("a0")),),
            ),
        )

    def test_field_access_on_type_variable_binds_record(self) -> None:  # [slug:type_link.check.ok]
        """Verify projecting from an unknown type variable binds a single-field record type."""
        module = _module(
            "base",
            bindings=(
                _binding("accessor", _lam("value", _field(_var("value"), "field"))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("base", "accessor"),
            _scheme(
                ("a0",),
                _fun(TRecord((("field", _tvar("a0")),)), _tvar("a0")),
            ),
        )


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T19:01:58Z
# LAST_CHANGED: 2026-11-22T19:01:58Z
# CHANGES:
# - [2026-11-22T19:01:58Z] [kind:behavior] [Lines: NEW] Delta: Updated +102 (_var, _lit, _lam, _app)
# COVERAGE_AUDIT: 2026-11-22T19:01:58Z
# QA_AUDIT: 2026-11-22T19:01:58Z
# TEST_REQ_AUDIT: 2026-11-22T19:01:58Z
# --- END AUTOFAB METADATA ---

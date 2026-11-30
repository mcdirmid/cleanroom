"""Unit tests for incremental Hindley-Milner type checking and linking."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase
from type_link_old.lib_a import type_link_old
from type_link_old.lib_a import type_link_old_impl


def scalar(kind: str) -> type_link_old.Expr:
    return type_link_old.Lit(kind)


def var(name: str) -> type_link_old.Expr:
    return type_link_old.Var(name)


def lam(param: str, body: type_link_old.Expr) -> type_link_old.Expr:
    return type_link_old.Lam(param, body)


def app(func: type_link_old.Expr, argument: type_link_old.Expr) -> type_link_old.Expr:
    return type_link_old.App(func, argument)


def record(*fields: tuple[str, type_link_old.Expr]) -> type_link_old.Expr:
    return type_link_old.Record(tuple(fields))


def access(target: type_link_old.Expr, field_name: str) -> type_link_old.Expr:
    return type_link_old.FieldAccess(target, field_name)


def call(
    trait_name: str,
    method_name: str,
    receiver: type_link_old.Expr,
    *args: type_link_old.Expr,
) -> type_link_old.Expr:
    return type_link_old.TraitMethodCall(trait_name, method_name, receiver, args)


def bind(name: str, expr: type_link_old.Expr) -> type_link_old.BindingDef:
    return type_link_old.BindingDef(name, expr)


def method(
    name: str,
    params: tuple[type_link_old.TypeTerm, ...],
    ret: type_link_old.TypeTerm,
) -> type_link_old.MethodSig:
    return type_link_old.MethodSig(name, params, ret)


def trait(
    name: str,
    *,
    type_param: str = "a",
    supertraits: tuple[str, ...] = (),
    methods: tuple[type_link_old.MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
) -> type_link_old.TraitDef:
    return type_link_old.TraitDef(
        name=name,
        type_param=type_param,
        supertraits=supertraits,
        methods=methods,
        assoc_types=assoc_types,
    )


def impl(
    trait_name: str,
    head: type_link_old.TypeTerm,
    *,
    bounds: tuple[type_link_old.TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, type_link_old.TypeTerm], ...] = (),
) -> type_link_old.TraitImpl:
    return type_link_old.TraitImpl(trait_name, head, bounds, assoc_bindings)


def mod(
    module_id: str,
    *,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[type_link_old.TraitDef, ...] = (),
    impls: tuple[type_link_old.TraitImpl, ...] = (),
    bindings: tuple[type_link_old.BindingDef, ...] = (),
) -> type_link_old.ModuleDef:
    return type_link_old.ModuleDef(
        module_id=module_id,
        imports=imports,
        type_decls=type_decls,
        traits=traits,
        impls=impls,
        bindings=bindings,
    )


def duplicate_record() -> type_link_old.TypeTerm:
    return type_link_old.TRecord(
        (("value", type_link_old.TCon("Int")), ("value", type_link_old.TCon("Bool")))
    )


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit tests for the incremental type linker implementation."""

    target = type_link_old_impl.TypeLinkerImpl

    def test_register_module_records_unchecked(self) -> None:  # [slug:type_link_old.register.ok] [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_init_state]
        """Verify registering a module records it unchecked with a zero re-check count."""
        module = mod("alpha")
        self.sut.register_module(module)
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha"])
        self.assertIs(self.sut.get_module("alpha"), module)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    def test_register_duplicate_module_raises(self) -> None:  # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.duplicate_module]
        """Verify a rejected duplicate registration leaves the certified module untouched."""
        original = mod("alpha", bindings=(bind("value", scalar("Int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.DuplicateModuleError) as raised:
            self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Bool")),)))
        self.assertTrue(str(raised.exception))
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha"])
        self.assertIs(self.sut.get_module("alpha"), original)
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value").body, type_link_old.TCon("Int")
        )

    def test_register_self_import_raises(self) -> None:  # [slug:type_link_old.register.self_cycle] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old.self_import] [slug:edge.type_link_old_impl.invariant_dag]
        """Verify a module that imports itself is rejected with a single-element cycle."""
        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as raised:
            self.sut.register_module(mod("alpha", imports=("alpha",)))
        self.assertEqual(raised.exception.cycle, ("alpha",))

    def test_register_missing_import_raises(self) -> None:  # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.import_mix]
        """Verify a mixed registered/unregistered import tuple is rejected wholesale."""
        self.sut.register_module(mod("dep"))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.register_module(mod("alpha", imports=("dep", "absent")))
        self.assertEqual(sorted(self.sut.module_ids()), ["dep"])

    def test_register_duplicate_import_definition_permitted(self) -> None:
        """Verify duplicate registered import entries are permitted."""
        self.sut.register_module(mod("dep"))
        self.sut.register_module(mod("alpha", imports=("dep", "dep")))
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha", "dep"])

    def test_register_preserves_existing_checked_modules(self) -> None:  # [slug:edge.type_link_old_impl.register_preserves_certified]
        """Verify registering another module leaves certified modules untouched."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        self.sut.register_module(mod("beta", imports=("alpha",)))
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertFalse(self.sut.is_module_checked("beta"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_update_unknown_module_raises(self) -> None:  # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown]
        """Verify updating an unregistered identifier leaves registered and certified state intact."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.update_module(mod("absent"))
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha"])
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_update_missing_import_raises(self) -> None:  # [slug:type_link_old.update.missing_import]
        """Verify updating a module with an unknown import is rejected."""
        self.sut.register_module(mod("alpha"))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.update_module(mod("alpha", imports=("absent",)))

    def test_update_cycle_rolls_back(self) -> None:  # [slug:type_link_old.update.cycle_rollback] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old.update_cycle_rollback]
        """Verify an update that introduces a cycle preserves definition, certification, and count."""
        original = mod("alpha", bindings=(bind("value", scalar("Int")),))
        self.sut.register_module(original)
        self.sut.register_module(mod("beta", imports=("alpha",)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.update_module(mod("alpha", imports=("beta",)))
        self.assertIs(self.sut.get_module("alpha"), original)
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value").body, type_link_old.TCon("Int")
        )
        retried = self.sut.check_workspace()
        self.assertEqual(retried.checked_modules, ())

    def test_update_self_import_reports_single_module_cycle(self) -> None:  # [slug:type_link_old.update.cycle_rollback]
        """Verify an update introducing a self-import reports that module alone in the cycle."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as raised:
            self.sut.update_module(mod("alpha", imports=("alpha",)))
        self.assertEqual(raised.exception.cycle, ("alpha",))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_update_missing_import_preserves_certified_state(self) -> None:  # [slug:type_link_old.update.missing_import] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old.update_missing_import] [slug:edge.type_link_old_impl.update_preserve_on_error]
        """Verify a rejected missing-import update leaves the prior certified module intact."""
        original = mod("alpha", bindings=(bind("value", scalar("Int")),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.update_module(mod("alpha", imports=("absent",), bindings=(bind("value", scalar("Bool")),)))
        self.assertIs(self.sut.get_module("alpha"), original)
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())

    def test_update_marks_module_and_dependents_unchecked(self) -> None:  # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_invalidation] [slug:edge.type_link_old_impl.update_invalidates_dependents]
        """Verify a mid-chain update invalidates dependents but spares independent modules."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("value")),))
        )
        self.sut.register_module(mod("gamma", bindings=(bind("own", scalar("Bool")),)))
        self.sut.check_workspace()
        self.sut.update_module(mod("alpha", bindings=(bind("value", scalar("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertFalse(self.sut.is_module_checked("beta"))
        self.assertTrue(self.sut.is_module_checked("gamma"))
        self.assertEqual(self.sut.recheck_count("gamma"), 1)
        self.assertEqual(
            self.sut.query_binding_type("gamma", "own").body, type_link_old.TCon("Bool")
        )

    def test_update_dependent_rechecked_after_signature_change(self) -> None:  # [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.cutoff_changed_signature]
        """Verify a dependent is re-checked when the updated signature digest changes."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("value")),))
        )
        self.sut.register_module(mod("gamma"))
        self.sut.check_workspace()
        self.sut.update_module(mod("alpha", bindings=(bind("value", scalar("Bool")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    def test_remove_unknown_module_raises(self) -> None:  # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown]
        """Verify removing an unregistered module mutates no registered or certified state."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.remove_module("absent")
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha"])
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_remove_imported_module_raises(self) -> None:  # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported]
        """Verify removing a transitively imported module is rejected."""
        self.sut.register_module(mod("base"))
        self.sut.register_module(mod("middle", imports=("base",)))
        self.sut.register_module(mod("top", imports=("middle",)))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.remove_module("base")
        self.assertIn("base", self.sut.module_ids())

    def test_remove_registered_module(self) -> None:  # [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_ok] [slug:edge.type_link_old_impl.remove_clears_state]
        """Verify removing an unimported registered module clears its state."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        self.sut.remove_module("alpha")
        self.assertEqual(sorted(self.sut.module_ids()), [])
        self.sut.register_module(mod("alpha"))
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)

    def test_check_workspace_checks_dependency_first(self) -> None:  # [slug:type_link_old.check.ok] [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old.check_order] [slug:edge.type_link_old_impl.check_topological_order]
        """Verify checking visits dependencies first and reports checked bindings."""
        self.sut.register_module(mod("alpha", bindings=(bind("identity", lam("x", var("x"))),)))
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("identity")),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 2)
        self.assertTrue(self.sut.is_module_checked("beta"))

    def test_check_workspace_skips_certified_modules_on_second_pass(self) -> None:  # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.recheck_counters]
        """Verify a second pass re-checks nothing and reports every module as skipped."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("alpha",))
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_check_workspace_early_cutoff_skips_unchanged_descendants(self) -> None:  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old.early_cutoff] [slug:edge.type_link_old_impl.cutoff_equivalent_digest] [slug:edge.type_link_old_impl.query_after_skip]
        """Verify an equivalent updated module does not re-check its descendants."""
        self.sut.register_module(mod("alpha", bindings=(bind("identity", lam("x", var("x"))),)))
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("identity")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(mod("alpha", bindings=(bind("identity", lam("x", var("x"))),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertTrue(self.sut.is_module_checked("beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 1)
        self.assertEqual(
            self.sut.query_binding_type("beta", "alias").body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
        )

    def test_check_workspace_rolls_back_on_coherence_error(self) -> None:  # [slug:type_link_old.check.coherence_error] [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_rollback_on_error]
        """Verify a later failure in the same pass leaves earlier modules uncertified."""
        repeated = method("run", (), type_link_old.TCon("Int"))
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.register_module(
            mod("beta", traits=(trait("Alpha", methods=(repeated, repeated)),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "value")
        self.sut.update_module(mod("beta"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    def test_infer_record_and_field_access(self) -> None:
        """Verify record construction and field projection infer structural types."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind("packed", record(("left", scalar("Int")), ("right", scalar("Bool")))),
                    bind("left_value", access(var("packed"), "left")),
                ),
            )
        )
        self.sut.check_workspace()
        packed = self.sut.query_binding_type("alpha", "packed")
        self.assertEqual(
            packed.body,
            type_link_old.TRecord(
                (("left", type_link_old.TCon("Int")), ("right", type_link_old.TCon("Bool")))
            ),
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "left_value").body, type_link_old.TCon("Int")
        )

    def test_infer_let_generalization_and_application(self) -> None:
        """Verify let-bound values generalize and apply to arguments."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind(
                        "chosen",
                        type_link_old.Let(
                            "identity",
                            lam("x", var("x")),
                            app(var("identity"), scalar("Int")),
                        ),
                    ),
                    bind(
                        "eager",
                        type_link_old.Let(
                            "value",
                            app(lam("x", var("x")), scalar("Int")),
                            var("value"),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "chosen").body, type_link_old.TCon("Int")
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "eager").body, type_link_old.TCon("Int")
        )

    def test_infer_field_access_on_type_variable(self) -> None:
        """Verify field access on an abstract type variable refines it to a record type."""
        self.sut.register_module(
            mod("alpha", bindings=(bind("project", lam("row", access(var("row"), "name"))),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "project")
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(
                type_link_old.TRecord((("name", type_link_old.TVar("t0")),)), type_link_old.TVar("t0")
            ),
        )

    def test_infer_trait_method_call(self) -> None:
        """Verify trait method dispatch constrains its receiver and returns the signature type."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show", methods=(method("render", (), type_link_old.TVar("a")),)),),
                impls=(impl("Show", type_link_old.TCon("Int")),),
                bindings=(bind("rendered", call("Show", "render", scalar("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "rendered").body, type_link_old.TCon("Int")
        )

    def test_infer_trait_method_call_with_arguments(self) -> None:
        """Verify trait method arguments unify with the declared parameter types."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait(
                        "Combine",
                        methods=(
                            method(
                                "combine",
                                (type_link_old.TVar("a"), type_link_old.TVar("a")),
                                type_link_old.TVar("a"),
                            ),
                        ),
                    ),
                ),
                impls=(impl("Combine", type_link_old.TCon("Int")),),
                bindings=(
                    bind("combined", call("Combine", "combine", scalar("Int"), scalar("Int"), scalar("Int"))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "combined").body, type_link_old.TCon("Int")
        )

    def test_infer_projection_return_type(self) -> None:
        """Verify an associated type projection is preserved in an inferred signature."""
        projection = type_link_old.TProj(type_link_old.TCon("Int"), "Assoc", "Out")
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Assoc", methods=(method("out", (), projection),)),),
                impls=(impl("Assoc", type_link_old.TCon("Int")),),
                bindings=(bind("projected", call("Assoc", "out", scalar("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "projected").body, projection
        )

    def test_infer_qualified_imported_binding(self) -> None:
        """Verify a module-qualified reference resolves against a direct import."""
        self.sut.register_module(mod("alpha", bindings=(bind("shared", scalar("Int")),)))
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("remote", var("alpha.shared")),))
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("beta", "remote").body, type_link_old.TCon("Int")
        )

    def test_unbound_variable_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify referencing an unbound binding raises a type check error."""
        self.sut.register_module(mod("alpha", bindings=(bind("bad", var("missing")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unknown_qualified_module_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify a qualified reference through a non-imported module is rejected."""
        self.sut.register_module(mod("alpha", bindings=(bind("bad", var("absent.shared")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_unknown_qualified_binding_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify a qualified reference to an absent imported binding is rejected."""
        self.sut.register_module(mod("alpha", bindings=(bind("shared", scalar("Int")),)))
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("bad", var("alpha.missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_application_mismatch_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify applying a non-function expression raises a type check error."""
        self.sut.register_module(
            mod("alpha", bindings=(bind("bad", app(scalar("Int"), scalar("Int"))),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_record_duplicate_fields_raise(self) -> None:  # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.record_duplicate_fields]
        """Verify a record literal with duplicate field names is rejected."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind("bad", record(("value", scalar("Int")), ("value", scalar("Bool")))),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_non_record_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify projecting a field from a non-record expression is rejected."""
        self.sut.register_module(
            mod("alpha", bindings=(bind("bad", access(scalar("Int"), "value")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_field_access_missing_field_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify projecting an absent record field is rejected."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind("bad", access(record(("present", scalar("Int"))), "absent")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_trait_method_unknown_trait_raises(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify dispatching to an invisible trait raises a coherence error."""
        self.sut.register_module(
            mod("alpha", bindings=(bind("bad", call("Ghost", "run", scalar("Int"))),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_method_unknown_method_raises(self) -> None:  # [slug:type_link_old.check.coherence_error]
        """Verify dispatching to an undeclared trait method raises a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                bindings=(bind("bad", call("Show", "render", scalar("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_method_arity_mismatch_raises(self) -> None:  # [slug:type_link_old.check.type_error]
        """Verify a trait method applied to the wrong number of arguments is rejected."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait(
                        "Combine",
                        methods=(
                            method("combine", (type_link_old.TVar("a"),), type_link_old.TVar("a")),
                        ),
                    ),
                ),
                bindings=(bind("bad", call("Combine", "combine", scalar("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_value_restriction_raises(self) -> None:  # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.value_restriction]
        """Verify an expansive top-level binding retaining free variables is rejected."""
        self.sut.register_module(mod("alpha", bindings=(bind("identity", lam("x", var("x"))),)))
        self.sut.register_module(
            mod(
                "beta",
                imports=("alpha",),
                bindings=(bind("expansive", app(var("identity"), var("identity"))),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_ambiguous_constraint_raises(self) -> None:  # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.scc_ambiguous_constraint]
        """Verify a retained constraint on a variable absent from the body is rejected."""
        ambiguous = lam(
            "argument",
            type_link_old.Let(
                "boxed",
                lam("inner", var("inner")),
                app(lam("ignored", scalar("Int")), call("Pack", "pack", var("boxed"))),
            ),
        )
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Pack", methods=(method("pack", (), type_link_old.TVar("a")),)),),
                bindings=(bind("bad", ambiguous),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_supertrait_cycle_raises(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old_impl.invariant_coherence] [slug:edge.type_link_old.supertrait_chain]
        """Verify a cycle among supertrait declarations raises a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("First", supertraits=("Second",)),
                    trait("Second", supertraits=("First",)),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_trait_method_raises(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify duplicate trait method declarations raise a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait(
                        "Show",
                        methods=(
                            method("render", (), type_link_old.TCon("Int")),
                            method("render", (), type_link_old.TCon("Int")),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_duplicate_associated_type_raises(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify duplicate associated type declarations raise a coherence error."""
        self.sut.register_module(
            mod("alpha", traits=(trait("Show", assoc_types=("Out", "Out")),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_unknown_supertrait_declaration_passes(self) -> None:
        """Verify a declared supertrait without a local definition does not fail checking."""
        self.sut.register_module(
            mod("alpha", traits=(trait("Child", supertraits=("Parent",)),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_undeclared_trait_impl_raises(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.orphan_rule]
        """Verify an implementation of an invisible trait raises a coherence error."""
        self.sut.register_module(mod("alpha", impls=(impl("Ghost", type_link_old.TCon("Int")),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_overlapping_impl_heads_raise(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.overlap_duplicates]
        """Verify two unifiable implementation heads for one trait raise a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl("Show", type_link_old.TCon("Box", (type_link_old.TVar("x"),))),
                    impl("Show", type_link_old.TCon("Box", (type_link_old.TCon("Int"),))),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_disjoint_impl_heads_pass(self) -> None:
        """Verify implementations with disjoint heads are certified."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show", assoc_types=("Out",)),),
                impls=(
                    impl("Show", type_link_old.TCon("Int"), assoc_bindings=(("Out", type_link_old.TCon("Int")),)),
                    impl("Show", type_link_old.TCon("Bool")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_bounded_supertrait_entailment_passes(self) -> None:  # [slug:type_link_old.check.ok]
        """Verify supertrait bounds entailed through intermediate traits are accepted."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Parent"),
                    trait("Middle", supertraits=("Parent",)),
                    trait("Child", supertraits=("Parent",)),
                ),
                impls=(
                    impl(
                        "Child",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Middle", type_link_old.TCon("Int")),),
                    ),
                    impl("Middle", type_link_old.TCon("Int")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_declared_supertraits_entailed_by_own_trait(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify an impl satisfies its declared supertraits through its own trait."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Parent"), trait("Child", supertraits=("Parent",))),
                impls=(impl("Child", type_link_old.TCon("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_impl_head_duplicate_fields_raise(self) -> None:  # [slug:type_link_old.check.duplicate_record_fields]
        """Verify duplicate record fields in an implementation head raise a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(impl("Show", type_link_old.TCon("Box", (duplicate_record(),))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_duplicate_fields_raise(self) -> None:  # [slug:type_link_old.check.duplicate_record_fields]
        """Verify duplicate record fields in an implementation bound raise a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl(
                        "Show",
                        type_link_old.TCon("Int"),
                        bounds=(
                            type_link_old.TraitConstraint(
                                "Show",
                                type_link_old.TFun(duplicate_record(), type_link_old.TCon("Int")),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_assoc_duplicate_fields_raise(self) -> None:  # [slug:type_link_old.check.duplicate_record_fields]
        """Verify duplicate record fields in an associated binding raise a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl("Show", type_link_old.TCon("Int"), assoc_bindings=(("Out", duplicate_record()),)),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_trait_signature_duplicate_fields_raise(self) -> None:  # [slug:type_link_old.check.duplicate_record_fields]
        """Verify duplicate record fields in a trait method signature raise a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait(
                        "Show",
                        methods=(
                            method(
                                "render",
                                (type_link_old.TFun(duplicate_record(), type_link_old.TCon("Int")),),
                                type_link_old.TCon("Int"),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_projection_signature_duplicate_fields_raise(self) -> None:  # [slug:type_link_old.check.duplicate_record_fields]
        """Verify duplicate record fields nested under a projection are rejected."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait(
                        "Show",
                        methods=(
                            method(
                                "render",
                                (type_link_old.TProj(duplicate_record(), "Show", "Out"),),
                                type_link_old.TCon("Int"),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_cyclic_constraint_discharge_raises(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify a recursive concrete bound cycle raises a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Chain", methods=(method("step", (), type_link_old.TVar("a")),)),),
                impls=(
                    impl(
                        "Chain",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Chain", type_link_old.TCon("Int")),),
                    ),
                ),
                bindings=(bind("started", call("Chain", "step", scalar("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_constraint_discharge_depth_raises(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.bound_discharge_depth]
        """Verify concrete bound discharge beyond the depth limit raises a coherence error."""
        chain = tuple(
            impl(
                "Chain",
                type_link_old.TCon(f"Level{index}"),
                bounds=(
                    (
                        type_link_old.TraitConstraint(
                            "Chain", type_link_old.TCon(f"Level{index + 1}")
                        ),
                    )
                    if index < 33
                    else ()
                ),
            )
            for index in range(34)
        )
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Chain", methods=(method("step", (), type_link_old.TVar("a")),)),),
                impls=chain,
                bindings=(bind("started", call("Chain", "step", scalar("Level0"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_batch_commit_upserts_and_removals(self) -> None:  # [slug:type_link_old.batch.commit_ok] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_commit_report] [slug:edge.type_link_old_impl.report_partition]
        """Verify a batch atomically commits upserts and removals and reports checking."""
        self.sut.register_module(mod("retired"))
        report = self.sut.apply_workspace_batch(
            (
                mod("alpha", bindings=(bind("value", scalar("Int")),)),
                mod("beta", imports=("alpha",), bindings=(bind("alias", var("value")),)),
            ),
            ("retired",),
        )
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha", "beta"])
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(report.total_bindings, 2)
        self.assertTrue(set(report.checked_modules).isdisjoint(report.skipped_modules))
        self.assertEqual(
            sorted(report.checked_modules + report.skipped_modules),
            sorted(self.sut.module_ids()),
        )

    def test_batch_unknown_removal_raises(self) -> None:  # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_error]
        """Verify a failing removal rejects the whole batch without committing valid upserts."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.apply_workspace_batch((mod("valid"),), ("absent",))
        self.assertEqual(sorted(self.sut.module_ids()), [])
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("valid", "anything")

    def test_batch_removal_of_imported_module_raises(self) -> None:  # [slug:type_link_old.batch.removal_error]
        """Verify a rejected imported removal leaves the workspace and valid upserts untouched."""
        self.sut.register_module(mod("alpha"))
        self.sut.register_module(mod("beta", imports=("alpha",)))
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch((mod("valid"),), ("alpha",))
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha", "beta"])
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("valid", "anything")

    def test_batch_missing_import_raises(self) -> None:  # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import]
        """Verify an unregistered import rejects the batch before any staged definition commits."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            self.sut.apply_workspace_batch(
                (
                    mod("valid", bindings=(bind("temporary", scalar("Bool")),)),
                    mod("broken", imports=("absent",)),
                )
            )
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha"])
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("valid", "temporary")
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value").body, type_link_old.TCon("Int")
        )

    def test_batch_cycle_raises(self) -> None:  # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle]
        """Verify a cycle-forming batch leaves certified modules and snapshots untouched."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (mod("left", imports=("right",)), mod("right", imports=("left",)))
            )
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha"])
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value").body, type_link_old.TCon("Int")
        )

    def test_batch_coherence_error_is_atomic(self) -> None:  # [slug:type_link_old.batch.coherence_error] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_staged_atomicity] [slug:edge.type_link_old_impl.batch_staged_rollback]
        """Verify a failing coherence check rolls back earlier staged upserts and counters."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.apply_workspace_batch(
                (
                    mod("valid", bindings=(bind("temporary", scalar("Bool")),)),
                    mod(
                        "broken",
                        traits=(
                            trait(
                                "Show",
                                methods=(
                                    method("render", (), type_link_old.TCon("Int")),
                                    method("render", (), type_link_old.TCon("Int")),
                                ),
                            ),
                        ),
                    ),
                )
            )
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha"])
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value").body, type_link_old.TCon("Int")
        )

    def test_batch_type_error_is_atomic(self) -> None:  # [slug:type_link_old.batch.type_error] [slug:edge.type_link_old_impl.batch_staged_rollback]
        """Verify a failing type inference rolls back earlier staged upserts and counters."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.apply_workspace_batch(
                (
                    mod("valid", bindings=(bind("temporary", scalar("Bool")),)),
                    mod("broken", bindings=(bind("bad", var("missing")),)),
                )
            )
        self.assertEqual(sorted(self.sut.module_ids()), ["alpha"])
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_batch_update_reuses_early_cutoff(self) -> None:  # [slug:type_link_old.batch.commit_ok] [slug:type_link_old_impl.check.early_cutoff]
        """Verify a batch upsert with an equivalent signature skips descendants."""
        self.sut.register_module(mod("alpha", bindings=(bind("identity", lam("x", var("x"))),)))
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("identity")),))
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (mod("alpha", bindings=(bind("identity", lam("x", var("x"))),)),)
        )
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    def test_query_unknown_module_raises(self) -> None:  # [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_errors]
        """Verify querying a binding of an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.query_binding_type("absent", "value")

    def test_query_unchecked_module_raises(self) -> None:  # [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_errors] [slug:edge.type_link_old_impl.snapshot_atomicity]
        """Verify querying a binding of an unchecked module is rejected until certification."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "value")
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value").body, type_link_old.TCon("Int")
        )

    def test_query_missing_binding_raises(self) -> None:  # [slug:type_link_old.query.missing_or_unchecked]
        """Verify querying an absent binding from a checked module is rejected."""
        self.sut.register_module(mod("alpha"))
        self.sut.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "absent")

    def test_query_returns_alpha_normalized_scheme(self) -> None:  # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
        """Verify the queried scheme is canonicalized with first-appearance variable names."""
        self.sut.register_module(
            mod("alpha", bindings=(bind("identity", lam("value", var("value"))),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "identity")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
        )
        self.assertEqual(scheme.constraints, ())

    def test_resolve_unknown_module_raises(self) -> None:  # [slug:type_link_old.resolve.unknown_module]
        """Verify resolving an implementation in an unregistered module is rejected."""
        with self.assertRaises(type_link_old.UnknownModuleError):
            self.sut.resolve_trait_impl("absent", "Show", type_link_old.TCon("Int"))

    def test_resolve_unknown_trait_raises(self) -> None:  # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_errors]
        """Verify resolving an invisible trait is rejected."""
        self.sut.register_module(
            mod("alpha", traits=(trait("Show"),), impls=(impl("Show", type_link_old.TCon("Int")),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Ghost", type_link_old.TCon("Int"))

    def test_resolve_missing_impl_raises(self) -> None:  # [slug:type_link_old.resolve.error]
        """Verify resolving a target with no matching implementation is rejected."""
        self.sut.register_module(
            mod("alpha", traits=(trait("Show"),), impls=(impl("Show", type_link_old.TCon("Int")),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", type_link_old.TCon("Bool"))

    def test_resolve_ambiguous_impl_raises(self) -> None:  # [slug:type_link_old.resolve.error]
        """Verify resolving a target matching multiple implementations is rejected."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl("Show", type_link_old.TCon("Int")),
                    impl("Show", type_link_old.TCon("Int")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.resolve_trait_impl("alpha", "Show", type_link_old.TCon("Int"))

    def test_resolve_unique_impl(self) -> None:  # [slug:type_link_old.resolve.ok]
        """Verify resolution returns the unique implementation matching a target."""
        matching = impl("Show", type_link_old.TCon("Int"))
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(matching, impl("Show", type_link_old.TCon("Bool"))),
            )
        )
        self.assertIs(
            self.sut.resolve_trait_impl("alpha", "Show", type_link_old.TCon("Int")), matching
        )


    def test_query_alpha_normalizes_self_named_variable(self) -> None:
        """Verify alpha normalization of a variable already named t0 is stable."""
        self.sut.register_module(
            mod("alpha", bindings=(bind("identity", lam("t0", var("t0"))),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "identity")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
        )

    def test_infer_constrained_lambda_parameter(self) -> None:
        """Verify a constraint on a lambda parameter is retained in the generalized scheme."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show", methods=(method("render", (), type_link_old.TVar("a")),)),),
                bindings=(
                    bind("decorate", lam("value", call("Show", "render", var("value")))),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "decorate")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
        )
        self.assertEqual(len(scheme.constraints), 1)
        self.assertEqual(
            scheme.constraints[0],
            type_link_old.TraitConstraint("Show", type_link_old.TVar("t0")),
        )

    def test_query_alpha_normalizes_multiple_quantifiers(self) -> None:  # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
        """Verify first-appearance numbering across two quantifiers and alpha-equivalence."""
        self.sut.register_module(
            mod("alpha", bindings=(bind("select", lam("x", lam("y", var("x")))),))
        )
        self.sut.register_module(
            mod("beta", bindings=(bind("choose", lam("a", lam("b", var("a")))),))
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "select")
        self.assertEqual(scheme.quantified, ("t0", "t1"))
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(
                type_link_old.TVar("t0"),
                type_link_old.TFun(type_link_old.TVar("t1"), type_link_old.TVar("t0")),
            ),
        )
        self.assertEqual(scheme, self.sut.query_binding_type("beta", "choose"))

    def test_query_canonicalizes_constrained_variable_order(self) -> None:  # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
        """Verify a constraint on the second parameter is numbered by first appearance."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show", methods=(method("render", (), type_link_old.TVar("a")),)),),
                bindings=(
                    bind(
                        "decorate",
                        lam("left", lam("right", call("Show", "render", var("right")))),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "decorate")
        self.assertEqual(scheme.quantified, ("t0", "t1"))
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(
                type_link_old.TVar("t0"),
                type_link_old.TFun(type_link_old.TVar("t1"), type_link_old.TVar("t1")),
            ),
        )
        self.assertEqual(
            scheme.constraints,
            (type_link_old.TraitConstraint("Show", type_link_old.TVar("t1")),),
        )

    def test_query_sorts_constraints_canonically(self) -> None:  # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
        """Verify queried constraints are canonicalized into trait-name order."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Eq", methods=(method("equal", (), type_link_old.TVar("a")),)),
                    trait("Show", methods=(method("render", (), type_link_old.TVar("a")),)),
                ),
                bindings=(
                    bind(
                        "describe",
                        lam(
                            "value",
                            call("Eq", "equal", call("Show", "render", var("value"))),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "describe")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(
            scheme.body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0")),
        )
        self.assertEqual(
            scheme.constraints,
            (
                type_link_old.TraitConstraint("Eq", type_link_old.TVar("t0")),
                type_link_old.TraitConstraint("Show", type_link_old.TVar("t0")),
            ),
        )

    def test_infer_self_application_occurs_check(self) -> None:  # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.occurs_check]
        """Verify an infinite type produced by self-application fails the occurs check."""
        self.sut.register_module(
            mod("alpha", bindings=(bind("bad", lam("f", app(var("f"), var("f")))),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()

    def test_infer_type_constructor_arguments(self) -> None:
        """Verify parameterized constructor results are preserved in inferred types."""
        parameterized = type_link_old.TCon("Box", (type_link_old.TVar("a"),))
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Boxer", methods=(method("box", (), parameterized),)),),
                impls=(impl("Boxer", type_link_old.TCon("Int")),),
                bindings=(bind("boxed", call("Boxer", "box", scalar("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "boxed").body,
            type_link_old.TCon("Box", (type_link_old.TCon("Int"),)),
        )

    def test_mutually_recursive_bindings_partition(self) -> None:
        """Verify mutually recursive bindings are generalized together in one component."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind("first", lam("i", app(lam("j", scalar("Int")), var("second")))),
                    bind("second", lam("j", app(lam("k", scalar("Int")), var("first")))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "first").body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TCon("Int")),
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "second").body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TCon("Int")),
        )

    def test_diamond_import_closure(self) -> None:
        """Verify shared transitive imports are visited once in a diamond closure."""
        self.sut.register_module(mod("base"))
        self.sut.register_module(mod("left", imports=("base",)))
        self.sut.register_module(mod("right", imports=("base",)))
        self.sut.register_module(mod("top", imports=("left", "right")))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "left", "right", "top"))

    def test_type_declarations_in_digest(self) -> None:
        """Verify local type declarations participate in the exported signature digest."""
        self.sut.register_module(mod("alpha", type_decls=("Widget", "Gadget")))
        self.sut.check_workspace()
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("alpha",))

    def test_discharge_skips_other_trait_impls(self) -> None:
        """Verify constraint discharge ignores implementations of other traits."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Eq"),
                    trait("Show", methods=(method("render", (), type_link_old.TVar("a")),)),
                ),
                impls=(
                    impl("Eq", type_link_old.TCon("Int")),
                    impl("Show", type_link_old.TCon("Int")),
                ),
                bindings=(bind("rendered", call("Show", "render", scalar("Int"))),),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "rendered")
        self.assertEqual(scheme.body, type_link_old.TCon("Int"))

    def test_subsumed_constraint_dropped(self) -> None:
        """Verify a supertrait-subsumed constraint is dropped from a generalized scheme."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Eq", methods=(method("equal", (), type_link_old.TVar("a")),)),
                    trait(
                        "Ord",
                        supertraits=("Eq",),
                        methods=(method("order", (), type_link_old.TVar("a")),),
                    ),
                ),
                bindings=(
                    bind(
                        "compare",
                        lam("value", call("Eq", "equal", call("Ord", "order", var("value")))),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "compare")
        self.assertEqual(len(scheme.constraints), 1)
        self.assertEqual(scheme.constraints[0].trait_name, "Ord")

    def test_supertrait_closure_skips_unknown_trait(self) -> None:  # [slug:type_link_old.check.ok]
        """Verify an unknown declared supertrait is tolerated during entailment."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Child", supertraits=("Missing",)),),
                impls=(impl("Child", type_link_old.TCon("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_bounded_supertrait_entailment_through_diamond(self) -> None:  # [slug:type_link_old.check.ok] [slug:edge.type_link_old.supertrait_chain]
        """Verify a diamond supertrait hierarchy entails each reachable supertrait."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Top"),
                    trait("Left", supertraits=("Top",)),
                    trait("Right", supertraits=("Top",)),
                    trait("Bottom", supertraits=("Left", "Right")),
                ),
                impls=(
                    impl("Bottom", type_link_old.TCon("Int")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_equal_supertrait_bound_entails(self) -> None:  # [slug:type_link_old.check.ok]
        """Verify an implementation of a subtrait is accepted for its supertrait."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Parent"), trait("Child", supertraits=("Parent",))),
                impls=(impl("Child", type_link_old.TCon("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_impl_head_nested_record_duplicate_fields_raise(self) -> None:  # [slug:type_link_old.check.duplicate_record_fields]
        """Verify duplicate record fields nested inside an implementation head are rejected."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl("Show", type_link_old.TRecord((("outer", duplicate_record()),))),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_head_type_arguments_pass(self) -> None:
        """Verify implementation heads with argument constructors are certified."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(impl("Show", type_link_old.TCon("Box", (type_link_old.TVar("item"),))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_resolve_matching_impl_heads(self) -> None:  # [slug:type_link_old.resolve.ok]
        """Verify resolution matches parameterized heads for every type constructor shape."""
        fun_impl = impl("FunTrait", type_link_old.TFun(type_link_old.TVar("arg"), type_link_old.TVar("out")))
        record_impl = impl(
            "RecordTrait",
            type_link_old.TRecord((("b", type_link_old.TVar("second")), ("a", type_link_old.TVar("first")))),
        )
        projection_impl = impl(
            "ProjTrait", type_link_old.TProj(type_link_old.TVar("target"), "ProjTrait", "Out")
        )
        pair_impl = impl(
            "PairTrait", type_link_old.TCon("Pair", (type_link_old.TVar("item"), type_link_old.TVar("item")))
        )
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("FunTrait"),
                    trait("RecordTrait"),
                    trait("ProjTrait"),
                    trait("PairTrait"),
                    trait("ConTrait"),
                ),
                impls=(
                    fun_impl,
                    record_impl,
                    projection_impl,
                    pair_impl,
                    impl("ConTrait", type_link_old.TCon("Solo")),
                ),
            )
        )
        self.assertIs(
            self.sut.resolve_trait_impl(
                "alpha",
                "FunTrait",
                type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Bool")),
            ),
            fun_impl,
        )
        self.assertIs(
            self.sut.resolve_trait_impl(
                "alpha",
                "RecordTrait",
                type_link_old.TRecord(
                    (("a", type_link_old.TCon("Int")), ("b", type_link_old.TCon("Bool")))
                ),
            ),
            record_impl,
        )
        self.assertIs(
            self.sut.resolve_trait_impl(
                "alpha",
                "ProjTrait",
                type_link_old.TProj(type_link_old.TCon("Int"), "ProjTrait", "Out"),
            ),
            projection_impl,
        )
        self.assertIs(
            self.sut.resolve_trait_impl(
                "alpha",
                "PairTrait",
                type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Int"))),
            ),
            pair_impl,
        )

    def test_resolve_rejects_mismatched_impl_heads(self) -> None:  # [slug:type_link_old.resolve.error]
        """Verify resolution rejects heads differing in constructor shape or field names."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("FunTrait"),
                    trait("RecordTrait"),
                    trait("ProjTrait"),
                    trait("PairTrait"),
                    trait("ConTrait"),
                ),
                impls=(
                    impl(
                        "FunTrait",
                        type_link_old.TFun(type_link_old.TVar("arg"), type_link_old.TVar("out")),
                    ),
                    impl(
                        "RecordTrait",
                        type_link_old.TRecord((("a", type_link_old.TVar("first")),)),
                    ),
                    impl(
                        "ProjTrait",
                        type_link_old.TProj(type_link_old.TVar("target"), "ProjTrait", "Out"),
                    ),
                    impl(
                        "PairTrait",
                        type_link_old.TCon(
                            "Pair", (type_link_old.TVar("item"), type_link_old.TVar("item"))
                        ),
                    ),
                    impl("ConTrait", type_link_old.TCon("Solo")),
                ),
            )
        )
        for trait_name, target in (
            ("FunTrait", type_link_old.TCon("Int")),
            ("RecordTrait", type_link_old.TCon("Int")),
            ("RecordTrait", type_link_old.TRecord((("b", type_link_old.TCon("Int")),))),
            ("ProjTrait", type_link_old.TCon("Int")),
            ("ProjTrait", type_link_old.TProj(type_link_old.TCon("Int"), "ProjTrait", "In")),
            (
                "PairTrait",
                type_link_old.TCon("Pair", (type_link_old.TCon("Int"), type_link_old.TCon("Bool"))),
            ),
            ("ConTrait", type_link_old.TCon("Other")),
            (
                "ConTrait",
                type_link_old.TFun(type_link_old.TCon("Int"), type_link_old.TCon("Bool")),
            ),
        ):
            with self.assertRaises(type_link_old.TraitCoherenceError):
                self.sut.resolve_trait_impl("alpha", trait_name, target)

    def test_overlapping_record_impl_heads_raise(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify unifiable record implementation heads raise a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl("Show", type_link_old.TRecord((("value", type_link_old.TVar("x")),))),
                    impl("Show", type_link_old.TRecord((("value", type_link_old.TCon("Int")),))),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_disjoint_record_impl_heads_pass(self) -> None:
        """Verify record implementation heads with distinct fields do not overlap."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl("Show", type_link_old.TRecord((("left", type_link_old.TCon("Int")),))),
                    impl("Show", type_link_old.TRecord((("right", type_link_old.TCon("Int")),))),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_overlapping_projection_impl_heads_raise(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify unifiable projection implementation heads raise a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl(
                        "Show",
                        type_link_old.TProj(type_link_old.TVar("x"), "Show", "Out"),
                    ),
                    impl(
                        "Show",
                        type_link_old.TProj(type_link_old.TCon("Int"), "Show", "Out"),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_disjoint_projection_impl_heads_pass(self) -> None:
        """Verify projection implementation heads with distinct associated names do not overlap."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(
                    impl("Show", type_link_old.TProj(type_link_old.TVar("x"), "Show", "Out")),
                    impl("Show", type_link_old.TProj(type_link_old.TVar("y"), "Show", "In")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_binding_dependencies_shared_reference(self) -> None:
        """Verify bindings sharing a completed dependency are partitioned correctly."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind("alpha", lam("i", var("shared"))),
                    bind("omega", lam("j", var("shared"))),
                    bind("shared", scalar("Int")),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "alpha").body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TCon("Int")),
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "omega").body,
            type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TCon("Int")),
        )

    def test_impl_head_variable_named_like_canonical_variable(self) -> None:
        """Verify digests canonicalize an implementation head variable already named t0."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Marker"),),
                impls=(impl("Marker", type_link_old.TVar("t0")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_register_empty_module_is_checked(self) -> None:  # [slug:edge.type_link_old.empty_module]
        """Verify a degenerate module registers, checks, and contributes no bindings."""
        self.sut.register_module(mod("alpha"))
        self.assertFalse(self.sut.is_module_checked("alpha"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.total_bindings, 0)

    def test_update_unchecked_module_keeps_counter(self) -> None:  # [slug:edge.type_link_old_impl.update_unchecked_noop]
        """Verify updating a never-checked module fabricates no snapshot or re-check count."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.update_module(mod("alpha", bindings=(bind("value", scalar("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "value")

    def test_batch_update_after_check_is_incremental(self) -> None:
        """Verify a batch update re-checks the changed module and skips unchanged peers."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.register_module(mod("beta"))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (mod("alpha", bindings=(bind("value", scalar("Bool")),)),)
        )
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value").body, type_link_old.TCon("Bool")
        )


    def test_early_cutoff_defeated_by_impl_change(self) -> None:  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.cutoff_digest_boundary]
        """Verify an added trait implementation defeats early cutoff for dependents."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                bindings=(bind("identity", lam("x", var("x"))),),
            )
        )
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("identity")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            mod(
                "alpha",
                traits=(trait("Show"),),
                impls=(impl("Show", type_link_old.TCon("Int")),),
                bindings=(bind("identity", lam("x", var("x"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    def test_early_cutoff_defeated_by_trait_change(self) -> None:  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff]
        """Verify an added trait declaration defeats early cutoff for dependents."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("value")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            mod("alpha", traits=(trait("Marker"),), bindings=(bind("value", scalar("Int")),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    def test_batch_empty_is_noop(self) -> None:  # [slug:type_link_old.batch.commit_ok] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_empty] [slug:edge.type_link_old_impl.batch_empty_noop]
        """Verify an empty batch commits nothing and reports an empty partition."""
        empty = self.sut.apply_workspace_batch((), ())
        self.assertEqual(empty.checked_modules, ())
        self.assertEqual(empty.skipped_modules, ())
        self.assertEqual(empty.total_bindings, 0)
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch((), ())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.sut.register_module(mod("pending"))
        self.sut.apply_workspace_batch((), ())
        self.assertFalse(self.sut.is_module_checked("pending"))
        self.assertEqual(self.sut.recheck_count("pending"), 0)

    def test_batch_remove_upsert_same_id_resets_state(self) -> None:  # [slug:type_link_old.batch.commit_ok] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_remove_upsert_same_id]
        """Verify removing and re-upserting one identifier yields a fresh uncertified module."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (mod("alpha", bindings=(bind("value", scalar("Bool")),)),),
            ("alpha",),
        )
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.query_binding_type("alpha", "value")
        retried = self.sut.check_workspace()
        self.assertEqual(retried.checked_modules, ("alpha",))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value").body, type_link_old.TCon("Bool")
        )

    def test_check_workspace_retry_after_failure(self) -> None:  # [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_retry_after_failure]
        """Verify a retried pass re-checks only still-unchecked modules without double counting."""
        self.sut.register_module(mod("alpha", bindings=(bind("value", scalar("Int")),)))
        self.sut.check_workspace()
        self.sut.register_module(mod("beta", bindings=(bind("bad", var("missing")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertFalse(self.sut.is_module_checked("beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 0)
        self.sut.update_module(mod("beta", bindings=(bind("usable", scalar("Bool")),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("beta",))
        self.assertEqual(report.skipped_modules, ("alpha",))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    def test_query_canonicalizes_record_field_order(self) -> None:  # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization]
        """Verify queried record schemes canonicalize field order."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind("packed", record(("right", scalar("Bool")), ("left", scalar("Int")))),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "packed").body,
            type_link_old.TRecord(
                (("left", type_link_old.TCon("Int")), ("right", type_link_old.TCon("Bool")))
            ),
        )

    def test_resolve_searches_transitive_closure(self) -> None:  # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_closure] [slug:edge.type_link_old_impl.resolve_closure]
        """Verify resolution finds implementations declared only in a transitive import."""
        matching = impl("Show", type_link_old.TCon("Int"))
        self.sut.register_module(
            mod("base", traits=(trait("Show"),), impls=(matching,))
        )
        self.sut.register_module(mod("middle", imports=("base",)))
        self.sut.register_module(mod("top", imports=("middle",)))
        self.assertIs(
            self.sut.resolve_trait_impl("top", "Show", type_link_old.TCon("Int")), matching
        )


    def test_overlapping_impls_across_import_closure_raise(self) -> None:  # [slug:type_link_old_impl.inv.coherence]
        """Verify an impl overlapping a transitively imported impl raises a coherence error."""
        self.sut.register_module(
            mod(
                "base",
                traits=(trait("Show"),),
                impls=(impl("Show", type_link_old.TVar("item")),),
            )
        )
        self.sut.register_module(
            mod(
                "top",
                imports=("base",),
                type_decls=("Local",),
                impls=(impl("Show", type_link_old.TCon("Local")),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_disjoint_impls_across_import_closure_certify(self) -> None:  # [slug:type_link_old_impl.inv.coherence]
        """Verify disjoint impls across a transitive closure certify both modules."""
        self.sut.register_module(
            mod(
                "base",
                traits=(trait("Show"),),
                impls=(impl("Show", type_link_old.TCon("Int")),),
            )
        )
        self.sut.register_module(
            mod(
                "top",
                imports=("base",),
                type_decls=("Local",),
                impls=(impl("Show", type_link_old.TCon("Local")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "top"))
        self.assertTrue(self.sut.is_module_checked("top"))

    def test_foreign_trait_impl_for_local_type_certifies(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.orphan_rule]
        """Verify a foreign trait implemented for a locally declared head is permitted."""
        self.sut.register_module(mod("base", traits=(trait("Foreign"),)))
        self.sut.register_module(
            mod(
                "top",
                imports=("base",),
                type_decls=("Local",),
                impls=(impl("Foreign", type_link_old.TCon("Local")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("base", "top"))
        self.assertTrue(self.sut.is_module_checked("top"))

    def test_foreign_trait_impl_for_foreign_type_raises(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.orphan_rule]
        """Verify a foreign trait implemented for a foreign head is rejected as orphan."""
        self.sut.register_module(mod("base", traits=(trait("Foreign"),)))
        self.sut.register_module(
            mod(
                "top",
                imports=("base",),
                impls=(impl("Foreign", type_link_old.TCon("Int")),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_constraint_discharge_depth_limit_succeeds(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify an acyclic bounded chain within the depth limit certifies."""
        chain = tuple(
            impl(
                "Chain",
                type_link_old.TCon(f"Step{index}"),
                bounds=(
                    (
                        type_link_old.TraitConstraint(
                            "Chain", type_link_old.TCon(f"Step{index + 1}")
                        ),
                    )
                    if index < 31
                    else ()
                ),
            )
            for index in range(32)
        )
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Chain", methods=(method("step", (), type_link_old.TVar("a")),)),),
                impls=chain,
                bindings=(bind("started", call("Chain", "step", scalar("Step0"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertTrue(self.sut.is_module_checked("alpha"))


    def test_early_cutoff_defeated_by_impl_associated_binding_change(self) -> None:  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff]
        """Verify an associated-binding-only impl change defeats early cutoff."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show", assoc_types=("Item",)),),
                impls=(impl("Show", type_link_old.TCon("Int")),),
                bindings=(bind("identity", lam("x", var("x"))),),
            )
        )
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("identity")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            mod(
                "alpha",
                traits=(trait("Show", assoc_types=("Item",)),),
                impls=(
                    impl(
                        "Show",
                        type_link_old.TCon("Int"),
                        assoc_bindings=(("Item", type_link_old.TCon("Int")),),
                    ),
                ),
                bindings=(bind("identity", lam("x", var("x"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    def test_early_cutoff_defeated_by_impl_bound_change(self) -> None:  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff]
        """Verify a bounds-only impl change defeats early cutoff."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Show"), trait("Eq")),
                impls=(
                    impl("Show", type_link_old.TCon("Int")),
                    impl("Eq", type_link_old.TCon("Int")),
                ),
                bindings=(bind("identity", lam("x", var("x"))),),
            )
        )
        self.sut.register_module(
            mod("beta", imports=("alpha",), bindings=(bind("alias", var("identity")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            mod(
                "alpha",
                traits=(trait("Show"), trait("Eq")),
                impls=(
                    impl(
                        "Show",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Eq", type_link_old.TCon("Int")),),
                    ),
                    impl("Eq", type_link_old.TCon("Int")),
                ),
                bindings=(bind("identity", lam("x", var("x"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    def test_expansive_binding_with_ambiguous_constraint_raises(self) -> None:  # [slug:type_link_old.check.scc_ambiguity]
        """Verify an expansive binding retaining a free constraint variable is rejected."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Disp", methods=(method("m", (), type_link_old.TCon("Int")),)),),
                impls=(
                    impl(
                        "Disp",
                        type_link_old.TFun(type_link_old.TVar("a"), type_link_old.TVar("a")),
                    ),
                ),
                bindings=(
                    bind("x", call("Disp", "m", lam("y", var("y")))),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_record_of_syntactic_values_generalizes(self) -> None:  # [slug:type_link_old.check.value_restriction]
        """Verify a record of syntactic values is a syntactic value that generalizes."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind("identity", lam("x", var("x"))),
                    bind("applied", app(var("identity"), scalar("Int"))),
                    bind("packed", record(("p", var("identity")), ("q", var("applied")))),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "packed")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(
            scheme.body,
            type_link_old.TRecord(
                (
                    ("p", type_link_old.TFun(type_link_old.TVar("t0"), type_link_old.TVar("t0"))),
                    ("q", type_link_old.TCon("Int")),
                )
            ),
        )

    def test_expansive_record_and_projection_are_not_values(self) -> None:
        """Verify records and projections over expansive expressions stay expansive."""
        self.sut.register_module(
            mod(
                "alpha",
                bindings=(
                    bind(
                        "built",
                        record(("p", app(lam("z", var("z")), scalar("Bool")))),
                    ),
                    bind(
                        "projected",
                        access(
                            app(
                                lam("x", record(("f", scalar("Int")))),
                                scalar("Int"),
                            ),
                            "f",
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "built").body,
            type_link_old.TRecord((("p", type_link_old.TCon("Bool")),)),
        )
        self.assertEqual(
            self.sut.query_binding_type("alpha", "projected").body, type_link_old.TCon("Int")
        )

    def test_supertrait_chain_entailed_by_own_trait(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify a multi-hop supertrait chain is satisfied by the impl's own trait."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Base"),
                    trait("Middle", supertraits=("Base",)),
                    trait("Top", supertraits=("Middle",)),
                ),
                impls=(impl("Top", type_link_old.TCon("Int")),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_subtrait_impl_discharges_supertrait_bound(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify a subtrait impl discharges a supertrait bound declared on another impl."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Base"),
                    trait("Sub", supertraits=("Base",)),
                    trait("Uses"),
                ),
                impls=(
                    impl("Sub", type_link_old.TCon("Int")),
                    impl(
                        "Uses",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Base", type_link_old.TCon("Int")),),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_cyclic_impl_bound_raises(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify a revisiting concrete impl bound raises a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Loop"),),
                impls=(
                    impl(
                        "Loop",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Loop", type_link_old.TCon("Int")),),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_impl_bound_chain_depth_raises(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify coherence rejects concrete impl bound chains deeper than the limit."""
        chain = tuple(
            impl(
                "Deep",
                type_link_old.TCon(f"Node{index}"),
                bounds=(
                    (
                        type_link_old.TraitConstraint("Deep", type_link_old.TCon(f"Node{index + 1}")),
                    )
                    if index < 34
                    else ()
                ),
            )
            for index in range(35)
        )
        self.sut.register_module(
            mod("alpha", traits=(trait("Deep"),), impls=chain)
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()


    def test_diamond_supertrait_closure_discharges_bound(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify a diamond supertrait closure discharges a transitive bound."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Top"),
                    trait("Left", supertraits=("Top",)),
                    trait("Right", supertraits=("Top",)),
                    trait("Bottom", supertraits=("Left", "Right")),
                    trait("Uses"),
                ),
                impls=(
                    impl("Bottom", type_link_old.TCon("Int")),
                    impl(
                        "Uses",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Top", type_link_old.TCon("Int")),),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_declared_supertrait_chain_discharges_bound(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify a declared supertrait chain discharges another impl's bound."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Parent"),
                    trait("Child", supertraits=("Parent",)),
                    trait("Uses"),
                ),
                impls=(
                    impl("Child", type_link_old.TCon("Int")),
                    impl(
                        "Uses",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Parent", type_link_old.TCon("Int")),),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_undeclared_supertrait_does_not_discharge_bound(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify an undeclared supertrait name does not discharge another impl's bound."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Child", supertraits=("Phantom",)),
                    trait("Uses"),
                ),
                impls=(
                    impl("Child", type_link_old.TCon("Int")),
                    impl(
                        "Uses",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Phantom", type_link_old.TCon("Int")),),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()


    def test_supertrait_bound_satisfied_by_same_impl(self) -> None:  # [slug:type_link_old.check.orphan_overlap_supertrait]
        """Verify a supertrait bound is discharged by the declaring impl itself."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Base"),
                    trait("Middle", supertraits=("Base",)),
                    trait("Top", supertraits=("Middle",)),
                ),
                impls=(
                    impl(
                        "Top",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Middle", type_link_old.TCon("Int")),),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))

    def test_dispatch_discharged_by_subtrait_impl(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify a supertrait dispatch is discharged by a subtrait implementation."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Base", methods=(method("m", (), type_link_old.TCon("Int")),)),
                    trait("Derived", supertraits=("Base",)),
                ),
                impls=(
                    impl(
                        "Derived",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Base", type_link_old.TCon("Int")),),
                    ),
                ),
                bindings=(bind("dispatched", call("Base", "m", scalar("Int"))),),
            )
        )
        self.sut.check_workspace()
        self.assertEqual(
            self.sut.query_binding_type("alpha", "dispatched").body, type_link_old.TCon("Int")
        )

    def test_undischargeable_dispatch_constraint_raises(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify a concrete dispatch constraint lacking evidence raises a coherence error."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Base", methods=(method("m", (), type_link_old.TCon("Int")),)),),
                bindings=(bind("dispatched", call("Base", "m", scalar("Int"))),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_unmatched_supertrait_bound_raises(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify a supertrait-bound obligation with no unifying head raises."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Base"),
                    trait("Derived", supertraits=("Base",)),
                ),
                impls=(
                    impl(
                        "Derived",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Base", type_link_old.TCon("Str")),),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()

    def test_unmatched_transitive_bound_raises(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify a transitively-entailed bound with no unifying head raises."""
        self.sut.register_module(
            mod(
                "alpha",
                traits=(
                    trait("Target"),
                    trait("Sub", supertraits=("Target",)),
                    trait("Other"),
                ),
                impls=(
                    impl("Sub", type_link_old.TCon("Int")),
                    impl(
                        "Other",
                        type_link_old.TCon("Int"),
                        bounds=(type_link_old.TraitConstraint("Target", type_link_old.TCon("Str")),),
                    ),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            self.sut.check_workspace()


    def test_constraint_discharge_exactly_depth_limit_succeeds(self) -> None:  # [slug:type_link_old.check.cyclic_bound_discharge]
        """Verify exactly 32 chained bound steps discharge successfully."""
        chain = tuple(
            impl(
                "Deep",
                type_link_old.TCon(f"Step{index}"),
                bounds=(
                    (
                        type_link_old.TraitConstraint("Deep", type_link_old.TCon(f"Step{index + 1}")),
                    )
                    if index < 32
                    else ()
                ),
            )
            for index in range(33)
        )
        self.sut.register_module(
            mod(
                "alpha",
                traits=(trait("Deep", methods=(method("step", (), type_link_old.TVar("a")),)),),
                impls=chain,
                bindings=(bind("started", call("Deep", "step", scalar("Step0"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertTrue(self.sut.is_module_checked("alpha"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:09:43Z
# LAST_CHANGED: 2026-11-21T04:08:46Z
# CHANGES:
# - [2026-11-21T04:08:46Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:08:46Z
# CROSS_QA_A_AUDIT: 2026-11-21T04:09:41Z
# CROSS_QA_B_AUDIT: 2026-11-21T04:09:43Z
# QA_AUDIT: 2026-11-21T04:08:46Z
# TEST_REQ_AUDIT: 2026-11-21T04:08:52Z
# --- END AUTOFAB METADATA ---

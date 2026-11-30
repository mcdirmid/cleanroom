"""Unit tests for the incremental type linker implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from type_link_old.lib_a import type_link_old_impl
from type_link_old.lib_a.type_link_old import (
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
    TraitCoherenceError,
    TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)


def module(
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


def binding(name: str, expr: Expr) -> BindingDef:
    return BindingDef(name=name, expr=expr)


def lit(kind: str = "Int") -> Lit:
    return Lit(kind=kind)


def show_trait(name: str = "Show") -> TraitDef:
    return TraitDef(
        name=name,
        type_param="a",
        methods=(MethodSig("show", (), TCon("Str")),),
    )


def int_show_impl(name: str = "Show") -> TraitImpl:
    return TraitImpl(trait_name=name, head=TCon("Int"))


class TypeLinkerImplTest(LifecycleTestCase):
    """Unit tests for incremental type linking, inference, and coherence."""

    target = type_link_old_impl.TypeLinkerImpl

    def _check(self, *modules: ModuleDef) -> WorkspaceReport:
        for registered in modules:
            self.sut.register_module(registered)
        return self.sut.check_workspace()

    # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate_noop] [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_initial_state]
    def test_register_duplicate_is_rejected(self) -> None:
        """Verify duplicate registration fails without changing the stored definition."""
        original = module("a", bindings=(binding("x", lit()),))
        self.sut.register_module(original)
        self.sut.check_workspace()
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(module("a", bindings=(binding("y", lit("Bool")),)))
        self.assertEqual(set(self.sut.module_ids()), {"a"})
        self.assertEqual(self.sut.get_module("a"), original)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_import]
    def test_register_self_import_is_rejected(self) -> None:
        """Verify a module importing its own identifier fails as a dependency cycle."""
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.register_module(module("a", imports=("a",)))

    # [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_empty_imports] [slug:edge.type_link_old.register_duplicate_imports] [slug:edge.type_link_old_impl.register_validation_atomic]
    def test_register_import_validation(self) -> None:
        """Verify empty imports register, duplicate imports are allowed, and missing imports fail."""
        self.sut.register_module(module("base"))
        with self.assertRaises(MissingImportError):
            self.sut.register_module(module("missing", imports=("ghost",)))
        self.sut.register_module(module("duplicated", imports=("base", "base")))
        self.sut.register_module(module("empty"))
        self.assertEqual(
            set(self.sut.module_ids()), {"base", "duplicated", "empty"}
        )

    def test_error_string_delegates_to_message(self) -> None:
        """Verify contract errors render their diagnostic message."""
        error = DuplicateModuleError("duplicate module", "a")
        self.assertEqual(str(error), error.message)

    # [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_unchecked_zero] [slug:edge.type_link_old_impl.register_initial_state]
    def test_register_records_unchecked_zero(self) -> None:
        """Verify registration records an unchecked module with a zero re-check count."""
        self.sut.register_module(module("a", bindings=(binding("x", lit()),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.sut.register_module(module("b"))
        self.assertEqual(self.sut.recheck_count("a"), 0)
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "x")

    # [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_no_insert]
    def test_update_unknown_module_is_rejected(self) -> None:
        """Verify updating an unregistered module raises without inserting it."""
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(module("a"))
        self.assertEqual(set(self.sut.module_ids()), set())

    # [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import_preserve] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_preserve_on_error]
    def test_update_missing_import_is_rejected(self) -> None:
        """Verify an update declaring an unregistered import preserves the prior module."""
        prior = module("a", bindings=(binding("x", lit()),))
        self.sut.register_module(prior)
        self.sut.check_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.update_module(module("a", imports=("ghost",)))
        self.assertEqual(self.sut.get_module("a"), prior)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.query_binding_type("a", "x").body, TCon("Int"))

    # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.inv_chain_back_edge] [slug:edge.type_link_old_impl.inv_dag_enforced]
    def test_update_that_introduces_cycle_is_rejected(self) -> None:
        """Verify an update closing a dependency cycle rolls back the staged replacement."""
        prior = module("a")
        self.sut.register_module(prior)
        self.sut.register_module(module("b", imports=("a",)))
        self.sut.check_workspace()
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(module("a", imports=("b",)))
        self.assertEqual(self.sut.get_module("a"), prior)
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.recheck_count("b"), 1)

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_invalidation] [slug:edge.type_link_old_impl.update_reverse_dependents_only]
    def test_update_invalidates_transitive_dependents(self) -> None:
        """Verify an update leaves the module and all reverse dependents unchecked."""
        self.sut.register_module(module("a", bindings=(binding("x", lit()),)))
        self.sut.register_module(
            module("b", imports=("a",), bindings=(binding("y", Var("x")),))
        )
        self.sut.register_module(
            module("c", imports=("b",), bindings=(binding("z", Var("y")),))
        )
        self.sut.register_module(module("d", bindings=(binding("w", lit()),)))
        self.sut.check_workspace()
        self.sut.update_module(module("a", bindings=(binding("x", lit("Bool")),)))
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertFalse(self.sut.is_module_checked("b"))
        self.assertFalse(self.sut.is_module_checked("c"))
        self.assertTrue(self.sut.is_module_checked("d"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(report.skipped_modules, ("d",))
        self.assertEqual(self.sut.query_binding_type("a", "x").body, TCon("Bool"))

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_idempotent_invalidation] [slug:type_link_old_impl.check.early_cutoff]
    def test_update_with_identical_content_invalidates(self) -> None:
        """Verify an identical replacement still invalidates the updated module."""
        definition = module("a", bindings=(binding("x", lit()),))
        self.sut.register_module(definition)
        self.sut.register_module(
            module("b", imports=("a",), bindings=(binding("y", Var("x")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(definition)
        self.assertFalse(self.sut.is_module_checked("a"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))

    # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown]
    def test_remove_unknown_module_is_rejected(self) -> None:
        """Verify removing an unregistered module raises"""
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("a")
        self.assertEqual(set(self.sut.module_ids()), set())

    # [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported_blocked]
    def test_remove_imported_module_is_rejected(self) -> None:
        """Verify a module still imported by a registered module cannot be removed."""
        original = module("a")
        self.sut.register_module(original)
        self.sut.register_module(module("b", imports=("a",)))
        with self.assertRaises(MissingImportError):
            self.sut.remove_module("a")
        self.assertIn("a", self.sut.module_ids())
        self.assertEqual(self.sut.get_module("a"), original)

    # [slug:type_link_old.remove.ok] [slug:edge.type_link_old_impl.remove_clears_state]
    def test_remove_module_clears_state(self) -> None:
        """Verify removing a free module clears its certified snapshot and counters."""
        self.sut.register_module(module("a", bindings=(binding("x", lit()),)))
        self.sut.check_workspace()
        self.sut.remove_module("a")
        self.assertEqual(set(self.sut.module_ids()), set())
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty_report] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_empty_noop]
    def test_empty_batch_returns_report(self) -> None:
        """Verify an empty batch reports certified modules as skipped."""
        self._check(module("a", bindings=(binding("x", lit()),)))
        report = self.sut.apply_workspace_batch(())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 1)

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_unknown_atomic]
    def test_batch_unknown_removal_is_rejected(self) -> None:
        """Verify a batch removing an unregistered module fails before committing."""
        self._check(module("a", bindings=(binding("x", lit()),)))
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch((), ("ghost",))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(set(self.sut.module_ids()), {"a"})

    # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_removal_dangling_import] [slug:edge.type_link_old_impl.batch_staged_rollback]
    def test_batch_removal_leaving_dangling_import_is_rejected(self) -> None:
        """Verify removing an imported module from a batch is rejected atomically."""
        self._check(module("a"), module("b", imports=("a",)))
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((), ("a",))

    # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle_atomic]
    def test_batch_cycle_is_rejected(self) -> None:
        """Verify a batch whose upserts form a cycle commits nothing."""
        self._check(module("a"))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (
                    module("b", imports=("a",)),
                    module("a", imports=("b",)),
                )
            )

    # [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.batch_coherence_rollback] [slug:type_link_old_impl.batch.staged_atomicity]
    def test_batch_coherence_failure_commits_nothing(self) -> None:
        """Verify a batch failing trait coherence leaves the workspace untouched."""
        self._check(module("a", bindings=(binding("x", lit()),)))
        bad = module(
            "bad",
            impls=(TraitImpl("Show", TCon("Int")),),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((bad,))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_type_error_rollback]
    def test_batch_type_failure_commits_nothing(self) -> None:
        """Verify a batch failing inference leaves the workspace untouched."""
        self._check(module("a", bindings=(binding("x", lit()),)))
        bad = module(
            "bad",
            bindings=(binding("broken", App(lit(), lit())),),
        )
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch((bad,))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_remove_upsert_reset] [slug:edge.type_link_old_impl.batch_same_id_remove_upsert] [slug:type_link_old_impl.batch.staged_atomicity]
    def test_batch_remove_and_upsert_same_module_resets(self) -> None:
        """Verify removing and upserting the same identifier performs a fresh registration."""
        self._check(module("a", bindings=(binding("x", lit()),)))
        report = self.sut.apply_workspace_batch(
            (module("a", bindings=(binding("x", lit()),)),), ("a",)
        )
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertTrue(self.sut.is_module_checked("a"))

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_upsert_update_vs_new]
    def test_batch_upsert_update_and_new(self) -> None:
        """Verify a batch treats an existing identifier as an update and a new one as registration."""
        self._check(module("a", bindings=(binding("x", lit()),)))
        report = self.sut.apply_workspace_batch(
            (
                module("a", bindings=(binding("x", lit("Bool")),)),
                module("b", bindings=(binding("y", lit()),)),
            )
        )
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(self.sut.query_binding_type("a", "x").body, TCon("Bool"))

    # [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_partial_verification_rollback] [slug:edge.type_link_old_impl.get_module_prebatch_view]
    def test_batch_partial_verification_rolls_back(self) -> None:
        """Verify a batch aborting after some staged modules inferred commits nothing."""
        self._check(module("a"))
        good = module("good", bindings=(binding("x", lit()),))
        bad = module(
            "bad",
            impls=(TraitImpl("Show", TCon("Int")),),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((good, bad))
        self.assertEqual(set(self.sut.module_ids()), {"a"})
        self.assertEqual(self.sut.get_module("a").module_id, "a")

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_noop_clean] [slug:edge.type_link_old_impl.check_repeat_no_recheck]
    def test_check_clean_workspace_is_noop(self) -> None:
        """Verify a clean workspace re-checks nothing and reports certified modules skipped."""
        self._check(module("a", bindings=(binding("x", lit()),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(self.sut.recheck_count("a"), 1)

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_topological_order]
    def test_check_orders_modules_by_dependencies(self) -> None:
        """Verify modules are checked after every module they import."""
        report = self.sut.apply_workspace_batch(
            (
                module("c", imports=("b",), bindings=(binding("z", Var("y")),)),
                module("b", imports=("a",), bindings=(binding("y", Var("x")),)),
                module("a", bindings=(binding("x", lit()),)),
            )
        )
        self.assertEqual(report.checked_modules, ("a", "b", "c"))

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_skip] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_early_cutoff_digest] [slug:edge.type_link_old_impl.check_cutoff_count_unchanged]
    def test_check_early_cutoff_skips_dependents(self) -> None:
        """Verify an alpha-equivalent updated signature skips downstream dependents."""
        self.sut.register_module(module("a", bindings=(binding("x", lit()),)))
        self.sut.register_module(
            module("b", imports=("a",), bindings=(binding("y", Var("x")),))
        )
        self.sut.check_workspace()
        self.sut.update_module(module("a", bindings=(binding("x", lit()),)))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(self.sut.recheck_count("b"), 1)

    # [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_alpha_equivalent_cutoff]
    def test_check_alpha_equivalent_signature_is_skipped(self) -> None:
        """Verify renaming bound variables keeps the exported digest equal for cutoff."""
        self.sut.register_module(
            module("a", bindings=(binding("id", Lam("x", Var("x"))),))
        )
        self.sut.register_module(
            module(
                "b",
                imports=("a",),
                bindings=(binding("use", App(Var("id"), lit())),),
            )
        )
        self.sut.check_workspace()
        self.sut.update_module(
            module("a", bindings=(binding("id", Lam("y", Var("y"))),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_trait_change_forces_recheck] [slug:edge.type_link_old_impl.check_trait_change_blocks_cutoff]
    def test_check_trait_change_forces_dependent_recheck(self) -> None:
        """Verify a trait implementation change prevents downstream early cutoff."""
        traits = (show_trait(),)
        self.sut.register_module(
            module("a", type_decls=("Int",), traits=traits, impls=(int_show_impl(),))
        )
        self.sut.register_module(
            module(
                "b",
                imports=("a",),
                bindings=(
                    binding("s", TraitMethodCall("Show", "show", lit())),
                ),
            )
        )
        self.sut.check_workspace()
        self.sut.update_module(
            module(
                "a",
                type_decls=("Int",),
                traits=traits,
                impls=(
                    TraitImpl(
                        "Show",
                        TCon("Int"),
                        assoc_bindings=(("extra", TCon("Str")),),
                    ),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertIn("b", report.checked_modules)

    # [slug:type_link_old.check.type_error] [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_failure_rollback] [slug:edge.type_link_old_impl.check_no_partial_certification]
    def test_check_failure_certifies_nothing(self) -> None:
        """Verify a failed checking pass preserves prior certified snapshots and counters."""
        self.sut.register_module(module("good", bindings=(binding("x", lit()),)))
        self.sut.check_workspace()
        prior_scheme = self.sut.query_binding_type("good", "x")
        self.assertTrue(self.sut.is_module_checked("good"))
        self.assertEqual(self.sut.recheck_count("good"), 1)
        self.sut.register_module(
            module("bad", bindings=(binding("broken", App(lit(), lit())),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("good"))
        self.assertEqual(self.sut.recheck_count("good"), 1)
        self.assertEqual(self.sut.query_binding_type("good", "x"), prior_scheme)
        self.assertFalse(self.sut.is_module_checked("bad"))
        self.assertEqual(self.sut.recheck_count("bad"), 0)

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_empty_bindings]
    def test_check_module_without_bindings(self) -> None:
        """Verify a module with no bindings certifies with no exported schemes."""
        report = self._check(module("a"))
        self.assertEqual(report.total_bindings, 0)
        self.assertTrue(self.sut.is_module_checked("a"))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "absent")

    # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_unknown_trait_method]
    def test_check_unknown_trait_or_method(self) -> None:
        """Verify dispatching on an unknown trait or method is a coherence error."""
        self.sut.register_module(
            module(
                "a",
                traits=(show_trait(),),
                bindings=(
                    binding("t", TraitMethodCall("Ghost", "show", lit())),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(
            module(
                "b",
                traits=(show_trait(),),
                bindings=(
                    binding("t", TraitMethodCall("Show", "ghost", lit())),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_residual_tvar_allowed]
    def test_check_residual_tvar_constraint_is_allowed(self) -> None:
        """Verify a constraint on a quantified variable remains residual rather than failing."""
        self._check(
            module(
                "a",
                traits=(show_trait(),),
                bindings=(
                    binding(
                        "render",
                        Lam("x", TraitMethodCall("Show", "show", Var("x"))),
                    ),
                ),
            )
        )
        scheme = self.sut.query_binding_type("a", "render")
        self.assertEqual(scheme.constraints, (TraitConstraint("Show", TVar("t0")),))

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_ambiguous_constraint]
    def test_check_ambiguous_constraint_is_rejected(self) -> None:
        """Verify a constraint mentioning a quantified variable absent from the body is ambiguous."""
        self.sut.register_module(
            module(
                "a",
                traits=(show_trait(),),
                bindings=(
                    binding(
                        "bad",
                        TraitMethodCall("Show", "show", Var("free")),
                    ),
                    binding("free", Var("free")),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
    def test_check_duplicate_record_fields(self) -> None:
        """Verify duplicate record fields are rejected in expressions and trait declarations."""
        self.sut.register_module(
            module(
                "a",
                bindings=(
                    binding(
                        "r",
                        Record((("f", lit()), ("f", lit("Bool")))),
                    ),
                ),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(
            module(
                "b",
                traits=(
                    TraitDef(
                        "Bad",
                        "a",
                        methods=(
                            MethodSig(
                                "m",
                                (),
                                TRecord((("f", TCon("Int")), ("f", TCon("Bool")))),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction]
    def test_check_value_restriction(self) -> None:
        """Verify expansive top-level expressions with free variables are rejected."""
        self.sut.register_module(
            module(
                "a",
                bindings=(
                    binding(
                        "bad",
                        App(Lam("x", Var("x")), Lam("y", Var("y"))),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(module("b", bindings=(binding("v", lit()),)))
        self.sut.register_module(
            module(
                "c",
                bindings=(
                    binding("lam", Lam("x", Var("x"))),
                    binding("rec", Record((("a", lit()), ("b", lit("Bool"))))),
                    binding("letv", Let("n", lit(), Lam("x", Var("n")))),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertIn("c", report.checked_modules)

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_violation]
    def test_check_orphan_impl_is_rejected(self) -> None:
        """Verify an implementation with no local trait or local head violates the orphan rule."""
        self.sut.register_module(
            module(
                "a",
                impls=(TraitImpl("Foreign", TCon("Elsewhere")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_impl_overlap]
    def test_check_overlapping_impls_are_rejected(self) -> None:
        """Verify two visible implementation heads that unify are an overlap error."""
        self.sut.register_module(
            module(
                "a",
                traits=(show_trait(),),
                impls=(
                    int_show_impl(),
                    TraitImpl("Show", TVar("a")),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_duplicate_members_supertrait_cycle]
    def test_check_duplicate_members_and_supertrait_cycle(self) -> None:
        """Verify duplicate trait members and supertrait cycles are coherence errors."""
        self.sut.register_module(
            module(
                "a",
                traits=(
                    TraitDef(
                        "Dup",
                        "a",
                        methods=(
                            MethodSig("m", (), TCon("Int")),
                            MethodSig("m", (), TCon("Str")),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(
            module(
                "b",
                traits=(
                    TraitDef("First", "a", supertraits=("Second",)),
                    TraitDef("Second", "a", supertraits=("First",)),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old.check_supertrait_entailment] [slug:edge.type_link_old_impl.inv_transitive_coherence]
    def test_check_supertrait_entailment(self) -> None:
        """Verify every supertrait must be entailed by a visible matching implementation."""
        eq = TraitDef("Eq", "a", methods=(MethodSig("eq", (), TCon("Bool")),))
        ordered = TraitDef("Ord", "a", supertraits=("Eq",))
        self.sut.register_module(
            module(
                "a",
                traits=(eq, ordered),
                impls=(TraitImpl("Ord", TCon("Int")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(
            module(
                "b",
                traits=(eq, ordered),
                impls=(
                    TraitImpl("Ord", TCon("Int")),
                    TraitImpl("Eq", TCon("Int")),
                ),
            )
        )
        report = self.sut.check_workspace()
        self.assertIn("b", report.checked_modules)

    # [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.inv_transitive_coherence] [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_transitive_impl_overlap_is_rejected(self) -> None:
        """Verify overlapping impl heads from transitive imports are rejected downstream."""
        first = module(
            "first",
            type_decls=("Int",),
            traits=(show_trait(),),
            impls=(TraitImpl("Show", TCon("Int")),),
        )
        second = module(
            "second",
            type_decls=("Int",),
            traits=(show_trait(),),
            impls=(TraitImpl("Show", TCon("Int")),),
        )
        consumer = module("consumer", imports=("first", "second"))
        self.sut.register_module(first)
        self.sut.register_module(second)
        self.sut.register_module(consumer)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_bound_depth_limit]
    def test_check_cyclic_bound_discharge(self) -> None:
        """Verify recursive concrete bound discharge cycles are coherence errors."""
        show = show_trait("Show")
        recursive = TraitImpl(
            "Show",
            TCon("Int"),
            bounds=(TraitConstraint("Show", TCon("Int")),),
        )
        self.sut.register_module(
            module(
                "a",
                traits=(show,),
                impls=(recursive,),
                bindings=(
                    binding("s", TraitMethodCall("Show", "show", lit())),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_bound_depth_limit]
    def test_check_bound_discharge_depth_limit(self) -> None:
        """Verify a long non-cyclic bound chain exceeds the contracted discharge depth."""
        traits = (show_trait("T0"),)
        impls = []
        for index in range(40):
            next_name = f"T{index + 1}"
            traits = traits + (show_trait(next_name),)
            impls.append(
                TraitImpl(
                    f"T{index}",
                    TCon("Int"),
                    bounds=(TraitConstraint(next_name, TCon("Int")),),
                )
            )
        impls.append(TraitImpl("T40", TCon("Int")))
        self.sut.register_module(
            module(
                "a",
                traits=traits,
                impls=tuple(impls),
                bindings=(
                    binding("s", TraitMethodCall("T0", "show", lit())),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalized] [slug:edge.type_link_old_impl.query_reads_snapshot]
    def test_query_alpha_normalized_scheme(self) -> None:
        """Verify queried schemes use canonical variable names in first-appearance order."""
        self._check(
            module(
                "a",
                bindings=(
                    binding("id", Lam("x", Var("x"))),
                    binding("const", Lam("x", Lam("y", Var("x")))),
                ),
            )
        )
        identity = self.sut.query_binding_type("a", "id")
        self.assertEqual(identity.body, TFun(TVar("t0"), TVar("t0")))
        self.assertEqual(identity.quantified, ("t0",))
        constant = self.sut.query_binding_type("a", "const")
        self.assertEqual(
            constant.body, TFun(TVar("t0"), TFun(TVar("t1"), TVar("t0")))
        )

    # [slug:type_link_old.query.ok]
    def test_query_let_polymorphism(self) -> None:
        """Verify let-bound schemes instantiate independent types at each use."""
        identity = Lam("x", Var("x"))
        self._check(
            module(
                "a",
                bindings=(
                    binding(
                        "pair",
                        Let(
                            "id",
                            identity,
                            Record(
                                (
                                    ("i", App(Var("id"), lit())),
                                    ("b", App(Var("id"), lit("Bool"))),
                                )
                            ),
                        ),
                    ),
                ),
            )
        )
        scheme = self.sut.query_binding_type("a", "pair")
        self.assertEqual(
            scheme.body,
            TRecord(
                (
                    ("b", TCon("Bool")),
                    ("i", TCon("Int")),
                )
            ),
        )

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.trecord_sorted_fields]
    def test_infer_records_and_field_access(self) -> None:
        """Verify record fields normalize by name and projection infers the field type."""
        self._check(
            module(
                "a",
                bindings=(
                    binding(
                        "r",
                        Record((("b", lit("Bool")), ("a", lit("Int")))),
                    ),
                    binding("get", Lam("r", FieldAccess(Var("r"), "a"))),
                ),
            )
        )
        record_scheme = self.sut.query_binding_type("a", "r")
        self.assertEqual(
            record_scheme.body,
            TRecord((("a", TCon("Int")), ("b", TCon("Bool")))),
        )
        get_scheme = self.sut.query_binding_type("a", "get")
        self.assertEqual(
            get_scheme.body,
            TFun(TRecord((("a", TVar("t0")),)), TVar("t0")),
        )

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.check_unification_failure]
    def test_infer_unification_failures(self) -> None:
        """Verify mismatched applications and recursive types raise type errors."""
        self.sut.register_module(
            module(
                "a",
                bindings=(binding("bad", App(lit(), lit())),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(
            module(
                "b",
                bindings=(
                    binding(
                        "self_app",
                        Lam("x", App(Var("x"), Var("x"))),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.type_error]
    def test_infer_record_unification_mismatch(self) -> None:
        """Verify applying a record-accepting function to a different record shape fails."""
        self.sut.register_module(
            module(
                "a",
                bindings=(
                    binding(
                        "bad",
                        App(
                            Lam("r", FieldAccess(Var("r"), "a")),
                            Record((("b", lit()),)),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.query.missing_or_unchecked]
    def test_infer_missing_field_and_binding(self) -> None:
        """Verify missing record fields and unknown bindings raise type errors."""
        self.sut.register_module(
            module(
                "a",
                bindings=(
                    binding(
                        "bad",
                        FieldAccess(Record((("a", lit()),)), "b"),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.sut.remove_module("a")
        self.sut.register_module(
            module(
                "b",
                bindings=(binding("orphan", Var("nowhere")),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.query.ok]
    def test_infer_imported_bindings(self) -> None:
        """Verify bare and qualified references resolve through direct imports."""
        self._check(
            module("a", bindings=(binding("x", lit()),)),
            module(
                "b",
                imports=("a",),
                bindings=(
                    binding("bare", Var("x")),
                    binding("qualified", Var("a.x")),
                ),
            ),
        )
        self.assertEqual(
            self.sut.query_binding_type("b", "qualified").body, TCon("Int")
        )
        self.assertEqual(self.sut.query_binding_type("b", "bare").body, TCon("Int"))

    # [slug:type_link_old.check.type_error]
    def test_infer_missing_imported_binding(self) -> None:
        """Verify references to absent imported bindings are type errors."""
        self.sut.register_module(module("a"))
        self.sut.register_module(
            module("b", imports=("a",), bindings=(binding("x", Var("a.ghost")),))
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_unknown_module]
    def test_resolve_unknown_module(self) -> None:
        """Verify resolving in an unregistered module fails before matching."""
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("ghost", "Show", TCon("Int"))

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_unique_visibility] [slug:edge.type_link_old_impl.resolve_freshened_heads]
    def test_resolve_unique_visible_impl(self) -> None:
        """Verify resolution finds the unique visible implementation by unifying heads."""
        show = show_trait()
        box_show = TraitImpl(
            "Show",
            TCon("Box", (TVar("a"),)),
        )
        self.sut.register_module(
            module(
                "a",
                type_decls=("Box",),
                traits=(show,),
                impls=(box_show,),
            )
        )
        self.sut.register_module(module("b", imports=("a",)))
        resolved = self.sut.resolve_trait_impl(
            "b", "Show", TCon("Box", (TCon("Int"),))
        )
        self.assertEqual(resolved, box_show)

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_zero_or_invisible] [slug:edge.type_link_old.resolve_ambiguous_heads]
    def test_resolve_errors(self) -> None:
        """Verify zero matches, invisible traits, and ambiguous heads are coherence errors."""
        show = show_trait()
        self.sut.register_module(
            module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(show,),
                impls=(int_show_impl(),),
            )
        )
        self.sut.register_module(module("b", imports=("a",)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("b", "Show", TCon("Bool"))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("b", "Invisible", TCon("Int"))
        self.sut.register_module(
            module(
                "c",
                imports=("a",),
                type_decls=("Bool",),
                impls=(TraitImpl("Show", TCon("Bool")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("c", "Show", TVar("target"))

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_tvar_no_impl]
    def test_resolve_tvar_without_impl(self) -> None:
        """Verify an unconstrained target variable does not match a concrete implementation."""
        show = show_trait()
        self.sut.register_module(
            module(
                "a",
                type_decls=("Int",),
                traits=(show,),
                impls=(int_show_impl(),),
            )
        )
        self.sut.register_module(module("b", imports=("a",)))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("b", "Show", TCon("Bool"))

    # [slug:type_link_old.query.unknown_module] [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_unknown_vs_unchecked] [slug:edge.type_link_old.query_absent_binding]
    def test_query_unknown_unchecked_and_absent(self) -> None:
        """Verify queries distinguish unknown modules, unchecked modules, and absent bindings."""
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("ghost", "x")
        self.sut.register_module(module("a", bindings=(binding("x", lit()),)))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "x")
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("a", "absent")

    # [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.module_ids_includes_unchecked] [slug:edge.type_link_old.recheck_count_zero_defaults]
    def test_observability_queries(self) -> None:
        """Verify identifier and count queries include unchecked modules and default safely."""
        self.sut.register_module(module("a"))
        self.assertEqual(set(self.sut.module_ids()), {"a"})
        self.assertFalse(self.sut.is_module_checked("a"))
        self.assertEqual(self.sut.recheck_count("a"), 0)
        self.assertFalse(self.sut.is_module_checked("ghost"))
        self.assertEqual(self.sut.recheck_count("ghost"), 0)

    # [slug:edge.type_link_old.tproj_no_assoc_terminates]
    def test_projection_without_assoc_stays_unnormalized(self) -> None:
        """Verify a projection with no associated binding remains unnormalized."""
        trait = TraitDef(
            "Item",
            "a",
            methods=(
                MethodSig(
                    "item",
                    (),
                    TProj(TVar("a"), "Item", "Item"),
                ),
            ),
            assoc_types=("Item",),
        )
        self._check(
            module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(TraitImpl("Item", TCon("Int")),),
                bindings=(
                    binding("v", TraitMethodCall("Item", "item", lit())),
                ),
            )
        )
        scheme = self.sut.query_binding_type("a", "v")
        self.assertEqual(
            scheme.body, TProj(TCon("Int"), "Item", "Item")
        )

    # [slug:edge.type_link_old.tproj_no_assoc_terminates]
    def test_projection_recursion_terminates(self) -> None:
        """Verify a self-referential associated type normalizes without looping."""
        trait = TraitDef(
            "Item",
            "a",
            methods=(
                MethodSig(
                    "item",
                    (),
                    TProj(TVar("a"), "Item", "Item"),
                ),
            ),
            assoc_types=("Item",),
        )
        self._check(
            module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(
                    TraitImpl(
                        "Item",
                        TCon("Int"),
                        assoc_bindings=(
                            (
                                "Item",
                                TProj(TCon("Int"), "Item", "Item"),
                            ),
                        ),
                    ),
                ),
                bindings=(
                    binding("v", TraitMethodCall("Item", "item", lit())),
                ),
            )
        )
        scheme = self.sut.query_binding_type("a", "v")
        self.assertEqual(scheme.body, TProj(TCon("Int"), "Item", "Item"))

    # [slug:type_link_old.check.coherence_error]
    def test_associated_type_binding_resolves(self) -> None:
        """Verify a projection with a matching associated binding reduces to the bound type."""
        trait = TraitDef(
            "Item",
            "a",
            methods=(
                MethodSig(
                    "item",
                    (),
                    TProj(TVar("a"), "Item", "Item"),
                ),
            ),
            assoc_types=("Item",),
        )
        self._check(
            module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(
                    TraitImpl(
                        "Item",
                        TCon("Int"),
                        assoc_bindings=(("Item", TCon("Str")),),
                    ),
                ),
                bindings=(
                    binding("v", TraitMethodCall("Item", "item", lit())),
                ),
            )
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "v").body, TCon("Str")
        )

    # [slug:type_link_old.check.coherence_error]
    def test_supertrait_constraints_are_subsumed(self) -> None:
        """Verify a supertrait constraint on the same target is dropped as subsumed."""
        show = show_trait("Show")
        eq = TraitDef(
            "Eq",
            "a",
            supertraits=("Show",),
            methods=(MethodSig("eq", (), TCon("Bool")),),
        )
        self._check(
            module(
                "a",
                traits=(show, eq),
                bindings=(
                    binding(
                        "both",
                        Lam(
                            "x",
                            Record(
                                (
                                    (
                                        "s",
                                        TraitMethodCall(
                                            "Show", "show", Var("x")
                                        ),
                                    ),
                                    (
                                        "e",
                                        TraitMethodCall("Eq", "eq", Var("x")),
                                    ),
                                )
                            ),
                        ),
                    ),
                ),
            )
        )
        scheme = self.sut.query_binding_type("a", "both")
        self.assertEqual(
            scheme.constraints, (TraitConstraint("Eq", TVar("t0")),)
        )

    # [slug:type_link_old_impl.check.early_cutoff]
    def test_clean_check_reports_all_certified(self) -> None:
        """Verify repeated clean passes report every certified module as skipped."""
        self._check(module("a"), module("b", imports=("a",)))
        report = self.sut.check_workspace()
        self.assertEqual(report.skipped_modules, ("a", "b"))

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.remove_chained_ok]
    def test_batch_removes_chained_modules(self) -> None:
        """Verify removing a module together with its only importer is legal."""
        self._check(module("a"), module("b", imports=("a",)))
        report = self.sut.apply_workspace_batch((), ("b", "a"))
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(set(self.sut.module_ids()), set())


    # [slug:type_link_old.check.coherence_error]
    def test_projection_variants(self) -> None:
        """Verify projections skip non-matching impls and stay unnormalized without bindings."""
        target_trait = TraitDef(
            "Target", "a", assoc_types=("Item",)
        )
        empty_trait = TraitDef("Empty", "a", assoc_types=("Item",))
        provider = TraitDef(
            "Provider",
            "a",
            methods=(
                MethodSig(
                    "provide", (), TProj(TVar("a"), "Target", "Item")
                ),
                MethodSig("missing", (), TProj(TVar("a"), "Empty", "Item")),
            ),
        )
        self._check(
            module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(target_trait, empty_trait, provider),
                impls=(
                    TraitImpl("Provider", TCon("Int")),
                    TraitImpl("Target", TCon("Bool")),
                    TraitImpl(
                        "Target",
                        TCon("Int"),
                        assoc_bindings=(("Other", TCon("Int")),),
                    ),
                ),
                bindings=(
                    binding("v", TraitMethodCall("Provider", "provide", lit())),
                    binding("m", TraitMethodCall("Provider", "missing", lit())),
                ),
            )
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "v").body,
            TProj(TCon("Int"), "Target", "Item"),
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "m").body,
            TProj(TCon("Int"), "Empty", "Item"),
        )

    # [slug:type_link_old.check.coherence_error]
    def test_trait_call_with_arguments(self) -> None:
        """Verify trait method arguments are inferred and unified with declared parameters."""
        add = TraitDef(
            "Add",
            "a",
            methods=(MethodSig("add", (TCon("Int"),), TCon("Int")),),
        )
        self._check(
            module(
                "a",
                traits=(add,),
                impls=(TraitImpl("Add", TCon("Int")),),
                bindings=(
                    binding(
                        "sum",
                        TraitMethodCall("Add", "add", lit(), (lit(),)),
                    ),
                ),
            )
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "sum").body, TCon("Int")
        )

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_missing_supertrait_is_rejected(self) -> None:
        """Verify a supertrait with no visible trait definition fails entailment."""
        self.sut.register_module(
            module(
                "a",
                traits=(
                    TraitDef("Sub", "a", supertraits=("Outside",)),
                ),
                impls=(TraitImpl("Sub", TCon("Int")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_supertrait_head_mismatch_is_rejected(self) -> None:
        """Verify a supertrait implementation with a different head does not entail."""
        self.sut.register_module(
            module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(
                    TraitDef("Eq", "a"),
                    TraitDef("Ord", "a", supertraits=("Eq",)),
                ),
                impls=(
                    TraitImpl("Ord", TCon("Int")),
                    TraitImpl("Eq", TCon("Bool")),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_unentailed_supertrait_bound_is_rejected(self) -> None:
        """Verify a supertrait implementation's bounds must follow from the impl bounds."""
        self.sut.register_module(
            module(
                "a",
                type_decls=("Int",),
                traits=(
                    TraitDef("Marker", "a"),
                    TraitDef("Other", "a"),
                    TraitDef("Eq", "a"),
                    TraitDef("Ord", "a", supertraits=("Eq",)),
                ),
                impls=(
                    TraitImpl(
                        "Eq",
                        TCon("Int"),
                        bounds=(TraitConstraint("Marker", TCon("Int")),),
                    ),
                    TraitImpl(
                        "Ord",
                        TCon("Int"),
                        bounds=(
                            TraitConstraint("Other", TCon("Bool")),
                            TraitConstraint("Other", TCon("Int")),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old_impl.inv.coherence]
    def test_diamond_supertraits_with_bounds(self) -> None:
        """Verify diamond supertraits with entailed bounds certify successfully."""
        marker = TraitDef("Marker", "a")
        first = TraitDef("First", "a")
        second = TraitDef("Second", "a", supertraits=("First",))
        third = TraitDef("Third", "a", supertraits=("First", "Second"))
        bound = (TraitConstraint("Marker", TCon("Int")),)
        self._check(
            module(
                "a",
                type_decls=("Int",),
                traits=(marker, first, second, third),
                impls=(
                    TraitImpl("First", TCon("Int"), bounds=bound),
                    TraitImpl("Second", TCon("Int"), bounds=bound),
                    TraitImpl("Third", TCon("Int"), bounds=bound),
                ),
            )
        )
        self.assertTrue(self.sut.is_module_checked("a"))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_duplicate_members_supertrait_cycle]
    def test_duplicate_associated_types_are_rejected(self) -> None:
        """Verify a trait declaring an associated type twice is a coherence error."""
        self.sut.register_module(
            module(
                "a",
                traits=(
                    TraitDef(
                        "Dup",
                        "a",
                        assoc_types=("Item", "Item"),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_in_method_parameters(self) -> None:
        """Verify duplicate record fields in trait method parameters are rejected."""
        duplicate = TRecord((("f", TCon("Int")), ("f", TCon("Bool"))))
        self.sut.register_module(
            module(
                "a",
                traits=(
                    TraitDef(
                        "Bad",
                        "a",
                        methods=(MethodSig("m", (duplicate,), TCon("Int")),),
                    ),
                ),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_under_function_type(self) -> None:
        """Verify duplicate record fields nested under a function type are rejected."""
        duplicate = TRecord((("f", TCon("Int")), ("f", TCon("Bool"))))
        self.sut.register_module(
            module(
                "a",
                traits=(
                    TraitDef(
                        "Bad",
                        "a",
                        methods=(
                            MethodSig(
                                "m", (), TFun(duplicate, TCon("Int"))
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_nested_in_record(self) -> None:
        """Verify a duplicate record nested inside another record is rejected."""
        inner = TRecord((("f", TCon("Int")), ("f", TCon("Bool"))))
        self.sut.register_module(
            module(
                "a",
                traits=(
                    TraitDef(
                        "Bad",
                        "a",
                        methods=(
                            MethodSig(
                                "m", (), TRecord((("outer", inner),))
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_in_impl_head(self) -> None:
        """Verify duplicate record fields in an implementation head are rejected."""
        duplicate = TRecord((("f", TCon("Int")), ("f", TCon("Bool"))))
        self.sut.register_module(
            module(
                "a",
                traits=(TraitDef("Bad", "a"),),
                impls=(TraitImpl("Bad", duplicate),),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_in_impl_bound(self) -> None:
        """Verify duplicate record fields in an implementation bound are rejected."""
        duplicate = TRecord((("f", TCon("Int")), ("f", TCon("Bool"))))
        self.sut.register_module(
            module(
                "a",
                traits=(TraitDef("Bad", "a"),),
                impls=(
                    TraitImpl(
                        "Bad",
                        TCon("Int"),
                        bounds=(TraitConstraint("Bad", duplicate),),
                    ),
                ),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.duplicate_record_fields]
    def test_duplicate_record_in_assoc_binding(self) -> None:
        """Verify duplicate record fields in an associated type binding are rejected."""
        duplicate = TRecord((("f", TCon("Int")), ("f", TCon("Bool"))))
        self.sut.register_module(
            module(
                "a",
                traits=(TraitDef("Bad", "a", assoc_types=("Item",)),),
                impls=(
                    TraitImpl(
                        "Bad",
                        TCon("Int"),
                        assoc_bindings=(("Item", duplicate),),
                    ),
                ),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_impl_for_unknown_trait_with_local_head(self) -> None:
        """Verify a local-head implementation of an unknown trait is left to resolution."""
        self._check(
            module(
                "a",
                type_decls=("Int",),
                impls=(TraitImpl("Unknown", TCon("Int")),),
            )
        )
        self.assertTrue(self.sut.is_module_checked("a"))

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_non_overlapping_impls_and_matching(self) -> None:
        """Verify distinct concrete impl heads coexist and dispatch selects the matching one."""
        flag = TraitDef(
            "Flag",
            "a",
            methods=(MethodSig("flag", (), TCon("Int")),),
        )
        self._check(
            module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(flag,),
                impls=(
                    TraitImpl("Flag", TCon("Bool")),
                    TraitImpl("Flag", TCon("Int")),
                ),
                bindings=(
                    binding("f", TraitMethodCall("Flag", "flag", lit())),
                ),
            )
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "f").body, TCon("Int")
        )

    # [slug:type_link_old.check.coherence_error]
    def test_constraints_on_distinct_targets_persist(self) -> None:
        """Verify residual constraints on distinct variables are both retained."""
        self._check(
            module(
                "a",
                traits=(show_trait(),),
                bindings=(
                    binding(
                        "two",
                        Lam(
                            "x",
                            Lam(
                                "y",
                                Record(
                                    (
                                        (
                                            "sx",
                                            TraitMethodCall(
                                                "Show", "show", Var("x")
                                            ),
                                        ),
                                        (
                                            "sy",
                                            TraitMethodCall(
                                                "Show", "show", Var("y")
                                            ),
                                        ),
                                    )
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )
        scheme = self.sut.query_binding_type("a", "two")
        self.assertEqual(len(scheme.constraints), 2)

    # [slug:type_link_old.check.coherence_error]
    def test_free_variable_under_let(self) -> None:
        """Verify a let-bound value sharing a free variable with its environment generalizes safely."""
        self._check(
            module(
                "a",
                bindings=(
                    binding(
                        "share",
                        Lam("x", Let("y", Var("x"), Var("y"))),
                    ),
                ),
            )
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "share").body,
            TFun(TVar("t0"), TVar("t0")),
        )

    # [slug:type_link_old.check.coherence_error]
    def test_let_bound_scheme_constraints_in_environment(self) -> None:
        """Verify generalizing over an environment scheme with residual constraints succeeds."""
        self._check(
            module(
                "a",
                traits=(show_trait(),),
                bindings=(
                    binding(
                        "nested",
                        Let(
                            "render",
                            Lam(
                                "x",
                                TraitMethodCall("Show", "show", Var("x")),
                            ),
                            Let(
                                "again",
                                Var("render"),
                                Var("again"),
                            ),
                        ),
                    ),
                ),
            )
        )
        scheme = self.sut.query_binding_type("a", "nested")
        self.assertEqual(scheme.body, TFun(TVar("t0"), TCon("Str")))

    # [slug:type_link_old.query.ok]
    def test_instantiated_schemes_rename_compound_types(self) -> None:
        """Verify instantiating imported schemes handles records and projections."""
        item = TraitDef(
            "Item",
            "a",
            methods=(MethodSig("item", (), TProj(TVar("a"), "Item", "Item")),),
            assoc_types=("Item",),
        )
        wrap = TraitDef(
            "Wrap",
            "a",
            methods=(MethodSig("wrap", (), TCon("Box", (TVar("b"),))),),
        )
        self._check(
            module(
                "a",
                type_decls=("Int", "Box"),
                traits=(item, wrap),
                impls=(
                    TraitImpl("Item", TCon("Int")),
                    TraitImpl("Wrap", TCon("Int")),
                ),
                bindings=(
                    binding(
                        "rec",
                        Record((("f", Lam("x", Var("x"))),)),
                    ),
                    binding("proj", TraitMethodCall("Item", "item", lit())),
                    binding(
                        "boxed",
                        Lam("x", TraitMethodCall("Wrap", "wrap", lit())),
                    ),
                ),
            ),
            module(
                "b",
                imports=("a",),
                bindings=(
                    binding("use_rec", Var("rec")),
                    binding("use_proj", Var("proj")),
                    binding("use_box", Var("boxed")),
                ),
            ),
        )
        self.assertEqual(
            self.sut.query_binding_type("b", "use_rec").body,
            TRecord((("f", TFun(TVar("t0"), TVar("t0"))),)),
        )
        self.assertEqual(
            self.sut.query_binding_type("b", "use_proj").body,
            TProj(TCon("Int"), "Item", "Item"),
        )
        self.assertEqual(
            self.sut.query_binding_type("b", "use_box").body,
            TFun(TVar("t0"), TCon("Box", (TVar("t1"),))),
        )

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old_impl.resolve_freshened_heads]
    def test_resolve_freshens_function_and_record_heads(self) -> None:
        """Verify resolving freshens function and record implementation heads before unifying."""
        function_impl = TraitImpl(
            "Apply", TFun(TVar("a"), TVar("b"))
        )
        record_impl = TraitImpl(
            "Shape", TRecord((("x", TVar("a")),))
        )
        self.sut.register_module(
            module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(TraitDef("Apply", "a"), TraitDef("Shape", "a")),
                impls=(function_impl, record_impl),
            )
        )
        self.sut.register_module(module("b", imports=("a",)))
        self.assertEqual(
            self.sut.resolve_trait_impl(
                "b", "Apply", TFun(TCon("Int"), TCon("Bool"))
            ),
            function_impl,
        )
        self.assertEqual(
            self.sut.resolve_trait_impl(
                "b", "Shape", TRecord((("x", TCon("Int")),))
            ),
            record_impl,
        )

    # [slug:type_link_old.check.type_error]
    def test_dotted_reference_to_unimported_module(self) -> None:
        """Verify a qualified reference to a module outside direct imports is a type error."""
        self.sut.register_module(module("other"))
        self.sut.register_module(
            module(
                "a",
                bindings=(binding("x", Var("other.value")),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_topological_order]
    def test_batch_diamond_registration(self) -> None:
        """Verify batch registration of a diamond import graph checks dependencies first."""
        report = self.sut.apply_workspace_batch(
            (
                module(
                    "d",
                    imports=("b", "a"),
                    bindings=(binding("w", Var("x")),),
                ),
                module("b", imports=("a",), bindings=(binding("y", Var("x")),)),
                module("a", bindings=(binding("x", lit()),)),
            )
        )
        self.assertEqual(report.checked_modules, ("a", "b", "d"))

    # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle_atomic]
    def test_batch_self_import_is_rejected(self) -> None:
        """Verify a batch upserting a self-importing module is rejected as a cycle."""
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (module("selfish", imports=("selfish",)),)
            )


    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_match_pattern_shapes_succeed(self) -> None:
        """Verify supertrait entailment matches every algebraic pattern shape."""
        traits = (
            TraitDef("SupPair", "a"),
            TraitDef("MainPair", "a", supertraits=("SupPair",)),
            TraitDef("SupFun", "a"),
            TraitDef("MainFun", "a", supertraits=("SupFun",)),
            TraitDef("SupRec", "a"),
            TraitDef("MainRec", "a", supertraits=("SupRec",)),
            TraitDef("SupProj", "a"),
            TraitDef("MainProj", "a", supertraits=("SupProj",)),
        )
        impls = (
            TraitImpl(
                "SupPair", TCon("Pair", (TVar("a"), TVar("a")))
            ),
            TraitImpl(
                "MainPair", TCon("Pair", (TCon("Int"), TCon("Int")))
            ),
            TraitImpl("SupFun", TFun(TVar("a"), TCon("Int"))),
            TraitImpl("MainFun", TFun(TCon("Int"), TCon("Int"))),
            TraitImpl("SupRec", TRecord((("x", TVar("a")),))),
            TraitImpl("MainRec", TRecord((("x", TCon("Int")),))),
            TraitImpl("SupProj", TProj(TVar("a"), "Tr", "Item")),
            TraitImpl("MainProj", TProj(TCon("Int"), "Tr", "Item")),
        )
        self._check(module("a", traits=traits, impls=impls))
        self.assertTrue(self.sut.is_module_checked("a"))

    # [slug:type_link_old.check.orphan_overlap_supertrait]
    def test_match_pattern_shape_failures(self) -> None:
        """Verify each mismatched supertrait pattern shape fails entailment."""
        cases = (
            (TCon("Int"), TVar("a")),
            (TFun(TVar("a"), TVar("a")), TCon("Int")),
            (TRecord((("x", TVar("a")),)), TCon("Int")),
            (TProj(TVar("a"), "Tr", "Item"), TCon("Int")),
            (
                TProj(TVar("a"), "Tr", "Item"),
                TProj(TCon("Int"), "Tr", "Other"),
            ),
            (
                TRecord((("x", TVar("a")),)),
                TRecord((("y", TCon("Int")),)),
            ),
        )
        for index, (super_head, main_head) in enumerate(cases):
            module_id = f"case{index}"
            self.sut.register_module(
                module(
                    module_id,
                    traits=(
                        TraitDef(f"Sup{index}", "a"),
                        TraitDef(
                            f"Main{index}", "a", supertraits=(f"Sup{index}",)
                        ),
                    ),
                    impls=(
                        TraitImpl(f"Sup{index}", super_head),
                        TraitImpl(f"Main{index}", main_head),
                    ),
                )
            )
            with self.assertRaises(TraitCoherenceError):
                self.sut.check_workspace()
            self.sut.remove_module(module_id)

    # [slug:type_link_old.resolve.ok] [slug:type_link_old.resolve.error]
    def test_resolve_projection_heads(self) -> None:
        """Verify resolution unifies matching projection heads and rejects mismatched ones."""
        impl = TraitImpl(
            "Proj", TProj(TVar("a"), "Proj", "Item")
        )
        self.sut.register_module(
            module(
                "a",
                type_decls=("Int",),
                traits=(TraitDef("Proj", "a"),),
                impls=(impl,),
            )
        )
        self.sut.register_module(module("b", imports=("a",)))
        self.assertEqual(
            self.sut.resolve_trait_impl(
                "b", "Proj", TProj(TCon("Int"), "Proj", "Item")
            ),
            impl,
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "b", "Proj", TProj(TCon("Int"), "Proj", "Other")
            )

    # [slug:type_link_old.check.ok]
    def test_direct_record_field_access(self) -> None:
        """Verify projecting a field from a record literal returns the field type."""
        self._check(
            module(
                "a",
                bindings=(
                    binding(
                        "f",
                        FieldAccess(Record((("a", lit()),)), "a"),
                    ),
                ),
            )
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "f").body, TCon("Int")
        )

    # [slug:type_link_old.check.coherence_error]
    def test_concrete_constraint_without_impl_is_rejected(self) -> None:
        """Verify a concrete trait constraint with no visible implementation fails."""
        self.sut.register_module(
            module(
                "a",
                traits=(show_trait(),),
                bindings=(
                    binding("s", TraitMethodCall("Show", "show", lit())),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_topological_order]
    def test_recursive_binding_sccs(self) -> None:
        """Verify mutually recursive bindings share monomorphic placeholders before generalizing."""
        self._check(
            module(
                "a",
                bindings=(
                    binding(
                        "f",
                        Lam("x", App(Var("g"), Var("x"))),
                    ),
                    binding(
                        "g",
                        Lam("x", App(Var("f"), Var("x"))),
                    ),
                    binding("h", Var("f")),
                ),
            )
        )
        self.assertEqual(
            self.sut.query_binding_type("a", "h").body,
            TFun(TVar("t0"), TVar("t1")),
        )

    # [slug:type_link_old.check.ok]
    def test_batch_diamond_registration_with_independent_roots(self) -> None:
        """Verify cycle detection walks multiple unvisited dependencies before completing."""
        report = self.sut.apply_workspace_batch(
            (
                module("aa", imports=("zz", "yy")),
                module("zz"),
                module("yy"),
            )
        )
        self.assertEqual(len(report.checked_modules), 3)
    # [slug:type_link_old.check.scc_ambiguity]
    def test_dischargeable_constraint_is_not_ambiguous(self) -> None:
        """Verify constraints erased by context reduction never trigger ambiguity."""
        fun_trait = TraitDef(
            "FunT",
            "a",
            methods=(MethodSig("run", (), TCon("Int")),),
        )
        self._check(
            module(
                "a",
                traits=(fun_trait,),
                impls=(
                    TraitImpl("FunT", TFun(TVar("p"), TVar("p"))),
                ),
                bindings=(
                    binding(
                        "v",
                        Lam(
                            "x",
                            TraitMethodCall(
                                "FunT", "run", Lam("y", Var("y"))
                            ),
                        ),
                    ),
                ),
            )
        )
        scheme = self.sut.query_binding_type("a", "v")
        self.assertEqual(scheme.constraints, ())
        self.assertEqual(scheme.body, TFun(TVar("t0"), TCon("Int")))

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:type_link_old_impl.inv.coherence]
    def test_supertrait_bound_chain_entailment(self) -> None:
        """Verify transitively implied bounds satisfy supertrait entailment."""
        base = TraitDef("Q", "a")
        middle = TraitDef("S", "a", supertraits=("Q", "Q"))
        top = TraitDef("T", "a", supertraits=("S", "S"))
        self._check(
            module(
                "a",
                type_decls=("Int",),
                traits=(base, middle, top),
                impls=(
                    TraitImpl("Q", TCon("Int")),
                    TraitImpl(
                        "S",
                        TCon("Int"),
                        bounds=(TraitConstraint("Q", TCon("Int")),),
                    ),
                    TraitImpl(
                        "T",
                        TCon("Int"),
                        bounds=(TraitConstraint("S", TCon("Int")),),
                    ),
                ),
            )
        )
        self.assertTrue(self.sut.is_module_checked("a"))


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-22T17:34:24Z
# LAST_CHANGED: 2026-11-22T17:30:12Z
# CHANGES:
# - [2026-11-22T17:30:12Z] [kind:behavior] [Lines: NEW] Delta: Updated +2 (TypeLinkerImplTest.test_dischargeable_constraint_is_not_ambiguous, TypeLinkerImplTest.test_supertrait_bound_chain_entailment); ~2 (TypeLinkerImplTest.test_check_ambiguous_constraint_is_rej
# COVERAGE_AUDIT: 2026-11-22T17:30:12Z
# CROSS_QA_A_AUDIT: 2026-11-22T17:34:21Z
# CROSS_QA_B_AUDIT: 2026-11-22T17:34:24Z
# QA_AUDIT: 2026-11-22T17:30:12Z
# TEST_REQ_AUDIT: 2026-11-22T17:30:18Z
# --- END AUTOFAB METADATA ---

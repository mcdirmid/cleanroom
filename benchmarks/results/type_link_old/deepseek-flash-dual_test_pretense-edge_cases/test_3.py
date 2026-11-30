"""Unit tests for the incremental Hindley-Milner type linker implementation."""

from __future__ import annotations

import unittest

from support.lib.lifecycle import LifecycleTestCase

from type_link_old.lib_a import type_link_old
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
    TraitMethodCall,
    TypeCheckError,
    TypeTerm,
    UnknownModuleError,
    Var,
)


def make_module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[TraitDef, ...] = (),
    impls: tuple[type_link_old.TraitImpl, ...] = (),
    bindings: tuple[BindingDef, ...] = (),
) -> ModuleDef:
    """Build a module definition from primitive declarations."""
    return ModuleDef(module_id, imports, type_decls, traits, impls, bindings)


def make_binding(name: str, expr: Expr) -> BindingDef:
    """Build a top-level binding definition."""
    return BindingDef(name, expr)


def identity_trait() -> TraitDef:
    """Build a simple local trait with one nullary method."""
    return TraitDef(
        "Show",
        "s",
        methods=(MethodSig("show", (), TCon("String")),),
    )


def simple_bindings() -> tuple[BindingDef, ...]:
    """Build bindings covering every expression form."""
    return (
        make_binding("id", Lam("x", Var("x"))),
        make_binding("one", Lit("Int")),
        make_binding(
            "pair",
            Record((("left", Lit("Int")), ("right", Lit("Bool")))),
        ),
        make_binding("left", FieldAccess(Var("pair"), "left")),
        make_binding(
            "call",
            App(Var("id"), Lit("Int")),
        ),
        make_binding(
            "local",
            Let("y", Lam("z", Var("z")), App(Var("y"), Lit("Int"))),
        ),
        make_binding(
            "expansive",
            Let("y", App(Var("id"), Lit("Int")), Var("y")),
        ),
        make_binding(
            "shown",
            TraitMethodCall("Show", "show", Lit("Int")),
        ),
        make_binding(
            "show_fn",
            Lam("value", TraitMethodCall("Show", "show", Var("value"))),
        ),
    )


class TypeLinkerServiceTest(LifecycleTestCase):
    """Tests for registration, checking, querying, and resolution."""

    target = type_link_old_impl.TypeLinkerImpl

    # [slug:edge.type_link_old.register_empty_module]
    def test_register_module_records_unchecked_state(
        self,
    ) -> None:
        """Verify a fresh registration is recorded, unchecked, and never re-checked."""
        module = make_module("alpha")
        self.sut.register_module(module)  # [slug:type_link_old.register.ok]
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha",))
        self.assertEqual(self.sut.get_module("alpha"), module)
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)  # [slug:type_link_old_impl.register.init_state]

    def test_register_duplicate_module_raises(self) -> None:
        """Verify a repeated module identifier is rejected."""
        self.sut.register_module(make_module("alpha"))
        with self.assertRaises(DuplicateModuleError):  # [slug:type_link_old.register.duplicate]
            self.sut.register_module(make_module("alpha"))

    def test_register_self_import_raises(self) -> None:
        """Verify a module importing itself is rejected."""
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.register.self_cycle]
            self.sut.register_module(make_module("alpha", imports=("alpha",)))

    def test_register_unregistered_import_raises(self) -> None:
        """Verify an unregistered import is rejected."""
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.register.missing_import]
            self.sut.register_module(make_module("alpha", imports=("missing",)))

    def test_register_permits_duplicate_registered_imports(self) -> None:
        """Verify duplicate imports of a registered module are accepted."""
        self.sut.register_module(make_module("base"))
        self.sut.register_module(make_module("alpha", imports=("base", "base")))  # [slug:type_link_old.register.missing_import]
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha", "base"))

    def test_update_unknown_module_raises(self) -> None:
        """Verify updating an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.update.unknown]
            self.sut.update_module(make_module("alpha"))

    def test_update_missing_import_raises(self) -> None:
        """Verify updating to a module with an unregistered import is rejected."""
        self.sut.register_module(make_module("alpha"))
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.update.missing_import]
            self.sut.update_module(make_module("alpha", imports=("missing",)))

    def test_update_cycle_rolls_back(self) -> None:
        """Verify a cyclic update leaves the prior definition and graph intact."""
        self.sut.register_module(make_module("alpha"))
        self.sut.register_module(make_module("beta", imports=("alpha",)))
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.update.cycle_rollback] [slug:type_link_old_impl.inv.acyclic_dag]
            self.sut.update_module(make_module("alpha", imports=("beta",)))
        self.assertEqual(
            self.sut.get_module("alpha"),
            make_module("alpha"),
        )  # [slug:type_link_old_impl.update.preserve_on_error]

    def test_update_replaces_and_invalidates_dependents(self) -> None:
        """Verify replacement invalidates the updated module and its dependents."""
        self.sut.register_module(make_module("alpha"))
        self.sut.register_module(make_module("beta", imports=("alpha",)))
        self.sut.check_workspace()
        replacement = make_module("alpha", bindings=(make_binding("v", Lit("Int")),))
        self.sut.update_module(replacement)
        self.assertEqual(self.sut.get_module("alpha"), replacement)  # [slug:type_link_old.update.ok]
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertFalse(self.sut.is_module_checked("beta"))

    def test_remove_unknown_module_raises(self) -> None:
        """Verify removing an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.remove.unknown]
            self.sut.remove_module("alpha")

    def test_remove_imported_module_raises(self) -> None:
        """Verify removing a module that is still imported is rejected."""
        self.sut.register_module(make_module("base"))
        self.sut.register_module(make_module("alpha", imports=("base",)))
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.remove.imported]
            self.sut.remove_module("base")

    def test_remove_module_succeeds(self) -> None:
        """Verify an unimported module can be removed."""
        self.sut.register_module(make_module("base"))
        self.sut.remove_module("base")  # [slug:type_link_old.remove.ok]
        self.assertEqual(tuple(self.sut.module_ids()), ())

    def test_check_workspace_certifies_modules(self) -> None:
        """Verify checking certifies modules in dependency-first order."""
        self.sut.register_module(
            make_module("alpha", bindings=simple_bindings(), traits=(identity_trait(),))
        )
        self.sut.register_module(make_module("beta", imports=("alpha",)))
        report = self.sut.check_workspace()  # [slug:type_link_old.check.ok]
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, len(simple_bindings()))
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(self.sut.query_binding_type("alpha", "id").quantified, ("t0",))

    def test_check_workspace_skips_clean_modules(self) -> None:
        """Verify a second pass skips already certified modules."""
        self.sut.register_module(make_module("alpha"))
        self.sut.check_workspace()
        report = self.sut.check_workspace()  # [slug:type_link_old.check.ok]
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("alpha",))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_check_workspace_early_cutoff_skips_dependents(self) -> None:
        """Verify an alpha-equivalent upstream replacement skips dependents."""
        self.sut.register_module(make_module("alpha", bindings=(make_binding("id", Lam("x", Var("x"))),)))
        self.sut.register_module(make_module("beta", bindings=(make_binding("bid", Lam("y", Var("y"))),), imports=("alpha",)))
        self.sut.check_workspace()
        renamed = make_module("alpha", bindings=(make_binding("id", Lam("other", Var("other"))),))
        self.sut.update_module(renamed)
        report = self.sut.check_workspace()  # [slug:type_link_old.check.early_cutoff] [slug:type_link_old_impl.check.early_cutoff]
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    def test_check_workspace_rechecks_dependents_after_digest_change(self) -> None:
        """Verify a changed upstream signature forces dependent re-checking."""
        self.sut.register_module(make_module("alpha", bindings=(make_binding("id", Lam("x", Var("x"))),)))
        self.sut.register_module(make_module("beta", bindings=(make_binding("bid", Lam("y", Var("y"))),), imports=("alpha",)))
        self.sut.check_workspace()
        changed = make_module("alpha", bindings=(make_binding("id", Lit("Int")),))
        self.sut.update_module(changed)
        report = self.sut.check_workspace()  # [slug:type_link_old.check.ok]
        self.assertEqual(report.checked_modules, ("alpha", "beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    def test_check_workspace_reports_coherence_failure(self) -> None:
        """Verify a duplicate trait method is reported as a coherence error."""
        duplicate = TraitDef(
            "Show",
            "s",
            methods=(MethodSig("show", (), TCon("String")), MethodSig("show", (), TCon("Int"))),
        )
        self.sut.register_module(make_module("alpha", traits=(duplicate,)))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.coherence_error] [slug:type_link_old_impl.inv.coherence]
            self.sut.check_workspace()
        self.assertFalse(self.sut.is_module_checked("alpha"))  # [slug:type_link_old_impl.check.rollback_on_error]

    def test_check_workspace_reports_type_failure(self) -> None:
        """Verify an application of a non-function reports a type error."""
        module = make_module(
            "alpha",
            bindings=(make_binding("bad", Lam("x", App(Lit("Int"), Var("x")))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.type_error]
            self.sut.check_workspace()

    def test_check_workspace_reports_constraint_scope_ambiguity(self) -> None:
        """Verify a generalized constraint referencing an unscoped variable is rejected."""
        self.sut.register_module(
            make_module("alpha", bindings=(make_binding("id", Lam("x", Var("x"))),))
        )
        self.sut.register_module(
            make_module(
                "beta",
                imports=("alpha",),
                traits=(identity_trait(),),
                bindings=(
                    make_binding(
                        "bad",
                        Lam(
                            "z",
                            App(
                                Lam("y", Lit("Int")),
                                TraitMethodCall("Show", "show", Var("alpha.id")),
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.scc_ambiguity]
            self.sut.check_workspace()

    def test_check_workspace_reports_duplicate_record_fields(self) -> None:
        """Verify duplicate record fields are rejected."""
        module = make_module(
            "alpha",
            bindings=(
                make_binding(
                    "bad",
                    Record((("x", Lit("Int")), ("x", Lit("Int")))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):  # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
            self.sut.check_workspace()

    def test_check_workspace_reports_value_restriction(self) -> None:
        """Verify an expansive top-level binding retaining free variables is rejected."""
        self.sut.register_module(
            make_module(
                "alpha",
                bindings=(
                    make_binding(
                        "choose",
                        Lam("x", Lam("y", Var("x"))),
                    ),
                ),
            )
        )
        self.sut.register_module(
            make_module(
                "beta",
                imports=("alpha",),
                bindings=(
                    make_binding(
                        "bad",
                        App(Var("alpha.choose"), Lit("Int")),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction]
            self.sut.check_workspace()

    def test_check_workspace_reports_orphan_impl(self) -> None:
        """Verify a foreign trait and foreign head violate the orphan rule."""
        impl = type_link_old.TraitImpl("Foreign", TCon("Remote"))
        self.sut.register_module(make_module("alpha", impls=(impl,)))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_workspace_reports_overlapping_impls(self) -> None:
        """Verify overlapping implementation heads are rejected."""
        impls = (
            type_link_old.TraitImpl("Show", TCon("Int")),
            type_link_old.TraitImpl("Show", TCon("Int")),
        )
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(identity_trait(),),
                impls=impls,
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_workspace_reports_supertrait_cycle(self) -> None:
        """Verify a supertrait cycle is rejected."""
        traits = (
            TraitDef("A", "a", supertraits=("B",)),
            TraitDef("B", "b", supertraits=("A",)),
        )
        self.sut.register_module(make_module("alpha", traits=traits))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_workspace_reports_unsatisfied_impl_bound(self) -> None:
        """Verify an implementation bound with no visible entailing implementation is rejected."""
        impl = type_link_old.TraitImpl(
            "Show",
            TCon("Int"),
            bounds=(TraitConstraint("Ord", TCon("Int")),),
        )
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(identity_trait(),),
                impls=(impl,),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_workspace_reports_undeclared_assoc_binding(self) -> None:
        """Verify an implementation binding an undeclared associated type is rejected."""
        trait = TraitDef("Show", "s", assoc_types=("Output",))
        impl = type_link_old.TraitImpl("Show", TCon("Int"), assoc_bindings=(("Missing", TCon("Int")),))
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(trait,),
                impls=(impl,),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_workspace_reports_duplicate_assoc_binding(self) -> None:
        """Verify repeated associated type bindings are rejected."""
        trait = TraitDef("Show", "s", assoc_types=("Output",))
        impl = type_link_old.TraitImpl(
            "Show",
            TCon("Int"),
            assoc_bindings=(("Output", TCon("Int")), ("Output", TCon("Int"))),
        )
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(trait,),
                impls=(impl,),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_workspace_reports_duplicate_trait_assoc_types(self) -> None:
        """Verify duplicate associated type declarations are rejected."""
        trait = TraitDef("Show", "s", assoc_types=("Output", "Output"))
        self.sut.register_module(make_module("alpha", traits=(trait,)))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.orphan_overlap_supertrait]
            self.sut.check_workspace()

    def test_check_workspace_reports_cyclic_bound_discharge(self) -> None:
        """Verify an over-deep concrete constraint discharge chain is rejected."""
        traits = tuple(
            TraitDef(
                f"Chain{index}",
                "c",
                supertraits=(f"Chain{index + 1}",),
                methods=(MethodSig("m", (), TCon("Unit")),),
            )
            for index in range(40)
        )
        module = make_module(
            "alpha",
            traits=traits,
            bindings=(
                make_binding(
                    "deep",
                    Lam("z", TraitMethodCall("Chain0", "m", Lit("Int"))),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_bound_depth]
            self.sut.check_workspace()

    def test_query_unknown_module_raises(self) -> None:
        """Verify querying an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.query.unknown_module]
            self.sut.query_binding_type("alpha", "id")

    def test_query_unchecked_module_raises(self) -> None:
        """Verify querying an unchecked module is rejected."""
        self.sut.register_module(make_module("alpha", bindings=(make_binding("id", Lam("x", Var("x"))),)))
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            self.sut.query_binding_type("alpha", "id")

    def test_query_missing_binding_raises(self) -> None:
        """Verify querying an absent binding of a checked module is rejected."""
        self.sut.register_module(make_module("alpha", bindings=(make_binding("id", Lam("x", Var("x"))),)))
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.query.missing_or_unchecked]
            self.sut.query_binding_type("alpha", "absent")

    def test_query_returns_alpha_normalized_scheme(self) -> None:
        """Verify a binding query returns its canonical alpha-normalized scheme."""
        self.sut.register_module(
            make_module(
                "alpha",
                bindings=(make_binding("id", Lam("outer", Var("outer"))),),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "id")  # [slug:type_link_old.query.ok]
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(scheme.body, TFun(TVar("t0"), TVar("t0")))
        self.assertEqual(scheme.constraints, ())

    def test_query_returns_constrained_scheme(self) -> None:
        """Verify retained trait constraints survive alpha-normalization."""
        self.sut.register_module(
            make_module(
                "alpha",
                traits=(identity_trait(),),
                bindings=(
                    make_binding(
                        "shown",
                        Lam("v", TraitMethodCall("Show", "show", Var("v"))),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "shown")  # [slug:type_link_old.query.ok]
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(
            scheme.constraints,
            (TraitConstraint("Show", TVar("t0")),),
        )

    def test_resolve_unknown_module_raises(self) -> None:
        """Verify resolving through an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.resolve.unknown_module]
            self.sut.resolve_trait_impl("alpha", "Show", TCon("Int"))

    def test_resolve_invisible_trait_raises(self) -> None:
        """Verify resolving an invisible trait is rejected."""
        self.sut.register_module(make_module("alpha"))
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("alpha", "Show", TCon("Int"))

    def test_resolve_returns_unique_impl(self) -> None:
        """Verify the unique visible matching implementation is returned."""
        impl = type_link_old.TraitImpl("Show", TCon("Int"))
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(identity_trait(),),
                impls=(impl,),
            )
        )
        resolved = self.sut.resolve_trait_impl("alpha", "Show", TCon("Int"))  # [slug:type_link_old.resolve.ok]
        self.assertEqual(resolved, impl)

    def test_resolve_zero_matches_raises(self) -> None:
        """Verify a target matching no implementation is rejected."""
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(identity_trait(),),
                impls=(type_link_old.TraitImpl("Show", TCon("Int")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("alpha", "Show", TCon("Bool"))

    def test_resolve_multiple_matches_raises(self) -> None:
        """Verify a target matching several implementations is rejected."""
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(identity_trait(),),
                impls=(
                    type_link_old.TraitImpl("Show", TCon("Int")),
                    type_link_old.TraitImpl("Show", TCon("Bool")),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.resolve.error]
            self.sut.resolve_trait_impl("alpha", "Show", TVar("any"))

    def test_get_module_unknown_raises(self) -> None:
        """Verify fetching an unregistered module is rejected."""
        with self.assertRaises(UnknownModuleError):
            self.sut.get_module("alpha")

    def test_observability_for_unknown_module(self) -> None:
        """Verify observability queries default for unknown modules."""
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 0)
        self.assertEqual(tuple(self.sut.module_ids()), ())

    def test_inference_imports_and_expression_forms(self) -> None:
        """Verify imported signatures, lambdas, lets, records, and field projections infer."""
        self.sut.register_module(
            make_module("base", bindings=(make_binding("id", Lam("x", Var("x"))),))
        )
        self.sut.register_module(
            make_module(
                "alpha",
                imports=("base",),
                traits=(identity_trait(),),
                bindings=(
                    make_binding("qualified", Lam("z", App(Var("base.id"), Var("z")))),
                    make_binding("bare", Lam("z", App(Var("id"), Var("z")))),
                    make_binding(
                        "record",
                        Record((("one", Lit("Int")), ("two", Lit("Bool")))),
                    ),
                    make_binding("project", FieldAccess(Var("record"), "two")),
                    make_binding("function", Lam("q", FieldAccess(Var("q"), "one"))),
                    make_binding(
                        "let_value",
                        Let("f", Lam("a", Var("a")), App(Var("f"), Lit("Int"))),
                    ),
                    make_binding(
                        "let_expansive",
                        Let("v", App(Var("base.id"), Lit("Int")), Var("v")),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_inference_reports_unresolved_references(self) -> None:
        """Verify unresolved, non-direct, and ambiguous references are rejected."""
        self.sut.register_module(make_module("base", bindings=(make_binding("id", Lam("x", Var("x"))),)))
        self.sut.register_module(make_module("middle", imports=("base",)))
        self.sut.register_module(
            make_module(
                "alpha",
                imports=("middle",),
                bindings=(make_binding("bad", Lam("z", Var("base.id"))),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_reports_ambiguous_import(self) -> None:
        """Verify a bare reference exported by several imports is rejected."""
        for module_id in ("left", "right"):
            self.sut.register_module(
                make_module(module_id, bindings=(make_binding("shared", Lam("x", Var("x"))),))
            )
        self.sut.register_module(
            make_module(
                "alpha",
                imports=("left", "right"),
                bindings=(make_binding("bad", Lam("z", Var("shared"))),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_reports_missing_imported_binding(self) -> None:
        """Verify a qualified reference to an absent imported binding is rejected."""
        self.sut.register_module(make_module("base", bindings=(make_binding("id", Lam("x", Var("x"))),)))
        self.sut.register_module(
            make_module(
                "alpha",
                imports=("base",),
                bindings=(make_binding("bad", Lam("z", Var("base.absent"))),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_reports_missing_field(self) -> None:
        """Verify projecting a field absent from a record is rejected."""
        self.sut.register_module(
            make_module(
                "alpha",
                bindings=(
                    make_binding("record", Record((("one", Lit("Int")),))),
                    make_binding("bad", FieldAccess(Var("record"), "two")),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_reports_invisible_trait_dispatch(self) -> None:
        """Verify dispatching through an invisible trait is rejected."""
        self.sut.register_module(
            make_module(
                "alpha",
                bindings=(
                    make_binding("bad", TraitMethodCall("Show", "show", Lit("Int"))),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_inference_reports_missing_trait_method(self) -> None:
        """Verify dispatching an undeclared trait method is rejected."""
        self.sut.register_module(
            make_module(
                "alpha",
                traits=(identity_trait(),),
                bindings=(
                    make_binding("bad", TraitMethodCall("Show", "hide", Lit("Int"))),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    def test_inference_reports_trait_arity_mismatch(self) -> None:
        """Verify dispatching a trait method with the wrong arity is rejected."""
        trait = TraitDef(
            "Show",
            "s",
            methods=(MethodSig("show", (TCon("Int"),), TCon("String")),),
        )
        self.sut.register_module(
            make_module(
                "alpha",
                traits=(trait,),
                bindings=(make_binding("bad", TraitMethodCall("Show", "show", Lit("Int"))),),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_reports_trait_dispatch_type_mismatch(self) -> None:
        """Verify a trait method argument contradicting the signature is rejected."""
        trait = TraitDef(
            "Show",
            "s",
            methods=(MethodSig("show", (TCon("Int"),), TCon("String")),),
        )
        self.sut.register_module(
            make_module(
                "alpha",
                traits=(trait,),
                bindings=(
                    make_binding(
                        "bad",
                        TraitMethodCall("Show", "show", Lit("Int"), (Lit("Bool"),)),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_reports_duplicate_binding_names(self) -> None:
        """Verify duplicate top-level binding names are rejected."""
        self.sut.register_module(
            make_module(
                "alpha",
                bindings=(
                    make_binding("same", Lit("Int")),
                    make_binding("same", Lit("Bool")),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_reports_duplicate_declared_record_fields(self) -> None:
        """Verify duplicate record fields in a trait signature are rejected."""
        trait = TraitDef(
            "Show",
            "s",
            methods=(
                MethodSig(
                    "show",
                    (TRecord((("f", TCon("Int")), ("f", TCon("Bool")))),),
                    TCon("String"),
                ),
            ),
        )
        self.sut.register_module(make_module("alpha", traits=(trait,)))
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):  # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
            self.sut.check_workspace()

    def test_inference_reports_duplicate_impl_head_fields(self) -> None:
        """Verify duplicate record fields in an implementation head are rejected."""
        impl = type_link_old.TraitImpl(
            "Show",
            TRecord((("f", TCon("Int")), ("f", TCon("Bool")))),
        )
        self.sut.register_module(
            make_module(
                "alpha",
                traits=(identity_trait(),),
                impls=(impl,),
            )
        )
        with self.assertRaises((TypeCheckError, TraitCoherenceError)):  # [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields]
            self.sut.check_workspace()


    def test_inference_parameterized_head_matching(self) -> None:
        """Verify parameterized implementation heads freshen and unify structurally."""
        trait = TraitDef("Show", "s")
        impl = type_link_old.TraitImpl("Show", TCon("Box", (TVar("a"),)))
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Box", "Int"),
                traits=(trait,),
                impls=(impl,),
            )
        )
        resolved = self.sut.resolve_trait_impl(
            "alpha",
            "Show",
            TCon("Box", (TCon("Int"),)),
        )
        self.assertEqual(resolved, impl)

    def test_resolve_rejects_mismatched_constructor_heads(self) -> None:
        """Verify implementation heads with different constructors do not match."""
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Box", "Int", "Bool"),
                traits=(TraitDef("Show", "s"),),
                impls=(type_link_old.TraitImpl("Show", TCon("Box", (TVar("a"),))),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "alpha",
                "Show",
                TCon("Box", (TCon("Int"), TCon("Bool"))),
            )

    def test_resolve_rejects_mismatched_projection_heads(self) -> None:
        """Verify implementation heads with distinct projections do not match."""
        trait = TraitDef("Show", "s", assoc_types=("Out",))
        impl = type_link_old.TraitImpl("Show", TProj(TCon("Int"), "Show", "Out"))
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(trait,),
                impls=(impl,),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "alpha",
                "Show",
                TProj(TCon("Bool"), "Show", "Out"),
            )

    def test_resolve_rejects_mismatched_projection_qualifiers(self) -> None:
        """Verify projections naming another trait or associated type do not match."""
        trait = TraitDef("Show", "s", assoc_types=("Out",))
        impl = type_link_old.TraitImpl("Show", TProj(TCon("Int"), "Show", "Out"))
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(trait,),
                impls=(impl,),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "alpha",
                "Show",
                TProj(TCon("Int"), "Other", "Out"),
            )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "alpha",
                "Show",
                TProj(TCon("Int"), "Show", "Other"),
            )

    def test_resolve_skips_impls_of_other_traits(self) -> None:
        """Verify resolution ignores visible implementations of unrelated traits."""
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(TraitDef("Show", "s"), TraitDef("Ord", "o")),
                impls=(
                    type_link_old.TraitImpl("Ord", TCon("Int")),
                    type_link_old.TraitImpl("Show", TCon("Int")),
                ),
            )
        )
        resolved = self.sut.resolve_trait_impl("alpha", "Show", TCon("Int"))
        self.assertEqual(resolved.trait_name, "Show")

    def test_inference_covers_projection_and_record_signatures(self) -> None:
        """Verify projection terms, records, and parameterized boxes infer successfully."""
        trait = TraitDef(
            "Show",
            "s",
            supertraits=(),
            methods=(
                MethodSig("show", (), TCon("String")),
                MethodSig(
                    "assoc",
                    (),
                    TProj(TCon("Box", (TCon("Int"),)), "Show", "Output"),
                ),
            ),
            assoc_types=("Output",),
        )
        meta = TraitDef(
            "Meta",
            "m",
            methods=(
                MethodSig(
                    "tag",
                    (TRecord((("left", TCon("Int")), ("right", TVar("m")))),),
                    TCon("String"),
                ),
            ),
        )
        module = make_module(
            "alpha",
            traits=(trait, meta),
            bindings=(
                make_binding("project", Lam("z", TraitMethodCall("Show", "assoc", Var("z")))),
                make_binding(
                    "record_call",
                    Lam(
                        "z",
                        TraitMethodCall(
                            "Meta",
                            "tag",
                            Var("z"),
                            (
                                Record(
                                    (("left", Lit("Int")), ("right", Lit("Bool")))
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_inference_rejects_record_field_set_mismatch(self) -> None:
        """Verify unifying records with different field sets is rejected."""
        module = make_module(
            "alpha",
            bindings=(
                make_binding(
                    "bad",
                    App(
                        Lam("r", FieldAccess(Var("r"), "left")),
                        Record((("left", Lit("Int")), ("right", Lit("Bool")))),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_rejects_function_field_projection(self) -> None:
        """Verify projecting a field from a function type is rejected."""
        module = make_module(
            "alpha",
            bindings=(
                make_binding("bad", FieldAccess(Lam("x", Var("x")), "field")),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_rejects_projection_field_projection(self) -> None:
        """Verify projecting a field from an associated type projection is rejected."""
        trait = TraitDef(
            "Show",
            "s",
            methods=(
                MethodSig("assoc", (), TProj(TCon("Int"), "Show", "Output")),
            ),
            assoc_types=("Output",),
        )
        module = make_module(
            "alpha",
            traits=(trait,),
            bindings=(
                make_binding(
                    "bad",
                    Lam(
                        "z",
                        FieldAccess(
                            TraitMethodCall("Show", "assoc", Var("z")),
                            "field",
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_rejects_recursive_occurs_binding(self) -> None:
        """Verify a self-application violating the occurs check is rejected."""
        module = make_module(
            "alpha",
            bindings=(make_binding("bad", Lam("x", App(Var("x"), Var("x")))),),
        )
        self.sut.register_module(module)
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    def test_inference_of_mutually_recursive_bindings(self) -> None:
        """Verify mutually recursive bindings share a monomorphic component."""
        module = make_module(
            "alpha",
            bindings=(
                make_binding("f", Lam("a", App(Var("g"), Var("a")))),
                make_binding("g", Lam("b", App(Var("f"), Var("b")))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_inference_retains_subsumed_supertrait_bounds(self) -> None:
        """Verify supertrait-subsumed constraints are dropped on the same target."""
        base = TraitDef("Base", "b", methods=(MethodSig("base", (), TCon("String")),))
        derived = TraitDef(
            "Derived",
            "d",
            supertraits=("Base",),
            methods=(MethodSig("derived", (), TCon("String")),),
        )
        module = make_module(
            "alpha",
            traits=(base, derived),
            bindings=(
                make_binding(
                    "both",
                    Lam(
                        "z",
                        Record(
                            (
                                ("a", TraitMethodCall("Derived", "derived", Var("z"))),
                                ("b", TraitMethodCall("Base", "base", Var("z"))),
                            )
                        ),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_inference_discharges_missing_supertrait_constraint(self) -> None:
        """Verify a concrete constraint on an undeclared supertrait is retained."""
        trait = TraitDef(
            "Show",
            "s",
            supertraits=("Missing",),
            methods=(MethodSig("show", (), TCon("String")),),
        )
        module = make_module(
            "alpha",
            traits=(trait,),
            bindings=(
                make_binding(
                    "concrete",
                    Lam("z", TraitMethodCall("Show", "show", Lit("Int"))),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))

    def test_check_workspace_certifies_diamond_import_closure(self) -> None:
        """Verify a diamond import closure is collected once and certifies."""
        self.sut.register_module(make_module("core"))
        self.sut.register_module(make_module("left", imports=("core",)))
        self.sut.register_module(make_module("right", imports=("core",)))
        self.sut.register_module(
            make_module("top", imports=("left", "right"))
        )
        report = self.sut.check_workspace()
        self.assertEqual(
            report.checked_modules,
            ("core", "left", "right", "top"),
        )

    def test_check_workspace_certifies_coherent_impls(self) -> None:
        """Verify legal impls with entailed bounds and associated bindings certify."""
        ord_trait = TraitDef("Ord", "o")
        show_trait = TraitDef(
            "Show",
            "s",
            methods=(MethodSig("show", (TVar("s"),), TCon("String")),),
            assoc_types=("Output",),
        )
        impls = (
            type_link_old.TraitImpl("Ord", TCon("Bool")),
            type_link_old.TraitImpl("Ord", TCon("Int")),
            type_link_old.TraitImpl(
                "Show",
                TCon("Int"),
                bounds=(TraitConstraint("Ord", TCon("Int")),),
                assoc_bindings=(("Output", TCon("String")),),
            ),
            type_link_old.TraitImpl("Show", TCon("Bool")),
        )
        module = make_module(
            "alpha",
            type_decls=("Int", "Bool", "String"),
            traits=(ord_trait, show_trait),
            impls=impls,
            bindings=(
                make_binding(
                    "shown",
                    Lam(
                        "z",
                        TraitMethodCall("Show", "show", Var("z"), (Lit("Int"),)),
                    ),
                ),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))


class TypeLinkerBatchTest(LifecycleTestCase):
    """Tests for atomic workspace batch application."""

    target = type_link_old_impl.TypeLinkerImpl

    def test_batch_registers_updates_and_removes(self) -> None:
        """Verify a batch atomically registers, updates, and removes modules."""
        self.sut.apply_workspace_batch(
            (make_module("alpha"), make_module("obsolete")),
        )
        report = self.sut.apply_workspace_batch(
            (make_module("beta", imports=("alpha",), bindings=(make_binding("v", Lit("Int")),)),),
            ("obsolete",),
        )
        self.assertEqual(report.checked_modules, ("beta",))  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(report.skipped_modules, ("alpha",))
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha", "beta"))

    def test_batch_unknown_removal_raises(self) -> None:
        """Verify removing an unregistered module in a batch is rejected."""
        with self.assertRaises(UnknownModuleError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch((), ("missing",))

    def test_batch_removal_still_imported_raises(self) -> None:
        """Verify removing a still imported module in a batch is rejected."""
        self.sut.register_module(make_module("base"))
        self.sut.register_module(make_module("alpha", imports=("base",)))
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.removal_error]
            self.sut.apply_workspace_batch((), ("base",))

    def test_batch_missing_import_raises(self) -> None:
        """Verify a batch introducing an unregistered import is rejected."""
        with self.assertRaises(MissingImportError):  # [slug:type_link_old.batch.missing_import]
            self.sut.apply_workspace_batch(
                (make_module("alpha", imports=("missing",)),),
            )

    def test_batch_cycle_raises(self) -> None:
        """Verify a batch introducing an import cycle is rejected."""
        with self.assertRaises(ModuleDependencyCycleError):  # [slug:type_link_old.batch.cycle]
            self.sut.apply_workspace_batch(
                (
                    make_module("alpha", imports=("beta",)),
                    make_module("beta", imports=("alpha",)),
                ),
            )

    def test_batch_coherence_failure_is_atomic(self) -> None:
        """Verify a coherence failure leaves the prior workspace untouched."""
        self.sut.register_module(make_module("alpha"))
        self.sut.check_workspace()
        bad = TraitDef(
            "Show",
            "s",
            methods=(MethodSig("show", (), TCon("String")), MethodSig("show", (), TCon("Int"))),
        )
        with self.assertRaises(TraitCoherenceError):  # [slug:type_link_old.batch.coherence_error] [slug:type_link_old_impl.batch.staged_atomicity]
            self.sut.apply_workspace_batch(
                (make_module("beta", traits=(bad,)),),
            )
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha",))
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_batch_type_failure_is_atomic(self) -> None:
        """Verify a type failure leaves the prior workspace untouched."""
        self.sut.register_module(make_module("alpha"))
        self.sut.check_workspace()
        bad = make_module(
            "beta",
            bindings=(make_binding("bad", Lam("x", App(Lit("Int"), Var("x")))),),
        )
        with self.assertRaises(TypeCheckError):  # [slug:type_link_old.batch.type_error] [slug:type_link_old_impl.batch.staged_atomicity]
            self.sut.apply_workspace_batch((bad,))
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha",))

    def test_batch_requesting_removal_of_retained_import_is_atomic(self) -> None:
        """Verify a failed removal leaves the registered workspace untouched."""
        self.sut.register_module(make_module("base"))
        self.sut.register_module(make_module("alpha", imports=("base",)))
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((), ("base",))
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha", "base"))

    def test_batch_update_replaces_existing_module(self) -> None:
        """Verify a batch upsert replaces an existing module and rechecks it."""
        self.sut.register_module(make_module("alpha", bindings=(make_binding("v", Lit("Int")),)))
        report = self.sut.apply_workspace_batch(
            (make_module("alpha", bindings=(make_binding("v", Lit("Bool")),)),),
        )
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_batch_failure_preserves_certified_snapshots(self) -> None:
        """Verify a failed batch preserves certified snapshots and counters."""
        self.sut.register_module(make_module("alpha", bindings=(make_binding("v", Lit("Int")),)))
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                (
                    make_module(
                        "alpha",
                        bindings=(make_binding("v", Lit("Bool")),),
                    ),
                    make_module(
                        "beta",
                        bindings=(make_binding("bad", Lam("x", App(Lit("Int"), Var("x")))),),
                    ),
                ),
            )
        self.assertEqual(self.sut.query_binding_type("alpha", "v"), Scheme((), TCon("Int")))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)

    def test_batch_removal_of_unimported_module(self) -> None:
        """Verify a batch removal of an unimported module succeeds."""
        self.sut.register_module(make_module("obsolete"))
        report = self.sut.apply_workspace_batch((), ("obsolete",))  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(tuple(self.sut.module_ids()), ())

    def test_batch_removal_leaves_unrelated_modules_registered(self) -> None:
        """Verify removing one module leaves unrelated modules registered."""
        self.sut.register_module(make_module("base"))
        self.sut.register_module(make_module("unused"))
        report = self.sut.apply_workspace_batch((), ("unused",))  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(report.checked_modules, ("base",))
        self.assertEqual(tuple(self.sut.module_ids()), ("base",))

    def test_batch_removal_keeps_surviving_imports_valid(self) -> None:
        """Verify removing an unrelated module leaves imported modules registered."""
        self.sut.register_module(make_module("core"))
        self.sut.register_module(make_module("alpha", imports=("core",)))
        self.sut.register_module(make_module("unused"))
        report = self.sut.apply_workspace_batch((), ("unused",))  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(report.checked_modules, ("core", "alpha"))
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha", "core"))


class TypeLinkerEdgeCaseTest(LifecycleTestCase):
    """Documented edge-case coverage for the type linker contracts."""

    target = type_link_old_impl.TypeLinkerImpl

    # [slug:edge.type_link_old.check_empty_workspace] [slug:edge.type_link_old_impl.check_empty_workspace] [slug:edge.type_link_old_impl.empty_registry_invariants] [slug:edge.type_link_old_impl.test_only_accessors] [slug:edge.type_link_old.test_only_accessors]
    def test_empty_workspace_reports_and_accessors(self) -> None:
        """Verify an empty workspace reports empty results and vacuous accessors."""
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        empty_batch = self.sut.apply_workspace_batch((), ())  # [slug:edge.type_link_old.batch_empty] [slug:edge.type_link_old_impl.batch_empty]
        self.assertEqual(empty_batch.checked_modules, ())
        self.assertEqual(empty_batch.skipped_modules, ())
        self.assertEqual(empty_batch.total_bindings, 0)
        self.assertEqual(tuple(self.sut.module_ids()), ())
        self.assertFalse(self.sut.is_module_checked("missing"))
        self.assertEqual(self.sut.recheck_count("missing"), 0)
        with self.assertRaises(UnknownModuleError):
            self.sut.get_module("missing")

    # [slug:edge.type_link_old.check_dependency_order] [slug:edge.type_link_old_impl.check_topological_order] [slug:type_link_old.check.ok]
    def test_dependency_first_order_from_batch_upserts(self) -> None:
        """Verify dependents are certified only after their imports regardless of upsert order."""
        report = self.sut.apply_workspace_batch(
            (
                make_module("top", imports=("mid",)),
                make_module("mid", imports=("base",)),
                make_module("base"),
            )
        )
        self.assertEqual(report.checked_modules, ("base", "mid", "top"))

    # [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_invalidation] [slug:edge.type_link_old_impl.update_invalidates_dependents]
    def test_update_invalidates_multi_hop_dependents(self) -> None:
        """Verify an update invalidates dependents reached through two or more imports."""
        self.sut.register_module(make_module("core"))
        self.sut.register_module(make_module("mid", imports=("core",)))
        self.sut.register_module(make_module("top", imports=("mid",)))
        self.sut.check_workspace()
        self.sut.update_module(
            make_module("core", bindings=(make_binding("value", Lit("Int")),))
        )
        self.assertFalse(self.sut.is_module_checked("core"))
        self.assertFalse(self.sut.is_module_checked("mid"))
        self.assertFalse(self.sut.is_module_checked("top"))

    # [slug:edge.type_link_old.update_identical_definition] [slug:type_link_old.update.ok] [slug:edge.type_link_old_impl.update_invalidates_dependents]
    def test_update_identical_definition_still_invalidates(self) -> None:
        """Verify updating with an identical definition still invalidates dependents."""
        original = make_module(
            "alpha",
            bindings=(make_binding("id", Lam("x", Var("x"))),),
        )
        self.sut.register_module(original)
        self.sut.register_module(
            make_module("beta", imports=("alpha",))
        )
        self.sut.check_workspace()
        self.sut.update_module(
            make_module(
                "alpha",
                bindings=(make_binding("id", Lam("x", Var("x"))),),
            )
        )
        self.assertFalse(self.sut.is_module_checked("alpha"))
        self.assertFalse(self.sut.is_module_checked("beta"))
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    # [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_unregistered_import] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_preserve_on_import_error]
    def test_update_missing_import_preserves_certified_state(self) -> None:
        """Verify a rejected import update preserves definitions, snapshots, and counters."""
        self.sut.register_module(
            make_module("alpha", bindings=(make_binding("value", Lit("Int")),))
        )
        self.sut.register_module(make_module("beta", imports=("alpha",)))
        self.sut.check_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.update_module(
                make_module("alpha", imports=("missing",))
            )
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertTrue(self.sut.is_module_checked("beta"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(self.sut.recheck_count("beta"), 1)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value"),
            Scheme((), TCon("Int")),
        )
        self.assertEqual(
            self.sut.get_module("alpha").imports,
            (),
        )

    # [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_multi_hop_cycle_rollback] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_preserve_on_cycle] [slug:type_link_old_impl.inv.acyclic_dag]
    def test_update_multi_hop_cycle_preserves_certified_state(self) -> None:
        """Verify a multi-hop cycle rollback preserves every certified snapshot."""
        self.sut.register_module(
            make_module("a", bindings=(make_binding("value", Lit("Int")),))
        )
        self.sut.register_module(make_module("b", imports=("a",)))
        self.sut.register_module(make_module("c", imports=("b",)))
        self.sut.check_workspace()
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.update_module(make_module("a", imports=("c",)))
        self.assertTrue(self.sut.is_module_checked("a"))
        self.assertTrue(self.sut.is_module_checked("b"))
        self.assertTrue(self.sut.is_module_checked("c"))
        self.assertEqual(self.sut.recheck_count("a"), 1)
        self.assertEqual(self.sut.get_module("a").imports, ())
        self.assertEqual(
            self.sut.query_binding_type("a", "value"),
            Scheme((), TCon("Int")),
        )

    # [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate] [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_cycle] [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_unregistered_import] [slug:edge.type_link_old.register_repeated_import] [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_init_state] [slug:edge.type_link_old_impl.register_prevalidation] [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_module]
    def test_registration_and_update_failures_leave_state_unchanged(self) -> None:
        """Verify failed registration and update attempts never mutate workspace state."""
        self.sut.register_module(
            make_module("base", bindings=(make_binding("value", Lit("Int")),))
        )
        self.sut.check_workspace()
        with self.assertRaises(DuplicateModuleError):
            self.sut.register_module(make_module("base"))
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.register_module(make_module("loop", imports=("loop",)))
        with self.assertRaises(MissingImportError) as caught:
            self.sut.register_module(make_module("broken", imports=("missing",)))
        self.assertIsInstance(caught.exception, MissingImportError)
        self.assertEqual(caught.exception.missing_import, "missing")
        with self.assertRaises(UnknownModuleError):
            self.sut.update_module(make_module("ghost"))
        self.assertEqual(tuple(self.sut.module_ids()), ("base",))
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.sut.register_module(
            make_module("repeat", imports=("base", "base"))
        )
        self.assertFalse(self.sut.is_module_checked("repeat"))
        self.assertEqual(self.sut.recheck_count("repeat"), 0)

    # [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown_module] [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_still_imported] [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_leaf_module] [slug:edge.type_link_old_impl.remove_preserves_on_error] [slug:edge.type_link_old_impl.remove_leaf_cleanup] [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.test_only_accessors]
    def test_removal_errors_and_leaf_cleanup(self) -> None:
        """Verify failed removals preserve state while leaf removal discards all state."""
        self.sut.register_module(
            make_module("base", bindings=(make_binding("value", Lit("Int")),))
        )
        self.sut.register_module(
            make_module("leaf", imports=("base",), bindings=(make_binding("other", Lit("Bool")),))
        )
        self.sut.check_workspace()
        with self.assertRaises(UnknownModuleError):
            self.sut.remove_module("ghost")
        with self.assertRaises(MissingImportError) as caught:
            self.sut.remove_module("base")
        self.assertIsInstance(caught.exception, MissingImportError)
        self.assertEqual(caught.exception.missing_import, "base")
        self.assertEqual(tuple(self.sut.module_ids()), ("base", "leaf"))
        self.assertTrue(self.sut.is_module_checked("base"))
        self.assertTrue(self.sut.is_module_checked("leaf"))
        self.assertEqual(self.sut.recheck_count("base"), 1)
        self.sut.remove_module("leaf")
        self.assertEqual(tuple(self.sut.module_ids()), ("base",))
        self.assertFalse(self.sut.is_module_checked("leaf"))
        self.assertEqual(self.sut.recheck_count("leaf"), 0)
        with self.assertRaises(UnknownModuleError):
            self.sut.get_module("leaf")
        self.assertTrue(self.sut.is_module_checked("base"))

    # [slug:type_link_old.check.ok] [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old.check_partial_rollback] [slug:edge.type_link_old_impl.check_partial_rollback]
    def test_check_workspace_partial_rollback(self) -> None:
        """Verify a mid-pass type failure preserves prior certifications and counters."""
        self.sut.register_module(
            make_module("alpha", bindings=(make_binding("value", Lit("Int")),))
        )
        self.sut.check_workspace()
        self.sut.register_module(
            make_module(
                "beta",
                imports=("alpha",),
                bindings=(
                    make_binding("bad", Lam("x", App(Lit("Int"), Var("x")))),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertFalse(self.sut.is_module_checked("beta"))
        self.assertEqual(self.sut.recheck_count("beta"), 0)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value"),
            Scheme((), TCon("Int")),
        )

    # [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_type_error_rollback] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_observable_rollback] [slug:edge.type_link_old_impl.batch_upsert_atomicity]
    def test_batch_upsert_atomicity_with_earlier_success(self) -> None:
        """Verify a later failing upsert discards an earlier successful upsert."""
        self.sut.register_module(
            make_module("alpha", bindings=(make_binding("value", Lit("Int")),))
        )
        self.sut.check_workspace()
        with self.assertRaises(TypeCheckError):
            self.sut.apply_workspace_batch(
                (
                    make_module("gamma"),
                    make_module(
                        "beta",
                        bindings=(
                            make_binding("bad", Lam("x", App(Lit("Int"), Var("x")))),
                        ),
                    ),
                )
            )
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha",))
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.assertEqual(
            self.sut.query_binding_type("alpha", "value"),
            Scheme((), TCon("Int")),
        )

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_duplicate_upserts] [slug:edge.type_link_old_impl.batch_duplicate_ids]
    def test_batch_duplicate_upserts_and_removal_overlap(self) -> None:
        """Verify duplicate upserts and upsert/removal overlap commit deterministically."""
        self.sut.apply_workspace_batch(
            (
                make_module("target", bindings=(make_binding("value", Lit("Int")),)),
                make_module("target", bindings=(make_binding("value", Lit("Bool")),)),
            )
        )
        self.assertEqual(tuple(self.sut.module_ids()), ("target",))
        self.assertEqual(
            self.sut.query_binding_type("target", "value"),
            Scheme((), TCon("Bool")),
        )
        self.sut.register_module(
            make_module("both", bindings=(make_binding("value", Lit("Int")),))
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (make_module("both", bindings=(make_binding("value", Lit("Bool")),)),),
            ("both",),
        )
        self.assertEqual(report.checked_modules, ("both",))
        self.assertEqual(tuple(self.sut.module_ids()), ("both", "target"))
        self.assertEqual(
            self.sut.query_binding_type("both", "value"),
            Scheme((), TCon("Bool")),
        )

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_remove_then_reimport] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_remove_and_reimport]
    def test_batch_remove_then_reimport_uses_staged_graph(self) -> None:
        """Verify removal and reimport are validated against the post-application graph."""
        self.sut.register_module(make_module("removed"))
        self.sut.register_module(make_module("kept"))
        self.sut.check_workspace()
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch(
                (make_module("reimport", imports=("removed",)),),
                ("removed",),
            )
        self.assertEqual(tuple(self.sut.module_ids()), ("kept", "removed"))
        report = self.sut.apply_workspace_batch(
            (make_module("reimport", imports=("kept",)),),
            ("removed",),
        )
        self.assertEqual(report.checked_modules, ("reimport",))
        self.assertEqual(report.skipped_modules, ("kept",))
        self.assertEqual(tuple(self.sut.module_ids()), ("kept", "reimport"))

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_remove_then_reimport] [slug:edge.type_link_old_impl.batch_remove_and_reimport]
    def test_batch_remove_and_replace_importer_commits(self) -> None:
        """Verify a batch removing an import and rewriting its importer validates the staged graph."""
        self.sut.register_module(make_module("old"))
        self.sut.register_module(
            make_module(
                "consumer",
                imports=("old",),
                bindings=(make_binding("value", Lit("Int")),),
            )
        )
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (make_module("consumer", bindings=(make_binding("value", Lit("Int")),)),),
            ("old",),
        )
        self.assertEqual(report.checked_modules, ("consumer",))
        self.assertEqual(tuple(self.sut.module_ids()), ("consumer",))
        self.assertEqual(self.sut.get_module("consumer").imports, ())
        self.assertEqual(self.sut.recheck_count("consumer"), 2)

    # [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old_impl.batch_duplicate_ids] [slug:type_link_old_impl.check.early_cutoff]
    def test_batch_identical_upsert_re_certifies_module(self) -> None:
        """Verify an identical batch upsert re-certifies the updated module."""
        module = make_module(
            "alpha",
            bindings=(make_binding("id", Lam("x", Var("x"))),),
        )
        self.sut.register_module(module)
        self.sut.register_module(make_module("beta", imports=("alpha",)))
        self.sut.check_workspace()
        report = self.sut.apply_workspace_batch(
            (
                make_module(
                    "alpha",
                    bindings=(make_binding("id", Lam("x", Var("x"))),),
                ),
            )
        )
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 1)

    # [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_three_module_cycle]
    def test_batch_three_module_cycle_raises(self) -> None:
        """Verify a three-module cycle in a batch is rejected before committing."""
        with self.assertRaises(ModuleDependencyCycleError):
            self.sut.apply_workspace_batch(
                (
                    make_module("a", imports=("b",)),
                    make_module("b", imports=("c",)),
                    make_module("c", imports=("a",)),
                )
            )
        self.assertEqual(tuple(self.sut.module_ids()), ())

    # [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_error] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_removal_atomicity]
    def test_batch_removal_errors_leave_workspace_unchanged(self) -> None:
        """Verify failed batch removals leave every registered module untouched."""
        self.sut.register_module(make_module("base"))
        self.sut.register_module(make_module("alpha", imports=("base",)))
        self.sut.check_workspace()
        with self.assertRaises(UnknownModuleError):
            self.sut.apply_workspace_batch((), ("ghost",))
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch((), ("base",))
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha", "base"))
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertTrue(self.sut.is_module_checked("base"))

    # [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.batch_coherence_error] [slug:type_link_old_impl.batch.staged_atomicity] [slug:type_link_old_impl.inv.coherence]
    def test_batch_coherence_error_rolls_back(self) -> None:
        """Verify a coherence violation in a batch commits nothing."""
        self.sut.register_module(make_module("alpha"))
        self.sut.check_workspace()
        bad = TraitDef(
            "Show",
            "s",
            methods=(
                MethodSig("show", (), TCon("String")),
                MethodSig("show", (), TCon("Int")),
            ),
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.apply_workspace_batch((make_module("beta", traits=(bad,)),))
        self.assertEqual(tuple(self.sut.module_ids()), ("alpha",))
        self.assertTrue(self.sut.is_module_checked("alpha"))

    # [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import]
    def test_batch_missing_import_rolls_back(self) -> None:
        """Verify a batch leaving an unregistered import commits nothing."""
        with self.assertRaises(MissingImportError):
            self.sut.apply_workspace_batch(
                (make_module("alpha", imports=("missing",)),),
            )
        self.assertEqual(tuple(self.sut.module_ids()), ())

    # [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_scc_ambiguity] [slug:edge.type_link_old.check_scc_partitioning]
    def test_scc_partitioning_self_and_mutual_recursion(self) -> None:
        """Verify single and mutually recursive binding components certify together."""
        module = make_module(
            "alpha",
            bindings=(
                make_binding("self", Lam("x", App(Var("self"), Var("x")))),
                make_binding("f", Lam("a", App(Var("g"), Var("a")))),
                make_binding("g", Lam("b", App(Var("f"), Var("b")))),
            ),
        )
        self.sut.register_module(module)
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.assertTrue(
            self.sut.query_binding_type("alpha", "f").quantified
        )

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_head] [slug:edge.type_link_old.check_supertrait_cycle]
    def test_orphan_head_forms_and_direct_supertrait_cycle(self) -> None:
        """Verify bare variable and remote heads violate orphan rules, and trait cycles fail."""
        self.sut.register_module(
            make_module("alpha", impls=(type_link_old.TraitImpl("Foreign", TVar("head")),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("alpha")
        self.sut.register_module(
            make_module("beta", impls=(type_link_old.TraitImpl("Foreign", TCon("Remote")),))
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()
        self.sut.remove_module("beta")
        self.sut.register_module(
            make_module(
                "gamma",
                traits=(
                    TraitDef("A", "a", supertraits=("B",)),
                    TraitDef("B", "b", supertraits=("A",)),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_overlapping_impls]
    def test_overlapping_parameterized_impls(self) -> None:
        """Verify freshened parameterized implementation heads overlap."""
        module = make_module(
            "alpha",
            type_decls=("List",),
            traits=(TraitDef("Show", "s"),),
            impls=(
                type_link_old.TraitImpl("Show", TCon("List", (TVar("a"),))),
                type_link_old.TraitImpl("Show", TCon("List", (TVar("b"),))),
            ),
        )
        self.sut.register_module(module)
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_skip] [slug:edge.type_link_old.check_early_cutoff_body_only] [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_early_cutoff_skip] [slug:edge.type_link_old_impl.check_digest_alpha_equivalence] [slug:edge.type_link_old_impl.check_dependent_recheck_count]
    def test_alpha_equivalent_digest_and_dependent_recheck(self) -> None:
        """Verify alpha-equivalent bodies trigger cutoff and changed dependents re-check once."""
        self.sut.register_module(
            make_module("alpha", bindings=(make_binding("id", Lam("x", Var("x"))),))
        )
        self.sut.register_module(
            make_module(
                "beta",
                imports=("alpha",),
                bindings=(make_binding("bid", Lam("y", Var("y"))),),
            )
        )
        self.sut.check_workspace()
        self.sut.update_module(
            make_module("alpha", bindings=(make_binding("id", Lam("p", Var("p"))),))
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("alpha",))
        self.assertEqual(report.skipped_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.assertEqual(self.sut.recheck_count("beta"), 1)
        self.sut.update_module(
            make_module(
                "beta",
                imports=("alpha",),
                bindings=(make_binding("bid", Lam("q", Var("q"))),),
            )
        )
        report = self.sut.check_workspace()
        self.assertEqual(report.checked_modules, ("beta",))
        self.assertEqual(self.sut.recheck_count("beta"), 2)

    # [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.closure_indirect_imports]
    def test_indirect_closure_visibility(self) -> None:
        """Verify implementations from indirect imports are visible in the closure."""
        impl = type_link_old.TraitImpl("Show", TCon("Int"))
        self.sut.register_module(
            make_module(
                "core",
                type_decls=("Int",),
                traits=(TraitDef("Show", "s"),),
                impls=(impl,),
            )
        )
        self.sut.register_module(make_module("mid", imports=("core",)))
        self.sut.register_module(make_module("top", imports=("mid",)))
        self.sut.check_workspace()
        resolved = self.sut.resolve_trait_impl("top", "Show", TCon("Int"))
        self.assertEqual(resolved, impl)

    # [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.closure_overlap_indirect]
    def test_indirect_closure_overlap_rejected(self) -> None:
        """Verify overlapping impls visible only through different paths are rejected."""
        self.sut.register_module(make_module("base", traits=(TraitDef("Ord", "o"),)))
        self.sut.register_module(
            make_module(
                "left",
                imports=("base",),
                type_decls=("Int",),
                impls=(type_link_old.TraitImpl("Ord", TCon("Int")),),
            )
        )
        self.sut.register_module(
            make_module(
                "right",
                imports=("base",),
                type_decls=("Int",),
                impls=(type_link_old.TraitImpl("Ord", TCon("Int")),),
            )
        )
        self.sut.register_module(make_module("joiner", imports=("left", "right")))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.closure_supertrait_cycle]
    def test_indirect_supertrait_cycle_rejected(self) -> None:
        """Verify a supertrait cycle visible only through indirect imports is rejected."""
        self.sut.register_module(
            make_module("first", traits=(TraitDef("A", "a", supertraits=("B",)),))
        )
        self.sut.register_module(
            make_module("second", traits=(TraitDef("B", "b", supertraits=("A",)),))
        )
        self.sut.register_module(make_module("left", imports=("first",)))
        self.sut.register_module(make_module("right", imports=("second",)))
        self.sut.register_module(make_module("top", imports=("left", "right")))
        with self.assertRaises(TraitCoherenceError):
            self.sut.check_workspace()

    # [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalization] [slug:edge.type_link_old_impl.query_alpha_normalized] [slug:edge.type_link_old.query_unknown_module] [slug:edge.type_link_old.query_unchecked_or_missing] [slug:edge.type_link_old_impl.query_error_dispatch]
    def test_query_alpha_normalized_records_and_error_dispatch(self) -> None:
        """Verify record fields are canonicalized and query error paths are dispatched."""
        self.sut.register_module(
            make_module(
                "alpha",
                bindings=(
                    make_binding(
                        "record",
                        Lam(
                            "z",
                            Record((("b", Var("z")), ("a", Var("z")))),
                        ),
                    ),
                ),
            )
        )
        self.sut.check_workspace()
        scheme = self.sut.query_binding_type("alpha", "record")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(
            scheme.body,
            TFun(
                TVar("t0"),
                TRecord((("a", TVar("t0")), ("b", TVar("t0")))),
            ),
        )
        self.assertEqual(
            scheme,
            self.sut.query_binding_type("alpha", "record"),
        )
        self.sut.register_module(make_module("unchecked"))
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("unchecked", "value")
        with self.assertRaises(UnknownModuleError):
            self.sut.query_binding_type("ghost", "value")
        with self.assertRaises(TypeCheckError):
            self.sut.query_binding_type("alpha", "absent")

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_projection_reduction] [slug:edge.type_link_old_impl.resolve_freshened_head] [slug:edge.type_link_old.resolve_freshened_head]
    def test_resolve_projection_reduction_and_freshened_head(self) -> None:
        """Verify projections reduce through matching bindings and heads freshen."""
        show = TraitDef("Show", "s", assoc_types=("Out",))
        other = TraitDef("Other", "o")
        target_impl = type_link_old.TraitImpl("Show", TCon("String"))
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int", "String", "Bool"),
                traits=(show, other),
                impls=(
                    type_link_old.TraitImpl(
                        "Show",
                        TCon("Int"),
                        assoc_bindings=(("Out", TCon("String")),),
                    ),
                    target_impl,
                    type_link_old.TraitImpl("Other", TCon("Bool")),
                ),
            )
        )
        resolved = self.sut.resolve_trait_impl(
            "alpha",
            "Show",
            TProj(TCon("Int"), "Show", "Out"),
        )
        self.assertEqual(resolved, target_impl)
        parameterized = make_module(
            "beta",
            type_decls=("List",),
            traits=(TraitDef("Show", "s"),),
            impls=(type_link_old.TraitImpl("Show", TCon("List", (TVar("a"),))),),
        )
        self.sut.register_module(parameterized)
        matched = self.sut.resolve_trait_impl(
            "beta",
            "Show",
            TCon("List", (TCon("Int"),)),
        )
        self.assertEqual(matched, parameterized.impls[0])

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old_impl.resolve_projection_no_binding] [slug:edge.type_link_old.resolve_projection_reduction]
    def test_resolve_projection_without_binding_stays_unreduced(self) -> None:
        """Verify a projection whose impl lacks the binding stays unreduced and matches."""
        impl = type_link_old.TraitImpl(
            "Show",
            TVar("a"),
            assoc_bindings=(("Other", TCon("String")),),
        )
        self.sut.register_module(
            make_module(
                "alpha",
                traits=(TraitDef("Show", "s", assoc_types=("Out",)),),
                impls=(impl,),
            )
        )
        projection = TProj(TCon("Int"), "Show", "Out")
        resolved = self.sut.resolve_trait_impl("alpha", "Show", projection)
        self.assertEqual(resolved, impl)

    # [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_projection_reduction]
    def test_resolve_self_referential_projection_terminates(self) -> None:
        """Verify a self-referential projection reduction terminates and resolves."""
        projection = TProj(TCon("Int"), "Show", "Out")
        impl = type_link_old.TraitImpl(
            "Show",
            TCon("Int"),
            assoc_bindings=(("Out", projection),),
        )
        generic = type_link_old.TraitImpl("Show", TVar("receiver"))
        self.sut.register_module(
            make_module(
                "alpha",
                type_decls=("Int",),
                traits=(TraitDef("Show", "s", assoc_types=("Out",)),),
                impls=(impl, generic),
            )
        )
        resolved = self.sut.resolve_trait_impl("alpha", "Show", projection)
        self.assertEqual(resolved, generic)

    # [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_zero_or_multiple] [slug:edge.type_link_old_impl.resolve_error_cases] [slug:edge.type_link_old.resolve_unknown_module]
    def test_resolve_projection_ambiguity_and_error_cases(self) -> None:
        """Verify ambiguous projection reduction and standard resolve errors are rejected."""
        self.sut.register_module(
            make_module(
                "ambiguous",
                traits=(TraitDef("Show", "s", assoc_types=("Out",)),),
                impls=(
                    type_link_old.TraitImpl(
                        "Show",
                        TVar("a"),
                        assoc_bindings=(("Out", TCon("String")),),
                    ),
                    type_link_old.TraitImpl(
                        "Show",
                        TCon("Int"),
                        assoc_bindings=(("Out", TCon("Int")),),
                    ),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl(
                "ambiguous",
                "Show",
                TProj(TCon("Int"), "Show", "Out"),
            )
        with self.assertRaises(UnknownModuleError):
            self.sut.resolve_trait_impl("ghost", "Show", TCon("Int"))
        self.sut.register_module(make_module("plain"))
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("plain", "Show", TCon("Int"))
        self.sut.register_module(
            make_module(
                "single",
                type_decls=("Int",),
                traits=(TraitDef("Show", "s"),),
                impls=(type_link_old.TraitImpl("Show", TCon("Int")),),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("single", "Show", TCon("Bool"))
        self.sut.register_module(
            make_module(
                "double",
                type_decls=("Int",),
                traits=(TraitDef("Show", "s"),),
                impls=(
                    type_link_old.TraitImpl("Show", TCon("Int")),
                    type_link_old.TraitImpl("Show", TCon("Bool")),
                ),
            )
        )
        with self.assertRaises(TraitCoherenceError):
            self.sut.resolve_trait_impl("double", "Show", TVar("any"))

    # [slug:type_link_old.check.type_error] [slug:edge.type_link_old.check_type_term_shapes]
    def test_type_term_shapes_accept_and_reject(self) -> None:
        """Verify nested functions, empty records, and nullary constructors behave correctly."""
        self.sut.register_module(
            make_module(
                "alpha",
                bindings=(
                    make_binding("nested", Lam("x", Lam("y", Var("x")))),
                    make_binding("empty", Record(())),
                    make_binding("unit", Lit("Unit")),
                ),
            )
        )
        self.sut.check_workspace()
        self.assertTrue(self.sut.is_module_checked("alpha"))
        self.sut.register_module(
            make_module(
                "beta",
                bindings=(
                    make_binding(
                        "bad",
                        App(
                            Lam("r", FieldAccess(Var("r"), "left")),
                            Record(
                                (("left", Lit("Int")), ("right", Lit("Bool")))
                            ),
                        ),
                    ),
                ),
            )
        )
        with self.assertRaises(TypeCheckError):
            self.sut.check_workspace()

    # [slug:edge.type_link_old_impl.recheck_count_monotonic] [slug:type_link_old_impl.check.early_cutoff]
    def test_recheck_count_is_monotonic(self) -> None:
        """Verify re-check counters only increase when a module is actually checked."""
        self.sut.register_module(
            make_module("alpha", bindings=(make_binding("id", Lam("x", Var("x"))),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("alpha"), 1)
        self.sut.update_module(
            make_module("alpha", bindings=(make_binding("id", Lam("p", Var("p"))),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("alpha"), 2)
        self.sut.update_module(
            make_module("alpha", bindings=(make_binding("id", Lam("q", Var("q"))),))
        )
        self.sut.check_workspace()
        self.assertEqual(self.sut.recheck_count("alpha"), 3)


if __name__ == "__main__":
    unittest.main()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-21T04:18:50Z
# LAST_CHANGED: 2026-11-21T04:08:36Z
# CHANGES:
# - [2026-11-21T04:08:36Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-21T04:08:36Z
# CROSS_QA_A_AUDIT: 2026-11-21T04:18:47Z
# CROSS_QA_B_AUDIT: 2026-11-21T04:18:50Z
# QA_AUDIT: 2026-11-21T04:08:36Z
# TEST_REQ_AUDIT: 2026-11-21T04:08:42Z
# --- END AUTOFAB METADATA ---

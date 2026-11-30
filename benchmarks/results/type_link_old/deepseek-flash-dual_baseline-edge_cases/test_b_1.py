"""Unit tests for the incremental Hindley-Milner type linker implementation."""

import unittest

from support.lib.lifecycle import LifecycleTestCase
from type_link_old.lib_b import type_link_old, type_link_old_impl


def _var(name: str) -> type_link_old.TypeTerm:
    """Build a type variable term."""
    return type_link_old.TVar(name)


def _con(name: str, *args: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Build a type constructor application term."""
    return type_link_old.TCon(name, tuple(args))


def _fun(param: type_link_old.TypeTerm, ret: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Build a function type term."""
    return type_link_old.TFun(param, ret)


def _record(*fields: tuple[str, type_link_old.TypeTerm]) -> type_link_old.TypeTerm:
    """Build a closed record type term."""
    return type_link_old.TRecord(tuple(fields))


def _proj(
    target: type_link_old.TypeTerm, trait_name: str, assoc_name: str
) -> type_link_old.TypeTerm:
    """Build an associated type projection term."""
    return type_link_old.TProj(target, trait_name, assoc_name)


def _bind(name: str, expr: type_link_old.Expr) -> type_link_old.BindingDef:
    """Build a top-level binding definition."""
    return type_link_old.BindingDef(name, expr)


def _method(
    name: str,
    params: tuple[type_link_old.TypeTerm, ...],
    ret: type_link_old.TypeTerm,
) -> type_link_old.MethodSig:
    """Build a trait method signature."""
    return type_link_old.MethodSig(name, params, ret)


def _trait(
    name: str,
    type_param: str = "a",
    supertraits: tuple[str, ...] = (),
    methods: tuple[type_link_old.MethodSig, ...] = (),
    assoc_types: tuple[str, ...] = (),
) -> type_link_old.TraitDef:
    """Build a trait declaration."""
    return type_link_old.TraitDef(name, type_param, supertraits, methods, assoc_types)


def _impl(
    trait_name: str,
    head: type_link_old.TypeTerm,
    bounds: tuple[type_link_old.TraitConstraint, ...] = (),
    assoc_bindings: tuple[tuple[str, type_link_old.TypeTerm], ...] = (),
) -> type_link_old.TraitImpl:
    """Build a trait implementation."""
    return type_link_old.TraitImpl(trait_name, head, bounds, assoc_bindings)


def _constraint(
    trait_name: str, target: type_link_old.TypeTerm
) -> type_link_old.TraitConstraint:
    """Build a trait constraint."""
    return type_link_old.TraitConstraint(trait_name, target)


def _module(
    module_id: str,
    imports: tuple[str, ...] = (),
    type_decls: tuple[str, ...] = (),
    traits: tuple[type_link_old.TraitDef, ...] = (),
    impls: tuple[type_link_old.TraitImpl, ...] = (),
    bindings: tuple[type_link_old.BindingDef, ...] = (),
) -> type_link_old.ModuleDef:
    """Build a module definition."""
    return type_link_old.ModuleDef(
        module_id, imports, type_decls, traits, impls, bindings
    )


def _new_linker() -> type_link_old_impl.TypeLinkerImpl:
    """Create an isolated type linker instance."""
    return type_link_old_impl.TypeLinkerImpl()


class TypeLinkerRegistrationTest(LifecycleTestCase):
    """Verify module registration, replacement, and removal behavior."""

    def test_register_records_unchecked_module(self) -> None:
        """Verify registration records a module with zero re-check count."""
        linker = _new_linker()
        self.assertEqual(tuple(linker.module_ids()), ())
        linker.register_module(_module("a"))  # [slug:type_link_old.register.ok]
        self.assertEqual(tuple(linker.module_ids()), ("a",))
        self.assertEqual(linker.get_module("a"), _module("a"))
        self.assertFalse(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 0)

    def test_register_duplicate_rejected(self) -> None:
        """Verify duplicate module identifiers are rejected."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        with self.assertRaises(type_link_old.DuplicateModuleError):
            # [slug:type_link_old.register.duplicate]
            linker.register_module(_module("a"))

    def test_register_self_import_rejected(self) -> None:
        """Verify a module importing itself is rejected with a closed walk."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as context:
            # [slug:type_link_old.register.self_cycle]
            linker.register_module(_module("a", imports=("a",)))
        self.assertEqual(context.exception.cycle, ("a", "a"))

    def test_register_missing_import_rejected(self) -> None:
        """Verify imports must already be registered."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.MissingImportError):
            # [slug:type_link_old.register.missing_import]
            linker.register_module(_module("a", imports=("missing",)))

    def test_get_module_unknown_rejected(self) -> None:
        """Verify looking up an unregistered module fails."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.UnknownModuleError):
            linker.get_module("missing")

    def test_update_unknown_rejected(self) -> None:
        """Verify updating an unregistered module fails."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.UnknownModuleError):
            # [slug:type_link_old.update.unknown]
            linker.update_module(_module("missing"))

    def test_update_missing_import_rejected(self) -> None:
        """Verify updated modules must reference registered imports."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        with self.assertRaises(type_link_old.MissingImportError):
            # [slug:type_link_old.update.missing_import]
            linker.update_module(_module("a", imports=("missing",)))

    def test_update_cycle_preserves_prior_definition(self) -> None:
        """Verify a rejected cyclic update leaves the prior definition intact."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        linker.check_workspace()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            # [slug:type_link_old.update.cycle_rollback]
            # [slug:type_link_old_impl.update.preserve_on_error]
            linker.update_module(_module("a", imports=("b",)))
        self.assertEqual(linker.get_module("a").imports, ())
        self.assertTrue(linker.is_module_checked("a"))

    def test_update_invalidates_module_and_dependents(self) -> None:
        """Verify replacing a module invalidates it and its dependents."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Var("f")),))
        )
        linker.check_workspace()
        linker.update_module(
            _module(
                "a",
                bindings=(
                    _bind("f", type_link_old.Lam("x", type_link_old.Lit("Int"))),
                ),
            )
        )  # [slug:type_link_old.update.ok]
        self.assertFalse(linker.is_module_checked("a"))
        self.assertFalse(linker.is_module_checked("b"))
        linker.check_workspace()
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 2)

    def test_remove_unknown_rejected(self) -> None:
        """Verify removing an unregistered module fails."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.UnknownModuleError):
            # [slug:type_link_old.remove.unknown]
            linker.remove_module("missing")

    def test_remove_imported_rejected(self) -> None:
        """Verify a module still imported by another cannot be removed."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.MissingImportError):
            # [slug:type_link_old.remove.imported]
            linker.remove_module("a")

    def test_remove_drops_registration_state(self) -> None:
        """Verify removal clears the module and its certified state."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.check_workspace()
        linker.remove_module("a")  # [slug:type_link_old.remove.ok]
        self.assertEqual(tuple(linker.module_ids()), ())
        with self.assertRaises(type_link_old.UnknownModuleError):
            linker.recheck_count("a")
        with self.assertRaises(type_link_old.UnknownModuleError):
            linker.is_module_checked("a")
        with self.assertRaises(type_link_old.UnknownModuleError):
            linker.get_module("a")

    def test_accessors_reject_never_registered_module(self) -> None:
        """Verify accessors reject an identifier that was never registered."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.UnknownModuleError):
            linker.is_module_checked("missing")
        with self.assertRaises(type_link_old.UnknownModuleError):
            linker.recheck_count("missing")


class TypeLinkerCheckTest(LifecycleTestCase):
    """Verify incremental checking, early cutoff, and rollback behavior."""

    def test_check_orders_imports_first(self) -> None:
        """Verify checking visits importers after their dependencies."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(report.total_bindings, 0)
        self.assertTrue(linker.is_module_checked("b"))
        # [slug:type_link_old_impl.inv.acyclic_dag]

    def test_check_early_cutoff_skips_unchanged_dependents(self) -> None:
        """Verify alpha-equivalent updates skip downstream dependents."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Var("f")),))
        )
        linker.check_workspace()
        linker.update_module(
            _module("a", bindings=(_bind("f", type_link_old.Lam("y", type_link_old.Var("y"))),))
        )
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 1)
        # [slug:type_link_old.check.ok]
        # [slug:type_link_old_impl.check.early_cutoff]

    def test_check_rechecks_dependents_after_signature_change(self) -> None:
        """Verify changed exported signatures invalidate dependents."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Var("f")),))
        )
        linker.check_workspace()
        linker.update_module(
            _module("a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Lit("Int"))),))
        )
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(linker.recheck_count("b"), 2)

    def test_check_type_error_rolls_back_state(self) -> None:
        """Verify a failed check preserves certified snapshots and counts."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        linker.check_workspace()
        linker.register_module(
            _module("bad", bindings=(_bind("g", type_link_old.Var("missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            # [slug:type_link_old.check.type_error]
            # [slug:type_link_old_impl.check.rollback_on_error]
            linker.check_workspace()
        self.assertFalse(linker.is_module_checked("bad"))
        self.assertEqual(linker.recheck_count("a"), 1)

    def test_check_coherence_error_rolls_back_state(self) -> None:
        """Verify coherence failures preserve prior certified state."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.check_workspace()
        duplicate_methods = (
            _method("m", (), _con("Int")),
            _method("m", (), _con("Bool")),
        )
        linker.register_module(
            _module("bad", traits=(_trait("T", methods=duplicate_methods),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            # [slug:type_link_old.check.coherence_error]
            linker.check_workspace()
        self.assertTrue(linker.is_module_checked("a"))

    def test_check_coherence_invariant_holds(self) -> None:
        """Verify a coherent workspace checks successfully."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("Eq", methods=(_method("eq", (), _con("Bool")),)),),
                impls=(_impl("Eq", _con("Int")),),
            )
        )
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        # [slug:type_link_old_impl.inv.coherence]


class TypeLinkerBatchTest(LifecycleTestCase):
    """Verify atomic workspace batch application behavior."""

    def test_batch_commits_upserts_and_removals(self) -> None:
        """Verify a successful batch commits all changes atomically."""
        linker = _new_linker()
        linker.register_module(_module("old"))
        linker.register_module(_module("remove"))
        report = linker.apply_workspace_batch(
            (_module("new", imports=("a",)), _module("a")),
            ("remove",),
        )  # [slug:type_link_old.batch.commit_ok]
        self.assertEqual(tuple(linker.module_ids()), ("a", "new", "old"))
        checked = report.checked_modules
        self.assertEqual(set(checked), {"a", "old", "new"})
        self.assertLess(checked.index("a"), checked.index("new"))

    def test_batch_removal_unknown_rejected(self) -> None:
        """Verify removing an unregistered module rejects the batch."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.UnknownModuleError):
            # [slug:type_link_old.batch.removal_error]
            linker.apply_workspace_batch((), ("missing",))

    def test_batch_removal_imported_rejected(self) -> None:
        """Verify removing a still-imported module rejects the batch."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.MissingImportError):
            linker.apply_workspace_batch((), ("a",))

    def test_batch_missing_import_rejected(self) -> None:
        """Verify batch upserts must reference registered imports."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.MissingImportError):
            # [slug:type_link_old.batch.missing_import]
            linker.apply_workspace_batch((_module("a", imports=("missing",)),))

    def test_batch_cycle_rejected(self) -> None:
        """Verify a cyclic resulting workspace rejects the batch."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            # [slug:type_link_old.batch.cycle]
            linker.apply_workspace_batch((_module("a", imports=("b",)),))

    def test_batch_coherence_error_rejected(self) -> None:
        """Verify coherence failures reject the batch."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.TraitCoherenceError):
            # [slug:type_link_old.batch.coherence_error]
            linker.apply_workspace_batch(
                (_module("a", impls=(_impl("T", _con("Int")),)),)
            )

    def test_batch_type_error_rejected(self) -> None:
        """Verify type inference failures reject the batch."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.TypeCheckError):
            # [slug:type_link_old.batch.type_error]
            linker.apply_workspace_batch(
                (_module("a", bindings=(_bind("f", type_link_old.Var("missing")),)),)
            )

    def test_batch_failure_leaves_workspace_unchanged(self) -> None:
        """Verify a rejected batch performs no partial mutations."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            # [slug:type_link_old_impl.batch.staged_atomicity]
            linker.apply_workspace_batch(
                (_module("new", imports=("missing",)),),
                ("a",),
            )
        self.assertEqual(tuple(linker.module_ids()), ("a",))
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 1)


class TypeLinkerQueryTest(LifecycleTestCase):
    """Verify certified binding lookup and trait implementation resolution."""

    def test_query_unknown_module_rejected(self) -> None:
        """Verify querying an unregistered module fails."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.UnknownModuleError):
            # [slug:type_link_old.query.unknown_module]
            linker.query_binding_type("missing", "f")

    def test_query_unchecked_module_rejected(self) -> None:
        """Verify querying an unchecked module fails."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            # [slug:type_link_old.query.missing_or_unchecked]
            linker.query_binding_type("a", "f")

    def test_query_missing_binding_rejected(self) -> None:
        """Verify querying an absent binding fails."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.query_binding_type("a", "missing")

    def test_query_returns_alpha_normalized_scheme(self) -> None:
        """Verify the certified scheme is canonically alpha-normalized."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("id", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        linker.check_workspace()
        scheme = linker.query_binding_type("a", "id")  # [slug:type_link_old.query.ok]
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(scheme.body, _fun(_var("t0"), _var("t0")))
        self.assertEqual(scheme.constraints, ())

    def test_resolve_unknown_module_rejected(self) -> None:
        """Verify resolution against an unregistered module fails."""
        linker = _new_linker()
        with self.assertRaises(type_link_old.UnknownModuleError):
            # [slug:type_link_old.resolve.unknown_module]
            linker.resolve_trait_impl("missing", "Eq", _con("Int"))

    def test_resolve_invisible_trait_rejected(self) -> None:
        """Verify resolving a trait outside the visible closure fails."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            # [slug:type_link_old.resolve.error]
            linker.resolve_trait_impl("a", "Eq", _con("Int"))

    def test_resolve_without_matching_impl_rejected(self) -> None:
        """Verify resolution requires a matching visible implementation."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(_trait("Eq"),),
                impls=(_impl("Eq", _con("Int")),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("a", "Eq", _con("Bool"))

    def test_resolve_ambiguous_impl_rejected(self) -> None:
        """Verify resolution rejects multiple unifiable implementations."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(_trait("Eq"),),
                impls=(_impl("Eq", _con("Int")), _impl("Eq", _con("Bool"))),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("a", "Eq", _var("x"))

    def test_resolve_unique_impl(self) -> None:
        """Verify resolution returns the unique matching implementation."""
        linker = _new_linker()
        impl = _impl("Eq", _con("Int"))
        linker.register_module(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("Eq"),),
                impls=(impl,),
            )
        )
        self.assertEqual(
            linker.resolve_trait_impl("a", "Eq", _con("Int")),  # [slug:type_link_old.resolve.ok]
            impl,
        )


class TypeLinkerCoherenceTest(LifecycleTestCase):
    """Verify trait coherence and well-formedness rejections."""

    def _assert_coherence_error(self, module: type_link_old.ModuleDef) -> None:
        linker = _new_linker()
        linker.register_module(module)
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_duplicate_trait_method_rejected(self) -> None:
        """Verify a trait cannot declare the same method twice."""
        self._assert_coherence_error(
            _module(
                "a",
                traits=(
                    _trait(
                        "T",
                        methods=(
                            _method("m", (), _con("Int")),
                            _method("m", (), _con("Bool")),
                        ),
                    ),
                ),
            )
        )

    def test_duplicate_associated_type_rejected(self) -> None:
        """Verify a trait cannot declare the same associated type twice."""
        self._assert_coherence_error(
            _module("a", traits=(_trait("T", assoc_types=("A", "A")),))
        )

    def test_duplicate_record_field_in_method_rejected(self) -> None:
        """Verify trait method records require distinct field names."""
        self._assert_coherence_error(
            _module(
                "a",
                traits=(
                    _trait(
                        "T",
                        methods=(
                            _method(
                                "m",
                                (_record(("x", _con("Int")), ("x", _con("Int"))),),
                                _con("Int"),
                            ),
                        ),
                    ),
                ),
            )
        )

    def test_supertrait_cycle_rejected(self) -> None:
        """Verify cyclic supertrait declarations are rejected."""
        self._assert_coherence_error(
            _module(
                "a",
                traits=(
                    _trait("A", supertraits=("B",)),
                    _trait("B", supertraits=("A",)),
                ),
            )
        )

    def test_missing_supertrait_rejected(self) -> None:
        """Verify a supertrait must be visible."""
        self._assert_coherence_error(
            _module("a", traits=(_trait("A", supertraits=("Missing",)),))
        )

    def test_orphan_impl_rejected(self) -> None:
        """Verify implementations require a local trait or head constructor."""
        linker = _new_linker()
        linker.register_module(
            _module("base", type_decls=("Other",), traits=(_trait("Foreign"),))
        )
        linker.register_module(
            _module("a", imports=("base",), impls=(_impl("Foreign", _con("Other")),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_impl_bound_invisible_trait_rejected(self) -> None:
        """Verify implementation bounds reference visible traits."""
        self._assert_coherence_error(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("T"),),
                impls=(
                    _impl(
                        "T",
                        _con("Int"),
                        bounds=(_constraint("Missing", _con("Int")),),
                    ),
                ),
            )
        )

    def test_impl_bound_escape_rejected(self) -> None:
        """Verify implementation bounds only mention head variables."""
        self._assert_coherence_error(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("T"), _trait("S")),
                impls=(
                    _impl(
                        "T",
                        _con("Int"),
                        bounds=(_constraint("S", _var("b")),),
                    ),
                ),
            )
        )

    def test_impl_assoc_binding_mismatch_rejected(self) -> None:
        """Verify associated bindings match the trait declaration exactly."""
        self._assert_coherence_error(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("T", assoc_types=("A",)),),
                impls=(
                    _impl(
                        "T",
                        _con("Int"),
                        assoc_bindings=(("B", _con("Int")),),
                    ),
                ),
            )
        )

    def test_impl_duplicate_assoc_binding_rejected(self) -> None:
        """Verify associated bindings cannot be duplicated."""
        self._assert_coherence_error(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("T", assoc_types=("A",)),),
                impls=(
                    _impl(
                        "T",
                        _con("Int"),
                        assoc_bindings=(("A", _con("Int")), ("A", _con("Bool"))),
                    ),
                ),
            )
        )

    def test_supertrait_not_entailed_rejected(self) -> None:
        """Verify every supertrait must be entailed by visible implementations."""
        self._assert_coherence_error(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("A"), _trait("B", supertraits=("A",))),
                impls=(_impl("B", _con("Int")),),
            )
        )

    def test_supertrait_entailed_accepted(self) -> None:
        """Verify supertraits with matching implementations are accepted."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("A"), _trait("B", supertraits=("A",))),
                impls=(_impl("A", _con("Int")), _impl("B", _con("Int"))),
            )
        )
        linker.check_workspace()

    def test_overlapping_impls_rejected(self) -> None:
        """Verify overlapping implementation heads are rejected."""
        self._assert_coherence_error(
            _module(
                "a",
                type_decls=("List",),
                traits=(_trait("T"),),
                impls=(
                    _impl("T", _con("List", _var("a"))),
                    _impl("T", _con("List", _var("b"))),
                ),
            )
        )

    def test_disjoint_impls_accepted(self) -> None:
        """Verify non-overlapping implementation heads are accepted."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(_trait("T"),),
                impls=(_impl("T", _con("Int")), _impl("T", _con("Bool"))),
            )
        )
        linker.check_workspace()

    def test_duplicate_record_field_in_impl_head_rejected(self) -> None:
        """Verify implementation heads forbid duplicate record fields."""
        self._assert_coherence_error(
            _module(
                "a",
                traits=(_trait("T"),),
                impls=(
                    _impl(
                        "T",
                        _record(("x", _con("Int")), ("x", _con("Int"))),
                    ),
                ),
            )
        )

    def test_duplicate_record_field_in_impl_bound_rejected(self) -> None:
        """Verify implementation bounds forbid duplicate record fields."""
        self._assert_coherence_error(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("T"), _trait("S")),
                impls=(
                    _impl(
                        "T",
                        _con("Int"),
                        bounds=(
                            _constraint(
                                "S",
                                _record(("x", _con("Int")), ("x", _con("Int"))),
                            ),
                        ),
                    ),
                ),
            )
        )

    def test_duplicate_record_field_in_assoc_binding_rejected(self) -> None:
        """Verify associated bindings forbid duplicate record fields."""
        self._assert_coherence_error(
            _module(
                "a",
                type_decls=("Int",),
                traits=(_trait("T", assoc_types=("A",)),),
                impls=(
                    _impl(
                        "T",
                        _con("Int"),
                        assoc_bindings=(
                            (
                                "A",
                                _record(("x", _con("Int")), ("x", _con("Int"))),
                            ),
                        ),
                    ),
                ),
            )
        )


class TypeLinkerInferenceTest(LifecycleTestCase):
    """Verify Hindley-Milner inference, generalization, and normalization."""

    def _checked_schemes(
        self, module: type_link_old.ModuleDef
    ) -> dict[str, type_link_old.Scheme]:
        linker = _new_linker()
        linker.register_module(module)
        linker.check_workspace()
        return {
            name: linker.query_binding_type(module.module_id, name)
            for name in (binding.name for binding in module.bindings)
        }

    def test_identity_generalizes(self) -> None:
        """Verify a lambda generalizes its parameter variable."""
        schemes = self._checked_schemes(
            _module("a", bindings=(_bind("id", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        self.assertEqual(
            schemes["id"], type_link_old.Scheme(("t0",), _fun(_var("t0"), _var("t0")))
        )

    def test_imported_bindings_are_visible(self) -> None:
        """Verify imported binding schemes are visible to dependents."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("id", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        linker.register_module(
            _module(
                "b",
                imports=("a",),
                bindings=(_bind("id2", type_link_old.Var("id")),),
            )
        )
        linker.check_workspace()
        self.assertEqual(
            linker.query_binding_type("b", "id2"),
            type_link_old.Scheme(("t0",), _fun(_var("t0"), _var("t0"))),
        )

    def test_let_polymorphism_generalizes(self) -> None:
        """Verify a syntactic let value generalizes for each use."""
        expr = type_link_old.Let(
            "id",
            type_link_old.Lam("x", type_link_old.Var("x")),
            type_link_old.App(
                type_link_old.Var("id"),
                type_link_old.App(type_link_old.Var("id"), type_link_old.Lit("Int")),
            ),
        )
        schemes = self._checked_schemes(_module("a", bindings=(_bind("v", expr),)))
        self.assertEqual(schemes["v"].body, _con("Int"))

    def test_expansive_let_stays_monomorphic(self) -> None:
        """Verify an expansive let value is not generalized."""
        expr = type_link_old.Let(
            "v",
            type_link_old.App(type_link_old.Lam("x", type_link_old.Var("x")), type_link_old.Lit("Int")),
            type_link_old.Var("v"),
        )
        schemes = self._checked_schemes(_module("a", bindings=(_bind("v", expr),)))
        self.assertEqual(schemes["v"].body, _con("Int"))

    def test_value_restriction_rejects_free_variables(self) -> None:
        """Verify expansive top-level bindings cannot leave free variables."""
        identity = type_link_old.Lam("x", type_link_old.Var("x"))
        expr = type_link_old.App(identity, identity)
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("f", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_occurs_check_rejects_infinite_type(self) -> None:
        """Verify self-application cannot construct an infinite type."""
        expr = type_link_old.Lam(
            "x",
            type_link_old.App(type_link_old.Var("x"), type_link_old.Var("x")),
        )
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("f", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_unbound_binding_reference_rejected(self) -> None:
        """Verify references to unknown bindings are rejected."""
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("f", type_link_old.Var("x")),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_duplicate_binding_names_rejected(self) -> None:
        """Verify duplicate top-level binding names are rejected."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                bindings=(
                    _bind("f", type_link_old.Lit("Int")),
                    _bind("f", type_link_old.Lit("Bool")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_record_literal_infers(self) -> None:
        """Verify record literals infer closed record types."""
        expr = type_link_old.Lam(
            "x",
            type_link_old.Record((("f", type_link_old.Var("x")),)),
        )
        schemes = self._checked_schemes(_module("a", bindings=(_bind("r", expr),)))
        self.assertEqual(
            schemes["r"].body,
            _fun(_var("t0"), _record(("f", _var("t0")))),
        )

    def test_duplicate_record_literal_field_rejected(self) -> None:
        """Verify record literals forbid duplicate field names."""
        expr = type_link_old.Record(
            (("x", type_link_old.Lit("Int")), ("x", type_link_old.Lit("Bool")))
        )
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("r", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_field_access_on_record_infers(self) -> None:
        """Verify field access projects a record field type."""
        expr = type_link_old.FieldAccess(
            type_link_old.Record((("x", type_link_old.Lit("Int")),)), "x"
        )
        schemes = self._checked_schemes(_module("a", bindings=(_bind("v", expr),)))
        self.assertEqual(schemes["v"].body, _con("Int"))

    def test_field_access_on_variable_constrains_record(self) -> None:
        """Verify field access on a variable binds it to a record type."""
        expr = type_link_old.Lam("r", type_link_old.FieldAccess(type_link_old.Var("r"), "x"))
        schemes = self._checked_schemes(_module("a", bindings=(_bind("f", expr),)))
        self.assertEqual(
            schemes["f"].body,
            _fun(_record(("x", _var("t0"))), _var("t0")),
        )

    def test_field_access_missing_field_rejected(self) -> None:
        """Verify field access on a record without the field fails."""
        expr = type_link_old.FieldAccess(
            type_link_old.Record((("y", type_link_old.Lit("Int")),)), "x"
        )
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_field_access_on_non_record_rejected(self) -> None:
        """Verify field access on a non-record type fails."""
        expr = type_link_old.FieldAccess(type_link_old.Lit("Int"), "x")
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_application_mismatch_rejected(self) -> None:
        """Verify applying a non-function type fails."""
        expr = type_link_old.App(type_link_old.Lit("Int"), type_link_old.Lit("Bool"))
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_trait_method_call_infers(self) -> None:
        """Verify dispatching a trait method uses the resolved implementation."""
        trait = _trait(
            "Eq",
            methods=(_method("eq", (), _con("Bool")),),
        )
        expr = type_link_old.TraitMethodCall(
            "Eq", "eq", type_link_old.Lit("Int")
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(_impl("Eq", _con("Int")),),
                bindings=(_bind("v", expr),),
            )
        )
        linker.check_workspace()
        self.assertEqual(linker.query_binding_type("a", "v").body, _con("Bool"))

    def test_trait_method_call_invisible_trait_rejected(self) -> None:
        """Verify dispatching an invisible trait fails."""
        expr = type_link_old.TraitMethodCall(
            "Eq", "eq", type_link_old.Lit("Int")
        )
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("v", expr),)))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_trait_method_call_unknown_method_rejected(self) -> None:
        """Verify dispatching an undeclared method fails."""
        expr = type_link_old.TraitMethodCall(
            "Eq", "missing", type_link_old.Lit("Int")
        )
        linker = _new_linker()
        linker.register_module(
            _module("a", traits=(_trait("Eq"),), bindings=(_bind("v", expr),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_trait_method_call_no_impl_rejected(self) -> None:
        """Verify dispatching on a type without an implementation fails."""
        trait = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(trait,),
                bindings=(_bind("v", expr),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_trait_method_call_variable_receiver_defers(self) -> None:
        """Verify a variable receiver defers implementation selection."""
        trait = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        expr = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"))
        )
        schemes = self._checked_schemes(
            _module(
                "a",
                type_decls=("Int", "Bool"),
                traits=(trait,),
                impls=(_impl("Eq", _con("Int")), _impl("Eq", _con("Bool"))),
                bindings=(_bind("f", expr),),
            )
        )
        self.assertEqual(len(schemes["f"].constraints), 1)

    def test_trait_method_call_arity_mismatch_rejected(self) -> None:
        """Verify dispatching with the wrong argument count fails."""
        trait = _trait(
            "Eq",
            methods=(_method("eq", (_var("a"), _var("a")), _con("Bool")),),
        )
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(_impl("Eq", _con("Int")),),
                bindings=(_bind("v", expr),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_trait_method_call_argument_mismatch_rejected(self) -> None:
        """Verify mismatched trait method arguments fail unification."""
        trait = _trait(
            "Eq",
            methods=(_method("eq", (_con("Int"),), _con("Bool")),),
        )
        expr = type_link_old.TraitMethodCall(
            "Eq", "eq", type_link_old.Lit("Int"), (type_link_old.Lit("Bool"),)
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(_impl("Eq", _con("Int")),),
                bindings=(_bind("v", expr),),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_generalized_constraint_is_retained(self) -> None:
        """Verify a constraint over a quantified variable is retained."""
        trait = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        expr = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"))
        )
        schemes = self._checked_schemes(
            _module("a", traits=(trait,), bindings=(_bind("f", expr),))
        )
        self.assertEqual(len(schemes["f"].constraints), 1)
        self.assertEqual(schemes["f"].constraints[0].trait_name, "Eq")

    def test_redundant_supertrait_constraint_is_dropped(self) -> None:
        """Verify weaker supertrait constraints are dropped when implied."""
        eq = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        ord_trait = _trait(
            "Ord",
            supertraits=("Eq",),
            methods=(_method("cmp", (), _con("Bool")),),
        )
        expr = type_link_old.Lam(
            "x",
            type_link_old.Let(
                "a",
                type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x")),
                type_link_old.TraitMethodCall("Ord", "cmp", type_link_old.Var("x")),
            ),
        )
        schemes = self._checked_schemes(
            _module(
                "a",
                traits=(eq, ord_trait),
                bindings=(_bind("f", expr),),
            )
        )
        self.assertEqual(
            tuple(constraint.trait_name for constraint in schemes["f"].constraints),
            ("Ord",),
        )

    def test_concrete_constraint_resolved_recursively(self) -> None:
        """Verify concrete constraints discharge through impl bounds."""
        eq = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        impl_int = _impl("Eq", _con("Int"))
        impl_record = _impl(
            "Eq",
            _record(("x", _var("a"))),
            bounds=(_constraint("Eq", _var("a")),),
        )
        use_expr = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"))
        )
        call_expr = type_link_old.App(
            type_link_old.Var("use"),
            type_link_old.Record((("x", type_link_old.Lit("Int")),)),
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int", "Record"),
                traits=(eq, _trait("Other")),
                impls=(_impl("Other", _con("Int")), impl_int, impl_record),
                bindings=(_bind("use", use_expr), _bind("v", call_expr)),
            )
        )
        linker.check_workspace()
        self.assertEqual(linker.query_binding_type("a", "v").body, _con("Bool"))

    def test_unsatisfied_concrete_constraint_rejected(self) -> None:
        """Verify concrete constraints without implementations are rejected."""
        eq = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        use_expr = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"))
        )
        call_expr = type_link_old.App(type_link_old.Var("use"), type_link_old.Lit("Missing"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Missing",),
                traits=(eq,),
                bindings=(_bind("use", use_expr), _bind("v", call_expr)),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_cyclic_constraint_discharge_rejected(self) -> None:
        """Verify cyclic impl bounds are rejected during discharge."""
        eq = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        impl_record = _impl(
            "Eq",
            _record(("x", _var("a"))),
            bounds=(_constraint("Eq", _record(("x", _var("a")))),),
        )
        use_expr = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"))
        )
        call_expr = type_link_old.App(
            type_link_old.Var("use"),
            type_link_old.Record((("x", type_link_old.Lit("Int")),)),
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Record",),
                traits=(eq,),
                impls=(impl_record,),
                bindings=(_bind("use", use_expr), _bind("v", call_expr)),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_cyclic_associated_type_projection_rejected(self) -> None:
        """Verify cyclic associated type normalization is rejected."""
        trait = _trait(
            "Has",
            assoc_types=("A",),
            methods=(_method("get", (), _proj(_var("a"), "Has", "A")),),
        )
        impl = _impl(
            "Has",
            _con("Int"),
            assoc_bindings=(("A", _proj(_con("Int"), "Has", "A")),),
        )
        expr = type_link_old.TraitMethodCall("Has", "get", type_link_old.Lit("Int"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(impl,),
                bindings=(_bind("v", expr),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_associated_type_projection_normalizes(self) -> None:
        """Verify associated type projections normalize against impls."""
        trait = _trait(
            "Has",
            assoc_types=("A",),
            methods=(_method("get", (), _proj(_var("a"), "Has", "A")),),
        )
        impl = _impl(
            "Has",
            _con("Int"),
            assoc_bindings=(("A", _con("Bool")),),
        )
        expr = type_link_old.TraitMethodCall("Has", "get", type_link_old.Lit("Int"))
        schemes = self._checked_schemes(
            _module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(impl,),
                bindings=(_bind("v", expr),),
            )
        )
        self.assertEqual(schemes["v"].body, _con("Bool"))


if __name__ == "__main__":
    unittest.main()


class TypeLinkerCoverageTest(LifecycleTestCase):
    """Verify generalization, normalization, and entailment edge behaviors."""

    def test_record_binding_is_syntactic_value(self) -> None:
        """Verify record and let bindings of values generalize."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                bindings=(
                    _bind("f", type_link_old.Lit("Int")),
                    _bind("r", type_link_old.Record((("x", type_link_old.Var("f")),))),
                    _bind(
                        "l",
                        type_link_old.Let("v", type_link_old.Lit("Bool"), type_link_old.Var("v")),
                    ),
                ),
            )
        )
        linker.check_workspace()
        self.assertEqual(
            linker.query_binding_type("a", "r").body,
            _record(("x", _con("Int"))),
        )
        self.assertEqual(linker.query_binding_type("a", "l").body, _con("Bool"))

    def test_dependency_on_later_binding_is_ordered(self) -> None:
        """Verify a binding depending on a later binding checks successfully."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                bindings=(
                    _bind("r", type_link_old.Record((("x", type_link_old.Var("f")),))),
                    _bind("f", type_link_old.Lit("Int")),
                ),
            )
        )
        linker.check_workspace()
        self.assertEqual(
            linker.query_binding_type("a", "r").body,
            _record(("x", _con("Int"))),
        )

    def test_mutually_recursive_bindings_share_variables(self) -> None:
        """Verify mutually recursive bindings infer shared variables."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                bindings=(
                    _bind("f", type_link_old.Var("g")),
                    _bind("g", type_link_old.Var("f")),
                ),
            )
        )
        linker.check_workspace()
        self.assertEqual(len(linker.query_binding_type("a", "f").quantified), 1)
        self.assertEqual(len(linker.query_binding_type("a", "g").quantified), 1)

    def test_self_recursive_binding_generalizes(self) -> None:
        """Verify a self-recursive binding participates in one component."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Var("f")),))
        )
        linker.check_workspace()
        self.assertEqual(len(linker.query_binding_type("a", "f").quantified), 1)

    def test_mutually_recursive_expansive_bindings_rejected(self) -> None:
        """Verify expansive recursive bindings cannot leave free variables."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                bindings=(
                    _bind(
                        "f",
                        type_link_old.App(
                            type_link_old.Var("g"),
                            type_link_old.Lit("Int"),
                        ),
                    ),
                    _bind("g", type_link_old.Lam("y", type_link_old.Var("f"))),
                ),
            )
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_parameterized_and_projected_schemes(self) -> None:
        """Verify schemes retain parameterized constructors and projections."""
        trait = _trait(
            "Has",
            assoc_types=("A",),
            methods=(
                _method("get", (), _proj(_var("a"), "Has", "A")),
                _method("many", (), _con("List", _var("a"))),
            ),
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(trait,),
                bindings=(
                    _bind(
                        "proj",
                        type_link_old.Lam(
                            "x", type_link_old.TraitMethodCall("Has", "get", type_link_old.Var("x"))
                        ),
                    ),
                    _bind(
                        "boxed",
                        type_link_old.Lam(
                            "x",
                            type_link_old.TraitMethodCall("Has", "many", type_link_old.Var("x")),
                        ),
                    ),
                ),
            )
        )
        linker.check_workspace()
        projected = linker.query_binding_type("a", "proj")
        self.assertIsInstance(projected.body, type_link_old.TFun)
        self.assertEqual(len(projected.constraints), 1)
        self.assertEqual(
            linker.query_binding_type("a", "boxed").body,
            _fun(_var("t0"), _con("List", _var("t0"))),
        )

    def test_projection_normalization_matches_impl_shapes(self) -> None:
        """Verify normalization handles every implementation head shape."""
        probe = _trait(
            "Probe",
            methods=(
                _method("skip", (), _con("Int")),
                _method(
                    "list_proj",
                    (),
                    _proj(_con("List", _con("Int")), "Has", "A"),
                ),
                _method(
                    "record_proj",
                    (),
                    _proj(_record(("x", _con("Int"))), "Has", "A"),
                ),
                _method(
                    "fun_proj",
                    (),
                    _proj(_fun(_con("Int"), _con("Bool")), "Has", "A"),
                ),
                _method(
                    "fun_ok_proj",
                    (),
                    _proj(_fun(_con("Int"), _con("Int")), "Has", "A"),
                ),
                _method(
                    "proj_proj",
                    (),
                    _proj(_proj(_con("Int"), "Has", "A"), "Has", "A"),
                ),
                _method(
                    "var_proj",
                    (),
                    _proj(_var("q"), "Has", "A"),
                ),
                _method(
                    "missing_proj",
                    (),
                    _proj(_con("Int"), "Has", "Z"),
                ),
                _method(
                    "pair_proj",
                    (),
                    _proj(_con("Pair", _con("Int"), _con("Bool")), "Has", "A"),
                ),
                _method(
                    "nested_proj",
                    (),
                    _proj(
                        _proj(_con("Unknown"), "Has", "A"),
                        "Has",
                        "A",
                    ),
                ),
            ),
        )
        has = _trait("Has", assoc_types=("A",))
        other = _trait("Other")
        impls = (
            _impl("Other", _con("Int")),
            _impl("Probe", _con("Bool")),
            _impl("Probe", _con("Int")),
            _impl("Has", _con("Other", _var("a")), assoc_bindings=(("A", _con("Int")),)),
            _impl("Has", _con("List"), assoc_bindings=(("A", _con("Int")),)),
            _impl("Has", _con("List", _var("a")), assoc_bindings=(("A", _con("Bool")),)),
            _impl(
                "Has",
                _fun(_var("a"), _con("Int")),
                assoc_bindings=(("A", _con("Bool")),),
            ),
            _impl(
                "Has",
                _record(("z", _var("a"))),
                assoc_bindings=(("A", _con("Int")),),
            ),
            _impl(
                "Has",
                _record(("z", _var("a")), ("y", _var("b"))),
                assoc_bindings=(("A", _con("Int")),),
            ),
            _impl(
                "Has",
                _proj(_var("a"), "Has", "B"),
                assoc_bindings=(("A", _con("Int")),),
            ),
            _impl(
                "Has",
                _proj(_var("a"), "Has", "A"),
                assoc_bindings=(("A", _con("Int")),),
            ),
            _impl(
                "Has",
                _con("Pair", _var("a"), _var("a")),
                assoc_bindings=(("A", _con("Bool")),),
            ),
            _impl(
                "Has",
                _record(("x", _var("a"))),
                assoc_bindings=(("A", _con("Bool")),),
            ),
            _impl("Has", _con("Int"), assoc_bindings=(("A", _con("Int")),)),
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(probe, has, other),
                impls=impls,
                bindings=(
                    _bind("v1", type_link_old.TraitMethodCall("Probe", "list_proj", type_link_old.Lit("Int"))),
                    _bind("v2", type_link_old.TraitMethodCall("Probe", "record_proj", type_link_old.Lit("Int"))),
                    _bind("v3", type_link_old.TraitMethodCall("Probe", "fun_proj", type_link_old.Lit("Int"))),
                    _bind("v4", type_link_old.TraitMethodCall("Probe", "fun_ok_proj", type_link_old.Lit("Int"))),
                    _bind("v5", type_link_old.TraitMethodCall("Probe", "proj_proj", type_link_old.Lit("Int"))),
                    _bind("v6", type_link_old.Lam("x", type_link_old.TraitMethodCall("Probe", "var_proj", type_link_old.Lit("Int")))),
                    _bind("v7", type_link_old.TraitMethodCall("Probe", "missing_proj", type_link_old.Lit("Int"))),
                    _bind("v8", type_link_old.TraitMethodCall("Probe", "pair_proj", type_link_old.Lit("Int"))),
                    _bind("v9", type_link_old.TraitMethodCall("Probe", "nested_proj", type_link_old.Lit("Int"))),
                ),
            )
        )
        linker.check_workspace()
        self.assertEqual(linker.query_binding_type("a", "v1").body, _con("Bool"))
        self.assertEqual(linker.query_binding_type("a", "v2").body, _con("Bool"))
        self.assertEqual(
            linker.query_binding_type("a", "v3").body,
            _proj(_fun(_con("Int"), _con("Bool")), "Has", "A"),
        )
        self.assertEqual(linker.query_binding_type("a", "v4").body, _con("Bool"))
        self.assertEqual(linker.query_binding_type("a", "v5").body, _con("Int"))
        deferred = linker.query_binding_type("a", "v6").body
        self.assertIsInstance(deferred, type_link_old.TFun)
        if isinstance(deferred, type_link_old.TFun):
            self.assertIsInstance(deferred.ret, type_link_old.TProj)
        self.assertEqual(
            linker.query_binding_type("a", "v7").body,
            _proj(_con("Int"), "Has", "Z"),
        )
        self.assertIsInstance(
            linker.query_binding_type("a", "v8").body, type_link_old.TProj
        )
        self.assertEqual(linker.query_binding_type("a", "v9").body, _con("Int"))

    def test_projection_normalization_variable_head(self) -> None:
        """Verify a variable implementation head matches any target."""
        has = _trait("Has", assoc_types=("A",))
        probe = _trait(
            "Probe",
            methods=(
                _method(
                    "raw",
                    (),
                    _proj(_con("X"), "Has", "A"),
                ),
            ),
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(has, probe),
                impls=(
                    _impl(
                        "Has",
                        _var("a"),
                        assoc_bindings=(("A", _con("Int")),),
                    ),
                    _impl("Probe", _con("Int")),
                ),
                bindings=(
                    _bind("v", type_link_old.TraitMethodCall("Probe", "raw", type_link_old.Lit("Int"))),
                ),
            )
        )
        linker.check_workspace()
        self.assertEqual(linker.query_binding_type("a", "v").body, _con("Int"))

    def test_resolve_freshens_varied_impl_heads(self) -> None:
        """Verify trait resolution handles varied head shapes."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(_trait("Has"), _trait("Other")),
                impls=(
                    _impl("Other", _con("Int")),
                    _impl("Has", _proj(_var("a"), "Has", "A")),
                    _impl("Has", _fun(_var("a"), _var("b"))),
                    _impl("Has", _record(("x", _var("a")))),
                    _impl("Has", _con("List", _var("a"))),
                ),
            )
        )
        projection_impl = _impl("Has", _proj(_var("a"), "Has", "A"))
        self.assertEqual(
            linker.resolve_trait_impl("a", "Has", _proj(_con("Int"), "Has", "A")).trait_name,
            projection_impl.trait_name,
        )
        self.assertEqual(
            linker.resolve_trait_impl("a", "Has", _fun(_con("Int"), _con("Bool"))).head,
            _fun(_var("a"), _var("b")),
        )
        self.assertEqual(
            linker.resolve_trait_impl("a", "Has", _record(("x", _con("Int")))).head,
            _record(("x", _var("a"))),
        )
        self.assertEqual(
            linker.resolve_trait_impl("a", "Has", _con("List", _con("Int"))).head,
            _con("List", _var("a")),
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("a", "Has", _proj(_con("Int"), "Has", "B"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("a", "Has", _con("Bool"))

    def test_supertrait_entailment_direct_bound(self) -> None:
        """Verify supertrait obligations discharge against direct bounds."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(
                    _trait("A"),
                    _trait("B", supertraits=("A",)),
                    _trait("C"),
                    _trait("D"),
                ),
                impls=(
                    _impl("A", _con("Bool")),
                    _impl("A", _con("Int"), bounds=(_constraint("C", _con("Int")),)),
                    _impl(
                        "B",
                        _con("Int"),
                        bounds=(
                            _constraint("D", _con("Int")),
                            _constraint("C", _con("Bool")),
                            _constraint("C", _con("Int")),
                        ),
                    ),
                    _impl("C", _con("Int")),
                ),
            )
        )
        linker.check_workspace()

    def test_supertrait_entailment_recursive_discharge_rejected(self) -> None:
        """Verify unprovided supertrait impl bounds are rejected."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(
                    _trait("A"),
                    _trait("B", supertraits=("A",)),
                    _trait("C"),
                    _trait("D", supertraits=("C", "E")),
                    _trait("E"),
                ),
                impls=(
                    _impl("A", _con("Int"), bounds=(_constraint("D", _con("Int")),)),
                    _impl("B", _con("Int")),
                    _impl("C", _con("Bool")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_supertrait_entailment_impl_discharge_accepted(self) -> None:
        """Verify a required trait with a matching impl discharges its bound."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(
                    _trait("A"),
                    _trait("B", supertraits=("A",)),
                    _trait("C"),
                ),
                impls=(
                    _impl("A", _con("Int"), bounds=(_constraint("C", _con("Int")),)),
                    _impl("B", _con("Int")),
                    _impl("C", _con("Int")),
                ),
            )
        )
        linker.check_workspace()

    def test_supertrait_entailment_cycle_rejected(self) -> None:
        """Verify cyclic entailment discharge rejects the implementation."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(
                    _trait("A"),
                    _trait("B", supertraits=("A",)),
                    _trait("S"),
                ),
                impls=(
                    _impl(
                        "S",
                        _con("List", _var("a")),
                        bounds=(
                            _constraint("S", _con("List", _var("a"))),
                        ),
                    ),
                    _impl(
                        "A",
                        _con("List", _var("a")),
                        bounds=(
                            _constraint("S", _con("List", _var("a"))),
                        ),
                    ),
                    _impl("B", _con("List", _con("Int"))),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_constraint_on_environment_variable_is_dropped(self) -> None:
        """Verify constraints over non-quantified variables are dropped."""
        eq = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        expr = type_link_old.Lam(
            "x",
            type_link_old.Let(
                "v",
                type_link_old.Lam(
                    "y",
                    type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x")),
                ),
                type_link_old.Lit("Int"),
            ),
        )
        linker = _new_linker()
        linker.register_module(
            _module("a", traits=(eq,), bindings=(_bind("f", expr),))
        )
        linker.check_workspace()
        self.assertEqual(
            linker.query_binding_type("a", "f").body,
            _fun(_var("t0"), _con("Int")),
        )

    def test_redundant_constraint_across_recursive_scheme(self) -> None:
        """Verify redundant supertrait constraints drop in one binding."""
        eq = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        ord_trait = _trait(
            "Ord",
            supertraits=("Eq", "Sub"),
            methods=(_method("cmp", (), _con("Bool")),),
        )
        sub_trait = _trait("Sub", supertraits=("Eq",))
        expr = type_link_old.Lam(
            "x",
            type_link_old.Lam(
                "y",
                type_link_old.Record(
                    (
                        ("a", type_link_old.Var("x")),
                        ("b", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"))),
                        ("c", type_link_old.TraitMethodCall("Ord", "cmp", type_link_old.Var("x"))),
                        ("d", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("y"))),
                    )
                ),
            ),
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(eq, ord_trait, sub_trait),
                bindings=(_bind("f", expr),),
            )
        )
        linker.check_workspace()
        self.assertEqual(
            tuple(
                constraint.trait_name
                for constraint in linker.query_binding_type("a", "f").constraints
            ),
            ("Eq", "Ord"),
        )

    def test_diamond_import_closure_visits_once(self) -> None:
        """Verify closure collection tolerates duplicated transitive imports."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("c", imports=("a",)))
        linker.register_module(_module("b", imports=("a", "c")))
        linker.register_module(_module("e", imports=("a", "c")))
        linker.register_module(_module("d", imports=("b", "e")))
        linker.check_workspace()
        self.assertTrue(linker.is_module_checked("b"))
        self.assertTrue(linker.is_module_checked("d"))

    def test_application_record_mismatch_rejected(self) -> None:
        """Verify record field-set mismatches fail unification."""
        expr = type_link_old.App(
            type_link_old.Lam("r", type_link_old.FieldAccess(type_link_old.Var("r"), "x")),
            type_link_old.Record((("y", type_link_old.Lit("Int")),)),
        )
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("v", expr),)))
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_method_with_function_signature_checked(self) -> None:
        """Verify record well-formedness traverses function and record terms."""
        trait = _trait(
            "T",
            methods=(
                _method(
                    "m",
                    (_fun(_con("Int"), _record(("x", _con("Bool")))),),
                    _record(("y", _proj(_con("Int"), "T", "A"))),
                ),
            ),
            assoc_types=("A",),
        )
        linker = _new_linker()
        linker.register_module(_module("a", traits=(trait,)))
        linker.check_workspace()

    def test_record_projection_field_type_mismatch(self) -> None:
        """Verify record pattern matching rejects mismatched field types."""
        has = _trait("Has", assoc_types=("A",))
        probe = _trait(
            "Probe",
            methods=(
                _method(
                    "raw",
                    (),
                    _proj(_record(("x", _con("Bool"))), "Has", "A"),
                ),
            ),
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(has, probe),
                impls=(
                    _impl(
                        "Has",
                        _record(("x", _con("Int"))),
                        assoc_bindings=(("A", _con("Int")),),
                    ),
                    _impl("Probe", _con("Int")),
                ),
                bindings=(
                    _bind("v", type_link_old.TraitMethodCall("Probe", "raw", type_link_old.Lit("Int"))),
                ),
            )
        )
        linker.check_workspace()
        self.assertEqual(
            linker.query_binding_type("a", "v").body,
            _proj(_record(("x", _con("Bool"))), "Has", "A"),
        )



class TypeLinkerInvalidationTest(LifecycleTestCase):
    """Verify invalidation, re-check counting, and staged batch semantics."""

    def test_identical_update_rechecks_module_and_skips_dependents(self) -> None:
        """Verify an identical update rechecks the module but skips dependents."""
        definition = _module(
            "a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
        )
        linker = _new_linker()
        linker.register_module(definition)
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Var("f")),))
        )
        linker.register_module(
            _module("c", imports=("b",), bindings=(_bind("h", type_link_old.Var("g")),))
        )
        linker.check_workspace()
        linker.update_module(definition)
        self.assertFalse(linker.is_module_checked("a"))
        self.assertFalse(linker.is_module_checked("b"))
        self.assertFalse(linker.is_module_checked("c"))
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b", "c"))
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 1)
        self.assertEqual(linker.recheck_count("c"), 1)

    def test_identical_batch_upsert_rechecks_module_and_skips_dependents(self) -> None:
        """Verify an identical batch upsert rechecks the module but skips dependents."""
        definition = _module(
            "a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
        )
        linker = _new_linker()
        linker.register_module(definition)
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Var("f")),))
        )
        linker.check_workspace()
        report = linker.apply_workspace_batch((definition,))
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 1)

    def test_update_leaf_only_keeps_unrelated_state(self) -> None:
        """Verify updating a leaf module leaves unrelated modules certified."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        linker.check_workspace()
        linker.update_module(_module("b"))
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertFalse(linker.is_module_checked("b"))

    def test_batch_empty_is_noop(self) -> None:
        """Verify an empty batch reports no checked or skipped modules."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Lit("Int")),))
        )
        linker.check_workspace()
        report = linker.apply_workspace_batch(())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(linker.recheck_count("a"), 1)

    def test_batch_removal_allowed_when_survivor_drops_import(self) -> None:
        """Verify a removal succeeds when its survivor drops the import in-batch."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        linker.check_workspace()
        linker.apply_workspace_batch((_module("b"),), ("a",))
        self.assertEqual(tuple(linker.module_ids()), ("b",))
        self.assertTrue(linker.is_module_checked("b"))

    def test_batch_removal_conflict_with_readded_import_rejected(self) -> None:
        """Verify a survivor keeping a removed import rejects the batch."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        linker.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            linker.apply_workspace_batch(
                (_module("b", imports=("a",)),), ("a",)
            )
        self.assertEqual(tuple(linker.module_ids()), ("a", "b"))
        self.assertTrue(linker.is_module_checked("a"))

    def test_batch_multi_module_cycle_rejected(self) -> None:
        """Verify a three-module cycle introduced by a batch rolls back."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b"))
        linker.register_module(_module("c"))
        linker.check_workspace()
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            linker.apply_workspace_batch(
                (
                    _module("a", imports=("c",)),
                    _module("b", imports=("a",)),
                    _module("c", imports=("b",)),
                )
            )
        self.assertEqual(linker.get_module("a").imports, ())
        self.assertTrue(linker.is_module_checked("a"))
        self.assertTrue(linker.is_module_checked("c"))

    def test_batch_forward_reference_upserts(self) -> None:
        """Verify batch upserts validate against the staged result."""
        linker = _new_linker()
        report = linker.apply_workspace_batch(
            (_module("b", imports=("a",)), _module("a"))
        )
        self.assertEqual(report.checked_modules, ("a", "b"))
        self.assertEqual(tuple(linker.module_ids()), ("a", "b"))

    def test_blocked_removal_retains_certified_snapshot(self) -> None:
        """Verify a blocked removal preserves queryable certified state."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        linker.register_module(_module("b", imports=("a",)))
        linker.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            linker.remove_module("a")
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(
            linker.query_binding_type("a", "f").quantified,
            ("t0",),
        )

    def test_trait_only_ancestor_change_invalidates_closure(self) -> None:
        """Verify a trait-only ancestor edit rechecks the transitive closure."""
        linker = _new_linker()
        linker.register_module(_module("a", traits=(_trait("T"),)))
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Lit("Int")),))
        )
        linker.register_module(
            _module("c", imports=("b",), bindings=(_bind("h", type_link_old.Var("g")),))
        )
        linker.check_workspace()
        linker.update_module(
            _module("a", traits=(_trait("T"), _trait("U")))
        )
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(linker.recheck_count("c"), 2)

    def test_alpha_equivalent_field_reorder_cutoff(self) -> None:
        """Verify field-reordered record bindings keep dependents skipped."""
        record_a = type_link_old.Record(
            (
                ("x", type_link_old.Lit("Int")),
                ("y", type_link_old.Lit("Bool")),
            )
        )
        record_b = type_link_old.Record(
            (
                ("y", type_link_old.Lit("Bool")),
                ("x", type_link_old.Lit("Int")),
            )
        )
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("r", record_a),)))
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Var("r")),))
        )
        linker.check_workspace()
        linker.update_module(_module("a", bindings=(_bind("r", record_b),)))
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a",))
        self.assertEqual(report.skipped_modules, ("b",))
        self.assertEqual(linker.recheck_count("a"), 2)
        self.assertEqual(linker.recheck_count("b"), 1)

    def test_register_empty_id_collides(self) -> None:
        """Verify empty-string module identifiers participate in uniqueness."""
        linker = _new_linker()
        linker.register_module(_module(""))
        self.assertEqual(tuple(linker.module_ids()), ("",))
        with self.assertRaises(type_link_old.DuplicateModuleError):
            linker.register_module(_module(""))

    def test_register_missing_empty_import_reports_fields(self) -> None:
        """Verify missing-import diagnostics expose the empty import name."""
        linker = _new_linker()
        linker.register_module(_module("present"))
        with self.assertRaises(type_link_old.MissingImportError) as context:
            linker.register_module(_module("a", imports=("present", "")))
        self.assertEqual(context.exception.module_id, "a")
        self.assertEqual(context.exception.missing_import, "")

    def test_query_after_identical_update_raises(self) -> None:
        """Verify an invalidated module cannot answer binding queries."""
        definition = _module(
            "a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
        )
        linker = _new_linker()
        linker.register_module(definition)
        linker.check_workspace()
        linker.update_module(definition)
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.query_binding_type("a", "f")

    def test_resolve_parametric_target_with_fresh_variable(self) -> None:
        """Verify a fresh-variable target resolves the unique generic impl."""
        impl = _impl("Has", _con("List", _var("a")))
        linker = _new_linker()
        linker.register_module(
            _module("a", traits=(_trait("Has"),), impls=(impl,))
        )
        self.assertEqual(
            linker.resolve_trait_impl(
                "a", "Has", _con("List", _var("?target"))
            ),
            impl,
        )


class TypeLinkerClosureInvalidationTest(LifecycleTestCase):
    """Verify implementation changes propagate and failed passes roll back."""

    def test_impl_bounds_ancestor_change_invalidates_closure(self) -> None:
        """Verify an impl bounds edit rechecks the transitive dependent chain."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(_trait("T"), _trait("S")),
                impls=(_impl("T", _con("Int")),),
            )
        )
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Lit("Int")),))
        )
        linker.register_module(
            _module("c", imports=("b",), bindings=(_bind("h", type_link_old.Var("g")),))
        )
        linker.check_workspace()
        linker.update_module(
            _module(
                "a",
                traits=(_trait("T"), _trait("S")),
                impls=(
                    _impl(
                        "T",
                        _con("Int"),
                        bounds=(_constraint("S", _con("Int")),),
                    ),
                ),
            )
        )
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(linker.recheck_count("c"), 2)

    def test_impl_assoc_ancestor_change_invalidates_closure(self) -> None:
        """Verify an associated-type binding edit rechecks dependents."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(_trait("T", assoc_types=("A",)),),
                impls=(
                    _impl("T", _con("Int"), assoc_bindings=(("A", _con("Int")),)),
                ),
            )
        )
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Lit("Int")),))
        )
        linker.register_module(
            _module("c", imports=("b",), bindings=(_bind("h", type_link_old.Var("g")),))
        )
        linker.check_workspace()
        linker.update_module(
            _module(
                "a",
                traits=(_trait("T", assoc_types=("A",)),),
                impls=(
                    _impl("T", _con("Int"), assoc_bindings=(("A", _con("Bool")),)),
                ),
            )
        )
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("a", "b", "c"))
        self.assertEqual(linker.recheck_count("c"), 2)

    def test_partial_pass_rollback_preserves_earlier_module(self) -> None:
        """Verify a later coherence failure rolls back earlier re-checks."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "aa", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
            )
        )
        linker.register_module(
            _module("bb", imports=("aa",), bindings=(_bind("g", type_link_old.Var("f")),))
        )
        linker.register_module(
            _module("kk", bindings=(_bind("k", type_link_old.Lit("Int")),))
        )
        linker.check_workspace()
        linker.update_module(
            _module(
                "aa", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Lit("Int"))),)
            )
        )
        duplicate_methods = (
            _method("m", (), _con("Int")),
            _method("m", (), _con("Bool")),
        )
        linker.register_module(
            _module("zz", traits=(_trait("Broken", methods=duplicate_methods),))
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()
        self.assertTrue(linker.is_module_checked("kk"))
        self.assertEqual(linker.query_binding_type("kk", "k").body, _con("Int"))
        self.assertEqual(linker.recheck_count("aa"), 1)
        self.assertEqual(linker.recheck_count("bb"), 1)
        self.assertEqual(linker.recheck_count("zz"), 0)

    def test_failed_module_recheck_count_stays_zero(self) -> None:
        """Verify a failing module never increments its re-check counter."""
        linker = _new_linker()
        linker.register_module(
            _module("bad", bindings=(_bind("f", type_link_old.Var("missing")),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()
        self.assertFalse(linker.is_module_checked("bad"))
        self.assertEqual(linker.recheck_count("bad"), 0)

    def test_missing_import_update_preserves_prior_state(self) -> None:
        """Verify a rejected update leaves definition and snapshot intact."""
        definition = _module(
            "a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
        )
        linker = _new_linker()
        linker.register_module(definition)
        linker.check_workspace()
        with self.assertRaises(type_link_old.MissingImportError):
            linker.update_module(
                _module(
                    "a",
                    imports=("missing",),
                    bindings=(_bind("f", type_link_old.Lit("Int")),),
                )
            )
        self.assertEqual(linker.get_module("a"), definition)
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(
            linker.query_binding_type("a", "f").quantified,
            ("t0",),
        )


class TypeLinkerDocEdgeTest(LifecycleTestCase):
    """Verify remaining contracted edge cases across checking and resolution."""

    def test_dirty_dependent_rechecked_upstream_skipped(self) -> None:
        """Verify a locally edited dependent re-checks alone."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
            )
        )
        linker.register_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Var("f")),))
        )
        linker.check_workspace()
        linker.update_module(
            _module("b", imports=("a",), bindings=(_bind("g", type_link_old.Lam("x", type_link_old.Var("x"))),))
        )
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ("b",))
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 1)
        self.assertEqual(linker.recheck_count("b"), 2)

    def test_check_idempotent_second_pass(self) -> None:
        """Verify a second pass after one invalidation re-checks nothing."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
            )
        )
        linker.check_workspace()
        linker.update_module(
            _module(
                "a", bindings=(_bind("f", type_link_old.Lam("y", type_link_old.Var("y"))),)
            )
        )
        first = linker.check_workspace()
        self.assertEqual(first.checked_modules, ("a",))
        second = linker.check_workspace()
        self.assertEqual(second.checked_modules, ())
        self.assertEqual(second.skipped_modules, ("a",))
        self.assertEqual(linker.recheck_count("a"), 2)

    def test_diamond_recheck_order(self) -> None:
        """Verify a changed diamond ancestor rechecks branches and join once."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "root", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
            )
        )
        linker.register_module(
            _module("br_a", imports=("root",), bindings=(_bind("g", type_link_old.Var("f")),))
        )
        linker.register_module(
            _module("br_b", imports=("root",), bindings=(_bind("h", type_link_old.Var("f")),))
        )
        linker.register_module(
            _module(
                "join",
                imports=("br_a", "br_b"),
                bindings=(_bind("j", type_link_old.Var("g")),),
            )
        )
        linker.check_workspace()
        linker.update_module(
            _module(
                "root",
                bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Lit("Int"))),),
            )
        )
        report = linker.check_workspace()
        checked = report.checked_modules
        self.assertEqual(set(checked), {"root", "br_a", "br_b", "join"})
        self.assertLess(checked.index("root"), checked.index("br_a"))
        self.assertLess(checked.index("root"), checked.index("br_b"))
        self.assertLess(checked.index("br_a"), checked.index("join"))
        self.assertLess(checked.index("br_b"), checked.index("join"))
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(linker.recheck_count("join"), 2)

    def test_all_certified_workspace_recheck_is_noop(self) -> None:
        """Verify a fully certified workspace re-checks nothing."""
        linker = _new_linker()
        linker.register_module(
            _module("a", bindings=(_bind("f", type_link_old.Lit("Int")),))
        )
        linker.check_workspace()
        report = linker.check_workspace()
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ("a",))
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(linker.recheck_count("a"), 1)

    def test_query_alpha_normalizes_record_and_constraints(self) -> None:
        """Verify query schemes sort record fields and canonicalize constraints."""
        eq = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        expr = type_link_old.Lam(
            "x",
            type_link_old.Lam(
                "y",
                type_link_old.Record(
                    (
                        ("c", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("x"))),
                        ("a", type_link_old.Var("y")),
                        ("d", type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Var("y"))),
                        ("b", type_link_old.Var("x")),
                    )
                ),
            ),
        )
        linker = _new_linker()
        linker.register_module(
            _module("a", traits=(eq,), bindings=(_bind("f", expr),))
        )
        linker.check_workspace()
        scheme = linker.query_binding_type("a", "f")
        self.assertEqual(scheme.quantified, ("t0", "t1"))
        self.assertEqual(
            scheme.body,
            _fun(
                _var("t0"),
                _fun(
                    _var("t1"),
                    _record(
                        ("a", _var("t1")),
                        ("b", _var("t0")),
                        ("c", _con("Bool")),
                        ("d", _con("Bool")),
                    ),
                ),
            ),
        )
        self.assertEqual(
            scheme.constraints,
            (
                _constraint("Eq", _var("t0")),
                _constraint("Eq", _var("t1")),
            ),
        )

    def test_constructor_arity_and_projection_unification(self) -> None:
        """Verify constructor arity and projection unification boundaries."""
        int_impl = _impl("Has", _con("Int"))
        list_impl = _impl("Has", _con("List", _var("a")))
        projection_impl = _impl("Has", _proj(_var("p"), "Has", "A"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(_trait("Has"),),
                impls=(int_impl, list_impl, projection_impl),
            )
        )
        self.assertEqual(
            linker.resolve_trait_impl("a", "Has", _con("Int")), int_impl
        )
        self.assertEqual(
            linker.resolve_trait_impl("a", "Has", _con("List", _con("Int"))),
            list_impl,
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("a", "Has", _con("List"))
        self.assertEqual(
            linker.resolve_trait_impl(
                "a", "Has", _proj(_con("Int"), "Has", "A")
            ),
            projection_impl,
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl(
                "a", "Has", _proj(_con("Int"), "Has", "B")
            )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("a", "Has", _con("Bool"))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("a", "Has", _fun(_con("Int"), _con("Bool")))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("a", "Has", _record(("x", _con("Int"))))

    def test_batch_late_failure_rolls_back_earlier_stages(self) -> None:
        """Verify a late batch inference failure restores the pre-batch state."""
        keep = _module(
            "keep", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
        )
        gone = _module("gone")
        linker = _new_linker()
        linker.register_module(keep)
        linker.register_module(gone)
        linker.check_workspace()
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.apply_workspace_batch(
                (
                    _module("mid", bindings=(_bind("g", type_link_old.Lit("Int")),)),
                    _module("zz_bad", bindings=(_bind("bad", type_link_old.Var("missing")),)),
                ),
                ("gone",),
            )
        self.assertEqual(tuple(linker.module_ids()), ("gone", "keep"))
        self.assertEqual(linker.get_module("keep"), keep)
        self.assertEqual(linker.get_module("gone"), gone)
        self.assertTrue(linker.is_module_checked("keep"))
        self.assertTrue(linker.is_module_checked("gone"))
        self.assertEqual(linker.recheck_count("keep"), 1)
        self.assertEqual(linker.recheck_count("gone"), 1)
        self.assertEqual(
            linker.query_binding_type("keep", "f").quantified,
            ("t0",),
        )

    def test_resolve_multihop_visibility_and_sibling_invisibility(self) -> None:
        """Verify resolution sees transitive but not sibling implementations."""
        base_impl = _impl("Has", _con("Int"))
        linker = _new_linker()
        linker.register_module(
            _module("base", traits=(_trait("Has"),), impls=(base_impl,))
        )
        linker.register_module(_module("m1", imports=("base",)))
        linker.register_module(_module("m2", imports=("m1",)))
        linker.register_module(_module("far", imports=("m2",)))
        linker.register_module(
            _module(
                "sib",
                traits=(_trait("Has"),),
                impls=(_impl("Has", _con("Bool")),),
            )
        )
        linker.check_workspace()
        self.assertEqual(
            linker.resolve_trait_impl("far", "Has", _con("Int")), base_impl
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("far", "Has", _con("Bool"))

    def test_resolve_branch_overlap_rejected(self) -> None:
        """Verify impls reachable through separate branches overlap."""
        linker = _new_linker()
        linker.register_module(_module("base", traits=(_trait("Has"),)))
        linker.register_module(
            _module(
                "left",
                imports=("base",),
                impls=(_impl("Has", _con("Box", _var("a"))),),
            )
        )
        linker.register_module(
            _module(
                "right",
                imports=("base",),
                impls=(_impl("Has", _con("Box", _var("b"))),),
            )
        )
        linker.register_module(_module("join", imports=("left", "right")))
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.resolve_trait_impl("join", "Has", _con("Box", _con("Int")))

    def test_update_introduces_cycle_reports_ordered_loop(self) -> None:
        """Verify a cycle introduced by update reports the closed loop order."""
        linker = _new_linker()
        linker.register_module(_module("a"))
        linker.register_module(_module("b", imports=("a",)))
        linker.register_module(_module("c", imports=("b",)))
        with self.assertRaises(type_link_old.ModuleDependencyCycleError) as context:
            linker.update_module(_module("a", imports=("c",)))
        self.assertEqual(context.exception.cycle, ("a", "c", "b", "a"))
        self.assertEqual(linker.get_module("a").imports, ())

    def test_register_failures_leave_state_unchanged(self) -> None:
        """Verify duplicate, self-import, and missing-import failures are no-ops."""
        definition = _module(
            "a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
        )
        linker = _new_linker()
        linker.register_module(definition)
        linker.check_workspace()
        with self.assertRaises(type_link_old.DuplicateModuleError):
            linker.register_module(definition)
        with self.assertRaises(type_link_old.ModuleDependencyCycleError):
            linker.register_module(_module("s", imports=("s",)))
        with self.assertRaises(type_link_old.MissingImportError):
            linker.register_module(_module("m", imports=("nope",)))
        self.assertEqual(tuple(linker.module_ids()), ("a",))
        self.assertEqual(linker.get_module("a"), definition)
        self.assertTrue(linker.is_module_checked("a"))
        self.assertEqual(
            linker.query_binding_type("a", "f").quantified,
            ("t0",),
        )

    def test_supertrait_entailment_follows_bound_supertraits(self) -> None:
        """Verify entailment follows the supertrait closure of impl bounds."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(
                    _trait("A"),
                    _trait("B", supertraits=("C",)),
                    _trait("C"),
                    _trait("X", supertraits=("A",)),
                ),
                impls=(
                    _impl("A", _con("Int"), bounds=(_constraint("C", _con("Int")),)),
                    _impl("X", _con("Int"), bounds=(_constraint("B", _con("Int")),)),
                ),
            )
        )
        linker.check_workspace()

    def test_trait_method_params_are_argument_types_only(self) -> None:
        """Verify dispatch arity counts method arguments without the receiver."""
        trait = _trait(
            "Eq",
            methods=(_method("pick", (_con("Int"),), _con("Bool")),),
        )
        expr = type_link_old.TraitMethodCall(
            "Eq", "pick", type_link_old.Lit("Int"), (type_link_old.Lit("Int"),)
        )
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                type_decls=("Int",),
                traits=(trait,),
                impls=(_impl("Eq", _con("Int")),),
                bindings=(_bind("v", expr),),
            )
        )
        linker.check_workspace()
        self.assertEqual(linker.query_binding_type("a", "v").body, _con("Bool"))

    def test_let_alias_of_parameter_stays_monomorphic(self) -> None:
        """Verify a let alias of an enclosing parameter is not generalized."""
        expr = type_link_old.Lam(
            "x",
            type_link_old.Let(
                "alias",
                type_link_old.Var("x"),
                type_link_old.Record(
                    (
                        ("a", type_link_old.Var("alias")),
                        ("b", type_link_old.Var("x")),
                    )
                ),
            ),
        )
        linker = _new_linker()
        linker.register_module(_module("a", bindings=(_bind("f", expr),)))
        linker.check_workspace()
        scheme = linker.query_binding_type("a", "f")
        self.assertEqual(scheme.quantified, ("t0",))
        self.assertEqual(
            scheme.body,
            _fun(
                _var("t0"),
                _record(("a", _var("t0")), ("b", _var("t0"))),
            ),
        )
        self.assertEqual(scheme.constraints, ())

    def test_recheck_count_resets_after_remove_and_readd(self) -> None:
        """Verify re-registering a removed module resets its re-check count."""
        module = _module(
            "a", bindings=(_bind("f", type_link_old.Lam("x", type_link_old.Var("x"))),)
        )
        linker = _new_linker()
        linker.register_module(module)
        linker.check_workspace()
        self.assertEqual(linker.recheck_count("a"), 1)
        linker.remove_module("a")
        linker.register_module(module)
        self.assertFalse(linker.is_module_checked("a"))
        self.assertEqual(linker.recheck_count("a"), 0)
        linker.check_workspace()
        self.assertEqual(linker.recheck_count("a"), 1)

    def test_empty_batch_on_empty_workspace(self) -> None:
        """Verify an empty batch over an empty workspace reports nothing."""
        linker = _new_linker()
        report = linker.apply_workspace_batch(())
        self.assertEqual(report.checked_modules, ())
        self.assertEqual(report.skipped_modules, ())
        self.assertEqual(report.total_bindings, 0)
        self.assertEqual(tuple(linker.module_ids()), ())

    def test_impl_supertrait_bounds_not_entailed_rejected(self) -> None:
        """Verify unentailed supertrait impl bounds reject an implementation."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(
                    _trait("A"),
                    _trait("B", supertraits=("A",)),
                    _trait("C"),
                ),
                impls=(
                    _impl("A", _con("Int"), bounds=(_constraint("C", _con("Int")),)),
                    _impl("B", _con("Int")),
                    _impl("C", _con("Bool")),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_arity_checked_before_impl_resolution(self) -> None:
        """Verify arity errors precede receiver implementation resolution."""
        trait = _trait(
            "Eq",
            methods=(_method("eq", (_con("Int"),), _con("Bool")),),
        )
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Bool"))
        linker = _new_linker()
        linker.register_module(
            _module("a", traits=(trait,), bindings=(_bind("v", expr),))
        )
        with self.assertRaises(type_link_old.TypeCheckError):
            linker.check_workspace()

    def test_dispatch_discharges_impl_bounds(self) -> None:
        """Verify dispatch rejects an unprovable impl bound obligation."""
        trait = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(trait, _trait("Ord")),
                impls=(
                    _impl(
                        "Eq",
                        _con("Int"),
                        bounds=(_constraint("Ord", _con("Int")),),
                    ),
                ),
                bindings=(_bind("v", expr),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_dispatch_rejects_recursive_impl_bound(self) -> None:
        """Verify dispatch rejects a self-referential impl bound."""
        trait = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(trait,),
                impls=(
                    _impl(
                        "Eq",
                        _con("Int"),
                        bounds=(_constraint("Eq", _con("Int")),),
                    ),
                ),
                bindings=(_bind("v", expr),),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_dispatch_accepts_repeated_dischargeable_impl_bound(self) -> None:
        """Verify a duplicated dischargeable impl bound is accepted."""
        trait = _trait("Eq", methods=(_method("eq", (), _con("Bool")),))
        expr = type_link_old.TraitMethodCall("Eq", "eq", type_link_old.Lit("Int"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(trait, _trait("Ord")),
                impls=(
                    _impl(
                        "Eq",
                        _con("Int"),
                        bounds=(
                            _constraint("Ord", _con("Int")),
                            _constraint("Ord", _con("Int")),
                        ),
                    ),
                    _impl("Ord", _con("Int")),
                ),
                bindings=(_bind("v", expr),),
            )
        )
        linker.check_workspace()

    def test_supertrait_entailment_weaker_bound_rejected(self) -> None:
        """Verify a weaker supertrait bound does not entail the required bound."""
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(
                    _trait("A"),
                    _trait("B", supertraits=("A",)),
                    _trait("D", supertraits=("E",)),
                    _trait("E"),
                ),
                impls=(
                    _impl("A", _con("Int"), bounds=(_constraint("D", _con("Int")),)),
                    _impl("B", _con("Int"), bounds=(_constraint("E", _con("Int")),)),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

    def test_projection_receiver_with_free_variables_defers(self) -> None:
        """Verify a projection over a variable receiver defers to a constraint."""
        trait = _trait(
            "Has",
            assoc_types=("A",),
            methods=(
                _method("proj", (), _proj(_var("a"), "Has", "A")),
                _method("use", (), _con("Bool")),
            ),
        )
        inner = type_link_old.TraitMethodCall("Has", "proj", type_link_old.Var("x"))
        expr = type_link_old.Lam(
            "x", type_link_old.TraitMethodCall("Has", "use", inner)
        )
        linker = _new_linker()
        linker.register_module(
            _module("a", traits=(trait,), bindings=(_bind("f", expr),))
        )
        linker.check_workspace()
        scheme = linker.query_binding_type("a", "f")
        self.assertEqual(scheme.body, _fun(_var("t0"), _con("Bool")))
        self.assertEqual(len(scheme.constraints), 2)

    def test_generalize_ambiguous_constraint_rejected(self) -> None:
        """Verify a constraint variable outside body and environment is ambiguous."""
        trait = _trait("T", methods=(_method("m", (), _con("Bool")),))
        expr = type_link_old.TraitMethodCall("T", "m", type_link_old.Var("f"))
        linker = _new_linker()
        linker.register_module(
            _module(
                "a",
                traits=(trait,),
                bindings=(
                    _bind("f", type_link_old.Var("g")),
                    _bind("g", type_link_old.Var("f")),
                    _bind("v", expr),
                ),
            )
        )
        with self.assertRaises(type_link_old.TraitCoherenceError):
            linker.check_workspace()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-20T22:15:42Z
# LAST_CHANGED: 2026-11-20T22:15:00Z
# CHANGES:
# - [2026-11-20T22:15:00Z] [kind:behavior] [Lines: NEW] Delta: Fused role implementation and verification
# COVERAGE_AUDIT: 2026-11-20T22:15:00Z
# CROSS_QA_AUDIT: 2026-11-20T22:15:42Z
# QA_AUDIT: 2026-11-20T22:15:00Z
# TEST_REQ_AUDIT: 2026-11-20T22:15:05Z
# --- END AUTOFAB METADATA ---

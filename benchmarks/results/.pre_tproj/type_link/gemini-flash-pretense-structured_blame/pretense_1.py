# === File: type_link_impl_pretense.py ===
from __future__ import annotations

from typing import Any, Collection, Sequence

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import LifecycleRegistry, LifecycleTestCase, enter_phase, get_singleton, system
from type_link_gemini_flash_2.parts.type_link.lib.type_link import (
    App,
    BindingDef,
    DuplicateModuleError,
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
    TRecord,
    TVar,
    TraitCoherenceError,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeLinker,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)
from type_link_gemini_flash_2.parts.type_link.lib.type_link_impl import TypeLinkerImpl
from type_link_gemini_flash_2.parts.type_link.pretense.type_link_pretense import (
    TypeLinkerStateMachine,
    check_workspace_coherence,
    has_import_cycle,
)


class TypeLinkerImplStateMachine(TypeLinkerStateMachine):
    """Implementation binding for TypeLinkerImpl."""

    def inner_module_ids(self) -> Collection[str]:
        return sut(TypeLinker).module_ids()

    def inner_get_module(self, module_id: str) -> ModuleDef:
        return sut(TypeLinker).get_module(module_id)

    def inner_is_module_checked(self, module_id: str) -> bool:
        return sut(TypeLinker).is_module_checked(module_id)

    def inner_recheck_count(self, module_id: str) -> int:
        return sut(TypeLinker).recheck_count(module_id)

    def inner_register_module(self, module: ModuleDef) -> None:
        sut(TypeLinker).register_module(module)

    def inner_update_module(self, module: ModuleDef) -> None:
        sut(TypeLinker).update_module(module)

    def inner_remove_module(self, module_id: str) -> None:
        sut(TypeLinker).remove_module(module_id)

    def inner_apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        return sut(TypeLinker).apply_workspace_batch(upserts, removals)

    def inner_check_workspace(self) -> WorkspaceReport:
        return sut(TypeLinker).check_workspace()

    def inner_query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        return sut(TypeLinker).query_binding_type(module_id, binding_name)

    def inner_resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        return sut(TypeLinker).resolve_trait_impl(module_id, trait_name, target_type)


def make_sut() -> TypeLinker:
    """Instantiate TypeLinkerImpl inside a fresh system lifecycle scope."""
    registry = LifecycleRegistry()
    registry.register_singleton(
        TypeLinkerImpl,
        keys=[TypeLinkerImpl, TypeLinker],
        tier=system,
    )
    scope = enter_phase(system, registry=registry)
    scope.__enter__()
    return get_singleton(TypeLinker)


TypeLinkerImplFuzzTest = compile_hypothesis_test_case(
    TypeLinkerImplStateMachine,
    sut_factory=make_sut,
    name="TypeLinkerImplFuzzTest",
)


class TestTypeLinkerImplReal(LifecycleTestCase):
    """Real-SUT verification tests for TypeLinkerImpl."""

    target = TypeLinkerImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = TypeLinkerImplStateMachine(
            singletons={TypeLinkerImpl: self.sut, TypeLinker: self.sut},
        )
        self.checked = self.sm.as_checked(TypeLinker, self.sut)

    def test_register_init_state(self) -> None:
        mod = ModuleDef(module_id="m_init", bindings=(BindingDef("x", Lit("Int")),))
        self.checked.register_module(mod)
        assert not self.checked.is_module_checked("m_init")  # [slug:type_link_impl.register.init_state]
        assert self.checked.recheck_count("m_init") == 0  # [slug:type_link_impl.register.init_state]

    def test_register_duplicate_raises(self) -> None:
        mod = ModuleDef(module_id="dup")
        self.checked.register_module(mod)
        self.checked.violating(DuplicateModuleError).register_module(mod)

    def test_register_self_cycle_raises(self) -> None:
        mod = ModuleDef(module_id="self_c", imports=("self_c",))
        self.checked.violating(ModuleDependencyCycleError).register_module(mod)

    def test_register_missing_import_raises(self) -> None:
        mod = ModuleDef(module_id="m_miss", imports=("nonexistent",))
        self.checked.violating(MissingImportError).register_module(mod)

    def test_inv_acyclic_dag_and_coherence(self) -> None:
        base = ModuleDef(
            module_id="base",
            type_decls=("Box",),
            traits=(
                TraitDef("Show", "a", (), (MethodSig("show", (), TCon("String")),)),
                TraitDef("OrdShow", "a", ("Show",), (MethodSig("cmp", (TVar("a"),), TCon("Int")),)),
            ),
            impls=(
                TraitImpl("Show", TCon("Int")),
                TraitImpl("Show", TCon("Box", (TVar("a"),))),
                TraitImpl("OrdShow", TCon("Int")),
            ),
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef("make_rec", Lam("x", Record((("val", Var("x")), ("ok", Lit("Bool")))))),
                BindingDef("pair_rec", Lam("y", Record((("z", Lit("Int")), ("a", Var("y")))))),
            ),
        )
        app = ModuleDef(
            module_id="app",
            imports=("base",),
            type_decls=("Wrap",),
            impls=(TraitImpl("Show", TCon("Wrap", (TVar("a"),))),),
            bindings=(
                BindingDef("use_id", App(Var("id"), Lit("Int"))),
                BindingDef("proj", FieldAccess(App(Var("make_rec"), Lit("String")), "val")),
                BindingDef("shown", TraitMethodCall("Show", "show", Lit("Int"), ())),
                BindingDef(
                    "poly",
                    Let(
                        "f",
                        Lam("y", Var("y")),
                        Record((("a", App(Var("f"), Lit("Int"))), ("b", App(Var("f"), Lit("Bool"))))),
                    ),
                ),
            ),
        )
        self.checked.register_module(base)
        self.checked.register_module(app)
        report = self.checked.check_workspace()
        assert report.checked_modules == ("base", "app")
        imports_map = {mid: self.checked.get_module(mid).imports for mid in self.checked.module_ids()}
        assert not has_import_cycle(imports_map)  # [slug:type_link_impl.inv.acyclic_dag]
        modules_map = {mid: self.checked.get_module(mid) for mid in self.checked.module_ids()}
        assert check_workspace_coherence(modules_map)  # [slug:type_link_impl.inv.coherence]
        id_scheme = self.checked.query_binding_type("base", "id")
        assert id_scheme == Scheme(("t0",), TFun(TVar("t0"), TVar("t0")))
        pair_scheme = self.checked.query_binding_type("base", "pair_rec")
        assert pair_scheme == Scheme(
            ("t0",),
            TFun(TVar("t0"), TRecord((("a", TVar("t0")), ("z", TCon("Int"))))),
        )
        poly_scheme = self.checked.query_binding_type("app", "poly")
        assert poly_scheme.body == TRecord((("a", TCon("Int")), ("b", TCon("Bool"))))
        resolved = self.checked.resolve_trait_impl("app", "Show", TCon("Box", (TCon("Int"),)))
        assert resolved == TraitImpl("Show", TCon("Box", (TVar("a"),)))

    def test_update_invalidates_transitive_dependents(self) -> None:
        a = ModuleDef(module_id="a", bindings=(BindingDef("va", Lit("Int")),))
        b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("vb", Var("va")),))
        c = ModuleDef(module_id="c", imports=("b",), bindings=(BindingDef("vc", Var("vb")),))
        self.checked.register_module(a)
        self.checked.register_module(b)
        self.checked.register_module(c)
        self.checked.check_workspace()
        a_v2 = ModuleDef(module_id="a", bindings=(BindingDef("va", Lit("Bool")),))
        self.checked.update_module(a_v2)
        assert not self.checked.is_module_checked("a")
        assert not self.checked.is_module_checked("b")
        assert not self.checked.is_module_checked("c")
        r2 = self.checked.check_workspace()
        assert r2.checked_modules == ("a", "b", "c")
        assert self.checked.recheck_count("b") == 2
        assert self.checked.recheck_count("c") == 2

    def test_update_cycle_preserves_state_on_error(self) -> None:
        a = ModuleDef(module_id="a", bindings=(BindingDef("va", Lit("Int")),))
        b = ModuleDef(module_id="b", imports=("a",), bindings=(BindingDef("vb", Var("va")),))
        self.checked.register_module(a)
        self.checked.register_module(b)
        self.checked.check_workspace()
        bad_a = ModuleDef(module_id="a", imports=("b",), bindings=(BindingDef("va", Lit("Int")),))
        self.checked.violating(ModuleDependencyCycleError).update_module(bad_a)  # [slug:type_link_impl.update.preserve_on_error]

    def test_update_unknown_raises(self) -> None:
        self.checked.violating(UnknownModuleError).update_module(ModuleDef(module_id="missing"))

    def test_update_missing_import_raises(self) -> None:
        self.checked.register_module(ModuleDef(module_id="a"))
        self.checked.violating(MissingImportError).update_module(
            ModuleDef(module_id="a", imports=("missing",))
        )

    def test_remove_module_ok(self) -> None:
        a = ModuleDef(module_id="a")
        b = ModuleDef(module_id="b", imports=("a",))
        self.checked.register_module(a)
        self.checked.register_module(b)
        self.checked.remove_module("b")
        self.checked.remove_module("a")
        assert tuple(self.checked.module_ids()) == ()

    def test_remove_unknown_raises(self) -> None:
        self.checked.violating(UnknownModuleError).remove_module("missing")

    def test_remove_imported_raises(self) -> None:
        self.checked.register_module(ModuleDef(module_id="a"))
        self.checked.register_module(ModuleDef(module_id="b", imports=("a",)))
        self.checked.violating(MissingImportError).remove_module("a")

    def test_check_early_cutoff(self) -> None:
        base = ModuleDef(
            module_id="base",
            type_decls=("Box",),
            traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
            impls=(TraitImpl("Eq", TCon("Box", (TVar("x"),))),),
            bindings=(BindingDef("id", Lam("x", Var("x"))),),
        )
        dep = ModuleDef(
            module_id="dep",
            imports=("base",),
            bindings=(BindingDef("use_id", App(Var("id"), Lit("Int"))),),
        )
        self.checked.register_module(base)
        self.checked.register_module(dep)
        r1 = self.checked.check_workspace()
        assert r1.checked_modules == ("base", "dep")
        assert self.checked.recheck_count("base") == 1
        assert self.checked.recheck_count("dep") == 1

        base_v2 = ModuleDef(
            module_id="base",
            type_decls=("Box",),
            traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
            impls=(TraitImpl("Eq", TCon("Box", (TVar("y"),))),),
            bindings=(BindingDef("id", Let("_tmp", Lit("Bool"), Lam("z", Var("z")))),),
        )
        self.checked.update_module(base_v2)
        r2 = self.checked.check_workspace()
        assert r2.checked_modules == ("base",)  # [slug:type_link_impl.check.early_cutoff]
        assert r2.skipped_modules == ("dep",)  # [slug:type_link_impl.check.early_cutoff]
        assert self.checked.recheck_count("base") == 2  # [slug:type_link_impl.check.early_cutoff]
        assert self.checked.recheck_count("dep") == 1  # [slug:type_link_impl.check.early_cutoff]

    def test_check_rollback_on_type_error(self) -> None:
        base = ModuleDef(module_id="base", bindings=(BindingDef("ok", Lit("Int")),))
        bad = ModuleDef(
            module_id="bad",
            imports=("base",),
            bindings=(BindingDef("err", App(Lit("Int"), Lit("Int"))),),
        )
        self.checked.register_module(base)
        self.checked.check_workspace()
        self.checked.register_module(bad)
        self.checked.violating(TypeCheckError).check_workspace()  # [slug:type_link_impl.check.rollback_on_error]

    def test_check_rollback_on_coherence_error(self) -> None:
        base = ModuleDef(
            module_id="base",
            traits=(TraitDef("Show", "a", (), ()),),
        )
        orphan = ModuleDef(
            module_id="orphan",
            imports=("base",),
            impls=(TraitImpl("Show", TCon("Int")),),
        )
        self.checked.register_module(base)
        self.checked.check_workspace()
        self.checked.register_module(orphan)
        self.checked.violating(TraitCoherenceError).check_workspace()

    def test_batch_commit_ok(self) -> None:
        m1 = ModuleDef(module_id="m1", bindings=(BindingDef("x", Lit("Int")),))
        m2 = ModuleDef(module_id="m2", imports=("m1",), bindings=(BindingDef("y", Var("x")),))
        r1 = self.checked.apply_workspace_batch((m1, m2), ())
        assert r1.checked_modules == ("m1", "m2")
        m3 = ModuleDef(module_id="m3", imports=("m1",), bindings=(BindingDef("z", Var("x")),))
        r2 = self.checked.apply_workspace_batch((m3,), ("m2",))
        assert r2.checked_modules == ("m3",)
        assert r2.skipped_modules == ("m1",)
        assert set(self.checked.module_ids()) == {"m1", "m3"}

    def test_batch_staged_atomicity_type_error(self) -> None:
        base = ModuleDef(module_id="base", bindings=(BindingDef("ok", Lit("Int")),))
        self.checked.register_module(base)
        self.checked.check_workspace()
        bad = ModuleDef(module_id="bad", bindings=(BindingDef("err", Var("missing_var")),))
        self.checked.violating(TypeCheckError).apply_workspace_batch((bad,), ())  # [slug:type_link_impl.batch.staged_atomicity]

    def test_batch_staged_atomicity_coherence_error(self) -> None:
        base = ModuleDef(
            module_id="base",
            traits=(TraitDef("Show", "a", (), ()),),
            impls=(TraitImpl("Show", TCon("Int")),),
        )
        self.checked.register_module(base)
        self.checked.check_workspace()
        overlap = ModuleDef(
            module_id="overlap",
            imports=("base",),
            traits=(TraitDef("Show", "b", (), ()),),
        )
        self.checked.violating(TraitCoherenceError).apply_workspace_batch((overlap,), ())

    def test_batch_staged_atomicity_cycle_error(self) -> None:
        a = ModuleDef(module_id="a", imports=("b",))
        b = ModuleDef(module_id="b", imports=("a",))
        self.checked.violating(ModuleDependencyCycleError).apply_workspace_batch((a, b), ())

    def test_batch_staged_atomicity_missing_import(self) -> None:
        a = ModuleDef(module_id="a", imports=("ghost",))
        self.checked.violating(MissingImportError).apply_workspace_batch((a,), ())

    def test_batch_staged_atomicity_unknown_removal(self) -> None:
        self.checked.violating(UnknownModuleError).apply_workspace_batch((), ("ghost",))

    def test_batch_staged_atomicity_imported_removal(self) -> None:
        a = ModuleDef(module_id="a")
        b = ModuleDef(module_id="b", imports=("a",))
        self.checked.apply_workspace_batch((a, b), ())
        self.checked.violating(MissingImportError).apply_workspace_batch((), ("a",))

    def test_query_unknown_module_raises(self) -> None:
        self.checked.violating(UnknownModuleError).query_binding_type("missing", "x")

    def test_query_unchecked_module_raises(self) -> None:
        self.checked.register_module(ModuleDef(module_id="m", bindings=(BindingDef("x", Lit("Int")),)))
        self.checked.violating(TypeCheckError).query_binding_type("m", "x")

    def test_query_missing_binding_raises(self) -> None:
        self.checked.register_module(ModuleDef(module_id="m", bindings=(BindingDef("x", Lit("Int")),)))
        self.checked.check_workspace()
        self.checked.violating(TypeCheckError).query_binding_type("m", "missing")

    def test_resolve_trait_impl_unknown_module_raises(self) -> None:
        self.checked.violating(UnknownModuleError).resolve_trait_impl("missing", "Show", TCon("Int"))

    def test_resolve_trait_impl_no_match_raises(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Show", "a", (), ()),),
            impls=(TraitImpl("Show", TCon("Int")),),
        )
        self.checked.register_module(mod)
        self.checked.check_workspace()
        self.checked.violating(TraitCoherenceError).resolve_trait_impl("m", "Show", TCon("Bool"))

    def test_resolve_trait_impl_missing_trait_raises(self) -> None:
        mod = ModuleDef(module_id="m")
        self.checked.register_module(mod)
        self.checked.check_workspace()
        self.checked.violating(TraitCoherenceError).resolve_trait_impl("m", "MissingTrait", TCon("Int"))

    def test_resolve_trait_impl_ambiguous_raises(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Show", "a", (), ()),),
            impls=(TraitImpl("Show", TCon("Int")), TraitImpl("Show", TCon("Bool"))),
        )
        self.checked.register_module(mod)
        self.checked.check_workspace()
        self.checked.violating(TraitCoherenceError).resolve_trait_impl("m", "Show", TVar("x"))

    def test_resolve_trait_impl_duplicate_record_fields_raises(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Show", "a", (), ()),),
            impls=(TraitImpl("Show", TRecord((("x", TCon("Int")), ("y", TCon("Bool"))))),),
        )
        self.checked.register_module(mod)
        self.checked.check_workspace()
        self.checked.violating(TraitCoherenceError).resolve_trait_impl(
            "m",
            "Show",
            TRecord((("x", TCon("Int")), ("x", TCon("Bool")))),
        )

    def test_diamond_imports_and_higher_order_traits(self) -> None:
        root = ModuleDef(
            module_id="root",
            type_decls=("Box",),
            traits=(
                TraitDef(
                    "Combine",
                    "a",
                    (),
                    (
                        MethodSig(
                            "combine",
                            (TVar("a"), TVar("b"), TFun(TVar("b"), TRecord((("k", TVar("a")), ("v", TVar("b")))))),
                            TRecord((("k", TVar("a")), ("v", TVar("b")))),
                        ),
                    ),
                ),
                TraitDef("Tag", "a", (), ()),
            ),
            impls=(
                TraitImpl("Combine", TCon("Int")),
                TraitImpl("Tag", TFun(TVar("x"), TVar("y"))),
                TraitImpl("Tag", TRecord((("x", TVar("p")), ("y", TCon("Int"))))),
            ),
            bindings=(
                BindingDef("root_id", Lam("x", Var("x"))),
                BindingDef(
                    "same_tvar",
                    Lam(
                        "x",
                        App(
                            Lam(
                                "g",
                                Record((("a", App(Var("g"), Var("x"))), ("b", App(Var("g"), Var("x"))))),
                            ),
                            Lam("y", Var("y")),
                        ),
                    ),
                ),
            ),
        )
        left = ModuleDef(
            module_id="left",
            imports=("root",),
            type_decls=("LeftBox",),
            impls=(TraitImpl("Tag", TCon("LeftBox", (TVar("p"),))),),
            bindings=(
                BindingDef("from_root", App(Var("root_id"), Lit("String"))),
                BindingDef(
                    "combined",
                    TraitMethodCall(
                        "Combine",
                        "combine",
                        Lit("Int"),
                        (
                            Lit("Int"),
                            Lit("Bool"),
                            Lam("b", Record((("k", Lit("Int")), ("v", Var("b"))))),
                        ),
                    ),
                ),
                BindingDef(
                    "rec_unify_ok",
                    Lam(
                        "g",
                        Record(
                            (
                                ("a", App(Var("g"), Record((("x", Lit("Int")), ("y", Lit("Bool")))))),
                                ("b", App(Var("g"), Record((("y", Lit("Bool")), ("x", Lit("Int")))))),
                            )
                        ),
                    ),
                ),
            ),
        )
        right = ModuleDef(
            module_id="right",
            imports=("root",),
            traits=(TraitDef("RecTag", "a", (), ()),),
            impls=(TraitImpl("RecTag", TRecord((("p", TVar("u")), ("q", TFun(TVar("u"), TCon("Bool")))))),),
        )
        top = ModuleDef(
            module_id="top",
            imports=("left", "right"),
            bindings=(
                BindingDef("use_combined", Var("combined")),
                BindingDef("use_left", Var("from_root")),
            ),
        )
        report = self.checked.apply_workspace_batch((root, left, right, top), ())
        assert set(report.checked_modules) == {"root", "left", "right", "top"}
        comb_scheme = self.checked.query_binding_type("left", "combined")
        assert comb_scheme == Scheme((), TRecord((("k", TCon("Int")), ("v", TCon("Bool")))))
        top_comb = self.checked.query_binding_type("top", "use_combined")
        assert top_comb == Scheme((), TRecord((("k", TCon("Int")), ("v", TCon("Bool")))))
        fun_impl = self.checked.resolve_trait_impl("left", "Tag", TFun(TCon("Int"), TCon("Bool")))
        assert fun_impl == TraitImpl("Tag", TFun(TVar("x"), TVar("y")))
        rec_impl = self.checked.resolve_trait_impl(
            "top",
            "RecTag",
            TRecord((("q", TFun(TCon("Int"), TCon("Bool"))), ("p", TCon("Int")))),
        )
        assert rec_impl == TraitImpl("RecTag", TRecord((("p", TVar("u")), ("q", TFun(TVar("u"), TCon("Bool"))))))

    def test_resolve_trait_impl_transitive_trait_not_visible_raises(self) -> None:
        root = ModuleDef(
            module_id="root",
            traits=(TraitDef("Tag", "a", (), ()),),
            impls=(TraitImpl("Tag", TCon("Int")),),
        )
        mid = ModuleDef(module_id="mid", imports=("root",))
        top = ModuleDef(module_id="top", imports=("mid",))
        self.checked.apply_workspace_batch((root, mid, top), ())
        self.checked.violating(TraitCoherenceError).resolve_trait_impl("top", "Tag", TCon("Int"))

    def test_type_error_forward_occurs(self) -> None:
        mod = ModuleDef(module_id="m", bindings=(BindingDef("omega", Lam("x", App(Var("x"), Var("x")))),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_reverse_occurs(self) -> None:
        expr = Lam(
            "x",
            App(
                Lam("g", App(Var("g"), Record((("f", Var("x")),)))),
                Var("x"),
            ),
        )
        mod = ModuleDef(module_id="m", bindings=(BindingDef("rev_occ", expr),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_tcon_name_mismatch(self) -> None:
        expr = Lam(
            "g",
            Record((("a", App(Var("g"), Lit("Int"))), ("b", App(Var("g"), Lit("Bool"))))),
        )
        mod = ModuleDef(module_id="m", bindings=(BindingDef("bad", expr),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_tcon_arity_mismatch(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(
                TraitDef(
                    "MkBox",
                    "a",
                    (),
                    (
                        MethodSig("mk1", (), TCon("Box", (TCon("Int"),))),
                        MethodSig("mk2", (), TCon("Box", (TCon("Int"), TCon("Bool")))),
                    ),
                ),
            ),
            impls=(TraitImpl("MkBox", TCon("Int")),),
            bindings=(
                BindingDef(
                    "bad",
                    Lam(
                        "g",
                        Record(
                            (
                                ("a", App(Var("g"), TraitMethodCall("MkBox", "mk1", Lit("Int"), ()))),
                                ("b", App(Var("g"), TraitMethodCall("MkBox", "mk2", Lit("Int"), ()))),
                            )
                        ),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_tcon_arg_mismatch(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(
                TraitDef("MkBox", "a", (), (MethodSig("mk", (), TCon("Box", (TVar("a"),))),)),
            ),
            impls=(TraitImpl("MkBox", TCon("Int")), TraitImpl("MkBox", TCon("Bool"))),
            bindings=(
                BindingDef(
                    "bad",
                    Lam(
                        "g",
                        Record(
                            (
                                ("a", App(Var("g"), TraitMethodCall("MkBox", "mk", Lit("Int"), ()))),
                                ("b", App(Var("g"), TraitMethodCall("MkBox", "mk", Lit("Bool"), ()))),
                            )
                        ),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_tfun_param_mismatch(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(
                TraitDef("Sink", "a", (), (MethodSig("take", (TVar("a"),), TCon("Int")),)),
            ),
            impls=(TraitImpl("Sink", TCon("Int")), TraitImpl("Sink", TCon("Bool"))),
            bindings=(
                BindingDef("f_int", Lam("x", TraitMethodCall("Sink", "take", Lit("Int"), (Var("x"),)))),
                BindingDef("f_bool", Lam("y", TraitMethodCall("Sink", "take", Lit("Bool"), (Var("y"),)))),
                BindingDef(
                    "bad",
                    Lam(
                        "g",
                        Record((("a", App(Var("g"), Var("f_int"))), ("b", App(Var("g"), Var("f_bool"))))),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_trecord_keys_mismatch(self) -> None:
        expr = Lam(
            "g",
            Record(
                (
                    ("a", App(Var("g"), Record((("x", Lit("Int")),)))),
                    ("b", App(Var("g"), Record((("y", Lit("Int")),)))),
                )
            ),
        )
        mod = ModuleDef(module_id="m", bindings=(BindingDef("bad", expr),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_trecord_field_type_mismatch(self) -> None:
        expr = Lam(
            "g",
            Record(
                (
                    ("a", App(Var("g"), Record((("x", Lit("Int")),)))),
                    ("b", App(Var("g"), Record((("x", Lit("Bool")),)))),
                )
            ),
        )
        mod = ModuleDef(module_id="m", bindings=(BindingDef("bad", expr),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_duplicate_record_fields(self) -> None:
        mod = ModuleDef(
            module_id="m",
            bindings=(BindingDef("dup_rec", Record((("a", Lit("Int")), ("a", Lit("Bool"))))),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_non_record_field_access(self) -> None:
        mod = ModuleDef(
            module_id="m",
            bindings=(BindingDef("bad_acc", FieldAccess(Lit("Int"), "x")),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_missing_record_field(self) -> None:
        mod = ModuleDef(
            module_id="m",
            bindings=(BindingDef("miss_acc", FieldAccess(Record((("a", Lit("Int")),)), "missing")),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_duplicate_binding_in_module(self) -> None:
        mod = ModuleDef(
            module_id="m",
            bindings=(BindingDef("x", Lit("Int")), BindingDef("x", Lit("Bool"))),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_trait_method_unknown_trait(self) -> None:
        mod = ModuleDef(
            module_id="m",
            bindings=(BindingDef("bad", TraitMethodCall("NoTrait", "show", Lit("Int"), ())),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_trait_method_unknown_method(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Show", "a", (), (MethodSig("show", (), TCon("String")),)),),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("bad", TraitMethodCall("Show", "missing_m", Lit("Int"), ())),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_trait_method_arity_mismatch(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Show", "a", (), (MethodSig("show", (), TCon("String")),)),),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("bad", TraitMethodCall("Show", "show", Lit("Int"), (Lit("Int"),))),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_trait_method_unresolvable_receiver(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Show", "a", (), (MethodSig("show", (), TCon("String")),)),),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("bad", TraitMethodCall("Show", "show", Lit("Bool"), ())),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_type_error_trait_method_arg_mismatch(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
            impls=(TraitImpl("Eq", TCon("Int")),),
            bindings=(BindingDef("bad", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Bool"),))),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_coherence_error_duplicate_trait(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Dup", "a", (), ()), TraitDef("Dup", "b", (), ())),
        )
        self.checked.register_module(mod)
        self.checked.violating(TraitCoherenceError).check_workspace()

    def test_coherence_error_duplicate_method_in_trait(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(
                TraitDef(
                    "BadTrait",
                    "a",
                    (),
                    (MethodSig("m", (), TCon("Int")), MethodSig("m", (), TCon("Bool"))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TraitCoherenceError).check_workspace()

    def test_coherence_error_unknown_supertrait(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(TraitDef("Sub", "a", ("MissingSuper",), ()),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TraitCoherenceError).check_workspace()

    def test_coherence_error_supertrait_cycle(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(
                TraitDef("A", "a", ("B",), ()),
                TraitDef("B", "a", ("A",), ()),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TraitCoherenceError).check_workspace()

    def test_coherence_error_unknown_trait_in_impl(self) -> None:
        mod = ModuleDef(
            module_id="m",
            type_decls=("Box",),
            impls=(TraitImpl("UnknownTrait", TCon("Box", ())),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TraitCoherenceError).check_workspace()

    def test_coherence_error_overlapping_impls(self) -> None:
        mod = ModuleDef(
            module_id="m",
            type_decls=("Box",),
            traits=(TraitDef("Show", "a", (), ()),),
            impls=(
                TraitImpl("Show", TCon("Box", (TVar("x"),))),
                TraitImpl("Show", TCon("Box", (TCon("Int"),))),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TraitCoherenceError).check_workspace()

    def test_coherence_error_missing_supertrait_entailment(self) -> None:
        mod = ModuleDef(
            module_id="m",
            traits=(
                TraitDef("Show", "a", (), ()),
                TraitDef("Ord", "a", ("Show",), ()),
            ),
            impls=(
                TraitImpl("Show", TCon("Int")),
                TraitImpl("Ord", TCon("Bool")),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TraitCoherenceError).check_workspace()

    def test_coherence_error_orphan_tvar_head(self) -> None:
        base = ModuleDef(module_id="base", traits=(TraitDef("Show", "a", (), ()),))
        orphan = ModuleDef(
            module_id="orphan",
            imports=("base",),
            impls=(TraitImpl("Show", TVar("a")),),
        )
        self.checked.register_module(base)
        self.checked.register_module(orphan)
        self.checked.violating(TraitCoherenceError).check_workspace()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T04:49:34Z
# LAST_CHANGED: 2026-11-19T04:39:55Z
# CHANGES:
# - [2026-11-19T04:13:50Z] [kind:new] [Lines: 3-5, 8-157, 159-189, 195-276, 278-388] [Scope: TypeLinkerImplStateMachine,make_sut,TypeLinkerImplFuzzTest,TestTypeLinkerImplReal] Delta: Implement TypeLinkerImplStateMachine, make_sut, TypeLinkerImplFuzzTest, and TestTypeLinkerImplReal covering all TypeLinkerImpl invariants and error contracts. | Why: Initial Pretense implementation state machine and real-SUT test suite for TypeLinkerImpl.
# - [2026-11-19T04:18:47Z] [kind:fix] [Lines: 158, 190-194, 277] [Scope: TestTypeLinkerImplReal.test_inv_acyclic_dag_and_coherence,TestTypeLinkerImplReal.test_check_early_cutoff] Delta: Add canonical sorted TRecord field query check and alpha-renamed TraitImpl head early-cutoff test matching updated type_link_pretense contracts. | Why: Align real-SUT tests with canonical scheme normalization and snapshot digest updates in type_link_pretense.py.
# - [2026-11-19T04:34:14Z] [kind:fix] [Lines: 389-480, 506-510, 512, 516-522, 534-837, del@469] [Scope: TestTypeLinkerImplReal] Delta: Add TestTypeLinkerImplReal scenarios for occurs check, structural unification, record/field/trait method errors, trait coherence violations, diamond imports, and TFun/TRecord trait resolution. | Why: Resolve all 5 pretense_coverage feedback findings for unexercised precondition error and trait resolution branches.
# - [2026-11-19T04:39:55Z] [kind:fix] [Lines: 481-505, 511, 513-515, 523-533, del@469] [Scope: TestTypeLinkerImplReal] Delta: Move Combine/Tag references in diamond import test to direct importer left, pass combined binding through left to top, and add negative test for transitive trait non-visibility. | Why: Resolve pretense_qa feedback and align with direct-import trait visibility rule in type_link_pretense.py.
# PRETENSE_COVERAGE_AUDIT: 2026-11-19T04:49:34Z
# PRETENSE_QA_AUDIT: 2026-11-19T04:49:14Z
# PRE_REQ_AUDIT: 2026-11-19T04:48:47Z
# --- END AUTOFAB METADATA ---


# === File: type_link_pretense.py ===
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Collection, Mapping, Optional, Sequence
import unittest

from pretense import (
    StateMachine,
    require,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from type_link_gemini_flash_2.parts.type_link.lib.type_link import (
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
    TRecord,
    TVar,
    TraitCoherenceError,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TypeCheckError,
    TypeLinker,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)


# ------------------------------------------------------------------------------
# Pure Type-System & Graph Helpers (Shared / Public)
# ------------------------------------------------------------------------------


def has_import_cycle(imports_map: Mapping[str, Sequence[str]]) -> bool:
    """Return True if the directed import graph contains a cycle."""
    state: dict[str, int] = {}

    def visit(node: str) -> bool:
        mark = state.get(node, 0)
        if mark == 1:
            return True
        if mark == 2:
            return False
        state[node] = 1
        for dep in imports_map.get(node, ()):
            if dep in imports_map and visit(dep):
                return True
        state[node] = 2
        return False

    for mid in sorted(imports_map):
        if state.get(mid, 0) == 0 and visit(mid):
            return True
    return False


def topological_order(imports_map: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    """Return modules in dependency-first topological order."""
    visited: set[str] = set()
    order: list[str] = []

    def dfs(node: str) -> None:
        if node in visited:
            return
        visited.add(node)
        for dep in imports_map.get(node, ()):
            if dep in imports_map:
                dfs(dep)
        order.append(node)

    for mid in sorted(imports_map):
        dfs(mid)
    return tuple(order)


def is_topological_order(order: Sequence[str], modules: Mapping[str, ModuleDef]) -> bool:
    """Return True if every dependency in modules appears before its dependents in order."""
    pos = {mid: idx for idx, mid in enumerate(order)}
    for mid in order:
        mod = modules.get(mid)
        if mod is None:
            return False
        for imp in mod.imports:
            if imp in pos and pos[imp] >= pos[mid]:
                return False
    return True


def transitive_imports_closure(module_id: str, modules: Mapping[str, ModuleDef]) -> tuple[str, ...]:
    """Return module_id and all transitive imports in dependency-first topological order."""
    visited: set[str] = set()
    order: list[str] = []

    def dfs(mid: str) -> None:
        if mid in visited:
            return
        visited.add(mid)
        mod = modules.get(mid)
        if mod is None:
            return
        for imp in mod.imports:
            if imp in modules:
                dfs(imp)
        order.append(mid)

    dfs(module_id)
    return tuple(order)


def transitive_dependents(module_id: str, modules: Mapping[str, ModuleDef]) -> set[str]:
    """Return module_id and all modules that transitively import module_id."""
    rev: dict[str, list[str]] = {mid: [] for mid in modules}
    for mid in sorted(modules):
        for imp in modules[mid].imports:
            if imp in rev:
                rev[imp].append(mid)
    result: set[str] = set()
    stack = [module_id]
    while stack:
        cur = stack.pop()
        if cur in result:
            continue
        result.add(cur)
        for nxt in rev.get(cur, ()):
            if nxt not in result:
                stack.append(nxt)
    return result


def update_introduces_cycle(
    existing_ids: Collection[str],
    modules: Mapping[str, ModuleDef],
    replacement: ModuleDef,
) -> bool:
    """Return True if replacing replacement.module_id introduces a dependency cycle."""
    imports_map: dict[str, Sequence[str]] = {
        mid: modules[mid].imports for mid in sorted(existing_ids) if mid in modules
    }
    imports_map[replacement.module_id] = replacement.imports
    return has_import_cycle(imports_map)


def update_is_acyclic(
    existing_ids: Collection[str],
    modules: Mapping[str, ModuleDef],
    replacement: ModuleDef,
) -> bool:
    """Return True unless replacement is a known module with known imports that introduces a cycle."""
    if replacement.module_id not in existing_ids:
        return True
    if not all(imp in existing_ids for imp in replacement.imports):
        return True
    return not update_introduces_cycle(existing_ids, modules, replacement)


def free_tvars_in_type(term: TypeTerm) -> set[str]:
    """Collect all free type variable names in a TypeTerm."""
    result: set[str] = set()
    stack: list[TypeTerm] = [term]
    while stack:
        cur = stack.pop()
        match cur:
            case TVar(name=name):
                result.add(name)
            case TCon(args=args):
                for arg in args:
                    stack.append(arg)
            case TFun(param=p, ret=r):
                stack.append(r)
                stack.append(p)
            case TRecord(fields=fields):
                for _, fty in fields:
                    stack.append(fty)
            case _:
                pass
    return result


def apply_subst(subst: Mapping[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    """Apply a type substitution to a TypeTerm."""
    match term:
        case TVar(name=name):
            if name in subst:
                return apply_subst(subst, subst[name])
            return term
        case TCon(name=name, args=args):
            return TCon(name, tuple(apply_subst(subst, a) for a in args))
        case TFun(param=p, ret=r):
            return TFun(apply_subst(subst, p), apply_subst(subst, r))
        case TRecord(fields=fields):
            return TRecord(tuple((fn, apply_subst(subst, ft)) for fn, ft in fields))
        case _:
            return term


def apply_subst_scheme(subst: Mapping[str, TypeTerm], scheme: Scheme) -> Scheme:
    """Apply a substitution to a Scheme respecting its bound quantified variables."""
    filtered = {k: v for k, v in subst.items() if k not in scheme.quantified}
    if not filtered:
        return scheme
    return Scheme(scheme.quantified, apply_subst(filtered, scheme.body))


def free_tvars_in_env(env: Mapping[str, Scheme]) -> set[str]:
    """Collect all free type variables across all schemes in an environment."""
    out: set[str] = set()
    for name in sorted(env):
        sc = env[name]
        out.update(free_tvars_in_type(sc.body) - set(sc.quantified))
    return out


def unify_types(t1: TypeTerm, t2: TypeTerm, subst: Mapping[str, TypeTerm]) -> Optional[dict[str, TypeTerm]]:
    """Unify two TypeTerms under subst with occurs check, returning an updated substitution or None."""
    cur_subst = dict(subst)
    a = apply_subst(cur_subst, t1)
    b = apply_subst(cur_subst, t2)
    if a == b:
        return cur_subst
    match (a, b):
        case (TVar(name=n), _):
            if n in free_tvars_in_type(b):
                return None
            cur_subst[n] = b
            return cur_subst
        case (_, TVar(name=n)):
            if n in free_tvars_in_type(a):
                return None
            cur_subst[n] = a
            return cur_subst
        case (TCon(name=n1, args=a1), TCon(name=n2, args=a2)):
            if n1 != n2 or len(a1) != len(a2):
                return None
            for sub_a, sub_b in zip(a1, a2):
                nxt = unify_types(sub_a, sub_b, cur_subst)
                if nxt is None:
                    return None
                cur_subst = nxt
            return cur_subst
        case (TFun(param=p1, ret=r1), TFun(param=p2, ret=r2)):
            nxt = unify_types(p1, p2, cur_subst)
            if nxt is None:
                return None
            return unify_types(r1, r2, nxt)
        case (TRecord(fields=f1), TRecord(fields=f2)):
            d1 = dict(f1)
            d2 = dict(f2)
            if len(d1) != len(f1) or len(d2) != len(f2) or set(d1.keys()) != set(d2.keys()):
                return None
            for fname in sorted(d1):
                nxt = unify_types(d1[fname], d2[fname], cur_subst)
                if nxt is None:
                    return None
                cur_subst = nxt
            return cur_subst
        case _:
            return None


def match_pattern(pattern: TypeTerm, target: TypeTerm, subst: Mapping[str, TypeTerm]) -> Optional[dict[str, TypeTerm]]:
    """One-way match pattern against target (only pattern TVars bind)."""
    cur_subst = dict(subst)
    match (pattern, target):
        case (TVar(name=n), _):
            if n in cur_subst:
                return cur_subst if cur_subst[n] == target else None
            cur_subst[n] = target
            return cur_subst
        case (TCon(name=n1, args=a1), TCon(name=n2, args=a2)):
            if n1 != n2 or len(a1) != len(a2):
                return None
            for sub_a, sub_b in zip(a1, a2):
                nxt = match_pattern(sub_a, sub_b, cur_subst)
                if nxt is None:
                    return None
                cur_subst = nxt
            return cur_subst
        case (TFun(param=p1, ret=r1), TFun(param=p2, ret=r2)):
            nxt = match_pattern(p1, p2, cur_subst)
            if nxt is None:
                return None
            return match_pattern(r1, r2, nxt)
        case (TRecord(fields=f1), TRecord(fields=f2)):
            d1 = dict(f1)
            d2 = dict(f2)
            if len(d1) != len(f1) or len(d2) != len(f2) or set(d1.keys()) != set(d2.keys()):
                return None
            for fname in sorted(d1):
                nxt = match_pattern(d1[fname], d2[fname], cur_subst)
                if nxt is None:
                    return None
                cur_subst = nxt
            return cur_subst
        case _:
            return None


def freshen_type(term: TypeTerm, prefix: str, counter: list[int]) -> TypeTerm:
    """Alpha-rename all TVars in term to fresh unique names using prefix."""
    mapping: dict[str, str] = {}

    def walk(t: TypeTerm) -> TypeTerm:
        match t:
            case TVar(name=n):
                if n not in mapping:
                    mapping[n] = f"{prefix}{counter[0]}"
                    counter[0] += 1
                return TVar(mapping[n])
            case TCon(name=n, args=args):
                return TCon(n, tuple(walk(a) for a in args))
            case TFun(param=p, ret=r):
                return TFun(walk(p), walk(r))
            case TRecord(fields=fields):
                return TRecord(tuple((fn, walk(ft)) for fn, ft in fields))
            case _:
                return t

    return walk(term)


def rename_tvars(term: TypeTerm, mapping: Mapping[str, str]) -> TypeTerm:
    """Rename TVars in term according to mapping."""
    match term:
        case TVar(name=n):
            return TVar(mapping.get(n, n))
        case TCon(name=n, args=args):
            return TCon(n, tuple(rename_tvars(a, mapping) for a in args))
        case TFun(param=p, ret=r):
            return TFun(rename_tvars(p, mapping), rename_tvars(r, mapping))
        case TRecord(fields=fields):
            return TRecord(tuple((fn, rename_tvars(ft, mapping)) for fn, ft in fields))
        case _:
            return term


def collect_tvars_ordered(term: TypeTerm, seen: dict[str, str], prefix: str = "t") -> None:
    """Collect TVar names in left-to-right DFS encounter order."""
    match term:
        case TVar(name=n):
            if n not in seen:
                seen[n] = f"{prefix}{len(seen)}"
        case TCon(args=args):
            for a in args:
                collect_tvars_ordered(a, seen, prefix)
        case TFun(param=p, ret=r):
            collect_tvars_ordered(p, seen, prefix)
            collect_tvars_ordered(r, seen, prefix)
        case TRecord(fields=fields):
            for _, ft in fields:
                collect_tvars_ordered(ft, seen, prefix)
        case _:
            pass


def normalize_scheme(term: TypeTerm, bound_vars: Optional[set[str]] = None) -> Scheme:
    """Alpha-normalize a TypeTerm into a canonical Scheme with sorted TRecord fields and t0..tN names."""
    sorted_term = sort_record_fields(term)
    seen: dict[str, str] = {}
    collect_tvars_ordered(sorted_term, seen, "t")
    if bound_vars is None:
        mapping = seen
    else:
        filtered: dict[str, str] = {}
        for orig in seen:
            if orig in bound_vars:
                filtered[orig] = f"t{len(filtered)}"
        mapping = filtered
    return Scheme(tuple(mapping.values()), rename_tvars(sorted_term, mapping))


def sort_record_fields(term: TypeTerm) -> TypeTerm:
    """Canonicalize TRecord field ordering alphabetically for alpha-equivalence comparisons."""
    match term:
        case TVar():
            return term
        case TCon(name=n, args=args):
            return TCon(n, tuple(sort_record_fields(a) for a in args))
        case TFun(param=p, ret=r):
            return TFun(sort_record_fields(p), sort_record_fields(r))
        case TRecord(fields=fields):
            sorted_fields = tuple(
                (fn, sort_record_fields(ft)) for fn, ft in sorted(fields, key=lambda pair: pair[0])
            )
            return TRecord(sorted_fields)
        case _:
            return term


def is_canonical_alpha_normalized(scheme: Scheme) -> bool:
    """Check that scheme uses canonical t0..tN names in DFS order and sorted TRecord fields."""
    if len(set(scheme.quantified)) != len(scheme.quantified):
        return False
    if scheme.body != sort_record_fields(scheme.body):
        return False
    seen: dict[str, str] = {}
    collect_tvars_ordered(scheme.body, seen, "t")
    expected_names = tuple(seen.values())
    return tuple(seen.keys()) == tuple(scheme.quantified) and tuple(scheme.quantified) == expected_names


def schemes_alpha_equivalent(s1: Scheme, s2: Scheme) -> bool:
    """Return True if s1 and s2 represent the same principal type scheme up to alpha-renaming."""
    if len(s1.quantified) != len(s2.quantified):
        return False
    b1 = sort_record_fields(s1.body)
    b2 = sort_record_fields(s2.body)
    q1 = set(s1.quantified)
    q2 = set(s2.quantified)
    fwd: dict[str, str] = {}
    bwd: dict[str, str] = {}

    def eq_terms(t1: TypeTerm, t2: TypeTerm) -> bool:
        match (t1, t2):
            case (TVar(name=n1), TVar(name=n2)):
                if (n1 in q1) != (n2 in q2):
                    return False
                if n1 not in q1:
                    return n1 == n2
                if n1 in fwd:
                    return fwd[n1] == n2
                if n2 in bwd:
                    return False
                fwd[n1] = n2
                bwd[n2] = n1
                return True
            case (TCon(name=n1, args=a1), TCon(name=n2, args=a2)):
                return n1 == n2 and len(a1) == len(a2) and all(eq_terms(x, y) for x, y in zip(a1, a2))
            case (TFun(param=p1, ret=r1), TFun(param=p2, ret=r2)):
                return eq_terms(p1, p2) and eq_terms(r1, r2)
            case (TRecord(fields=f1), TRecord(fields=f2)):
                return len(f1) == len(f2) and all(
                    k1 == k2 and eq_terms(v1, v2) for (k1, v1), (k2, v2) in zip(f1, f2)
                )
            case _:
                return False

    return eq_terms(b1, b2)


def resolve_matching_trait_impls(
    modules: Mapping[str, ModuleDef],
    module_id: str,
    trait_name: str,
    target_type: TypeTerm,
) -> Optional[tuple[TraitImpl, ...]]:
    """Return matching visible TraitImpls for trait_name and target_type, or None if trait is not visible."""
    mod = modules.get(module_id)
    if mod is None:
        return None
    visible_traits: set[str] = set()
    for mid in [module_id, *mod.imports]:
        if mid in modules:
            for tr in modules[mid].traits:
                visible_traits.add(tr.name)
    if trait_name not in visible_traits:
        return None
    closure = transitive_imports_closure(module_id, modules)
    visible_impls: list[TraitImpl] = []
    for mid in closure:
        for im in modules[mid].impls:
            if im.trait_name == trait_name:
                visible_impls.append(im)
    counter = [0]
    matches: list[TraitImpl] = []
    for im in visible_impls:
        freshened_head = freshen_type(im.head, "__impl_", counter)
        if unify_types(freshened_head, target_type, {}) is not None:
            matches.append(im)
    return tuple(matches)


def check_module_coherence(module_id: str, modules: Mapping[str, ModuleDef]) -> bool:
    """Return True if module_id satisfies all trait definition, orphan, supertrait, and overlap rules."""
    closure = transitive_imports_closure(module_id, modules)
    visible_traits: dict[str, TraitDef] = {}
    for mid in closure:
        mod = modules[mid]
        for tr in mod.traits:
            if tr.name in visible_traits:
                return False
            method_names = [ms.name for ms in tr.methods]
            if len(set(method_names)) != len(method_names):
                return False
            visible_traits[tr.name] = tr

    # Check supertraits exist and have no cycles
    supertrait_graph: dict[str, Sequence[str]] = {}
    for tname in sorted(visible_traits):
        tr = visible_traits[tname]
        for sup in tr.supertraits:
            if sup not in visible_traits:
                return False
        supertrait_graph[tname] = tr.supertraits
    if has_import_cycle(supertrait_graph):
        return False

    # Check orphan rule for impls declared in module_id (and across closure)
    for mid in closure:
        mod = modules[mid]
        local_traits = {tr.name for tr in mod.traits}
        local_types = set(mod.type_decls)
        for im in mod.impls:
            if im.trait_name not in visible_traits:
                return False
            is_local_trait = im.trait_name in local_traits
            is_local_type = False
            match im.head:
                case TCon(name=tcon_name):
                    is_local_type = tcon_name in local_types
                case _:
                    is_local_type = False
            if not (is_local_trait or is_local_type):
                return False

    # Check overlap across all visible impls in closure
    impls_by_trait: dict[str, list[TraitImpl]] = {}
    for mid in closure:
        for im in modules[mid].impls:
            impls_by_trait.setdefault(im.trait_name, []).append(im)

    counter = [0]
    for tname in sorted(impls_by_trait):
        impl_list = impls_by_trait[tname]
        for i in range(len(impl_list)):
            for j in range(i + 1, len(impl_list)):
                h1 = freshen_type(impl_list[i].head, "__o1_", counter)
                h2 = freshen_type(impl_list[j].head, "__o2_", counter)
                if unify_types(h1, h2, {}) is not None:
                    return False

    # Check supertrait entailment across all visible impls in closure via freshened head unification
    for tname in sorted(impls_by_trait):
        tr = visible_traits[tname]
        for im in impls_by_trait[tname]:
            for sup_name in tr.supertraits:
                sup_impls = impls_by_trait.get(sup_name, ())
                h_impl = freshen_type(im.head, "__sub_", counter)
                if not any(
                    unify_types(freshen_type(sup_im.head, "__sup_", counter), h_impl, {}) is not None
                    for sup_im in sup_impls
                ):
                    return False

    return True


def check_workspace_coherence(modules: Mapping[str, ModuleDef]) -> bool:
    """Return True if every module in the workspace passes trait coherence checks."""
    imports_map = {mid: modules[mid].imports for mid in sorted(modules)}
    for mid in sorted(modules):
        for imp in modules[mid].imports:
            if imp not in modules:
                return True
    if has_import_cycle(imports_map):
        return True
    for mid in topological_order(imports_map):
        if not check_module_coherence(mid, modules):
            return False
    return True


def infer_expr_type(
    expr: Expr,
    env: Mapping[str, Scheme],
    subst: Mapping[str, TypeTerm],
    visible_traits: Mapping[str, TraitDef],
    visible_impls: Mapping[str, Sequence[TraitImpl]],
    counter: list[int],
) -> Optional[tuple[TypeTerm, dict[str, TypeTerm]]]:
    """Run Algorithm W Hindley-Milner inference on expr, returning (type, new_subst) or None on error."""
    cur_subst = dict(subst)

    def fresh_var() -> TVar:
        v = TVar(f"__w{counter[0]}")
        counter[0] += 1
        return v

    def instantiate(scheme: Scheme) -> TypeTerm:
        if not scheme.quantified:
            return scheme.body
        renaming = {q: fresh_var().name for q in scheme.quantified}
        return rename_tvars(scheme.body, renaming)

    match expr:
        case Lit(kind=kind):
            return (TCon(kind, ()), cur_subst)
        case Var(name=name):
            sc = env.get(name)
            if sc is None:
                return None
            return (instantiate(sc), cur_subst)
        case Lam(param=param, body=body):
            tv = fresh_var()
            new_env = dict(env)
            new_env[param] = Scheme((), tv)
            res = infer_expr_type(body, new_env, cur_subst, visible_traits, visible_impls, counter)
            if res is None:
                return None
            body_ty, next_subst = res
            return (TFun(apply_subst(next_subst, tv), body_ty), next_subst)
        case App(func=func, arg=arg):
            res_f = infer_expr_type(func, env, cur_subst, visible_traits, visible_impls, counter)
            if res_f is None:
                return None
            func_ty, s1 = res_f
            res_a = infer_expr_type(arg, env, s1, visible_traits, visible_impls, counter)
            if res_a is None:
                return None
            arg_ty, s2 = res_a
            ret_tv = fresh_var()
            s3 = unify_types(apply_subst(s2, func_ty), TFun(arg_ty, ret_tv), s2)
            if s3 is None:
                return None
            return (apply_subst(s3, ret_tv), s3)
        case Let(name=name, value=value, body=body):
            res_v = infer_expr_type(value, env, cur_subst, visible_traits, visible_impls, counter)
            if res_v is None:
                return None
            val_ty, s1 = res_v
            sub_env = {k: apply_subst_scheme(s1, v) for k, v in env.items()}
            env_free = free_tvars_in_env(sub_env)
            val_ty_applied = apply_subst(s1, val_ty)
            gen_vars = free_tvars_in_type(val_ty_applied) - env_free
            scheme = normalize_scheme(val_ty_applied, gen_vars)
            body_env = dict(sub_env)
            body_env[name] = scheme
            return infer_expr_type(body, body_env, s1, visible_traits, visible_impls, counter)
        case Record(fields=fields):
            seen_names: set[str] = set()
            inferred_fields: list[tuple[str, TypeTerm]] = []
            s_cur = cur_subst
            for fname, fexpr in fields:
                if fname in seen_names:
                    return None
                seen_names.add(fname)
                res_field = infer_expr_type(fexpr, env, s_cur, visible_traits, visible_impls, counter)
                if res_field is None:
                    return None
                fty, s_cur = res_field
                inferred_fields.append((fname, fty))
            return (
                TRecord(tuple((fn, apply_subst(s_cur, ft)) for fn, ft in inferred_fields)),
                s_cur,
            )
        case FieldAccess(target=target, field_name=field_name):
            res_t = infer_expr_type(target, env, cur_subst, visible_traits, visible_impls, counter)
            if res_t is None:
                return None
            target_ty, s1 = res_t
            resolved_target = apply_subst(s1, target_ty)
            match resolved_target:
                case TRecord(fields=fields):
                    for fn, ft in fields:
                        if fn == field_name:
                            return (ft, s1)
                    return None
                case _:
                    return None
        case TraitMethodCall(trait_name=trait_name, method_name=method_name, receiver=receiver, args=args):
            tr = visible_traits.get(trait_name)
            if tr is None:
                return None
            msig: Optional[MethodSig] = None
            for m in tr.methods:
                if m.name == method_name:
                    msig = m
                    break
            if msig is None or len(args) != len(msig.params):
                return None
            res_r = infer_expr_type(receiver, env, cur_subst, visible_traits, visible_impls, counter)
            if res_r is None:
                return None
            recv_ty, s_cur = res_r
            arg_tys: list[TypeTerm] = []
            for aexpr in args:
                res_a = infer_expr_type(aexpr, env, s_cur, visible_traits, visible_impls, counter)
                if res_a is None:
                    return None
                aty, s_cur = res_a
                arg_tys.append(aty)
            recv_resolved = apply_subst(s_cur, recv_ty)
            # Match trait implementation
            candidates = visible_impls.get(trait_name, ())
            matched_subst: Optional[dict[str, TypeTerm]] = None
            match_count = 0
            f_counter = [counter[0]]
            for im in candidates:
                f_head = freshen_type(im.head, "__m_", f_counter)
                s_try = unify_types(f_head, recv_resolved, s_cur)
                if s_try is not None:
                    matched_subst = s_try
                    match_count += 1
            counter[0] = f_counter[0]
            if match_count != 1 or matched_subst is None:
                return None
            s_cur = matched_subst
            final_recv = apply_subst(s_cur, recv_resolved)
            # Instantiate method signature substituting trait.type_param -> final_recv
            sig_renaming: dict[str, TypeTerm] = {tr.type_param: final_recv}
            all_sig_vars: set[str] = set()
            for pt in msig.params:
                all_sig_vars.update(free_tvars_in_type(pt))
            all_sig_vars.update(free_tvars_in_type(msig.ret))
            for sv in sorted(all_sig_vars):
                if sv != tr.type_param:
                    sig_renaming[sv] = fresh_var()
            for param_ty, actual_ty in zip(msig.params, arg_tys):
                expected_param = apply_subst(sig_renaming, param_ty)
                s_u = unify_types(apply_subst(s_cur, actual_ty), apply_subst(s_cur, expected_param), s_cur)
                if s_u is None:
                    return None
                s_cur = s_u
            ret_ty = apply_subst(s_cur, apply_subst(sig_renaming, msig.ret))
            return (ret_ty, s_cur)
        case _:
            return None


def infer_module_bindings(
    module_id: str,
    modules: Mapping[str, ModuleDef],
    prior_binding_schemes: Mapping[str, Mapping[str, Scheme]],
) -> Optional[dict[str, Scheme]]:
    """Infer alpha-normalized principal Schemes for all bindings in module_id."""
    mod = modules[module_id]
    visible_traits: dict[str, TraitDef] = {}
    for mid in [module_id, *mod.imports]:
        if mid in modules:
            for tr in modules[mid].traits:
                visible_traits[tr.name] = tr
    closure = transitive_imports_closure(module_id, modules)
    visible_impls: dict[str, list[TraitImpl]] = {}
    for mid in closure:
        cmod = modules[mid]
        for im in cmod.impls:
            visible_impls.setdefault(im.trait_name, []).append(im)

    env: dict[str, Scheme] = {}
    for imp in mod.imports:
        imp_schemes = prior_binding_schemes.get(imp, {})
        for bname in sorted(imp_schemes):
            env[bname] = imp_schemes[bname]

    out_schemes: dict[str, Scheme] = {}
    counter = [0]
    for bdef in mod.bindings:
        if bdef.name in out_schemes:
            return None
        res = infer_expr_type(bdef.expr, env, {}, visible_traits, visible_impls, counter)
        if res is None:
            return None
        inferred_ty, subst = res
        final_ty = apply_subst(subst, inferred_ty)
        scheme = normalize_scheme(final_ty)
        out_schemes[bdef.name] = scheme
        env[bdef.name] = scheme
    return out_schemes


def infer_workspace_bindings(modules: Mapping[str, ModuleDef]) -> Optional[dict[str, dict[str, Scheme]]]:
    """Infer all binding schemes across an acyclic coherent workspace, or return None on type error."""
    for mid in sorted(modules):
        for imp in modules[mid].imports:
            if imp not in modules:
                return {}
    imports_map = {mid: modules[mid].imports for mid in sorted(modules)}
    if has_import_cycle(imports_map):
        return {}
    if not check_workspace_coherence(modules):
        return {}
    all_schemes: dict[str, dict[str, Scheme]] = {}
    for mid in topological_order(imports_map):
        mod_schemes = infer_module_bindings(mid, modules, all_schemes)
        if mod_schemes is None:
            return None
        all_schemes[mid] = mod_schemes
    return all_schemes


def check_workspace_types(modules: Mapping[str, ModuleDef]) -> bool:
    """Return True if all modules type-check cleanly."""
    return infer_workspace_bindings(modules) is not None


def normalize_trait_def(tr: TraitDef) -> tuple[Any, ...]:
    """Canonicalize a TraitDef with sorted supertraits, sorted methods, and normalized signatures."""
    norm_methods: list[tuple[Any, ...]] = []
    for ms in sorted(tr.methods, key=lambda m: m.name):
        # Canonicalize method signature types preserving trait type_param identity
        seen: dict[str, str] = {tr.type_param: "self"}
        sorted_params = tuple(sort_record_fields(p) for p in ms.params)
        sorted_ret = sort_record_fields(ms.ret)
        for sp in sorted_params:
            collect_tvars_ordered(sp, seen, "t")
        collect_tvars_ordered(sorted_ret, seen, "t")
        norm_methods.append(
            (
                ms.name,
                tuple(rename_tvars(sp, seen) for sp in sorted_params),
                rename_tvars(sorted_ret, seen),
            )
        )
    return (
        tr.name,
        tuple(sorted(set(tr.supertraits))),
        tuple(norm_methods),
    )


def module_exported_snapshot(
    mod: ModuleDef,
    binding_schemes: Mapping[str, Scheme],
) -> tuple[Any, ...]:
    """Build sorted, canonicalized exported signature digest for early-cutoff memoization."""
    norm_traits = tuple(
        normalize_trait_def(tr) for tr in sorted(mod.traits, key=lambda t: t.name)
    )
    norm_impls = tuple(
        sorted(
            ((im.trait_name, normalize_scheme(im.head)) for im in mod.impls),
            key=lambda pair: (pair[0], repr(pair[1])),
        )
    )
    norm_bindings = tuple(
        sorted(
            ((b.name, normalize_scheme(binding_schemes[b.name].body, set(binding_schemes[b.name].quantified))) for b in mod.bindings),
            key=lambda pair: pair[0],
        )
    )
    return (
        tuple(sorted(set(mod.imports))),
        tuple(sorted(set(mod.type_decls))),
        norm_traits,
        norm_impls,
        norm_bindings,
    )


def batch_expected_skippable_modules(
    before_modules: Mapping[str, ModuleDef],
    before_checked: Mapping[str, bool],
    expected_modules: Mapping[str, ModuleDef],
    upserts: Sequence[ModuleDef],
) -> set[str]:
    """Return modules that must appear in skipped_modules via clean state or early-cutoff memoization."""
    upserted_ids = {u.module_id for u in upserts}
    checked_before_mods = {
        mid: before_modules[mid]
        for mid in sorted(before_modules)
        if before_checked.get(mid, False)
    }
    valid_checked_mods: dict[str, ModuleDef] = {}
    for mid in sorted(checked_before_mods):
        closure = transitive_imports_closure(mid, before_modules)
        if all(cmid in checked_before_mods for cmid in closure):
            valid_checked_mods[mid] = checked_before_mods[mid]
    before_schemes = infer_workspace_bindings(valid_checked_mods)
    after_schemes = infer_workspace_bindings(expected_modules)
    if before_schemes is None or after_schemes is None:
        return set()
    before_snaps = {
        mid: module_exported_snapshot(valid_checked_mods[mid], before_schemes[mid])
        for mid in valid_checked_mods
        if mid in before_schemes
    }
    after_snaps = {
        mid: module_exported_snapshot(expected_modules[mid], after_schemes[mid])
        for mid in expected_modules
        if mid in after_schemes
    }
    skippable: set[str] = set()
    for mid in sorted(expected_modules):
        if mid in upserted_ids or not before_checked.get(mid, False):
            continue
        if mid not in before_snaps:
            continue
        closure = transitive_imports_closure(mid, expected_modules)
        if all(
            cmid in before_snaps and cmid in after_snaps and before_snaps[cmid] == after_snaps[cmid]
            for cmid in closure
        ):
            skippable.add(mid)
    return skippable


def apply_batch_preview(
    modules: Mapping[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> dict[str, ModuleDef]:
    """Compute the resulting module dictionary after applying removals and upserts."""
    out = dict(modules)
    for rem in removals:
        out.pop(rem, None)
    for mod in upserts:
        out[mod.module_id] = mod
    return out


def batch_removals_not_imported(
    modules: Mapping[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> bool:
    """Return True if no surviving module imports a removed module."""
    removed_set = set(removals)
    upserted_ids = {u.module_id for u in upserts}
    effective_removed = removed_set - upserted_ids
    surviving = apply_batch_preview(modules, upserts, removals)
    for mid in sorted(surviving):
        for imp in surviving[mid].imports:
            if imp in effective_removed:
                return False
    return True


def batch_missing_imports_ok(
    modules: Mapping[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> bool:
    """Return True if every resulting module's imports are present in the resulting workspace."""
    resulting = apply_batch_preview(modules, upserts, removals)
    for mid in sorted(resulting):
        for imp in resulting[mid].imports:
            if imp not in resulting:
                return False
    return True


def batch_cycle_free(
    modules: Mapping[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> bool:
    """Return True if the resulting batch import graph is acyclic."""
    resulting = apply_batch_preview(modules, upserts, removals)
    imports_map = {mid: resulting[mid].imports for mid in sorted(resulting)}
    return not has_import_cycle(imports_map)


def batch_coherence_ok(
    modules: Mapping[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> bool:
    """Return True if the resulting batch satisfies trait coherence (vacuously True if graph is invalid)."""
    if not batch_missing_imports_ok(modules, upserts, removals):
        return True
    if not batch_cycle_free(modules, upserts, removals):
        return True
    return check_workspace_coherence(apply_batch_preview(modules, upserts, removals))


def batch_types_ok(
    modules: Mapping[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> bool:
    """Return True if the resulting batch type-checks cleanly (vacuously True if graph/coherence invalid)."""
    if not batch_missing_imports_ok(modules, upserts, removals):
        return True
    if not batch_cycle_free(modules, upserts, removals):
        return True
    resulting = apply_batch_preview(modules, upserts, removals)
    if not check_workspace_coherence(resulting):
        return True
    return check_workspace_types(resulting)


def query_expected_scheme(
    modules: Mapping[str, ModuleDef],
    module_id: str,
    binding_name: str,
) -> Optional[Scheme]:
    """Compute the expected principal Scheme for binding_name in module_id."""
    if module_id not in modules:
        return None
    closure = transitive_imports_closure(module_id, modules)
    sub_modules = {mid: modules[mid] for mid in closure}
    inferred = infer_workspace_bindings(sub_modules)
    if inferred is None:
        return None
    return inferred.get(module_id, {}).get(binding_name)


# ------------------------------------------------------------------------------
# Candidate Generators for Hypothesis Fuzzing
# ------------------------------------------------------------------------------


def candidate_new_modules(modules: Mapping[str, ModuleDef]) -> tuple[ModuleDef, ...]:
    """Generate valid candidate ModuleDef instances for register_module fuzzing."""
    existing = sorted(modules)
    idx = 0
    while f"mod_{idx}" in modules:
        idx += 1
    fresh_id = f"mod_{idx}"
    candidates: list[ModuleDef] = [
        ModuleDef(
            module_id=fresh_id,
            type_decls=(f"T_{idx}",),
            bindings=(
                BindingDef(f"fn_{idx}", Lam("x", Var("x"))),
                BindingDef(f"num_{idx}", Lit("Int")),
            ),
        ),
        ModuleDef(
            module_id=f"{fresh_id}_rec",
            traits=(
                TraitDef(
                    f"Tag_{idx}",
                    "a",
                    (),
                    (MethodSig("tag", (), TCon("String")),),
                ),
            ),
            impls=(TraitImpl(f"Tag_{idx}", TCon("Int")),),
            bindings=(
                BindingDef(
                    f"rec_{idx}",
                    Record((("val", Lit("Int")), ("label", TraitMethodCall(f"Tag_{idx}", "tag", Lit("Int"), ())))),
                ),
            ),
        ),
    ]
    if existing:
        first_imp = existing[0]
        candidates.append(
            ModuleDef(
                module_id=f"{fresh_id}_dep",
                imports=(first_imp,),
                bindings=(BindingDef(f"const_{idx}", Let("k", Lam("z", Lit("Bool")), App(Var("k"), Lit("Int")))),),
            )
        )
    return tuple(candidates)


def candidate_update_modules(modules: Mapping[str, ModuleDef]) -> tuple[ModuleDef, ...]:
    """Generate valid replacement ModuleDef instances that preserve acyclicity."""
    if not modules:
        return (ModuleDef(module_id="__none__"),)
    out: list[ModuleDef] = []
    for mid in sorted(modules):
        orig = modules[mid]
        out.append(
            ModuleDef(
                module_id=mid,
                imports=orig.imports,
                type_decls=orig.type_decls,
                traits=orig.traits,
                impls=orig.impls,
                bindings=tuple(
                    BindingDef(b.name, Let("_cut", Lit("Int"), b.expr)) for b in orig.bindings
                ),
            )
        )
    return tuple(out)


def candidate_leaf_module_ids(modules: Mapping[str, ModuleDef]) -> tuple[str, ...]:
    """Return sorted module IDs that are not imported by any other module."""
    imported: set[str] = set()
    for mid in sorted(modules):
        for imp in modules[mid].imports:
            imported.add(imp)
    leaves = tuple(mid for mid in sorted(modules) if mid not in imported)
    return leaves if leaves else ("__none__",)


def candidate_batch_upserts(modules: Mapping[str, ModuleDef]) -> tuple[tuple[ModuleDef, ...], ...]:
    """Generate valid upsert sequences for apply_workspace_batch fuzzing."""
    new_mods = candidate_new_modules(modules)
    batches: list[tuple[ModuleDef, ...]] = [(new_mods[0],)]
    if modules:
        upd_mods = candidate_update_modules(modules)
        batches.append((upd_mods[0],))
        batches.append((upd_mods[0], new_mods[0]))
    return tuple(batches)


def candidate_batch_removals(
    modules: Mapping[str, ModuleDef],
    upserts: Sequence[ModuleDef],
) -> tuple[tuple[str, ...], ...]:
    """Generate valid removal tuples disjoint from upserts and their imports."""
    upserted_ids = {u.module_id for u in upserts}
    upserted_imports: set[str] = set()
    for u in upserts:
        for imp in u.imports:
            upserted_imports.add(imp)
    imported: set[str] = set()
    for mid in sorted(modules):
        for imp in modules[mid].imports:
            imported.add(imp)
    leaves = [
        mid
        for mid in sorted(modules)
        if mid not in imported and mid not in upserted_ids and mid not in upserted_imports
    ]
    if leaves:
        return ((), (leaves[-1],))
    return ((),)


def concretize_type_term(term: TypeTerm) -> TypeTerm:
    """Replace all TVars in term with concrete TCon('Int') for candidate target_type generation."""
    match term:
        case TVar():
            return TCon("Int")
        case TCon(name=n, args=args):
            return TCon(n, tuple(concretize_type_term(a) for a in args))
        case TFun(param=p, ret=r):
            return TFun(concretize_type_term(p), concretize_type_term(r))
        case TRecord(fields=fields):
            return TRecord(tuple((fn, concretize_type_term(ft)) for fn, ft in fields))
        case _:
            return term


def has_resolvable_trait_impl(modules: Mapping[str, ModuleDef]) -> bool:
    """Return True if at least one registered module can uniquely resolve some trait impl."""
    res = candidate_resolve_module_ids(modules)
    return len(res) > 0 and res[0] != "__none__"


def candidate_resolve_module_ids(modules: Mapping[str, ModuleDef]) -> tuple[str, ...]:
    """Return module IDs that have at least one uniquely resolvable trait impl in closure."""
    valid_mids: list[str] = []
    for mid in sorted(modules):
        closure = transitive_imports_closure(mid, modules)
        trait_names: set[str] = set()
        for cmid in closure:
            for tr in modules[cmid].traits:
                trait_names.add(tr.name)
        found = False
        for tname in sorted(trait_names):
            for cmid in closure:
                for im in modules[cmid].impls:
                    if im.trait_name == tname:
                        target_cand = concretize_type_term(im.head)
                        matches = resolve_matching_trait_impls(modules, mid, tname, target_cand)
                        if matches is not None and len(matches) == 1:
                            found = True
                            break
                if found:
                    break
            if found:
                break
        if found:
            valid_mids.append(mid)
    return tuple(valid_mids) if valid_mids else ("__none__",)


def candidate_traits_for_module(modules: Mapping[str, ModuleDef], module_id: str) -> tuple[str, ...]:
    """Return trait names in module_id's closure that have at least one uniquely resolvable impl."""
    if module_id not in modules:
        return ("__none__",)
    closure = transitive_imports_closure(module_id, modules)
    trait_names: set[str] = set()
    for cmid in closure:
        for tr in modules[cmid].traits:
            trait_names.add(tr.name)
    valid_traits: list[str] = []
    for tname in sorted(trait_names):
        for cmid in closure:
            for im in modules[cmid].impls:
                if im.trait_name == tname:
                    target_cand = concretize_type_term(im.head)
                    matches = resolve_matching_trait_impls(modules, module_id, tname, target_cand)
                    if matches is not None and len(matches) == 1:
                        valid_traits.append(tname)
                        break
            if tname in valid_traits:
                break
    return tuple(valid_traits) if valid_traits else ("__none__",)


def candidate_target_types_for_trait(
    modules: Mapping[str, ModuleDef],
    module_id: str,
    trait_name: str,
) -> tuple[TypeTerm, ...]:
    """Return concrete target_types that uniquely resolve trait_name in module_id."""
    if module_id not in modules:
        return (TCon("Int"),)
    closure = transitive_imports_closure(module_id, modules)
    terms: list[TypeTerm] = []
    for cmid in closure:
        for im in modules[cmid].impls:
            if im.trait_name == trait_name:
                target_cand = concretize_type_term(im.head)
                matches = resolve_matching_trait_impls(modules, module_id, trait_name, target_cand)
                if matches is not None and len(matches) == 1 and target_cand not in terms:
                    terms.append(target_cand)
    return tuple(terms) if terms else (TCon("Int"),)


def candidate_query_module_ids(
    modules: Mapping[str, ModuleDef],
    checked_map: Mapping[str, bool],
) -> tuple[str, ...]:
    """Return checked module IDs that contain at least one binding."""
    valid_ids = tuple(
        mid
        for mid in sorted(modules)
        if checked_map.get(mid, False) and len(modules[mid].bindings) > 0
    )
    return valid_ids if valid_ids else ("__none__",)


def candidate_binding_names(
    modules: Mapping[str, ModuleDef],
    module_id: str,
) -> tuple[str, ...]:
    """Return binding names declared in module_id."""
    mod = modules.get(module_id)
    if mod is None or not mod.bindings:
        return ("__none__",)
    return tuple(b.name for b in mod.bindings)


def candidate_trait_names(modules: Mapping[str, ModuleDef]) -> tuple[str, ...]:
    """Return sorted visible trait names across registered modules."""
    names: set[str] = set()
    for mid in sorted(modules):
        for tr in modules[mid].traits:
            names.add(tr.name)
    return tuple(sorted(names)) if names else ("__none__",)


def candidate_target_types(modules: Mapping[str, ModuleDef]) -> tuple[TypeTerm, ...]:
    """Return candidate concrete TypeTerms from registered trait impl heads."""
    terms: list[TypeTerm] = [TCon("Int")]
    for mid in sorted(modules):
        for im in modules[mid].impls:
            if not free_tvars_in_type(im.head) and im.head not in terms:
                terms.append(im.head)
    return tuple(terms)


# ------------------------------------------------------------------------------
# Stateless Interface State Machine
# ------------------------------------------------------------------------------


class TypeLinkerStateMachine(StateMachine[Any]):
    """Stateless behavioral specification for TypeLinker."""

    def _snapshot_modules(self) -> dict[str, ModuleDef]:
        return {mid: self.inner_get_module(mid) for mid in sorted(self.inner_module_ids())}

    def _snapshot_checked(self) -> dict[str, bool]:
        return {mid: self.inner_is_module_checked(mid) for mid in sorted(self.inner_module_ids())}

    def _snapshot_counts(self) -> dict[str, int]:
        return {mid: self.inner_recheck_count(mid) for mid in sorted(self.inner_module_ids())}

    @transition(TypeLinker.register_module)
    def register_module(self, module: ModuleDef) -> None:
        valid(module, lambda: candidate_new_modules(self._snapshot_modules()))
        require_arg(module.module_id not in self.inner_module_ids(), error=DuplicateModuleError)  # [slug:type_link.register.duplicate]
        require_arg(module.module_id not in module.imports, error=ModuleDependencyCycleError)  # [slug:type_link.register.self_cycle]
        require_arg(all(imp in self.inner_module_ids() for imp in module.imports if imp != module.module_id), error=MissingImportError)  # [slug:type_link.register.missing_import]

        before_ids = set(self.inner_module_ids())
        before_modules = self._snapshot_modules()
        before_checked = self._snapshot_checked()
        before_counts = self._snapshot_counts()

        self.inner_register_module(module)

        after_ids = set(self.inner_module_ids())
        registered_mod = self.inner_get_module(module.module_id)
        registered_checked = self.inner_is_module_checked(module.module_id)
        registered_count = self.inner_recheck_count(module.module_id)
        after_modules = {mid: self.inner_get_module(mid) for mid in sorted(before_ids)}
        after_checked = {mid: self.inner_is_module_checked(mid) for mid in sorted(before_ids)}
        after_counts = {mid: self.inner_recheck_count(mid) for mid in sorted(before_ids)}

        assert after_ids == before_ids | {module.module_id}  # [slug:type_link.register.ok]
        assert registered_mod == module  # [slug:type_link.register.ok]
        assert not registered_checked  # [slug:type_link.register.ok]
        assert registered_count == 0  # [slug:type_link.register.ok]
        assert after_modules == before_modules  # [slug:type_link.register.ok]
        assert after_checked == before_checked  # [slug:type_link.register.ok]
        assert after_counts == before_counts  # [slug:type_link.register.ok]

    @transition(TypeLinker.update_module)
    def update_module(self, module: ModuleDef) -> None:
        require(len(self.inner_module_ids()) > 0)
        valid(module, lambda: candidate_update_modules(self._snapshot_modules()))
        require_arg(module.module_id in self.inner_module_ids(), error=UnknownModuleError)  # [slug:type_link.update.unknown]
        require_arg(all(imp in self.inner_module_ids() for imp in module.imports), error=MissingImportError)  # [slug:type_link.update.missing_import]
        require_arg(update_is_acyclic(self.inner_module_ids(), self._snapshot_modules(), module), error=ModuleDependencyCycleError)  # [slug:type_link.update.cycle_rollback]

        before_ids = set(self.inner_module_ids())
        before_modules = self._snapshot_modules()
        before_checked = self._snapshot_checked()
        before_counts = self._snapshot_counts()
        dependents = transitive_dependents(module.module_id, before_modules)

        self.inner_update_module(module)

        after_ids = set(self.inner_module_ids())
        after_modules = self._snapshot_modules()
        after_checked = self._snapshot_checked()
        after_counts = self._snapshot_counts()

        assert after_ids == before_ids  # [slug:type_link.update.ok]
        assert after_modules[module.module_id] == module  # [slug:type_link.update.ok]
        assert all(not after_checked[dep] for dep in dependents)  # [slug:type_link.update.ok]
        assert all(after_checked[mid] == before_checked[mid] for mid in before_ids if mid not in dependents)  # [slug:type_link.update.ok]
        assert all(after_modules[mid] == before_modules[mid] for mid in before_ids if mid != module.module_id)  # [slug:type_link.update.ok]
        assert after_counts == before_counts  # [slug:type_link.update.ok]

    @transition(TypeLinker.remove_module)
    def remove_module(self, module_id: str) -> None:
        require(len(self.inner_module_ids()) > 0)
        valid(module_id, lambda: candidate_leaf_module_ids(self._snapshot_modules()))
        require_arg(module_id in self.inner_module_ids(), error=UnknownModuleError)  # [slug:type_link.remove.unknown]
        require_arg((module_id not in self.inner_module_ids()) or all(module_id not in self.inner_get_module(mid).imports for mid in sorted(self.inner_module_ids()) if mid != module_id), error=MissingImportError)  # [slug:type_link.remove.imported]

        before_ids = set(self.inner_module_ids())
        before_modules = self._snapshot_modules()
        before_checked = self._snapshot_checked()
        before_counts = self._snapshot_counts()

        self.inner_remove_module(module_id)

        after_ids = set(self.inner_module_ids())
        after_modules = self._snapshot_modules()
        after_checked = self._snapshot_checked()
        after_counts = self._snapshot_counts()

        assert after_ids == before_ids - {module_id}  # [slug:type_link.remove.ok]
        assert all(after_modules[mid] == before_modules[mid] for mid in after_ids)  # [slug:type_link.remove.ok]
        assert all(after_checked[mid] == before_checked[mid] for mid in after_ids)  # [slug:type_link.remove.ok]
        assert all(after_counts[mid] == before_counts[mid] for mid in after_ids)  # [slug:type_link.remove.ok]

    @transition(TypeLinker.apply_workspace_batch)
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str],
    ) -> WorkspaceReport:
        valid(upserts, lambda: candidate_batch_upserts(self._snapshot_modules()))
        valid(removals, lambda: candidate_batch_removals(self._snapshot_modules(), upserts))
        require_arg(all(rem in self.inner_module_ids() for rem in removals), error=UnknownModuleError)  # [slug:type_link.batch.removal_error]
        require_arg(batch_removals_not_imported(self._snapshot_modules(), upserts, removals), error=MissingImportError)  # [slug:type_link.batch.removal_error]
        require_arg(batch_missing_imports_ok(self._snapshot_modules(), upserts, removals), error=MissingImportError)  # [slug:type_link.batch.missing_import]
        require_arg(batch_cycle_free(self._snapshot_modules(), upserts, removals), error=ModuleDependencyCycleError)  # [slug:type_link.batch.cycle]
        require_arg(batch_coherence_ok(self._snapshot_modules(), upserts, removals), error=TraitCoherenceError)  # [slug:type_link.batch.coherence_error]
        require_arg(batch_types_ok(self._snapshot_modules(), upserts, removals), error=TypeCheckError)  # [slug:type_link.batch.type_error]

        before_modules = self._snapshot_modules()
        before_checked = self._snapshot_checked()
        before_counts = self._snapshot_counts()
        expected_modules = apply_batch_preview(before_modules, upserts, removals)
        expected_skippable = batch_expected_skippable_modules(
            before_modules, before_checked, expected_modules, upserts
        )

        ret = self.inner_apply_workspace_batch(upserts, removals)

        after_ids = set(self.inner_module_ids())
        after_modules = self._snapshot_modules()
        after_checked = self._snapshot_checked()
        after_counts = self._snapshot_counts()

        checked_set = set(ret.checked_modules)
        skipped_set = set(ret.skipped_modules)
        bindings_in_checked = sum(len(expected_modules[m].bindings) for m in ret.checked_modules)
        bindings_in_all = sum(len(expected_modules[m].bindings) for m in expected_modules)

        assert after_ids == set(expected_modules.keys())  # [slug:type_link.batch.commit_ok]
        assert after_modules == expected_modules  # [slug:type_link.batch.commit_ok]
        assert all(after_checked[mid] for mid in after_ids)  # [slug:type_link.batch.commit_ok]
        assert len(ret.checked_modules) == len(checked_set)  # [slug:type_link.batch.commit_ok]
        assert len(ret.skipped_modules) == len(skipped_set)  # [slug:type_link.batch.commit_ok]
        assert checked_set.isdisjoint(skipped_set)  # [slug:type_link.batch.commit_ok]
        assert (checked_set | skipped_set) == after_ids  # [slug:type_link.batch.commit_ok]
        assert is_topological_order(ret.checked_modules, expected_modules)  # [slug:type_link.batch.commit_ok]
        assert expected_skippable.issubset(skipped_set)  # [slug:type_link.batch.commit_ok]
        assert expected_skippable.isdisjoint(checked_set)  # [slug:type_link.batch.commit_ok]
        assert all(after_counts[mid] == before_counts.get(mid, 0) + 1 for mid in ret.checked_modules)  # [slug:type_link.batch.commit_ok]
        assert all(after_counts[mid] == before_counts.get(mid, 0) for mid in ret.skipped_modules)  # [slug:type_link.batch.commit_ok]
        assert all(before_counts.get(mid, 0) > 0 for mid in ret.skipped_modules)  # [slug:type_link.batch.commit_ok]
        assert ret.total_bindings in (bindings_in_checked, bindings_in_all)  # [slug:type_link.batch.commit_ok]
        return ret

    @transition(TypeLinker.check_workspace)
    def check_workspace(self) -> WorkspaceReport:
        require(check_workspace_coherence(self._snapshot_modules()), error=TraitCoherenceError)  # [slug:type_link.check.coherence_error]
        require(check_workspace_types(self._snapshot_modules()), error=TypeCheckError)  # [slug:type_link.check.type_error]

        before_ids = set(self.inner_module_ids())
        before_modules = self._snapshot_modules()
        before_checked = self._snapshot_checked()
        before_counts = self._snapshot_counts()

        ret = self.inner_check_workspace()

        after_ids = set(self.inner_module_ids())
        after_checked = self._snapshot_checked()
        after_counts = self._snapshot_counts()

        checked_set = set(ret.checked_modules)
        skipped_set = set(ret.skipped_modules)
        bindings_in_checked = sum(len(before_modules[m].bindings) for m in ret.checked_modules)
        bindings_in_all = sum(len(before_modules[m].bindings) for m in before_ids)

        assert after_ids == before_ids  # [slug:type_link.check.ok]
        assert all(after_checked[mid] for mid in after_ids)  # [slug:type_link.check.ok]
        assert len(ret.checked_modules) == len(checked_set)  # [slug:type_link.check.ok]
        assert len(ret.skipped_modules) == len(skipped_set)  # [slug:type_link.check.ok]
        assert checked_set.isdisjoint(skipped_set)  # [slug:type_link.check.ok]
        assert (checked_set | skipped_set) == before_ids  # [slug:type_link.check.ok]
        assert is_topological_order(ret.checked_modules, before_modules)  # [slug:type_link.check.ok]
        assert all(not before_checked[mid] for mid in ret.checked_modules)  # [slug:type_link.check.ok]
        assert all(after_counts[mid] == before_counts[mid] + 1 for mid in ret.checked_modules)  # [slug:type_link.check.ok]
        assert all(after_counts[mid] == before_counts[mid] for mid in ret.skipped_modules)  # [slug:type_link.check.ok]
        assert all(before_counts[mid] > 0 for mid in ret.skipped_modules)  # [slug:type_link.check.ok]
        assert all(mid in checked_set for mid in before_ids if not before_checked[mid] and all(before_checked[imp] for imp in before_modules[mid].imports))  # [slug:type_link.check.ok]
        assert ret.total_bindings in (bindings_in_checked, bindings_in_all)  # [slug:type_link.check.ok]
        return ret

    @transition(TypeLinker.query_binding_type)
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        require(any(self.inner_is_module_checked(mid) and len(self.inner_get_module(mid).bindings) > 0 for mid in sorted(self.inner_module_ids())))
        valid(module_id, lambda: candidate_query_module_ids(self._snapshot_modules(), self._snapshot_checked()))
        valid(binding_name, lambda: candidate_binding_names(self._snapshot_modules(), module_id))
        require_arg(module_id in self.inner_module_ids(), error=UnknownModuleError)  # [slug:type_link.query.unknown_module]
        require_arg((module_id not in self.inner_module_ids()) or (self.inner_is_module_checked(module_id) and any(b.name == binding_name for b in self.inner_get_module(module_id).bindings)), error=TypeCheckError)  # [slug:type_link.query.missing_or_unchecked]

        expected = query_expected_scheme(self._snapshot_modules(), module_id, binding_name)
        ret = self.inner_query_binding_type(module_id, binding_name)

        assert is_canonical_alpha_normalized(ret)  # [slug:type_link.query.ok]
        assert expected is not None and ret == expected  # [slug:type_link.query.ok]
        return ret

    @transition(TypeLinker.resolve_trait_impl)
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        require(has_resolvable_trait_impl(self._snapshot_modules()))
        valid(module_id, lambda: candidate_resolve_module_ids(self._snapshot_modules()))
        valid(trait_name, lambda: candidate_traits_for_module(self._snapshot_modules(), module_id))
        valid(target_type, lambda: candidate_target_types_for_trait(self._snapshot_modules(), module_id, trait_name))
        require_arg(module_id in self.inner_module_ids(), error=UnknownModuleError)  # [slug:type_link.resolve.unknown_module]
        require_arg((module_id not in self.inner_module_ids()) or ((matches := resolve_matching_trait_impls(self._snapshot_modules(), module_id, trait_name, target_type)) is not None and len(matches) == 1), error=TraitCoherenceError)  # [slug:type_link.resolve.error]

        expected_matches = resolve_matching_trait_impls(self._snapshot_modules(), module_id, trait_name, target_type)
        ret = self.inner_resolve_trait_impl(module_id, trait_name, target_type)

        assert expected_matches is not None and len(expected_matches) == 1  # [slug:type_link.resolve.ok]
        assert ret == expected_matches[0]  # [slug:type_link.resolve.ok]
        return ret

    def inner_module_ids(self) -> Collection[str]: ...
    def inner_get_module(self, module_id: str) -> ModuleDef: ...
    def inner_is_module_checked(self, module_id: str) -> bool: ...
    def inner_recheck_count(self, module_id: str) -> int: ...
    def inner_register_module(self, module: ModuleDef) -> None: ...
    def inner_update_module(self, module: ModuleDef) -> None: ...
    def inner_remove_module(self, module_id: str) -> None: ...
    def inner_apply_workspace_batch(self, upserts: Sequence[ModuleDef], removals: Sequence[str] = ()) -> WorkspaceReport: ...
    def inner_check_workspace(self) -> WorkspaceReport: ...
    def inner_query_binding_type(self, module_id: str, binding_name: str) -> Scheme: ...
    def inner_resolve_trait_impl(self, module_id: str, trait_name: str, target_type: TypeTerm) -> TraitImpl: ...


# ------------------------------------------------------------------------------
# Stateful Fake State Machine
# ------------------------------------------------------------------------------


@dataclass
class TypeLinkerState:
    """In-memory model state owned exclusively by TypeLinkerFakeStateMachine."""

    modules: dict[str, ModuleDef] = field(default_factory=dict)
    checked: dict[str, bool] = field(default_factory=dict)
    recheck_counts: dict[str, int] = field(default_factory=dict)
    dirty_self: set[str] = field(default_factory=set)
    certified_snapshots: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    certified_dep_snapshots: dict[str, dict[str, tuple[Any, ...]]] = field(default_factory=dict)
    binding_schemes: dict[str, dict[str, Scheme]] = field(default_factory=dict)


class TypeLinkerFakeStateMachine(TypeLinkerStateMachine):
    """Stateful in-memory fake for TypeLinker."""

    def __init__(
        self,
        state: Optional[TypeLinkerState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(state=state or self.make_initial_state(), singletons=singletons)

    def make_initial_state(self) -> TypeLinkerState:
        return TypeLinkerState()

    @transition.initial_seeding()
    def seed_initial_workspace(self) -> None:
        prelude = ModuleDef(
            module_id="prelude",
            type_decls=("Box",),
            traits=(
                TraitDef("Show", "a", (), (MethodSig("show", (), TCon("String")),)),
                TraitDef("OrdShow", "a", ("Show",), (MethodSig("cmp", (TVar("a"),), TCon("Int")),)),
            ),
            impls=(
                TraitImpl("Show", TCon("Int")),
                TraitImpl("Show", TCon("Box", (TVar("a"),))),
                TraitImpl("OrdShow", TCon("Int")),
            ),
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef("const_int", Lit("Int")),
                BindingDef("make_rec", Lam("x", Record((("val", Var("x")), ("tag", Lit("Bool")))))),
            ),
        )
        leaf = ModuleDef(
            module_id="leaf",
            imports=("prelude",),
            type_decls=("Wrapper",),
            impls=(TraitImpl("Show", TCon("Wrapper", (TVar("a"),))),),
            bindings=(
                BindingDef("use_id", App(Var("id"), Lit("Int"))),
                BindingDef("proj", FieldAccess(App(Var("make_rec"), Lit("String")), "val")),
                BindingDef("show_int", TraitMethodCall("Show", "show", Lit("Int"), ())),
                BindingDef(
                    "poly_let",
                    Let(
                        "f",
                        Lam("y", Var("y")),
                        Record((("a", App(Var("f"), Lit("Int"))), ("b", App(Var("f"), Lit("Bool"))))),
                    ),
                ),
            ),
        )
        util = ModuleDef(
            module_id="util",
            imports=("prelude",),
            bindings=(BindingDef("u_val", Lit("Bool")),),
        )
        self.inner_register_module(prelude)
        self.inner_register_module(leaf)
        self.inner_register_module(util)
        self.inner_check_workspace()

    @transition.seeding()
    def seed_auxiliary_module(self) -> None:
        idx = 0
        while f"seed_{idx}" in self.state.modules:
            idx += 1
        mod = ModuleDef(
            module_id=f"seed_{idx}",
            type_decls=(f"SeedType_{idx}",),
            bindings=(BindingDef(f"seed_fn_{idx}", Lam("x", Var("x"))),),
        )
        self.inner_register_module(mod)

    def inner_module_ids(self) -> Collection[str]:
        return tuple(sorted(self.state.modules))

    def inner_get_module(self, module_id: str) -> ModuleDef:
        return self.state.modules[module_id]

    def inner_is_module_checked(self, module_id: str) -> bool:
        return self.state.checked[module_id]

    def inner_recheck_count(self, module_id: str) -> int:
        return self.state.recheck_counts[module_id]

    def inner_register_module(self, module: ModuleDef) -> None:
        self.state.modules[module.module_id] = module
        self.state.checked[module.module_id] = False
        self.state.recheck_counts[module.module_id] = 0
        self.state.dirty_self.add(module.module_id)

    def inner_update_module(self, module: ModuleDef) -> None:
        self.state.modules[module.module_id] = module
        self.state.dirty_self.add(module.module_id)
        for dep in sorted(transitive_dependents(module.module_id, self.state.modules)):
            self.state.checked[dep] = False

    def inner_remove_module(self, module_id: str) -> None:
        self.state.modules.pop(module_id, None)
        self.state.checked.pop(module_id, None)
        self.state.recheck_counts.pop(module_id, None)
        self.state.dirty_self.discard(module_id)
        self.state.certified_snapshots.pop(module_id, None)
        self.state.certified_dep_snapshots.pop(module_id, None)
        self.state.binding_schemes.pop(module_id, None)

    def inner_apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        for rem in removals:
            self.inner_remove_module(rem)
        for mod in upserts:
            if mod.module_id in self.state.modules:
                self.inner_update_module(mod)
            else:
                self.inner_register_module(mod)
        return self.inner_check_workspace()

    def inner_check_workspace(self) -> WorkspaceReport:
        imports_map = {mid: self.state.modules[mid].imports for mid in sorted(self.state.modules)}
        topo = topological_order(imports_map)
        checked_now: list[str] = []
        skipped_now: list[str] = []

        for mid in topo:
            mod = self.state.modules[mid]
            if self.state.checked[mid]:
                skipped_now.append(mid)
                continue

            can_skip_cutoff = (
                mid not in self.state.dirty_self
                and mid in self.state.certified_snapshots
                and mid in self.state.certified_dep_snapshots
                and tuple(mod.imports) == tuple(self.state.certified_dep_snapshots[mid].keys())
                and all(
                    self.state.certified_snapshots.get(imp) == self.state.certified_dep_snapshots[mid].get(imp)
                    for imp in mod.imports
                )
            )
            if can_skip_cutoff:
                self.state.checked[mid] = True
                skipped_now.append(mid)
                continue

            schemes = infer_module_bindings(mid, self.state.modules, self.state.binding_schemes)
            if schemes is None:
                schemes = {}
            self.state.binding_schemes[mid] = schemes
            self.state.checked[mid] = True
            self.state.recheck_counts[mid] += 1
            self.state.dirty_self.discard(mid)
            self.state.certified_snapshots[mid] = module_exported_snapshot(mod, schemes)
            self.state.certified_dep_snapshots[mid] = {
                imp: self.state.certified_snapshots[imp] for imp in mod.imports
            }
            checked_now.append(mid)

        total_bindings = sum(len(self.state.modules[mid].bindings) for mid in checked_now)
        return WorkspaceReport(
            checked_modules=tuple(checked_now),
            skipped_modules=tuple(skipped_now),
            total_bindings=total_bindings,
        )

    def inner_query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        return self.state.binding_schemes[module_id][binding_name]

    def inner_resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        matches = resolve_matching_trait_impls(self.state.modules, module_id, trait_name, target_type)
        if matches:
            return matches[0]
        return TraitImpl(trait_name, target_type)


FakeTypeLinker = synthesize_fake(TypeLinkerFakeStateMachine)


def make_type_linker_fake(state: Optional[TypeLinkerState] = None) -> Any:
    """Instantiate an in-memory TypeLinker fake."""
    return FakeTypeLinker(state=state)


FakeTypeLinkerFuzzTest = compile_hypothesis_test_case(
    TypeLinkerFakeStateMachine,
    name="FakeTypeLinkerFuzzTest",
)


class TestTypeLinkerFake(unittest.TestCase):
    """Fixed unit tests covering incremental early-cutoff and trait resolution on the fake."""

    def setUp(self) -> None:
        self.fake = make_type_linker_fake(TypeLinkerState())

    def test_incremental_early_cutoff_and_queries(self) -> None:
        base = ModuleDef(
            module_id="base",
            type_decls=("Box",),
            traits=(TraitDef("Show", "a", (), (MethodSig("show", (), TCon("String")),)),),
            impls=(TraitImpl("Show", TCon("Box", (TVar("a"),))),),
            bindings=(BindingDef("id", Lam("x", Var("x"))),),
        )
        app = ModuleDef(
            module_id="app",
            imports=("base",),
            bindings=(BindingDef("app_id", App(Var("id"), Lit("Int"))),),
        )
        self.fake.register_module(base)
        self.fake.register_module(app)
        report1 = self.fake.check_workspace()
        self.assertEqual(report1.checked_modules, ("base", "app"))
        self.assertEqual(report1.skipped_modules, ())

        # Update base preserving its exported signature -> app should be early-cutoff skipped
        base_v2 = ModuleDef(
            module_id="base",
            type_decls=("Box",),
            traits=(TraitDef("Show", "a", (), (MethodSig("show", (), TCon("String")),)),),
            impls=(TraitImpl("Show", TCon("Box", (TVar("a"),))),),
            bindings=(BindingDef("id", Let("unused", Lit("Int"), Lam("x", Var("x")))),),
        )
        self.fake.update_module(base_v2)
        report2 = self.fake.check_workspace()
        self.assertEqual(report2.checked_modules, ("base",))
        self.assertEqual(report2.skipped_modules, ("app",))

        id_scheme = self.fake.query_binding_type("base", "id")
        self.assertEqual(id_scheme.body, TFun(TVar(id_scheme.quantified[0]), TVar(id_scheme.quantified[0])))

        resolved = self.fake.resolve_trait_impl("app", "Show", TCon("Box", (TCon("Int"),)))
        self.assertEqual(resolved, TraitImpl("Show", TCon("Box", (TVar("a"),))))

        report3 = self.fake.apply_workspace_batch(
            upserts=(
                ModuleDef(
                    module_id="extra",
                    imports=("base",),
                    bindings=(
                        BindingDef("ok", Lit("Bool")),
                        BindingDef("pair_rec", Lam("y", Record((("z", Lit("Int")), ("a", Var("y")))))),
                    ),
                ),
            ),
            removals=("app",),
        )
        self.assertEqual(report3.checked_modules, ("extra",))
        self.assertEqual(report3.skipped_modules, ("base",))
        pair_scheme = self.fake.query_binding_type("extra", "pair_rec")
        self.assertEqual(
            pair_scheme,
            Scheme(("t0",), TFun(TVar("t0"), TRecord((("a", TVar("t0")), ("z", TCon("Int")))))),
        )
        self.fake.remove_module("extra")
        self.fake.remove_module("base")

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T04:47:10Z
# LAST_CHANGED: 2026-11-19T04:46:44Z
# CHANGES:
# - [2026-11-19T04:11:06Z] [kind:new] [Lines: 4, 16-361, 364, 366-373, 375-395, 397, 400-402, 405-452, 463-465, 467-536, 538-542, 548-731, 737-790, 816-819, 836, 842, 890-1247, 1347-1366, 1368-1398, 1400-1427, 1429-1456, 1459-1466, 1468-1469, 1473-1493, 1496-1542, 1545-1551, 1553-1565, 1569-1855, 1860-1864, 1871-1872, del@464, del@469, del@738, del@741, del@9, del@11, del@12, del@14] [Scope: TypeLinkerStateMachine,TypeLinkerFakeStateMachine,FakeTypeLinker,FakeTypeLinkerFuzzTest] Delta: Implement TypeLinkerStateMachine, TypeLinkerState, TypeLinkerFakeStateMachine, FakeTypeLinker, FakeTypeLinkerFuzzTest, and TestTypeLinkerFake covering all TypeLinker contracts and HM/trait coherence checks. | Why: Initial Pretense interface state machine and in-memory fake specification for type_link.
# - [2026-11-19T04:17:43Z] [kind:fix] [Lines: 362-363, 365, 374, 396, 398-399, 403-404, 537, 543-547, 791-815, 820-835, 837-841, 843-889, 1467, 1470-1472, 1494-1495, 1552, 1856-1859, 1865-1870] [Scope: normalize_scheme,is_canonical_alpha_normalized,module_exported_snapshot,check_module_coherence,apply_workspace_batch] Delta: Enforce t0..tN canonical scheme vars and sorted TRecord fields; sort/normalize module_exported_snapshot; enforce batch skipped_modules; use freshened unification for supertrait entailment. | Why: Resolve all 4 pretense_spec_qa contract fidelity findings.
# - [2026-11-19T04:28:11Z] [kind:fix] [Lines: 1248-1346, 1367, 1399, 1428, 1457-1458, 1543-1544, 1566-1568] [Scope: is_valid_type_term,is_valid_expr,is_valid_module_def,TypeLinkerStateMachine] Delta: Add uncontracted require_arg domain validators (is_valid_type_term, is_valid_module_def, str/sequence type checks) before error= guards on all transitions. | Why: Reject non-TypeTerm and malformed inputs via uncontracted require_arg domain gates per pretense_qa feedback.
# - [2026-11-19T04:38:07Z] [kind:fix] [Lines: 456-462, 466, 732-736, del@464, del@469, del@738, del@741] [Scope: resolve_matching_trait_impls,infer_module_bindings] Delta: Restrict visible trait collection in resolve_matching_trait_impls and infer_module_bindings to the module and its direct imports while keeping trait impl resolution over the transitive closure. | Why: Resolve pretense_qa divergence on transitive trait visibility in diamond import graphs.
# - [2026-11-19T04:46:44Z] [kind:fix] [Lines: 453-455] [Scope: resolve_matching_trait_impls] Delta: Return None from resolve_matching_trait_impls when module_id is missing instead of raising KeyError before inner_resolve_trait_impl. | Why: Allow .violating(UnknownModuleError).resolve_trait_impl to execute the SUT cleanly per pretense_coverage feedback.
# PRE_REQ_AUDIT: 2026-11-19T04:47:10Z
# --- END AUTOFAB METADATA ---

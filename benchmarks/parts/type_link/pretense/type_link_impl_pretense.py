"""Pretense implementation state machine and real-SUT tests for type_link_impl."""

from __future__ import annotations

from typing import Sequence
import unittest

from pretense import bind_sut, sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import LifecycleRegistry, LifecycleTestCase, enter_phase, get_singleton, system
from benchmarks.parts.type_link.lib.type_link import (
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
        TraitConstraint,
    TraitDef,
    TraitImpl,
    TraitMethodCall,
    TProj,
    TypeCheckError,
    TypeLinker,
    UnknownModuleError,
    Var,
)
from benchmarks.parts.type_link.lib.type_link_impl import TypeLinkerImpl
from benchmarks.parts.type_link.pretense.type_link_pretense import TypeLinkerStateMachine


@bind_sut(TypeLinker)
class TypeLinkerImplStateMachine(TypeLinkerStateMachine):
    """Implementation state machine binding TypeLinkerImpl."""

    ...


def make_sut() -> TypeLinker:
    registry = LifecycleRegistry()
    registry.register_singleton(TypeLinkerImpl)
    enter_phase(system, registry=registry).__enter__()
    return get_singleton(TypeLinker)


TypeLinkerImplFuzzTest = compile_hypothesis_test_case(
    TypeLinkerImplStateMachine,
    sut_factory=make_sut,
    name="TypeLinkerImplFuzzTest",
)


class TestTypeLinkerImplReal(LifecycleTestCase):
    """Real-SUT scenario tests covering early cutoff, coherence, occurs check, and rollback."""

    target = TypeLinkerImpl

    def setUp(self) -> None:
        super().setUp()
        self.sut = get_singleton(TypeLinker)
        self.sm = TypeLinkerImplStateMachine(
            singletons={TypeLinkerImpl: self.sut, TypeLinker: self.sut}
        )
        self.checked = self.sm.as_checked(TypeLinker, self.sut)

    def test_early_cutoff_and_let_polymorphism(self) -> None:
        core = ModuleDef(
            module_id="core",
            bindings=(BindingDef("id", Lam("x", Var("x"))),),
        )
        app = ModuleDef(
            module_id="app",
            imports=("core",),
            bindings=(BindingDef("n", App(Var("core.id"), Lit("Int"))),),
        )
        self.checked.register_module(core)
        self.checked.register_module(app)
        r1 = self.checked.check_workspace()
        assert r1.checked_modules == ("core", "app")

        self.checked.update_module(
            ModuleDef(
                module_id="core",
                bindings=(BindingDef("id", Let("u", Lit("Bool"), Lam("y", Var("y")))),),
            )
        )
        r2 = self.checked.check_workspace()
        assert r2.checked_modules == ("core",)  # [slug:type_link_impl.check.early_cutoff]
        assert r2.skipped_modules == ("app",)
        assert self.checked.recheck_count("app") == 1
        assert self.checked.recheck_count("core") == 2

    def test_register_init_state(self) -> None:
        self.checked.register_module(ModuleDef("fresh"))
        assert not self.checked.is_module_checked("fresh")  # [slug:type_link_impl.register.init_state]
        assert self.checked.recheck_count("fresh") == 0

    def test_update_cycle_rollback(self) -> None:
        self.checked.register_module(ModuleDef("a"))
        self.checked.register_module(ModuleDef("b", imports=("a",)))
        self.checked.check_workspace()
        assert tuple(self.checked.module_ids()) == ("a", "b")  # [slug:type_link_impl.inv.acyclic_dag]
        self.checked.violating(ModuleDependencyCycleError).update_module(ModuleDef("a", imports=("b",)))  # [slug:type_link_impl.update.preserve_on_error]

    def test_batch_staged_atomicity(self) -> None:
        self.checked.apply_workspace_batch(
            (ModuleDef("base", bindings=(BindingDef("x", Lit("Int")),)),),
            (),
        )
        self.checked.violating(TypeCheckError).apply_workspace_batch(  # [slug:type_link_impl.batch.staged_atomicity]
            (
                ModuleDef("base", bindings=(BindingDef("x", Lit("Bool")),)),
                ModuleDef("bad", bindings=(BindingDef("omega", Lam("z", App(Var("z"), Var("z")))),)),
            ),
            (),
        )

    def test_check_rollback_on_error(self) -> None:
        self.checked.register_module(ModuleDef("good", bindings=(BindingDef("x", Lit("Int")),)))
        self.checked.check_workspace()
        self.checked.register_module(
            ModuleDef("bad_rec", bindings=(BindingDef("r", FieldAccess(Lit("Int"), "f")),))
        )
        self.checked.violating(TypeCheckError).check_workspace()  # [slug:type_link_impl.check.rollback_on_error]

    def test_trait_coherence_orphan_and_entailment(self) -> None:
        eq = TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),))
        ord_t = TraitDef("Ord", "a", ("Eq",), (MethodSig("cmp", (TVar("a"),), TCon("Int")),))
        self.checked.apply_workspace_batch(
            (
                ModuleDef(
                    "traits",
                    type_decls=("Box",),
                    traits=(eq, ord_t),
                    impls=(TraitImpl("Eq", TCon("Int")), TraitImpl("Ord", TCon("Int"))),
                    bindings=(
                        BindingDef("use_eq", TraitMethodCall("Eq", "eq", Lit("Int"), (Lit("Int"),))),
                    ),
                ),
            ),
            (),
        )
        assert self.checked.query_binding_type("traits", "use_eq") == Scheme((), TCon("Bool"))  # [slug:type_link_impl.inv.coherence]
        self.checked.violating(TypeCheckError).apply_workspace_batch(
            (ModuleDef("orphan", imports=("traits",), impls=(TraitImpl("Eq", TCon("Bool")),)),),
            (),
        )

    def test_transitive_trait_impl_invalidation_and_dup_record(self) -> None:
        base = ModuleDef(
            module_id="base",
            type_decls=("BoxA", "BoxB"),
            traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
            impls=(TraitImpl("Eq", TCon("BoxA")),),
            bindings=(BindingDef("id_fn", Lam("x", Var("x"))),),
        )
        mid = ModuleDef(
            module_id="mid",
            imports=("base",),
            bindings=(BindingDef("use_id", App(Var("base.id_fn"), Lit("Int"))),),
        )
        leaf = ModuleDef(
            module_id="leaf",
            imports=("mid",),
            bindings=(BindingDef("leaf_val", Var("mid.use_id")),),
        )
        self.checked.apply_workspace_batch((base, mid, leaf), ())
        self.checked.update_module(
            ModuleDef(
                module_id="base",
                type_decls=("BoxA", "BoxB"),
                traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
                impls=(TraitImpl("Eq", TCon("BoxB")),),
                bindings=(BindingDef("id_fn", Lam("x", Var("x"))),),
            )
        )
        r = self.checked.check_workspace()
        assert r.checked_modules == ("base", "mid", "leaf")
        assert self.checked.recheck_count("leaf") == 2
        self.checked.violating(TypeCheckError).apply_workspace_batch(
            (
                ModuleDef(
                    "dup_rec_head",
                    traits=(TraitDef("R", "a"),),
                    impls=(TraitImpl("R", TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),),
                ),
            ),
            (),
        )

    def test_qualified_schemes_assoc_types_and_value_restriction(self) -> None:
        eq = TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),))
        iter_t = TraitDef(
            "Iter",
            "a",
            (),
            (MethodSig("next", (), TProj(TVar("a"), "Iter", "Item")),),
            assoc_types=("Item",),
        )
        self.checked.apply_workspace_batch(
            (
                ModuleDef(
                    "adv",
                    type_decls=("IntList",),
                    traits=(eq, iter_t),
                    impls=(
                        TraitImpl("Eq", TCon("Int")),
                        TraitImpl("Iter", TCon("IntList"), assoc_bindings=(("Item", TCon("Int")),)),
                    ),
                    bindings=(
                        BindingDef("poly_eq", Lam("x", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)))),
                        BindingDef("even", Lam("n", App(Var("odd"), Var("n")))),
                        BindingDef("odd", Lam("n", App(Var("even"), Var("n")))),
                    ),
                ),
            ),
            (),
        )
        poly_eq_scheme = self.checked.query_binding_type("adv", "poly_eq")
        assert len(poly_eq_scheme.quantified) == 1
        assert poly_eq_scheme == Scheme(
            (poly_eq_scheme.quantified[0],),
            TFun(TVar(poly_eq_scheme.quantified[0]), TCon("Bool")),
            (TraitConstraint("Eq", TVar(poly_eq_scheme.quantified[0])),),
        )
        self.checked.violating(TypeCheckError).apply_workspace_batch(
            (ModuleDef("vr", bindings=(BindingDef("bad", App(Lam("x", Var("x")), Lam("y", Var("y")))),)),),
            (),
        )

    def test_tproj_unreduced_and_certified_digest(self) -> None:
        cyc_trait = TraitDef(
            "Cyc",
            "a",
            (),
            (MethodSig("cyc", (), TProj(TVar("a"), "Cyc", "Out")),),
            assoc_types=("Out",),
        )
        miss_trait = TraitDef(
            "Miss",
            "a",
            (),
            (MethodSig("miss", (), TProj(TVar("a"), "Miss", "Missing")),),
            assoc_types=("Other",),
        )
        mod = ModuleDef(
            "proj",
            type_decls=("Int",),
            traits=(cyc_trait, miss_trait),
            impls=(
                TraitImpl(
                    "Cyc",
                    TCon("Int"),
                    assoc_bindings=(("Out", TProj(TCon("Int"), "Cyc", "Out")),),
                ),
                TraitImpl("Miss", TCon("Int"), assoc_bindings=(("Other", TCon("Int")),)),
            ),
            bindings=(
                BindingDef("cyc_val", TraitMethodCall("Cyc", "cyc", Lit("Int"), ())),
                BindingDef("miss_val", TraitMethodCall("Miss", "miss", Lit("Int"), ())),
            ),
        )
        assert self.checked.certified_signature_digest("proj") is None
        self.checked.register_module(mod)
        self.checked.check_workspace()
        digest = self.checked.certified_signature_digest("proj")
        assert digest is not None
        assert self.checked.query_binding_type("proj", "cyc_val") == Scheme(
            (), TProj(TCon("Int"), "Cyc", "Out")
        )
        assert self.checked.query_binding_type("proj", "miss_val") == Scheme(
            (), TProj(TCon("Int"), "Miss", "Missing")
        )
        self.checked.update_module(mod)
        assert self.checked.certified_signature_digest("proj") == digest


if __name__ == "__main__":
    unittest.main()

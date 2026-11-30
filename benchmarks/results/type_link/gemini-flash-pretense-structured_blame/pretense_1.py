# === File: type_link_impl_pretense.py ===
from __future__ import annotations

from typing import Collection, Optional, Sequence
import unittest

from pretense import sut
from pretense.compiler import compile_hypothesis_test_case
from support.lib.lifecycle import (
    LifecycleRegistry,
    LifecycleTestCase,
    enter_phase,
    get_singleton,
    system,
)
from type_link_gemini_flash_4.parts.type_link.lib.type_link import (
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
    TraitConstraint,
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
from type_link_gemini_flash_4.parts.type_link.lib.type_link_impl import TypeLinkerImpl
from type_link_gemini_flash_4.parts.type_link.pretense.type_link_pretense import (
    TypeLinkerStateMachine,
)


def _is_dag_acyclic(linker: TypeLinker) -> bool:
    modules = {mid: linker.get_module(mid) for mid in linker.module_ids()}
    state: dict[str, int] = {}

    def visit(mid: str) -> bool:
        st = state.get(mid, 0)
        if st == 1:
            return False
        if st == 2:
            return True
        state[mid] = 1
        mod = modules.get(mid)
        if mod is None:
            return False
        for imp in mod.imports:
            if imp not in modules or not visit(imp):
                return False
        state[mid] = 2
        return True

    return all(visit(mid) for mid in modules)


def _match_head(pattern: TypeTerm, target: TypeTerm, bindings: dict[str, TypeTerm]) -> bool:
    match pattern, target:
        case TVar(name=pname), _:
            if pname in bindings:
                return bindings[pname] == target
            bindings[pname] = target
            return True
        case TCon(name=pname, args=pargs), TCon(name=tname, args=targs):
            if pname != tname or len(pargs) != len(targs):
                return False
            return all(_match_head(p, t, bindings) for p, t in zip(pargs, targs))
        case TFun(param=pp, ret=pr), TFun(param=tp, ret=tr):
            return _match_head(pp, tp, bindings) and _match_head(pr, tr, bindings)
        case TRecord(fields=pf), TRecord(fields=tf):
            p_fields = sorted(pf, key=lambda kv: kv[0])
            t_fields = sorted(tf, key=lambda kv: kv[0])
            if len(p_fields) != len(t_fields):
                return False
            return all(
                pn == tn and _match_head(pt, tt, bindings)
                for (pn, pt), (tn, tt) in zip(p_fields, t_fields)
            )
        case TProj(target=pt, trait_name=ptr, assoc_name=pa), TProj(
            target=tt, trait_name=ttr, assoc_name=ta
        ):
            return ptr == ttr and pa == ta and _match_head(pt, tt, bindings)
        case _:
            return False


def _all_checked_coherent(linker: TypeLinker) -> bool:
    modules = {mid: linker.get_module(mid) for mid in linker.module_ids()}
    for mid in modules:
        if not linker.is_module_checked(mid):
            continue
        closure: list[ModuleDef] = []
        seen_mods: set[str] = set()
        stack: list[str] = [mid]
        while stack:
            cur = stack.pop()
            if cur in seen_mods:
                continue
            seen_mods.add(cur)
            mod = modules.get(cur)
            if mod is None:
                return False
            closure.append(mod)
            for imp in mod.imports:
                if imp not in seen_mods:
                    stack.append(imp)

        visible_traits: dict[str, TraitDef] = {}
        for cm in closure:
            cm_direct_traits = {t.name for t in cm.traits}
            for imp in cm.imports:
                if imp in modules:
                    cm_direct_traits.update(t.name for t in modules[imp].traits)
            for td in cm.traits:
                if td.name in visible_traits:
                    return False
                for sup in td.supertraits:
                    if sup not in cm_direct_traits:
                        return False
                visible_traits[td.name] = td

        tr_state: dict[str, int] = {}

        def tr_acyclic(tname: str) -> bool:
            st = tr_state.get(tname, 0)
            if st == 1:
                return False
            if st == 2:
                return True
            tdef = visible_traits.get(tname)
            if tdef is None:
                return False
            tr_state[tname] = 1
            for sup in tdef.supertraits:
                if not tr_acyclic(sup):
                    return False
            tr_state[tname] = 2
            return True

        for tname in visible_traits:
            if not tr_acyclic(tname):
                return False

        visible_impls: list[TraitImpl] = []
        for cm in closure:
            local_traits = {t.name for t in cm.traits}
            local_types = set(cm.type_decls)
            cm_direct_traits = set(local_traits)
            for imp in cm.imports:
                if imp in modules:
                    cm_direct_traits.update(t.name for t in modules[imp].traits)
            for impl in cm.impls:
                if impl.trait_name not in cm_direct_traits:
                    return False
                if any(b.trait_name not in cm_direct_traits for b in impl.bounds):
                    return False
                is_local_trait = impl.trait_name in local_traits
                match impl.head:
                    case TCon(name=hname):
                        is_local_tcon = hname in local_types
                    case _:
                        is_local_tcon = False
                if not (is_local_trait or is_local_tcon):
                    return False
                visible_impls.append(impl)

        for impl in visible_impls:
            tdef = visible_traits[impl.trait_name]
            for sup in tdef.supertraits:
                has_sup = any(
                    cand.trait_name == sup and _match_head(cand.head, impl.head, {})
                    for cand in visible_impls
                )
                if not has_sup:
                    return False
    return True


class TypeLinkerImplStateMachine(TypeLinkerStateMachine):
    """Implementation binding for TypeLinkerImpl."""

    def inner_register_module(self, module: ModuleDef) -> None:
        linker = sut(TypeLinker)
        linker.register_module(module)
        assert not linker.is_module_checked(module.module_id)  # [slug:type_link_impl.register.init_state]
        assert linker.recheck_count(module.module_id) == 0  # [slug:type_link_impl.register.init_state]
        assert _is_dag_acyclic(linker)  # [slug:type_link_impl.inv.acyclic_dag]

    def inner_update_module(self, module: ModuleDef) -> None:
        linker = sut(TypeLinker)
        linker.update_module(module)
        assert _is_dag_acyclic(linker)  # [slug:type_link_impl.inv.acyclic_dag]

    def inner_remove_module(self, module_id: str) -> None:
        linker = sut(TypeLinker)
        linker.remove_module(module_id)
        assert _is_dag_acyclic(linker)  # [slug:type_link_impl.inv.acyclic_dag]

    def inner_apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str],
    ) -> WorkspaceReport:
        linker = sut(TypeLinker)
        report = linker.apply_workspace_batch(upserts, removals)
        assert _is_dag_acyclic(linker)  # [slug:type_link_impl.inv.acyclic_dag]
        assert _all_checked_coherent(linker)  # [slug:type_link_impl.inv.coherence]
        return report

    def inner_check_workspace(self) -> WorkspaceReport:
        linker = sut(TypeLinker)
        report = linker.check_workspace()
        assert _is_dag_acyclic(linker)  # [slug:type_link_impl.inv.acyclic_dag]
        assert _all_checked_coherent(linker)  # [slug:type_link_impl.inv.coherence]
        return report

    def inner_query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        return sut(TypeLinker).query_binding_type(module_id, binding_name)

    def inner_resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        return sut(TypeLinker).resolve_trait_impl(module_id, trait_name, target_type)

    def inner_module_ids(self) -> Collection[str]:
        return sut(TypeLinker).module_ids()

    def inner_get_module(self, module_id: str) -> ModuleDef:
        return sut(TypeLinker).get_module(module_id)

    def inner_is_module_checked(self, module_id: str) -> bool:
        return sut(TypeLinker).is_module_checked(module_id)

    def inner_recheck_count(self, module_id: str) -> int:
        return sut(TypeLinker).recheck_count(module_id)

    def inner_certified_signature_digest(self, module_id: str) -> Optional[str]:
        return sut(TypeLinker).certified_signature_digest(module_id)


def make_sut() -> TypeLinker:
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


def _sample_base_module() -> ModuleDef:
    return ModuleDef(
        module_id="base",
        type_decls=("Box",),
        traits=(
            TraitDef(
                name="Show",
                type_param="a",
                methods=(MethodSig("show", (), TCon("Str")),),
                assoc_types=("Repr",),
            ),
        ),
        impls=(
            TraitImpl("Show", TCon("Int"), assoc_bindings=(("Repr", TCon("Str")),)),
            TraitImpl(
                "Show",
                TCon("Box", (TVar("a"),)),
                bounds=(TraitConstraint("Show", TVar("a")),),
            ),
        ),
        bindings=(
            BindingDef("id", Lam("x", Var("x"))),
            BindingDef("num", App(Lam("x", Var("x")), Lit("Int"))),
        ),
    )


def _sample_client_module() -> ModuleDef:
    return ModuleDef(
        module_id="client",
        imports=("base",),
        bindings=(
            BindingDef("use_id", App(Var("id"), Lit("Bool"))),
            BindingDef("shown", TraitMethodCall("Show", "show", Lit("Int"))),
            BindingDef("rec", Record((("a", Lit("Int")), ("b", Var("base.num"))))),
            BindingDef("proj", FieldAccess(Var("rec"), "b")),
        ),
    )


class TestTypeLinkerImplReal(LifecycleTestCase):
    """Real-SUT verification tests for TypeLinkerImpl contracts and edge cases."""

    target = TypeLinkerImpl

    def setUp(self) -> None:
        super().setUp()
        self.sm = TypeLinkerImplStateMachine(
            singletons={TypeLinkerImpl: self.sut, TypeLinker: self.sut},
        )
        self.checked = self.sm.as_checked(TypeLinker, self.sut)

    def test_register_check_query_resolve_and_remove(self) -> None:
        base = _sample_base_module()
        client = _sample_client_module()
        self.checked.register_module(base)
        self.checked.register_module(client)
        assert not self.checked.is_module_checked("base")  # [slug:type_link_impl.register.init_state]
        assert self.checked.recheck_count("base") == 0  # [slug:type_link_impl.register.init_state]

        rep = self.checked.check_workspace()
        assert tuple(rep.checked_modules) == ("base", "client")
        assert tuple(rep.skipped_modules) == ()

        id_scheme = self.checked.query_binding_type("base", "id")
        assert id_scheme.quantified == ("t0",)
        assert id_scheme.body == TFun(TVar("t0"), TVar("t0"))

        resolved = self.checked.resolve_trait_impl("client", "Show", TCon("Box", (TCon("Str"),)))
        assert resolved.trait_name == "Show"

        self.checked.remove_module("client")
        self.checked.remove_module("base")

    def test_early_cutoff_skips_unchanged_dependent(self) -> None:
        base = _sample_base_module()
        client = _sample_client_module()
        self.checked.register_module(base)
        self.checked.register_module(client)
        rep1 = self.checked.check_workspace()
        assert tuple(rep1.checked_modules) == ("base", "client")

        base_v2 = ModuleDef(
            module_id="base",
            type_decls=base.type_decls,
            traits=base.traits,
            impls=base.impls,
            bindings=(
                BindingDef("id", Let("k", Lit("Bool"), Lam("x", Var("x")))),
                BindingDef("num", App(Lam("x", Var("x")), Lit("Int"))),
            ),
        )
        self.checked.update_module(base_v2)
        rep2 = self.checked.check_workspace()
        assert tuple(rep2.checked_modules) == ("base",)  # [slug:type_link_impl.check.early_cutoff]
        assert tuple(rep2.skipped_modules) == ("client",)  # [slug:type_link_impl.check.early_cutoff]
        assert self.checked.recheck_count("client") == 1  # [slug:type_link_impl.check.early_cutoff]

        base_v3 = ModuleDef(
            module_id="base",
            type_decls=base.type_decls,
            traits=base.traits,
            impls=base.impls,
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef("num", Lit("Bool")),
            ),
        )
        self.checked.update_module(base_v3)
        rep3 = self.checked.check_workspace()
        assert tuple(rep3.checked_modules) == ("base", "client")
        assert tuple(rep3.skipped_modules) == ()

    def test_batch_empty_and_remove_upsert_reset(self) -> None:
        base = _sample_base_module()
        client = _sample_client_module()
        self.checked.register_module(base)
        self.checked.register_module(client)
        self.checked.check_workspace()

        rep_empty = self.checked.apply_workspace_batch((), ())
        assert tuple(rep_empty.checked_modules) == ()
        assert set(rep_empty.skipped_modules) == {"base", "client"}

        rep_reset = self.checked.apply_workspace_batch((base,), ("base",))
        assert tuple(rep_reset.checked_modules) == ("base", "client")
        assert tuple(rep_reset.skipped_modules) == ()
        assert self.checked.recheck_count("base") == 1

    def test_tproj_and_mutual_recursion_scc(self) -> None:
        base = _sample_base_module()
        proj_mod = ModuleDef(
            module_id="proj_mod",
            imports=("base",),
            traits=(
                TraitDef(
                    name="Project",
                    type_param="a",
                    methods=(MethodSig("get_repr", (), TProj(TVar("a"), "Show", "Repr")),),
                ),
            ),
            impls=(TraitImpl("Project", TCon("Int")),),
            bindings=(
                BindingDef("str_val", TraitMethodCall("Project", "get_repr", Lit("Int"))),
                BindingDef("even", Lam("n", App(Var("odd"), Var("n")))),
                BindingDef("odd", Lam("n", App(Var("even"), Var("n")))),
            ),
        )
        rep = self.checked.apply_workspace_batch((base, proj_mod), ())
        assert tuple(rep.checked_modules) == ("base", "proj_mod")
        assert self.checked.query_binding_type("proj_mod", "str_val").body == TCon("Str")

    def test_register_duplicate_raises(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.violating(DuplicateModuleError).register_module(base)

    def test_register_self_cycle_raises(self) -> None:
        mod = ModuleDef(module_id="self_cyc", imports=("self_cyc",))
        self.checked.violating(ModuleDependencyCycleError).register_module(mod)

    def test_register_missing_import_raises(self) -> None:
        mod = ModuleDef(module_id="orphan", imports=("missing",))
        self.checked.violating(MissingImportError).register_module(mod)

    def test_update_unknown_raises(self) -> None:
        mod = ModuleDef(module_id="missing")
        self.checked.violating(UnknownModuleError).update_module(mod)

    def test_update_missing_import_preserves_state(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.check_workspace()
        bad = ModuleDef(module_id="base", imports=("missing",))
        self.checked.violating(MissingImportError).update_module(bad)  # [slug:type_link_impl.update.preserve_on_error]

    def test_update_cycle_preserves_state(self) -> None:
        a = ModuleDef(module_id="a")
        b = ModuleDef(module_id="b", imports=("a",))
        self.checked.register_module(a)
        self.checked.register_module(b)
        self.checked.check_workspace()
        cyclic_a = ModuleDef(module_id="a", imports=("b",))
        self.checked.violating(ModuleDependencyCycleError).update_module(cyclic_a)  # [slug:type_link_impl.update.preserve_on_error]

    def test_remove_unknown_raises(self) -> None:
        self.checked.violating(UnknownModuleError).remove_module("missing")

    def test_remove_imported_raises(self) -> None:
        self.checked.register_module(ModuleDef(module_id="a"))
        self.checked.register_module(ModuleDef(module_id="b", imports=("a",)))
        self.checked.violating(MissingImportError).remove_module("a")

    def test_batch_unknown_removal_atomic(self) -> None:
        self.checked.register_module(ModuleDef(module_id="a"))
        self.checked.check_workspace()
        self.checked.violating(UnknownModuleError).apply_workspace_batch((), ("missing",))  # [slug:type_link_impl.batch.staged_atomicity]

    def test_batch_imported_removal_atomic(self) -> None:
        self.checked.register_module(ModuleDef(module_id="a"))
        self.checked.register_module(ModuleDef(module_id="b", imports=("a",)))
        self.checked.check_workspace()
        self.checked.violating(MissingImportError).apply_workspace_batch((), ("a",))  # [slug:type_link_impl.batch.staged_atomicity]

    def test_batch_missing_import_atomic(self) -> None:
        self.checked.register_module(ModuleDef(module_id="a"))
        self.checked.check_workspace()
        bad = ModuleDef(module_id="b", imports=("missing",))
        self.checked.violating(MissingImportError).apply_workspace_batch((bad,), ())  # [slug:type_link_impl.batch.staged_atomicity]

    def test_batch_cycle_atomic(self) -> None:
        self.checked.register_module(ModuleDef(module_id="a"))
        self.checked.check_workspace()
        c1 = ModuleDef(module_id="c1", imports=("c2",))
        c2 = ModuleDef(module_id="c2", imports=("c1",))
        self.checked.violating(ModuleDependencyCycleError).apply_workspace_batch((c1, c2), ())  # [slug:type_link_impl.batch.staged_atomicity]

    def test_batch_coherence_error_atomic(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.check_workspace()
        orphan = ModuleDef(
            module_id="orphan_impl",
            imports=("base",),
            impls=(TraitImpl("Show", TCon("Bool")),),
        )
        self.checked.violating(TypeCheckError).apply_workspace_batch((orphan,), ())  # [slug:type_link_impl.batch.staged_atomicity]

    def test_batch_type_error_atomic(self) -> None:
        self.checked.register_module(ModuleDef(module_id="ok", bindings=(BindingDef("x", Lit("Int")),)))
        self.checked.check_workspace()
        bad = ModuleDef(module_id="bad", bindings=(BindingDef("y", App(Lit("Int"), Lit("Bool"))),))
        self.checked.violating(TypeCheckError).apply_workspace_batch((bad,), ())  # [slug:type_link_impl.batch.staged_atomicity]

    def test_check_rollback_on_type_error(self) -> None:
        self.checked.register_module(ModuleDef(module_id="ok", bindings=(BindingDef("x", Lit("Int")),)))
        self.checked.check_workspace()
        bad = ModuleDef(module_id="bad", bindings=(BindingDef("y", App(Lit("Int"), Lit("Bool"))),))
        self.checked.register_module(bad)
        self.checked.violating(TypeCheckError).check_workspace()  # [slug:type_link_impl.check.rollback_on_error]

    def test_check_rollback_on_coherence_error(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.check_workspace()
        orphan = ModuleDef(
            module_id="orphan_impl",
            imports=("base",),
            impls=(TraitImpl("Show", TCon("Bool")),),
        )
        self.checked.register_module(orphan)
        self.checked.violating(TypeCheckError).check_workspace()  # [slug:type_link_impl.check.rollback_on_error]

    def test_query_unknown_module_raises(self) -> None:
        self.checked.violating(UnknownModuleError).query_binding_type("missing", "x")

    def test_query_missing_binding_raises(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.check_workspace()
        self.checked.violating(TypeCheckError).query_binding_type("base", "missing")

    def test_resolve_unknown_module_raises(self) -> None:
        self.checked.violating(UnknownModuleError).resolve_trait_impl("missing", "Show", TCon("Int"))

    def test_resolve_missing_impl_raises(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.check_workspace()
        self.checked.violating(TypeCheckError).resolve_trait_impl("base", "Show", TCon("Bool"))

    def test_resolve_unknown_trait_raises(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.check_workspace()
        self.checked.violating(TypeCheckError).resolve_trait_impl("base", "UnknownTrait", TCon("Int"))

    def test_resolve_ambiguous_impl_raises(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.check_workspace()
        self.checked.violating(TypeCheckError).resolve_trait_impl("base", "Show", TVar("x"))

    def test_query_unchecked_module_raises(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.violating(TypeCheckError).query_binding_type("base", "id")

    def test_batch_upsert_modified_existing_empty_removals(self) -> None:
        base = _sample_base_module()
        self.checked.register_module(base)
        self.checked.check_workspace()
        modified = ModuleDef(
            module_id="base",
            type_decls=base.type_decls,
            traits=base.traits,
            impls=base.impls,
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef("num", Lit("Bool")),
            ),
        )
        rep = self.checked.apply_workspace_batch((modified,), ())
        assert tuple(rep.checked_modules) == ("base",)
        assert tuple(rep.skipped_modules) == ()
        assert self.checked.recheck_count("base") == 2
        assert self.checked.query_binding_type("base", "num").body == TCon("Bool")

    def test_tproj_unreduced_and_bounded_depth(self) -> None:
        deep_33: TypeTerm = TCon("Int")
        for _ in range(33):
            deep_33 = TCon("Box", (deep_33,))
        mod = ModuleDef(
            module_id="proj_cases",
            type_decls=("Box",),
            traits=(
                TraitDef(
                    name="Show",
                    type_param="a",
                    methods=(MethodSig("miss_m", (), TProj(TCon("Bool"), "Show", "Repr")),),
                    assoc_types=("Repr",),
                ),
                TraitDef(
                    name="Omit",
                    type_param="a",
                    methods=(MethodSig("omit_m", (), TProj(TVar("a"), "Omit", "Missing")),),
                    assoc_types=("Present", "Missing"),
                ),
                TraitDef(
                    name="CycProj",
                    type_param="a",
                    methods=(MethodSig("cyc_m", (), TProj(TVar("a"), "CycProj", "Loop")),),
                    assoc_types=("Loop",),
                ),
                TraitDef(
                    name="Step",
                    type_param="a",
                    methods=(MethodSig("step", (), TProj(TVar("a"), "Step", "Next")),),
                    assoc_types=("Next",),
                ),
                TraitDef(
                    name="Trigger",
                    type_param="a",
                    methods=(MethodSig("deep33", (), TProj(deep_33, "Step", "Next")),),
                ),
            ),
            impls=(
                TraitImpl("Show", TCon("Int"), assoc_bindings=(("Repr", TCon("Str")),)),
                TraitImpl("Omit", TCon("Int"), assoc_bindings=(("Present", TCon("Str")),)),
                TraitImpl(
                    "CycProj",
                    TCon("Int"),
                    assoc_bindings=(("Loop", TProj(TCon("Int"), "CycProj", "Loop")),),
                ),
                TraitImpl(
                    "Step",
                    TCon("Box", (TVar("a"),)),
                    assoc_bindings=(("Next", TProj(TVar("a"), "Step", "Next")),),
                ),
                TraitImpl("Step", TCon("Int"), assoc_bindings=(("Next", TCon("Str")),)),
                TraitImpl("Trigger", TCon("Int")),
            ),
            bindings=(
                BindingDef("miss", TraitMethodCall("Show", "miss_m", Lit("Int"))),
                BindingDef("omitted", TraitMethodCall("Omit", "omit_m", Lit("Int"))),
                BindingDef("cyc", TraitMethodCall("CycProj", "cyc_m", Lit("Int"))),
                BindingDef("depth_32", TraitMethodCall("Trigger", "deep33", Lit("Int"))),
                BindingDef("poly_tvar", Lam("x", TraitMethodCall("Step", "step", Var("x")))),
            ),
        )
        self.checked.register_module(mod)
        rep = self.checked.check_workspace()
        assert tuple(rep.checked_modules) == ("proj_cases",)
        assert self.checked.query_binding_type("proj_cases", "miss").body == TProj(
            TCon("Bool"), "Show", "Repr"
        )
        assert self.checked.query_binding_type("proj_cases", "omitted").body == TProj(
            TCon("Int"), "Omit", "Missing"
        )
        assert self.checked.query_binding_type("proj_cases", "cyc").body == TProj(
            TCon("Int"), "CycProj", "Loop"
        )
        depth_body = self.checked.query_binding_type("proj_cases", "depth_32").body
        valid_depth_body = False
        match depth_body:
            case TCon(name="Str") | TProj(trait_name="Step", assoc_name="Next"):
                valid_depth_body = True
            case _:
                valid_depth_body = False
        assert valid_depth_body
        poly_s = self.checked.query_binding_type("proj_cases", "poly_tvar")
        assert poly_s.quantified == ("t0",)

    def test_structured_impl_heads_and_record_proj_unification(self) -> None:
        mod = ModuleDef(
            module_id="struct_heads",
            type_decls=("Pair",),
            traits=(
                TraitDef("BaseP", "a", assoc_types=("Out",)),
                TraitDef("FunT", "a", methods=(MethodSig("f", (), TCon("Int")),)),
                TraitDef(
                    "RecT",
                    "a",
                    methods=(
                        MethodSig(
                            "r",
                            (TRecord((("y", TCon("Bool")), ("x", TVar("b")))),),
                            TCon("Int"),
                        ),
                    ),
                ),
                TraitDef(
                    "ProjHead",
                    "a",
                    methods=(
                        MethodSig("p", (TProj(TVar("b"), "BaseP", "Out"),), TCon("Int")),
                    ),
                ),
                TraitDef(
                    "Helper",
                    "a",
                    methods=(
                        MethodSig("mk_proj", (), TProj(TCon("Bool"), "BaseP", "Out")),
                        MethodSig("mk_same", (), TCon("Pair", (TCon("Int"), TCon("Int")))),
                    ),
                ),
                TraitDef("SamePair", "a", methods=(MethodSig("sp", (), TCon("Bool")),)),
            ),
            impls=(
                TraitImpl("FunT", TFun(TVar("a"), TVar("b"))),
                TraitImpl("RecT", TRecord((("x", TVar("a")), ("y", TCon("Bool"))))),
                TraitImpl("ProjHead", TProj(TCon("Bool"), "BaseP", "Out")),
                TraitImpl("Helper", TCon("Int")),
                TraitImpl("SamePair", TCon("Pair", (TVar("a"), TVar("a")))),
            ),
            bindings=(
                BindingDef("fun_call", TraitMethodCall("FunT", "f", Lam("x", Var("x")))),
                BindingDef(
                    "rec_call",
                    TraitMethodCall(
                        "RecT",
                        "r",
                        Record((("x", Lit("Int")), ("y", Lit("Bool")))),
                        (Record((("x", Lit("Int")), ("y", Lit("Bool")))),),
                    ),
                ),
                BindingDef(
                    "proj_call",
                    TraitMethodCall(
                        "ProjHead",
                        "p",
                        TraitMethodCall("Helper", "mk_proj", Lit("Int")),
                        (TraitMethodCall("Helper", "mk_proj", Lit("Int")),),
                    ),
                ),
                BindingDef(
                    "pair_call",
                    TraitMethodCall(
                        "SamePair",
                        "sp",
                        TraitMethodCall("Helper", "mk_same", Lit("Int")),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.check_workspace()
        assert self.checked.query_binding_type("struct_heads", "pair_call").body == TCon("Bool")

    def test_trait_method_args_bounds_and_supertrait_subsumption(self) -> None:
        mod = ModuleDef(
            module_id="bounds_sub",
            type_decls=("Box",),
            traits=(
                TraitDef(
                    name="Eq",
                    type_param="a",
                    methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
                ),
                TraitDef(
                    name="Ord",
                    type_param="a",
                    supertraits=("Eq",),
                    methods=(MethodSig("cmp", (TVar("a"), TVar("b")), TCon("Int")),),
                ),
                TraitDef(
                    name="MkBox",
                    type_param="a",
                    methods=(MethodSig("box", (), TCon("Box", (TVar("a"),))),),
                ),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Ord", TCon("Int")),
                TraitImpl(
                    "Eq",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Eq", TVar("a")),),
                ),
                TraitImpl(
                    "Ord",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Ord", TVar("a")),),
                ),
                TraitImpl("MkBox", TVar("a")),
            ),
            bindings=(
                BindingDef(
                    "box_cmp",
                    TraitMethodCall(
                        "Ord",
                        "cmp",
                        TraitMethodCall("MkBox", "box", Lit("Int")),
                        (TraitMethodCall("MkBox", "box", Lit("Int")), Lit("Str")),
                    ),
                ),
                BindingDef(
                    "subsumed",
                    Lam(
                        "x",
                        Record(
                            (
                                ("a", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),))),
                                ("b", TraitMethodCall("Ord", "cmp", Var("x"), (Var("x"), Lit("Int")))),
                                ("c", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),))),
                            )
                        ),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.check_workspace()
        sub_s = self.checked.query_binding_type("bounds_sub", "subsumed")
        assert sub_s.constraints == (TraitConstraint("Ord", TVar("t0")),)
        resolved_ord = self.checked.resolve_trait_impl(
            "bounds_sub", "Ord", TCon("Box", (TCon("Int"),))
        )
        assert resolved_ord.trait_name == "Ord"

    def test_diamond_imports_and_subtrait_before_supertrait(self) -> None:
        a = ModuleDef(
            module_id="a",
            type_decls=("Box",),
            traits=(
                TraitDef(
                    name="Sub",
                    type_param="a",
                    supertraits=("Eq",),
                    methods=(MethodSig("sub_m", (), TCon("Bool")),),
                ),
                TraitDef(
                    name="Eq",
                    type_param="a",
                    methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
                ),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Sub", TCon("Int")),
                TraitImpl(
                    "Eq",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Eq", TVar("a")),),
                ),
                TraitImpl(
                    "Sub",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Sub", TVar("a")),),
                ),
            ),
            bindings=(BindingDef("a_val", Lit("Int")),),
        )
        b = ModuleDef(
            module_id="b",
            imports=("a",),
            traits=(
                TraitDef(
                    name="Ord",
                    type_param="a",
                    supertraits=("Eq",),
                    methods=(MethodSig("cmp", (), TCon("Int")),),
                ),
            ),
            impls=(TraitImpl("Ord", TCon("Int")),),
            bindings=(BindingDef("b_val", TraitMethodCall("Ord", "cmp", Var("a.a_val"))),),
        )
        c = ModuleDef(
            module_id="c",
            imports=("a",),
            traits=(TraitDef("Show", "a", methods=(MethodSig("show", (), TCon("Str")),)),),
            impls=(TraitImpl("Show", TCon("Int")),),
            bindings=(BindingDef("c_val", TraitMethodCall("Show", "show", Var("a.a_val"))),),
        )
        d = ModuleDef(
            module_id="d",
            imports=("b", "c"),
            bindings=(
                BindingDef(
                    "d_val",
                    Record((("b", Var("b_val")), ("c", Var("c_val")))),
                ),
            ),
        )
        rep = self.checked.apply_workspace_batch((a, b, c, d), ())
        assert set(rep.checked_modules) == {"a", "b", "c", "d"}
        assert self.checked.query_binding_type("d", "d_val").body == TRecord(
            (("b", TCon("Int")), ("c", TCon("Str")))
        )

    def test_let_polymorphism_constraint_partitioning_and_non_value(self) -> None:
        mod = ModuleDef(
            module_id="let_poly",
            traits=(
                TraitDef(
                    name="Eq",
                    type_param="a",
                    methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
                ),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int")),
                TraitImpl("Eq", TCon("Bool")),
            ),
            bindings=(
                BindingDef(
                    "non_val_let",
                    Lam("x", Let("y", App(Lam("z", Var("z")), Var("x")), Var("y"))),
                ),
                BindingDef(
                    "val_captures_constraint",
                    Let(
                        "f",
                        Lam("x", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),))),
                        Record((("i", App(Var("f"), Lit("Int"))), ("b", App(Var("f"), Lit("Bool"))))),
                    ),
                ),
                BindingDef(
                    "nested_floats_to_outer",
                    Lam(
                        "x",
                        Let(
                            "f",
                            Lam("y", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),))),
                            App(Var("f"), Lit("Int")),
                        ),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.check_workspace()
        floated = self.checked.query_binding_type("let_poly", "nested_floats_to_outer")
        assert floated.constraints == (TraitConstraint("Eq", TVar("t0")),)

    def test_dup_record_expr_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_rec_expr",
            bindings=(BindingDef("r", Record((("x", Lit("Int")), ("x", Lit("Bool"))))),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_dup_trecord_method_param_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_param",
            traits=(
                TraitDef(
                    "T",
                    "a",
                    methods=(
                        MethodSig(
                            "m",
                            (TRecord((("x", TCon("Int")), ("x", TCon("Bool")))),),
                            TCon("Int"),
                        ),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_dup_trecord_method_ret_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_ret",
            traits=(
                TraitDef(
                    "T",
                    "a",
                    methods=(MethodSig("m", (), TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_dup_trecord_impl_head_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_head",
            traits=(TraitDef("T", "a"),),
            impls=(TraitImpl("T", TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_dup_trecord_impl_bound_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_bound",
            traits=(TraitDef("T", "a"),),
            impls=(
                TraitImpl(
                    "T",
                    TCon("Int"),
                    bounds=(
                        TraitConstraint("T", TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_dup_trecord_assoc_binding_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_assoc_rec",
            traits=(TraitDef("T", "a", assoc_types=("A",)),),
            impls=(
                TraitImpl(
                    "T",
                    TCon("Int"),
                    assoc_bindings=(("A", TRecord((("x", TCon("Int")), ("x", TCon("Bool"))))),),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_occurs_left_raises(self) -> None:
        mod = ModuleDef(
            module_id="occurs_l",
            bindings=(BindingDef("inf", Lam("x", App(Var("x"), Var("x")))),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_occurs_right_raises(self) -> None:
        mod = ModuleDef(
            module_id="occurs_r",
            traits=(TraitDef("T", "a", methods=(MethodSig("m", (TVar("a"),), TCon("Int")),)),),
            bindings=(
                BindingDef(
                    "inf",
                    Lam("x", TraitMethodCall("T", "m", Var("x"), (Lam("y", Var("x")),))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_bad_lit_raises(self) -> None:
        mod = ModuleDef(module_id="bad_lit", bindings=(BindingDef("x", Lit("Float")),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unbound_var_raises(self) -> None:
        mod = ModuleDef(module_id="bad_var", bindings=(BindingDef("x", Var("missing")),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unimported_qualified_var_raises(self) -> None:
        mod = ModuleDef(module_id="bad_qvar", bindings=(BindingDef("x", Var("other.x")),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_missing_qualified_binding_raises(self) -> None:
        base = _sample_base_module()
        client = ModuleDef(
            module_id="bad_qbind",
            imports=("base",),
            bindings=(BindingDef("x", Var("base.nope")),),
        )
        self.checked.register_module(base)
        self.checked.register_module(client)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_bad_field_access_missing_field_raises(self) -> None:
        mod = ModuleDef(
            module_id="bad_field",
            bindings=(BindingDef("x", FieldAccess(Record((("a", Lit("Int")),)), "b")),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_bad_field_access_non_record_raises(self) -> None:
        mod = ModuleDef(
            module_id="bad_nonrec",
            bindings=(BindingDef("x", FieldAccess(Lit("Int"), "a")),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_trait_method_arity_mismatch_raises(self) -> None:
        base = _sample_base_module()
        client = ModuleDef(
            module_id="bad_arity",
            imports=("base",),
            bindings=(BindingDef("x", TraitMethodCall("Show", "show", Lit("Int"), (Lit("Int"),))),),
        )
        self.checked.register_module(base)
        self.checked.register_module(client)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_record_field_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="rec_mis",
            traits=(
                TraitDef(
                    "R",
                    "a",
                    methods=(MethodSig("m", (TRecord((("x", TCon("Int")),)),), TCon("Int")),),
                ),
            ),
            impls=(TraitImpl("R", TCon("Int")),),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall("R", "m", Lit("Int"), (Record((("y", Lit("Int")),)),)),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_tproj_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="proj_mis",
            traits=(
                TraitDef("P1", "a", assoc_types=("A",)),
                TraitDef("P2", "a", assoc_types=("A",)),
                TraitDef(
                    "Take",
                    "a",
                    methods=(MethodSig("take", (TProj(TCon("Bool"), "P1", "A"),), TCon("Int")),),
                ),
                TraitDef(
                    "Give",
                    "a",
                    methods=(MethodSig("give", (), TProj(TCon("Bool"), "P2", "A")),),
                ),
            ),
            impls=(TraitImpl("Take", TCon("Int")), TraitImpl("Give", TCon("Int"))),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall(
                        "Take",
                        "take",
                        Lit("Int"),
                        (TraitMethodCall("Give", "give", Lit("Int")),),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_dup_trait_in_module_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_trait",
            traits=(TraitDef("T", "a"), TraitDef("T", "b")),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_conflicting_trait_across_modules_raises(self) -> None:
        a = ModuleDef(module_id="a", traits=(TraitDef("T", "a"),))
        b = ModuleDef(module_id="b", imports=("a",), traits=(TraitDef("T", "b"),))
        self.checked.register_module(a)
        self.checked.register_module(b)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unknown_supertrait_raises(self) -> None:
        mod = ModuleDef(module_id="unk_sup", traits=(TraitDef("T", "a", supertraits=("Missing",)),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unknown_impl_trait_raises(self) -> None:
        mod = ModuleDef(module_id="unk_impl_tr", impls=(TraitImpl("Missing", TCon("Int")),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unknown_trait_method_call_trait_raises(self) -> None:
        mod = ModuleDef(
            module_id="unk_call_tr",
            bindings=(BindingDef("x", TraitMethodCall("Missing", "m", Lit("Int"))),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unknown_trait_method_call_method_raises(self) -> None:
        base = _sample_base_module()
        client = ModuleDef(
            module_id="unk_call_m",
            imports=("base",),
            bindings=(BindingDef("x", TraitMethodCall("Show", "nope", Lit("Int"))),),
        )
        self.checked.register_module(base)
        self.checked.register_module(client)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unmatched_concrete_target_raises(self) -> None:
        base = _sample_base_module()
        client = ModuleDef(
            module_id="unmatched_tgt",
            imports=("base",),
            bindings=(BindingDef("x", TraitMethodCall("Show", "show", Lit("Bool"))),),
        )
        self.checked.register_module(base)
        self.checked.register_module(client)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_dup_trait_method_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_m",
            traits=(
                TraitDef(
                    "T",
                    "a",
                    methods=(MethodSig("m", (), TCon("Int")), MethodSig("m", (), TCon("Str"))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_dup_trait_assoc_type_raises(self) -> None:
        mod = ModuleDef(
            module_id="dup_assoc",
            traits=(TraitDef("T", "a", assoc_types=("A", "A")),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_supertrait_cycle_raises(self) -> None:
        mod = ModuleDef(
            module_id="sup_cyc",
            traits=(
                TraitDef("A", "a", supertraits=("B",)),
                TraitDef("B", "a", supertraits=("A",)),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_overlapping_impl_heads_raises(self) -> None:
        mod = ModuleDef(
            module_id="overlap",
            type_decls=("Box",),
            traits=(TraitDef("T", "a"),),
            impls=(
                TraitImpl("T", TCon("Box", (TVar("a"),))),
                TraitImpl("T", TCon("Box", (TCon("Int"),))),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_missing_supertrait_impl_raises(self) -> None:
        mod = ModuleDef(
            module_id="miss_sup_impl",
            traits=(
                TraitDef("Eq", "a"),
                TraitDef("Ord", "a", supertraits=("Eq",)),
            ),
            impls=(TraitImpl("Ord", TCon("Int")),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unentailed_supertrait_bound_raises(self) -> None:
        mod = ModuleDef(
            module_id="unentailed_bound",
            type_decls=("Box",),
            traits=(
                TraitDef("Eq", "a"),
                TraitDef("Ord", "a", supertraits=("Eq",)),
            ),
            impls=(
                TraitImpl(
                    "Eq",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Eq", TVar("a")),),
                ),
                TraitImpl("Ord", TCon("Box", (TVar("a"),)), bounds=()),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_cyclic_bound_discharge_raises(self) -> None:
        mod = ModuleDef(
            module_id="cyc_bound",
            type_decls=("Box",),
            traits=(
                TraitDef("Cyc", "a", methods=(MethodSig("m", (), TCon("Int")),)),
                TraitDef("MkBox", "a", methods=(MethodSig("box", (), TCon("Box", (TVar("a"),))),)),
            ),
            impls=(
                TraitImpl("MkBox", TVar("a")),
                TraitImpl(
                    "Cyc",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Cyc", TCon("Box", (TVar("a"),))),),
                ),
            ),
            bindings=(
                BindingDef(
                    "run",
                    TraitMethodCall("Cyc", "m", TraitMethodCall("MkBox", "box", Lit("Int"))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_depth_exceeded_32_bound_discharge_raises(self) -> None:
        expr: Expr = Lit("Int")
        for _ in range(34):
            expr = TraitMethodCall("MkBox", "box", expr)
        mod = ModuleDef(
            module_id="deep_bound",
            type_decls=("Box",),
            traits=(
                TraitDef("Deep", "a", methods=(MethodSig("m", (), TCon("Int")),)),
                TraitDef("MkBox", "a", methods=(MethodSig("box", (), TCon("Box", (TVar("a"),))),)),
            ),
            impls=(
                TraitImpl("MkBox", TVar("a")),
                TraitImpl("Deep", TCon("Int")),
                TraitImpl(
                    "Deep",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Deep", TVar("a")),),
                ),
            ),
            bindings=(BindingDef("run", TraitMethodCall("Deep", "m", expr)),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_value_restriction_expansive_binding_raises(self) -> None:
        mod = ModuleDef(
            module_id="val_restr",
            bindings=(BindingDef("poly", App(Lam("x", Var("x")), Lam("y", Var("y")))),),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_scc_ambiguity_let_binding_raises(self) -> None:
        mod = ModuleDef(
            module_id="ambig_let",
            traits=(TraitDef("D", "a", methods=(MethodSig("d", (), TCon("Int")),)),),
            bindings=(
                BindingDef(
                    "x",
                    Let(
                        "v",
                        Lam(
                            "z",
                            App(
                                Lam("u", Var("z")),
                                Lam("w", TraitMethodCall("D", "d", Var("w"))),
                            ),
                        ),
                        Lit("Int"),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_scc_ambiguity_top_level_scc_raises(self) -> None:
        mod = ModuleDef(
            module_id="ambig_scc",
            traits=(TraitDef("D", "a", methods=(MethodSig("d", (), TCon("Int")),)),),
            bindings=(
                BindingDef(
                    "even",
                    Lam(
                        "n",
                        App(
                            Lam("u", App(Var("odd"), Var("n"))),
                            Lam("w", TraitMethodCall("D", "d", Var("w"))),
                        ),
                    ),
                ),
                BindingDef("odd", Lam("n", App(Var("even"), Var("n")))),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_scc_ambiguity_single_top_level_raises(self) -> None:
        mod = ModuleDef(
            module_id="ambig_single",
            traits=(TraitDef("D", "a", methods=(MethodSig("d", (), TCon("Int")),)),),
            bindings=(
                BindingDef(
                    "x",
                    App(Lam("u", Lit("Int")), Lam("w", TraitMethodCall("D", "d", Var("w")))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unknown_bound_trait_raises(self) -> None:
        mod = ModuleDef(
            module_id="unk_bound_tr",
            traits=(TraitDef("T", "a"),),
            impls=(
                TraitImpl(
                    "T",
                    TCon("Int"),
                    bounds=(TraitConstraint("Missing", TVar("a")),),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_malformed_dotted_var_raises(self) -> None:
        mod = ModuleDef(module_id="bad_dot", bindings=(BindingDef("x", Var("a.b.c")),))
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_unentailed_residual_supertrait_bound_raises(self) -> None:
        mod = ModuleDef(
            module_id="unentailed_res",
            type_decls=("Box",),
            traits=(
                TraitDef("Tag", "a"),
                TraitDef("Eq", "a"),
                TraitDef("Ord", "a", supertraits=("Eq",)),
            ),
            impls=(
                TraitImpl(
                    "Tag",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Tag", TVar("a")),),
                ),
                TraitImpl(
                    "Eq",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Tag", TCon("Box", (TVar("a"),))),),
                ),
                TraitImpl("Ord", TCon("Box", (TVar("a"),)), bounds=()),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_repeated_tvar_head_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="rep_tvar_mis",
            type_decls=("Pair",),
            traits=(
                TraitDef("SamePair", "a", methods=(MethodSig("sp", (), TCon("Bool")),)),
                TraitDef(
                    "MkPair",
                    "a",
                    methods=(MethodSig("mk_diff", (), TCon("Pair", (TCon("Int"), TCon("Bool")))),),
                ),
            ),
            impls=(
                TraitImpl("SamePair", TCon("Pair", (TVar("a"), TVar("a")))),
                TraitImpl("MkPair", TCon("Int")),
            ),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall(
                        "SamePair",
                        "sp",
                        TraitMethodCall("MkPair", "mk_diff", Lit("Int")),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_conflicting_traits_from_distinct_direct_imports_raises(self) -> None:
        a = ModuleDef(module_id="a", traits=(TraitDef("T", "a"),))
        b = ModuleDef(module_id="b", traits=(TraitDef("T", "b"),))
        c = ModuleDef(module_id="c", imports=("a", "b"))
        self.checked.register_module(a)
        self.checked.register_module(b)
        self.checked.register_module(c)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_tfun_impl_head_param_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="tfun_mis",
            traits=(
                TraitDef("FunT", "a", methods=(MethodSig("f", (), TCon("Int")),)),
                TraitDef(
                    "MkFun",
                    "a",
                    methods=(MethodSig("mk", (), TFun(TCon("Str"), TCon("Bool"))),),
                ),
            ),
            impls=(
                TraitImpl("FunT", TFun(TCon("Int"), TCon("Bool"))),
                TraitImpl("MkFun", TCon("Int")),
            ),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall("FunT", "f", TraitMethodCall("MkFun", "mk", Lit("Int"))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_trecord_impl_head_arity_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="trec_arity_mis",
            traits=(TraitDef("RecT", "a", methods=(MethodSig("r", (), TCon("Int")),)),),
            impls=(TraitImpl("RecT", TRecord((("x", TCon("Int")), ("y", TCon("Bool"))))),),
            bindings=(
                BindingDef("bad", TraitMethodCall("RecT", "r", Record((("x", Lit("Int")),)))),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_trecord_impl_head_field_name_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="trec_name_mis",
            traits=(TraitDef("RecT", "a", methods=(MethodSig("r", (), TCon("Int")),)),),
            impls=(TraitImpl("RecT", TRecord((("x", TCon("Int")), ("y", TCon("Bool"))))),),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall(
                        "RecT",
                        "r",
                        Record((("x", Lit("Int")), ("z", Lit("Bool")))),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_trecord_impl_head_field_type_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="trec_type_mis",
            traits=(TraitDef("RecT", "a", methods=(MethodSig("r", (), TCon("Int")),)),),
            impls=(TraitImpl("RecT", TRecord((("x", TCon("Int")), ("y", TCon("Bool"))))),),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall(
                        "RecT",
                        "r",
                        Record((("x", Lit("Str")), ("y", Lit("Bool")))),
                    ),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_tproj_impl_head_trait_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="tproj_tr_mis",
            traits=(
                TraitDef("BaseP", "a", assoc_types=("Out",)),
                TraitDef("OtherP", "a", assoc_types=("Out",)),
                TraitDef("ProjHead", "a", methods=(MethodSig("p", (), TCon("Int")),)),
                TraitDef(
                    "MkProj",
                    "a",
                    methods=(MethodSig("mk", (), TProj(TCon("Bool"), "OtherP", "Out")),),
                ),
            ),
            impls=(
                TraitImpl("ProjHead", TProj(TCon("Bool"), "BaseP", "Out")),
                TraitImpl("MkProj", TCon("Int")),
            ),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall("ProjHead", "p", TraitMethodCall("MkProj", "mk", Lit("Int"))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_tproj_impl_head_assoc_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="tproj_as_mis",
            traits=(
                TraitDef("BaseP", "a", assoc_types=("Out", "Alt")),
                TraitDef("ProjHead", "a", methods=(MethodSig("p", (), TCon("Int")),)),
                TraitDef(
                    "MkProj",
                    "a",
                    methods=(MethodSig("mk", (), TProj(TCon("Bool"), "BaseP", "Alt")),),
                ),
            ),
            impls=(
                TraitImpl("ProjHead", TProj(TCon("Bool"), "BaseP", "Out")),
                TraitImpl("MkProj", TCon("Int")),
            ),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall("ProjHead", "p", TraitMethodCall("MkProj", "mk", Lit("Int"))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

    def test_tproj_impl_head_target_mismatch_raises(self) -> None:
        mod = ModuleDef(
            module_id="tproj_tgt_mis",
            traits=(
                TraitDef("BaseP", "a", assoc_types=("Out",)),
                TraitDef("ProjHead", "a", methods=(MethodSig("p", (), TCon("Int")),)),
                TraitDef(
                    "MkProj",
                    "a",
                    methods=(MethodSig("mk", (), TProj(TCon("Str"), "BaseP", "Out")),),
                ),
            ),
            impls=(
                TraitImpl("ProjHead", TProj(TCon("Bool"), "BaseP", "Out")),
                TraitImpl("MkProj", TCon("Int")),
            ),
            bindings=(
                BindingDef(
                    "bad",
                    TraitMethodCall("ProjHead", "p", TraitMethodCall("MkProj", "mk", Lit("Int"))),
                ),
            ),
        )
        self.checked.register_module(mod)
        self.checked.violating(TypeCheckError).check_workspace()

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:54:22Z
# LAST_CHANGED: 2026-11-30T21:52:59Z
# CHANGES:
# - [2026-11-30T21:25:43Z] [kind:new] [Lines: 3, 6-13, 15-18, 20-127, 132-134, 138-165, 170, 174-550] [Scope: TypeLinkerImplStateMachine,make_sut,TypeLinkerImplFuzzTest,TestTypeLinkerImplReal] Delta: Implement TypeLinkerImplStateMachine, make_sut, TypeLinkerImplFuzzTest, and TestTypeLinkerImplReal for TypeLinkerImpl. | Why: Verify TypeLinkerImpl contracts, invariants, early cutoff, atomicity, and error guards against real SUT.
# - [2026-11-30T21:31:44Z] [kind:fix] [Lines: 128-131, 135-137, 166-169, 171-173] [Scope: _all_checked_coherent] Delta: Enforce direct-import TraitDef visibility in _all_checked_coherent. | Why: Align coherence invariant check with updated direct-import TraitDef visibility in type_link_pretense.py.
# - [2026-11-30T21:44:49Z] [kind:fix] [Lines: 19, 551-662, 671-686, 688-695, 697-815, 820-1473] [Scope: TestTypeLinkerImplReal] Delta: Add TestTypeLinkerImplReal scenarios for all 15 pretense_coverage feedback facets. | Why: Exercise unreduced TProj, bounded depth 32, structured heads, diamond DAG, let partitioning, batch upsert, and all TypeCheckError branches.
# - [2026-11-30T21:49:15Z] [kind:fix] [Lines: 663-670, 687, 696] [Scope: TestTypeLinkerImplReal] Delta: Relax uncontracted TProj depth residual assertion and fix RecT/ProjHead method type_param variables. | Why: Resolve pretense_qa feedback on overspecified TProj depth residual equality and untypable RecT/ProjHead method fixtures.
# - [2026-11-30T21:52:59Z] [kind:fix] [Lines: 816-819, 1474-1636] [Scope: TestTypeLinkerImplReal] Delta: Add structured impl head mismatch tests, conflicting direct-import trait test, and multi-trait resolve_trait_impl call. | Why: Resolve all three remaining pretense_coverage feedback items in TestTypeLinkerImplReal.
# PRETENSE_COVERAGE_AUDIT: 2026-11-30T21:54:22Z
# PRETENSE_QA_AUDIT: 2026-11-30T21:53:50Z
# PRE_REQ_AUDIT: 2026-11-30T21:53:16Z
# --- END AUTOFAB METADATA ---


# === File: type_link_pretense.py ===
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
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
from type_link_gemini_flash_4.parts.type_link.lib.type_link import (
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
    TraitConstraint,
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


# ==============================================================================
# PURE SPECIFICATION HELPERS (STATELESS TYPE CHECKING & COHERENCE ENGINE)
# ==============================================================================


class _FreshGen:
    """Deterministic fresh type variable generator."""

    def __init__(self) -> None:
        self._counter = 0

    def fresh(self) -> TVar:
        idx = self._counter
        self._counter += 1
        return TVar(f"_t{idx}")


def _check_type_dup_fields(term: TypeTerm) -> Optional[str]:
    match term:
        case TVar():
            return None
        case TCon(args=args):
            for a in args:
                err = _check_type_dup_fields(a)
                if err is not None:
                    return err
            return None
        case TFun(param=p, ret=r):
            err = _check_type_dup_fields(p)
            if err is not None:
                return err
            return _check_type_dup_fields(r)
        case TRecord(fields=fields):
            seen: set[str] = set()
            for fname, fty in fields:
                if fname in seen:
                    return "duplicate_record_fields"
                seen.add(fname)
                err = _check_type_dup_fields(fty)
                if err is not None:
                    return err
            return None
        case TProj(target=tgt):
            return _check_type_dup_fields(tgt)
    return None


def _check_expr_dup_fields(expr: Expr) -> Optional[str]:
    match expr:
        case Var() | Lit():
            return None
        case Lam(body=body):
            return _check_expr_dup_fields(body)
        case App(func=func, arg=arg):
            err = _check_expr_dup_fields(func)
            if err is not None:
                return err
            return _check_expr_dup_fields(arg)
        case Let(value=val, body=body):
            err = _check_expr_dup_fields(val)
            if err is not None:
                return err
            return _check_expr_dup_fields(body)
        case Record(fields=fields):
            seen: set[str] = set()
            for fname, fexpr in fields:
                if fname in seen:
                    return "duplicate_record_fields"
                seen.add(fname)
                err = _check_expr_dup_fields(fexpr)
                if err is not None:
                    return err
            return None
        case FieldAccess(target=tgt):
            return _check_expr_dup_fields(tgt)
        case TraitMethodCall(receiver=recv, args=args):
            err = _check_expr_dup_fields(recv)
            if err is not None:
                return err
            for a in args:
                err = _check_expr_dup_fields(a)
                if err is not None:
                    return err
            return None
    return None


def _ftv_type(term: TypeTerm) -> set[str]:
    match term:
        case TVar(name=n):
            return {n}
        case TCon(args=args):
            res: set[str] = set()
            for a in args:
                res.update(_ftv_type(a))
            return res
        case TFun(param=p, ret=r):
            return _ftv_type(p) | _ftv_type(r)
        case TRecord(fields=fields):
            res_rec: set[str] = set()
            for _, fty in fields:
                res_rec.update(_ftv_type(fty))
            return res_rec
        case TProj(target=tgt):
            return _ftv_type(tgt)
    return set()


def _ftv_scheme(scheme: Scheme) -> set[str]:
    res = _ftv_type(scheme.body)
    for c in scheme.constraints:
        res.update(_ftv_type(c.target))
    return res - set(scheme.quantified)


def _subst_simultaneous(mapping: Mapping[str, TypeTerm], term: TypeTerm) -> TypeTerm:
    match term:
        case TVar(name=n):
            return mapping.get(n, term)
        case TCon(name=name, args=args):
            return TCon(name, tuple(_subst_simultaneous(mapping, a) for a in args))
        case TFun(param=p, ret=r):
            return TFun(_subst_simultaneous(mapping, p), _subst_simultaneous(mapping, r))
        case TRecord(fields=fields):
            return TRecord(tuple((k, _subst_simultaneous(mapping, v)) for k, v in fields))
        case TProj(target=tgt, trait_name=tr, assoc_name=assoc):
            return TProj(_subst_simultaneous(mapping, tgt), tr, assoc)
    return term


def _apply_subst(
    subst: Mapping[str, TypeTerm],
    term: TypeTerm,
    seen: frozenset[str] = frozenset(),
) -> TypeTerm:
    match term:
        case TVar(name=n):
            if n in subst and n not in seen:
                return _apply_subst(subst, subst[n], seen | {n})
            return term
        case TCon(name=name, args=args):
            return TCon(name, tuple(_apply_subst(subst, a, seen) for a in args))
        case TFun(param=p, ret=r):
            return TFun(_apply_subst(subst, p, seen), _apply_subst(subst, r, seen))
        case TRecord(fields=fields):
            return TRecord(tuple((k, _apply_subst(subst, v, seen)) for k, v in fields))
        case TProj(target=tgt, trait_name=tr, assoc_name=assoc):
            return TProj(_apply_subst(subst, tgt, seen), tr, assoc)
    return term


def _match_pattern(
    pattern: TypeTerm,
    target: TypeTerm,
    bindings: dict[str, TypeTerm],
) -> bool:
    match (pattern, target):
        case (TVar(name=n), _):
            if n in bindings:
                return bindings[n] == target
            bindings[n] = target
            return True
        case (TCon(name=n1, args=a1), TCon(name=n2, args=a2)):
            if n1 != n2 or len(a1) != len(a2):
                return False
            return all(_match_pattern(x, y, bindings) for x, y in zip(a1, a2))
        case (TFun(param=p1, ret=r1), TFun(param=p2, ret=r2)):
            return _match_pattern(p1, p2, bindings) and _match_pattern(r1, r2, bindings)
        case (TRecord(fields=f1), TRecord(fields=f2)):
            d1 = dict(f1)
            d2 = dict(f2)
            if set(d1.keys()) != set(d2.keys()):
                return False
            for k in sorted(d1.keys()):
                if not _match_pattern(d1[k], d2[k], bindings):
                    return False
            return True
        case (
            TProj(target=tgt1, trait_name=tr1, assoc_name=as1),
            TProj(target=tgt2, trait_name=tr2, assoc_name=as2),
        ):
            if tr1 != tr2 or as1 != as2:
                return False
            return _match_pattern(tgt1, tgt2, bindings)
        case _:
            return False


def _normalize_type(
    term: TypeTerm,
    subst: Mapping[str, TypeTerm],
    visible_impls: Sequence[TraitImpl],
    active_projs: frozenset[tuple[TypeTerm, str, str]] = frozenset(),
    depth: int = 0,
) -> TypeTerm:
    applied = _apply_subst(subst, term)
    match applied:
        case TVar():
            return applied
        case TCon(name=name, args=args):
            return TCon(
                name,
                tuple(_normalize_type(a, subst, visible_impls, active_projs, depth) for a in args),
            )
        case TFun(param=p, ret=r):
            return TFun(
                _normalize_type(p, subst, visible_impls, active_projs, depth),
                _normalize_type(r, subst, visible_impls, active_projs, depth),
            )
        case TRecord(fields=fields):
            return TRecord(
                tuple(
                    (k, _normalize_type(v, subst, visible_impls, active_projs, depth))
                    for k, v in fields
                )
            )
        case TProj(target=tgt, trait_name=tr, assoc_name=assoc):
            norm_tgt = _normalize_type(tgt, subst, visible_impls, active_projs, depth)
            key = (norm_tgt, tr, assoc)
            if key in active_projs or depth >= 32:
                return TProj(norm_tgt, tr, assoc)
            matched_impl: Optional[TraitImpl] = None
            matched_bindings: dict[str, TypeTerm] = {}
            for impl in visible_impls:
                if impl.trait_name != tr:
                    continue
                b: dict[str, TypeTerm] = {}
                if _match_pattern(impl.head, norm_tgt, b):
                    matched_impl = impl
                    matched_bindings = b
                    break
            if matched_impl is None:
                return TProj(norm_tgt, tr, assoc)
            assoc_map = dict(matched_impl.assoc_bindings)
            if assoc not in assoc_map:
                return TProj(norm_tgt, tr, assoc)
            rhs = _subst_simultaneous(matched_bindings, assoc_map[assoc])
            return _normalize_type(
                rhs,
                {},
                visible_impls,
                active_projs | {key},
                depth + 1,
            )
    return applied


def _unify(
    t1: TypeTerm,
    t2: TypeTerm,
    subst: dict[str, TypeTerm],
    visible_impls: Sequence[TraitImpl],
) -> Optional[str]:
    n1 = _normalize_type(t1, subst, visible_impls)
    n2 = _normalize_type(t2, subst, visible_impls)
    if n1 == n2:
        return None
    match (n1, n2):
        case (TVar(name=var_name), _):
            if var_name in _ftv_type(n2):
                return "type_error"
            subst[var_name] = n2
            return None
        case (_, TVar(name=var_name)):
            if var_name in _ftv_type(n1):
                return "type_error"
            subst[var_name] = n1
            return None
        case (TCon(name=c1, args=a1), TCon(name=c2, args=a2)):
            if c1 != c2 or len(a1) != len(a2):
                return "type_error"
            for x, y in zip(a1, a2):
                err = _unify(x, y, subst, visible_impls)
                if err is not None:
                    return err
            return None
        case (TFun(param=p1, ret=r1), TFun(param=p2, ret=r2)):
            err = _unify(p1, p2, subst, visible_impls)
            if err is not None:
                return err
            return _unify(r1, r2, subst, visible_impls)
        case (TRecord(fields=f1), TRecord(fields=f2)):
            err = _check_type_dup_fields(n1)
            if err is not None:
                return err
            err = _check_type_dup_fields(n2)
            if err is not None:
                return err
            d1 = dict(f1)
            d2 = dict(f2)
            if set(d1.keys()) != set(d2.keys()):
                return "type_error"
            for k in sorted(d1.keys()):
                err = _unify(d1[k], d2[k], subst, visible_impls)
                if err is not None:
                    return err
            return None
        case (
            TProj(target=tgt1, trait_name=tr1, assoc_name=as1),
            TProj(target=tgt2, trait_name=tr2, assoc_name=as2),
        ):
            if tr1 != tr2 or as1 != as2:
                return "type_error"
            return _unify(tgt1, tgt2, subst, visible_impls)
        case _:
            return "type_error"


def _freshen_term(
    term: TypeTerm,
    gen: _FreshGen,
) -> TypeTerm:
    names = _ftv_type(term)
    rename: dict[str, TypeTerm] = {n: gen.fresh() for n in sorted(names)}
    return _subst_simultaneous(rename, term)


def _terms_unify(t1: TypeTerm, t2: TypeTerm, visible_impls: Sequence[TraitImpl]) -> bool:
    gen = _FreshGen()
    f1 = _freshen_term(t1, gen)
    f2 = _freshen_term(t2, gen)
    subst: dict[str, TypeTerm] = {}
    return _unify(f1, f2, subst, visible_impls) is None


def _type_sort_key(term: TypeTerm) -> str:
    match term:
        case TVar(name=n):
            return f"0:{n}"
        case TCon(name=n, args=args):
            inner = ",".join(_type_sort_key(a) for a in args)
            return f"1:{n}({inner})"
        case TFun(param=p, ret=r):
            return f"2:({_type_sort_key(p)}->{_type_sort_key(r)})"
        case TRecord(fields=fields):
            inner = ",".join(f"{k}:{_type_sort_key(v)}" for k, v in sorted(fields))
            return f"3:{{{inner}}}"
        case TProj(target=tgt, trait_name=tr, assoc_name=assoc):
            return f"4:{_type_sort_key(tgt)}.{tr}::{assoc}"
    return "9"


def _record_field_key(item: tuple[str, TypeTerm]) -> str:
    return item[0]


def _sort_record_fields(term: TypeTerm) -> TypeTerm:
    match term:
        case TVar():
            return term
        case TCon(name=name, args=args):
            return TCon(name, tuple(_sort_record_fields(a) for a in args))
        case TFun(param=p, ret=r):
            return TFun(_sort_record_fields(p), _sort_record_fields(r))
        case TRecord(fields=fields):
            sorted_fields = tuple(
                sorted(
                    ((k, _sort_record_fields(v)) for k, v in fields),
                    key=_record_field_key,
                )
            )
            return TRecord(sorted_fields)
        case TProj(target=tgt, trait_name=tr, assoc_name=assoc):
            return TProj(_sort_record_fields(tgt), tr, assoc)
    return term


def _collect_tvars_ordered(term: TypeTerm, allowed: set[str], out: list[str], seen: set[str]) -> None:
    match term:
        case TVar(name=n):
            if n in allowed and n not in seen:
                seen.add(n)
                out.append(n)
        case TCon(args=args):
            for a in args:
                _collect_tvars_ordered(a, allowed, out, seen)
        case TFun(param=p, ret=r):
            _collect_tvars_ordered(p, allowed, out, seen)
            _collect_tvars_ordered(r, allowed, out, seen)
        case TRecord(fields=fields):
            for _, fty in sorted(fields, key=_record_field_key):
                _collect_tvars_ordered(fty, allowed, out, seen)
        case TProj(target=tgt):
            _collect_tvars_ordered(tgt, allowed, out, seen)


def _has_cycle_in_modules(modules: dict[str, ModuleDef]) -> bool:
    state: dict[str, int] = {}

    def dfs(mid: str) -> bool:
        st = state.get(mid, 0)
        if st == 1:
            return True
        if st == 2:
            return False
        state[mid] = 1
        mod = modules[mid]
        for imp in mod.imports:
            if imp in modules and dfs(imp):
                return True
        state[mid] = 2
        return False

    for mid in sorted(modules.keys()):
        if dfs(mid):
            return True
    return False


def _topo_sort_modules(modules: dict[str, ModuleDef]) -> list[str]:
    visited: set[str] = set()
    order: list[str] = []

    def dfs(mid: str) -> None:
        if mid in visited:
            return
        visited.add(mid)
        for imp in modules[mid].imports:
            if imp in modules:
                dfs(imp)
        order.append(mid)

    for mid in sorted(modules.keys()):
        dfs(mid)
    return order


def _transitive_closure_ids(modules: dict[str, ModuleDef], root_id: str) -> list[str]:
    visited: set[str] = set()
    order: list[str] = []

    def dfs(mid: str) -> None:
        if mid in visited:
            return
        visited.add(mid)
        if mid in modules:
            for imp in modules[mid].imports:
                dfs(imp)
            order.append(mid)

    dfs(root_id)
    return order


def _transitive_dependents(modules: dict[str, ModuleDef], root_id: str) -> set[str]:
    reverse_deps: dict[str, set[str]] = {mid: set() for mid in modules}
    for mid, mod in modules.items():
        for imp in mod.imports:
            if imp in reverse_deps:
                reverse_deps[imp].add(mid)
    res: set[str] = set()
    stack = [root_id]
    while stack:
        cur = stack.pop()
        if cur in res:
            continue
        res.add(cur)
        for dep in sorted(reverse_deps.get(cur, set())):
            if dep not in res:
                stack.append(dep)
    return res


def _is_syntactic_value(expr: Expr) -> bool:
    match expr:
        case Var() | Lit() | Lam():
            return True
        case Record(fields=fields):
            return all(_is_syntactic_value(e) for _, e in fields)
        case Let(value=val, body=body):
            return _is_syntactic_value(val) and _is_syntactic_value(body)
        case _:
            return False


def _collect_free_vars_expr(expr: Expr, bound: frozenset[str]) -> set[str]:
    match expr:
        case Var(name=name):
            if "." in name or name in bound:
                return set()
            return {name}
        case Lit():
            return set()
        case Lam(param=param, body=body):
            return _collect_free_vars_expr(body, bound | {param})
        case App(func=func, arg=arg):
            return _collect_free_vars_expr(func, bound) | _collect_free_vars_expr(arg, bound)
        case Let(name=name, value=val, body=body):
            return _collect_free_vars_expr(val, bound) | _collect_free_vars_expr(body, bound | {name})
        case Record(fields=fields):
            res: set[str] = set()
            for _, fexpr in fields:
                res.update(_collect_free_vars_expr(fexpr, bound))
            return res
        case FieldAccess(target=tgt):
            return _collect_free_vars_expr(tgt, bound)
        case TraitMethodCall(receiver=recv, args=args):
            res_t = _collect_free_vars_expr(recv, bound)
            for a in args:
                res_t.update(_collect_free_vars_expr(a, bound))
            return res_t
    return set()


def _tarjan_scc_bindings(bindings: tuple[BindingDef, ...]) -> list[list[BindingDef]]:
    if not bindings:
        return []
    name_to_idx: dict[str, int] = {b.name: i for i, b in enumerate(bindings)}
    deps: dict[int, list[int]] = {}
    for i, b in enumerate(bindings):
        fvs = _collect_free_vars_expr(b.expr, frozenset())
        d_idxs = sorted({name_to_idx[fv] for fv in fvs if fv in name_to_idx})
        deps[i] = d_idxs

    index_counter = 0
    indices: dict[int, int] = {}
    lowlink: dict[int, int] = {}
    stack: list[int] = []
    on_stack: set[int] = set()
    sccs: list[list[BindingDef]] = []

    def strongconnect(v: int) -> None:
        nonlocal index_counter
        indices[v] = index_counter
        lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)

        for w in deps[v]:
            if w not in indices:
                strongconnect(w)
                if lowlink[w] < lowlink[v]:
                    lowlink[v] = lowlink[w]
            elif w in on_stack:
                if indices[w] < lowlink[v]:
                    lowlink[v] = indices[w]

        if lowlink[v] == indices[v]:
            comp_idxs: list[int] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp_idxs.append(w)
                if w == v:
                    break
            comp_idxs.sort()
            sccs.append([bindings[idx] for idx in comp_idxs])

    for i in range(len(bindings)):
        if i not in indices:
            strongconnect(i)
    return sccs


def _supertrait_closure(
    constraints: Sequence[TraitConstraint],
    visible_traits: dict[str, TraitDef],
) -> set[tuple[str, TypeTerm]]:
    closure: set[tuple[str, TypeTerm]] = set()
    stack: list[tuple[str, TypeTerm]] = [(c.trait_name, c.target) for c in constraints]
    while stack:
        tr, tgt = stack.pop()
        if (tr, tgt) in closure:
            continue
        closure.add((tr, tgt))
        tdef = visible_traits.get(tr)
        if tdef is not None:
            for sup in tdef.supertraits:
                if (sup, tgt) not in closure:
                    stack.append((sup, tgt))
    return closure


def _reduce_constraint(
    c: TraitConstraint,
    subst: Mapping[str, TypeTerm],
    visible_traits: dict[str, TraitDef],
    visible_impls: Sequence[TraitImpl],
    active: frozenset[tuple[str, TypeTerm]] = frozenset(),
    depth: int = 0,
) -> tuple[list[TraitConstraint], Optional[str]]:
    if depth > 32:
        return [], "cyclic_bound_discharge"
    norm_tgt = _normalize_type(c.target, subst, visible_impls)
    if c.trait_name not in visible_traits:
        return [], "coherence_error"
    match norm_tgt:
        case TVar():
            return [TraitConstraint(c.trait_name, norm_tgt)], None
        case _:
            key = (c.trait_name, norm_tgt)
            if key in active:
                return [], "cyclic_bound_discharge"
            matched_impl: Optional[TraitImpl] = None
            matched_bindings: dict[str, TypeTerm] = {}
            for impl in visible_impls:
                if impl.trait_name != c.trait_name:
                    continue
                b: dict[str, TypeTerm] = {}
                if _match_pattern(impl.head, norm_tgt, b):
                    matched_impl = impl
                    matched_bindings = b
                    break
            if matched_impl is None:
                return [], "coherence_error"
            res: list[TraitConstraint] = []
            new_active = active | {key}
            for bound in matched_impl.bounds:
                inst_tgt = _subst_simultaneous(matched_bindings, bound.target)
                sub_res, err = _reduce_constraint(
                    TraitConstraint(bound.trait_name, inst_tgt),
                    {},
                    visible_traits,
                    visible_impls,
                    new_active,
                    depth + 1,
                )
                if err is not None:
                    return [], err
                res.extend(sub_res)
            return res, None


def _direct_module_traits(mod: ModuleDef, all_modules: dict[str, ModuleDef]) -> dict[str, TraitDef]:
    direct: dict[str, TraitDef] = {}
    for t in mod.traits:
        direct[t.name] = t
    for imp in mod.imports:
        if imp in all_modules:
            for t in all_modules[imp].traits:
                if t.name not in direct:
                    direct[t.name] = t
    return direct


def _validate_traits_and_impls(
    mod: ModuleDef,
    all_modules: dict[str, ModuleDef],
) -> tuple[Optional[tuple[dict[str, TraitDef], dict[str, TraitDef], list[TraitImpl]]], Optional[str]]:
    closure_ids = _transitive_closure_ids(all_modules, mod.module_id)
    closure_mods = [all_modules[cid] for cid in closure_ids]
    visible_traits: dict[str, TraitDef] = {}
    for cm in closure_mods:
        for td in cm.traits:
            if td.name in visible_traits:
                return None, "orphan_overlap_supertrait"
            visible_traits[td.name] = td

    direct_traits = _direct_module_traits(mod, all_modules)

    for cm in closure_mods:
        cm_direct_traits = _direct_module_traits(cm, all_modules)
        for td in cm.traits:
            for sup in td.supertraits:
                if sup not in cm_direct_traits:
                    return None, "coherence_error"

    for td in visible_traits.values():
        mnames: set[str] = set()
        for ms in td.methods:
            if ms.name in mnames:
                return None, "orphan_overlap_supertrait"
            mnames.add(ms.name)
            for p in ms.params:
                err = _check_type_dup_fields(p)
                if err is not None:
                    return None, err
            err = _check_type_dup_fields(ms.ret)
            if err is not None:
                return None, err
        anames: set[str] = set()
        for aname in td.assoc_types:
            if aname in anames:
                return None, "orphan_overlap_supertrait"
            anames.add(aname)
        for sup in td.supertraits:
            if sup not in visible_traits:
                return None, "coherence_error"

    tr_state: dict[str, int] = {}

    def tr_dfs(tname: str) -> Optional[str]:
        st = tr_state.get(tname, 0)
        if st == 1:
            return "orphan_overlap_supertrait"
        if st == 2:
            return None
        tr_state[tname] = 1
        for sup in visible_traits[tname].supertraits:
            err = tr_dfs(sup)
            if err is not None:
                return err
        tr_state[tname] = 2
        return None

    for tname in sorted(visible_traits.keys()):
        err = tr_dfs(tname)
        if err is not None:
            return None, err

    visible_impls: list[TraitImpl] = []
    for cm in closure_mods:
        local_traits = {t.name for t in cm.traits}
        local_types = set(cm.type_decls)
        cm_direct_traits = _direct_module_traits(cm, all_modules)
        for impl in cm.impls:
            if impl.trait_name not in cm_direct_traits:
                return None, "coherence_error"
            err = _check_type_dup_fields(impl.head)
            if err is not None:
                return None, err
            for b in impl.bounds:
                if b.trait_name not in cm_direct_traits:
                    return None, "coherence_error"
                err = _check_type_dup_fields(b.target)
                if err is not None:
                    return None, err
            seen_assoc: set[str] = set()
            for aname, aty in impl.assoc_bindings:
                if aname in seen_assoc:
                    return None, "orphan_overlap_supertrait"
                seen_assoc.add(aname)
                err = _check_type_dup_fields(aty)
                if err is not None:
                    return None, err

            is_local_trait = impl.trait_name in local_traits
            is_local_tcon = False
            match impl.head:
                case TCon(name=hname):
                    is_local_tcon = hname in local_types
                case _:
                    is_local_tcon = False
            if not (is_local_trait or is_local_tcon):
                return None, "orphan_overlap_supertrait"
            visible_impls.append(impl)

    for i in range(len(visible_impls)):
        for j in range(i + 1, len(visible_impls)):
            if visible_impls[i].trait_name != visible_impls[j].trait_name:
                continue
            if _terms_unify(visible_impls[i].head, visible_impls[j].head, visible_impls):
                return None, "orphan_overlap_supertrait"

    for impl in visible_impls:
        tdef = visible_traits[impl.trait_name]
        given = _supertrait_closure(impl.bounds, visible_traits)
        for sup in tdef.supertraits:
            sup_impl: Optional[TraitImpl] = None
            sup_bindings: dict[str, TypeTerm] = {}
            for cand in visible_impls:
                if cand.trait_name != sup:
                    continue
                bmap: dict[str, TypeTerm] = {}
                if _match_pattern(cand.head, impl.head, bmap):
                    sup_impl = cand
                    sup_bindings = bmap
                    break
            if sup_impl is None:
                return None, "orphan_overlap_supertrait"
            for req in sup_impl.bounds:
                inst_req = TraitConstraint(
                    req.trait_name,
                    _normalize_type(_subst_simultaneous(sup_bindings, req.target), {}, visible_impls),
                )
                if (inst_req.trait_name, inst_req.target) in given:
                    continue
                match inst_req.target:
                    case TVar():
                        return None, "orphan_overlap_supertrait"
                    case _:
                        residuals, err = _reduce_constraint(
                            inst_req,
                            {},
                            visible_traits,
                            visible_impls,
                        )
                        if err is not None:
                            return None, err
                        for res_c in residuals:
                            if (res_c.trait_name, res_c.target) not in given:
                                return None, "orphan_overlap_supertrait"

    return (direct_traits, visible_traits, visible_impls), None


def _instantiate_scheme(
    scheme: Scheme,
    gen: _FreshGen,
) -> tuple[TypeTerm, list[TraitConstraint]]:
    rename: dict[str, TypeTerm] = {q: gen.fresh() for q in scheme.quantified}
    ty = _subst_simultaneous(rename, scheme.body)
    cs = [TraitConstraint(c.trait_name, _subst_simultaneous(rename, c.target)) for c in scheme.constraints]
    return ty, cs


def _normalize_scheme(
    body: TypeTerm,
    constraints: Sequence[TraitConstraint],
    quantified_set: set[str],
) -> Scheme:
    sorted_body = _sort_record_fields(body)
    ordered_vars: list[str] = []
    seen_vars: set[str] = set()
    _collect_tvars_ordered(sorted_body, quantified_set, ordered_vars, seen_vars)
    rename: dict[str, TypeTerm] = {old: TVar(f"t{i}") for i, old in enumerate(ordered_vars)}
    norm_body = _subst_simultaneous(rename, sorted_body)
    dedup_cs: set[TraitConstraint] = set()
    for c in constraints:
        dedup_cs.add(TraitConstraint(c.trait_name, _subst_simultaneous(rename, _sort_record_fields(c.target))))

    def _c_key(c: TraitConstraint) -> tuple[str, str]:
        return (c.trait_name, _type_sort_key(c.target))

    sorted_cs = tuple(sorted(dedup_cs, key=_c_key))
    q_names = tuple(f"t{i}" for i in range(len(ordered_vars)))
    return Scheme(q_names, norm_body, sorted_cs)


def _infer_expr(
    expr: Expr,
    local_env: dict[str, Scheme],
    module: ModuleDef,
    certified_exports: dict[str, dict[str, Scheme]],
    direct_traits: dict[str, TraitDef],
    visible_traits: dict[str, TraitDef],
    visible_impls: Sequence[TraitImpl],
    subst: dict[str, TypeTerm],
    constraints_out: list[TraitConstraint],
    gen: _FreshGen,
) -> tuple[Optional[TypeTerm], Optional[str]]:
    dup_err = _check_expr_dup_fields(expr)
    if dup_err is not None:
        return None, dup_err
    match expr:
        case Var(name=name):
            if "." in name:
                parts = name.split(".")
                if len(parts) != 2 or not parts[0] or not parts[1]:
                    return None, "type_error"
                mod_ref, bname = parts[0], parts[1]
                if mod_ref not in module.imports:
                    return None, "type_error"
                exp_map = certified_exports.get(mod_ref, {})
                if bname not in exp_map:
                    return None, "type_error"
                ty, cs = _instantiate_scheme(exp_map[bname], gen)
                constraints_out.extend(cs)
                return ty, None
            if name in local_env:
                ty, cs = _instantiate_scheme(local_env[name], gen)
                constraints_out.extend(cs)
                return ty, None
            for imp in module.imports:
                exp_map = certified_exports.get(imp, {})
                if name in exp_map:
                    ty, cs = _instantiate_scheme(exp_map[name], gen)
                    constraints_out.extend(cs)
                    return ty, None
            return None, "type_error"

        case Lit(kind=kind):
            if kind not in ("Int", "Bool", "Str"):
                return None, "type_error"
            return TCon(kind), None

        case Lam(param=param, body=body):
            param_ty = gen.fresh()
            new_env = dict(local_env)
            new_env[param] = Scheme((), param_ty, ())
            ret_ty, err = _infer_expr(
                body,
                new_env,
                module,
                certified_exports,
                direct_traits,
                visible_traits,
                visible_impls,
                subst,
                constraints_out,
                gen,
            )
            if err is not None or ret_ty is None:
                return None, err
            return TFun(param_ty, ret_ty), None

        case App(func=func, arg=arg):
            f_ty, err = _infer_expr(
                func,
                local_env,
                module,
                certified_exports,
                direct_traits,
                visible_traits,
                visible_impls,
                subst,
                constraints_out,
                gen,
            )
            if err is not None or f_ty is None:
                return None, err
            a_ty, err = _infer_expr(
                arg,
                local_env,
                module,
                certified_exports,
                direct_traits,
                visible_traits,
                visible_impls,
                subst,
                constraints_out,
                gen,
            )
            if err is not None or a_ty is None:
                return None, err
            r_ty = gen.fresh()
            u_err = _unify(f_ty, TFun(a_ty, r_ty), subst, visible_impls)
            if u_err is not None:
                return None, u_err
            return _normalize_type(r_ty, subst, visible_impls), None

        case Let(name=name, value=val, body=body):
            val_cs: list[TraitConstraint] = []
            val_ty, err = _infer_expr(
                val,
                local_env,
                module,
                certified_exports,
                direct_traits,
                visible_traits,
                visible_impls,
                subst,
                val_cs,
                gen,
            )
            if err is not None or val_ty is None:
                return None, err
            val_ty = _normalize_type(val_ty, subst, visible_impls)
            env_ftv: set[str] = set()
            for sc in local_env.values():
                for fv in _ftv_scheme(sc):
                    env_ftv.update(_ftv_type(_normalize_type(TVar(fv), subst, visible_impls)))

            if _is_syntactic_value(val):
                reduced_cs: list[TraitConstraint] = []
                for c in val_cs:
                    rc_list, r_err = _reduce_constraint(c, subst, visible_traits, visible_impls)
                    if r_err is not None:
                        return None, r_err
                    reduced_cs.extend(rc_list)
                val_ftv = _ftv_type(val_ty)
                q_allowed = val_ftv - env_ftv
                kept_outer: list[TraitConstraint] = []
                q_cs: list[TraitConstraint] = []
                for rc in reduced_cs:
                    c_ftv = _ftv_type(rc.target)
                    if not (c_ftv - env_ftv):
                        kept_outer.append(rc)
                    elif c_ftv <= val_ftv:
                        q_cs.append(rc)
                    else:
                        return None, "scc_ambiguity"
                constraints_out.extend(kept_outer)
                scheme = _normalize_scheme(val_ty, q_cs, q_allowed)
            else:
                constraints_out.extend(val_cs)
                scheme = Scheme((), val_ty, ())

            new_env = dict(local_env)
            new_env[name] = scheme
            return _infer_expr(
                body,
                new_env,
                module,
                certified_exports,
                direct_traits,
                visible_traits,
                visible_impls,
                subst,
                constraints_out,
                gen,
            )

        case Record(fields=fields):
            inferred_fields: list[tuple[str, TypeTerm]] = []
            for fname, fexpr in fields:
                fty, err = _infer_expr(
                    fexpr,
                    local_env,
                    module,
                    certified_exports,
                    direct_traits,
                    visible_traits,
                    visible_impls,
                    subst,
                    constraints_out,
                    gen,
                )
                if err is not None or fty is None:
                    return None, err
                inferred_fields.append((fname, fty))
            return TRecord(tuple(inferred_fields)), None

        case FieldAccess(target=tgt, field_name=fname):
            tgt_ty, err = _infer_expr(
                tgt,
                local_env,
                module,
                certified_exports,
                direct_traits,
                visible_traits,
                visible_impls,
                subst,
                constraints_out,
                gen,
            )
            if err is not None or tgt_ty is None:
                return None, err
            norm_tgt = _normalize_type(tgt_ty, subst, visible_impls)
            match norm_tgt:
                case TRecord(fields=fields):
                    fmap = dict(fields)
                    if fname not in fmap:
                        return None, "type_error"
                    return fmap[fname], None
                case _:
                    return None, "type_error"

        case TraitMethodCall(trait_name=tr, method_name=mname, receiver=recv, args=args):
            tdef = direct_traits.get(tr)
            if tdef is None:
                return None, "coherence_error"
            msig: Optional[MethodSig] = None
            for m in tdef.methods:
                if m.name == mname:
                    msig = m
                    break
            if msig is None:
                return None, "coherence_error"
            if len(args) != len(msig.params):
                return None, "type_error"
            recv_ty, err = _infer_expr(
                recv,
                local_env,
                module,
                certified_exports,
                direct_traits,
                visible_traits,
                visible_impls,
                subst,
                constraints_out,
                gen,
            )
            if err is not None or recv_ty is None:
                return None, err
            method_tvs: set[str] = set()
            for p in msig.params:
                method_tvs.update(_ftv_type(p))
            method_tvs.update(_ftv_type(msig.ret))
            method_subst: dict[str, TypeTerm] = {}
            for tv in sorted(method_tvs):
                if tv == tdef.type_param:
                    method_subst[tv] = recv_ty
                else:
                    method_subst[tv] = gen.fresh()
            constraints_out.append(TraitConstraint(tr, recv_ty))
            for arg_expr, p_ty in zip(args, msig.params):
                arg_ty, err = _infer_expr(
                    arg_expr,
                    local_env,
                    module,
                    certified_exports,
                    direct_traits,
                    visible_traits,
                    visible_impls,
                    subst,
                    constraints_out,
                    gen,
                )
                if err is not None or arg_ty is None:
                    return None, err
                inst_p = _subst_simultaneous(method_subst, p_ty)
                u_err = _unify(arg_ty, inst_p, subst, visible_impls)
                if u_err is not None:
                    return None, u_err
            return _normalize_type(_subst_simultaneous(method_subst, msig.ret), subst, visible_impls), None

    return None, "type_error"


def _check_single_module(
    mod: ModuleDef,
    all_modules: dict[str, ModuleDef],
    certified_exports: dict[str, dict[str, Scheme]],
) -> tuple[Optional[dict[str, Scheme]], Optional[str]]:
    validated, err = _validate_traits_and_impls(mod, all_modules)
    if err is not None or validated is None:
        return None, err
    direct_traits, visible_traits, visible_impls = validated

    module_env: dict[str, Scheme] = {}
    sccs = _tarjan_scc_bindings(mod.bindings)
    gen = _FreshGen()

    for scc in sccs:
        subst: dict[str, TypeTerm] = {}
        scc_constraints: list[TraitConstraint] = []
        if len(scc) == 1 and scc[0].name not in _collect_free_vars_expr(scc[0].expr, frozenset()):
            b = scc[0]
            inferred, inf_err = _infer_expr(
                b.expr,
                module_env,
                mod,
                certified_exports,
                direct_traits,
                visible_traits,
                visible_impls,
                subst,
                scc_constraints,
                gen,
            )
            if inf_err is not None or inferred is None:
                return None, inf_err
            norm_body = _normalize_type(inferred, subst, visible_impls)
            reduced_cs: list[TraitConstraint] = []
            for c in scc_constraints:
                rc_list, r_err = _reduce_constraint(c, subst, visible_traits, visible_impls)
                if r_err is not None:
                    return None, r_err
                reduced_cs.extend(rc_list)
            body_ftv = _ftv_type(norm_body)
            for rc in reduced_cs:
                if not (_ftv_type(rc.target) <= body_ftv):
                    return None, "scc_ambiguity"
            if not _is_syntactic_value(b.expr):
                if body_ftv:
                    return None, "value_restriction"
                module_env[b.name] = _normalize_scheme(norm_body, reduced_cs, set())
            else:
                module_env[b.name] = _normalize_scheme(norm_body, reduced_cs, body_ftv)
        else:
            scc_tvs = [gen.fresh() for _ in scc]
            scc_env = dict(module_env)
            for b, tv in zip(scc, scc_tvs):
                scc_env[b.name] = Scheme((), tv, ())
            for b, tv in zip(scc, scc_tvs):
                inferred, inf_err = _infer_expr(
                    b.expr,
                    scc_env,
                    mod,
                    certified_exports,
                    direct_traits,
                    visible_traits,
                    visible_impls,
                    subst,
                    scc_constraints,
                    gen,
                )
                if inf_err is not None or inferred is None:
                    return None, inf_err
                u_err = _unify(tv, inferred, subst, visible_impls)
                if u_err is not None:
                    return None, u_err
            reduced_cs_scc: list[TraitConstraint] = []
            for c in scc_constraints:
                rc_list, r_err = _reduce_constraint(c, subst, visible_traits, visible_impls)
                if r_err is not None:
                    return None, r_err
                reduced_cs_scc.extend(rc_list)
            norm_bodies = [_normalize_type(tv, subst, visible_impls) for tv in scc_tvs]
            scc_ftv: set[str] = set()
            for nb in norm_bodies:
                scc_ftv.update(_ftv_type(nb))
            for rc in reduced_cs_scc:
                if not (_ftv_type(rc.target) <= scc_ftv):
                    return None, "scc_ambiguity"
            for b, nb in zip(scc, norm_bodies):
                b_ftv = _ftv_type(nb)
                if not _is_syntactic_value(b.expr) and b_ftv:
                    return None, "value_restriction"
                b_cs = [rc for rc in reduced_cs_scc if _ftv_type(rc.target) <= b_ftv]
                q_set = b_ftv if _is_syntactic_value(b.expr) else set()
                module_env[b.name] = _normalize_scheme(nb, b_cs, q_set)
    return module_env, None


def _compute_signature_digest(exports: dict[str, Scheme]) -> str:
    parts: list[str] = []
    for name in sorted(exports.keys()):
        sc = exports[name]
        c_str = ",".join(f"{c.trait_name}({_type_sort_key(c.target)})" for c in sc.constraints)
        q_str = ",".join(sc.quantified)
        parts.append(f"{name}=[{q_str}|{c_str}|{_type_sort_key(sc.body)}]")
    payload = ";".join(parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _analyze_workspace_error(modules: dict[str, ModuleDef]) -> Optional[str]:
    topo = _topo_sort_modules(modules)
    certified: dict[str, dict[str, Scheme]] = {}
    for mid in topo:
        mod_exports, err = _check_single_module(modules[mid], modules, certified)
        if err is not None or mod_exports is None:
            return err
        certified[mid] = mod_exports
    return None


def _schemes_alpha_equiv(
    actual: Scheme,
    expected: Scheme,
    visible_traits: dict[str, TraitDef],
) -> bool:
    if len(actual.quantified) != len(expected.quantified):
        return False
    if len(set(actual.quantified)) != len(actual.quantified):
        return False
    norm_a = _normalize_scheme(actual.body, actual.constraints, set(actual.quantified))
    norm_e = _normalize_scheme(expected.body, expected.constraints, set(expected.quantified))
    if norm_a.quantified != norm_e.quantified or norm_a.body != norm_e.body:
        return False
    closure_a = _supertrait_closure(norm_a.constraints, visible_traits)
    closure_e = _supertrait_closure(norm_e.constraints, visible_traits)
    for c in norm_a.constraints:
        if (c.trait_name, c.target) not in closure_e:
            return False
    for c in norm_e.constraints:
        if (c.trait_name, c.target) not in closure_a:
            return False
    return True


def _batch_removals_exist(existing_ids: set[str], removals: Sequence[str]) -> bool:
    seen: set[str] = set()
    for mid in removals:
        if mid not in existing_ids or mid in seen:
            return False
        seen.add(mid)
    return True


def _batch_post_modules(
    modules: dict[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> dict[str, ModuleDef]:
    post = dict(modules)
    for mid in removals:
        post.pop(mid, None)
    for mod in upserts:
        post[mod.module_id] = mod
    return post


def _batch_removals_unimported(
    modules: dict[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> bool:
    upsert_ids = {m.module_id for m in upserts}
    removed_only = {mid for mid in removals if mid not in upsert_ids}
    post = _batch_post_modules(modules, upserts, removals)
    for mod in post.values():
        for imp in mod.imports:
            if imp in removed_only:
                return False
    return True


def _batch_imports_present(
    modules: dict[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> bool:
    post = _batch_post_modules(modules, upserts, removals)
    post_ids = set(post.keys())
    for mod in post.values():
        for imp in mod.imports:
            if imp not in post_ids:
                return False
    return True


def _batch_acyclic(
    modules: dict[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> bool:
    post = _batch_post_modules(modules, upserts, removals)
    return not _has_cycle_in_modules(post)


def _batch_error_category(
    modules: dict[str, ModuleDef],
    upserts: Sequence[ModuleDef],
    removals: Sequence[str],
) -> Optional[str]:
    post = _batch_post_modules(modules, upserts, removals)
    return _analyze_workspace_error(post)


def _resolve_visible_trait_impls(
    modules: dict[str, ModuleDef],
    module_id: str,
    trait_name: str,
    target_type: TypeTerm,
) -> Optional[list[TraitImpl]]:
    validated, err = _validate_traits_and_impls(modules[module_id], modules)
    if err is not None or validated is None:
        return None
    direct_traits, _, visible_impls = validated
    if trait_name not in direct_traits:
        return None
    if _check_type_dup_fields(target_type) is not None:
        return None
    matches: list[TraitImpl] = []
    for impl in visible_impls:
        if impl.trait_name == trait_name and _terms_unify(impl.head, target_type, visible_impls):
            matches.append(impl)
    return matches


def _is_valid_topo_order(order: tuple[str, ...], modules: dict[str, ModuleDef]) -> bool:
    pos = {mid: i for i, mid in enumerate(order)}
    for mid in order:
        if mid not in modules:
            return False
        for imp in modules[mid].imports:
            if imp in pos and pos[imp] >= pos[mid]:
                return False
    return True


def _visible_trait_names(modules: dict[str, ModuleDef], module_id: str) -> list[str]:
    if module_id not in modules:
        return []
    return sorted(_direct_module_traits(modules[module_id], modules).keys())


def _all_imports_registered(module: ModuleDef, existing_set: set[str]) -> bool:
    for imp in module.imports:
        if imp not in existing_set:
            return False
    return True


def _is_module_imported(module_id: str, modules: dict[str, ModuleDef]) -> bool:
    for mid, mod in modules.items():
        if mid != module_id and module_id in mod.imports:
            return True
    return False


def _has_binding(modules: dict[str, ModuleDef], module_id: str, binding_name: str) -> bool:
    if module_id not in modules:
        return False
    for b in modules[module_id].bindings:
        if b.name == binding_name:
            return True
    return False


def _module_binding_names(modules: dict[str, ModuleDef], module_id: str) -> list[str]:
    if module_id not in modules:
        return []
    return sorted({b.name for b in modules[module_id].bindings})


# ==============================================================================
# 1. STATELESS INTERFACE STATE MACHINE (TypeLinkerStateMachine)
# ==============================================================================


def _has_unique_trait_impl(
    modules: dict[str, ModuleDef],
    module_id: str,
    trait_name: str,
    target_type: TypeTerm,
) -> bool:
    if module_id not in modules:
        return False
    matches = _resolve_visible_trait_impls(modules, module_id, trait_name, target_type)
    return matches is not None and len(matches) == 1


def _candidate_modules_with(modules: dict[str, ModuleDef], module: ModuleDef) -> dict[str, ModuleDef]:
    out = dict(modules)
    out[module.module_id] = module
    return out


class TypeLinkerStateMachine(StateMachine[Any]):
    """Stateless behavioral contract for TypeLinker."""

    def _snapshot_modules(self) -> dict[str, ModuleDef]:
        return {mid: self.inner_get_module(mid) for mid in sorted(self.inner_module_ids())}

    @transition(TypeLinker.register_module)
    def register_module(self, module: ModuleDef) -> None:
        require_arg(module.module_id not in set(self.inner_module_ids()), error=DuplicateModuleError)  # [slug:type_link.register.duplicate]
        require_arg(module.module_id not in module.imports, error=ModuleDependencyCycleError)  # [slug:type_link.register.self_cycle]
        require_arg(
            (module.module_id in module.imports)
            or _all_imports_registered(module, set(self.inner_module_ids())),
            error=MissingImportError,
        )  # [slug:type_link.register.missing_import]

        existing_ids = sorted(self.inner_module_ids())
        existing_set = set(existing_ids)
        before_modules = {mid: self.inner_get_module(mid) for mid in existing_ids}
        before_checked = {mid: self.inner_is_module_checked(mid) for mid in existing_ids}
        before_counts = {mid: self.inner_recheck_count(mid) for mid in existing_ids}

        self.inner_register_module(module)

        after_ids = set(self.inner_module_ids())
        assert after_ids == existing_set | {module.module_id}  # [slug:type_link.register.ok]
        after_new_mod = self.inner_get_module(module.module_id)
        after_new_checked = self.inner_is_module_checked(module.module_id)
        after_new_count = self.inner_recheck_count(module.module_id)
        assert after_new_mod == module  # [slug:type_link.register.ok]
        assert not after_new_checked  # [slug:type_link.register.ok]
        assert after_new_count == 0  # [slug:type_link.register.ok]
        for mid in existing_ids:
            m_after = self.inner_get_module(mid)
            c_after = self.inner_is_module_checked(mid)
            rc_after = self.inner_recheck_count(mid)
            assert m_after == before_modules[mid]  # [slug:type_link.register.ok]
            assert c_after == before_checked[mid]  # [slug:type_link.register.ok]
            assert rc_after == before_counts[mid]  # [slug:type_link.register.ok]

    @transition(TypeLinker.update_module)
    def update_module(self, module: ModuleDef) -> None:
        require_arg(module.module_id in set(self.inner_module_ids()), error=UnknownModuleError)  # [slug:type_link.update.unknown]
        require_arg(
            (module.module_id not in set(self.inner_module_ids()))
            or _all_imports_registered(module, set(self.inner_module_ids())),
            error=MissingImportError,
        )  # [slug:type_link.update.missing_import]
        require_arg(
            (module.module_id not in set(self.inner_module_ids()))
            or (not _all_imports_registered(module, set(self.inner_module_ids())))
            or (not _has_cycle_in_modules(_candidate_modules_with(self._snapshot_modules(), module))),
            error=ModuleDependencyCycleError,
        )  # [slug:type_link.update.cycle_rollback]

        existing_ids = sorted(self.inner_module_ids())
        existing_set = set(existing_ids)
        before_modules = {mid: self.inner_get_module(mid) for mid in existing_ids}
        before_checked = {mid: self.inner_is_module_checked(mid) for mid in existing_ids}
        candidate_modules = dict(before_modules)
        candidate_modules[module.module_id] = module

        self.inner_update_module(module)

        after_ids = set(self.inner_module_ids())
        assert after_ids == existing_set  # [slug:type_link.update.ok]
        after_updated = self.inner_get_module(module.module_id)
        assert after_updated == module  # [slug:type_link.update.ok]
        dirty_set = _transitive_dependents(candidate_modules, module.module_id)
        for mid in existing_ids:
            after_c = self.inner_is_module_checked(mid)
            if mid in dirty_set:
                assert not after_c  # [slug:type_link.update.ok]
            else:
                after_m = self.inner_get_module(mid)
                assert after_m == before_modules[mid]  # [slug:type_link.update.ok]
                assert after_c == before_checked[mid]  # [slug:type_link.update.ok]

    @transition(TypeLinker.remove_module)
    def remove_module(self, module_id: str) -> None:
        valid(module_id, lambda: sorted(self.inner_module_ids()))
        require_arg(module_id in set(self.inner_module_ids()), error=UnknownModuleError)  # [slug:type_link.remove.unknown]
        require_arg(
            (module_id not in set(self.inner_module_ids()))
            or (not _is_module_imported(module_id, self._snapshot_modules())),
            error=MissingImportError,
        )  # [slug:type_link.remove.imported]

        existing_ids = sorted(self.inner_module_ids())
        existing_set = set(existing_ids)

        self.inner_remove_module(module_id)

        after_ids = set(self.inner_module_ids())
        assert after_ids == existing_set - {module_id}  # [slug:type_link.remove.ok]

    @transition(TypeLinker.apply_workspace_batch)
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str],
    ) -> WorkspaceReport:
        require_arg(_batch_removals_exist(set(self.inner_module_ids()), removals), error=UnknownModuleError)  # [slug:type_link.batch.removal_error]
        require_arg(
            (not _batch_removals_exist(set(self.inner_module_ids()), removals))
            or _batch_removals_unimported(self._snapshot_modules(), upserts, removals),
            error=MissingImportError,
        )  # [slug:type_link.batch.removal_error]
        require_arg(
            (not _batch_removals_exist(set(self.inner_module_ids()), removals))
            or (not _batch_removals_unimported(self._snapshot_modules(), upserts, removals))
            or _batch_imports_present(self._snapshot_modules(), upserts, removals),
            error=MissingImportError,
        )  # [slug:type_link.batch.missing_import]
        require_arg(
            (not _batch_removals_exist(set(self.inner_module_ids()), removals))
            or (not _batch_removals_unimported(self._snapshot_modules(), upserts, removals))
            or (not _batch_imports_present(self._snapshot_modules(), upserts, removals))
            or _batch_acyclic(self._snapshot_modules(), upserts, removals),
            error=ModuleDependencyCycleError,
        )  # [slug:type_link.batch.cycle]
        require_arg(
            (not _batch_removals_exist(set(self.inner_module_ids()), removals))
            or (not _batch_removals_unimported(self._snapshot_modules(), upserts, removals))
            or (not _batch_imports_present(self._snapshot_modules(), upserts, removals))
            or (not _batch_acyclic(self._snapshot_modules(), upserts, removals))
            or (_batch_error_category(self._snapshot_modules(), upserts, removals) not in ("coherence_error", "orphan_overlap_supertrait", "cyclic_bound_discharge")),
            error=TypeCheckError,
        )  # [slug:type_link.batch.coherence_error]
        require_arg(
            (not _batch_removals_exist(set(self.inner_module_ids()), removals))
            or (not _batch_removals_unimported(self._snapshot_modules(), upserts, removals))
            or (not _batch_imports_present(self._snapshot_modules(), upserts, removals))
            or (not _batch_acyclic(self._snapshot_modules(), upserts, removals))
            or (_batch_error_category(self._snapshot_modules(), upserts, removals) is None),
            error=TypeCheckError,
        )  # [slug:type_link.batch.type_error]

        existing_ids = sorted(self.inner_module_ids())
        before_modules = {mid: self.inner_get_module(mid) for mid in existing_ids}
        was_checked = {mid: self.inner_is_module_checked(mid) for mid in existing_ids}
        before_counts = {mid: self.inner_recheck_count(mid) for mid in existing_ids}
        old_digests = {mid: self.inner_certified_signature_digest(mid) for mid in existing_ids}

        ret = self.inner_apply_workspace_batch(upserts, removals)

        post_modules = _batch_post_modules(before_modules, upserts, removals)
        post_ids = set(post_modules.keys())
        after_ids = set(self.inner_module_ids())
        assert after_ids == post_ids  # [slug:type_link.batch.commit_ok]
        assert set(ret.checked_modules) | set(ret.skipped_modules) == post_ids  # [slug:type_link.batch.commit_ok]
        assert not (set(ret.checked_modules) & set(ret.skipped_modules))  # [slug:type_link.batch.commit_ok]
        assert _is_valid_topo_order(ret.checked_modules, post_modules)  # [slug:type_link.batch.commit_ok]
        assert _is_valid_topo_order(ret.skipped_modules, post_modules)  # [slug:type_link.batch.commit_ok]

        removed_set = set(removals)
        upsert_set = {m.module_id for m in upserts}
        upsert_closure: set[str] = set()
        for uid in upsert_set:
            if uid in post_modules:
                upsert_closure.update(_transitive_dependents(post_modules, uid))
        reset_dependents: set[str] = set()
        for uid in removed_set & upsert_set:
            if uid in post_modules:
                reset_dependents.update(_transitive_dependents(post_modules, uid))

        after_digests: dict[str, Optional[str]] = {}
        for mid in sorted(post_ids):
            after_mod = self.inner_get_module(mid)
            after_chk = self.inner_is_module_checked(mid)
            after_cnt = self.inner_recheck_count(mid)
            after_dig = self.inner_certified_signature_digest(mid)
            after_digests[mid] = after_dig
            assert after_mod == post_modules[mid]  # [slug:type_link.batch.commit_ok]
            assert after_chk  # [slug:type_link.batch.commit_ok]
            assert after_dig is not None  # [slug:type_link.batch.commit_ok]
            if was_checked.get(mid, False) and mid not in upsert_closure:
                assert mid in ret.skipped_modules  # [slug:type_link.batch.commit_ok]
                assert after_dig == old_digests.get(mid)  # [slug:type_link.batch.commit_ok]
            if mid in reset_dependents:
                assert mid in ret.checked_modules  # [slug:type_link.batch.commit_ok]
            if mid in removed_set and mid in upsert_set:
                assert after_cnt == 1  # [slug:type_link.batch.commit_ok]
                assert mid in ret.checked_modules  # [slug:type_link.batch.commit_ok]
            elif mid in ret.checked_modules:
                prev_c = before_counts.get(mid, 0) if mid not in removed_set else 0
                assert after_cnt == prev_c + 1  # [slug:type_link.batch.commit_ok]
            else:
                assert after_cnt == before_counts.get(mid, 0)  # [slug:type_link.batch.commit_ok]

        for mid in sorted(post_ids):
            if mid in ret.checked_modules and (
                old_digests.get(mid) is None
                or mid in removed_set
                or after_digests[mid] != old_digests.get(mid)
            ):
                for dep in _transitive_dependents(post_modules, mid):
                    assert dep in ret.checked_modules  # [slug:type_link.batch.commit_ok]

        min_bindings = sum(len({b.name for b in post_modules[mid].bindings}) for mid in post_ids)
        max_bindings = sum(len(post_modules[mid].bindings) for mid in post_ids)
        assert min_bindings <= ret.total_bindings <= max_bindings  # [slug:type_link.batch.commit_ok]
        return ret

    @transition(TypeLinker.check_workspace)
    def check_workspace(self) -> WorkspaceReport:
        require(_analyze_workspace_error(self._snapshot_modules()) != "duplicate_record_fields", error=TypeCheckError)  # [slug:type_link.check.duplicate_record_fields]
        require(_analyze_workspace_error(self._snapshot_modules()) != "orphan_overlap_supertrait", error=TypeCheckError)  # [slug:type_link.check.orphan_overlap_supertrait]
        require(_analyze_workspace_error(self._snapshot_modules()) != "coherence_error", error=TypeCheckError)  # [slug:type_link.check.coherence_error]
        require(_analyze_workspace_error(self._snapshot_modules()) != "cyclic_bound_discharge", error=TypeCheckError)  # [slug:type_link.check.cyclic_bound_discharge]
        require(_analyze_workspace_error(self._snapshot_modules()) != "scc_ambiguity", error=TypeCheckError)  # [slug:type_link.check.scc_ambiguity]
        require(_analyze_workspace_error(self._snapshot_modules()) != "value_restriction", error=TypeCheckError)  # [slug:type_link.check.value_restriction]
        require(_analyze_workspace_error(self._snapshot_modules()) is None, error=TypeCheckError)  # [slug:type_link.check.type_error]

        existing_ids = sorted(self.inner_module_ids())
        before_modules = {mid: self.inner_get_module(mid) for mid in existing_ids}
        was_checked = {mid: self.inner_is_module_checked(mid) for mid in existing_ids}
        old_counts = {mid: self.inner_recheck_count(mid) for mid in existing_ids}
        old_digests = {mid: self.inner_certified_signature_digest(mid) for mid in existing_ids}

        ret = self.inner_check_workspace()

        id_set = set(existing_ids)
        checked_set = set(ret.checked_modules)
        skipped_set = set(ret.skipped_modules)
        assert checked_set | skipped_set == id_set  # [slug:type_link.check.ok]
        assert not (checked_set & skipped_set)  # [slug:type_link.check.ok]
        assert _is_valid_topo_order(ret.checked_modules, before_modules)  # [slug:type_link.check.ok]
        assert _is_valid_topo_order(ret.skipped_modules, before_modules)  # [slug:type_link.check.ok]

        after_digests: dict[str, Optional[str]] = {}
        for mid in existing_ids:
            after_chk = self.inner_is_module_checked(mid)
            after_cnt = self.inner_recheck_count(mid)
            after_dig = self.inner_certified_signature_digest(mid)
            after_digests[mid] = after_dig
            assert after_chk  # [slug:type_link.check.ok]
            assert after_dig is not None  # [slug:type_link.check.ok]
            if was_checked[mid]:
                assert mid in skipped_set  # [slug:type_link.check.ok]
            if old_digests[mid] is None:
                assert mid in checked_set  # [slug:type_link.check.ok]
            if mid in checked_set:
                assert after_cnt == old_counts[mid] + 1  # [slug:type_link.check.ok]
            else:
                assert after_cnt == old_counts[mid]  # [slug:type_link.check.early_cutoff]
                assert after_dig == old_digests[mid]  # [slug:type_link.check.early_cutoff]

        for mid in existing_ids:
            if mid in checked_set and (old_digests[mid] is None or after_digests[mid] != old_digests[mid]):
                dependents = _transitive_dependents(before_modules, mid)
                for dep in dependents:
                    assert dep in checked_set  # [slug:type_link.check.early_cutoff]

        min_bindings = sum(len({b.name for b in before_modules[mid].bindings}) for mid in existing_ids)
        max_bindings = sum(len(before_modules[mid].bindings) for mid in existing_ids)
        assert min_bindings <= ret.total_bindings <= max_bindings  # [slug:type_link.check.ok]
        return ret

    @transition(TypeLinker.query_binding_type)
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        valid(module_id, lambda: [mid for mid in sorted(self.inner_module_ids()) if self.inner_is_module_checked(mid)])
        valid(binding_name, lambda: _module_binding_names(self._snapshot_modules(), module_id))

        require_arg(module_id in set(self.inner_module_ids()), error=UnknownModuleError)  # [slug:type_link.query.unknown_module]
        require_arg(
            (module_id not in set(self.inner_module_ids()))
            or (
                self.inner_is_module_checked(module_id)
                and _has_binding(self._snapshot_modules(), module_id, binding_name)
            ),
            error=TypeCheckError,
        )  # [slug:type_link.query.missing_or_unchecked]

        existing_ids = sorted(self.inner_module_ids())
        modules = {mid: self.inner_get_module(mid) for mid in existing_ids}

        ret = self.inner_query_binding_type(module_id, binding_name)

        closure_ids = _transitive_closure_ids(modules, module_id)
        certified: dict[str, dict[str, Scheme]] = {}
        for mid in closure_ids:
            mod_exports, _ = _check_single_module(modules[mid], modules, certified)
            if mod_exports is not None:
                certified[mid] = mod_exports
        expected = certified[module_id][binding_name]
        validated, _ = _validate_traits_and_impls(modules[module_id], modules)
        visible_traits = validated[1] if validated is not None else {}
        assert _schemes_alpha_equiv(ret, expected, visible_traits)  # [slug:type_link.query.ok]
        return ret

    @transition(TypeLinker.resolve_trait_impl)
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        valid(module_id, lambda: sorted(self.inner_module_ids()))
        valid(trait_name, lambda: _visible_trait_names(self._snapshot_modules(), module_id))

        require_arg(module_id in set(self.inner_module_ids()), error=UnknownModuleError)  # [slug:type_link.resolve.unknown_module]
        require_arg(
            (module_id not in set(self.inner_module_ids()))
            or _has_unique_trait_impl(self._snapshot_modules(), module_id, trait_name, target_type),
            error=TypeCheckError,
        )  # [slug:type_link.resolve.error]

        existing_ids = sorted(self.inner_module_ids())
        modules = {mid: self.inner_get_module(mid) for mid in existing_ids}

        ret = self.inner_resolve_trait_impl(module_id, trait_name, target_type)

        matches = _resolve_visible_trait_impls(modules, module_id, trait_name, target_type)
        assert matches is not None and len(matches) == 1  # [slug:type_link.resolve.ok]
        assert ret == matches[0]  # [slug:type_link.resolve.ok]
        return ret

    def inner_register_module(self, module: ModuleDef) -> None: ...
    def inner_update_module(self, module: ModuleDef) -> None: ...
    def inner_remove_module(self, module_id: str) -> None: ...
    def inner_apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str],
    ) -> WorkspaceReport: ...
    def inner_check_workspace(self) -> WorkspaceReport: ...
    def inner_query_binding_type(self, module_id: str, binding_name: str) -> Scheme: ...
    def inner_resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl: ...
    def inner_module_ids(self) -> Collection[str]: ...
    def inner_get_module(self, module_id: str) -> ModuleDef: ...
    def inner_is_module_checked(self, module_id: str) -> bool: ...
    def inner_recheck_count(self, module_id: str) -> int: ...
    def inner_certified_signature_digest(self, module_id: str) -> Optional[str]: ...


# ==============================================================================
# 2. STATEFUL FAKE STATE MACHINE & FUZZING (TypeLinkerFakeStateMachine)
# ==============================================================================


@dataclass
class TypeLinkerState:
    """In-memory model state owned exclusively by TypeLinkerFakeStateMachine."""

    modules: dict[str, ModuleDef] = field(default_factory=dict)
    checked: dict[str, bool] = field(default_factory=dict)
    recheck_counts: dict[str, int] = field(default_factory=dict)
    certified_digests: dict[str, Optional[str]] = field(default_factory=dict)
    certified_exports: dict[str, dict[str, Scheme]] = field(default_factory=dict)
    certified_traits: dict[str, tuple[TraitDef, ...]] = field(default_factory=dict)
    certified_impls: dict[str, tuple[TraitImpl, ...]] = field(default_factory=dict)
    directly_dirty: set[str] = field(default_factory=set)


class TypeLinkerFakeStateMachine(TypeLinkerStateMachine):
    """Stateful in-memory fake for TypeLinker."""

    def __init__(
        self,
        state: Optional[TypeLinkerState] = None,
        singletons: Optional[dict[type[Any], Any]] = None,
    ) -> None:
        super().__init__(
            state=state if state is not None else self.make_initial_state(),
            singletons=singletons,
        )

    def make_initial_state(self) -> TypeLinkerState:
        return TypeLinkerState()

    @transition.initial_seeding()
    def seed_workspace(self) -> None:
        if self.state.modules:
            return
        prelude = ModuleDef(
            module_id="prelude",
            imports=(),
            type_decls=("Box",),
            traits=(
                TraitDef(
                    name="Eq",
                    type_param="a",
                    methods=(MethodSig("eq", (TVar("a"),), TCon("Bool")),),
                    assoc_types=("Key",),
                ),
                TraitDef(
                    name="Ord",
                    type_param="a",
                    supertraits=("Eq",),
                    methods=(MethodSig("cmp", (TVar("a"),), TCon("Int")),),
                ),
            ),
            impls=(
                TraitImpl("Eq", TCon("Int"), assoc_bindings=(("Key", TCon("Int")),)),
                TraitImpl("Ord", TCon("Int")),
                TraitImpl(
                    "Eq",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Eq", TVar("a")),),
                    assoc_bindings=(("Key", TVar("a")),),
                ),
            ),
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef("one", Lit("Int")),
                BindingDef("pair", Record((("x", Lit("Int")), ("y", Lit("Bool"))))),
            ),
        )
        app = ModuleDef(
            module_id="app",
            imports=("prelude",),
            bindings=(
                BindingDef("used", App(Var("id"), Lit("Int"))),
                BindingDef("poly_eq", Lam("x", TraitMethodCall("Eq", "eq", Var("x"), (Var("x"),)))),
                BindingDef("first", FieldAccess(Var("pair"), "x")),
            ),
        )
        leaf = ModuleDef(
            module_id="leaf",
            imports=("app",),
            bindings=(BindingDef("checked_eq", App(Var("poly_eq"), Lit("Int"))),),
        )
        self.inner_register_module(prelude)
        self.inner_register_module(app)
        self.inner_check_workspace()
        self.inner_register_module(leaf)

    @transition.seeding()
    def seed_leaf_module(self) -> None:
        idx = len(self.state.modules)
        mid = f"seed_{idx}"
        while mid in self.state.modules:
            idx += 1
            mid = f"seed_{idx}"
        imports = ("prelude",) if "prelude" in self.state.modules else ()
        mod = ModuleDef(
            module_id=mid,
            imports=imports,
            bindings=(BindingDef(f"val_{idx}", Lit("Bool")),),
        )
        self.inner_register_module(mod)

    def inner_module_ids(self) -> Collection[str]:
        return tuple(sorted(self.state.modules.keys()))

    def inner_get_module(self, module_id: str) -> ModuleDef:
        return self.state.modules[module_id]

    def inner_is_module_checked(self, module_id: str) -> bool:
        if module_id not in self.state.modules:
            return False
        return self.state.checked.get(module_id, False)

    def inner_recheck_count(self, module_id: str) -> int:
        if module_id not in self.state.modules:
            return 0
        return self.state.recheck_counts.get(module_id, 0)

    def inner_certified_signature_digest(self, module_id: str) -> Optional[str]:
        if module_id not in self.state.modules:
            return None
        return self.state.certified_digests.get(module_id, None)

    def inner_register_module(self, module: ModuleDef) -> None:
        self.state.modules[module.module_id] = module
        self.state.checked[module.module_id] = False
        self.state.recheck_counts[module.module_id] = 0
        self.state.certified_digests[module.module_id] = None
        self.state.directly_dirty.add(module.module_id)

    def inner_update_module(self, module: ModuleDef) -> None:
        self.state.modules[module.module_id] = module
        self.state.directly_dirty.add(module.module_id)
        for dep in sorted(_transitive_dependents(self.state.modules, module.module_id)):
            self.state.checked[dep] = False

    def inner_remove_module(self, module_id: str) -> None:
        self.state.modules.pop(module_id, None)
        self.state.checked.pop(module_id, None)
        self.state.recheck_counts.pop(module_id, None)
        self.state.certified_digests.pop(module_id, None)
        self.state.certified_exports.pop(module_id, None)
        self.state.certified_traits.pop(module_id, None)
        self.state.certified_impls.pop(module_id, None)
        self.state.directly_dirty.discard(module_id)

    def inner_check_workspace(self) -> WorkspaceReport:
        topo = _topo_sort_modules(self.state.modules)
        checked_modules: list[str] = []
        skipped_modules: list[str] = []
        new_exports_map: dict[str, dict[str, Scheme]] = dict(self.state.certified_exports)
        changed_or_no_cutoff: set[str] = set()
        ancestor_trait_changed: set[str] = set()

        for mid in topo:
            mod = self.state.modules[mid]
            is_clean = (
                self.state.checked.get(mid, False)
                and mid not in self.state.directly_dirty
                and not any(imp in changed_or_no_cutoff for imp in mod.imports)
            )
            can_cutoff = (
                mid not in self.state.directly_dirty
                and self.state.certified_digests.get(mid) is not None
                and not any(imp in changed_or_no_cutoff for imp in mod.imports)
            )
            if is_clean or can_cutoff:
                skipped_modules.append(mid)
                continue

            exports, err = _check_single_module(mod, self.state.modules, new_exports_map)
            if err is not None or exports is None:
                return WorkspaceReport((), (), 0)
            new_digest = _compute_signature_digest(exports)
            old_digest = self.state.certified_digests.get(mid)
            old_traits = self.state.certified_traits.get(mid)
            old_impls = self.state.certified_impls.get(mid)

            new_exports_map[mid] = exports
            checked_modules.append(mid)

            trait_changed = (
                old_traits is None
                or old_traits != mod.traits
                or old_impls != mod.impls
                or any(imp in ancestor_trait_changed for imp in mod.imports)
            )
            if trait_changed:
                ancestor_trait_changed.add(mid)
            if old_digest is None or new_digest != old_digest or trait_changed:
                changed_or_no_cutoff.add(mid)

        for mid in checked_modules:
            mod = self.state.modules[mid]
            self.state.checked[mid] = True
            self.state.recheck_counts[mid] = self.state.recheck_counts.get(mid, 0) + 1
            self.state.certified_exports[mid] = new_exports_map[mid]
            self.state.certified_digests[mid] = _compute_signature_digest(new_exports_map[mid])
            self.state.certified_traits[mid] = mod.traits
            self.state.certified_impls[mid] = mod.impls
            self.state.directly_dirty.discard(mid)
        for mid in skipped_modules:
            self.state.checked[mid] = True
            self.state.directly_dirty.discard(mid)

        total_bindings = sum(len({b.name for b in self.state.modules[mid].bindings}) for mid in topo)
        return WorkspaceReport(
            checked_modules=tuple(checked_modules),
            skipped_modules=tuple(skipped_modules),
            total_bindings=total_bindings,
        )

    def inner_apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        for mid in removals:
            self.inner_remove_module(mid)
        for mod in upserts:
            if mod.module_id in self.state.modules:
                self.inner_update_module(mod)
            else:
                self.inner_register_module(mod)
        return self.inner_check_workspace()

    def inner_query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        return self.state.certified_exports[module_id][binding_name]

    def inner_resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        matches = _resolve_visible_trait_impls(self.state.modules, module_id, trait_name, target_type)
        if matches is None or not matches:
            return TraitImpl(trait_name, target_type)
        return matches[0]


FakeTypeLinker = synthesize_fake(TypeLinkerFakeStateMachine)


def make_type_linker_fake(state: Optional[TypeLinkerState] = None) -> Any:
    return FakeTypeLinker(state=state)


FakeTypeLinkerFuzzTest = compile_hypothesis_test_case(
    TypeLinkerFakeStateMachine,
    name="FakeTypeLinkerFuzzTest",
)


class TestTypeLinkerFake(unittest.TestCase):
    """Fixed fake tests covering valid transition paths and edge cases."""

    def test_register_check_query_resolve_cutoff_and_batch(self) -> None:
        fake = make_type_linker_fake()
        base = ModuleDef(
            module_id="base",
            type_decls=("Box",),
            traits=(
                TraitDef(
                    name="Show",
                    type_param="a",
                    methods=(MethodSig("show", (), TCon("Str")),),
                    assoc_types=("Repr",),
                ),
            ),
            impls=(
                TraitImpl("Show", TCon("Int"), assoc_bindings=(("Repr", TCon("Str")),)),
                TraitImpl(
                    "Show",
                    TCon("Box", (TVar("a"),)),
                    bounds=(TraitConstraint("Show", TVar("a")),),
                ),
            ),
            bindings=(
                BindingDef("id", Lam("x", Var("x"))),
                BindingDef("num", App(Lam("x", Var("x")), Lit("Int"))),
            ),
        )
        client = ModuleDef(
            module_id="client",
            imports=("base",),
            bindings=(
                BindingDef("use_id", App(Var("id"), Lit("Bool"))),
                BindingDef("shown", TraitMethodCall("Show", "show", Lit("Int"))),
                BindingDef("rec", Record((("a", Lit("Int")), ("b", Var("base.num"))))),
                BindingDef("proj", FieldAccess(Var("rec"), "b")),
            ),
        )
        fake.register_module(base)
        fake.register_module(client)
        rep1 = fake.check_workspace()
        self.assertEqual(rep1.checked_modules, ("base", "client"))
        self.assertEqual(rep1.skipped_modules, ())

        id_scheme = fake.query_binding_type("base", "id")
        self.assertEqual(id_scheme.quantified, ("t0",))
        self.assertEqual(id_scheme.body, TFun(TVar("t0"), TVar("t0")))

        resolved = fake.resolve_trait_impl("client", "Show", TCon("Box", (TCon("Str"),)))
        self.assertEqual(resolved.trait_name, "Show")

        # Update base preserving signature -> client skipped via early cutoff
        base_v2 = ModuleDef(
            module_id="base",
            type_decls=base.type_decls,
            traits=base.traits,
            impls=base.impls,
            bindings=(
                BindingDef("id", Let("k", Lit("Bool"), Lam("x", Var("x")))),
                BindingDef("num", App(Lam("x", Var("x")), Lit("Int"))),
            ),
        )
        fake.update_module(base_v2)
        rep2 = fake.check_workspace()
        self.assertEqual(rep2.checked_modules, ("base",))
        self.assertEqual(rep2.skipped_modules, ("client",))

        # Batch: empty batch skips already certified modules
        rep_empty = fake.apply_workspace_batch((), ())
        self.assertEqual(rep_empty.checked_modules, ())
        self.assertEqual(set(rep_empty.skipped_modules), {"base", "client"})

        # Batch: remove + upsert resets recheck_count and forces dependent recheck
        rep_reset = fake.apply_workspace_batch((base_v2,), ("base",))
        self.assertEqual(rep_reset.checked_modules, ("base", "client"))
        self.assertEqual(rep_reset.skipped_modules, ())

        # Test TProj and mutual recursion SCC
        proj_mod = ModuleDef(
            module_id="proj_mod",
            imports=("base",),
            traits=(
                TraitDef(
                    name="Project",
                    type_param="a",
                    methods=(MethodSig("get_repr", (), TProj(TVar("a"), "Show", "Repr")),),
                ),
            ),
            impls=(TraitImpl("Project", TCon("Int")),),
            bindings=(
                BindingDef("str_val", TraitMethodCall("Project", "get_repr", Lit("Int"))),
                BindingDef("even", Lam("n", App(Var("odd"), Var("n")))),
                BindingDef("odd", Lam("n", App(Var("even"), Var("n")))),
            ),
        )
        rep_proj = fake.apply_workspace_batch((proj_mod,), ())
        self.assertEqual(rep_proj.checked_modules, ("proj_mod",))
        self.assertEqual(fake.query_binding_type("proj_mod", "str_val").body, TCon("Str"))

        # Test canonical TRecord field sorting in alpha-normalized Scheme
        rec_mod = ModuleDef(
            module_id="rec_mod",
            bindings=(BindingDef("swapped", Record((("b", Lit("Int")), ("a", Lit("Bool"))))),),
        )
        fake.apply_workspace_batch((rec_mod,), ())
        rec_scheme = fake.query_binding_type("rec_mod", "swapped")
        self.assertEqual(rec_scheme.body, TRecord((("a", TCon("Bool")), ("b", TCon("Int")))))

        # Remove modules
        fake.remove_module("rec_mod")
        fake.remove_module("proj_mod")
        fake.remove_module("client")
        fake.remove_module("base")

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-30T21:42:11Z
# LAST_CHANGED: 2026-11-30T21:41:47Z
# CHANGES:
# - [2026-11-30T21:22:59Z] [kind:new] [Lines: 4-5, 17-48, 51, 54-391, 417-429, 431-673, 686, 692-697, 707-754, 756, 758-762, 764-833, 835-851, 853-854, 856, 858-859, 861-874, 876-925, 927-942, 944-956, 958-978, 980-1025, 1027-1041, 1043-1059, 1061-1079, 1081-1096, 1098-1122, 1124-1145, 1147-1148, 1150-1164, 1166-1201, 1203-1357, 1359-1360, 1363-1386, 1388-1416, 1420, 1423-1451, 1457-1485, 1494-1523, 1529-1545, 1569-1570, 1579-1581, 1583, 1585-1598, 1609-1612, 1615-1616, 1623-1630, 1640-1707, 1713-1727, 1730-1744, 1747-1751, 1755-2141, 2151, 2153-2155, del@1485, del@1545, del@1756, del@10, del@12, del@13, del@15] [Scope: TypeLinkerStateMachine,TypeLinkerFakeStateMachine,FakeTypeLinker,FakeTypeLinkerFuzzTest,TestTypeLinkerFake] Delta: Implement TypeLinkerStateMachine, TypeLinkerFakeStateMachine, FakeTypeLinker, FakeTypeLinkerFuzzTest, and TestTypeLinkerFake for incremental HM type checking and trait linking. | Why: Satisfy all TypeLinker contracts, error slugs, early cutoff, and 100% transition coverage.
# - [2026-11-30T21:30:43Z] [kind:fix] [Lines: 392-416, 430, 674-685, 687-691, 698-706, 755, 757, 763, 834, 852, 855, 857, 860, 875, 926, 943, 957, 979, 1026, 1042, 1060, 1080, 1097, 1123, 1146, 1149, 1165, 1202, 1358, 1361-1362, 1387, 1582, 1584, 1599-1608, 1613-1614, 1617-1622, 1631-1639, 1728-1729, 2142-2150, 2152] [Scope: TypeLinkerStateMachine,_validate_traits_and_impls,_normalize_scheme,_infer_expr] Delta: Enforce direct-import TraitDef visibility, sort TRecord fields canonically in Scheme normalization, and assert batch early-cutoff skipping and removal-upsert dependent rechecking. | Why: Resolve all three pretense_spec_qa feedback items on coherence visibility, canonical record scheme normalization, and batch commit assertions.
# - [2026-11-30T21:41:47Z] [kind:fix] [Lines: 1452-1456, 1486-1493, 1524-1528, 1546-1568, 1571-1578, 1708-1712, 1745-1746, 1752-1754, del@1485, del@1545, del@1756] [Scope: TypeLinkerStateMachine] Delta: Move _resolve_visible_trait_impls after inner_resolve_trait_impl and guard downstream require_arg preconditions with (not B) or C across transitions. | Why: Ensure violating(UnknownModuleError) and other error-precedence violating calls delegate directly to inner_* without trapping on downstream guards.
# PRE_REQ_AUDIT: 2026-11-30T21:42:11Z
# --- END AUTOFAB METADATA ---

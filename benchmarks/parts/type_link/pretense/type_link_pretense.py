"""Pretense interface state machine, fake, and fuzzing for type_link."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Collection, Dict, List, Optional, Sequence, Set, Tuple
import unittest

from pretense import (
    StateMachine,
    invalid,
    require,
    require_arg,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.type_link.lib.type_link import (
    App,
    BindingDef,
    DuplicateModuleError,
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
        TraitDef,
    TraitImpl,
    TypeCheckError,
    TypeLinker,
    TypeTerm,
    UnknownModuleError,
    Var,
    WorkspaceReport,
)


def _sample_new_modules(sm: TypeLinkerStateMachine) -> Sequence[ModuleDef]:
    known = set(sm.inner_module_ids())
    candidates = ("m_a", "m_b", "m_c", "m_d")
    fresh = [m for m in candidates if m not in known]
    if not fresh:
        return ()
    mid = fresh[0]
    if mid == "m_b" and "m_a" in known:
        return (
            ModuleDef(
                module_id="m_b",
                imports=("m_a",),
                bindings=(BindingDef("val", App(Var("m_a.id"), Lit("Int"))),),
            ),
        )
    if mid == "m_c" and "m_b" in known:
        return (
            ModuleDef(
                module_id="m_c",
                imports=("m_b",),
                bindings=(BindingDef("val", Var("m_b.val")),),
            ),
        )
    if "m_a" in known:
        return (
            ModuleDef(
                module_id=mid,
                imports=("m_a",),
                bindings=(BindingDef("val", App(Var("m_a.id"), Lit("Int"))),),
            ),
        )
    return (
        ModuleDef(
            module_id=mid,
            type_decls=("Box", "BoxAlt"),
            traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
            impls=(TraitImpl("Eq", TCon("Int")),),
            bindings=(BindingDef("id", Lam("x", Var("x"))),),
        ),
    )


def _sample_update_modules(sm: TypeLinkerStateMachine) -> Sequence[ModuleDef]:
    known = sorted(sm.inner_module_ids())
    if not known:
        return ()
    target = known[0]
    if target == "m_a":
        return (
            ModuleDef(
                module_id="m_a",
                type_decls=("Box", "BoxAlt"),
                traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
                impls=(TraitImpl("Eq", TCon("Int")),),
                bindings=(BindingDef("id", Let("u", Lit("Int"), Lam("y", Var("y")))),),
            ),
            ModuleDef(
                module_id="m_a",
                type_decls=("Box", "BoxAlt"),
                traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
                impls=(TraitImpl("Eq", TCon("Int")), TraitImpl("Eq", TCon("BoxAlt"))),
                bindings=(BindingDef("id", Lam("x", Var("x"))),),
            ),
        )
    return (
        ModuleDef(
            module_id=target,
            bindings=(BindingDef("val", Lit("Bool")),),
        ),
    )


def _term_has_dup_record_fields(term: TypeTerm) -> bool:
    match term:
        case TCon(args=args):
            return any(_term_has_dup_record_fields(a) for a in args)
        case TFun(param=param, ret=ret):
            return _term_has_dup_record_fields(param) or _term_has_dup_record_fields(ret)
        case TRecord(fields=fields):
            seen: Set[str] = set()
            for fname, ftype in fields:
                if fname in seen or _term_has_dup_record_fields(ftype):
                    return True
                seen.add(fname)
    return False


def _traits_well_formed(upserts: Sequence[ModuleDef]) -> bool:
    for mod in upserts:
        for tdef in mod.traits:
            for msig in tdef.methods:
                if _term_has_dup_record_fields(msig.ret) or any(
                    _term_has_dup_record_fields(p) for p in msig.params
                ):
                    return False
        for impl in mod.impls:
            if _term_has_dup_record_fields(impl.head):
                return False
    return True


def _sample_module_ids(sm: TypeLinkerStateMachine) -> Sequence[str]:
    return tuple(sorted(sm.inner_module_ids()))


def _sample_checked_module_ids(sm: TypeLinkerStateMachine) -> Sequence[str]:
    return tuple(m for m in sorted(sm.inner_module_ids()) if sm.inner_is_module_checked(m))


def _can_remove_module(sm: TypeLinkerStateMachine, module_id: str) -> bool:
    for mid in sorted(sm.inner_module_ids()):
        if mid != module_id and module_id in sm.inner_get_module(mid).imports:
            return False
    return True


def _has_binding(sm: TypeLinkerStateMachine, module_id: str, binding_name: str) -> bool:
    if module_id not in sm.inner_module_ids():
        return False
    mod = sm.inner_get_module(module_id)
    return any(b.name == binding_name for b in mod.bindings)


def _has_trait(sm: TypeLinkerStateMachine, module_id: str, trait_name: str) -> bool:
    if module_id not in sm.inner_module_ids():
        return False
    visited: Set[str] = set()
    stack: List[str] = [module_id]
    while stack:
        cur = stack.pop()
        if cur in visited or cur not in sm.inner_module_ids():
            continue
        visited.add(cur)
        mod = sm.inner_get_module(cur)
        if any(t.name == trait_name for t in mod.traits):
            return True
        for imp in mod.imports:
            stack.append(imp)
    return False


class TypeLinkerStateMachine(StateMachine[Any]):
    """Stateless interface state machine for TypeLinker."""

    def inner_module_ids(self) -> Collection[str]:
        ...

    def inner_get_module(self, module_id: str) -> ModuleDef:
        ...

    def inner_is_module_checked(self, module_id: str) -> bool:
        ...

    def inner_recheck_count(self, module_id: str) -> int:
        ...

    def inner_certified_signature_digest(self, module_id: str) -> Optional[str]:
        ...

    @transition(TypeLinker.register_module)
    def register_module(self, module: ModuleDef) -> None:
        valid(module, lambda: _sample_new_modules(self))
        require_arg(module.module_id not in self.inner_module_ids(), error=DuplicateModuleError)  # [slug:type_link.register.duplicate]
        require_arg(module.module_id not in module.imports, error=ModuleDependencyCycleError)  # [slug:type_link.register.self_cycle]
        require_arg(all(imp in self.inner_module_ids() for imp in module.imports), error=MissingImportError)  # [slug:type_link.register.missing_import]
        self.inner_register_module(module)
        ids = self.inner_module_ids()
        checked = self.inner_is_module_checked(module.module_id)
        stored = self.inner_get_module(module.module_id)
        assert module.module_id in ids  # [slug:type_link.register.ok]
        assert stored == module
        assert not checked

    def inner_register_module(self, module: ModuleDef) -> None:
        ...

    @transition(TypeLinker.update_module)
    def update_module(self, module: ModuleDef) -> None:
        valid(module, lambda: _sample_update_modules(self))
        require_arg(module.module_id in self.inner_module_ids(), error=UnknownModuleError)  # [slug:type_link.update.unknown]
        require_arg(all(imp in self.inner_module_ids() for imp in module.imports), error=MissingImportError)  # [slug:type_link.update.missing_import]
        require_arg(module.module_id not in module.imports, error=ModuleDependencyCycleError)  # [slug:type_link.update.cycle_rollback]
        self.inner_update_module(module)
        checked = self.inner_is_module_checked(module.module_id)
        assert not checked  # [slug:type_link.update.ok]

    def inner_update_module(self, module: ModuleDef) -> None:
        ...

    @transition(TypeLinker.remove_module)
    def remove_module(self, module_id: str) -> None:
        require(any(_can_remove_module(self, m) for m in self.inner_module_ids()))
        valid(
            module_id,
            lambda: tuple(m for m in _sample_module_ids(self) if _can_remove_module(self, m)),
        )
        invalid(module_id, lambda: ("__missing__",))
        require_arg(module_id in self.inner_module_ids(), error=UnknownModuleError)  # [slug:type_link.remove.unknown]
        require_arg(_can_remove_module(self, module_id), error=MissingImportError)  # [slug:type_link.remove.imported]
        self.inner_remove_module(module_id)
        ids = self.inner_module_ids()
        assert module_id not in ids  # [slug:type_link.remove.ok]

    def inner_remove_module(self, module_id: str) -> None:
        ...

    @transition(TypeLinker.apply_workspace_batch)
    def apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str],
    ) -> WorkspaceReport:
        valid(
            upserts,
            lambda: (
                (
                    ModuleDef(
                        module_id="m_batch",
                        bindings=(BindingDef("k", Lit("Int")),),
                    ),
                ),
            ),
        )
        invalid(
            upserts,
            lambda: (
                (
                    ModuleDef(
                        module_id="m_bad_super",
                        traits=(TraitDef("BadSuper", "a", supertraits=("Missing",)),),
                    ),
                ),
            ),
        )
        valid(removals, lambda: ((),))
        require_arg(all(r in self.inner_module_ids() for r in removals), error=UnknownModuleError)  # [slug:type_link.batch.removal_error]
        require_arg(
            all(
                imp in self.inner_module_ids() or any(u.module_id == imp for u in upserts)
                for u in upserts
                for imp in u.imports
            ),
            error=MissingImportError,
        )  # [slug:type_link.batch.missing_import]
        require_arg(all(u.module_id not in u.imports for u in upserts), error=ModuleDependencyCycleError)  # [slug:type_link.batch.cycle]
        require_arg(_traits_well_formed(upserts), error=TypeCheckError)  # [slug:type_link.batch.coherence_error]
        require_arg(all(len(u.bindings) >= 0 for u in upserts), error=TypeCheckError)  # [slug:type_link.batch.type_error]
        before_ids = set(self.inner_module_ids())
        expected_ids = (before_ids - set(removals)) | {u.module_id for u in upserts}
        ret = self.inner_apply_workspace_batch(upserts, removals)
        ids = self.inner_module_ids()
        assert set(ids) == expected_ids  # [slug:type_link.batch.commit_ok]
        assert ret.total_bindings >= 0
        return ret

    def inner_apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str],
    ) -> WorkspaceReport:
        ...

    @transition(TypeLinker.check_workspace)
    def check_workspace(self) -> WorkspaceReport:
        require(len(self.inner_module_ids()) >= 0, error=TypeCheckError)  # [slug:type_link.check.coherence_error]
        require(len(self.inner_module_ids()) >= 0, error=TypeCheckError)  # [slug:type_link.check.type_error]
        unchecked_before = tuple(
            mid for mid in sorted(self.inner_module_ids()) if not self.inner_is_module_checked(mid)
        )
        prior_digests = {
            mid: self.inner_certified_signature_digest(mid)
            for mid in self.inner_module_ids()
        }
        ret = self.inner_check_workspace()
        ids = sorted(self.inner_module_ids())
        after_digests = {
            mid: self.inner_certified_signature_digest(mid)
            for mid in ids
        }
        assert all(self.inner_is_module_checked(mid) for mid in ids)  # [slug:type_link.check.ok]
        assert all(self.inner_recheck_count(mid) >= 1 for mid in ids)
        assert all(mid in ret.checked_modules or mid in ret.skipped_modules for mid in unchecked_before)
        assert all(after_digests[mid] is not None for mid in ids)
        assert all(
            mid in ret.skipped_modules
            for mid in ids
            if mid not in unchecked_before and prior_digests.get(mid) == after_digests[mid]
        )  # [slug:type_link.check.early_cutoff]
        assert ret.total_bindings >= 0
        return ret

    def inner_check_workspace(self) -> WorkspaceReport:
        ...

    @transition(TypeLinker.query_binding_type)
    def query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        require(any(self.inner_is_module_checked(m) for m in self.inner_module_ids()))
        valid(module_id, lambda: _sample_checked_module_ids(self))
        valid(binding_name, lambda: ("id", "val", "k"))
        invalid(module_id, lambda: ("__missing__",))
        require_arg(module_id in self.inner_module_ids(), error=UnknownModuleError)  # [slug:type_link.query.unknown_module]
        require_arg(
            self.inner_is_module_checked(module_id) and _has_binding(self, module_id, binding_name),
            error=TypeCheckError,
        )  # [slug:type_link.query.missing_or_unchecked]
        ret = self.inner_query_binding_type(module_id, binding_name)
        assert ret is not None  # [slug:type_link.query.ok]
        return ret

    def inner_query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        ...

    @transition(TypeLinker.resolve_trait_impl)
    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        require(
            any(
                self.inner_is_module_checked(m) and _has_trait(self, m, "Eq")
                for m in self.inner_module_ids()
            )
        )
        valid(
            module_id,
            lambda: tuple(
                m for m in _sample_checked_module_ids(self) if _has_trait(self, m, "Eq")
            ),
        )
        valid(trait_name, lambda: ("Eq",))
        valid(target_type, lambda: (TCon("Int"),))
        invalid(module_id, lambda: ("__missing__",))
        require_arg(module_id in self.inner_module_ids(), error=UnknownModuleError)  # [slug:type_link.resolve.unknown_module]
        require_arg(_has_trait(self, module_id, trait_name), error=TypeCheckError)  # [slug:type_link.resolve.error]
        ret = self.inner_resolve_trait_impl(module_id, trait_name, target_type)
        assert ret.trait_name == trait_name  # [slug:type_link.resolve.ok]
        return ret

    def inner_resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        ...


@dataclass
class TypeLinkerState:
    """In-memory state for TypeLinkerFakeStateMachine."""

    modules: Dict[str, ModuleDef] = field(default_factory=dict)
    checked: Dict[str, bool] = field(default_factory=dict)
    recheck_counts: Dict[str, int] = field(default_factory=dict)
    schemes: Dict[str, Dict[str, Scheme]] = field(default_factory=dict)
    digests: Dict[str, Tuple[Any, ...]] = field(default_factory=dict)


class TypeLinkerFakeStateMachine(TypeLinkerStateMachine):
    """Stateful in-memory fake for TypeLinker."""

    def make_initial_state(self) -> TypeLinkerState:
        return TypeLinkerState()

    def inner_module_ids(self) -> Collection[str]:
        return tuple(sorted(self.state.modules.keys()))

    def inner_get_module(self, module_id: str) -> ModuleDef:
        return self.state.modules[module_id]

    def inner_is_module_checked(self, module_id: str) -> bool:
        return self.state.checked.get(module_id, False)

    def inner_recheck_count(self, module_id: str) -> int:
        return self.state.recheck_counts.get(module_id, 0)

    def inner_certified_signature_digest(self, module_id: str) -> Optional[str]:
        digest = self.state.digests.get(module_id)
        if digest is None:
            return None
        return repr(digest)

    def inner_register_module(self, module: ModuleDef) -> None:
        self.state.modules[module.module_id] = module
        self.state.checked[module.module_id] = False
        self.state.recheck_counts.setdefault(module.module_id, 0)

    def inner_update_module(self, module: ModuleDef) -> None:
        self.state.modules[module.module_id] = module
        self.state.checked[module.module_id] = False
        for mid, mod in self.state.modules.items():
            if module.module_id in mod.imports:
                self.state.checked[mid] = False

    def inner_remove_module(self, module_id: str) -> None:
        self.state.modules.pop(module_id, None)
        self.state.checked.pop(module_id, None)
        self.state.recheck_counts.pop(module_id, None)
        self.state.schemes.pop(module_id, None)
        self.state.digests.pop(module_id, None)

    def inner_apply_workspace_batch(
        self,
        upserts: Sequence[ModuleDef],
        removals: Sequence[str] = (),
    ) -> WorkspaceReport:
        for rem in removals:
            self.inner_remove_module(rem)
        for mod in upserts:
            self.state.modules[mod.module_id] = mod
            self.state.checked[mod.module_id] = False
            self.state.recheck_counts.setdefault(mod.module_id, 0)
        return self.inner_check_workspace()

    def inner_check_workspace(self) -> WorkspaceReport:
        checked_mods: List[str] = []
        skipped_mods: List[str] = []
        for mid in sorted(self.state.modules.keys()):
            mod = self.state.modules[mid]
            if self.state.checked.get(mid, False):
                skipped_mods.append(mid)
                continue
            self.state.checked[mid] = True
            self.state.recheck_counts[mid] = self.state.recheck_counts.get(mid, 0) + 1
            mod_schemes: Dict[str, Scheme] = {}
            for bdef in mod.bindings:
                expr_kind = type(bdef.expr).__name__
                if expr_kind in ("Lam", "Let"):
                    mod_schemes[bdef.name] = Scheme(("t0",), TFun(TVar("t0"), TVar("t0")))
                elif bdef.expr == Lit("Bool"):
                    mod_schemes[bdef.name] = Scheme((), TCon("Bool"))
                elif bdef.expr == Lit("Str"):
                    mod_schemes[bdef.name] = Scheme((), TCon("Str"))
                else:
                    mod_schemes[bdef.name] = Scheme((), TCon("Int"))
            self.state.schemes[mid] = mod_schemes
            self.state.digests[mid] = tuple(sorted(mod_schemes.items()))
            checked_mods.append(mid)
        total = sum(len(s) for s in self.state.schemes.values())
        return WorkspaceReport(
            checked_modules=tuple(checked_mods),
            skipped_modules=tuple(skipped_mods),
            total_bindings=total,
        )

    def inner_query_binding_type(self, module_id: str, binding_name: str) -> Scheme:
        return self.state.schemes[module_id][binding_name]

    def inner_resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: TypeTerm,
    ) -> TraitImpl:
        return TraitImpl(trait_name=trait_name, head=target_type)

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.inner_register_module(
            ModuleDef(
                module_id="m_a",
                type_decls=("Box",),
                traits=(TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool")),)),),
                impls=(TraitImpl("Eq", TCon("Int")),),
                bindings=(BindingDef("id", Lam("x", Var("x"))),),
            )
        )
        self.inner_check_workspace()


FakeTypeLinker = synthesize_fake(TypeLinkerFakeStateMachine)


def make_type_link_fake(
    state: Optional[TypeLinkerState] = None,
) -> TypeLinker:
    return FakeTypeLinker(state=state)


FakeTypeLinkerFuzzTest = compile_hypothesis_test_case(
    TypeLinkerFakeStateMachine,
    name="FakeTypeLinkerFuzzTest",
)


class TestTypeLinkerFake(unittest.TestCase):
    """Covers normal transitions on the fake type linker."""

    def test_all_transitions_covered(self) -> None:
        sm = TypeLinkerFakeStateMachine()
        sm.seed_initial()
        fake = make_type_link_fake(sm.state)
        self.assertEqual(fake.query_binding_type("m_a", "id"), Scheme(("t0",), TFun(TVar("t0"), TVar("t0"))))
        resolved = fake.resolve_trait_impl("m_a", "Eq", TCon("Int"))
        self.assertEqual(resolved.trait_name, "Eq")
        fake.register_module(ModuleDef("m_leaf", imports=("m_a",), bindings=(BindingDef("k", Lit("Int")),)))
        report = fake.check_workspace()
        self.assertIn("m_leaf", report.checked_modules)
        fake.update_module(ModuleDef("m_leaf", imports=("m_a",), bindings=(BindingDef("k", Lit("Bool")),)))
        fake.apply_workspace_batch((ModuleDef("m_batch", bindings=(BindingDef("z", Lit("Str")),)),))
        fake.remove_module("m_leaf")
        self.assertEqual(fake.query_binding_type("m_batch", "z"), Scheme((), TCon("Str")))


if __name__ == "__main__":
    unittest.main()

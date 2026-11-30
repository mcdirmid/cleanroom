# Concrete scenarios for type_link_old_impl implementation

1. **Orphan and overlap coherence enforcement**: Module `traits` defines `TraitDef("Eq", "a", (), (MethodSig("eq", (TVar("a"),), TCon("Bool", ())),))`. Module `orphan_mod` imports `traits` without declaring `Int` and adds `TraitImpl("Eq", TCon("Int", ()))`; `check_workspace()` raises `TraitCoherenceError`. Module `overlap_mod` declares `TraitImpl("Eq", TCon("Box", (TVar("a"),)))` and `TraitImpl("Eq", TCon("Box", (TCon("Int", ()),)))` with local `type_decls=("Box",)`; `check_workspace()` raises `TraitCoherenceError`.
2. **Supertrait entailment and cycle rejection**: Module `ord_mod` declares `TraitDef("Ord", "a", ("Eq",), ())` and `TraitImpl("Ord", TCon("MyId", ()))` without `TraitImpl("Eq", TCon("MyId", ()))`; `check_workspace()` raises `TraitCoherenceError`.
3. **Update cycle rollback**: `a` -> `b` are registered and checked. `update_module` attempts to make `a` import `b`; `ModuleDependencyCycleError` is raised and `a` retains its prior `ModuleDef` and checked state.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T18:40:00Z
LAST_CHANGED: 2026-11-18T18:40:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
-->

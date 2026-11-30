<!-- File: type_link_old.md -->
# Edge cases for type_link_old

## Module registration, update, and removal

- Registering a module with an empty body (`imports=()`, `type_decls=()`, `traits=()`, `impls=()`, `bindings=()`) succeeds in an unchecked state with `is_module_checked` False and `recheck_count` 0 [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_empty_module]
- Registering a module whose `module_id` is already registered raises `DuplicateModuleError` without altering existing module definitions, checked states, or `recheck_count` values [slug:type_link_old.register.duplicate] [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_duplicate_noop]
- Registering a module that lists its own `module_id` in `imports` raises `ModuleDependencyCycleError` before modifying the workspace [slug:type_link_old.register.self_cycle] [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_self_import_cycle]
- Registering a module with an unregistered import raises `MissingImportError`, whereas listing the same registered `module_id` multiple times in `imports` is permitted [slug:type_link_old.register.missing_import] [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_duplicate_and_missing_imports]
- Updating an unregistered `module_id` raises `UnknownModuleError` [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_module]
- Updating a checked module with an unregistered import raises `MissingImportError` without overwriting the existing definition or invalidating its checked state [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import_noop]
- Updating a module to introduce a self-cycle or multi-hop directed cycle across existing imports raises `ModuleDependencyCycleError` and leaves prior definitions and checked flags intact [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_multihop_cycle_rollback]
- Updating a checked upstream module marks the module itself and all transitive reverse-dependents across multi-hop chains and diamonds unchecked while keeping unrelated modules checked [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_invalidation]
- Removing an unregistered `module_id` raises `UnknownModuleError`, and removing a module still referenced in another module's `imports` raises `MissingImportError` without removing it [slug:type_link_old.remove.unknown] [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_unknown_or_imported]
- Removing an unreferenced module succeeds and causes `is_module_checked(module_id)` to return False and `recheck_count(module_id)` to return 0 [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_resets_accessors]

## Workspace batches and incremental checking

- Applying an empty batch (`upserts=()`, `removals=()`) on an empty workspace returns `WorkspaceReport(checked_modules=(), skipped_modules=(), total_bindings=0)`, and on an already-certified workspace returns `checked_modules=()` with all certified modules in `skipped_modules` [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty_noop]
- Removing an unregistered module or a module still imported by a surviving un-updated module in `apply_workspace_batch` raises `UnknownModuleError` or `MissingImportError` with full state rollback [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_error_rollback]
- Atomically removing a module while updating its dependent in the same batch to drop the import succeeds, whereas upserting a module that still imports a module removed in the same batch raises `MissingImportError` [slug:type_link_old.batch.missing_import] [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_simultaneous_remove_and_import]
- Introducing a mutual dependency cycle between two upserted modules in `apply_workspace_batch` raises `ModuleDependencyCycleError` and rolls back all batch changes [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_mutual_cycle_rollback]
- Removing and re-upserting the same `module_id` in one `apply_workspace_batch` discards its prior certified snapshot, resets its `recheck_count` to 1, and forces downstream dependents to re-check even when the replacement signature is identical [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_remove_and_reupsert_resets_snapshot]
- Batch failure due to `TraitCoherenceError` or `TypeCheckError` in any module after earlier upserts in the batch leaves all registered modules, snapshots, and `recheck_count` values unchanged [slug:type_link_old.batch.coherence_error] [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_check_failure_atomic_rollback]
- Calling `check_workspace` on a multi-hop diamond DAG checks unchecked modules in dependency-first topological order and reports `total_bindings` summed across both `checked_modules` and `skipped_modules` [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_diamond_topo_and_total_bindings]
- Updating an upstream module with alpha-equivalent binding changes and no `TraitDef` or `TraitImpl` changes triggers early cutoff, placing downstream dependents in `skipped_modules` without incrementing their `recheck_count` [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_skips_dependents]
- Updating an upstream module to add or alter a `TraitDef` or `TraitImpl` disables early cutoff and forces downstream dependents to be re-checked even when exported binding schemes remain unchanged [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_trait_change_bypasses_cutoff]

## Hindley-Milner inference, scoping, records, and value restriction

- Unqualified `Var` resolves local `Lam`/`Let` parameters first, then module-local bindings, then direct `imports` in declared order (first match wins), whereas qualified `Var("<module_id>.<binding_name>")` bypasses local shadowing and raises `TypeCheckError` if `<module_id>` is not directly imported [slug:type_link_old.check.type_error] [slug:edge.type_link_old.var_resolution_shadowing_and_qualified]
- Referencing a binding exported by a transitively imported module without declaring that module in direct `imports` raises `TypeCheckError` [slug:type_link_old.check.type_error] [slug:edge.type_link_old.transitive_binding_not_visible]
- Self-application (`Lam("x", App(Var("x"), Var("x")))`) triggers an occurs-check failure and raises `TypeCheckError` [slug:type_link_old.check.type_error] [slug:edge.type_link_old.occurs_check_self_application]
- Passing an unsupported `Lit.kind` outside `"Int"`, `"Bool"`, and `"Str"`, or applying a non-function or mismatched argument type in `App`, raises `TypeCheckError` [slug:type_link_old.check.type_error] [slug:edge.type_link_old.invalid_literal_or_app_mismatch]
- `Let` generalizes syntactic values over `FTV(ty) - FTV(Gamma)` to allow multi-type instantiation (e.g., applying a let-bound identity function to both `Int` and `Bool`), whereas `Lam`-bound parameters remain monomorphic [slug:type_link_old.check.type_error] [slug:edge.type_link_old.let_poly_vs_lambda_mono]
- Top-level expansive expressions (e.g., `App`, `FieldAccess`, `TraitMethodCall`, `Record` containing an expansive field, or `Let` with an expansive value or body) that retain ungeneralized free type variables raise `TypeCheckError`, whereas expansive expressions with closed concrete types succeed [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.value_restriction_expansive_vs_concrete]
- Empty records (`Record(())`) infer an empty `TRecord(())`, structurally equivalent records with permuted field orders unify cleanly, and `FieldAccess` on a non-record or missing field raises `TypeCheckError` [slug:type_link_old.check.type_error] [slug:edge.type_link_old.record_empty_permutation_and_missing_field]
- Duplicate field names in a `Record` literal, unification `TRecord`, trait `MethodSig`, `TraitImpl` head/bounds, or `assoc_bindings` raise `TypeCheckError` or `TraitCoherenceError` [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.duplicate_record_fields_everywhere]

## Trait coherence, context reduction, and queries

- Declaring duplicate method names or duplicate `assoc_types` on a `TraitDef`, or forming a direct or multi-trait supertrait cycle across modules, raises `TraitCoherenceError` [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.trait_duplicate_members_or_supertrait_cycle]
- Defining a `TraitImpl` where neither `trait_name` is local nor the outermost head `TCon` is in local `type_decls` (including bare `TVar`, `TFun`, `TRecord`, or imported `TCon` for an imported trait) violates the orphan rule and raises `TraitCoherenceError` [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.trait_orphan_rule_violations]
- Declaring two visible `TraitImpl` entries for the same trait whose freshened heads unify (e.g., `Box[Int]` and `Box[a]`, or colliding impls merged from two branches of a diamond import) raises `TraitCoherenceError` [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.trait_overlapping_impls_diamond]
- A `TraitImpl` for a trait with supertraits raises `TraitCoherenceError` if a supertrait has no matching visible `TraitImpl` for `impl.head` or if the supertrait impl's required bounds are not entailed by `impl.bounds` [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.trait_supertrait_entailment_failure]
- `TraitMethodCall` referencing an unknown or non-visible `trait_name` or an unknown `method_name` raises `TraitCoherenceError`, while mismatched argument count or types raise `TypeCheckError` [slug:type_link_old.check.coherence_error] [slug:type_link_old.check.type_error] [slug:edge.type_link_old.trait_method_call_unknown_or_mismatch]
- Context reduction raises `TraitCoherenceError` when a non-`TVar` constraint target fails to one-way pattern-match any visible `TraitImpl` head, while `TVar` constraints remain residual in the scheme [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.context_reduction_non_tvar_unmatched]
- Generalizing an expression or mutually recursive binding SCC whose reduced constraints mention a quantified variable absent from `FTV(body)` raises `TraitCoherenceError` [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.scc_ambiguous_constraint_variable]
- Recursive concrete constraint discharge succeeds at nesting depth 32 and raises `TraitCoherenceError` on cyclic bounds or when depth exceeds 32 [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.bound_discharge_depth_32_boundary]
- `query_binding_type` raises `UnknownModuleError` for unregistered modules and `TypeCheckError` for unchecked modules or missing bindings, and returns an alpha-normalized `Scheme` with quantified variables renamed `t0`, `t1`, ... in first-appearance pre-order [slug:type_link_old.query.unknown_module] [slug:type_link_old.query.missing_or_unchecked] [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_binding_errors_and_alpha_norm]
- `resolve_trait_impl` raises `UnknownModuleError` for unregistered modules, resolves visible impls across `module_id`'s transitive import closure, and raises `TraitCoherenceError` when `trait_name` is not visible or when zero or multiple visible impls unify with `target_type` [slug:type_link_old.resolve.unknown_module] [slug:type_link_old.resolve.error] [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_trait_impl_transitive_and_ambiguous]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-22T10:26:57Z
LAST_CHANGED: 2026-11-22T10:28:44Z
CHANGES:
- [2026-11-22T10:28:44Z] [kind:new] [Lines: 1-50] [Scope: type_link_old] Delta: Enumerated contracted edge cases with unique [slug:edge.type_link_old.*] identifiers across lifecycle, batching, HM inference, and trait coherence | Why: Capture boundary conditions, degenerate inputs, diamond topologies, and rollback scenarios from low/type_link_old.pyi
-->


<!-- File: type_link_old_impl.md -->
# Edge cases for type_link_old_impl

## DAG invariance, state initialization, and error rollback

- Any sequence of `register_module`, `update_module`, `remove_module`, and `apply_workspace_batch` preserves strict import DAG acyclicity, rejecting self-cycles and multi-hop cycles before mutating workspace state [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.dag_invariant_across_mutations]
- Newly registered modules initialize with `is_module_checked` False and `recheck_count` 0 without modifying existing modules' checked flags or `recheck_count` values [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_initial_state_isolation]
- Failed `update_module` due to a missing import or introduced cycle preserves the prior `ModuleDef`, certified signature snapshot, checked state, and downstream dependents' checked states [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_rollback_preserves_snapshot]
- Failed `check_workspace` on a downstream module after an upstream module in the same pass passed rolls back all staged certified snapshots, checked flags, and `recheck_count` values so no partial pass persists [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_partial_pass_full_rollback]
- Failed `apply_workspace_batch` at any stage (removal validation, import resolution, cycle detection, trait coherence, or Hindley-Milner inference) leaves `module_ids()`, `get_module()`, `is_module_checked()`, `recheck_count()`, and certified snapshots identical to pre-batch state [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_staged_atomicity_on_late_error]

## Incremental early cutoff and signature digests

- Updating an upstream module with alpha-equivalent binding definitions (preserving sorted exported `(binding_name, alpha_normalized_scheme)` pairs, `type_decls`, `TraitDef` entries, and `TraitImpl` entries) skips downstream modules whose own definitions, direct imports, and transitive impl closures are unchanged [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_alpha_equivalent_skip]
- Reordering `ModuleDef.imports` on a dependent module or modifying its own definition prevents early cutoff for that module even when its upstream modules' signature digests are unchanged [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_disabled_on_local_or_import_change]
- Adding, removing, or modifying a `TraitDef`, `TraitImpl`, or `type_decls` entry in an upstream module alters its exported signature digest or downstream transitive impl closure, forcing downstream re-checks even when exported binding schemes are unchanged [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_invalidated_by_trait_or_type_decl]
- Removing and re-upserting the same `module_id` in a single `apply_workspace_batch` discards its prior certified snapshot, sets `recheck_count` to 1, and disables early cutoff for downstream dependents [slug:type_link_old.batch.commit_ok] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_remove_upsert_discards_cutoff]

## Unification, projection normalization, SCCs, and visibility closure

- Homomorphic substitution distributes over nested `TCon`, `TFun`, `TRecord`, and `TProj` while guarding against `TVar(v) -> TVar(v)` self-bindings, and structural unification decomposes sorted `TRecord` fields and matching unnormalized `TProj` pairs with `v in FTV(T)` occurs-check [slug:type_link_old.check.type_error] [slug:edge.type_link_old_impl.substitution_self_guard_and_structural_unification]
- Associated type projection `TProj(target, trait_name, assoc_name)` normalizes via one-way pattern matching against visible `TraitImpl` heads (without instantiating variables inside `target`), substitutes into `assoc_bindings`, and uses a seen-projection guard to prevent infinite projection cycles [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old_impl.tproj_one_way_match_and_cycle_guard]
- Tarjan SCC partitioning extracts only free unqualified `Var` edges among module bindings (ignoring `Lam`/`Let`-shadowed names and qualified `<mod>.<name>` references), sharing monomorphic variables across mutually recursive bindings in the same SCC before joint generalization [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old_impl.tarjan_scc_shadowing_and_joint_gen]
- Context reduction drops supertrait-subsumed constraints on the same target (e.g., dropping a supertrait constraint when its subtrait constraint on the identical target is present) and enforces the depth-32 bound on recursive concrete constraint discharge [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old_impl.context_reduction_supertrait_subsumption]
- Alpha-normalization sorts `TRecord` fields, canonicalizes reduced constraints, and renames quantified variables in first-appearance pre-order over `(body, constraints)` to `t0`, `t1`, ... so structurally equivalent polymorphic schemes yield identical digests [slug:type_link_old.query.ok] [slug:edge.type_link_old_impl.alpha_normalization_preorder_and_sorted_records]
- Visibility closure collects bindings, `type_decls`, and `TraitDef`s exclusively from direct `imports` while collecting `TraitImpl`s across the transitive import closure, and `resolve_trait_impl` freshens candidate impl heads before unifying with `target_type` to prevent variable capture [slug:type_link_old_impl.inv.coherence] [slug:type_link_old.resolve.ok] [slug:edge.type_link_old_impl.visibility_closure_and_head_freshening]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-22T11:06:22Z
LAST_CHANGED: 2026-11-22T10:28:51Z
CHANGES:
- [2026-11-22T10:28:51Z] [kind:new] [Lines: 1-25] [Scope: type_link_old_impl] Delta: Enumerated implementation edge cases with unique [slug:edge.type_link_old_impl.*] identifiers across rollback, cutoff, unification, and SCCs | Why: Capture DAG invariants, staged atomicity, early cutoff, and type_link_old_ext mechanics from low/type_link_old_impl.pyi
CROSS_QA_A_AUDIT: 2026-11-22T11:06:22Z
CROSS_QA_B_AUDIT: 2026-11-22T11:06:23Z
PRE_REQ_AUDIT: 2026-11-22T11:00:51Z
TEST_REQ_AUDIT: 2026-11-22T11:05:33Z
-->

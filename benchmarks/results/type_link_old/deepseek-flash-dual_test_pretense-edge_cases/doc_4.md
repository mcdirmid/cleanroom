<!-- File: type_link_old.md -->
# Edge cases for type_link_old

- Registering a module whose `module_id` is already registered raises `DuplicateModuleError` and leaves the existing module definition, checked flag, and re-check count untouched [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate].
- Registering a module that lists itself in `imports` raises `ModuleDependencyCycleError` as a single-element self-cycle rather than `MissingImportError` [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_cycle].
- Registering a module with any import absent from the workspace raises `MissingImportError` and records nothing, including when only the last of several imports is missing [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_missing_import].
- A module with empty `imports` is a legal root registration and succeeds as long as its id is unique [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_empty_imports_root].
- Repeated identical entries in `imports` are permitted at registration when the module is registered, and duplicate registered imports do not trigger `MissingImportError` [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_duplicate_import_entries].
- A successful registration marks only the new module unchecked and does not reset or bump `recheck_count` for any already-registered module [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_isolated_state].
- Updating an unregistered `module_id` raises `UnknownModuleError` and performs no registration side effect [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_no_register].
- An update whose new `imports` would make the module import itself raises `ModuleDependencyCycleError` and preserves the prior definition and checked state [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_self_cycle_rollback].
- An update that closes a multi-hop cycle (A imports B, B imports A) raises `ModuleDependencyCycleError` and must roll back the staged import graph entirely [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_multihop_cycle_rollback].
- An update introducing an import that is not registered raises `MissingImportError` before any replacement is committed [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import_rollback].
- A valid update marks every transitive reverse-dependent unchecked, not just direct importers, across arbitrarily deep chains and diamond fan-in [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_dependents].
- Applying an update whose definition is byte-identical to the prior one still replaces the definition and marks the module and its dependents unchecked, deferring cutoff to `check_workspace` [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_identical_redefinition].
- Removing an unregistered `module_id` raises `UnknownModuleError` and does not disturb any registered module [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown].
- Removing a module that any surviving registered module still lists in `imports` raises `MissingImportError` and retains the module and its state [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported].
- A leaf module with no importers can be removed and subsequently re-registered as a fresh module with re-check count zero [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_leaf_then_reregister].
- Removing a module that imports others succeeds, because only inbound importers block removal [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_module_with_imports].
- An empty batch with no upserts or removals returns `checked_modules=()` and places every already-certified module in `skipped_modules` via early cutoff [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty_cutoff].
- Removing and upserting the same `module_id` in one batch treats it as a fresh registration with `recheck_count` 1 and bypasses early cutoff [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_remove_then_upsert_same_id].
- A batch removal that is unregistered, or that remains imported by a module surviving the same batch, raises `UnknownModuleError` or `MissingImportError` with no partial commitment [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_error].
- A batch whose resulting import graph contains a directed cycle of length two or greater raises `ModuleDependencyCycleError` and commits nothing [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle].
- A batch leaving any resulting module with an unregistered import raises `MissingImportError`, covering imports introduced by upserts and imports orphaned by removals [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import].
- When any batch coherence or type check fails, the entire batch rolls back so prior module definitions, certified snapshots, and re-check counts are unchanged [slug:type_link_old.batch.coherence_error] [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_full_rollback].
- A batch error raised while checking a later module must not leave earlier successfully staged or committed modules visible [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_partial_failure_atomicity].
- Checking a workspace with zero unchecked modules returns an empty `checked_modules` and performs no re-checking [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_nothing_pending].
- Duplicate field names in any `TRecord` appearing in an expression, unification, trait method signature, impl head/bound, or assoc binding raise `TypeCheckError` or `TraitCoherenceError` [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields].
- Generalizing a binding or recursive SCC whose reduced constraints mention a quantified variable absent from `FTV(body)` raises `TraitCoherenceError` [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_scc_ambiguity].
- A top-level expansive expression that retains ungeneralized free type variables raises `TypeCheckError` under the value restriction [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction].
- Recursive concrete constraint discharge that revisits a constraint or exceeds depth 32 raises `TraitCoherenceError` instead of looping forever [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_cyclic_bound_depth].
- An impl violating the orphan rule, overlapping another visible head, duplicating trait methods or assoc types, or failing supertrait entailment raises `TraitCoherenceError` [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_overlap_supertrait].
- An updated module whose normalized exported signature digest matches its certified snapshot skips its downstream dependents, while any `TraitDef` or `TraitImpl` change forces dependent re-checking [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_trait_change_blocks_cutoff].
- Modules are verified in deterministic dependency-first topological order, so a dependent is never checked before its imports even when several valid orders exist [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_dependency_first_order].
- Querying an unregistered module raises `UnknownModuleError`, distinct from an unchecked module or absent binding that raises `TypeCheckError` [slug:type_link_old.query.unknown_module] [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_unknown_vs_unchecked].
- A binding whose inferred type is only alpha-equivalent to the declared form is returned canonicalized to `t0`, `t1`, ... variables with sorted record fields [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalized].
- Resolving against an unregistered `module_id` raises `UnknownModuleError`, while a trait invisible in the closure raises `TraitCoherenceError` [slug:type_link_old.resolve.unknown_module] [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_visibility_scope].
- Resolution requires exactly one impl: zero visible matches and two unifiable heads both raise `TraitCoherenceError`, and impls outside the module's transitive closure are ignored [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_unique_match_only].
- Unification with occurs check rejects binding `TVar(v)` to a term containing `v`, including indirect self-reference through `TCon`, `TFun`, `TRecord`, or `TProj`, raising `TypeCheckError` [slug:type_link_old.check.type_error] [slug:edge.type_link_old.unify_occurs_check].
- Degenerate type terms such as zero-argument `TCon`, empty `TRecord`, and `TProj` whose target normalizes back to itself must settle without nontermination or spurious mismatches [slug:type_link_old.check.type_error] [slug:edge.type_link_old.degenerate_type_terms].

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-21T05:16:31Z
LAST_CHANGED: 2026-11-21T05:18:05Z
CHANGES:
- [2026-11-21T05:18:05Z] [kind:new] [Lines: 1-39] [Scope: register_module,update_module,remove_module,apply_workspace_batch,check_workspace,query_binding_type,resolve_trait_impl] Delta: Authored 37 concise edge cases covering registration/update/removal faults, batch atomic rollback, check ordering, early cutoff, query and trait resolution boundaries. | Why: Enumerates contracted TypeLinker boundary conditions with unique edge slugs for downstream test coverage.
-->


<!-- File: type_link_old_impl.md -->
# Edge cases for type_link_old_impl

- Registering a module stores it unchecked with an initial `recheck_count` of 0, and `is_module_checked` returns False until a successful check certifies it [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_zero_recheck].
- A rejected registration (duplicate id, self-import, or missing import) leaves `module_ids`, every existing checked flag, and every re-check count exactly as before [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_reject_no_state].
- When an update fails import validation or cycle detection, the prior `ModuleDef` and its certified snapshot survive, and transitive dependents keep their checked flags rather than being spuriously invalidated [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_error_preserves_dependents].
- An update validates `imports` and DAG acyclicity on a staged graph before committing, so a rejected cycle never becomes visible through `get_module` or `module_ids` [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.update_staged_validation].
- A successful update marks transitive reverse-dependents unchecked, but their re-check counts stay unchanged until `check_workspace` actually re-checks them [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_defer_counts].
- Removing a module purges its definition, certified snapshot, and check state, so a later `is_module_checked` returns False and `recheck_count` returns 0 for that id [slug:type_link_old.remove.ok] [slug:edge.type_link_old_impl.remove_purges_state].
- Any batch failure at any validation or checking stage leaves all registered modules, certified snapshots, and re-check counts completely unchanged; partially staged upserts are never observable [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_no_partial_commit].
- A batch that fails on a late coherence check after earlier staged modules type-checked successfully still rolls back those earlier staged modules [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_late_failure_rollback].
- A successful batch commits every upsert and removal atomically before returning its `WorkspaceReport`, and its counts reflect the post-commit state only [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_report_after_commit].
- Removing and upserting the same id within one batch yields a fresh registration with `recheck_count` 1 and a cleared prior snapshot, not an update of the old state [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old_impl.batch_remove_upsert_reset].
- A batch containing only removals of leaves still runs coherence and type checking over the surviving workspace and can fail without committing the removals [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_removal_only_failure].
- A coherence or type failure during `check_workspace` preserves all prior certified snapshots and re-check counts, so a failed pass never leaves half-certified modules [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_rollback_snapshots].
- Early cutoff compares the alpha-equivalent exported digest, so renaming quantified variables `t0`, `t1`, ... in a re-defined upstream module alone does not force dependent re-checking [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_alpha_equivalent_cutoff].
- Early cutoff requires the dependent's own definition, direct imports, and transitive trait implementation closure to be unchanged as well as an identical upstream digest [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_cutoff_closure_unchanged].
- Adding or removing a `TraitImpl` in an upstream module disables early cutoff for dependents even when every exported binding scheme digit is unchanged [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old_impl.check_trait_impl_blocks_cutoff].
- A digest change confined to `type_decls` or canonicalized `TraitDef` entries still invalidates dependents, since the digest covers all three exported facets [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_digest_covers_decls].
- Re-running `check_workspace` on a fully certified workspace returns an empty `checked_modules` and does not bump any `recheck_count` [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_idempotent_noop].
- In a multi-hop chain A imports B imports C, updating C marks both B and A unchecked, and a single `check_workspace` re-checks each exactly once in dependency-first order [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_chain_single_pass].
- In a diamond where B and C both import A and D imports B and C, updating A re-checks D only after both B and C, and D is re-checked exactly once despite two import paths [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.check_diamond_single_visit].
- `recheck_count` increments by exactly one per actual re-check pass, never on mere invalidation, and re-invalidating an already-unchecked module does not double count [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.recheck_count_per_pass].
- `recheck_count` returns 0 and `is_module_checked` returns False for an unregistered id without raising [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.test_accessor_unregistered_defaults].
- A registered but not yet checked module reports an unchecked state and cannot be queried for binding types, which raises `TypeCheckError` instead of silently triggering a check [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old_impl.query_before_check].
- The visibility closure for `resolve_trait_impl` follows imports transitively but excludes impls declared in modules outside that closure, even if globally unique and unifiable [slug:type_link_old.resolve.ok] [slug:edge.type_link_old_impl.resolve_excludes_outside_closure].
- Resolution freshens impl head variables before unifying, so an impl with a polymorphic head matches multiple concrete targets while still rejecting a second overlapping head [slug:type_link_old.resolve.error] [slug:edge.type_link_old_impl.resolve_freshened_heads].
- `module_ids` reflects removals immediately and stays deterministic across repeated queries on an unchanged workspace, including the empty-workspace case [slug:type_link_old.remove.ok] [slug:edge.type_link_old_impl.module_ids_after_removal].
- A census-only module with zero bindings contributes 0 to `total_bindings` yet still participates in digest comparison through its type declarations and traits [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old_impl.total_bindings_zero].
- Certified modules satisfy the acyclic-DAG and coherence invariants, so a workspace batch that would certify a module with an illegal supertrait cycle or overlapping heads fails wholesale rather than certifying that module [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.inv_coherence_enforced].
- `get_module` on a registered module returns the exact committed `ModuleDef` (field-for-field), including defaulted empty tuples for imports, traits, impls, and bindings, after register, update, and batch commit [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.get_module_exact_roundtrip].

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-21T06:26:56Z
LAST_CHANGED: 2026-11-21T05:18:14Z
CHANGES:
- [2026-11-21T05:18:14Z] [kind:new] [Lines: 1-30] [Scope: register_module,update_module,remove_module,apply_workspace_batch,check_workspace,resolve_trait_impl] Delta: Authored 28 impl-level edge cases for state transitions, staged batch atomicity, rollback preservation, digest-based early cutoff, counters, and visibility closure. | Why: Documents contractual state-invariant boundaries for TypeLinkerImpl with unique edge slugs.
CROSS_QA_A_AUDIT: 2026-11-21T06:26:54Z
CROSS_QA_B_AUDIT: 2026-11-21T06:26:56Z
PRE_REQ_AUDIT: 2026-11-21T06:25:11Z
TEST_REQ_AUDIT: 2026-11-21T06:21:27Z
-->

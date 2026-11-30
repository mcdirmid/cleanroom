<!-- File: type_link_old.md -->
# Edge cases for type_link_old

## Registration and removal boundaries

- Registering a module whose `imports` contains its own `module_id` raises `ModuleDependencyCycleError` whose `cycle` tuple is the closed walk `(module_id, module_id)`, and records nothing. [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_import]
- Registering a module with a single unregistered import among many, including an empty-string `module_id` import, raises `MissingImportError` with `module_id` and `missing_import` populated. [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_one_missing_import]
- Registering an already-registered `module_id` raises `DuplicateModuleError` even when the new `ModuleDef` is field-for-field identical to the stored one. [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_identical_duplicate]
- Registering a degenerate module with empty `imports`, `type_decls`, `traits`, `impls`, and `bindings` records it as registered and unchecked with a zero re-check count. [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_empty_module]
- Registering a module with an empty-string `module_id` is treated as an ordinary identifier key, so a second empty-string registration collides via `DuplicateModuleError`. [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_empty_id]
- Updating an unregistered `module_id` raises `UnknownModuleError` without creating or modifying any module. [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_id]
- Updating a module so that one of its imports is no longer registered raises `MissingImportError` and leaves the prior module definition and certification state intact. [slug:type_link_old.update.missing_import] [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old.update_drops_import]
- Updating a module to import a registered downstream dependent raises `ModuleDependencyCycleError` whose `cycle` tuple is a closed walk that repeats the starting module as its last element (for `a -> b -> a` it is `("a", "b", "a")`), and the prior import graph is retained. [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_introduces_cycle]
- Updating the root of a multi-hop import chain marks the module and every transitive dependent at arbitrary depth unchecked, not merely its direct importers. [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_multihop_invalidate]
- Updating a module with no dependents marks only that module unchecked and leaves all other modules' checked state and counts untouched. [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_leaf_only]
- Removing an unregistered `module_id` raises `UnknownModuleError` and changes nothing. [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown_id]
- Removing a module that any surviving registered module directly imports raises `MissingImportError` and keeps the module registered. [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported]
- Removing a module that no surviving module imports succeeds, and removing it after its importers rather than before avoids the blocked-removal path. [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_unimported]

## Batch atomicity

- An empty batch on an empty workspace with no upserts and no removals commits nothing and returns a report whose `checked_modules`, `skipped_modules`, and `total_bindings` are all empty. [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty]
- A batch whose `removals` names an unregistered module raises `UnknownModuleError` and rolls back every staged upsert. [slug:type_link_old.batch.removal_error] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_remove_unknown]
- A batch that removes a module still imported by a surviving module, including a survivor upserted in the same batch, raises `MissingImportError` and leaves all state unchanged. [slug:type_link_old.batch.removal_error] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_remove_still_imported]
- A batch whose upserted module declares an import missing from the resulting workspace raises `MissingImportError` before any commit. [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import]
- A batch that closes a cycle spanning three or more modules, including a cycle not involving any upserted module head, raises `ModuleDependencyCycleError` and commits nothing. [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_multi_module_cycle]
- A batch whose last-checked module fails type inference raises `TypeCheckError` and rolls back earlier successful upserts and removals in the same batch. [slug:type_link_old.batch.type_error] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_type_error_late]
- A batch whose module fails orphan legality, impl overlap, supertrait entailment, or duplicate-field well-formedness raises `TraitCoherenceError` and rolls back the whole batch. [slug:type_link_old.batch.coherence_error] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old.batch_coherence_error]
- A batch upsert that references a module upserted later in the same `upserts` sequence validates against the resulting staged graph, so forward references inside one batch succeed. [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_forward_reference]
- A batch that upserts an existing module clears that module's checked state on success, forcing its next `check_workspace` to re-check it. [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_upsert_rechecks]

## Incremental checking and early cutoff

- `check_workspace` with no unchecked modules returns an empty `checked_modules` tuple, reports every already-certified module in `skipped_modules` under the clean-state rule in dependency-first order, and does not increment any `recheck_count`. [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_noop]
- In a diamond import graph, an unchanged shared ancestor is checked once and each dependent is visited once in deterministic dependency-first order. [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_diamond_order]
- An upstream update whose exported signature digest is unchanged, including an alpha-rename-only or field-reorder-only change to bindings, skips its downstream dependents. [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_early_cutoff_alpha]
- An upstream update that alters only `traits` or `impls` invalidates all transitive dependents even when the exported binding digest is identical. [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_trait_invalidates_dependents]
- A coherence failure partway through a pass raises `TraitCoherenceError` and preserves all prior certified snapshots and re-check counts, including for modules already re-checked earlier in that pass. [slug:type_link_old.check.coherence_error] [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old.check_coherence_rollback]
- A type inference failure partway through a pass raises `TypeCheckError` and preserves all prior certified snapshots and re-check counts. [slug:type_link_old.check.type_error] [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old.check_type_error_rollback]
- A module skipped by early cutoff keeps its stale re-check count while only actually re-checked modules increment theirs. [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_skipped_count_stable]

## Query and impl resolution

- Querying a binding on an unregistered `module_id` raises `UnknownModuleError` even if a same-named binding exists in the transitive import closure. [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_unknown_module]
- Querying a registered but unchecked module raises `TypeCheckError` before binding existence is considered. [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_unchecked_module]
- Querying a checked module for an absent binding name raises `TypeCheckError` with the offending `binding_name`. [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_missing_binding]
- Returning a scheme sorts `TRecord` fields, canonicalizes constraints, and renames quantified variables `t0`, `t1`, ... in first-appearance pre-order over body then constraints. [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalized]
- Resolving a trait impl on an unregistered `module_id` raises `UnknownModuleError` regardless of whether the trait is visible elsewhere. [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_unknown_module]
- Resolving a trait with zero visible implementations, or a trait impl living only in a module outside `module_id`'s closure, raises `TraitCoherenceError`. [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_no_visible_impl]
- Resolving a target type that unifies with two visible freshened impl heads raises `TraitCoherenceError` rather than selecting arbitrarily. [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_ambiguous_impl]
- Resolving a parameterized target with fresh variables succeeds against the unique generic impl head, and bounds are ignored during head matching. [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_parametric_target]

## Trait method dispatch

- `MethodSig.params` enumerates only the method argument types and never includes the receiver, so `TraitMethodCall` has a valid arity if and only if `len(args) == len(params)`, with `receiver` checked separately against the trait's `type_param`; any mismatch raises `TypeCheckError`. [slug:type_link_old.check.type_error] [slug:edge.type_link_old.method_call_arity]
- A `TraitMethodCall` whose `trait_name` is outside the module's visible closure raises `TraitCoherenceError` under the invisible-trait resolution rule rather than `TypeCheckError`. [slug:type_link_old.resolve.error] [slug:edge.type_link_old.method_call_invisible_trait]
- A `TraitMethodCall` whose `method_name` is absent from the visible `TraitDef.methods` raises `TypeCheckError` as a failed binding lookup. [slug:type_link_old.check.type_error] [slug:edge.type_link_old.method_call_unknown_method]
- A `TraitMethodCall` whose receiver type unifies with zero or with multiple visible impl heads raises `TraitCoherenceError` instead of defaulting to an impl. [slug:type_link_old.resolve.error] [slug:edge.type_link_old.method_call_dispatch_ambiguity]
- A `TraitMethodCall` with zero arguments and a zero-length `params` tuple is well-formed, while one extra argument against empty `params` raises `TypeCheckError`. [slug:type_link_old.check.type_error] [slug:edge.type_link_old.method_call_zero_arity]

## Type-term and unification boundaries

- Two `TCon` terms unify only with identical names and identical arities, so a zero-arity `TCon` unifies only with the same name and a same-name different-arity pair fails. [slug:edge.type_link_old.unify_tcon_arity]
- Two `TRecord` terms unify only when their field-name sets are identical and corresponding types unify pairwise in sorted field-name order. [slug:type_link_old.query.ok] [slug:edge.type_link_old.unify_record_sorted]
- Unifying a `TVar` with a term containing that same variable, including inside a nested `TFun` or `TProj`, fails the occurs check instead of building an infinite type. [slug:type_link_old.check.type_error] [slug:edge.type_link_old.unify_occurs_check]
- An unnormalized `TProj` on a `TVar` never unifies with a concrete `TCon`, `TFun`, or `TRecord`, while two unnormalized projections unify only with equal `trait_name`/`assoc_name` and unifiable targets. [slug:edge.type_link_old.unify_proj_var]
- A cyclic associated-type projection chain raises `TraitCoherenceError` instead of normalizing forever. [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.proj_cyclic]
- A `TRecord` with duplicate field names inside a `MethodSig`, impl head/bound, or `assoc_bindings` value raises `TraitCoherenceError`. [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.record_duplicate_fields]

## Generalization, SCCs, and constraints

- Two top-level bindings with the same `BindingDef.name` in one module raise `TypeCheckError` before inference. [slug:type_link_old.check.type_error] [slug:edge.type_link_old.binding_duplicate_names]
- Mutually recursive top-level bindings partitioned into one SCC share monomorphic variables during inference and generalize jointly instead of failing on an unbound recursive reference. [slug:type_link_old.check.ok] [slug:edge.type_link_old.binding_recursive_scc]
- An expansive top-level binding (`App`, `FieldAccess`, or `TraitMethodCall`) that retains free type variables raises `TypeCheckError` under the value restriction, while a `Let`-bound syntactic value generalizes. [slug:type_link_old.check.type_error] [slug:edge.type_link_old.generalize_value_restriction]
- A generalized constraint whose quantified variable is absent from `FTV(body)` raises `TraitCoherenceError` for ambiguity. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.generalize_ambiguous_constraint]
- A concrete constraint with no matching visible `TraitImpl` raises `TraitCoherenceError` during context reduction. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.generalize_unsatisfied_constraint]
- Redundant supertrait constraints on the same `TVar`, such as `(Eq a, Ord a)`, reduce to the most specific `(Ord a)` in the normalized scheme. [slug:type_link_old.query.ok] [slug:edge.type_link_old.generalize_supertrait_redundancy]
- A local `Let` quantifies over `FTV(ty) - FTV(Gamma)` only, so a free variable shared with the enclosing environment stays monomorphic. [slug:type_link_old.check.ok] [slug:edge.type_link_old.generalize_let_env_leak]

## Trait coherence and orphan rules

- A supertrait edge cycle, including a self-supertrait, across visible traits raises `TraitCoherenceError`. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.trait_supertrait_cycle]
- A `TraitDef.supertraits` entry naming a trait that is absent from the module's visible closure raises `TraitCoherenceError`, so an undeclared supertrait name is rejected rather than silently accepted. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.trait_supertrait_undeclared]
- Duplicate method names or duplicate `assoc_types` on one `TraitDef` raise `TraitCoherenceError`. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.trait_duplicate_members]
- An impl whose `trait_name` is not declared in the module and whose head is not a `TCon` of a locally declared type is an orphan and raises `TraitCoherenceError`. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.impl_orphan]
- Two visible impls for one trait whose heads admit a common unifier after freshening overlap and raise `TraitCoherenceError`, even when their bounds differ. [slug:type_link_old.check.coherence_error] [slug:type_link_old.resolve.error] [slug:edge.type_link_old.impl_overlap]
- An impl missing a visible matching impl for a required supertrait, including a transitively required supertrait in the supertrait closure, or whose instantiated supertrait bounds are not entailed by the impl bounds, raises `TraitCoherenceError`. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.impl_supertrait_entailment]
- A matching visible supertrait impl whose own instantiated `super_bounds` are not entailed by the implementing impl's `bounds` raises `TraitCoherenceError`, so the supertrait impl's declared bounds must themselves be discharged, not merely its head unified. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.impl_supertrait_bounds_discharge]
- Recursive impl discharge visits each distinct `(trait_name, target)` obligation at most once and treats a repeated obligation that cannot be proven as unsatisfied, raising `TraitCoherenceError` instead of looping forever. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.impl_supertrait_discharge_termination]
- An impl bound targeting an invisible trait, or whose `FTV(bound.target)` is not contained in `FTV(impl.head)`, raises `TraitCoherenceError`. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.impl_bound_scope]
- An impl whose `assoc_bindings` omits a declared associated type, adds an undeclared one, or repeats one raises `TraitCoherenceError`. [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.impl_assoc_bindings]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-20T21:54:36Z
LAST_CHANGED: 2026-11-20T21:55:10Z
CHANGES:
- [2026-11-20T21:11:04Z] [kind:new] [Lines: 1-4, 6-11, 13-20, 22-32, 34-50, 59-81, 83-85, 89-90] [Scope: TypeLinker,ModuleDef,WorkspaceReport,TraitImpl,Scheme] Delta: Authored edge-case spec for type_link_old: registration/update/removal boundaries, batch atomicity, early cutoff, queries, unification, generalization, and trait coherence. | Why: Enumerate contracted boundary and rollback edge cases for the incremental type linker
- [2026-11-20T21:47:08Z] [kind:fix] [Lines: 5, 12, 21, 33, 51-58] [Scope: TraitMethodCall,MethodSig,ModuleDependencyCycleError,WorkspaceReport] Delta: Defined TraitMethodCall arity (params excludes receiver), invisible-trait and method dispatch error classes, closed-walk ModuleDependencyCycleError.cycle repeating the start, and skipped/checked report semantics. | Why: Resolve cross_qa ambiguity on dispatch arity, error class, and cycle tuple shape
- [2026-11-20T21:55:10Z] [kind:fix] [Lines: 82, 86-88] [Scope: TraitDef,TraitImpl,TraitCoherenceError] Delta: Required undeclared/Non-visible supertrait names to raise TraitCoherenceError, required matching supertrait impls' instantiated super_bounds to be discharged by impl bounds, and bounded recursive discharge termination. | Why: Resolve cross_qa divergence on undeclared supertraits and supertrait bound discharge
-->


<!-- File: type_link_old_impl.md -->
# Edge cases for type_link_old_impl

## Registration, update, and removal state

- A freshly registered module is stored unchecked with re-check count zero and no certified signature snapshot. [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_initial_state]
- A rejected registration caused by a duplicate identifier, a self-import, or a missing import leaves `module_ids`, dependent modules, and existing snapshots exactly as before. [slug:type_link_old.register.duplicate] [slug:type_link_old.register.missing_import] [slug:edge.type_link_old_impl.register_failure_noop]
- A failed update caused by an unregistered import or a staged cycle preserves the prior `ModuleDef`, its certified snapshot, and its checked flag untouched. [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_rollback_preserves]
- Updating a module with a field-for-field identical `ModuleDef` still invalidates the module and its transitive dependents, so certified state is dropped even without semantic change. [slug:type_link_old.update.ok] [slug:edge.type_link_old_impl.update_identical_invalidates]
- Updating the root of a three-hop chain marks the grandchild dependents unchecked, exercising transitive reverse-dependency invalidation beyond direct importers. [slug:type_link_old.update.ok] [slug:edge.type_link_old_impl.update_transitive_depth]
- Removing a leaf module deletes its definition, snapshot, and check state so a subsequent `query_binding_type` on that id raises `UnknownModuleError`. [slug:type_link_old.remove.ok] [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old_impl.remove_clears_snapshot]
- A blocked removal of a still-imported module retains the definition and snapshot, so previously certified binding queries still succeed. [slug:type_link_old.remove.imported] [slug:edge.type_link_old_impl.remove_blocked_retains]
- `get_module`, `is_module_checked`, and `recheck_count` raise `UnknownModuleError` for a module id that was never registered or was already removed, never a bare `KeyError` or `None`. [slug:type_link_old.remove.unknown] [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old_impl.accessor_unknown_id]
- `recheck_count` for a registered module returns the number of successful re-checks accumulated so far, so a module removed and re-registered under the same id starts again from zero. [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.recheck_count_reset_on_readd]
- Every successful registration, update, and batch path preserves the strict acyclic import DAG, including after deleting and re-adding edges within a large graph. [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.inv_dag_preserved]

## Staged batch atomicity

- When the final upsert of a multi-module batch fails type inference, all earlier staged upserts and removals are discarded and every registered module, snapshot, and re-check count is unchanged. [slug:type_link_old_impl.batch.staged_atomicity] [slug:type_link_old.batch.type_error] [slug:edge.type_link_old_impl.batch_late_failure_rollback]
- When a removal in a batch conflicts with a survivor that the same batch re-adds as an import, the staged graph is rejected and nothing commits. [slug:type_link_old_impl.batch.staged_atomicity] [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old_impl.batch_removal_conflict]
- An upsert sequence whose modules import one another only in reverse list order validates against the staged result rather than the pre-batch graph. [slug:type_link_old.batch.commit_ok] [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_reverse_order_imports]
- A batch that commits cleans up removed modules' snapshots and check states while installing the new certified state for every upserted module that passes checking. [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_commit_installs_state]
- A batch that fails cycle detection commits neither its upserts nor its removals, including removals that were already individually valid. [slug:type_link_old_impl.batch.staged_atomicity] [slug:type_link_old.batch.cycle] [slug:edge.type_link_old_impl.batch_cycle_rollback]

## Incremental checking and early cutoff

- A coherence failure in a later module of a pass preserves certified snapshots and re-check counts for modules already re-checked earlier in that same pass. [slug:type_link_old_impl.check.rollback_on_error] [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old_impl.check_partial_pass_rollback]
- A dependent is skipped when its own definition, its direct imports, and its transitive trait implementation closure are unchanged and the upstream digest is alpha-equivalent. [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_cutoff_conditions]
- A dependent with its own local edit is re-checked even when every upstream digest is unchanged, because cutoff applies only to signature-equivalent upstream updates. [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.check_dirty_dependent_rechecked]
- A trait implementation added in a transitive ancestor forces re-checking of every dependent in its import closure regardless of binding signature equality. [slug:type_link_old_impl.check.early_cutoff] [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.check_trait_closure_invalidates]
- In a diamond graph, a changed ancestor digest re-checks both branches and the join module exactly once each in dependency-first order. [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.check_diamond_recheck]
- A no-op `check_workspace` on an all-certified workspace returns `checked_modules == ()`, lists every already-certified module id in `skipped_modules` under the clean-state rule in dependency-first order, does not touch any `recheck_count`, and reports `total_bindings == 0` because no module was checked. [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.check_all_certified_noop]
- On every successful pass, `skipped_modules` holds the already-certified modules passed over in clean state plus the dependents skipped by early cutoff, in dependency-first order, so it is never limited to early-cutoff dependents alone. [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.skipped_includes_clean_state]
- `checked_modules` is ordered by the deterministic dependency-first topological order in which unrelated modules with no ordering relation are tie-broken by ascending `module_id` string comparison, so independent modules always appear in the same relative order. [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.check_tie_break_order]
- A failed pass raises without incrementing `recheck_count` for the failing module, so the counter reflects only successful re-checks. [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_failure_count_stable]
- Repeated `check_workspace` calls after a single invalidation re-check the invalidated module only on the first call and report it as checked once. [slug:type_link_old.check.ok] [slug:edge.type_link_old_impl.check_idempotent_second_pass]

## Query and resolution over closure

- `query_binding_type` reads only the certified snapshot, so a binding that exists in the `ModuleDef` of an unchecked module raises `TypeCheckError` rather than recomputing its type. [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old_impl.query_requires_snapshot]
- `query_binding_type` on a module whose snapshot was cleared by an update raises `TypeCheckError` until the module is re-checked. [slug:type_link_old.update.ok] [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old_impl.query_after_invalidate]
- `resolve_trait_impl` finds an impl declared three hops away in the transitive import closure while an impl in an unrelated sibling module stays invisible. [slug:type_link_old.resolve.ok] [slug:type_link_old.resolve.error] [slug:edge.type_link_old_impl.resolve_multihop_visibility]
- Two impls for one trait reachable through separate branches of the import closure are both visible and their unifiable heads raise `TraitCoherenceError` via `resolve_trait_impl`. [slug:type_link_old.resolve.error] [slug:edge.type_link_old_impl.resolve_branch_overlap]
- `resolve_trait_impl` freshens impl head variables before unifying with the queried target, so a target containing variables does not accidentally capture impl head variables. [slug:type_link_old.resolve.ok] [slug:edge.type_link_old_impl.resolve_freshened_heads]
- Certified modules satisfy coherence across their full visible transitive closure even when each module is locally coherent, so an orphan or overlap introduced by an ancestor is blamed on the certified dependent state. [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.inv_closure_coherence]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-20T22:15:42Z
LAST_CHANGED: 2026-11-20T21:47:14Z
CHANGES:
- [2026-11-20T21:11:10Z] [kind:new] [Lines: 1-11, 14-30, 34-44] [Scope: TypeLinkerImpl,TypeLinker,WorkspaceReport,TraitImpl] Delta: Authored edge-case spec for type_link_old_impl: init/rollback state, staged batch atomicity, early-cutoff closure, recheck counters, and closure-scoped queries and impl resolution. | Why: Enumerate contracted state, invalidation, and atomicity edge cases for TypeLinkerImpl
- [2026-11-20T21:47:14Z] [kind:fix] [Lines: 12-13, 31-33] [Scope: WorkspaceReport,TypeLinkerImpl] Delta: Defined skipped_modules clean-state contents, lexicographic tie-break for unrelated checked modules, total_bindings on no-op passes, and UnknownModuleError for unknown/removed ids in get_module, is_module_checked, recheck_count. | Why: Resolve cross_qa ambiguity in WorkspaceReport reporting and unknown-id accessor postconditions
CROSS_QA_AUDIT: 2026-11-20T22:15:42Z
TEST_REQ_AUDIT: 2026-11-20T22:15:05Z
-->

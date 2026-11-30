<!-- File: type_link_old.md -->
# Edge cases for type_link_old

## Registration

- Registering a module whose `module_id` is already registered raises `DuplicateModuleError` carrying the colliding `module_id`, leaving the original definition and its checked state untouched [slug:type_link_old.register.duplicate] [slug:edge.type_link_old.register_duplicate_no_mutation].
- Registering a module that lists its own `module_id` in `imports` raises `ModuleDependencyCycleError` whose `cycle` includes the module rather than an `UnknownModule`, and no partial registration is recorded [slug:type_link_old.register.self_cycle] [slug:edge.type_link_old.register_self_import_cycle].
- Registering a module with an import that is not registered raises `MissingImportError` naming both the referencing and missing module, while repeated occurrences of an already-registered import in `imports` are accepted without error [slug:type_link_old.register.missing_import] [slug:edge.type_link_old.register_duplicate_imports_allowed].
- A successful registration records the module as registered and unchecked, preserving every other module's definition, certified snapshot, and check count exactly as before [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_ok_isolated].
- Registering a module with empty `imports`, `type_decls`, `traits`, `impls`, and `bindings` succeeds and yields an unchecked module with an empty exported digest [slug:type_link_old.register.ok] [slug:edge.type_link_old.register_empty_module].

## Update and Removal

- Updating an unregistered `module_id` raises `UnknownModuleError` instead of implicitly registering it, so `module_ids()` is unchanged afterward [slug:type_link_old.update.unknown] [slug:edge.type_link_old.update_unknown_no_implicit_register].
- Updating a module to declare an unregistered import raises `MissingImportError` before any definition replacement, so the prior `ModuleDef` and checked flag survive intact [slug:type_link_old.update.missing_import] [slug:edge.type_link_old.update_missing_import_preserves_prior].
- An update whose new imports close a multi-hop cycle (A imports B, B imports A) raises `ModuleDependencyCycleError` reporting the ordered `cycle` tuple and rolls back the staged graph entirely [slug:type_link_old.update.cycle_rollback] [slug:edge.type_link_old.update_cycle_multihop_rollback].
- A successful update marks the module and every transitive reverse-dependent (not just direct importers) unchecked, so a diamond A→B,C→D invalidates D once through both paths [slug:type_link_old.update.ok] [slug:edge.type_link_old.update_transitive_diamond_invalidation].
- Removing an unregistered `module_id` raises `UnknownModuleError`, and re-removing an already-removed module repeats that error without mutating the workspace [slug:type_link_old.remove.unknown] [slug:edge.type_link_old.remove_unknown_idempotent_error].
- Removing a module still listed in any surviving module's `imports` raises `MissingImportError` naming the blocking module, and the target remains registered and checked [slug:type_link_old.remove.imported] [slug:edge.type_link_old.remove_imported_blocked].
- Removing a leaf module with no importers deletes its definition, snapshot, and check state, so `is_module_checked` reports `False` and `recheck_count` reports `0` for it afterward [slug:type_link_old.remove.ok] [slug:edge.type_link_old.remove_leaf_resets_state].
- Removing a module and then referencing it from a new upsert in the same batch surfaces `MissingImportError` from the staged workspace, because removals are evaluated against the post-removal graph [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.remove_then_import_same_batch].

## Atomic Batches

- A batch with a removal of an unregistered module raises `UnknownModuleError`, and a batch removing a module still imported by a surviving module raises `MissingImportError`, leaving all upserts in that same batch unapplied [slug:type_link_old.batch.removal_error] [slug:edge.type_link_old.batch_removal_failure_atomic].
- A batch whose resulting modules introduce an unregistered import raises `MissingImportError` and commits nothing, including removals and re-check counter increments [slug:type_link_old.batch.missing_import] [slug:edge.type_link_old.batch_missing_import_atomic].
- A batch whose upserts close a cycle through a newly added module raises `ModuleDependencyCycleError` with the ordered cycle tuple and leaves the pre-batch graph, snapshots, and counters unchanged [slug:type_link_old.batch.cycle] [slug:edge.type_link_old.batch_cycle_rollback].
- A batch that introduces an orphan trait impl or overlapping impl heads raises `TraitCoherenceError` and discards every upsert and removal in that batch [slug:type_link_old.batch.coherence_error] [slug:edge.type_link_old.batch_coherence_atomic].
- A batch containing a type-invalid binding raises `TypeCheckError` and commits none of its otherwise valid upserts, so the workspace stays at its prior certified state [slug:type_link_old.batch.type_error] [slug:edge.type_link_old.batch_type_error_atomic].
- Committing a valid batch applies all upserts and removals atomically and returns a `WorkspaceReport` whose `checked_modules`, `skipped_modules`, and `total_bindings` are consistent with exactly that committed state [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_commit_report_consistency].
- A batch removing and re-upserting the same `module_id` treats the module as a fresh registration with `recheck_count` 1 rather than a no-op or an update, and the module is rechecked even when its definition is byte-identical [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_remove_upsert_same_id].
- An empty batch with no upserts and no removals returns `checked_modules=()` while listing every already-certified module in `skipped_modules`, and its `total_bindings` equals the total exported bindings across that workspace [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_empty_early_cutoff].
- Re-upserting a module whose normalized exported signature is unchanged causes downstream dependents to be skipped and reported in `skipped_modules` instead of `checked_modules`, with their re-check counters left unmodified [slug:type_link_old.batch.commit_ok] [slug:edge.type_link_old.batch_signature_identical_skip].

## Incremental Checking

- A workspace containing an orphan impl, an overlapping impl head, or a supertrait cycle raises `TraitCoherenceError` naming the offending `module_id` and `trait_name` rather than a `TypeCheckError` [slug:type_link_old.check.coherence_error] [slug:edge.type_link_old.check_coherence_before_type_error].
- A workspace with a unifying-application mismatch or occurs-check violation on an infinite type (`v` occurring in `FTV(T)`) raises `TypeCheckError` naming the module and binding instead of looping or truncating [slug:type_link_old.check.type_error] [slug:edge.type_link_old.check_occurs_check_type_error].
- Generalizing a binding or mutually recursive SCC whose constraint mentions a quantified variable absent from `FTV(body)` raises `TraitCoherenceError` instead of silently dropping the constraint [slug:type_link_old.check.scc_ambiguity] [slug:edge.type_link_old.check_scc_ambiguous_constraint].
- A `TRecord` with duplicate field names appearing anywhere (expression, unification, `MethodSig`, impl head/bound, or `assoc_bindings`) is rejected with `TypeCheckError` or `TraitCoherenceError`, including when `fields` has zero or one entry [slug:type_link_old.check.duplicate_record_fields] [slug:edge.type_link_old.check_duplicate_record_fields_positions].
- A top-level expansive expression (an `App` rather than a syntactic `Lam`/`Lit`) that retains ungeneralized free type variables raises `TypeCheckError` under the value restriction instead of being weakly generalized [slug:type_link_old.check.value_restriction] [slug:edge.type_link_old.check_value_restriction_expansive].
- A `TraitImpl` with a non-local `trait_name` and non-local `TCon` head violates the orphan rule and raises `TraitCoherenceError`, as does an impl adding duplicate method names, duplicate `assoc_types`, or referencing an undeclared associated type [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_orphan_and_duplicate_members].
- Supertrait entailment failing for a bounded impl (a bound whose supertrait is not itself entailed on the same target) raises `TraitCoherenceError`, including when the supertrait chain is empty or has a cycle [slug:type_link_old.check.orphan_overlap_supertrait] [slug:edge.type_link_old.check_supertrait_entailment_edges].
- Discharging a recursive concrete constraint that revisits the same obligation or nests deeper than 32 levels raises `TraitCoherenceError` at the depth limit rather than recursing unboundedly [slug:type_link_old.check.cyclic_bound_discharge] [slug:edge.type_link_old.check_bound_discharge_depth_limit].
- Checking verifies unchecked modules in dependency-first topological order, so a single pass checks every module whose imports are already certified and never checks an importer before its imports [slug:type_link_old.check.ok] [slug:edge.type_link_old.check_topological_order].
- When an updated module's exported signature digest matches its prior certified snapshot and no `TraitDef` or `TraitImpl` changed, all downstream dependents are skipped and their `recheck_count` values stay unchanged [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_no_recount].
- If an updated module's digest changes only in `TRecord` field ordering or quantified variable names, canonical alpha-normalization makes the digests identical and still permits the early cutoff [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_alpha_equivalence].
- A changed `TraitImpl` forces downstream re-checking even when every binding scheme digest is identical, because the digest includes canonicalized impl entries [slug:type_link_old.check.early_cutoff] [slug:edge.type_link_old.check_early_cutoff_impl_change].
- `query_binding_type` fails with `UnknownModuleError` for an unregistered `module_id` even when `binding_name` is empty or absent, and raises `TypeCheckError` for a registered-but-unchecked module [slug:type_link_old.query.unknown_module] [slug:edge.type_link_old.query_unregistered_vs_unchecked].
- `query_binding_type` raises `TypeCheckError` when `binding_name` is absent from a checked module, including an empty string or a name that exists only in an imported module [slug:type_link_old.query.missing_or_unchecked] [slug:edge.type_link_old.query_missing_binding_edge].
- `query_binding_type` returns the canonical alpha-normalized scheme so two bindings that differ only in quantified variable names yield the same `t0`, `t1`, ... ordering and identical sorted `TRecord` fields [slug:type_link_old.query.ok] [slug:edge.type_link_old.query_alpha_normalized_result].
- `resolve_trait_impl` on an unregistered `module_id` raises `UnknownModuleError` before any visibility scan, and a trait not visible in the closure raises `TraitCoherenceError` [slug:type_link_old.resolve.unknown_module] [slug:edge.type_link_old.resolve_unregistered_vs_invisible].
- A resolution that matches zero impls or multiple unifiable impl heads (including two impls differing only in freshened variable names) raises `TraitCoherenceError` rather than returning an arbitrary match [slug:type_link_old.resolve.error] [slug:edge.type_link_old.resolve_ambiguous_or_absent].
- A resolution that must traverse a transitive import closure of depth greater than one returns the unique impl found in a non-direct ancestor, and is unaffected by an unrelated same-named impl outside the closure [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_transitive_visibility].
- Resolving a `TProj` whose reduction revisits the same `(target, trait_name, assoc_name)` triple terminates via seen-projection tracking and reports zero-or-multiple matches instead of looping [slug:type_link_old.resolve.ok] [slug:edge.type_link_old.resolve_projection_reduction_cycle].
- A `Var` reference that matches a local binding shadows a same-named imported binding, while a bare name absent locally resolves through `imports` in declared order with the first match winning [slug:type_link_old.query.ok] [slug:edge.type_link_old.var_shadowing_and_import_order].

## Introspection

- `module_ids()` returns exactly the currently registered identifiers, so an empty workspace yields an empty collection and a removed module disappears without leaving a tombstone [slug:type_link_old.register.ok] [slug:edge.type_link_old.module_ids_empty_workspace].
- `is_module_checked` returns `False` and `recheck_count` returns `0` for an unregistered or merely registered-but-never-checked module, distinguishing "unknown" from "unchecked" only by prior registration state [slug:type_link_old.check.ok] [slug:edge.type_link_old.introspection_unregistered_defaults].
- `get_module` on a removed module raises `UnknownModuleError` while `get_module` on a re-upserted module returns the replacement definition, not the pre-removal one [slug:type_link_old.remove.ok] [slug:edge.type_link_old.get_module_after_remove_upsert].

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-21T05:16:24Z
LAST_CHANGED: 2026-11-21T05:17:57Z
CHANGES:
- [2026-11-21T05:17:57Z] [kind:new] [Lines: 1-61] [Scope: type_link_old] Delta: Authored 45 edge-case bullets covering register/update/remove/batch atomicity, checking, query and resolve boundaries | Why: Enumerates contracted edge conditions with unique edge.type_link_old slugs
-->


<!-- File: type_link_old_impl.md -->
# Edge cases for type_link_old_impl

## Graph Integrity

- The registered import graph stays a strict directed acyclic graph after every mutating operation, so a batch that would close a cycle leaves the prior graph fully intact instead of partially committing a path [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.graph_acyclic_after_mutation].
- A self-import (`m` importing `m`) and a two-module mutual cycle both count as violations of the acyclic invariant and must be rejected during staged validation rather than deferred to checking [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.self_and_mutual_cycle_rejected].
- A diamond import topology (A→B, A→C, B→D, C→D) is legal and every diamond node is certified exactly once per pass, with no duplicate entry in `checked_modules` [slug:type_link_old_impl.inv.acyclic_dag] [slug:edge.type_link_old_impl.diamond_single_certification].
- Every certified module satisfies supertrait acyclicity, orphan legality, supertrait entailment, and non-overlapping impl heads across its visible transitive closure, so coherence is evaluated per-module closure rather than only over that module's own `impls` [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.coherence_per_visible_closure].
- An impl declared in one module and a conflicting impl declared in an importing descendant both appear in the descendant's visible closure, so the descendant is the module that fails the overlap check even though neither module is independently illegal [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.coherence_conflict_across_closure].
- A module whose only `impls` are for non-local traits on local types passes the orphan check while an otherwise identical impl in a module without any local `type_decls` or local `trait_name` fails it [slug:type_link_old_impl.inv.coherence] [slug:edge.type_link_old_impl.coherence_orphan_locality].

## Registration and Update

- A freshly registered module is stored unchecked with initial re-check count zero, and `recheck_count` stays zero rather than one until an actual check pass certifies it [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.register_initial_zero_recheck].
- Re-registering a `module_id` after a successful removal yields a fresh unchecked module with count zero, discarding the removed module's prior snapshot and count [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.reregister_after_remove_fresh].
- When an update fails because a new import is unregistered, the prior `ModuleDef`, its certified snapshot, and its checked flag are all preserved and no reverse-dependent is invalidated [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_error_no_invalidation].
- When an update fails cycle detection on the staged graph, the previously registered definition and checked state survive, so a subsequent `check_workspace` reports the module as skipped rather than rechecked [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_cycle_preserve_checked_state].
- A successful update invalidates transitive reverse-dependents by marking them unchecked while leaving unrelated modules' checked flags, snapshots, and counters untouched [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_invalidates_only_dependents].
- Updating a module to an empty definition (no imports, no decls, no bindings) still invalidates dependents whose required imported bindings or type declarations disappear [slug:type_link_old_impl.update.preserve_on_error] [slug:edge.type_link_old_impl.update_empty_definition_invalidates].

## Batch Staging and Atomicity

- Every removal, upsert, import-existence check, cycle check, coherence check, and inference step runs over a staged copy, so a failure at any stage leaves all registered modules, certified snapshots, and re-check counts completely unchanged [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_failure_leaves_all_untouched].
- A batch failure occurring after earlier upserts were validated (for example a last-upsert type error) still leaves no counter increments or snapshot updates from those earlier upserts [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_late_failure_no_partial_counters].
- Removals are applied to the staged copy before upserts are evaluated, so an upsert in the same batch can legally reference a module that is being removed only if that upsert is itself removed from the final graph [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_removal_before_upsert].
- A batch that both removes and re-upserts the same `module_id` commits the upsert as a fresh registration while the removal is not escalated into a `MissingImportError` for the re-added module [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_remove_and_readd_same_id].
- A batch with duplicate `module_id` upserts keeps only the last occurrence in the staged graph, or rejects the duplicate deterministically, but never commits two conflicting definitions for one identifier [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_duplicate_upsert_ids].
- A batch with duplicate removals of the same `module_id` fails on the second occurrence as an unregistered removal rather than silently succeeding [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_duplicate_removal_ids].
- A successfully committed batch updates snapshots and re-check counts for exactly the modules in `checked_modules`, leaving `skipped_modules` counters untouched [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_commit_counter_precision].
- An empty batch over an empty workspace returns empty `checked_modules` and `skipped_modules` with `total_bindings` zero, and performs no snapshot writes [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.batch_empty_empty_workspace].

## Incremental Checking and Rollback

- When any coherence or type check fails mid-pass, all prior certified snapshots and re-check counts from that same pass are preserved as if the pass never ran, so a later fixed pass starts from the same counters [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_failure_rolls_back_pass].
- A failure in a later module of a dependency-first pass does not leave earlier modules marked checked-with-new-snapshots that the failing pass never certified [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_failure_no_midpass_certification].
- A pass that fails leaves modules that were already checked before the call still checked, and modules that were unchecked before the call still unchecked [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.check_failure_preserves_prior_flags].
- Downstream dependents are skipped when their own definitions, direct imports, and transitive trait implementation closure are all unchanged and the upstream digest is alpha-equivalent, so the cutoff holds only when all four conditions hold together [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_all_conditions].
- A dependent whose direct import tuple changed but whose resolved signatures are unchanged is still re-checked, because direct imports are part of the cutoff condition [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_imports_changed].
- A dependent whose transitive trait implementation closure gained or lost an impl is re-checked even when every binding and type-decl digest is identical [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_impl_closure_changed].
- Adding then removing the same binding in two successive updates restores an alpha-equivalent digest, so the second update triggers the cutoff and leaves dependents skipped [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_restored_digest].
- A module with zero exported bindings and zero type declarations has a stable empty digest, so re-updating it identically never forces its dependents to re-check [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.early_cutoff_empty_digest_stable].
- Dependency-first topological traversal is deterministic, so unrelated modules at the same topological depth are reported in a stable order across repeated passes [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.topological_order_deterministic].

## Queries and Resolution

- `query_binding_type` reads only the certified alpha-normalized snapshot, so a binding present in the `ModuleDef` but absent from the snapshot raises `TypeCheckError` rather than inferring on demand [slug:type_link_old_impl.register.init_state] [slug:edge.type_link_old_impl.query_snapshot_only].
- Querying a binding on a module that became unchecked through an upstream update raises `TypeCheckError` until the module is re-certified, even though its prior snapshot still exists internally [slug:type_link_old_impl.check.rollback_on_error] [slug:edge.type_link_old_impl.query_unchecked_after_invalidation].
- Impl resolution fans out across the full transitive import closure but not across reverse dependencies, so an impl declared only in a module that imports the queried module is invisible to the query [slug:type_link_old_impl.check.early_cutoff] [slug:edge.type_link_old_impl.resolve_forward_not_reverse_closure].
- Each candidate impl head is freshened before unification, so two impls that unify with `target_type` only after variable renaming still count as multiple matches and raise a coherence error [slug:type_link_old.resolve.error] [slug:edge.type_link_old_impl.resolve_freshened_heads_overlap].
- A non-concrete `TVar` or open record `target_type` is matched against every visible freshened impl head, so it returns the unique match when exactly one head unifies, raises `TraitCoherenceError` when several heads unify, and raises `TraitCoherenceError` for zero matches [slug:type_link_old.resolve.ok] [slug:type_link_old.resolve.error] [slug:edge.type_link_old_impl.resolve_open_target_ambiguous].
- Resolving a `TProj` whose associated type must be substituted through matched impl variables terminates on repeated projection triples and reports a zero-or-multiple-match error instead of recurring forever [slug:type_link_old.resolve.error] [slug:edge.type_link_old_impl.resolve_projection_termination].
- `module_ids`, `get_module`, `is_module_checked`, and `recheck_count` remain consistent after a failed batch, reporting exactly the pre-batch registrations, definitions, check flags, and counters [slug:type_link_old_impl.batch.staged_atomicity] [slug:edge.type_link_old_impl.introspection_after_failed_batch].

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-21T05:57:45Z
LAST_CHANGED: 2026-11-21T05:53:10Z
CHANGES:
- [2026-11-21T05:18:04Z] [kind:new] [Lines: 1-48, 52] [Scope: type_link_old_impl] Delta: Authored 36 edge-case bullets covering DAG invariants, staged batch atomicity, check rollback, early cutoff and impl resolution | Why: Enumerates contracted impl-level boundary conditions with unique edge slugs
- [2026-11-21T05:53:10Z] [kind:fix] [Lines: 49-51] [Scope: resolve_open_target_ambiguous] Delta: Qualified resolve_open_target_ambiguous: open targets resolve against all freshened heads, erroring only on zero/multiple; corrected citations to type_link_old.resolve.ok/error | Why: Resolves cross_qa_b feedback contradicting resolve.ok and resolve.error
CROSS_QA_A_AUDIT: 2026-11-21T05:57:43Z
CROSS_QA_B_AUDIT: 2026-11-21T05:57:45Z
TEST_REQ_AUDIT: 2026-11-21T05:54:44Z
-->

# type_link_old_impl implementation component

imports: type_link_old_ext
implements: type_link_old

## Purpose

The type_link_old_impl implementation component realizes the type linker service in memory with Hindley-Milner type inference, trait coherence checking, alpha-normalized early-cutoff memoization, and atomic batch rollback.

Incrementally linking polymorphic modules with trait coherence requires unifying inference state, global trait visibility, and signature digest comparisons without leaking torn snapshots on partial failure. Separating these mechanics into a single coupled service ensures that module edits, cycle detection, type inference, and early-cutoff suppression stay mutually consistent.

**Out of scope:** The type_link_old_impl implementation component does not perform source parsing, bytecode emission, or persistent disk caching; these are handled by other components.

**Delegated:** The type_link_old_impl implementation component delegates unification axioms, let-polymorphic generalization scope rules, trait coherence and orphan laws, and the early-cutoff signature equivalence law to type_link_old_ext.

## Types and Behavior

A system's *in-memory type linker* implements the type linker interface by maintaining registered module definitions, certified exported signature snapshots, module check states, and per-module re-check counters.

Module dependency validation rejects self-imports, missing imports, and directed import cycles before any graph mutation is committed, returning a deterministic cycle path when a cycle is detected.

Trait verification inspects each checked module in dependency-first topological order, resolving bindings, type declarations, and traits from the module and its direct imports while resolving trait implementations across the module's transitive import closure.

Trait verification enforces three invariants:

- Supertrait definitions must form an acyclic directed graph and declare unique associated type names and unique method names, raising trait coherence error on duplicate trait names, duplicate method names, duplicate associated type names, unknown supertraits, or supertrait cycles.

- Every trait implementation must satisfy the orphan rule by declaring either the trait or the head's outermost type constructor locally in the declaring module, bind exactly the trait's declared associated types, satisfy bound well-formedness, and entail every supertrait for the same head type using its bounds and visible implementations.

- No two distinct trait implementations for the same trait in a module's visible transitive closure may have unifiable head types after variable freshening, ignoring implementation bounds.

Hindley-Milner type inference partitions each module's bindings into strongly connected components, inferring mutually recursive groups together monomorphically while enforcing occurs-check finiteness, associated type projection normalization, closed-record field-set equality, duplicate-field rejection, ML value-restriction generalization excluding free environment variables, qualified trait constraint reduction with supertrait canonicalization, and ambiguity checks.

Upon completing inference for a module, the in-memory type linker canonicalizes all exported schemes, trait definitions, and implementation heads into an alpha-normalized exported signature. When an updated module's newly computed exported signature equals its prior certified snapshot, downstream dependents whose own inputs are unchanged are skipped without incrementing their re-check counters.

During workspace checks and atomic workspace batches, all validation, topological ordering, trait verification, and type inference operate against staged workspace state so any failure preserves all prior module definitions, certified snapshots, and re-check counters unchanged.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T18:40:00Z
LAST_CHANGED: 2026-11-18T18:40:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
-->

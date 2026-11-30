# type_link_old_impl implementation component

## Intent

Concrete realization of the incremental type linker requires dependency graph cycle detection, topological module traversal, trait coherence and orphan verification, Hindley-Milner type inference with unification and generalization, canonical alpha-normalization for early-cutoff memoization, and staged transactional rollback for workspace checks and batches. The type_link_old_impl implementation component realizes these coupled capabilities in memory.

## Factored Contracts

### Typing

- An in-memory type linker maintains registered module definitions, certified exported signature snapshots, module checked flags, and per-module re-check counts.

### Contracts

- An in-memory type linker validates the module import graph for missing imports and directed cycles before mutating workspace state. [validate_module_dag]
- An in-memory type linker verifies supertrait acyclicity, associated type binding completeness, orphan legality, bounded supertrait entailment, and head-type non-overlap across each module's visible transitive closure. [verify_trait_coherence]
- An in-memory type linker partitions module bindings into strongly connected components and infers qualified principal schemes using unification with occurs-check, associated type projection normalization, closed-record field-set matching, value-restricted generalization, supertrait constraint reduction, and ambiguity checks. [infer_module_bindings]
- An in-memory type linker canonicalizes exported schemes, trait definitions, and implementation heads into alpha-normalized digests and skips re-checking downstream dependents when an updated module's digest matches its prior certified snapshot. [early_cutoff_digest]
- An in-memory type linker executes workspace checks and batch edits over staged snapshots so any failure preserves all prior module definitions, certified snapshots, and re-check counts. [atomic_staged_rollback]

### Woven Contracts

- DAG validation, trait coherence verification, Hindley-Milner inference, alpha-normalized early-cutoff memoization, and staged rollback compose to realize the incremental type linker. [validate_module_dag, verify_trait_coherence, infer_module_bindings, early_cutoff_digest, atomic_staged_rollback]

## Grounding

### Knowledge Provisions

- In-memory incremental Hindley-Milner type checker, trait coherence verifier, and early-cutoff module linker in the system lifecycle tier. [in_memory_type_link_older_realization]

### Inherited Deferred Requirements

- Unification equational axioms, occurs-check finiteness, let-polymorphic generalization, trait coherence, early-cutoff memoization, and atomic rollback realization.
  - Grounded: [in_memory_type_link_older_realization]

### Knowledge Requirements

- Type linker protocol, algebraic AST and type data model, and error hierarchy.
  - Grounded: [type_link_old: [type_link_old_interface_surface]]
- Unification axioms, occurs-check finiteness, and let-polymorphic generalization scope rules.
  - Grounded: [type_link_old_ext: [unification_and_polymorphism_laws]]
- Trait coherence overlap, orphan legality, and acyclic supertrait entailment laws.
  - Grounded: [type_link_old_ext: [trait_coherence_and_orphan_laws]]
- Incremental early-cutoff alpha-equivalence signature digest law.
  - Grounded: [type_link_old_ext: [early_cutoff_signature_law]]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T18:40:00Z
LAST_CHANGED: 2026-11-18T18:40:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
-->

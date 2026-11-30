# reactive_dag_impl implementation component

## Intent

Concrete realization of the incremental reactive DAG engine requires dependency adjacency tracking, atomic cycle detection, topological dirty evaluation with early-cutoff comparison, and batch state snapshots. The reactive_dag_impl implementation component realizes these capabilities in memory.

## Factored Contracts

### Typing

- A concrete reactive graph maintains input values, derived definitions, cached outputs, dirty state, execution counters, and batch snapshots.

### Contracts

- A concrete reactive graph propagates dirty state upon input changes. [set_input_dirty]
- A concrete reactive graph propagates dirty state upon explicit invalidation. [invalidate_transitive]
- A concrete reactive graph validates uniqueness and cycle reachability before committing derived node registrations. [define_acyclic_node]
- A concrete reactive graph evaluates dirty ancestors in topological order once per wave and suppresses downstream recomputation when cached outputs match. [evaluate_glitch_free_early_cutoff]
- A concrete reactive graph snapshots and restores graph state across batch begin, commit, and rollback. [manage_batches]

### Woven Contracts

- Dependency adjacency, topological memoized evaluation, and batch snapshots compose to realize glitch-free incremental computation. [set_input_dirty, define_acyclic_node, evaluate_glitch_free_early_cutoff, invalidate_transitive, manage_batches]

## Grounding

### Knowledge Provisions

- Concrete reactive DAG and memoization realization in the system lifecycle tier. [concrete_reactive_dag_realization]

### Inherited Deferred Requirements

- Topological dirty traversal, early-cutoff equality checks, cycle reachability, and batch snapshotting.
  - Grounded: [concrete_reactive_dag_realization]

### Knowledge Requirements

- Reactive graph protocol, batch modes, and reactive error contracts.
  - Grounded: [reactive_dag: [reactive_dag_core_service]]

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:25Z
LAST_CHANGED: 2026-11-17T15:30:24Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
-->

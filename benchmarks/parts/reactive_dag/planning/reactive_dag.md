# reactive_dag interface component

## Intent

Incremental build and computation graphs require early-cutoff memoization, glitch-free topological evaluation across diamonds, atomic cycle rejection, and transactional batching. The reactive_dag interface component defines abstract protocols and error contracts for an incremental reactive DAG engine.

## Factored Contracts

### Typing

- A batch mode takes the form of idle or active.
- A reactive error carries a diagnostic error message.
- An unknown node error carries an error message and a missing node identifier.
- A duplicate node error carries an error message and a colliding node identifier.
- A cyclic dependency error carries an error message and a node identifier.
- A batch state error carries an error message.
- A reactive graph manages input cells, derived computation nodes, memoized evaluation, invalidation, and batches.

### Contracts

- A reactive graph registers or updates input cell values so transitive dependents recompute on evaluation. [set_input_dirty]
- A reactive graph registers unique acyclic derived nodes, raising duplicate node error or cyclic dependency error without mutation on invalid definitions. [define_acyclic_node]
- A reactive graph evaluates ancestors in topological order once per wave with early-cutoff memoization, raising unknown node error when missing. [evaluate_glitch_free_early_cutoff]
- A reactive graph marks a target node and its transitive dependents dirty on invalidate. [invalidate_transitive]
- A reactive graph manages transactional batches supporting begin, commit, and snapshot rollback, raising batch state error when idle. [manage_batches]

### Woven Contracts

- Input updates, acyclic node definitions, glitch-free early-cutoff evaluation, invalidation, and batch rollback compose into a consistent incremental computation engine. [set_input_dirty, define_acyclic_node, evaluate_glitch_free_early_cutoff, invalidate_transitive, manage_batches]

## Grounding

### Knowledge Provisions

- Reactive graph protocol, batch modes, and reactive error contracts. [reactive_dag_core_service]

### Knowledge Requirements

- Topological dirty traversal, early-cutoff equality checks, cycle reachability, and batch snapshotting.
  - Deferred: Realized by concrete realization in reactive_dag_impl.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:25Z
LAST_CHANGED: 2026-11-17T15:30:24Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
-->

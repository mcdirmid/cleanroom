# reactive_dag_impl implementation component

implements: reactive_dag

## Purpose

The reactive_dag_impl implementation component realizes the incremental reactive DAG and memoization engine in memory.

Achieving both early-cutoff backdating and diamond glitch-freedom requires separating structural dependency edges from dirty-state propagation, topologically ordering dirty ancestors before evaluation, comparing newly computed values against cached results to suppress unnecessary downstream dirtying, and snapshotting graph state across active batch transactions.

**Out of scope:** Persistent disk caches, distributed remote execution workers, and asynchronous I/O schedulers; these are handled by other components.

## Types and Behavior

The *ReactiveGraphImpl* singleton realizes ReactiveGraph using input values, derived node definitions, dependency relations, per-node cached values, dirty state, execution counters, and nested pre-batch snapshots.

Before registering a derived node, cycle detection checks reachability so cyclic definitions raise CyclicDependencyError atomically without mutating the graph. During evaluation, dirty ancestors of the requested target are sorted topologically and evaluated in dependency order; when an ancestor recomputes to a value equal to its previous cached value, downstream nodes whose remaining dependencies are clean skip recomputation without incrementing their execution count. Batch operations snapshot inputs, definitions, caches, dirty state, and execution counts on begin, restore them on rollback, and commit atomically.

Implementation-only test-only observability queries *execution_count* and *is_dirty* expose per-node memoization and dirty state for implementation invariant verification.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:25Z
LAST_CHANGED: 2026-11-17T07:32:25Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
-->

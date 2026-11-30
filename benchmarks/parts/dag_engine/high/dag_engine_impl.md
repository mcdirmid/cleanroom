# dag_engine_impl implementation component

implements: dag_engine

## Purpose

The dag_engine_impl implementation component realizes concrete Directed Acyclic Graph data structures, cycle detection algorithms, concurrent wave scheduling, and thread pool execution runners.

Reliable task graph execution requires robust synchronization across concurrent mutations, deterministic topological evaluation without arbitrary orderings, efficient critical path resolution, and resilient thread pool coordination. Without concrete data structures and thread-safe scheduling, concurrent execution risks race conditions, worker starvation, unobserved exceptions, and orphan threads. The dag_engine_impl implementation component provides synchronized adjacency graph storage, depth-first cycle verification, wave-based state machines, and bounded worker pools to execute task graphs safely.

**Out of scope:** The dag_engine_impl implementation component does not distribute tasks across network nodes or persist task checkpoints to disk; these are handled by other components.

## Types and Behavior

A *concrete directed acyclic graph* realizes the directed acyclic graph protocol using re-entrant locks for state synchronization. The graph indexes node definitions in an internal *node registry* and maintains bidirectional dependency relationships across an *adjacency index*. The adjacency index partitions connections into:

- Upstream prerequisite neighbor sets updated during node registration and edge addition.

- Downstream dependent neighbor sets updated during node registration and edge addition.

Node presence checks and removal operations update the node registry and clear incident connections across both adjacency sets under lock. Invariant validation detects cycles by executing depth-first traversal with active path recursion tracking, failing with cycle error upon discovering a back-edge.

Topological sorting evaluates graph structure using in-degree dependency ordering, maintaining prerequisite counts from the adjacency index and ordering unblocked nodes by priority. Critical path analysis resolves longest dependency bounds by maximizing cumulative completion weights over topological order.

A *concrete DAG runner* realizes the DAG runner protocol by executing graph waves concurrently across a thread pool bounded by maximum concurrency using internal wave-scheduling state tracking. The runner enforces pre-execution invariant validation against the graph before commencing wave execution.

Execution advances in ready waves of unblocked nodes (ordered by descending priority then ascending node identifier) dispatched to bounded worker threads, running task actions with retry backoff, propagating failure policies internally when nodes fail, and compiling terminal node outcomes into a consolidated DAG run report. Cancellation signals and timeout limits act as pre-dispatch invariants guarding each wave dispatch.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-10T07:51:09Z
LAST_CHANGED: 2026-10-22T10:20:00Z
CHANGE: Realize concrete DAG, WaveScheduler, and DAGRunner as system singleton services with operation-driven failure propagation
CODE_HASH: cbc9412a212d
SPEC_QA_AUDIT: 2026-11-10T07:51:09Z
-->

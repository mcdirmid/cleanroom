# dag_engine_lite_impl implementation component

imports: kahn_topology_ext
implements: dag_engine_lite

## Purpose

The dag_engine_lite_impl implementation component realizes concrete Directed Acyclic Graph data structures, cycle detection algorithms, sequential wave scheduling, and deterministic execution runners.

Reliable task graph execution requires deterministic topological evaluation without arbitrary orderings, efficient critical path resolution, and resilient sequential wave coordination. Without concrete data structures and disciplined state scheduling, execution risks cyclic hangs, unhandled task errors, and incorrect transitive state invalidation. The dag_engine_lite_impl implementation component provides adjacency graph storage, depth-first cycle verification, wave-based state machines, and sequential runners to execute task graphs safely and deterministically.

**Out of scope:** The dag_engine_lite_impl implementation component does not distribute tasks across network nodes or persist task checkpoints to disk; these are handled by other components.

**Delegated:** The dag_engine_lite_impl implementation component delegates to kahn_topology_ext for topological sorting, cycle detection, and critical path optimality mechanics.

## Types and Behavior

A *concrete directed acyclic graph* realizes the directed acyclic graph protocol by indexing node definitions in an internal *node registry* and maintaining bidirectional dependency relationships across an *adjacency index*. Attempting to register a node identifier that is already present in the node registry raises duplicate node error without modifying existing nodes or adjacency mappings. The adjacency index partitions connections into:

- Upstream prerequisite neighbor sets updated during node registration and edge addition.

- Downstream dependent neighbor sets updated during node registration and edge addition.

Node presence checks and removal operations update the node registry and clear incident connections across both adjacency sets. Invariant validation detects cycles by executing depth-first traversal with active path recursion tracking, failing with cycle error upon discovering a back-edge.

Topological sorting evaluates graph structure using in-degree dependency ordering, maintaining prerequisite counts from the adjacency index and ordering unblocked nodes by priority, resolving ties between equal-priority nodes by lexicographically ascending node identifier. Critical path analysis resolves longest dependency bounds by maximizing cumulative completion weights over topological order.

A *concrete DAG runner* realizes the DAG runner protocol by executing graph waves sequentially to completion using internal wave-scheduling state tracking. The runner enforces pre-execution invariant validation against the graph before commencing wave execution.

Execution advances in ready waves of unblocked nodes (ordered by descending priority then ascending node identifier), running unblocked node actions with retry attempts, propagating failure policies internally when nodes fail, and compiling terminal node outcomes into a consolidated DAG run report with succeeded, failed, skipped, and cancelled node sequences.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-12T04:48:06Z
LAST_CHANGED: 2026-11-02T19:35:00Z
CHANGE: Specify duplicate node error on add_node for already registered node identifiers
CODE_HASH: bb910515b5e3
SPEC_QA_AUDIT: 2026-11-12T04:48:06Z
-->

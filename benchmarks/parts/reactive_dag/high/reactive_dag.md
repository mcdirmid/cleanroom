# reactive_dag interface component

## Purpose

The reactive_dag interface component defines the contract for an incremental reactive computation and memoization graph engine.

Naive change propagation in build graphs either wastes work recomputing unchanged downstream subgraphs or exposes torn intermediate values across diamond dependencies. Defining an explicit contract for input cells, derived nodes, early-cutoff memoization, glitch-free topological evaluation, and transactional batching enables independent implementations and adversarial state-machine tests to verify incremental correctness.

**Out of scope:** Persistent disk caches, distributed remote execution workers, and asynchronous I/O schedulers; these are handled by other components.

## Types and Behavior

The component defines a *ReactiveError* base exception with *UnknownNodeError* for unregistered node identifiers, *DuplicateNodeError* for colliding node registrations, *CyclicDependencyError* for cyclic dependency graphs, and *BatchStateError* for invalid batch commit or rollback calls when no batch is active. A *BatchMode* enumeration distinguishes idle and active batch states.

A *ReactiveGraph* singleton provides:

- Setting an input cell value via *set_input*, registering or updating the input value so downstream dependents reflect the new value on subsequent evaluation.

- Defining a derived node via *define_node*, specifying *node_id*, *deps*, and *compute* callback taking resolved dependency values and returning an integer, raising duplicate node error if already defined as an input or node, and raising cyclic dependency error if adding the edges creates a directed cycle while leaving graph state unchanged.

- Evaluating a node via *evaluate*, raising unknown node error if missing, raising cyclic dependency error if any reachable cycle exists, computing ancestors in topological order so diamond dependencies never cause redundant executions or torn values, applying early-cutoff memoization so downstream dependents are not re-executed when an upstream node's recomputed value equals its prior value, and returning the node's current integer value.

- Invalidating a node via *invalidate*, raising unknown node error if missing, and scheduling the node and its transitive dependents for recomputation on the next evaluation.

- Managing transactional batches via *begin_batch*, *commit_batch*, and *rollback_batch*, deferring propagation during an active batch, raising batch state error when committing or rolling back without an active batch, restoring pre-batch input values and node definitions on rollback, and exposing *batch_mode* and test-only *registered_nodes*.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-17T15:30:25Z
LAST_CHANGED: 2026-11-17T07:32:25Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-17T15:30:25Z
-->

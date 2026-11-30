# mesh_sync_impl implementation component

implements: mesh_sync

## Purpose

The mesh_sync_impl implementation component realizes the mesh_sync interface in memory with deterministic Dotted Version Vector causality, out-of-order delta barrier buffering, incremental Merkle-bucket hashing, and watermark-safe tombstone compaction.

Implementing a causal replicated store in a single coordinated component ensures that local writes, atomic batches, out-of-order delta delivery, Merkle anti-entropy, and tombstone garbage collection maintain exact causal convergence and digest parity across replicas without external coordination.

**Out of scope:** Physical disk persistence, network transport sockets, and wall-clock clocks; these are handled by other components.

## Types and Behavior

A system's *CrdtClusterImpl* singleton realizes CrdtCluster in memory using per-replica causal version vectors, per-key dotted causal metadata and deterministic concurrent tie-breaking, a causal barrier queue for out-of-order deltas, an incremental fixed-bucket Merkle digest tree, and a monotonic tombstone garbage-collection watermark.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-19T01:54:34Z
LAST_CHANGED: 2026-11-19T01:54:33Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-19T01:54:34Z
-->

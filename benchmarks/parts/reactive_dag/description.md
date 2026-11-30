# reactive_dag

The `reactive_dag` component realizes an incremental reactive build and memoization DAG engine with early-cutoff backdating, diamond glitch-freedom, cycle rejection, and transactional batch rollback.

## Capabilities

- **Incremental Node Definition & Evaluation**: Define input cells and derived compute nodes with explicit dependencies and memoized evaluation counts.
- **Early-Cutoff & Glitch-Free Diamonds**: Skip downstream recomputation when upstream outputs match prior cached values, and evaluate diamond ancestors before join nodes so each node runs at most once per propagation wave.
- **Transactional Batches**: Group input and graph mutations into batches supporting atomic commit propagation and full rollback.

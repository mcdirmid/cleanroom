# type_link_old_ext external component

## Purpose

The `type_link_old_ext` external component provides algorithmic mechanics and technical guidance for implementing Hindley-Milner type inference, trait coherence verification, and incremental early-cutoff linking.

**Out of scope:** `type_link_old_ext` defines no behavioral requirements, module registries, error contracts, or transactional batch orchestration; all behavioral contracts live in `type_link_old` and `type_link_old_impl`.

## Grounding Gaps Covered

- **Substitution and unification mechanics**: Maintain a variable-to-term substitution map applied homomorphically over `TCon`, `TFun`, `TRecord`, and `TProj`, performing an occurs check before binding a type variable and normalizing `TProj` via one-way pattern matching against visible `TraitImpl` heads.
- **SCC partitioning and generalization mechanics**: Build a dependency graph over module bindings from free unqualified `Var` references, partition bindings into dependency-first strongly connected components using Tarjan's algorithm, infer each SCC with shared monomorphic placeholders before generalizing over `FTV(ty) - FTV(env)`, and alpha-normalize schemes in first-appearance pre-order (`t0`, `t1`, ...).
- **Coherence and entailment traversal mechanics**: Collect bindings, type declarations, and traits from direct imports while collecting `TraitImpl`s across the transitive import closure; check head overlap via variable freshening + unification, and reduce concrete constraints recursively with a depth counter and visited check.
- **Early-cutoff digest mechanics**: Compute a canonical tuple digest from sorted `(binding_name, alpha_normalized_scheme)` pairs, sorted `type_decls`, canonicalized `TraitDef` entries, and canonicalized `(trait_name, alpha_normalized_head)` entries for `TraitImpl`s.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T18:40:00Z
LAST_CHANGED: 2026-11-18T18:40:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
-->

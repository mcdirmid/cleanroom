"""
## External Mechanics & API Documentation

The `type_link_old_ext` external component provides algorithmic and implementation mechanics for Hindley-Milner type inference, trait coherence checking, and incremental early-cutoff linking. Behavioral contracts and requirements are specified in `type_link_old.pyi` and `type_link_old_impl.pyi`.

**1. Substitution, Occurs-Check & Projection Normalization Mechanics**

- **Homomorphic Substitution**: Represent substitutions as variable-to-term mappings and distribute them over `TCon`, `TFun`, `TRecord`, and `TProj` while guarding against self-bindings.
- **One-Way Pattern Matching & Projection Reduction**: Match `TProj(target, trait_name, assoc_name)` against visible `TraitImpl` heads via one-way pattern matching, substituting matched variables into `assoc_bindings` when present and tracking seen projections to avoid infinite loops.
- **Structural Unification**: Decompose matching `TCon`, `TFun`, `TRecord` (sorted field names), and matching unnormalized `TProj` pairs recursively under the composed substitution, checking `v in FTV(T)` before binding `TVar(v)`.

**2. SCC Partitioning, Generalization & Alpha-Normalization Mechanics**

- **Tarjan SCC Ordering**: Extract free unqualified `Var` dependencies per binding and partition module bindings into dependency-first strongly connected components so members of an SCC share monomorphic variables prior to joint generalization.
- **Context Reduction & Instantiation**: Quantify over `FTV(ty) - FTV(Gamma)` for syntactic values, reduce concrete constraints recursively with a depth counter, drop supertrait-subsumed constraints on the same target, and instantiate quantified schemes with fresh unification variables.
- **Canonical Alpha-Normalization**: Sort `TRecord` fields, canonicalize constraints, and rename quantified variables in first-appearance pre-order over `(body, constraints)` to `t0`, `t1`, ...

**3. Visibility Closure & Digest Comparison Mechanics**

- **Import Closure Collection**: Collect bindings, `type_decls`, and `TraitDef`s from direct `imports`, and collect `TraitImpl`s across the transitive import closure; check head overlap by freshening variables and testing unification.
- **Signature Digest**: Build each module's exported digest from sorted `(binding_name, alpha_normalized_scheme)` pairs, sorted `type_decls`, canonicalized `TraitDef` entries, and canonicalized `(trait_name, alpha_normalized_head)` entries for `TraitImpl`s.

## Build Dependencies

(none)

## Usage Snippets

(none)
"""

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-18T18:40:00Z
# LAST_CHANGED: 2026-11-18T18:40:00Z
# CHANGE: new file
# SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
# --- END AUTOFAB METADATA ---

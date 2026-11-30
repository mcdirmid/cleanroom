# type_link_ext external component

## Purpose

The `type_link_ext` external component provides observable type-system and linking laws for polymorphic type inference, trait coherence verification, and incremental early-cutoff linking.

**Out of scope:** `type_link_ext` defines no behavioral requirements, module registries, error contracts, or transactional batch orchestration; all behavioral contracts live in `type_link` and `type_link_impl`.

## Grounding Gaps Covered

- **Finite unification and projection normalization**: Type equality rejects infinite recursive types (occurs check) and normalizes `TProj` terms whenever a visible `TraitImpl` head one-way pattern-matches the target and supplies the corresponding associated type binding, returning the unreduced `TProj` (without diverging or raising `TypeCheckError`) when no visible implementation matches, when `assoc_name` is absent from `assoc_bindings`, or when a cyclic projection or depth bound is reached.
- **Mutually dependent binding groups and generalization**: Unqualified `Var` dependencies between module bindings define maximal mutually dependent cycles that share monomorphic types prior to joint generalization over free type variables absent from the enclosing environment, represented as an alpha-normalized scheme up to quantified variable renaming.
- **Visibility and constraint reduction**: Direct imports expose bindings, type declarations, and traits, while `TraitImpl`s are visible across the transitive import closure; trait coherence rejects unifiable freshened impl heads, and constraint reduction discharges concrete matching impls (bounded to depth 32) and drops supertrait-subsumed constraints on the same target.
- **Exported signature equivalence**: Two certified snapshots of a module have equivalent exported signatures iff their canonicalized `(binding_name, alpha_normalized_scheme)` pairs, `type_decls`, `TraitDef` entries, and `(trait_name, alpha_normalized_head)` `TraitImpl` entries match.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T18:40:00Z
LAST_CHANGED: 2026-11-18T18:40:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
-->

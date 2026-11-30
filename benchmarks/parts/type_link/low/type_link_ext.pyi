"""
## External Mechanics & API Documentation

The `type_link_ext` external component defines observable type-system, trait-coherence, and incremental-linking laws without prescribing internal data structures or specific graph algorithms. Behavioral contracts and requirements are specified in `type_link.pyi` and `type_link_impl.pyi`.

**1. Unification, Occurs-Check & Projection Normalization**

- **Finite Type Equality**: Unification enforces structural equality over matching `TCon`, `TFun`, `TRecord` (sorted field names), and unnormalized `TProj` pairs while rejecting any recursive variable binding where `v in FTV(T)`.
- **One-Way Pattern Matching & Projection Reduction**: `TProj(target, trait_name, assoc_name)` reduces via one-way pattern matching against visible `TraitImpl` heads, substituting matched head variables into `assoc_bindings`, and returning the unreduced `TProj` (without diverging or raising `TypeCheckError`) when no visible implementation matches, when `assoc_name` is absent from `assoc_bindings`, or when a cyclic projection or bounded depth limit is encountered.

**2. Mutually Dependent Binding Groups, Generalization & Alpha-Normalization**

- **Dependency-First Binding Groups**: Extract free unqualified `Var` dependencies per binding; maximal mutually dependent binding cycles share monomorphic types prior to joint generalization, ordered dependency-first.
- **Context Reduction & Instantiation**: Quantify over `FTV(ty) - FTV(Gamma)` for syntactic values, discharge concrete constraints recursively (bounded to depth 32), drop supertrait-subsumed constraints on the same target, and instantiate quantified schemes with fresh type variables.
- **Canonical Alpha-Normalization**: Sort `TRecord` fields, canonicalize constraints, and normalize quantified variables consistently up to alpha-renaming over `(body, constraints)`.

**3. Visibility Closure & Exported Signature Equivalence**

- **Import Closure**: Bindings, `type_decls`, and `TraitDef`s are resolved from direct `imports`; `TraitImpl`s are visible across the transitive import closure, and distinct visible impls for the same trait may not have unifiable freshened heads.
- **Signature Equivalence**: Exported signatures match iff their canonicalized `(binding_name, alpha_normalized_scheme)` pairs, `type_decls`, `TraitDef` entries, and `(trait_name, alpha_normalized_head)` `TraitImpl` entries match.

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

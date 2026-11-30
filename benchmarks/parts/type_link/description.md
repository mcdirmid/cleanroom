# type_link

The `type_link` benchmark realizes an incremental Hindley-Milner type checker, trait coherence verifier, and module-graph linker (`type_link_ext`, `type_link`, and `type_link_impl`).

## Architecture

1. **`type_link_ext`**: Declarative external boundary specification formalizing unification equational axioms, occurs-check finiteness, let-polymorphic generalization/instantiation scope rules, trait coherence and orphan axioms, and the incremental early-cutoff signature digest law.
2. **`type_link`**: Client-facing `TypeLinker` protocol, algebraic `TypeTerm` and `Expr` variants, `Scheme`, `TraitDef`, `TraitImpl`, `ModuleDef`, `WorkspaceReport`, and `TypeLinkError` hierarchy.
3. **`type_link_impl`**: Coupled incremental type-checker and linker realizing Hindley-Milner inference, trait coherence/entailment verification, alpha-normalized early-cutoff memoization, and atomic multi-module batch rollback.

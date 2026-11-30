# type_link_old

The `type_link_old` benchmark realizes an incremental Hindley-Milner type checker, trait coherence verifier, and module-graph linker (`type_link_old_ext`, `type_link_old`, and `type_link_old_impl`).

## Architecture

1. **`type_link_old_ext`**: Declarative external boundary specification formalizing unification equational axioms, occurs-check finiteness, let-polymorphic generalization/instantiation scope rules, trait coherence and orphan axioms, and the incremental early-cutoff signature digest law.
2. **`type_link_old`**: Client-facing `TypeLinker` protocol, algebraic `TypeTerm` and `Expr` variants, `Scheme`, `TraitDef`, `TraitImpl`, `ModuleDef`, `WorkspaceReport`, and `TypeLinkError` hierarchy.
3. **`type_link_old_impl`**: Coupled incremental type-checker and linker realizing Hindley-Milner inference, trait coherence/entailment verification, alpha-normalized early-cutoff memoization, and atomic multi-module batch rollback.

# type_link interface component

## Intent

Multi-module functional programs with parametric polymorphism and trait systems require a deterministic interface for registering modules, applying atomic multi-module workspace edits, verifying trait coherence, inferring principal type schemes, and querying resolved types and trait implementations. The type_link interface component defines the algebraic AST, type term, trait, module, report, and error data model alongside the client-facing type linker service protocol.

## Factored Contracts

### Typing

- A type term is an abstract polymorphic type specializing into type variable, type constructor, function type, record type, and associated type projection variants.
- A trait constraint pairs a constrained trait name with a constrained target type term.
- A type scheme pairs an ordered sequence of quantified variable names, a body type term, and a sequence of scheme constraints.
- An expression is an abstract polymorphic type specializing into variable reference, literal expression, lambda expression, application expression, let expression, record expression, field access expression, and trait method call variants.
- A binding definition pairs a definition name with a definition expression.
- A method signature defines a signature name, signature parameter types, and a signature return type.
- A trait definition declares a declared trait name, a trait type parameter, supertrait names, associated type names, and trait methods.
- A trait implementation associates an implemented trait name with a head type term, implementation bounds, and associated type bindings.
- A module definition declares a module identifier, module imports, local type declarations, module traits, module implementations, and module bindings.
- A workspace report records checked modules, skipped modules, and total binding count.
- A type link error base exception specializes into unknown module error, duplicate module error, module dependency cycle error, missing import error, and type check error.
- A system's type linker exposes module lifecycle, batch edit, workspace check, binding type query, trait resolution, and test-only inspection operations.

### Contracts

- Registering a module records the module in an unchecked state when its identifier is unique and all declared imports are already registered. [register_module_ok]
- Registering a module raises duplicate module error when the module identifier is already registered. [register_duplicate_module]
- Registering a module raises module dependency cycle error when the module imports itself. [register_self_cycle]
- Registering a module raises missing import error when any declared import is unregistered. [register_missing_import]
- Updating a module replaces its definition and marks the module and its transitive dependents unchecked when the module exists, all imports exist, and no import cycle is introduced. [update_module_ok]
- Updating a module raises unknown module error when the module identifier is unregistered. [update_unknown_module]
- Updating a module raises missing import error when any declared import is unregistered. [update_missing_import]
- Updating a module raises module dependency cycle error without modifying workspace state when the updated imports introduce a cycle. [update_cycle_rollback]
- Removing a module deletes the module when it exists and no remaining module imports it. [remove_module_ok]
- Removing a module raises unknown module error when the module identifier is unregistered. [remove_unknown_module]
- Removing a module raises missing import error when another registered module imports it. [remove_imported_module]
- Applying an atomic workspace batch commits all upserts and removals and returns a workspace report when all validations, coherence checks, and type checks succeed. [batch_commit_ok]
- Applying an atomic workspace batch raises the applicable type link error without mutating any module, exported scheme, or check count when any validation, cycle, coherence, or type check fails. [batch_atomic_rollback]
- Checking the workspace verifies unchecked modules in dependency-first order with early-cutoff memoization and returns a workspace report. [check_workspace_ok]
- Checking the workspace raises the applicable type link error without corrupting prior certified snapshots when verification fails. [check_workspace_rollback]
- Querying a binding type returns the normalized principal type scheme when the module is checked and the binding exists. [query_binding_ok]
- Querying a binding type raises unknown module error when the module identifier is unregistered. [query_unknown_module]
- Querying a binding type raises type check error when the module is unchecked or the binding is absent. [query_missing_or_unchecked]
- Resolving a trait implementation returns the unique matching trait implementation in the module's visible transitive closure. [resolve_trait_ok]
- Resolving a trait implementation raises unknown module error when the module identifier is unregistered. [resolve_unknown_module]
- Resolving a trait implementation raises type check error when the trait is invisible or zero or multiple implementations unify with the target type. [resolve_trait_error]
- Test-only inspection exposes registered module identifiers, registered module definitions, per-module checked state, per-module re-check counts, and per-module most recent certified exported signature digests. [test_only_queries]

### Woven Contracts

- Module registration, updates, removals, atomic batches, incremental workspace checks, binding queries, and trait resolution compose to maintain a coherent, incrementally verified workspace. [register_module_ok, update_module_ok, remove_module_ok, batch_commit_ok, batch_atomic_rollback, check_workspace_ok, check_workspace_rollback, query_binding_ok, resolve_trait_ok, test_only_queries]

## Grounding

### Knowledge Provisions

- Type linker interface protocol, algebraic AST and type data model, and type link error hierarchy in the system lifecycle tier. [type_link_interface_surface]

### Knowledge Requirements

- Unification equational axioms, occurs-check finiteness, let-polymorphic generalization, trait coherence, early-cutoff memoization, and atomic rollback realization.
  - Deferred: Concrete unification, trait verification, normalized signature digest comparison, and staged batch rollback belong to the implementation component.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T18:40:00Z
LAST_CHANGED: 2026-11-18T18:40:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
-->

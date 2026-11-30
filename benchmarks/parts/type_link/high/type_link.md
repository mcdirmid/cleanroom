# type_link interface component

## Purpose

The type_link interface component defines the data types, error hierarchy, and client-facing operations for an incremental Hindley-Milner type checker, trait coherence verifier, and module-graph linker.

Multi-module functional languages with parametric polymorphism and trait systems require consistent type inference, global trait coherence, and incremental re-checking across dependency graphs. Without a unified interface separating AST definitions, algebraic types, and workspace linking operations from internal inference state, consumers cannot submit atomic workspace edits or query principal type schemes deterministically.

**Out of scope:** The type_link interface component does not define unification algorithms, alpha-normalization rules, or internal dependency caches; these are handled by other components.

## Types and Behavior

Algebraic type expressions are represented by *type term*, an abstract polymorphic type with five closed variants.

Type terms specialize into five variants:

- A *type variable* holds a *variable name* identifying either a unification variable or a universally quantified variable.

- A *type constructor* holds a *constructor name* and a sequence of *type arguments*.

- A *function type* holds a *parameter type* and a *return type*.

- A *record type* holds a sequence of *field types* pairing field names with type terms.

- An *associated type projection* holds a *projection target*, a *projection trait name*, and a *projection associated name*.

A *trait constraint* pairs a *constrained trait name* with a *constrained target type* term.

A *type scheme* pairs an ordered sequence of *quantified variables*, a *body type* term, and a sequence of *scheme constraints*.

Module expressions are represented by *expression*, an abstract polymorphic type with eight closed variants.

Expressions specialize into eight variants:

- A *variable reference* holds a *binding reference* naming a local, module, or imported value (either bare `binding_name` searched across local scope then direct imports in declared order with first match winning, or module-qualified `<module_id>.<binding_name>` resolved against a direct import).

- A *literal expression* holds a *literal kind* naming a built-in scalar constructor (`"Int"`, `"Bool"`, or `"Str"`).

- A *lambda expression* holds a *parameter name* and a *lambda body* expression.

- An *application expression* holds a *callee expression* and an *argument expression*.

- A *let expression* holds a *binding name*, a *bound value* expression, and a *let body* expression.

- A *record expression* holds a sequence of *field expressions* pairing field names with expressions.

- A *field access expression* holds a *target expression* and a *field name*.

- A *trait method call* holds a *trait name*, a *method name*, a *receiver expression*, and a sequence of *call arguments*.

A *binding definition* pairs a *definition name* with a *definition expression*.

A *method signature* defines a *signature name*, a sequence of *signature parameter types*, and a *signature return type*.

A *trait definition* declares a *declared trait name*, a *trait type parameter*, a sequence of *supertrait names*, a sequence of *associated type names*, and a sequence of *trait methods*.

A *trait implementation* associates an *implemented trait name*, a *head type* term, a sequence of *implementation bounds*, and a sequence of *associated type bindings*.

A *module definition* declares a *module identifier*, a sequence of *module imports* (duplicate registered identifiers are permitted and deduplicated), a sequence of *local type declarations*, a sequence of *module traits*, a sequence of *module implementations*, and a sequence of *module bindings*.

A *workspace report* summarizes a check or batch pass with *checked modules*, *skipped modules*, and a *total binding count* across all post-commit certified modules (both checked and skipped).

Contract failures are represented by *type link error*, with five specialized variants: *unknown module error* carrying the missing module identifier, *duplicate module error* carrying the colliding module identifier, *module dependency cycle error* carrying the *cycle path*, *missing import error* carrying the importing module identifier and *missing import identifier*, and *type check error* carrying the failing module identifier and *failing binding name*.

A system's *type linker* manages registered module definitions, incremental type checking, trait coherence verification, and queries over checked modules.

Client interactions with a type linker follow six operational contracts:

- Registering a module via *register module* records a new module definition in an unchecked state, raising duplicate module error when the module identifier already exists, raising module dependency cycle error when the module imports itself, and raising missing import error when any declared import is unregistered.

- Updating a module via *update module* replaces an existing module definition and marks the module and its transitive dependents unchecked, raising unknown module error when the module identifier is unregistered, raising missing import error when any declared import is unregistered, and raising module dependency cycle error without modifying workspace state when the new imports introduce a dependency cycle.

- Removing a module via *remove module* deletes an existing module definition, raising unknown module error when the module identifier is unregistered and raising missing import error when any remaining module imports the removed module.

- Applying an atomic batch via *apply workspace batch* validates a sequence of *batch upserts* and *batch removals*, raising the applicable type link error without mutating any module, exported scheme, or check count when any validation, cycle, coherence, or type check fails, and otherwise committing all edits and returning a workspace report (an empty batch returns `checked_modules=()` with already-certified modules in `skipped_modules`, and removing then upserting the same module identifier in one batch resets it as a fresh registration with re-check count 1 and discards its prior certified snapshot, forcing dependent re-checking).

- Checking the workspace via *check workspace* verifies all unchecked modules in any valid dependency-first topological order with early-cutoff memoization, raising the applicable type link error without corrupting prior certified snapshots on failure, and returning a workspace report:
  - *Unification and records*: enforces occurs-check finiteness and rejects duplicate field names in any closed record across expressions, trait signatures, implementation heads/bounds, and associated type bindings; associated type projection reduction leaves `TProj` unreduced (without raising type check error) when no visible implementation pattern-matches the target, when the matching implementation omits the associated type name from its associated type bindings, or when reduction encounters a cyclic projection or bounded depth limit.
  - *Polymorphism and mutually recursive bindings*: enforces value-restriction generalization (syntactic values are variable references, literals, lambdas, records of syntactic values, and let expressions whose bound value and body are both syntactic values), joint monomorphic inference over mutually recursive binding cycles, context reduction retaining only type-variable targets as residual constraints (raising type check error when any non-type-variable constraint target fails to one-way pattern-match a visible implementation head), and ambiguity rejection when a generalized constraint references a quantified variable absent from the scheme body.
  - *Trait coherence*: enforces acyclic supertraits, unique method and associated type names, orphan legality (any well-formed head when the trait is local, or a local type constructor otherwise), non-overlapping heads, bounded supertrait entailment (every supertrait requires a matching visible implementation whose bounds are entailed by the subtrait implementation's bounds), rejecting trait method calls referencing an unknown or non-visible trait or unknown trait method with type check error, and cycle/depth-bounded recursive bound discharge (rejecting cycles or depth > 32).
  - *Early cutoff*: skips downstream re-checking iff an updated module's normalized exported signature digest is unchanged and no trait definition or implementation changed in the module or its checked ancestors.

- Querying a binding via *query binding type* returns the normalized principal type scheme for a binding in a checked module, raising unknown module error when the module is unregistered and raising type check error when the module is unchecked or the binding is absent.

- Resolving a trait implementation via *resolve trait impl* returns the unique visible trait implementation whose head unifies with a *target type* in a module's transitive closure, raising unknown module error when the module is unregistered and raising type check error when the trait is invisible or zero or multiple implementations match.

For black-box verification, a type linker exposes test-only *module ids* returning registered module identifiers, *get module* returning the registered module definition for a module identifier, *is module checked* reporting whether a module holds a certified check state (`False` when unregistered), *recheck count* reporting how many times a module has been re-checked (`0` when unregistered), and *certified signature digest* returning a canonical digest string of a module's most recent certified exported signature (`None` when never checked or removed, preserved across module updates until the next successful check), with no error contracts on test-only queries.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T18:40:00Z
LAST_CHANGED: 2026-11-18T18:40:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
-->

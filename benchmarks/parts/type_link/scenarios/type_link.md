# Concrete scenarios for type_link interface

1. **Let-polymorphism and alpha-normalized query**: Module `core` defines `id = Lam("x", Var("x"))` and `pair = App(App(Lam("a", Lam("b", Record((("first", Var("a")), ("second", Var("b")))))), App(Var("id"), Lit("Int"))), App(Var("id"), Lit("Bool")))`. `check_workspace()` succeeds, `query_binding_type("core", "id")` returns a scheme alpha-equivalent to `Scheme(("t0",), TFun(TVar("t0"), TVar("t0")))`, and `query_binding_type("core", "pair")` returns `Scheme((), TRecord((("first", TCon("Int", ())), ("second", TCon("Bool", ())))))`.
2. **Incremental early-cutoff memoization**: Module `app` imports `core`. After `check_workspace()`, both have `recheck_count == 1`. Updating `core` so `id` changes body to `Let("unused", Lit("Int"), Lam("y", Var("y")))` (still `forall a. a -> a`) and calling `check_workspace()` re-checks `core` (`recheck_count == 2`) while skipping `app` (`recheck_count == 1`).
3. **Atomic workspace batch rollback**: Valid `core` and `app` are checked. `apply_workspace_batch` updates `core` with a valid binding AND updates `app` with an occurs-check self-application `Lam("x", App(Var("x"), Var("x")))`. `TypeCheckError` is raised, and `core`, `app`, their exported schemes, and their `recheck_count`s remain unchanged.

<!-- AUTOFAB METADATA
LAST_CLEANED: 2026-11-18T18:40:00Z
LAST_CHANGED: 2026-11-18T18:40:00Z
CHANGE: new file
SPEC_QA_AUDIT: 2026-11-18T18:40:00Z
-->

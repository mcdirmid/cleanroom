# Guide: Pretense Implementation State Machine and Real-SUT Test Author

## Summary

<!-- if fused -->
The artifact is a Pretense implementation module (`pretense/<name>_pretense.py`) verifying `lib/<name>.py` against `low/<name>.pyi` and `<Iface>StateMachine` imported from the interface pretense module (alongside `StateMachine` / `compile_hypothesis_test_case` from `pretense` and `LifecycleTestCase` from `support.lib.lifecycle`). Tool-managed metadata must not be edited manually. Draft overrides and scenarios directly from `low/<name>.pyi` and verify them via the workspace `bin/verify_*` micro-binaries. Define `<Impl>StateMachine(<Iface>StateMachine)` (stateless, inheriting `@transition`, `require`, `require_arg`, `require_env`), `<Impl>FuzzTest = compile_hypothesis_test_case(<Impl>StateMachine, sut_factory=make_sut, name="<Impl>FuzzTest")`, and `Test<Impl>Real(LifecycleTestCase)` upfront whenever `low/<name>.pyi` defines impl-only facets, `*Error` guards, or `*Exception` faults (or when coverage reports uncovered branches).
<!-- else -->
The artifact is a Pretense implementation module (`pretense/<name>_pretense.py`) verifying `lib/<name>.py` against `low/<name>.pyi` and `<Iface>StateMachine` imported from the interface pretense module (alongside `StateMachine` / `compile_hypothesis_test_case` from `pretense` and `LifecycleTestCase` from `support.lib.lifecycle`), submitted via `submit(...)`. Tool-managed metadata must not be edited manually. Downstream auditing (`pretense_spec_qa`) and real-SUT execution (`pretense_qa`, `pretense_coverage`) run automatically after `submit(...)`: draft overrides and scenarios directly from `low/<name>.pyi`, get `bin/check_files` green, and call `submit(...)` promptly rather than attempting to mentally simulate or pre-verify downstream runtime execution, using returned `FEEDBACK` items to fix any gaps later. Define `<Impl>StateMachine(<Iface>StateMachine)` (stateless, inheriting `@transition`, `require`, `require_arg`, `require_env`), `<Impl>FuzzTest = compile_hypothesis_test_case(<Impl>StateMachine, sut_factory=make_sut, name="<Impl>FuzzTest")`, and `Test<Impl>Real(LifecycleTestCase)` upfront whenever `low/<name>.pyi` defines impl-only facets, `*Error` guards, or `*Exception` faults (or later when `pretense_coverage` reports uncovered branches).
<!-- endif -->

APIs: `sut(TargetClass) -> TargetClass` (inside `inner_*` on `<Impl>StateMachine`); `self.sm.as_checked(Iface, self.sut) -> CheckedAdapter[Iface]` (inside `Test<Impl>Real.setUp` with `target = <ImplClass>` or `<impl_module>`); `self.checked.violating(ExpectedExc).<method>(...)` symmetrically for both `*Error` and `*Exception` (with post-exception assertions placed inside `with whenRaised(ExpectedException):` on `<Iface>StateMachine` or `<Impl>StateMachine`); `compile_hypothesis_test_case(sm_cls, *, sut_factory=make_sut, collaborators=None, name=...)` where `make_sut() -> TargetClass | dict[type[Any], Any]` registers singletons in `LifecycleRegistry` and enters `enter_phase(system, registry=registry)`. Environmental `@test_only` guards delegate to collaborator singletons. On `self.checked`, `@property` transitions use `self.checked.<prop>`, while `@operation`/`@test_only` methods use `self.checked.<method>()`.

> META: "Implementation pretense modules inherit the stateless interface contract and supply only the concrete SUT bindings, collaborator fake wiring, and real-SUT fuzz/scenario tests."

## Verification failure

<!-- if fused -->
Run the workspace `bin/verify_*` micro-binaries to validate static types, `pretense_lint`, behavioral tests, and branch coverage; conclude once all constituent gates pass and all `FEEDBACK` items are resolved.
<!-- else -->
Implementation modules run `pyright` and `pretense_lint` via `bin/check_files`, and execute downstream in `pretense_qa` / `pretense_coverage`. **Note:** a green `bin/check_files` on `*_impl_pretense.py` only validates static types and lint rules — behavioral correctness and coverage run downstream. Write overrides and scenarios directly from `low/<name>.pyi`, relying on `bin/check_files` and any incoming `FEEDBACK` items to focus attention on specific gaps. When static checks pass on modified code, call `submit(...)` (`bin/submit` limits: `--scope <= 120`, `--delta <= 250`, `--why <= 160` chars); when unchanged and dirty solely due to `"Target has not been cleaned"`, call `bin/submit <target_file>`; reject unmodified targets with incorrect feedback via `reject(...)`.
<!-- endif -->

## Lint checks

- [ ] Zero state dataclasses; `<Impl>StateMachine` inherits the implemented `<Iface>StateMachine` classes
- [ ] `<Impl>StateMachine` contains zero `require_arg`, `require` (`PN_IMPL_NO_REQUIRE`), `@transition`/non-`inner_*` outer overrides (`PN_IMPL_NO_OUTER_TRANSITION`), helper classes (`PN_IMPL_ALLOWED_CLASSES_ONLY`: only `<Impl>StateMachine` and `Test<Impl>Real` may be defined in `*_impl_pretense.py`), pre-seeding (`PRE_LINT_NO_PRE_SEEDING`), `super().inner_*()`, or `self.state` mutation (`PN_IMPL_NO_STATE_MUTATION`)
- [ ] `make_sut()` contains zero loops and zero state arguments; `Test<Impl>Real` never mutates `.state` or accesses `self.real`
- [ ] `.violating(...)` is used symmetrically for `*Error` and `*Exception` (`assertRaises` is prohibited by `PN_NO_ASSERT_RAISES`), at most once per test method as the terminal call (during `.violating(Exc)` dispatch, `require`/`require_arg`/`invalid`/`require_env` gates for `Exc` are bypassed so the SUT raises `Exc` directly — never suppress SUT exceptions in `inner_*` hooks, and normalize `Sequence` returns with `tuple(...)` before comparing to tuple literals); **post-`*Error` invariants are strictly forbidden**: post-`*Error` state is undefined and must never be asserted (even if `low/*.pyi` mentions "unchanged"), whereas post-`*Exception` invariants belong inside `with whenRaised(ExpectedException):` (asserts only, `PN_WHEN_RAISED_ASSERTS_ONLY`); `@bind_sut(<Protocol>)` may decorate `<Impl>StateMachine` to auto-forward unoverridden `inner_<op>` methods to `sut(<Protocol>).<op>`
- [ ] Defines `<Impl>FuzzTest = compile_hypothesis_test_case(...)` and/or `Test<Impl>Real(LifecycleTestCase)` (when the impl enforces an impl-only capacity bound not in the interface contract, pass `settings=hypothesis.settings(stateful_step_count=10)` or `<= capacity` to `compile_hypothesis_test_case` if needed so fuzzing does not trip the uncontracted bound)
- [ ] Package-qualified imports (`from <scope>.parts.<unit>.lib.<module> import ...`); Pyright passes with zero errors (`support/lib/pretense.pyi`); always use concrete static types from `low/<name>.pyi` rather than `: Any` parameters when static types are available, and never write `type(...) is ...` or `is_<type>(x: Any) -> bool` runtime type-shape validators for types already enforced by the Python type system

## Implementation state machine and tests

- [ ] Override every inherited `inner_<method>(self, ...)` hook (or decorate `<Impl>StateMachine` with `@bind_sut(<Protocol>)`; unoverridden hooks fail `PRE_LINT_UNBOUND_IMPL_INNER`) to invoke `sut(TargetClass)` and add only implementation-specific assertions (using exact equality `==` for contract-forced outcomes and implication/membership assertions such as `assertIn` where `low/<name>.pyi` leaves a choice open); delegate `@test_only` `inner_<guard>(self)` to public/`@test_only` members on `sut(TargetClass)` / `sut(Collaborator)`; when a target is dirty solely from an upstream change and needs no edits, clean it by running `bin/submit <file>` with no `--delta`/`--kind` flags
- [ ] Wire collaborator fakes in `make_sut()` (`make_<collab>_fake`) via `LifecycleRegistry` (`{ProtoA: a, ProtoB: b}` dict return binds keys into `sm.singletons`); when the impl contract delegates to a concrete sibling, `register_singleton(CollabImpl, keys=[CollabImpl, CollabProto], tier=system)` is sanctioned; when fuzzing needs mutating collaborator state (e.g., `deposit`, `freeze_account`), register the collaborator in `make_sut()` AND pass `collaborators=[CollabStateMachine]` to `compile_hypothesis_test_case(...)` (which runs `@transition.seeding` on `CollabStateMachine`); for single-protocol units where protocol and impl share a name, bind `singletons={ImplClass: self.sut, Protocol: self.sut}` in `Test<Impl>Real`; for multi-protocol units, define one `<Iface>ImplStateMachine(<Iface>StateMachine)` and `compile_hypothesis_test_case(...)` per protocol with `make_<iface>_sut()` wiring sibling singletons/fakes
- [ ] In `Test<Impl>Real` (add on the initial pass whenever `low/<name>_impl.pyi` defines impl-only facets such as capacity limits, `*Error` guards, or telemetry), set `target = <ImplClass>`, call `super().setUp()` before `get_singleton(...)` or `self.sm.as_checked(Iface, self.sut)`; **single-fault rule**: test only one fault at a time (never combine a contract `*Error` violation with an operational `*Exception` fault or multiple seeded faults simultaneously); use terminal `self.checked.violating(ExpectedExc).<method>(...)` symmetrically for both `*Error` (post-error state is undefined — never assert state after `*Error`) and operational `*Exception` with valid caller arguments/state (verify post-exception collaborator/rollback state via `with whenRaised(ExpectedException):` in `<Iface>StateMachine` or `<Impl>StateMachine`); use `self.sut.<method>(...)` directly when `low/*_impl.pyi` `GROUNDING:` enforces an impl-only constraint stricter than `<Iface>StateMachine` or when `pretense_coverage` requests a witness outside the interface `valid`/`require_arg` domain; clear stale unmodified feedback via `bin/reject` before `bin/submit`
<!-- if experiment:no_slugs_in_tests -->
- [ ] Keep pretense code, docstrings, and comments free of `[slug:...]` tags (`NO_SLUG_REFERENCES`)
<!-- else -->
- [ ] Inline `# [slug:<id>]` tags: every `[slug:<id>]` in its own `low/<name>.pyi` (and `doc/<name>.md` when present, including any interface slugs cited there) appears inline on its bare `assert` or `.violating(...)` line (never inside a `with` body except `with whenRaised(...):` `assert`s; keep docstrings/prose slug-free). Shared helpers imported from `<iface>_pretense` use public names (no leading `_`).
<!-- endif -->
<!-- if experiment:edge_cases -->
- [ ] Edge-case coverage: read `doc/<name>.md` and include scenarios in `Test<Impl>Real` exercising every edge case listed in `doc/<name>.md`
<!-- endif -->
- [ ] Worked `.violating(...)`, stacked-precondition, `collaborators=[...]`, and multi-protocol `make_sut()` examples:
  ```python
  def test_pop_empty_raises(self) -> None:
      self.checked.violating(BufferEmptyError).pop()  # [slug:ring_buffer.pop.empty_buffer]

  def test_transfer_unknown_target_after_satisfying_leader_only(self) -> None:
      # Seed earlier preconditions (known nodes + leader) before violating a later one
      self.checked.register_node("n1")
      self.checked.register_node("n2")
      self.checked.register_node("n3")
      self.checked.start_election("n1")
      self.checked.violating(UnknownClusterNodeError).transfer_leadership("n1", "missing")

  OrderBookImplFuzzTest = compile_hypothesis_test_case(
      OrderBookImplStateMachine,
      sut_factory=make_sut,
      collaborators=[MarginLedgerStateMachine],
      name="OrderBookImplFuzzTest",
  )

  def make_multi_sut() -> dict[type[Any], Any]:
      registry = LifecycleRegistry()
      registry.register_singleton(ImplA)
      registry.register_singleton(ImplB)
      enter_phase(system, registry=registry).__enter__()
      return {ProtoA: get_singleton(ProtoA), ProtoB: get_singleton(ProtoB)}
  ```

<!-- if experiment:structured_blame -->

- [ ] Incoming structured blame fields: `[slug:<id>]`, `[viol:...]`/`Violation:`, `Facet:`, `Lines:`, `Witness:`, `Detail:`

<!-- endif -->
